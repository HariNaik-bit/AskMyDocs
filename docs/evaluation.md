# Reproduce the Phase 5 evaluation

The benchmark uses 50 questions across 11 synthetic PDFs generated in memory. The questions include exact facts, multiple sources, page-spanning tables, numeric values, summaries, OCR, related-but-unanswerable questions and follow-ups. The fixed development and holdout splits have 34 and 16 cases. The live sample uses ten fixed holdout cases. The evaluator does not read the user database, PDF storage or existing FAISS files.

Run from the repository root in PowerShell using the existing virtual environment.

```powershell
$env:PYTHONPATH = 'backend'
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
$env:HF_HUB_OFFLINE = '1'  # Set only after MiniLM is cached.
.\.venv\Scripts\python.exe -m evaluation.runner --mode local --out .tools/phase5-local
.\.venv\Scripts\python.exe -m evaluation.runner --mode mocked --out .tools/phase5-mocked
.\.venv\Scripts\python.exe -m evaluation.runner --mode live --split holdout --case Q03 Q12 Q18 Q24 Q30 Q36 Q39 Q42 Q45 Q48 --budget 8 --per-case-calls 1 --out .tools/phase5-live
```

Live mode uses the existing backend Gemini configuration and an explicit call budget. Only the synthetic fixtures are sent. A baseline can be supplied as `--baseline .tools/baseline.json` with the same dataset version, mode and case IDs. Each run writes JSON, CSV and Markdown. The dashboard exporter includes aggregate metrics and excludes individual case text, responses and excerpts.

Strict fact matching awards one point for all expected fact groups or the exact expected fallback. Partial credit is the fraction of fact groups matched. An otherwise complete answer can still contain an extra incorrect claim, so a human audit is needed for semantic correctness and unsupported-claim rate. Citation provenance verifies the cited document, page and supporting substring. Correctness measures returned citations that match a labeled evidence span. Completeness measures gold spans covered by citations. Precision@K divides relevant hit count by K, recall counts retrieved gold spans, and MRR measures the inverse rank of the first evidence-bearing result. Retrieval metrics aggregate answerable cases. Provider errors, skipped fixtures and budget skips are visible in the reports. A generated response marked unavailable and returned as fallback is counted as a failure on answerable items.

## Phase 5.1

The 20-question frozen holdout uses eight new synthetic documents and a distinct dataset version. Only the original ten cases form the paired regression. The runner can include synthetic traces with expected evidence, retrieved chunks, similarity and lexical scores, model inputs, parsed replies and final citations. Re-running an already examined holdout measures regression on those cases.

```powershell
$env:PYTHONPATH = 'backend'
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m evaluation.runner --mode mocked --label phase51 --out .tools/phase51-mocked
.\.venv\Scripts\python.exe -m evaluation.runner --mode live --split holdout --case Q03 Q12 Q18 Q24 Q30 Q36 Q39 Q42 Q45 Q48 --budget 8 --per-case-calls 1 --trace --label phase51-regression --out .tools/phase51-regression
.\.venv\Scripts\python.exe -m evaluation.runner --mode live --dataset holdout51 --budget 20 --per-case-calls 1 --trace --label phase51-fresh --out .tools/phase51-fresh
```

The original strict score uses completed cases. The all-selected strict score also retains errors and quota skips in its denominator. Report both scores alongside the completion rate for incomplete runs.

The [Phase 6 checkpoint](phase6-report.md) documents an offline rubric sensitivity check with its own version. The original Phase 5.1 benchmark and dashboard remain unchanged.
