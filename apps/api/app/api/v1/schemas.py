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
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    needs_reindex: bool = False
    reindex_reason: str | None = None
    llm_configured: bool = True
    active_llm_provider: str | None = None
    active_llm_model: str | None = None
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
    llm_provider: str | None = None
    llm_model: str | None = None
    embedding_provider: str | None = None
    embedding_model: str | None = None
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
    by_provider: list[dict[str, Any]] = Field(default_factory=list)


class ModelCapabilitySchema(BaseModel):
    model_id: str
    context_window: int = Field(ge=2048, le=4000000)
    supports_tools: bool = True
    supports_json_mode: bool = True
    supports_streaming: bool = True
    input_price_per_million: float = Field(ge=0.0, le=1000.0)
    output_price_per_million: float = Field(ge=0.0, le=1000.0)
    rpm_limit: int = Field(default=60, ge=1, le=10000)
    tpm_limit: int = Field(default=60000, ge=100, le=10000000)


class ProviderPresetResponse(BaseModel):
    id: str
    name: str
    adapter_kind: str
    base_url: str
    key_help_url: str
    default_bulk_model: str
    default_answer_model: str
    default_embedding_model: str | None = None
    requires_api_key: bool
    is_local: bool
    free_tier_note: str


class ProviderPresetsListResponse(BaseModel):
    last_verified: str
    allow_local_llm: bool
    presets: list[ProviderPresetResponse]
    default_capabilities: list[ModelCapabilitySchema]


class LLMProviderConfigCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    preset: str = Field(min_length=2, max_length=48)
    project_id: UUID | None = None
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    bulk_model: str = Field(min_length=1, max_length=160)
    answer_model: str = Field(min_length=1, max_length=160)
    embedding_provider: str = Field(default="local", min_length=2, max_length=48)
    embedding_model: str = Field(default="local-code-384", min_length=1, max_length=160)
    embedding_dimensions: int = Field(default=384, ge=64, le=3072)
    embedding_base_url: str | None = Field(default=None, max_length=512)
    embedding_api_key: str | None = Field(default=None, max_length=512)
    fallback_preset: str | None = Field(default=None, max_length=48)
    fallback_base_url: str | None = Field(default=None, max_length=512)
    fallback_api_key: str | None = Field(default=None, max_length=512)
    fallback_model: str | None = Field(default=None, max_length=160)
    capabilities: dict[str, dict[str, Any]] | None = None
    is_active: bool = True
    is_default: bool = True


class LLMProviderConfigUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    preset: str | None = Field(default=None, min_length=2, max_length=48)
    project_id: UUID | None = None
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    bulk_model: str | None = Field(default=None, min_length=1, max_length=160)
    answer_model: str | None = Field(default=None, min_length=1, max_length=160)
    embedding_provider: str | None = Field(default=None, min_length=2, max_length=48)
    embedding_model: str | None = Field(default=None, min_length=1, max_length=160)
    embedding_dimensions: int | None = Field(default=None, ge=64, le=3072)
    embedding_base_url: str | None = Field(default=None, max_length=512)
    embedding_api_key: str | None = Field(default=None, max_length=512)
    fallback_preset: str | None = Field(default=None, max_length=48)
    fallback_base_url: str | None = Field(default=None, max_length=512)
    fallback_api_key: str | None = Field(default=None, max_length=512)
    fallback_model: str | None = Field(default=None, max_length=160)
    capabilities: dict[str, dict[str, Any]] | None = None
    is_active: bool | None = None
    is_default: bool | None = None


class LLMProviderConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    project_id: UUID | None = None
    name: str
    preset: str
    base_url: str | None = None
    api_key_last4: str | None = None
    bulk_model: str
    answer_model: str
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int
    embedding_base_url: str | None = None
    embedding_api_key_last4: str | None = None
    fallback_preset: str | None = None
    fallback_base_url: str | None = None
    fallback_api_key_last4: str | None = None
    fallback_model: str | None = None
    capabilities_json: dict[str, Any] | None = None
    is_active: bool
    is_default: bool
    last_tested_at: datetime | None = None
    last_test_status: str | None = None
    last_test_latency_ms: int | None = None
    created_at: datetime
    updated_at: datetime


class LLMProviderTestRequest(BaseModel):
    preset: str = Field(min_length=2, max_length=48)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    model: str = Field(min_length=1, max_length=160)


class LLMProviderTestResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    latency_ms: int
    supports_tools: bool
    supports_json_mode: bool
    message: str


class LLMWorkspaceStatusResponse(BaseModel):
    configured: bool
    source: str
    config_name: str
    provider: str
    bulk_model: str
    answer_model: str
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int
