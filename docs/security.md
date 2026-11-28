# Authentication and isolation

OCR text and document passages are supplied as untrusted evidence. Tool routing uses the current question and explicit controls. The API checks ownership before selecting indexes or exporting conversations. Tool output cannot authorize actions. See the [evidence and prompt injection limits](advanced-rag.md).

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as PostgreSQL
    Browser->>API: Sign in with email and password
    API->>DB: Verify account and store refresh hash
    API-->>Browser: Short-lived JWT and HttpOnly refresh cookie
    Browser->>API: Bearer JWT with a private request
    API->>DB: Validate session and select records by owner
    Browser->>API: Refresh using cookie and session header
    API->>DB: Lock session and rotate refresh hash
    API-->>Browser: New JWT and cookie
    Browser->>API: Sign out
    API->>DB: Revoke session
```

- Passwords are Argon2id hashes. A password change verifies the current password and revokes all active sessions for the user.
- JWTs have a signed issuer, user, session, issue time and expiry. Private requests check the session in PostgreSQL. The frontend holds access tokens in memory and restores them with a refresh cookie.
- Refresh cookies are HttpOnly and SameSite=Lax, with a path limited to the auth endpoints. HTTPS environments must set `REFRESH_COOKIE_SECURE=true`. Mutating session endpoints require the custom session header and reject foreign origins. CORS permits credentials for the configured origins only.
- Authentication limits are in-process and keyed by client address and operation. Use a shared limiter for multiple replicas and configure trusted proxy boundaries before public deployment.
- A missing configured JWT secret is generated and saved to the ignored local signing-key file on first configured startup. Set a backend-managed key in hosted environments. Changing it invalidates access tokens.
- Owner identity comes from the authenticated session, never from request parameters. Every private document, upload status, conversation and preview is scoped to that user. PostgreSQL queries are parameterized. Protected previews use the bearer request and a temporary browser object URL.
- PDF bytes, refresh tokens, password hashes and provider credentials are excluded from normal logs. The UI informs users that questions and retrieved excerpts may be sent to Gemini. Retrieved text remains untrusted and citations require server-side quote verification.
- Phase 3 uses application-level ownership checks. Database row-level security, a distributed limiter, durable upload jobs, and managed file storage are deployment considerations for later work. Refresh rotation works under a row lock. A stale refresh cookie cannot be reused and a concurrent request from another tab may need a fresh sign-in.

## Phase 5 benchmark boundary

Live benchmark inputs are synthetic. User files are excluded from benchmark reports and provider calls. PostgreSQL integration and load verification use a unique test schema with isolated storage. The dashboard bundle contains aggregate metrics only.

## Phase 5.1

See the [dependency audit and remediated tooling versions](dependency-audit.md). Synthetic provider traces are opt-in evaluation artifacts and the dashboard uses aggregate metrics.

## Phase 6

Production startup requires verified PostgreSQL TLS, a stable random JWT secret, Secure cookies and explicit HTTPS origins. A local PostgreSQL test verified secure rotation and rejection of an untrusted origin. See [production settings](production-configuration.md) for process-local limits and approved proxy configuration.
