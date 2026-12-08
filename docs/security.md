# Security Architecture and Threat Model

This document details the STRIDE threat model, data privacy boundaries, credential encryption, and key rotation procedures. It is written for security reviewers and administrators.

## STRIDE Threat Model

| Category | Threat | Mitigation in Code |
| --- | --- | --- |
| **Spoofing** | Password brute-force, stolen JWT/session | Argon2id password hashing; exponential lockout backoff (`login_max_failed_attempts`); 15-min JWT + rotating refresh family that revokes entire family on reuse (`app/api/v1/auth.py`). |
| **Tampering** | CSRF on cookie mutations; tampered citations | Double-submit `sw_csrf_token` + `X-CSRF-Token` constant-time verification (`app/core/csrf.py`); programmatic `CitationVerifier` (`app/answers/verifier.py`). |
| **Repudiation** | Unattributed access grants or project deletions | `audit_log` records logins, failures, user edits, project connect/delete, access grants/revokes, questions asked, impact runs, and document downloads (`app/services/audit_service.py`). |
| **Information Disclosure** | Cross-tenant leakage; PAT token exposure; `.env` exfiltration | `get_authorized_project` verifies `organization_id` + `ProjectMember` before every project-scoped query; `WHERE project_id = :pid` on all vector/FTS/graph queries; MultiFernet PAT encryption; `.env*`/key file skip + regex secret redaction; structlog key scrubbing. |
| **Denial of Service** | Giant repo clone; LLM cost exhaustion; stuck jobs | `MAX_REPO_SIZE_MB`, `MAX_REPO_FILES`, `MAX_FILE_SIZE_BYTES`, clone timeout, sliding-window rate limits on login/ingest/ask/impact/docgen, daily/monthly USD spend caps (`check_llm_budgets`). |
| **Elevation of Privilege** | SSRF via repo URL; prompt injection in code comments; path traversal | `validate_repo_url` enforces `https://`, `ALLOWED_GIT_HOSTS`, and DNS resolution rejecting private/loopback/link-local IPs; `<untrusted_repo_data>` prompt isolation + no write/network agent tools; `safe_resolve_child` traversal guard; server-side `require_admin` / `require_non_viewer`. |

## Data Privacy & What Is Sent to the LLM Provider

- **Never sent**: Repository Personal Access Tokens (PATs), user passwords, session tokens, `.env*` files, `*.pem`/`*.key` certificates, binaries, or strings matching AWS/GitHub/GitLab/Anthropic/OpenAI/Bearer/DB-credential patterns (scrubbed by `redact_secrets`).
- **Sent during ingestion & Q&A**: Filtered source code chunks (with redacted secrets), symbol names, module structure, and user functional questions.
- **Zero-data-retention / self-hosted option**: Switch `LLM_PROVIDER=openai` and set `OPENAI_BASE_URL=https://your-internal-vllm-or-ollama/v1` (with `EMBEDDING_PROVIDER=openai`) in `.env` so zero code leaves your network boundary.

## Credential Encryption & Key Rotation Procedure

Repository PATs are encrypted using `cryptography.fernet.MultiFernet` (`app/core/security.py`):

1. Generate a new Fernet key:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
2. Move the current `TOKEN_ENCRYPTION_KEY` into `TOKEN_ENCRYPTION_PREVIOUS_KEYS` (comma-separated) and set `TOKEN_ENCRYPTION_KEY` to the new key.
3. Restart API and Worker processes. Existing tokens decrypt transparently via `MultiFernet`.
4. Re-encrypt all rows in `repo_credentials` using `TokenEncryptor.from_settings(settings).rotate(ciphertext)`, then remove the retired key from `TOKEN_ENCRYPTION_PREVIOUS_KEYS`.

## Password Recovery Security Controls

- **Zero account enumeration**: `POST /api/v1/auth/forgot-password` returns an identical response body regardless of whether the address exists and equalizes execution duration.
- **Token storage & single use**: Reset tokens use 32-byte `secrets.token_urlsafe`, are hashed with SHA-256 before database storage (`password_reset_tokens`), expire in 30 minutes (`PASSWORD_RESET_TOKEN_TTL_MINUTES`), and invalidate prior unused tokens when re-issued.
- **Transport & browser privacy**: Production refuses `EMAIL_PROVIDER=console`. `/reset-password` returns `Referrer-Policy: no-referrer` and `Cache-Control: no-store`, and strips `?token=` from browser history via `window.history.replaceState`.
- **Rate limits & session revocation**: Requests are throttled by IP (`20/hr`) and email (`5/hr`). Completing a reset revokes all active `sessions` rows immediately, clears login lockouts, checks a common breached-password list plus email similarity, and emits `auth.password_reset_completed`.
