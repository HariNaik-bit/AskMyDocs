# Render Free feasibility

This investigation supersedes the OCI proposal. The deployment budget is INR 0, with no card verification, paid activation or trial credits. Experiments run on free GitHub Actions, use only synthetic fixtures, and do not deploy anything.

## Provider and storage fit

Render Free supplies 0.1 CPU and 512 MB RAM with an ephemeral filesystem. Free instances sleep after 15 minutes of inactivity and wake in about a minute. Render supports card-free Docker deployment and HTTPS on an assigned hostname. A service may be suspended for sustained outbound requests to external dependencies, and usage above the included limits can suspend card-free services or stop new builds. Vercel's external rewrite has a separate 120-second timeout. A successful memory simulation alone does not verify a cold Render start plus scan processing through Vercel.

Supabase Free supports private persistent buckets, 1 GB file storage, 5 GB uncached and 5 GB cached egress, and a 50 MB upload limit. Free projects may pause after a week of inactivity. No bucket or account was created. Backblaze documents a card-free 10 GB starting storage allowance and can be evaluated as a separate candidate after verifying current operations/egress enforcement without billing. Cloudflare R2 requires a subscription with payment setup and is outside this constraint.

Northflank Sandbox is worth checking because its official pricing advertises a recurring free allowance, no card, and always-on services. The public page does not establish which memory size a new Sandbox service can actually select, or whether a fitting service and its bandwidth fit the ongoing allowance. Treat it as unverified. Koyeb Free has 512 MB and no persistent volume. Hugging Face requires a paid plan to create Docker compute Spaces. Cloud providers that require a billing account or provide only trial credits are excluded.

Local Linux plus Tailscale Personal Funnel remains the fallback. Use the already verified Docker backend on a machine that can stay on, durable local PDF storage and private Postgres or the separately approved Neon Free service. Funnel provides a generated HTTPS hostname for personal use, but its bandwidth limits and the Vercel proxy need end-to-end testing. Bind the application to loopback and retain all application authentication. Do not use an unsupported Windows DLL workaround or publish the PostgreSQL/storage ports.

