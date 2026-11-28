# Deployment sequence

The release candidate stays local until the GitHub, hosting, database, backend, frontend and release approvals are granted individually.

```mermaid
flowchart LR
  U[Browser] --> V[Frontend and same-origin API proxy]
  V --> A[One FastAPI worker]
  A --> N[Neon PostgreSQL over verified TLS]
  A --> D[Persistent PDF and FAISS volume]
  A --> M[MiniLM and Tesseract in the image]
  A --> G[Gemini]
```

## Local Docker release rehearsal

On a Windows host without WSL, install WSL 2 with `wsl --install` from an elevated terminal and restart if prompted. Install Docker Desktop with the WSL 2 backend and confirm `docker version` and `docker compose version`. These host changes are outside the workspace. [Docker Desktop installation](https://docs.docker.com/desktop/setup/install/windows-install/)

Run from the project root. The generated values live in the current terminal. The database, original PDFs and indexes live in isolated named volumes, and the only exposed port is loopback 5180.

```powershell
$env:POSTGRES_PASSWORD = .\.venv\Scripts\python.exe -c "import secrets;print(secrets.token_hex(24))"
$env:JWT_SECRET_KEY = .\.venv\Scripts\python.exe -c "import secrets;print(secrets.token_urlsafe(48))"
docker compose config --quiet
docker compose build
docker compose up -d --wait --wait-timeout 120
Invoke-RestMethod http://127.0.0.1:5180/ready
Get-Content scripts/container-smoke.py -Raw | docker compose exec -T backend python -
docker compose restart backend
docker compose up -d --wait --wait-timeout 120
Get-Content scripts/container-smoke.py -Raw | docker compose exec -T backend python - --verify-existing
docker compose stats --no-stream
docker compose down
```

Keep the same database password on subsequent starts for the same volume. Store it in the ignored `.env.compose` if needed and pass `--env-file .env.compose` with each Compose command. The synthetic smoke script expects a fresh smoke user for its first run. Keep existing volumes when stopping the local stack. Set `GEMINI_API_KEY` in the terminal or ignored environment file for an approved synthetic live check.

## Staged cloud rollout

1. After GitHub approval, create an empty repository named AskMyDocs with the approved visibility. Review the three local-only signup changes separately. Add the new repository as `origin`, push the committed branch with `git push -u origin master`, then check the CI jobs before any release. No GitHub remote is currently configured.
2. After cloud database approval, create a fresh Neon project and database in a region near the backend. Copy the direct connection URL into the backend dashboard or a temporary shell environment. Use `sslmode=verify-full&sslrootcert=system` with the Linux container. Apply the existing migration from one maintenance job, then run `alembic current` and `alembic check`. [Neon connection documentation](https://neon.com/docs/connect/connect-from-any-app)
3. After backend deployment approval, build from the `backend/` Docker context. Attach one persistent disk at `/data`, with subdirectories writable by UID 10001. Set the production variables, use one worker, use `/ready` as the readiness target, and keep deployment automation disabled. Verify HTTPS and both health checks from the approved endpoint.
4. After frontend deployment approval, configure the Vercel project with root `frontend`, Vite preset, `npm ci`, `npm run build`, and output `dist`. Generate `frontend/vercel.json` locally with `scripts/prepare-vercel.ps1 -BackendOrigin <approved-HTTPS-origin>`. It is ignored until explicitly reviewed and added to an approved deployment artifact. Approve either a CLI deployment using that local config or the Git change required for a Git-integrated deployment. Configure the exact frontend origin on the backend.
5. Run the [production checklist](production-verification.md), then request approval to publish the release. The candidate reports version `1.0.0rc1`. Publish `v1.0.0` only after verification and release approval.

The Vercel rewrite keeps browser API calls same-origin with host-only cookies. Its external proxy has a 120-second limit. Verify that the largest permitted upload, OCR, SSE and exports work through the proxy before public release. If they do not, use a provider-approved same-origin frontend and reverse proxy on the backend host or a same-site hostname arrangement with additional authentication verification. [Vercel rewrites](https://vercel.com/docs/routing/rewrites) · [Vercel limits](https://vercel.com/docs/limits)

## Budget gate

The INR 0 requirement supersedes previous paid hosting comparisons. Follow the [mandatory zero-budget release gate](hosting.md#mandatory-zero-budget-release-gate) before provisioning. OCI Always Free and the proposed free HTTPS routing must both pass verification; keep existing external approval checkpoints.
