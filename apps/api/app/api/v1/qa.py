"""Functional Q&A routes: conversations, streaming SSE ask, developer questions, and feedback."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.answers.agent import (
    FinalQAAnswer,
    answer_functional_question,
    generate_developer_questions,
    persist_qa_turn,
)
from app.api.deps import (
    get_authorized_project,
    get_current_user,
    get_db,
    get_rate_limiter,
    get_settings_dep,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.rate_limit import RateLimiter
from app.core.security import generate_opaque_token
from app.db.models import Conversation, Feedback, Message, Project, User
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/projects/{project_id}", tags=["Functional Q&A"])


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New Functional Thread", min_length=1, max_length=256)


class AskQuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)


@router.get("/conversations")
async def list_conversations(
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """List Q&A conversation threads for the project."""
    rows = (
        (
            await db.execute(
                select(Conversation)
                .where(
                    Conversation.project_id == project.id,
                    Conversation.user_id == current_user.id,
                )
                .order_by(Conversation.updated_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(c.id),
                "title": c.title,
                "share_token": c.share_token,
                "created_at": c.created_at.isoformat(),
                "updated_at": c.updated_at.isoformat(),
            }
            for c in rows
        ],
        "total": len(rows),
        "limit": limit,
        "offset": offset,
    }


@router.post("/conversations", status_code=201)
async def create_conversation(
    payload: CreateConversationRequest,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, object]:
    """Create a new Q&A conversation thread."""
    conv = Conversation(
        project_id=project.id,
        user_id=current_user.id,
        title=payload.title.strip(),
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return {
        "id": str(conv.id),
        "title": conv.title,
        "created_at": conv.created_at.isoformat(),
    }


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a Q&A conversation thread and its messages."""
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.project_id == project.id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(status_code=404, title="Conversation Not Found", detail="Thread not found.")

    await db.delete(conv)
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="qa.thread_deleted",
        target_type="conversation",
        target_id=str(conversation_id),
    )
    await db.commit()


