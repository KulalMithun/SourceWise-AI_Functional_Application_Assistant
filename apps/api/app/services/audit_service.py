"""Audit logging service recording security-sensitive and functional actions."""

from typing import Any
from uuid import UUID

from app.db.models import AuditLog
from sqlalchemy.ext.asyncio import AsyncSession


async def record_audit_event(
    db: AsyncSession,
    *,
    organization_id: UUID,
    action: str,
    target_type: str,
    target_id: str | None = None,
    actor_user_id: UUID | None = None,
    project_id: UUID | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an audit log record without secrets or raw source code."""
    entry = AuditLog(
        organization_id=organization_id,
        project_id=project_id,
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        ip_address=ip_address,
        details_json=details or {},
    )
    db.add(entry)
    await db.flush()
    return entry
