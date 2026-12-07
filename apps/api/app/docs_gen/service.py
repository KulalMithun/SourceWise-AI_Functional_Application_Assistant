"""Document generation worker job processor."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings


async def process_document_generation_job(
    db: AsyncSession, *, document_id: UUID, settings: Settings
) -> str:
    """Generate DOCX and PDF outputs for a queued GeneratedDocument row."""
    _ = (db, document_id, settings)
    return "pending"
