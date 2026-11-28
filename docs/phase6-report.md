# Phase 6 local release checkpoint

Release candidate `1.0.0rc1` is prepared locally. Production publication is pending the approval sequence. No external repository, cloud database, backend, frontend or release tag has been created.

| Check | Result |
| --- | --- |
| Baseline | 71 backend passed and one real MiniLM test failed because Windows Application Control blocked `torch_python.dll` (WinError 4551). 13 frontend tests passed and the build succeeded. |
| Final local backend | 77 passed, 1 real MiniLM test skipped due to the DLL restriction, 90% statement coverage. Included isolated PostgreSQL, OCR, cookie/CSRF, evidence and streaming tests. |
| Final frontend | 13 passed. Vite build succeeded. Loopback preview returned HTTP 200 for the landing page, SPA deep route and proxied health endpoint. |
| PostgreSQL | Revision 0003, no schema drift. |
| Private catalog | Two prompts each returned 17/17 names and code pairs. Each answer had four page 1 citations and thirteen page 2 citations. No private data was sent to Gemini. |
| Local concurrency | 168/168 requests completed. P95 at 1/5/10/20 workers was 33.9/118.4/340.6/363.4 ms with a mocked provider on Windows. |
| Security audits | npm and pip-audit returned zero findings. Python audit covered 88 installed distributions. |
| Container | Docker executable unavailable and WSL not installed. YAML parses and release scripts have local static checks. No image build, Linux smoke results, OCR child memory or container performance measurements. |
| CI/CD | Workflow committed locally. GitHub CI has not run. Production deployment automation remains disabled. |
| Restore and production | Pending rehearsal and cloud approvals. |

## Accuracy release changes

The verifier removes bracketed model source markers only when they reference submitted evidence. The exact quotes, IDs, and value-to-document attribution still pass existing verification. The saved failure pattern is covered by deterministic tests. No additional live Gemini run was used to imply an accuracy change.

The original fresh holdout remains 18/20 with 100% citation correctness and 91.3% completeness. In an offline sensitivity check, rubric version `phase51-holdout-rubric-v2` admits `draining` as an inflection of `drain` for Q104 only. It scores the same saved answers 19/20. Q36's title citation was valid provenance outside the paired gold excerpt list, so the original 92.3% rubric result stands. Q30's original failure remains unresolved.

```powershell
$env:PYTHONPATH = 'backend'
.\.venv\Scripts\python.exe -m evaluation.rescore_holdout51 .tools/phase51-fresh.json
```

## Next checkpoint

Approve a GitHub owner and repository visibility, and separately approve the initial push if desired. Choose a backend option from the [hosting comparison](hosting.md). Database provisioning and migrations, backend deployment, Vercel deployment, and the final release remain separate approvals. After GitHub or local Docker is available, run the Linux checks before exposing the app. See the [deployment runbook](deployment.md) and [production acceptance checklist](production-verification.md).

## GitHub and Linux checkpoint

The approved public repository is [HariNaik-bit/AskMyDocs](https://github.com/HariNaik-bit/AskMyDocs). The local branch was renamed to main and tracks origin/main. The three unrelated signup edits are still outside the publication commits. The credential scan and historical path and file-signature checks found no matches for configured credentials or private PDFs, database files, or archives. Public evaluation aggregates and two landing screenshots are synthetic or public-facing materials.

[GitHub Actions run 46144377777](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46144377777) passed on commit 4ab6f2a. Linux passed 78 backend tests at 90.83% coverage, including real MiniLM embeddings and OCR, and 13 frontend tests with a successful production build. Debian containers built and passed readiness, login, synthetic scanned PDF OCR, FAISS indexing and search, page preview and restart persistence on both amd64 and native arm64. Backend working sets sampled after restart and warm search were 431.7 MiB and 448.6 MiB, respectively, with a 2 GiB limit. These are CI snapshots, not production peaks. The earlier CI-only readiness test and trusted-host smoke assumptions were fixed without weakening runtime validation.

Windows Smart App Control was On. Code Integrity 3077 and associated 3033/3089 events confirmed VerifiedAndReputableDesktop blocked the unsigned DLL. Host security settings remain unchanged. Oracle Always Free is the preferred cloud candidate if home-region Arm capacity is available. No hosting resources, cloud database, live deployment, billing changes or release tag were created.
