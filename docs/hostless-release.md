# Hostless Free production release

## Eligibility confirmed

On 1 December 2026, the account owner confirmed a recurring shared allowance of **0.5 vCPU, 1 GiB RAM and 512 MiB storage**, no card on file, and recorded spending of **INR 0.00**. Hostless support confirmed that one app can use the full CPU and RAM pool. Compute above the allowance requires a card or credit. Support expects 10 MiB PDF uploads and server-sent events (SSE) to work, confirmed a one-hour HTTPS ingress timeout and said bandwidth is currently unmetered for billing. These are account and support confirmations. AskMyDocs live proxy behavior still needs testing. [Free allowance](https://docs.hostless.cloud/plans/free-tier) · [Docker build settings](https://docs.hostless.cloud/app/configurations)

**Zero in Hostless's spending-limit field turns the limit off.** Support also confirmed that other paid resources can incur charges without a card. Leave payment settings alone and create only the reviewed free app. The documented default “block new paid resources” behavior can leave existing paid usage running. [Payment methods and limits](https://docs.hostless.cloud/billing/paymentmethods)

## Release scope

| Component | Approved design |
| --- | --- |
| Frontend | Vercel Hobby, Vite, public `vercel.app` address, same-origin external rewrites for `/api` |
| Backend | Hostless Free, **one** Docker web instance fixed at **0.5 vCPU and 1024 MiB**, existing Linux PyTorch MiniLM and one Python worker |
| Processing | One shared PDF-processing slot for uploads and reindexing, real Tesseract, 10 MiB uploads |
| Database | Neon Free PostgreSQL over TLS with hostname verification. Migration `0004` adds private object storage metadata and cleanup. Migration `0005` adds the Gemini call budget |
| PDF storage | Supabase Free, private `private-pdfs` bucket, server-only key. Skip the Hostless storage allocation and attach zero disks |
| Vector search | FAISS rebuilt from persisted PostgreSQL vectors. `FAISS_CACHE_ENABLED=false` avoids a persistent disk |
| AI and CI | Dedicated Gemini Free project/key with billing off. GitHub Free standard Actions runners |

The rollout uses synthetic data and two synthetic accounts. Leave private local PDFs, stored vectors and the development database in place. Supabase Free can pause after inactivity and PDF access can be affected until it resumes. [Supabase pausing](https://supabase.com/kb/faqs/platform/free-project-pausing)

## Steps for the approved release

### 1. Publish the reviewed release commit

Get approval for the exact production commit to push to the public repository. Use the approved commit hash explicitly and run the release scan before pushing. Check that the three signup edits are unstaged and that only reviewed code is included. Keep the benchmark branch separate.

```powershell
Set-Location 'C:\Projects\ChatGPT\AskMyDocs'
git status -sb
git log --oneline origin/main..HEAD
git show --stat --oneline APPROVED_COMMIT
git push origin APPROVED_COMMIT:refs/heads/main
```

Run the updated Docker build and smoke checks through GitHub Actions after this approved push. A green historical Docker build covers the benchmark commit, while the new production HEAD still needs container CI. Wait for the current release commit's CI before connecting Hostless to it.

### 2. Set up only the approved Free services

1. Create one **Neon Free** project for AskMyDocs. In **Connect**, choose the direct PostgreSQL URL. Retain the provider hostname and use `sslmode=verify-full&sslrootcert=system` in the URL. If a query string already exists, replace any old `sslmode` and add `sslrootcert` once. Use the direct URL for Alembic and the initial one-worker deployment. Keep it in Hostless secret settings.
2. Create one **Supabase Free** project for storage. In **Storage → New bucket**, create `private-pdfs` with the **Public bucket** switch off, MIME type `application/pdf` and a maximum file size at least **10 MiB**. In **Project Settings → API Keys**, create or select the backend-only secret key. Keep the project origin and key for Hostless. The bucket shouldn't be readable from a browser without AskMyDocs authorization. [Buckets](https://supabase.com/docs/guides/storage/buckets/fundamentals) · [Upload limits](https://supabase.com/docs/guides/storage/uploads/file-limits)
3. Confirm the **Gemini project and model** are on the Free tier in AI Studio. Verify the actual model-specific RPM, RPD and token limits before setting the app cap. Use a dedicated project where possible. Configure a free key in the backend secrets only. [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
4. Set up a **Vercel Hobby** project or approved existing Hobby project, and record its canonical `https://<name>.vercel.app` origin. Use Vite and the `frontend` directory as the project root for a Git import. If deploying from the CLI inside `frontend`, use that folder as the CLI root. Set build command `npm run build` and output `dist`. Establish the exact URL before configuring Hostless CORS. Pause at any card, paid add-on, Pro trial, capacity-credit or upgrade step.

### 3. Configure the Hostless app before creating it

1. In the approved Hostless project select **Create resource → App**. Choose **Docker** and authorize the GitHub connection for **only** the approved repository if needed. Select the green production branch. Set working directory and build context to `/backend`, Dockerfile path to `Dockerfile`, and **Hostless File Path** to `hostless.yaml`. Leave the start-command override empty so the image uses its own startup. Hostless supplies `PORT`.
2. Cross-check the [Hostless manifest](../hostless.yaml) against the form. Set min and max replicas to **1**, min and max CPU to **0.5**, min and max memory to **1024**, **No disk**, and a TCP listener probe. The container uses its internal HTTP `/health` check and public liveness is verified during the smoke test. Skip hosted databases, worker processes, cron jobs, object storage, volumes, extra replicas, extra CPU or RAM, and visitor or other paid add-ons. Disable **Review Apps** and automatic previews for this backend, and leave Hostless endpoint visibility **Public** so Vercel can reach it. AskMyDocs protects private routes with its own authentication. Check the cost breakdown after the app starts, and before and after any future restart or release. Verify that a rolling replacement stays within the free allowance before using it. [Scaling](https://docs.hostless.cloud/app/hostlessfile) · [Review apps](https://docs.hostless.cloud/app/review-apps) · [Endpoint visibility](https://docs.hostless.cloud/app/access)
3. Copy nonsecret runtime values from [the Hostless environment template](hostless.env.example). Set `CORS_ORIGINS` to the exact Vercel HTTPS origin. Set `TRUSTED_HOSTS` to the exact generated Hostless hostname plus loopback. If the generated Hostless hostname is only shown after creation, use loopback only for startup and add the exact hostname via an approved configuration change before the end-to-end test. Never use a wildcard. Submit the database URL, strong JWT secret, Gemini API key and Supabase key via Hostless runtime secrets. Do not provide any of these to the frontend or build commands.
4. Perform the approved migration on the new empty Neon database. From `C:\Projects\ChatGPT\AskMyDocs` use the reviewed commit and its Alembic files. Enter the Neon connection URL via a hidden prompt. This is a one-time database operation, with no local web server. Keep `RUN_MIGRATIONS=0` in the production app afterward.

```powershell
Set-Location 'C:\Projects\ChatGPT\AskMyDocs'
$neon = Read-Host 'Approved Neon Free direct connection URL' -AsSecureString
$previousDatabaseUrl = $env:DATABASE_URL
try {
    $env:DATABASE_URL = [System.Net.NetworkCredential]::new('', $neon).Password
    & .\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Migration failed. Keep deployment pending.' }
    & .\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current
    if ($LASTEXITCODE -ne 0) { throw 'Could not confirm the database revision.' }
} finally {
    if ($null -eq $previousDatabaseUrl) {
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    } else {
        $env:DATABASE_URL = $previousDatabaseUrl
    }
    $neon.Dispose()
    Remove-Variable previousDatabaseUrl
}
```

Verify the reported revision is `0005 (head)`, which includes `0004`. Then select **Create App** only with deployment approval. The create action starts the build. Check Hostless's public HTTPS endpoint at `/health` and run one manual `/ready` check. Keep routine health probes on `/health` to avoid waking Neon or repeatedly calling Supabase.

The active Gemini limits are settings, not estimates of the provider allowance. At the supplied starting values the app allows up to two provider attempts per rolling minute and ten per rolling 24 hours for all users combined. The App stores only reservation IDs and timestamps in PostgreSQL and counts provider attempts even if they time out. Each new attempt requires the quota transaction to succeed. Existing per-user and global request throttles still apply. Lower the provider cap to fit actual quota and any other consumers. Keep paid Gemini billing off.

### 4. Wire Vercel to the approved Hostless URL

In a clean release checkout generate the temporary Vercel config. The script refuses to replace an existing config. Inspect it before deploying. It uses external rewrites through the Vercel router and does not require a Vercel Function.

```powershell
Set-Location 'C:\Projects\ChatGPT\AskMyDocs'
.\scripts\prepare-vercel.ps1 -BackendOrigin 'https://<backend>.hostless.app'
Get-Content -LiteralPath .\frontend\vercel.json
```

Use the approved Hobby project and CLI deployment from a clean `frontend` directory with this generated config present. If the CLI is already installed, use `vercel link` to select the reviewed Hobby project and `vercel deploy --prod` only with publish approval. If using `npx vercel`, use the same command and confirm only the intended project. Choose one method. Ensure the generated config is included in the deployment input and stays outside Git.

### 5. Run the live acceptance gate with synthetic data

Hostless support reported a **one-hour** ingress limit. Requests through Vercel have a **120-second external rewrite limit**. The saved 1 GiB PyTorch benchmark took 53.12 seconds to index the warmed 12-page scan and 8.20 seconds for lazy model initialization. The benchmark excludes browser upload, Hostless ingress, Neon, Supabase and Gemini. The available margin is promising and needs a live cold-path test. The app route accepts a raw `application/pdf` request and waits for indexing before returning HTTP 201. A Vercel Function has separate payload limits. [Vercel external rewrite timeout](https://vercel.com/docs/limits#proxied-request-timeout) · [Vercel rewrites](https://vercel.com/docs/routing/rewrites) · [Benchmark](cloud-resource-benchmark.md)

Run the [live smoke script](../scripts/hostless_smoke.py) only for the approved release with synthetic test credentials you enter at its prompts. Replace the sample URLs. It builds a valid 10 MiB PDF in memory with a native cover page and 12 scanned pages. A successful run requires secure session rotation, owner isolation, OCR, retrieval, timely SSE progress, the correct scanned-page citation and private PDF preview. The script keeps only the test deployment and synthetic IDs in an ignored file. Save the benchmark and smoke results separately.

```powershell
Set-Location 'C:\Projects\ChatGPT\AskMyDocs'
& .\.venv\Scripts\python.exe .\scripts\hostless_smoke.py --live --frontend 'https://<frontend>.vercel.app' --backend 'https://<backend>.hostless.app'
# After an approved single-instance restart on the same configuration:
& .\.venv\Scripts\python.exe .\scripts\hostless_smoke.py --after-restart --frontend 'https://<frontend>.vercel.app' --backend 'https://<backend>.hostless.app'
```

Check the browser Network panel for incremental SSE and the actual proxy duration. Confirm it works from a second network/device, with no dependency on the laptop. Confirm Hostless spending remains INR 0.00 and check Vercel, Neon and Supabase quotas after the smoke test. If the Vercel proxy times out or buffers SSE, keep release pending and agree on a transport change that preserves authentication and the 10 MiB upload cap. See the [production acceptance checklist](production-verification.md) for browser, persistence and rollback checks.
