"""Pydantic v2 request and response schemas for API v1."""

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Consistent pagination envelope across all list endpoints."""

    items: list[T]
    total: int
    limit: int
    offset: int


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str = "0.1.0"
    checks: dict[str, str] = Field(default_factory=dict)


class VersionResponse(BaseModel):
    """Non-sensitive build, revision, and schema migration metadata."""

    app_version: str
    git_commit: str
    build_date: str
    schema_revision: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class AuthSessionResponse(BaseModel):
    user: UserSummary
    csrf_token: str
    access_token: str | None = None


class AuthPublicConfigResponse(BaseModel):
    demo_mode: bool
    demo_email: str | None = None
    demo_password: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ForgotPasswordResponse(BaseModel):
    message: str


class ResetTokenValidateRequest(BaseModel):
    token: str = Field(min_length=16, max_length=512)


class ResetTokenValidateResponse(BaseModel):
    valid: bool
    message: str


class ResetPasswordConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    new_password: str = Field(min_length=10, max_length=128)


class ResetPasswordConfirmResponse(BaseModel):
    message: str


class AdminResetLinkRequest(BaseModel):
    send_email: bool = True


class AdminResetLinkResponse(BaseModel):
    user_id: UUID
    emailed: bool
    expires_at: datetime
    reset_url: str | None = None


class AdminCreateUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=10, max_length=128)
    role: Literal["admin", "member", "viewer"] = "member"


class AdminUpdateUserRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: Literal["admin", "member", "viewer"] | None = None
    is_active: bool | None = None


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=10, max_length=128)


class SessionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    expires_at: datetime
    user_agent: str | None = None
    ip_address: str | None = None


class RepoValidateRequest(BaseModel):
    provider: Literal["github", "gitlab"]
    repo_url: str = Field(min_length=5, max_length=512)
    branch: str | None = Field(default=None, max_length=128)
    token: str | None = Field(default=None, max_length=512)
    gitlab_base_url: str | None = Field(default=None, max_length=256)


class RepoValidateResponse(BaseModel):
    provider: Literal["github", "gitlab"]
    repo_url: str
    full_name: str
    default_branch: str
    approx_size_kb: int
    is_private: bool
    latest_commit_sha: str | None = None
    message: str


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    provider: Literal["github", "gitlab"]
    repo_url: str = Field(min_length=5, max_length=512)
    branch: str | None = Field(default=None, max_length=128)
    token: str | None = Field(default=None, max_length=512)
    gitlab_base_url: str | None = Field(default=None, max_length=256)
    auto_ingest: bool = True


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    provider: str
    repo_url: str
    gitlab_base_url: str | None = None
    default_branch: str
    analyzed_commit_sha: str | None = None
    analyzed_at: datetime | None = None
    status: str
    module_count: int
    rule_count: int
    commits_behind: int | None = None
    brief_json: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ProjectMemberResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    full_name: str
    role: str
    granted_at: datetime


class ProjectMemberAssignRequest(BaseModel):
    user_id: UUID


class IngestionStageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    stage_name: str
    stage_order: int
    status: str
    attempt_count: int
    duration_ms: int | None = None
    detail_message: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class IngestionRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    branch: str
    commit_sha: str | None = None
    status: str
    error_message: str | None = None
    stats_json: dict[str, Any] | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    stages: list[IngestionStageResponse] = Field(default_factory=list)


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None = None
    actor_user_id: UUID | None = None
    action: str
    target_type: str
    target_id: str | None = None
    ip_address: str | None = None
    details_json: dict[str, Any] | None = None
    created_at: datetime


class LLMUsageSummaryResponse(BaseModel):
    total_calls: int
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: float
    cache_hits: int
    by_project: list[dict[str, Any]]
