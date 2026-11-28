# Card-free cloud benchmark results

Run on 28 November 2026 using nine standard GitHub-hosted Linux jobs. The branch was `codex/render-memory` at `cc51c8d`. The matrix completed with three passes and six resource-related failures. All nine artifact archives and all six failed-job logs were saved under the ignored workspace directory `.tools/cloud-benchmark-46171218074`. Artifact digests were checked against GitHub's metadata. [GitHub Actions run](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46171218074)

## OCR, indexing and memory

| CPU and RAM | Encoder | OCR pages | Scanned PDF seconds | Text PDF seconds | Container peak MiB | Container result |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 0.5 vCPU, 1 GiB | PyTorch | 12/12 | 53.12 | 2.13 | 581.54 | Exit 0 |
| 0.5 vCPU, 1 GiB | FP32 ONNX | 12/12 | 69.01 | 3.08 | 379.38 | Exit 0 |
| 0.5 vCPU, 1 GiB | INT8 ONNX | 12/12 | 43.71 | 1.18 | 307.86 | Exit 0 |
| 0.5 vCPU, 256 MiB | PyTorch | Unavailable | — | — | 112.12 before kill | Exit 137, OOM before model initialization completed |
| 0.5 vCPU, 256 MiB | FP32 ONNX | Unavailable | — | — | 255.65 before kill | Exit 137, OOM after initialization, before the OCR result |
| 0.5 vCPU, 256 MiB | INT8 ONNX | 12/12 | 67.34 | 2.51 | 217.97 before kill | Exit 137, OOM after OCR and health checks, before the quality report |
| 0.2 vCPU, 512 MiB | PyTorch | 0/12 | 151.49, timed out | — | 487.13 before kill | All OCR pages timed out, then exit 137 with OOM before the text-PDF and quality results |
| 0.2 vCPU, 512 MiB | FP32 ONNX | 0/12 | 148.80, timed out | 3.62 | 372.78 | All OCR pages timed out, exit 1, no OOM |
| 0.2 vCPU, 512 MiB | INT8 ONNX | 0/12 | 151.30, timed out | 6.50 | 313.16 | All OCR pages timed out, exit 1, no OOM |

The probe verified each Docker CPU and memory cgroup and disabled swap via equal memory/swap limits. It used actual Tesseract with the app's existing 12-second per-page watchdog. The timer includes extraction, chunking, embedding and FAISS indexing. Timed-out scans generated zero indexed chunks. The OCR-stage sampled container peaks at 1 GiB were 525.94 MiB for PyTorch, 297.45 MiB for FP32, and 218.40 MiB for INT8. Docker reported OOM for four containers. A peak marked “before kill” is the last sampled cgroup high-water value before an OOM, so the final high-water value is unavailable. Each job that reached the health-report stage passed all four in-process checks.

## Retrieval and response latency

| CPU and RAM | Encoder | Cases scored | Hybrid P@5 / Recall@5 / MRR@5 | Retrieval mean / P95 ms | Mocked answer mean / P95 ms |
| --- | --- | ---: | --- | --- | --- |
| 0.5 vCPU, 1 GiB | PyTorch | 70 | 27.94% / 100% / 0.99206 | 16.72 / 63.04 | 14.73 / 59.16 |
| 0.5 vCPU, 1 GiB | FP32 ONNX | 70 | 27.94% / 100% / 0.99206 | 8.06 / 55.10 | 5.97 / 11.39 |
| 0.5 vCPU, 1 GiB | INT8 ONNX | 70 | 27.94% / 100% / 0.99206 | 1.56 / 2.04 | 2.29 / 2.18 |
| 0.2 vCPU, 512 MiB | FP32 ONNX | 70 | 27.94% / 100% / 0.99206 | 8.27 / 82.77 | 11.37 / 83.07 |
| 0.2 vCPU, 512 MiB | INT8 ONNX | 70 | 27.94% / 100% / 0.99206 | 13.00 / 83.57 | 12.70 / 83.76 |

No other configuration emitted a retrieval or response report. Each row in the table matched 65/70 fixed answer rubrics and validated all 88 citations against the expected documents, pages and excerpts. Hybrid retrieval metrics are averaged over answerable cases. The two 512 MiB ONNX jobs completed the evaluation fixtures after failing the separate 12-page OCR workload. The quality scores therefore do not clear the 512 MiB shape.

At 1 GiB, FP32 matched PyTorch on per-case hybrid and pure-semantic metrics, evidence coverage, mock-answer scores and citations. INT8 preserved the hybrid results and moved one semantic fixture, Q106, from rank two to rank three. Pure-semantic MRR@5 was 0.96429 for PyTorch and FP32 and 0.96164 for INT8. The answer timer measures the RAG pipeline with a mocked Gemini response. These times exclude live Gemini, provider networking, database round trips and user-visible proxy latency. Each table cell is a single job on a separate runner.

Time to first health check at 1 GiB was 2.65 s for PyTorch, 3.59 s for FP32, and 2.45 s for INT8. First embedding, including lazy initialization, took 8.20 s, 0.41 s, and 0.20 s, respectively. Indices were rebuilt independently for each encoder. Existing PyTorch vectors queried by an ONNX encoder were outside this benchmark.

## Deployment decision

Use the existing PyTorch encoder for the first deployment if the provider offers the passing 0.5 vCPU and 1 GiB shape card-free. It completed the workload and can use the existing stored vectors. FP32 ONNX is the preferred memory optimization candidate. It reduced observed peak memory by 202.16 MiB and matched the baseline's measured retrieval and evidence behavior. Require a mixed-encoder compatibility check and regression approval before changing the production encoder. INT8 recorded the lowest peak and fastest 1 GiB scan in this run, with the semantic rank change noted above.

Hostless is the first provider to qualify. Its current shared policy gives eligible accounts one 0.5 vCPU and 1 GiB pool that a single app may use without a card. Legacy cycles keep their terms. Confirm eligibility and traffic and request limits for the actual account before creating anything. Northflank Sandbox advertises card-free recurring resources up to $20/month. The public catalog lists the 0.5 vCPU and 1 GiB plan, but Sandbox access to that normal service shape and the applicable egress allowance remain unverified. The tested 0.2 vCPU and 512 MiB shape fails the workload with all three encoders. [Hostless free allowance](https://docs.hostless.cloud/plans/free-tier) · [Hostless rollout](https://docs.hostless.cloud/billing/costbreakdown) · [Northflank pricing](https://northflank.com/pricing) · [Northflank service limits](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas)

The proposed stack is one always-on Hostless Docker web process at 0.5 vCPU and 1 GiB, one worker and one OCR upload at a time, Vercel Hobby, Neon Free PostgreSQL, private Supabase Free Storage, FAISS rebuilt from stored vectors, Gemini Free, and GitHub Actions. Confirm the 120-second Vercel proxy window against the largest supported upload, and verify protected file reads, streaming and storage recovery from an independent device. A low-activity Supabase Free project may pause. Confirm that operational constraint before describing the demo as reliably available after idle periods. [Vercel proxy limits](https://vercel.com/docs/limits) · [Supabase inactivity policy](https://supabase.com/kb/faqs/platform/free-project-pausing) · [Cloud release runbook](cloud-free-deployment.md)
