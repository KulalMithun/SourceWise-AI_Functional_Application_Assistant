"""Integration tests for admin LLM provider CRUD, encryption, test calls, and reindex."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
import pytest
from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.db.base import Base
from app.db.models import LLMProviderConfig, LLMUsage, Organization, Project, User
from app.db.session import get_db_session
from app.main import create_app
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@asynccontextmanager
async def _authed_admin_client(settings: Settings) -> AsyncIterator[tuple[httpx.AsyncClient, dict]]:  # type: ignore[type-arg]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as db:
        org = Organization(name="Provider Test Org", slug="provider-test-org")
        db.add(org)
        await db.flush()
        admin = User(
            organization_id=org.id,
            email="admin@provtest.dev",
            full_name="Provider Admin",
            password_hash=hash_password("AdminPassw0rd!"),
            role="admin",
            is_active=True,
        )
        project = Project(
            organization_id=org.id,
            name="Order Portal",
            slug="order-portal",
            provider="github",
            repo_url="fixture://erp_sample",
            default_branch="main",
            status="ready",
            embedding_provider="local",
            embedding_model="local-code-384",
            embedding_dimensions=384,
        )
        db.add_all([admin, project])
        await db.flush()
        db.add(
            LLMUsage(
                organization_id=org.id,
                project_id=project.id,
                user_id=admin.id,
                operation="qa_answer",
                provider="groq",
                model="llama-3.3-70b-versatile",
                prompt_version="v1.1.0",
                input_tokens=400,
                output_tokens=150,
                estimated_cost_usd=0.00035,
            )
        )
        await db.commit()
        ctx = {"org_id": org.id, "project_id": project.id, "factory": factory}

    app = create_app(settings_override=settings)
    app.state.rate_limiter = RateLimiter()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_db

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@provtest.dev", "password": "AdminPassw0rd!"},
        )
        assert login_res.status_code == 200
        csrf = login_res.cookies.get("sw_csrf_token", "")
        client.headers.update({"X-CSRF-Token": csrf})
        yield client, ctx

    await engine.dispose()


async def test_admin_llm_provider_crud_encryption_reindex_and_usage(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.api.v1.admin.validate_llm_base_url",
        lambda url, settings, resolve_dns=True: url,
    )
    async with _authed_admin_client(test_settings) as (client, ctx):
        presets_res = await client.get("/api/v1/admin/llm-presets")
        assert presets_res.status_code == 200
        presets_body = presets_res.json()
        assert presets_body["last_verified"] == "2026-12-09"
        assert any(p["id"] == "groq" for p in presets_body["presets"])

        secret_key = "gsk_super_secret_integration_key_7890"
        create_res = await client.post(
            "/api/v1/admin/llm-providers",
            json={
                "name": "Groq Workspace Default",
                "preset": "groq",
                "base_url": "https://api.groq.com/openai/v1",
                "api_key": secret_key,
                "bulk_model": "llama-3.1-8b-instant",
                "answer_model": "llama-3.3-70b-versatile",
                "embedding_provider": "openai",
                "embedding_model": "text-embedding-3-small",
                "embedding_dimensions": 1536,
                "is_default": True,
            },
        )
        assert create_res.status_code == 201
        created = create_res.json()
        assert secret_key not in create_res.text
        assert created["api_key_last4"] == "7890"
        assert "encrypted_api_key" not in created

        async with ctx["factory"]() as db:
            row = (
                await db.execute(
                    select(LLMProviderConfig).where(LLMProviderConfig.id == UUID(created["id"]))
                )
            ).scalar_one()
            assert row.encrypted_api_key is not None
            assert secret_key not in row.encrypted_api_key

        # Changing embedding model from local-code-384 (384d) -> text-embedding-3-small (1536d)
        # triggers needs_reindex warning on the project.
        proj_res = await client.get(f"/api/v1/projects/{ctx['project_id']}")
        assert proj_res.status_code == 200
        proj_body = proj_res.json()
        assert proj_body["needs_reindex"] is True
        assert "Re-index required" in proj_body["reindex_reason"]

        usage_res = await client.get("/api/v1/admin/usage")
        assert usage_res.status_code == 200
        usage_body = usage_res.json()
        assert any(
            entry["provider"] == "groq" and entry["model"] == "llama-3.3-70b-versatile"
            for entry in usage_body["by_provider"]
        )

        # Fake test-draft request using injected transport
        def mock_llm_transport(req: httpx.Request) -> httpx.Response:
            import json

            payload = json.loads(req.content.decode("utf-8"))
            if "tools" in payload:
                msg = {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "ping", "arguments": "{}"},
                        }
                    ],
                }
            else:
                msg = {"role": "assistant", "content": '{"ok": true}'}
            return httpx.Response(
                200,
                json={
                    "id": "t1",
                    "object": "chat.completion",
                    "choices": [{"index": 0, "finish_reason": "stop", "message": msg}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                },
            )

        app = client._transport.app  # type: ignore[attr-defined]
        app.state.llm_test_http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(mock_llm_transport),
            follow_redirects=False,
        )
        test_res = await client.post(
            f"/api/v1/admin/llm-providers/{created['id']}/test",
        )
        await app.state.llm_test_http_client.aclose()
        assert test_res.status_code == 200
        test_body = test_res.json()
        assert test_body["ok"] is True
        assert test_body["supports_tools"] is True
        assert test_body["supports_json_mode"] is True

        del_res = await client.delete(f"/api/v1/admin/llm-providers/{created['id']}")
        assert del_res.status_code == 204
