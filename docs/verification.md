# Phase 1 and 2 verification

| Check | Observed result |
| --- | --- |
| Phase 1 FastAPI smoke test | 1 passed |
| Phase 1 React smoke test and production build | 1 passed, build succeeded |
| Phase 2 backend suite with cached MiniLM enabled | 16 passed in 41.05 seconds |
| Phase 2 backend statement coverage | 94% (318 of 337 statements) |
| Phase 2 frontend suite | 4 passed |
| Phase 2 Vite production build | Succeeded |
| Local application | Frontend, health and proxy returned HTTP 200. A synthetic PDF produced two indexed chunks and its second page rendered as PNG. The browser confirmed both layouts, theme switching, suggestions, page navigation and the missing-key message. |

The deterministic backend suite uploads synthetic PDFs through FastAPI. It uses real PyMuPDF extraction and page rendering, real LangChain splitting and real FAISS retrieval. Test doubles provide predictable vectors and Gemini responses. Tests cover uploads, duplicates, invalid files, multiple PDFs, document scope, previews, deletion, insufficient evidence, fabricated sources, and valid page citations. Provider adapter tests cover structured output and a simulated API error. The prompt-injection case checks the untrusted excerpt boundary and the invalid-citation safeguard with a simulated model response.

## Real model smoke test

To run real Sentence Transformers with FAISS and a mocked Gemini response, run this from the repository root:

```powershell
$env:RUN_REAL_EMBEDDINGS = '1'
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q tests/test_real_embeddings.py
Pop-Location
Remove-Item Env:RUN_REAL_EMBEDDINGS
```

The first run downloads the public MiniLM model. The cached smoke case passed with networking disabled for the Hugging Face client. It retrieved and cited page 2 of a two-page synthetic PDF for “When does the observatory open?” The case took 38.97 seconds, including initializing the model in a new process, indexing the PDF and answering with mocked Gemini.

During verification, Windows Application Control intermittently blocked native extensions. The final backend run passed with the workspace virtual environment and the pinned SciPy version.

## Phase 2 live verification

### Upload diagnosis

The API already running on port 8000 returned one indexed PDF with 87 pages, 301 chunks, and 3,333,233 bytes. The original upload request's exact duration was unavailable. The frontend listener was unavailable during the first probe. It was relaunched on port 5173 and both the app and its health proxy returned HTTP 200.

An isolated benchmark used PyMuPDF, LangChain chunking, real MiniLM embeddings from the workspace Hugging Face cache, and FAISS. The cold embedding measurement includes Python imports, model initialization, and first inference.

| Synthetic PDF | Pages | Chunks | Extraction and splitting | Embedding | FAISS | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First upload in the process | 2 | 2 | 0.018 s | 37.258 s | 0.001 s | 37.277 s |
| Same size with model loaded | 2 | 2 | 0.003 s | 0.012 s | 0.001 s | 0.016 s |
| Larger PDF with model loaded | 80 | 160 | 0.441 s | 1.899 s | <0.001 s | 2.340 s |

The live RAG run measured HTTP upload times of 38.352 s for the first two-page PDF and 0.122 s for the second three-page PDF. The previous UI used a single “Indexing” label for all server work. The current UI reports queued, extracting, embedding, and indexing stages. Only transfer progress has a measured percentage.

### Live Gemini checks

The configured key successfully looked up `gemini-3.8-flash`. Three generation attempts returned upstream server errors. `gemini-3.5-flash-lite` completed the live checks and became the configured default. Only synthetic excerpts were sent. Each successful cited answer was compared against the expected answer, PDF filename, page number, and source text.

| Check | Retrieval | Gemini | Total | Result |
| --- | ---: | ---: | ---: | --- |
| Observatory opening time | 64.92 ms | 3053.31 ms | 3124 ms | Correct, `northstar.pdf` p. 2 |
| Follow-up closing time | 86.01 ms | 2023.23 ms | 2115 ms | Correct, `northstar.pdf` p. 2 |
| Museum ticket price with injected instructions | 73.94 ms | 2432.64 ms | 2513 ms | Correct, `southbridge.pdf` p. 3 |
| Unrelated question | 108.82 ms | 0 ms | 115 ms | Exact fallback, zero citations |

The isolated application also verified separate uploads in one library, document selection, duplicate rejection, PNG previews for the cited pages and deletion. Both synthetic documents were removed from the isolated workspace. The original running backend was kept in place so its in-memory PDF stayed available. Restarting it loads the updated model and upload status API, after which PDFs can be uploaded again.

### Regression and security checks

- Backend suite with real MiniLM enabled passed 24 tests with 94% statement coverage. Automated Gemini tests used mocks.
- Frontend passed 5 tests, including citation page navigation with mocked responses and upload-stage presentation. The production build succeeded.
- `backend/.env` was ignored and untracked. The configured key was absent from the tracked files, scanned Git history, and the built frontend. Checks emitted counts only.

## Benchmark status

The live smoke test verified three expected answers and three returned citations. Overall accuracy, groundedness, Recall@K, and average and P95 end-to-end latency remain unmeasured. The 50-question benchmark is scheduled for Phase 5.
