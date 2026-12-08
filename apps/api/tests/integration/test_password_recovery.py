"""Integration tests for self-service password recovery, admin reset links, and abuse controls."""

import logging
import re
import time
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import Settings
from app.core.csrf import CSRF_HEADER_NAME
from app.core.security import hash_password, hash_token
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.models import AuditLog, Organization, PasswordResetToken, User
from app.db.session import get_db_session
from app.main import create_app
from app.services.email_provider import ConsoleEmailProvider
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
async def recovery_app(
    test_settings: Settings,
) -> AsyncGenerator[
    tuple[AsyncClient, AsyncClient, async_sessionmaker[AsyncSession], ConsoleEmailProvider], None
]:
    """Provide two isolated HTTP clients (simulating two browser sessions) and captured outbox."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    outbox_provider = ConsoleEmailProvider()
    app = create_app(test_settings)
    app.dependency_overrides[get_db_session] = override_get_db
    app.state.email_provider = outbox_provider

    async with factory() as seed_db:
        org = Organization(name="Test Org", slug="test-org")
        seed_db.add(org)
        await seed_db.flush()

        admin = User(
            organization_id=org.id,
            email="admin@example.com",
            full_name="Admin User",
            password_hash=hash_password("AdminPassw0rd!"),
            role="admin",
        )
        member = User(
            organization_id=org.id,
            email="member@example.com",
            full_name="Member User",
            password_hash=hash_password("MemberPassw0rd!"),
            role="member",
        )
        demo_viewer = User(
            organization_id=org.id,
            email=test_settings.demo_readonly_email,
            full_name="Demo Viewer",
            password_hash=hash_password("DemoReadOnly1!"),
            role="viewer",
        )
        seed_db.add_all([admin, member, demo_viewer])
        await seed_db.commit()

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://test") as client1,
        AsyncClient(transport=transport, base_url="http://test") as client2,
    ):
        yield client1, client2, factory, outbox_provider

    await engine.dispose()


def _extract_reset_token(text: str) -> str:
    match = re.search(r"/reset-password\?token=([A-Za-z0-9\-_]+)", text)
    assert match is not None, f"Reset URL not found in email: {text}"
    return match.group(1)


async def test_forgot_password_no_enumeration_and_timing(
    recovery_app: tuple[
        AsyncClient, AsyncClient, async_sessionmaker[AsyncSession], ConsoleEmailProvider
    ],
) -> None:
    client, _, _, outbox = recovery_app

    t0 = time.monotonic()
    r_missing = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nobody@example.com"},
    )
    missing_elapsed = time.monotonic() - t0

    t1 = time.monotonic()
    r_present = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "member@example.com"},
    )
    present_elapsed = time.monotonic() - t1

    assert r_missing.status_code == 200
    assert r_present.status_code == 200
    assert r_missing.json() == r_present.json()
    assert abs(present_elapsed - missing_elapsed) < 0.25
    assert len(outbox.outbox) == 1
    assert outbox.outbox[0].to_email == "member@example.com"


async def test_full_password_reset_revokes_all_sessions_unlocks_and_enforces_single_use(
    recovery_app: tuple[
        AsyncClient, AsyncClient, async_sessionmaker[AsyncSession], ConsoleEmailProvider
    ],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client1, client2, factory, outbox = recovery_app

    # Log in from two separate browser sessions for member@example.com
    l1 = await client1.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "MemberPassw0rd!"}
    )
    l2 = await client2.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "MemberPassw0rd!"}
    )
    assert l1.status_code == 200 and l2.status_code == 200
    assert (await client1.get("/api/v1/auth/me")).status_code == 200
    assert (await client2.get("/api/v1/auth/me")).status_code == 200

    # Simulate account lockout before recovery
    async with factory() as db:
        member = (
            await db.execute(select(User).where(User.email == "member@example.com"))
        ).scalar_one()
        member.failed_login_attempts = 5
        member.locked_until = datetime.now(UTC) + timedelta(minutes=10)
        await db.commit()

    with caplog.at_level(logging.INFO):
        req_resp = await client1.post(
            "/api/v1/auth/forgot-password",
            json={"email": "member@example.com"},
        )
    assert req_resp.status_code == 200
    raw_token = _extract_reset_token(outbox.outbox[-1].text_body)

    # Confirm raw token never leaked into DB or logs
    assert raw_token not in "\n".join(r.getMessage() for r in caplog.records)
    async with factory() as db:
        stored_row = (await db.execute(select(PasswordResetToken))).scalar_one()
        assert stored_row.token_hash == hash_token(raw_token)
        assert stored_row.token_hash != raw_token

    # Validate token reports active
    val_resp = await client1.post(
        "/api/v1/auth/reset-password/validate",
        json={"token": raw_token},
    )
    assert val_resp.status_code == 200
    assert val_resp.json()["valid"] is True

    # Reset password completes, clears lockout, revokes both sessions, and sends confirmation mail
    confirm_resp = await client1.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "UpdatedNewPass1!"},
    )
    assert confirm_resp.status_code == 200
    assert outbox.outbox[-1].subject == "Your SourceWise password was changed"

    # Both active sessions are revoked immediately (access + refresh fail)
    assert (await client1.get("/api/v1/auth/me")).status_code == 401
    assert (await client2.get("/api/v1/auth/me")).status_code == 401
    assert (await client2.post("/api/v1/auth/refresh")).status_code == 401

    # Single-use enforcement
    reuse_resp = await client1.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherStrong1!"},
    )
    assert reuse_resp.status_code == 400
    recheck_val = await client1.post(
        "/api/v1/auth/reset-password/validate",
        json={"token": raw_token},
    )
    assert recheck_val.json()["valid"] is False

    # Unlocked account can sign in immediately with new password (old password rejected)
    old_login = await client2.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "MemberPassw0rd!"}
    )
    assert old_login.status_code == 401
    new_login = await client2.post(
        "/api/v1/auth/login", json={"email": "member@example.com", "password": "UpdatedNewPass1!"}
    )
    assert new_login.status_code == 200

    async with factory() as db:
        actions = {
            row.action
            for row in (await db.execute(select(AuditLog))).scalars().all()
        }
        assert "auth.password_reset_requested" in actions
        assert "auth.password_reset_completed" in actions


async def test_new_token_invalidates_prior_token_and_expired_token_rejected(
    recovery_app: tuple[
        AsyncClient, AsyncClient, async_sessionmaker[AsyncSession], ConsoleEmailProvider
    ],
) -> None:
    client, _, factory, outbox = recovery_app

    await client.post("/api/v1/auth/forgot-password", json={"email": "member@example.com"})
    first_token = _extract_reset_token(outbox.outbox[-1].text_body)

    await client.post("/api/v1/auth/forgot-password", json={"email": "member@example.com"})
    second_token = _extract_reset_token(outbox.outbox[-1].text_body)
    assert first_token != second_token

    # First token is now invalidated
    first_check = await client.post(
        "/api/v1/auth/reset-password/validate", json={"token": first_token}
    )
    assert first_check.json()["valid"] is False

    # Force second token to expire and verify rejection
    async with factory() as db:
        row = (
            await db.execute(
                select(PasswordResetToken).where(
                    PasswordResetToken.token_hash == hash_token(second_token)
                )
            )
        ).scalar_one()
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()

    expired_resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": second_token, "new_password": "ValidExpiredTest1!"},
    )
    assert expired_resp.status_code == 400


async def test_forgot_password_email_rate_limit(
    recovery_app: tuple[
        AsyncClient, AsyncClient, async_sessionmaker[AsyncSession], ConsoleEmailProvider
    ],
) -> None:
    client, _, _, _ = recovery_app
    for _ in range(5):
        resp = await client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "ratelimit@example.com"},
        )
        assert resp.status_code == 200

    blocked = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "ratelimit@example.com"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


async def test_demo_account_protected_and_admin_reset_link_works_without_email(
    test_settings: Settings,
) -> None:
    disabled_settings = test_settings.model_copy(update={"email_provider": "disabled"})
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    app = create_app(disabled_settings)
    app.dependency_overrides[get_db_session] = override_get_db

    async with factory() as db:
        org = Organization(name="Org", slug="org")
        db.add(org)
        await db.flush()
        admin = User(
            organization_id=org.id,
            email="admin@example.com",
            full_name="Admin",
            password_hash=hash_password("AdminPassw0rd!"),
            role="admin",
        )
        member = User(
            organization_id=org.id,
            email="member@example.com",
            full_name="Member",
            password_hash=hash_password("MemberPassw0rd!"),
            role="member",
        )
        demo = User(
            organization_id=org.id,
            email=disabled_settings.demo_readonly_email,
            full_name="Demo",
            password_hash=hash_password("DemoReadOnly1!"),
            role="viewer",
        )
        db.add_all([admin, member, demo])
        await db.commit()
        member_id = member.id
        demo_id = demo.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Self-service forgot-password reports 503 when email provider is disabled
        forgot_disabled = await client.post(
            "/api/v1/auth/forgot-password", json={"email": "member@example.com"}
        )
        assert forgot_disabled.status_code == 503

        # Admin issues a one-time reset link for member cleanly when email is disabled
        login = await client.post(
            "/api/v1/auth/login", json={"email": "admin@example.com", "password": "AdminPassw0rd!"}
        )
        csrf = login.json()["csrf_token"]
        link_resp = await client.post(
            f"/api/v1/admin/users/{member_id}/reset-link",
            json={"send_email": True},
            headers={CSRF_HEADER_NAME: csrf},
        )
        assert link_resp.status_code == 200
        body = link_resp.json()
        assert body["emailed"] is False
        assert body["reset_url"] and "/reset-password?token=" in body["reset_url"]

        # Admin cannot reset demo viewer password or generate reset link
        demo_link = await client.post(
            f"/api/v1/admin/users/{demo_id}/reset-link",
            json={"send_email": False},
            headers={CSRF_HEADER_NAME: csrf},
        )
        assert demo_link.status_code == 403

        # Extracted one-time link from admin works to reset member password
        token = _extract_reset_token(body["reset_url"])
        done = await client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "new_password": "AdminAssistedPass1!"},
        )
        assert done.status_code == 200

    await engine.dispose()
