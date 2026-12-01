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

## Current cloud rollout

Follow the [Hostless Free release runbook](hostless-release.md) for approval checkpoints, the production commit, Neon migrations, private Supabase Storage, Docker sizing, Vercel and the live smoke checks.

The existing GitHub repository uses `main`. The selected backend runs one instance at 0.5 vCPU and 1 GiB with no attached disk or extra resources. The Vercel rewrite keeps browser API calls same-origin with host-only cookies. Verify uploads and streaming through the approved Vercel URL within its 120-second proxy window. [Vercel rewrites](https://vercel.com/docs/routing/rewrites) · [Vercel limits](https://vercel.com/docs/limits)

## Budget gate

Use only the reviewed free services. Hostless's zero spending-limit value disables the limit, and a card-free account can still incur charges for paid resources. Keep paid scaling, disks, review apps, workers and add-ons off. Confirm INR 0.00 before and after the live smoke check. [Hostless spending limits](https://docs.hostless.cloud/billing/paymentmethods)
