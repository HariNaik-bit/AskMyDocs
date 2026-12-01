# Card-free cloud deployment

Updated 1 December 2026. Goal: all application services run in the cloud on recurring free allowances, with no payment card, paid subscription, temporary credits, or dependency on a personal computer. The storage integration is prepared locally. Provider eligibility and full application performance remain release gates.

## Selected Hostless account

The account owner verified 0.5 vCPU, 1 GiB RAM and 512 MiB storage, no saved card, and INR 0.00 spent. Hostless support confirmed one app may use the full free compute pool, 10 MiB uploads and SSE should work, the HTTPS ingress timeout is one hour, and bandwidth is currently unmetered for billing. Support also confirmed paid resources can incur charges without a card. Zero in the spending-limit field disables that limit. Use only the one fixed-size app in the [Hostless production runbook](hostless-release.md). The original comparison below records public documentation, and the account-specific findings resolve Hostless rollout eligibility for this project.

## Backend provider checks

| Provider | CPU, RAM and free eligibility | Docker, HTTPS, traffic and availability |
| --- | --- | --- |
| Hostless | The current shared-pool documentation assigns one account-wide 0.5 vCPU and 1 GiB of RAM. One app can use the full pool under that policy. Legacy plans and earlier billing cycles retain their terms. Verify rollout eligibility for the intended card-free account and configure a single replica. | Supports Dockerfile deployments and generated HTTPS. The public docs reviewed did not specify a numeric free web bandwidth quota, ingress body size, proxy idle timeout, or service SLA. Hostless says its planned 30-day inactivity pause for free apps is not yet active. [Free allowance](https://docs.hostless.cloud/plans/free-tier) · [Policy rollout](https://docs.hostless.cloud/billing/costbreakdown) · [App build/runtime](https://docs.hostless.cloud/app/configurations) · [Inactivity policy](https://hostless.cloud/policy/resource-cleanup) |
| Northflank Sandbox | Card-free recurring allowance advertised as up to $20/month across two services, two jobs and one database. The catalog offers 0.2 vCPU/512 MiB at $5.40/month and 0.5 vCPU/1 GiB at $12/month. Sandbox compute is described as limited and the deploy guide requires an upgrade to scale. The public catalog does not identify either shape as available under the card-free plan. | Docker images and automatically secured `code.run` HTTPS routes. Sandbox services are advertised as always on, with one simultaneous run per free job. Ingress is listed as free and the general egress rate is $0.06/GB. Confirm how egress counts against the free allowance, what happens at exhaustion, and the ingress limits for uploads and SSE. [Pricing](https://northflank.com/pricing) · [Compute catalog](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas) · [Build guide](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code) · [Public HTTPS ports](https://northflank.com/docs/v1/application/network/configure-ports) |
| Back4app Containers | Card-free 0.25 shared CPU, 256 MB RAM, USA region. | Custom Docker images, generated HTTPS and 100 GB transfer. The RAM is below even the INT8 peak of 273.83 MiB in the prior capped OCR run, which failed to index its scan. [Container plans](https://www.back4app.com/pricing/container-as-a-service) · [Generated domains](https://www.back4app.com/docs-containers/custom-domain) |
| Railway Free | Card-free, 1 vCPU and 0.5 GB RAM, $1 recurring allowance. Services sleep when idle. | The current PyTorch OCR peak measured 591.83 MiB. Above-allowance operation and cold starts are further constraints. [Railway plans](https://docs.railway.com/pricing/plans) · [Pricing FAQ](https://docs.railway.com/pricing/faqs) |
| Koyeb Free and Hugging Face | Koyeb offers 0.1 vCPU/512 MB and requires card verification. Hugging Face CPU Basic offers 2 vCPU/16 GB with ephemeral disk, but new Docker Spaces require a paid subscription. | Neither qualifies under the card-free requirements. [Koyeb instances](https://www.koyeb.com/docs/reference/instances) · [Koyeb billing](https://www.koyeb.com/docs/faqs/pricing) · [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) |

Hostless is selected at 0.5 vCPU and 1 GiB. External PDF storage and database-backed FAISS eliminate the need for a backend data volume. The real deployed workload still needs the synthetic live acceptance test.

Hostless's configuration reference lists 0.1 vCPU and 256 MB as the defaults for a new app. The larger profile requires setting the app's resource limits explicitly and confirming the free entitlement. [Hostless configuration](https://docs.hostless.cloud/app/hostlessfile)

Neon also advertises 5 GB of S3-compatible object storage per Free project. It is a candidate if Supabase pausing is unacceptable, subject to verifying region availability, quota and retention terms, and testing a separate storage adapter. [Neon Free announcement](https://neon.com/blog/neon-backend-is-ga)

## Benchmark results

The updated Linux workflow in the local `codex/render-memory` worktree runs PyTorch, FP32 ONNX and INT8 ONNX independently. It uses the pinned MiniLM model, real Tesseract on a synthetic 12-page raster PDF, a 12-page text PDF, one concurrent upload workload, and 70 existing synthetic retrieval cases. It applies Docker CPU and memory limits with equal memory/swap caps and checks the applied values in the cgroup. The three profiles are 0.5 vCPU/1 GiB, 0.5 vCPU/256 MiB (Hostless's restrictive published figure), and 0.2 vCPU/512 MiB (the smaller Northflank catalog shape). Embedding runtime, OCR recognition and timings, FAISS indexing, cgroup peaks/counters, retrieval latency and Precision@5/Recall@5/MRR@5 are recorded. Health checks exercise FastAPI in-process. Answer and citation rubrics use a mocked Gemini provider. Build output, standard error, per-case JSON and container exit diagnostics are uploaded even when a run fails.

| Profile | PyTorch | FP32 ONNX | INT8 ONNX |
| --- | --- | --- | --- |
| 0.5 vCPU/1 GiB | 12/12 OCR pages, 581.54 MiB peak, passed | 12/12 OCR pages, 379.38 MiB peak, passed | 12/12 OCR pages, 307.86 MiB peak, passed |
| 0.5 vCPU/256 MiB | OOM before OCR | OOM before OCR was reported | 12/12 OCR pages, then OOM before the quality report |
| 0.2 vCPU/512 MiB | 0/12 OCR pages, then OOM | 0/12 OCR pages, failed OCR | 0/12 OCR pages, failed OCR |
| Prior Linux reference, 2 vCPU/2 GiB | 591.83 MiB peak; 24/24 OCR pages | 427.98 MiB peak; 24/24 OCR pages | 374.87 MiB peak; 24/24 OCR pages |
| Prior Render-like limit, 0.1 vCPU/512 MiB | 0/12 OCR pages; reached cap | 0/12 OCR pages; 314.94 MiB peak | 0/12 OCR pages; 273.83 MiB peak |

The current matrix, latency and per-case comparisons are in the [cloud benchmark report](cloud-resource-benchmark.md). The historical runs are available in the [Render report](render-free-evaluation.md) and [historical GitHub benchmark artifacts](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46165041237). Use the current PyTorch encoder at the passing 0.5 vCPU and 1 GiB shape for the first deployment. FP32 ONNX is the preferred optimization candidate once mixed-vector compatibility is verified. Cgroup results do not establish provider-specific routing or CPU contention.

GitHub completed the approved `codex/render-memory` benchmark push and all nine profiles. The workflow is published only on that branch. Benchmark runs use standard free runners and seven-day artifact retention. [Completed GitHub run](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46171218074) · [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage)

If a future benchmark change is separately approved, scan the new commits for credentials and private files, then run from the project root:

```powershell
git -C .tools/render-memory-worktree status --short
git -C .tools/render-memory-worktree log --oneline origin/codex/render-memory..HEAD
git -C .tools/render-memory-worktree push origin HEAD:refs/heads/codex/render-memory
```

Open the [repository Actions page](https://github.com/HariNaik-bit/AskMyDocs/actions) and select **Card-free cloud resource benchmark** on `codex/render-memory`. Download the nine artifacts and check failed jobs as well as successful ones. If GitHub CLI is already available, `gh run list --workflow render-memory.yml --branch codex/render-memory` returns the run ID. Use `gh run watch RUN_ID --exit-status` and `gh run download RUN_ID --dir .tools/cloud-artifacts` with that ID.

## Current rollout

The [Hostless production runbook](hostless-release.md) contains the account verification, exact release steps, migrations, safety settings and live smoke commands.
