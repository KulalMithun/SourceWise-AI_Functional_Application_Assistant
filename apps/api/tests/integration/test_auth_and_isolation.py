"""Security & integration tests for auth, RBAC, CSRF, lockout, and tenant isolation."""

from collections.abc import AsyncGenerator

import pytest
from app.api.deps import get_rate_limiter
from app.core.config import Settings
from app.core.csrf import CSRF_HEADER_NAME
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.models import AuditLog, Organization, Project, ProjectMember, User
from app.db.session import get_db_session
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
async def api_client(
    test_settings: Settings,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]], None]:
    """Create FastAPI test client backed by an isolated in-memory async SQLite database."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    app = create_app(test_settings)
    app.dependency_overrides[get_db_session] = override_get_db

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
        user_a = User(
            organization_id=org.id,
            email="usera@example.com",
            full_name="User A",
            password_hash=hash_password("MemberAPass0rd!"),
            role="member",
        )
        user_b = User(
            organization_id=org.id,
            email="userb@example.com",
            full_name="User B",
            password_hash=hash_password("MemberBPass0rd!"),
            role="member",
        )
        viewer = User(
            organization_id=org.id,
            email="viewer@example.com",
            full_name="Viewer User",
            password_hash=hash_password("ViewerPass0rd!"),
            role="viewer",
        )
        seed_db.add_all([admin, user_a, user_b, viewer])
        await seed_db.flush()

        proj_a = Project(
            organization_id=org.id,
            name="Project A",
            slug="project-a",
            provider="github",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="ready",
        )
        proj_b = Project(
            organization_id=org.id,
            name="Project B",
            slug="project-b",
            provider="gitlab",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="ready",
        )
        seed_db.add_all([proj_a, proj_b])
        await seed_db.flush()

        seed_db.add_all(
            [
                ProjectMember(project_id=proj_a.id, user_id=user_a.id, granted_by_user_id=admin.id),
                ProjectMember(project_id=proj_a.id, user_id=viewer.id, granted_by_user_id=admin.id),
                ProjectMember(project_id=proj_b.id, user_id=user_b.id, granted_by_user_id=admin.id),
            ]
        )
        await seed_db.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, factory

    await engine.dispose()


async def _login(client: AsyncClient, email: str, password: str) -> str:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["csrf_token"])


async def test_health_endpoints(
    api_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = api_client
    r1 = await client.get("/api/v1/healthz")
    assert r1.status_code == 200
    assert r1.json()["status"] == "ok"
    assert "X-Request-ID" in r1.headers
    assert r1.headers["X-Content-Type-Options"] == "nosniff"

    r2 = await client.get("/api/v1/readyz")
    assert r2.status_code == 200
    assert r2.json()["checks"]["database"] == "ok"


async def test_tenant_isolation_and_rbac_matrix(
    api_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, factory = api_client

    # Anonymous user rejected
    assert (await client.get("/api/v1/projects")).status_code == 401
    assert (await client.get("/api/v1/admin/users")).status_code == 401

    async with factory() as db:
        proj_a = (await db.execute(select(Project).where(Project.slug == "project-a"))).scalar_one()
        proj_b = (await db.execute(select(Project).where(Project.slug == "project-b"))).scalar_one()

    # Login as User A (Member assigned ONLY to Project A)
    csrf_a = await _login(client, "usera@example.com", "MemberAPass0rd!")

    # User A sees only Project A
    list_resp = await client.get("/api/v1/projects")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == str(proj_a.id)

    # User A can read Project A, but receives 403 for Project B on read, resync, delete
    assert (await client.get(f"/api/v1/projects/{proj_a.id}")).status_code == 200
    assert (await client.get(f"/api/v1/projects/{proj_b.id}")).status_code == 403
    assert (
        await client.post(
            f"/api/v1/projects/{proj_b.id}/resync",
            headers={CSRF_HEADER_NAME: csrf_a},
        )
    ).status_code == 403
    assert (
        await client.delete(
            f"/api/v1/projects/{proj_b.id}",
            headers={CSRF_HEADER_NAME: csrf_a},
        )
    ).status_code == 403

    # User A cannot access admin routes
    assert (await client.get("/api/v1/admin/users")).status_code == 403
    assert (await client.get("/api/v1/admin/audit-logs")).status_code == 403

    # CSRF check: mutating request with cookie auth and missing CSRF header is blocked
    no_csrf = await client.post(f"/api/v1/projects/{proj_a.id}/resync")
    assert no_csrf.status_code == 403

    # Viewer cannot mutate (resync/delete/connect)
    csrf_v = await _login(client, "viewer@example.com", "ViewerPass0rd!")
    assert (await client.get(f"/api/v1/projects/{proj_a.id}")).status_code == 200
    assert (
        await client.post(
            f"/api/v1/projects/{proj_a.id}/resync",
            headers={CSRF_HEADER_NAME: csrf_v},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/projects/validate",
            json={"provider": "github", "repo_url": "fixture://erp_sample"},
            headers={CSRF_HEADER_NAME: csrf_v},
        )
    ).status_code == 403


async def test_admin_connects_maps_user_and_deletes_project(
    api_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, factory = api_client
    csrf_admin = await _login(client, "admin@example.com", "AdminPassw0rd!")

    # Validate fixture repo via connect wizard endpoint
    val_resp = await client.post(
        "/api/v1/projects/validate",
        json={"provider": "github", "repo_url": "fixture://erp_sample"},
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    assert val_resp.status_code == 200
    assert "fixtures/erp_sample" in val_resp.json()["message"]

    # Create project with a secret token and ensure token is NEVER returned
    create_resp = await client.post(
        "/api/v1/projects",
        json={
            "name": "New ERP Instance",
            "provider": "github",
            "repo_url": "fixture://erp_sample",
            "token": "ghp_super_secret_do_not_leak_12345",
            "auto_ingest": False,
        },
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    assert create_resp.status_code == 201
    new_project_id = create_resp.json()["id"]
    assert "ghp_super_secret" not in create_resp.text

    # Map User B to the new project
    async with factory() as db:
        user_b = (
            await db.execute(select(User).where(User.email == "userb@example.com"))
        ).scalar_one()

    assign_resp = await client.post(
        f"/api/v1/admin/projects/{new_project_id}/members",
        json={"user_id": str(user_b.id)},
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    assert assign_resp.status_code == 201

    # Delete project and check audit log recorded
    del_resp = await client.delete(
        f"/api/v1/projects/{new_project_id}",
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    assert del_resp.status_code == 204
    async with factory() as db:
        logs = (
            (await db.execute(select(AuditLog).where(AuditLog.action == "project.deleted")))
            .scalars()
            .all()
        )
        assert len(logs) == 1

    # Deactivate User B and confirm login is rejected, then reactivate and reset password
    deact_resp = await client.patch(
        f"/api/v1/admin/users/{user_b.id}",
        json={"is_active": False},
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["is_active"] is False

    blocked_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "userb@example.com", "password": "MemberBPass0rd!"},
    )
    assert blocked_login.status_code == 403

    await client.patch(
        f"/api/v1/admin/users/{user_b.id}",
        json={"is_active": True},
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    reset_resp = await client.post(
        f"/api/v1/admin/users/{user_b.id}/reset-password",
        json={"new_password": "ResetPassw0rd!"},
        headers={CSRF_HEADER_NAME: csrf_admin},
    )
    assert reset_resp.status_code == 204
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "userb@example.com", "password": "ResetPassw0rd!"},
        )
    ).status_code == 200


async def test_lockout_refresh_rotation_and_logout_all(
    api_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, _ = api_client

    # Trigger lockout after 5 wrong attempts
    for _ in range(5):
        r = await client.post(
            "/api/v1/auth/login",
            json={"email": "usera@example.com", "password": "WrongPassword1!"},
        )
        assert r.status_code == 401

    locked_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "usera@example.com", "password": "MemberAPass0rd!"},
    )
    assert locked_resp.status_code == 429

    # Test refresh rotation and reuse revocation using User B
    csrf_b = await _login(client, "userb@example.com", "MemberBPass0rd!")
    old_refresh = client.cookies.get("sw_refresh_token")
    assert old_refresh is not None

    refreshed = await client.post("/api/v1/auth/refresh", headers={CSRF_HEADER_NAME: csrf_b})
    assert refreshed.status_code == 200
    new_csrf = refreshed.json()["csrf_token"]
    new_refresh = client.cookies.get("sw_refresh_token")
    assert new_refresh and new_refresh != old_refresh

    # Replaying old refresh token revokes the entire session family
    client.cookies.set("sw_refresh_token", old_refresh)
    replay = await client.post("/api/v1/auth/refresh", headers={CSRF_HEADER_NAME: new_csrf})
    assert replay.status_code == 401

    # Log in again and test logout-all invalidating access immediately
    csrf_b2 = await _login(client, "userb@example.com", "MemberBPass0rd!")
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    logout_all_resp = await client.post(
        "/api/v1/auth/logout-all", headers={CSRF_HEADER_NAME: csrf_b2}
    )
    assert logout_all_resp.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_public_auth_config_respects_demo_mode(test_settings: Settings) -> None:
    app_default = create_app(test_settings.model_copy(update={"demo_mode": False}))
    async with AsyncClient(
        transport=ASGITransport(app=app_default), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/auth/config")
        assert resp.status_code == 200
        assert resp.json() == {"demo_mode": False, "demo_email": None, "demo_password": None}

    app_demo = create_app(test_settings.model_copy(update={"demo_mode": True}))
    async with AsyncClient(transport=ASGITransport(app=app_demo), base_url="http://test") as client:
        resp_demo = await client.get("/api/v1/auth/config")
        assert resp_demo.status_code == 200
        body = resp_demo.json()
        assert body["demo_mode"] is True
        assert body["demo_email"] == test_settings.demo_readonly_email
        assert body["demo_password"] == "DemoReadOnly1!"


async def test_demo_accounts_blocked_when_allow_demo_accounts_false(
    test_settings: Settings,
) -> None:
    db_url = "sqlite+aiosqlite:///:memory:"
    engine = create_async_engine(db_url, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as seed_db:
        org = Organization(name="Prod Org", slug="prod-org")
        seed_db.add(org)
        await seed_db.flush()
        for email, role, pw in (
            ("admin@sourcewise.dev", "admin", "AdminPassw0rd!"),
            ("usera@sourcewise.dev", "member", "MemberAPass0rd!"),
            ("userb@sourcewise.dev", "member", "MemberBPass0rd!"),
            ("demo.pm@sourcewise.dev", "viewer", "DemoReadOnly1!"),
            ("real.admin@company.com", "admin", "RealProdPass123!"),
        ):
            seed_db.add(
                User(
                    organization_id=org.id,
                    email=email,
                    full_name=email.split("@")[0],
                    password_hash=hash_password(pw),
                    role=role,
                )
            )
        await seed_db.commit()

    locked_settings = test_settings.model_copy(
        update={"allow_demo_accounts": False, "demo_mode": True}
    )
    app = create_app(locked_settings)

    async def override_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_db
    isolated_limiter = RateLimiter(None)
    app.dependency_overrides[get_rate_limiter] = lambda: isolated_limiter

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # /auth/config suppresses demo credentials when allow_demo_accounts=False
        cfg_resp = await client.get("/api/v1/auth/config")
        assert cfg_resp.status_code == 200
        assert cfg_resp.json()["demo_mode"] is False

        # All 4 built-in starter/demo accounts are rejected even though present in DB
        for email, pw in (
            ("admin@sourcewise.dev", "AdminPassw0rd!"),
            ("usera@sourcewise.dev", "MemberAPass0rd!"),
            ("userb@sourcewise.dev", "MemberBPass0rd!"),
            ("demo.pm@sourcewise.dev", "DemoReadOnly1!"),
        ):
            r = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
            assert r.status_code == 401

        # Custom operator/user accounts continue to log in and use /auth/me normally
        ok = await client.post(
            "/api/v1/auth/login",
            json={"email": "real.admin@company.com", "password": "RealProdPass123!"},
        )
        assert ok.status_code == 200
        me = await client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "real.admin@company.com"

    await engine.dispose()
