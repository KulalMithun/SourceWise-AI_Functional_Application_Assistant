# ADR-0006: First-Party Auth with Argon2id, Short-Lived JWTs, Rotating Refresh Cookies, and Double-Submit CSRF

- **Status**: Accepted
- **Date**: 2026-12-07

## Context

Enterprise PM/BA teams require strict project-level RBAC (`Admin`, `Member`, `Viewer`), session revocation ("sign out everywhere"), account lockout on brute-force attempts, and protection against XSS token theft and CSRF on browser-based mutations.

## Decision

Implement first-party authentication using `argon2-cffi` (Argon2id) password hashing, 15-minute JWT access tokens, and opaque 7-day rotating refresh tokens stored hashed (SHA-256) in the `sessions` table. Both tokens are delivered via `httpOnly`, `SameSite`, and `Secure` (in production) cookies, paired with a readable `csrf_token` cookie verified via `X-CSRF-Token` header on state-changing cookie-authenticated requests.

## Consequences

- **Positive**: Access tokens are never exposed to `localStorage`; refresh token reuse invalidates the entire token family; "sign out everywhere" revokes all DB session rows immediately.
- **Negative**: API clients using cookies must send `X-CSRF-Token` on `POST`/`PUT`/`PATCH`/`DELETE` (documented in OpenAPI and handled automatically by the generated frontend client).
