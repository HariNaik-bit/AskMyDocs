# Production configuration

| Setting | Cloud value |
| --- | --- |
| APP_ENV | production |
| PORT | Port injected by the provider, default 8000 |
| DATABASE_URL | New approved Neon PostgreSQL URL with `sslmode=verify-full&sslrootcert=system` |
| GEMINI_API_KEY | Existing or separately scoped key stored in backend dashboard |
| GEMINI_MODEL | gemini-3.5-flash-lite |
| JWT_SECRET_KEY | Stable unpredictable secret with at least 43 characters |
| REFRESH_COOKIE_SECURE | true. Cookie also uses HttpOnly and SameSite=Lax |
| CORS_ORIGINS | JSON array with the exact approved frontend HTTPS origin |
| TRUSTED_HOSTS | JSON array of exact backend and probe hostnames, including 127.0.0.1 for the image's local probe |
| PDF_STORAGE_PATH / FAISS_STORAGE_PATH | /data/pdf and /data/faiss on the mounted data volume |
| PDF_STORAGE_BACKEND | Defaults to local. Set to supabase to store new PDFs in the configured private bucket |
| SUPABASE_STORAGE_URL / SUPABASE_STORAGE_BUCKET / SUPABASE_STORAGE_KEY | Set together for the Supabase project and private bucket. Keep the server key in backend secrets |
| FAISS_CACHE_ENABLED | Defaults to true. Set to false to reconstruct FAISS from PostgreSQL vectors on an ephemeral backend |
| CONTAINER_HEALTH_PATH | Defaults to /ready in Docker. Use /health for continuous cloud liveness to avoid quota-consuming readiness probes |
| HF_HOME / EMBEDDING_REVISION | Set by the image. MiniLM revision is downloaded at build time |
| MAX_PDF_MB / MAX_PDF_PAGES / OCR_MAX_PAGES | Defaults 10 / 200 / 12. Validate channel limits before increasing |
| AI_REQUESTS_PER_MINUTE / AI_REQUESTS_GLOBAL_PER_MINUTE | Defaults 12 / 30. Hostless release template uses 2 / 4 |
| GEMINI_CALLS_PER_MINUTE / GEMINI_CALLS_PER_DAY | Production-wide budget on provider attempts. Template uses 2 per rolling minute and 10 per rolling 24 hours. Set below verified Gemini quotas |
| CONCURRENT_UPLOADS | 2 by default. Tune after container profiling |
| RUN_MIGRATIONS | Omit for normal production starts. Set to 1 for local Compose only. Run one approved production migration job |

Generate the JWT secret and put the result directly in your backend secret manager using `python -c "import secrets;print(secrets.token_urlsafe(48))"`. Generate separate values for staging and production. The development environment file is preserved. The frontend builds with relative API URLs and contains no Gemini credentials.

SQLAlchemy uses psycopg, a five-connection pool with two overflow connections, pre-ping, a five-second connection and checkout timeout, and five-minute recycling. Use the direct Neon URL for Alembic and administrative backups. For a single worker the same direct endpoint is the simplest initial runtime setup. Evaluate the provider's pooled endpoint before scaling and confirm transactions and connection limits. The Linux TLS trust store is installed in the image.

The application bounds uploads before buffering using a process-wide semaphore. The AI quotas and authentication limits are in-memory and reset on restart. A public multi-instance release requires shared limits. Per-request model calls, model duration and OCR work also have independent bounds.

See [storage and recovery](storage.md) for migration 0004 and backend-only bucket settings. Migration 0005 adds a persistent Gemini budget. Use [the Hostless runtime template](hostless.env.example) and [release instructions](hostless-release.md) for the selected cloud deployment.