[Render compute](https://render.com/docs/compute-plans) · [Render Free](https://render.com/docs/free) · [Card-free Docker](https://render.com/hosting/docker) · [Vercel limits](https://vercel.com/docs/limits) · [Supabase pricing](https://supabase.com/pricing) · [Storage egress](https://supabase.com/docs/guides/storage/serving/bandwidth) · [Backblaze pricing](https://www.backblaze.com/cloud-storage/pricing) · [R2 subscription requirements](https://developers.cloudflare.com/r2/get-started/) · [Northflank Sandbox](https://northflank.com/pricing) · [Koyeb](https://www.koyeb.com/docs/reference/instances) · [Hugging Face](https://huggingface.co/docs/hub/spaces-overview) · [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel)

## Required changes before approving a managed deployment

- Add a PDF storage implementation behind the existing local store interface. Keep object keys server-generated from the authorized owner and storage IDs in a private bucket. Prefer backend-mediated reads for previews so access remains revocable. Keep provider credentials server-side. Implement idempotent writes and deletes and durable reconciliation for failures between the bucket and PostgreSQL. Test interrupted writes, restart persistence, owner isolation, reindex, deletion and private-bucket permissions before switching storage.
- Keep FAISS as an ephemeral cache with reconstruction from persisted Neon vectors after restart. Preserve chunk positions and source page references. If adopting a new encoder runtime, version the graph, tokenizer, pooling and precision in the embedding fingerprint. Rebuild owner-scoped indexes before using a changed vector space and keep the previous vectors available for rollback.
- The current service already uses CPU-only inference, lazy initialization, one Docker worker and bounded uploads. The probe additionally tests one simultaneous OCR document at the Render-shaped CPU/memory limit and two documents at the reference limit. Reducing parallel work is preferable to lowering OCR resolution or truncating document evidence. Do not switch the production encoder solely on a successful synthetic run.
- Before publication, use a synthetic large upload through the actual same-origin Vercel path. Verify status polling, stream frame arrival, Secure cookie refresh, protected exports, restarts and quota exhaustion. Gemini and Neon remain on their free tiers. Neither the object store nor the Render origin is configured during this evaluation.

[Supabase private buckets](https://supabase.com/docs/guides/storage/buckets/fundamentals) · [Sentence Transformers ONNX pooling and quantization](https://sbert.net/docs/sentence_transformer/usage/efficiency.html)

## Recovered benchmark and tests

GitHub Actions run 46146837695 built the PyTorch, FP32 ONNX and INT8 ONNX images. All three measurement jobs exited before reporting any samples or uploading artifacts. GitHub's Bash invocation enables errexit. The workflow captured the container status only after the Docker command, so a nonzero result could terminate that step before log collection. The recovered logs do not establish an OOM, OCR timeout, or another workload failure.

The repaired workflow captures capped runs even on nonzero exit, attempts the 2 GiB reference, and uploads artifacts even when a test fails. The ONNX probe now checks 384 dimensions and unit normalization, and pools in float32 to avoid an unnecessary float64 intermediate. A Git Bash simulation with a failed capped run, native-library banner, and successful reference verified the corrected shell behavior. The corrected workflow is local only pending permission to push the experiment branch. The retrieval benchmarks use the same 50- and 20-question synthetic datasets, with Torch ground truth for comparison and a mocked generator. No model migration or production encoder change has been accepted.

The existing release CI run 46146837593 passed 78 Linux backend tests at 90.83% coverage, the 13 frontend tests and build, and standard amd64 and Arm64 Docker smoke and restart tests. Prior measured Linux warm-search samples at a 2 GiB limit were 431.7 MiB on amd64 and 448.6 MiB on Arm64. Those snapshots are not OCR-inclusive peaks or Render-limit measurements. No trustworthy before/after Render-cap results or new retrieval scores are available from the failed experiment. Render Free remains unverified.

The local resume run passed 79 backend tests at 90% coverage, with the Windows real-embedding test skipped under the existing Application Control restriction. Frontend passed 13 tests and built. Both local catalog questions returned 17/17 projects and matched the four page-1 and thirteen page-2 citations. The Supabase PDF adapter passed mock transport tests covering private bucket checks, owner-scoped keys, persistence across client restart, read limits, redirects, deletion and sanitized failures. It is prepared separately from active storage. A live integration still needs explicit approval, application wiring and durable cleanup reconciliation.

[Interrupted experiment](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46146837695) · [Passing regression workflow](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46146837593)

## Capped Linux benchmark results

Run 46165041237 finished on commit 621d9d1. All six container profiles used CPU only. The capped profile was 512 MiB with no swap and a 0.1 CPU cgroup quota, one scanned document at a time. The reference was 2 GiB and 2 CPUs, two scanned documents at a time. The OCR stress input was a synthetic 100,008-byte PDF with 12 raster pages. The probe used the app's normal Tesseract 12-second per-page watchdog, layout extraction, document chunking and FAISS indexing. Cold start is Python entry to the first successful in-process health request. Model time includes first inference.

| Measurement | PyTorch capped / reference | FP32 ONNX capped / reference | INT8 ONNX capped / reference |
| --- | ---: | ---: | ---: |
| Cold start, seconds | 27.50 / 1.83 | 12.50 / 1.15 | 15.30 / 1.42 |
| Model initialization plus first embedding, seconds | 65.01 / 5.20 | 1.30 / 0.13 | 1.20 / 0.11 |
| Idle, MiB | 111.84 / 111.64 | 108.82 / 108.34 | 108.11 / 108.35 |
| Warm, MiB | 416.99 / 418.10 | 223.60 / 218.84 | 156.18 / 151.91 |
| OCR-stage cgroup peak, MiB | 487.61 / 586.58 | 280.83 / 347.11 | 221.66 / 285.54 |
| Full cgroup peak, MiB | unavailable / 591.83 | 314.94 / 427.98 | 273.83 / 374.87 |
| Warm PDF indexing, seconds | failed after 165.10 / 22.53–43.08 | failed after 153.39 / 11.73–22.85 | failed after 156.70 / 14.00–27.63 |
| Recognized stress pages | 0/12 / 24/24 | 0/12 / 24/24 | 0/12 / 24/24 |
| Retrieval mean / P95, milliseconds | capped unavailable / 11.05 / 17.99 | capped 31.58 / 96.04, reference 2.95 / 5.66 | capped 14.61 / 92.66, reference 1.53 / 3.63 |

The OCR-inclusive peak comes from Linux cgroup memory. Sampled Tesseract child RSS was about 55 MiB across these profiles. Docker reported no OOM kills and cgroup counters reported zero OOM events through the OCR stage in all six profiles. Four in-process health requests per profile passed. The capped OCR workload failed for every encoder. These health counters do not represent HTTP PDF uploads through Render or Vercel. PyTorch capped quality collection first aborted on an unavailable scanned fixture. The other profiles completed quality measurement. Raw outputs, Docker statuses and standard error were saved in ignored workspace artifacts.

On the complete reference evaluation, each encoder matched 45/50 Phase 5 and 20/20 Phase 5.1 case rubrics with a mocked provider. Each returned 88/88 valid citations combined. Hybrid Precision@5, Recall@5 and MRR@5 were 28.70%, 100%, 0.98913 on Phase 5 and 25.88%, 100%, 1.000 on Phase 5.1. Both capped ONNX runs matched these scores. FP32 ONNX matched PyTorch on per-case hybrid and semantic metrics and evidence coverage. INT8 preserved per-case hybrid and mocked-answer scores but moved the first relevant semantic hit for Q106 from rank two to rank three, changing Phase 5.1 semantic MRR from 0.97059 to 0.96078. All encoders emitted normalized 384-dimensional vectors for the probe. Compatibility with persisted vectors and live answer equivalence were not established.

Render Free is unsuitable for the current workload. ONNX reduced memory use but all three engines timed out before producing an index for the 12-page scan at 0.1 CPU. The reference workload preserved OCR at higher CPU and memory. Keep the current release and local Linux fallback rather than degrading OCR or changing the model to fit Render. No public service or storage was created.

[Benchmark](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46165041237) · [Regression CI](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46165041207)

### Targeted capped PyTorch rerun

Run 46165943572 completed on commit 44c763e. The corrected scorer explicitly recorded missing OCR fixtures. It evaluated 64/70 questions, with six unavailable. It matched 38/47 scored Phase 5 questions and 17/17 scored Phase 5.1 questions. Phase 5 hybrid Precision@5 / Recall@5 / MRR@5 was 26.98% / 91.86% / 0.91860 on scored answerable cases. Phase 5.1 was 27.14% / 100% / 1.000 with its three unavailable OCR questions excluded. OCR timeouts also removed page evidence from several scored cases. Treat the capped PyTorch result as incomplete rather than comparing its denominator directly to 70.

Capped PyTorch cold start was 26.61 s, first embedding 67.00 s, idle memory 111.80 MiB and warm memory 418.09 MiB. The OCR-stage peak was 488.44 MiB. All 12 pages timed out by 166.60 s, yielding zero chunks. The full cgroup reached 512.00 MiB with one memory-limit event and zero OOM events or kills. Retrieval averaged 121.26 ms and P95 was 199.41 ms across the 64 scored questions. The repeated 2 GiB reference recognized 24/24 pages and peaked at 588.23 MiB; retrieval mean/P95 was 11.10/18.07 ms.

Both diagnostic sets are retained under the ignored .tools/render-artifacts-new and .tools/render-artifacts-rerun directories. Canonical PyTorch, persisted vectors, main remote, and the three signup edits remain untouched.

[PyTorch repeat](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46165943572) · [Follow-up regression CI](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46165943610)