@router.get("/conversations/{conversation_id}/messages")
async def get_conversation_messages(
    conversation_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, object]]:
    """Return ordered messages for an authorized conversation."""
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.project_id == project.id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(status_code=404, title="Conversation Not Found", detail="Thread not found.")
    msgs = (
        (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id, Message.project_id == project.id)
                .order_by(Message.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(m.id),
            "role": m.role,
            "content": m.content,
            "structured_payload": m.structured_payload_json,
            "confidence": m.confidence,
            "is_not_enough_evidence": m.is_not_enough_evidence,
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]


@router.post("/conversations/{conversation_id}/ask")
async def ask_question(
    conversation_id: UUID,
    payload: AskQuestionRequest,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> dict[str, object]:
    """Answer a functional question using retrieved, citation-verified code evidence."""
    await limiter.check(f"ask:{current_user.id}:{project.id}", limit=30, window_seconds=60)
    if project.status != "ready":
        raise AppError(
            status_code=409,
            title="Project Not Ready",
            detail="Run repository ingestion before asking functional questions.",
        )

    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.project_id == project.id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(status_code=404, title="Conversation Not Found", detail="Thread not found.")

    prior = (
        (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id, Message.project_id == project.id)
                .order_by(Message.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    history_lines = [f"{m.role.upper()}: {m.content[:300]}" for m in prior[-6:]]

    answer = await answer_functional_question(
        db,
        project=project,
        user_id=current_user.id,
        question=payload.question.strip(),
        history_lines=history_lines,
        settings=settings,
    )
    if conv.title == "New Functional Thread":
        conv.title = payload.question.strip()[:100]

    _, assistant_msg = await persist_qa_turn(
        db,
        project=project,
        conversation_id=conv.id,
        question=payload.question.strip(),
        answer=answer,
    )
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="qa.question_asked",
        target_type="message",
        target_id=str(assistant_msg.id),
    )
    await db.commit()

    return {
        "message_id": str(assistant_msg.id),
        "answer": answer.model_dump(),
    }


@router.post("/conversations/{conversation_id}/ask/stream")
async def ask_question_stream(
    conversation_id: UUID,
    payload: AskQuestionRequest,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> StreamingResponse:
    """Stream incremental answer chunks followed by verified citations via SSE."""
    await limiter.check(f"ask:{current_user.id}:{project.id}", limit=30, window_seconds=60)
    if project.status != "ready":
        raise AppError(
            status_code=409,
            title="Project Not Ready",
            detail="Run repository ingestion before asking functional questions.",
        )

    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.project_id == project.id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(status_code=404, title="Conversation Not Found", detail="Thread not found.")

    prior = (
        (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id, Message.project_id == project.id)
                .order_by(Message.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    history_lines = [f"{m.role.upper()}: {m.content[:300]}" for m in prior[-6:]]

    answer = await answer_functional_question(
        db,
        project=project,
        user_id=current_user.id,
        question=payload.question.strip(),
        history_lines=history_lines,
        settings=settings,
    )
    if conv.title == "New Functional Thread":
        conv.title = payload.question.strip()[:100]

    _, assistant_msg = await persist_qa_turn(
        db,
        project=project,
        conversation_id=conv.id,
        question=payload.question.strip(),
        answer=answer,
    )
    await record_audit_event(
        db,
        organization_id=current_user.organization_id,
        project_id=project.id,
        actor_user_id=current_user.id,
        action="qa.question_asked",
        target_type="message",
        target_id=str(assistant_msg.id),
    )
    await db.commit()
    answer_text = answer.short_answer
    final_payload = json.dumps(
        {
            "type": "final",
            "message_id": str(assistant_msg.id),
            "answer": answer.model_dump(),
        }
    )
    # Release the DB connection before streaming SSE chunks to the client.
    await db.close()

    async def sse_gen() -> AsyncIterator[str]:
        words = answer_text.split(" ")
        for idx in range(0, len(words), 6):
            chunk = " ".join(words[idx : idx + 6]) + " "
            yield f"data: {json.dumps({'type': 'delta', 'text': chunk})}\n\n"
            await asyncio.sleep(0.01)
        yield f"data: {final_payload}\n\n"

    return StreamingResponse(
        sse_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/messages/{message_id}/dev-questions")
async def get_developer_questions(
    message_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, object]:
    """Generate targeted questions for a developer based on low-confidence parts of an answer."""
    msg = (
        await db.execute(
            select(Message).where(Message.id == message_id, Message.project_id == project.id)
        )
    ).scalar_one_or_none()
    if msg is None or not msg.structured_payload_json:
        raise AppError(
            status_code=404, title="Message Not Found", detail="Answer message not found."
        )
    answer = FinalQAAnswer.model_validate(msg.structured_payload_json)
    return {"questions": generate_developer_questions(answer)}


@router.post("/messages/{message_id}/feedback", status_code=204)
async def submit_feedback(
    message_id: UUID,
    payload: FeedbackRequest,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Record thumbs up/down feedback on an answer for evaluation tracking."""
    msg = (
        await db.execute(
            select(Message).where(Message.id == message_id, Message.project_id == project.id)
        )
    ).scalar_one_or_none()
    if msg is None:
        raise AppError(status_code=404, title="Message Not Found", detail="Message not found.")

    existing = (
        await db.execute(
            select(Feedback).where(
                Feedback.message_id == msg.id, Feedback.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            Feedback(
                project_id=project.id,
                message_id=msg.id,
                user_id=current_user.id,
                rating=payload.rating,
                comment=payload.comment,
            )
        )
    else:
        existing.rating = payload.rating
        existing.comment = payload.comment
    await db.commit()


@router.post("/conversations/{conversation_id}/share")
async def create_share_link(
    conversation_id: UUID,
    project: Annotated[Project, Depends(get_authorized_project)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    """Create a read-only share token for a conversation thread."""
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.project_id == project.id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(status_code=404, title="Conversation Not Found", detail="Thread not found.")
    share_token = conv.share_token
    if not share_token:
        share_token = generate_opaque_token(18)
        conv.share_token = share_token
        await db.commit()
    return {"share_token": share_token}
