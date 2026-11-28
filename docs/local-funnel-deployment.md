# Card-free deployment feasibility and local hosting runbook

Checked 28 November 2026. This plan uses existing hardware and recurring free tiers. It does not cover electricity, an internet connection, or uptime while the computer is asleep, off, or disconnected. Keep Vercel and Tailscale on their personal plans. System software and public setup remain pending. The only new model artifacts and the Python wheel used for the synthetic verification live in an ignored workspace directory.

## Cloud options checked

| Provider | Recurring free compute and execution | Persistent storage and result |
| --- | --- | --- |
| Northflank Developer Sandbox | No card. Up to $20/month in resources, two Docker services, two jobs with one active run per free job, and one database. Web services are advertised as always on. The public compute API returned 0.2 vCPU/512 MB at $5.40/month, 0.5 vCPU/1 GB at $12/month, and 1 vCPU/2 GB at $24/month. The pricing table marks Sandbox compute as limited and the deploy guide requires upgrading to scale. | Northflank lists ephemeral storage as free and NVMe at $0.11657/GiB/month. The public pages do not establish that a card-free Sandbox permits the 0.5 vCPU/1 GB plan and an attached durable service volume within the allowance. The $12 list price alone does not prove eligibility. Sandbox-specific web-request caps and OCR timing at that CPU share remain unverified. [Pricing](https://northflank.com/pricing) · [Compute and quotas](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas) · [Public catalog](https://api.northflank.com/v1/plans) · [Deploy guide](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code) |
| Hostless | Advertises card-free, always-on apps. The documented shared pool is 0.5 vCPU and 1 GiB RAM. The app overview states no process execution timeout. | Its documented shared 512 MiB allowance is database storage. The docs distinguish this from temporary app disk and billable volumes/object storage. There is no verified free durable app mount for the current PDFs and FAISS setup. [Free entitlement](https://docs.hostless.cloud/plans/limits) · [App lifecycle](https://docs.hostless.cloud/app/overview) |
| Railway Free | No card, $1 monthly allowance, services sleep when idle, 1 vCPU/0.5 GB RAM per service. Ignore the one-off trial. | Up to 0.5 GB volume and 1 GB ephemeral disk. The memory cap is below the existing engine's measured OCR-inclusive peak. The $1 allowance cannot be treated as continuous active compute. [Plan limits](https://docs.railway.com/pricing/plans) · [Pricing FAQ](https://docs.railway.com/pricing/faqs) |
| Koyeb Free | 0.1 vCPU, 512 MB RAM and a 2 GB SSD; scales down after an idle hour. The billing FAQ requires card verification. | Free instances cannot attach volumes. Its CPU/memory envelope also matches the failed OCR profile. [Instances](https://www.koyeb.com/docs/reference/instances) · [Billing FAQ](https://www.koyeb.com/docs/faqs/pricing) |
| Hugging Face Spaces | CPU Basic is 2 vCPUs and 16 GB, but creating a Docker or Gradio Space on CPU Basic requires a subscription. | The included 50 GB is ephemeral. Static Spaces cannot run this backend. [Spaces overview](https://huggingface.co/docs/hub/spaces-overview) |
| Google Cloud Run | Free usage allowances require an active Cloud Billing account. Excluded at the billing gate. | The existing persistence design would still require external storage. [Google Cloud Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features) · [Cloud Run pricing](https://cloud.google.com/run/pricing) |

No cloud option in this check verifies every requirement for a recurring, card-free deployment of the current workload. Ask Northflank for written confirmation of the exact free Docker service shape, durable mount entitlement, monthly pool behavior, and inbound request timeout before treating it as an alternative. Its BYOC plan requires separate compute. For capacity planning, [the existing Linux reference](render-free-evaluation.md) used 2 CPUs and 2 GiB. The current PyTorch pipeline peaked at 591.83 MiB, indexed the two concurrent scans in 22.53–43.08 seconds per scan, and recognized 24/24 raster pages. At 0.1 CPU all three encoders recognized 0/12 before timeouts. No Render workload was rerun.

## Recommended path

Use the current PyTorch Linux container in WSL2 on the existing Windows PC. Keep the model revision, FAISS format, PDF processing and OCR unchanged. Windows hosts the free Tailscale client and terminates HTTPS at an assigned `*.ts.net` hostname. A loopback-only gateway forwards the app API to the container. Vercel Hobby serves the static React site and rewrites same-origin API requests to that gateway. GitHub Actions continues to run CI. This is a personal demo deployment, and the PC must remain awake and online. [Vercel Hobby terms and limits](https://vercel.com/docs/plans/hobby) · [Funnel restrictions](https://tailscale.com/docs/features/tailscale-funnel) · [WSL networking](https://learn.microsoft.com/windows/wsl/networking)

For the first isolated demo, prefer **Neon Free**, subject to a separate approval. Its official plans list 1 GB of database storage per project and 100 CU-hours per project per month. Auto-suspend keeps idle test periods from using compute. PostgreSQL will store document metadata and chunks, users, conversations, citations and sessions, so use a fresh demonstration database with synthetic data only. PDF binaries and FAISS stay in persistent local directories. Production settings already require PostgreSQL hostname verification with `sslmode=verify-full`. Neon supplies that without changing the app or increasing the reachability of the Windows PostgreSQL service. A private PostgreSQL instance is viable if the demo must keep conversation and extracted text on this PC. In that case use a separate database on the isolated Docker network, configure a certificate matching its internal hostname and trust its CA in the app container. Test that invalid certificates fail closed. Keep the existing Windows database bound to loopback and separate from the public demo. Gemini Free can receive selected excerpts when answering. Test and demonstrate with synthetic content. Do not import the existing Windows database, PDFs or FAISS indexes. [Neon plans](https://neon.com/docs/introduction/plans) · [Production settings](production-configuration.md)

### Why WSL2 remains the release path

The native Windows venv can load the application dependencies for local tests, but the previous real-embedding run hit WinError 4551. Code Integrity event 3077 and its correlated signature events identified the enforced `VerifiedAndReputableDesktop` policy and unsigned `torch_python.dll`. During this preflight the DLL still reported `NotSigned`. Keep the policy in place. A vendor-signed build or one cleared by the authorized device administrator would need a fresh host smoke test. [Local diagnosis](troubleshooting.md) · [Microsoft App Control event guidance](https://learn.microsoft.com/windows/apps/develop/smart-app-control/test-your-app-with-smart-app-control)

The signed Windows ONNX Runtime 1.23.2 binary **did** load on this PC. In an ignored workspace directory, the pinned FP32 MiniLM graph and tokenizer emitted normalized 384-dimensional vectors on the CPU. Three synthetic queries returned their intended FAISS top hit. The first session and three document embeddings took **638.3 ms**; one warm batch of three query embeddings took **22.6 ms**. This was a synthetic native smoke test. The earlier Linux reference compared indexes built separately with each implementation, where FP32 matched the PyTorch per-case metrics. A migration still needs two-direction testing with existing-format PyTorch vectors and ONNX queries (and the reverse), near-tie rankings, restart/recovery, a Windows OCR/API smoke, and the original 17/17 and page 1–2 citation checks before any switch. Keep the default engine and stored vectors. WSL2 is currently uninstalled and neither Docker nor Tailscale is on PATH. Linux CI has already passed real MiniLM, Docker smoke, OCR and restart checks. Windows reported an active hypervisor and running virtualization-based security, so leave firmware and Windows security settings alone. This Windows 11 PC reported 8 physical cores, 12 logical processors, 7.7 GiB usable RAM and 0.8 GiB available at the time of the check. Treat the 2 GiB Linux reference as a rehearsal profile. Close unneeded apps before the rehearsal and measure Windows available memory, WSL and Docker use with an OCR upload running. Keep the demo closed if the host regularly runs out of headroom. [Reference evaluation](render-free-evaluation.md) · [Linux CI](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46165041207)

If native Windows later passes the encoder and persistence checks, the backend can use an ordinary Task Scheduler task under the deployment account. Its executable would be the isolated virtual environment's Python, with arguments `-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log` and a **Start in** directory pointing at the approved backend checkout. Verify protected routes, Secure cookies over the gateway, the native OCR engine and reboot behavior before using that option. The existing venv and real PyTorch encoder remain the development baseline.

## Setup after approval

Each numbered step is a checkpoint. Begin with step 1 only after permission to install WSL2 and Docker Engine for a local-only rehearsal. Wait for separate approval before creating provider resources or serving public requests.

### 1. Set up the local Linux runtime

Open **Windows Terminal as Administrator**. Check the available distributions, then install Ubuntu 24.04 LTS if listed. Restart Windows if prompted. Open Ubuntu from Start once and choose its own Linux username and password.

```powershell
wsl --status
wsl --list --online
wsl --install -d Ubuntu-24.04
```

After installation, run these from PowerShell under the account that owns the distro.

```powershell
wsl --list --verbose
wsl -d Ubuntu-24.04 --exec systemctl is-system-running
```

Verify Ubuntu reports WSL version 2. If systemd is unavailable, use Microsoft's guide to enable it for this distro, preserving other WSL settings. In Ubuntu follow Docker's **Install using the apt repository** section, using its official signing key. Use `sudo` for Docker commands. Docker Desktop is unnecessary for this path.

```bash
sudo systemctl enable --now docker
sudo docker run --rm hello-world
```

Keep WSL's default NAT mode. Do not configure Windows port forwarding or open a firewall inbound port for the application. Check that Windows can reach the Linux loopback listener after starting the local listener and that another LAN device cannot reach it by the Windows LAN IP. [Microsoft install](https://learn.microsoft.com/windows/wsl/install) · [Microsoft systemd](https://learn.microsoft.com/windows/wsl/systemd) · [Docker Engine for Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

### 2. Rehearse locally before creating a cloud database

In Ubuntu, clone the public repository into the Linux filesystem. Use a reviewed release commit that passed Linux CI for the real model, OCR and Docker smoke. The example pins the existing verified release and leaves the Windows checkout and signup changes separate.

```bash
git clone https://github.com/HariNaik-bit/AskMyDocs.git ~/askmydocs-release
cd ~/askmydocs-release
git switch --detach 4ab6f2a
umask 077
printf 'POSTGRES_PASSWORD=%s\nJWT_SECRET_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 48)" > .env
sudo docker compose -p askmydocs-rehearsal --env-file .env config --quiet
sudo docker compose -p askmydocs-rehearsal --env-file .env up -d --build --wait --wait-timeout 120
sudo docker compose -p askmydocs-rehearsal --env-file .env exec -T backend python - < scripts/container-smoke.py
sudo docker compose -p askmydocs-rehearsal --env-file .env restart backend
sudo docker compose -p askmydocs-rehearsal --env-file .env up -d --wait --wait-timeout 120
sudo docker compose -p askmydocs-rehearsal --env-file .env exec -T backend python - --verify-existing < scripts/container-smoke.py
sudo docker compose -p askmydocs-rehearsal --env-file .env stats --no-stream
```

Run the first smoke once in a fresh Compose project. Use its existing-data mode for subsequent runs. Open `http://127.0.0.1:5180/` from Windows. This rehearsal uses an unexposed local PostgreSQL container, the current PyTorch encoder and real Tesseract. It proves the local path without a Gemini call, external database or tunnel. To free capacity afterwards, use `sudo docker compose -p askmydocs-rehearsal --env-file .env down`. The named test volumes persist.

### 3. Prepare the separate production-mode demo

Only continue here after the local rehearsal and the relevant approval. The production-mode container uses its own resources, separate from the preceding Compose project and the Windows workspace data.

```bash
cd ~/askmydocs-release
sudo docker build -t askmydocs-local:4ab6f2a backend
umask 077
mkdir -p "$HOME/askmydocs-demo"
sudo install -d -m 0700 -o 10001 -g 10001 "$HOME/askmydocs-demo/pdf" "$HOME/askmydocs-demo/faiss"
```

The directories hold persistent local data. Make backups together with the PostgreSQL database, with the app stopped to get a consistent point in time. Include configuration secrets separately in a protected backup. Keep the demonstration directory off OneDrive and out of the Git clone. Do not point it at an existing workspace PDF or FAISS folder.

After approval to create the database, choose **Free** in Neon, create an empty project, and copy its direct PostgreSQL connection string from **Connect**. In Ubuntu use `nano "$HOME/askmydocs-demo/.env"` to create a restricted backend-only file outside the checkout. For a local production-mode rehearsal use a placeholder HTTPS origin. Replace it with the approved Vercel origin before public verification. Preserve the current Gemini configuration and use a key attached to a project confirmed in AI Studio to be on its free tier. Paste credentials directly into the private editor. Do not type them into command arguments, Git, browser screenshots, or Vercel frontend settings.

```dotenv
APP_ENV=production
PORT=8000
DATABASE_URL=postgresql://USER:PASSWORD@NEON_HOST/DATABASE?sslmode=verify-full&sslrootcert=system
GEMINI_API_KEY=PASTE_FREE_TIER_KEY_IN_PRIVATE_EDITOR
GEMINI_MODEL=gemini-3.5-flash-lite
REFRESH_COOKIE_SECURE=true
CORS_ORIGINS=["https://replace-with-approved-frontend.vercel.app"]
TRUSTED_HOSTS=["localhost","127.0.0.1"]
PDF_STORAGE_PATH=/data/pdf
FAISS_STORAGE_PATH=/data/faiss
OCR_ENABLED=true
CONCURRENT_UPLOADS=1
AI_REQUESTS_PER_MINUTE=1
AI_REQUESTS_GLOBAL_PER_MINUTE=1
```

Set a stable, independent demo JWT secret directly in the restricted file without printing it. Check the key is absent before appending and retain it across restarts. The two rate values are starting values for a supervised demo, subject to the project quotas in step 6.

```bash
chmod 600 "$HOME/askmydocs-demo/.env"
if ! grep -q '^JWT_SECRET_KEY=' "$HOME/askmydocs-demo/.env"; then
  printf '\nJWT_SECRET_KEY=%s\n' "$(openssl rand -hex 48)" >> "$HOME/askmydocs-demo/.env"
fi
sudo docker network create askmydocs-demo
sudo docker run --rm --network askmydocs-demo \
  --env-file "$HOME/askmydocs-demo/.env" --entrypoint python \
  askmydocs-local:4ab6f2a -m alembic upgrade head
```

Use the following as the reviewed launch template. The backend itself has no published port. Start its gateway to test it locally in Windows. Override the image's recurring database readiness probe with liveness so that polling does not keep Neon active. Check `/ready` by hand before and after the smoke only.

```bash
sudo docker run -d --name askmydocs-api --network askmydocs-demo \
  --restart unless-stopped --memory 2g --cpus 2 \
  --log-opt max-size=10m --log-opt max-file=3 \
  --env-file "$HOME/askmydocs-demo/.env" \
  --mount "type=bind,src=$HOME/askmydocs-demo/pdf,dst=/data/pdf" \
  --mount "type=bind,src=$HOME/askmydocs-demo/faiss,dst=/data/faiss" \
  --health-cmd 'python -c "import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:8000/health\", timeout=5)"' \
  askmydocs-local:4ab6f2a
```

Save this gateway config as `~/askmydocs-demo/gateway.conf` in Ubuntu. It permits app requests and liveness, has no access log, does not buffer SSE, and does not proxy Swagger or readiness. Its 11 MiB cap leaves room for multipart overhead around the app's 10 MiB PDF limit.

```nginx
server {
    listen 8080;
    server_name _;
    access_log off;
    client_max_body_size 11m;
    resolver 127.0.0.11 valid=10s ipv6=off;

    location ~ ^/(api/|health$) {
        set $api_upstream askmydocs-api:8000;
        proxy_pass http://$api_upstream;
        proxy_http_version 1.1;
        proxy_set_header Host localhost;
        proxy_set_header Connection "";
        proxy_set_header X-Forwarded-For "";
        proxy_request_buffering off;
        proxy_buffering off;
        proxy_read_timeout 120s;
    }

    location / {
        return 404;
    }
}
```

```bash
chmod 644 "$HOME/askmydocs-demo/gateway.conf"
sudo docker run -d --name askmydocs-gateway --network askmydocs-demo \
  --restart unless-stopped --log-opt max-size=10m --log-opt max-file=3 \
  -p 127.0.0.1:8000:8080 \
  --mount "type=bind,src=$HOME/askmydocs-demo/gateway.conf,dst=/etc/nginx/conf.d/default.conf,readonly" \
  nginx:stable-alpine
sudo docker exec askmydocs-api python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=10).status)"
```

In Windows PowerShell, test the loopback gateway before enabling Tailscale. `/api/documents` must return 401, `/docs` must return 404, and `Get-NetTCPConnection` should show only a loopback bind, if it reports the WSL listener. Resolve any conflict before changing an existing process or using another port.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
curl.exe -i http://127.0.0.1:8000/api/documents
curl.exe -i http://127.0.0.1:8000/docs
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
```

### 4. Verify automatic startup and recovery

Docker's restart policy covers process exit and daemon restart. A health check reports an unhealthy process; Docker alone does not restart an unhealthy-but-running container. Keep the PC awake when serving. Use Task Scheduler to keep the WSL instance running and restart its startup task if it exits with an error. Microsoft notes that systemd services alone do not keep a WSL instance alive.

1. Open **Task Scheduler → Create Task**. Name it `AskMyDocs WSL`. Select the Windows account that owns Ubuntu. Select **Run whether user is logged on or not** and use that Windows account's password when prompted. Use its actual password, not a Windows Hello PIN. Use normal privileges.
2. Add an **At startup** trigger with a 30-second delay. Add a **Start a program** action using `C:\Windows\System32\wsl.exe` as the program and `-d Ubuntu-24.04 --exec /usr/bin/sleep infinity` as arguments.
3. Allow the task to run on AC power as appropriate for this PC. Enable restart on failure every minute, up to three attempts. Disable **Stop the task if it runs longer than** and select **Do not start a new instance** when already running.
4. Test **Run** once in Task Scheduler. Reboot and test from another device only after public rollout is separately approved. Verify Windows can start the distro before interactive sign-in. If Windows will only allow logon startup on this host, document that limit and use supervised demo sessions.
5. In a synthetic rehearsal, stop the API process once to confirm Docker restarts it. Verify `/health`, `/ready`, a saved conversation, a PDF preview and semantic search. Recover a hung process with `sudo docker restart askmydocs-api askmydocs-gateway` after checking safe logs. Confirm no second backend shares the same demo storage.

### 5. Enable public HTTPS and Vercel only after approval

Download the official Windows Tailscale installer and sign in to a **Personal** tailnet. In Tailscale enable MagicDNS and HTTPS certificates. Use the Funnel authorization prompt to permit Funnel on this demo node only. The generated device name becomes publicly discoverable; choose a nonpersonal node name. From elevated PowerShell, set unattended mode and verify localhost again. Start Funnel in the background for reboot persistence. The public endpoint is internet-accessible and does not require a Tailscale account from visitors. It uses HTTPS on 443 and has a provider-controlled bandwidth limit. [Windows install](https://tailscale.com/docs/install/windows) · [Unattended mode](https://tailscale.com/docs/how-to/run-unattended) · [Funnel CLI](https://tailscale.com/docs/reference/tailscale-cli/funnel) · [Personal tier](https://tailscale.com/pricing)

```powershell
tailscale up --unattended
Invoke-RestMethod http://127.0.0.1:8000/health
tailscale funnel --bg --https=443 http://127.0.0.1:8000
tailscale funnel status
```

On Vercel select **Hobby** and **Vite**, build command `npm run build` and output directory `dist`. When importing the whole Git repository, set root directory to `frontend`. For the CLI-only path below, leave the root setting at its default because the CLI is run from `frontend`. Get the exact generated frontend host and use it for `CORS_ORIGINS` in the demo environment. Recreate the API container with the updated environment and restart its gateway. Use a clean Windows release checkout and replace the example origin in this command with the exact HTTPS URL shown by Funnel. The existing script intentionally ignores `frontend/vercel.json` in Git and adds `/ready` in the generic template. Remove that rewrite for this perimeter, which has no public readiness route. Inspect the file before deploying through an approved Vercel CLI build or Git flow. Do not put a Vercel Function in the PDF or chat path.

```powershell
.\scripts\prepare-vercel.ps1 -BackendOrigin 'https://YOUR-NODE.YOUR-TAILNET.ts.net'
$vercelConfig = Get-Content frontend/vercel.json -Raw | ConvertFrom-Json
$vercelConfig.rewrites = @($vercelConfig.rewrites | Where-Object source -ne '/ready')
[IO.File]::WriteAllText((Resolve-Path frontend/vercel.json).Path, ($vercelConfig | ConvertTo-Json -Depth 8))
```

To publish the reviewed local configuration without committing the Funnel hostname, link the approved Hobby project using the Vercel CLI. Run the publication command only after approval to expose the app.

```powershell
Push-Location frontend
try {
    npx vercel link
    npx vercel --prod
} finally {
    Pop-Location
}
```

External-destination rewrites carry the browser's same-origin `/api` requests and preserve the app's cookie model if headers make the round trip. The app issues a host-only Secure, HttpOnly, SameSite=Lax refresh cookie scoped to `/api/auth`, uses an explicit CSRF header, and keeps private API responses `no-store`. Avoid changing cookies to cross-site or opening CORS. Vercel documents a 120-second external origin timeout. Its 4.5 MB function payload cap applies to Functions. The exact upload size and SSE behavior through Funnel plus an external rewrite still need testing. [Vercel rewrites](https://vercel.com/docs/routing/rewrites) · [Vercel limits](https://vercel.com/docs/limits) · [Function-specific payload limits](https://vercel.com/docs/errors/function_payload_too_large)

### 6. Public release gate and shutdown

Use synthetic one-page, raster and mixed PDFs, including a valid upload near 10 MiB and a worst-case 12-page OCR upload. Time uploading, OCR completion and the first and final chat stream events from the actual Vercel origin. Verify no event buffering, retried turns do not duplicate, the refresh cookie stays scoped and rotation survives a page reload, foreign-origin refresh fails, unauthenticated and cross-user previews/downloads are denied, and owner PDF pages/citations and conversation exports work. Check `/docs` and `/ready` are still blocked through Funnel, no port is LAN-accessible, and DB/PDF/FAISS remain consistent after restart. If an in-limit PDF cannot complete within the rewrite timeout, hold the release and add authenticated asynchronous intake or another same-origin transport that preserves the full limit and security controls.

Read the project's live RPM, TPM and RPD in Google AI Studio. One AskMyDocs request can use up to `AGENT_MAX_CALLS=6` provider calls. Budget for that multiplier, other users of the existing project and a safety margin. Start with `AI_REQUESTS_PER_MINUTE=1`, `AI_REQUESTS_GLOBAL_PER_MINUTE=1` and one upload slot only if the active Gemini limits permit it. Keep provider billing off. Current app limits are process-local per-minute controls and restart resets them. They do not enforce the daily/token budget. Keep the demo supervised with synthetic accounts until a shared daily counter and signup abuse controls are verified for unattended public traffic. Preserve authorization on every private request, and expect proxy IP-based auth throttles to be shared until trusted proxy attribution is tested. Do not trust arbitrary client forwarding headers. Verify the app returns bounded 429s and recovers; no need to exhaust real quota. [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Gemini Free Tier terms and pricing](https://ai.google.dev/gemini-api/docs/pricing)

When a check fails or the demo ends, use `tailscale funnel --bg --https=443 http://127.0.0.1:8000 off` from PowerShell and check `tailscale funnel status`. Turn off the Vercel proxy if desired after removing Funnel. The database and all mounted data can remain intact. Never reset the existing Windows database or copy private workspace files into the demo.

## Next approval

Approve **only** WSL2/Ubuntu and Docker Engine installation and a local-only synthetic verification on this PC. Separately approve any fresh Neon Free project, installation and account setup for Tailscale, and Vercel/Funnel public exposure after local checks pass.
