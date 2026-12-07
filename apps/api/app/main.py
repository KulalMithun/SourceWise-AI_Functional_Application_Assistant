"""FastAPI application factory, lifecycle management, and middleware registration."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.documents import router as documents_router
from app.api.v1.health import router as health_router
from app.api.v1.impact import router as impact_router
from app.api.v1.ingestions import router as ingestions_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.projects import router as projects_router
from app.api.v1.qa import router as qa_router
from app.core.config import Settings, get_settings
from app.core.csrf import SecurityHeadersMiddleware
from app.core.exceptions import register_exception_handlers
from app.core.logging import bind_contextvars, clear_contextvars, configure_logging, get_logger
from app.core.rate_limit import RateLimiter
from app.db.session import dispose_db_engine, init_db_engine

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage DB engine, Redis connection, and Arq pool cleanly."""
    settings: Settings = app.state.settings
    configure_logging(settings.log_level)
    init_db_engine(settings)

    redis_client: Redis | None = None
    arq_pool = None
    if settings.app_env != "test":
        try:
            redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
            arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        except Exception as exc:
            logger.warning("redis_unavailable_at_startup", error=str(exc))
            redis_client = None
            arq_pool = None

    app.state.redis = redis_client
    app.state.arq_pool = arq_pool
    app.state.rate_limiter = RateLimiter(redis_client)

    logger.info("api_started", app_env=settings.app_env)
    try:
        yield
    finally:
        if arq_pool is not None:
            await arq_pool.close()
        if redis_client is not None:
            await redis_client.aclose()
        await dispose_db_engine()
        logger.info("api_stopped")


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI instance."""
    settings = settings_override or get_settings()
    app = FastAPI(
        title="SourceWise Functional Application Assistant API",
        version="0.1.0",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
        lifespan=lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-CSRF-Token",
            "Idempotency-Key",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(SecurityHeadersMiddleware, enable_hsts=(settings.app_env == "production"))

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next: object) -> object:
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id
        clear_contextvars()
        bind_contextvars(request_id=request_id, method=request.method, path=request.url.path)
        response = await call_next(request)  # type: ignore[operator]
        response.headers["X-Request-ID"] = request_id
        return response

    register_exception_handlers(app)

    api_prefix = "/api/v1"
    app.include_router(health_router, prefix=api_prefix)
    app.include_router(auth_router, prefix=api_prefix)
    app.include_router(admin_router, prefix=api_prefix)
    app.include_router(projects_router, prefix=api_prefix)
    app.include_router(ingestions_router, prefix=api_prefix)
    app.include_router(knowledge_router, prefix=api_prefix)
    app.include_router(qa_router, prefix=api_prefix)
    app.include_router(impact_router, prefix=api_prefix)
    app.include_router(documents_router, prefix=api_prefix)
    return app


app = create_app()
