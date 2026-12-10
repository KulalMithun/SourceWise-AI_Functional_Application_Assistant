"""Arq worker tasks: repository ingestion, document generation, and stuck-job reaper."""

from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings
from redis.asyncio import Redis
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.models import IngestionRun, Project
from app.db.session import dispose_db_engine, init_db_engine
from app.ingestion.pipeline import run_ingestion_pipeline

logger = get_logger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    ctx["settings"] = settings
    ctx["session_factory"] = init_db_engine(settings)
    ctx["redis"] = Redis.from_url(settings.redis_url, decode_responses=True)
    logger.info("arq_worker_started")


async def shutdown(ctx: dict[str, Any]) -> None:
    redis_client: Redis | None = ctx.get("redis")
    if redis_client is not None:
        await redis_client.aclose()
    await dispose_db_engine()
    logger.info("arq_worker_stopped")


async def run_ingestion_job(ctx: dict[str, Any], run_id_str: str) -> str:
    """Execute an ingestion run inside the Arq worker."""
    settings = ctx["settings"]
    factory = ctx["session_factory"]
    redis_client: Redis | None = ctx.get("redis")
    run_id = UUID(run_id_str)

    async with factory() as db:
        run = await run_ingestion_pipeline(
            db,
            run_id=run_id,
            settings=settings,
            redis_client=redis_client,
        )
        return run.status


async def run_document_generation_job(ctx: dict[str, Any], doc_id_str: str) -> str:
    """Execute async DOCX + PDF generation for a GeneratedDocument row."""
    from app.docs_gen.service import process_document_generation_job

    settings = ctx["settings"]
    factory = ctx["session_factory"]
    async with factory() as db:
        return await process_document_generation_job(
            db, document_id=UUID(doc_id_str), settings=settings
        )


async def reap_stuck_jobs(ctx: dict[str, Any]) -> int:
    """Mark stale running ingestion jobs without heartbeat updates for > 15 minutes as failed."""
    factory = ctx["session_factory"]
    cutoff = datetime.now(UTC) - timedelta(minutes=15)
    async with factory() as db:
        stale_runs = (
            (
                await db.execute(
                    select(IngestionRun).where(
                        IngestionRun.status == "running",
                        IngestionRun.heartbeat_at < cutoff,
                    )
                )
            )
            .scalars()
            .all()
        )
        for run in stale_runs:
            run.status = "failed"
            run.error_message = "Worker heartbeat timed out; job reaped. Retry to resume."
            run.completed_at = datetime.now(UTC)
            await db.execute(
                update(Project).where(Project.id == run.project_id).values(status="failed")
            )
        if stale_runs:
            await db.commit()
            logger.warning("reaped_stuck_ingestion_jobs", count=len(stale_runs))
        return len(stale_runs)


class WorkerSettings:
    """Arq worker configuration."""

    functions: ClassVar[list[Any]] = [run_ingestion_job, run_document_generation_job]
    cron_jobs: ClassVar[list[Any]] = [
        cron(reap_stuck_jobs, minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55})
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 3600
