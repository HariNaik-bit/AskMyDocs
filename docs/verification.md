# AskMyDocs verification

## Phase 4 recovery and smoke checks

The first Phase 4 run stopped after implementation, the initial acceptance run, and smoke testing. Its logs showed 54 backend tests passing with 90% statement coverage. The resumed run verified the checked-in schema shape on PostgreSQL at revision `0003`, restored the local services on ports 8001 and 5174, and completed regression tests for replay, regeneration, and OCR upload.

The final backend suite passed 56 tests with 90% statement coverage. The frontend passed 12 tests and the production build. Automated Gemini tests used deterministic substitutes, and the live measurements below used the existing configured Gemini model. The authenticated tests used an isolated PostgreSQL schema and verified cross-user denials for tools and exports.

### Live checks

The standalone Windows CLI installer was unavailable from its download host. PyMuPDF's embedded Tesseract recognized an image-based page using official English language data. It left the native-text page alone. Recognition took 899 ms in the resumed synthetic smoke test and is marked unscored.

| Synthetic Gemini operation | Routing | Retrieval | Generation | Verification | Total | Calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Summary | 1.549 ms | 0.54 ms | 4,386.49 ms | 5.70 ms | 4,394.53 ms | 1 |
| Comparison | 0.025 ms | 0.08 ms | 4,639.04 ms | 1.26 ms | 4,640.70 ms | 1 |

Both live responses cited two separate synthetic documents. The support heuristic marked both partial. The figures are individual observations and exclude database and HTTP transport. The PDF export was rendered and visually checked with a synthetic conversation. No private PDF text was sent to Gemini.

### Private catalog regression

Both catalog questions returned all 17 exact names and codes, with four citations on page 1 and thirteen on page 2. Local answer times were 2.68 and 1.05 ms. P4 and role-related checks found their expected evidence, and the summary plan covered all five pages in three batches. P18 and the unrelated capital-of-Japan question returned the exact fallback. These checks verified retrieval or a deterministic answer, not the model's wording on private documents.

## RAG completeness follow-up

The reported five-page PDF had 38 legacy chunks. All 17 identifiers existed in the stored text, but the five hits for each broad query carried only one complete catalog definition. For “What are the recommended projects?”, the best hit was P1 (cosine 0.599). Other hits included cross-references on pages 3 and 5 and front matter. No page 2 chunk reached the five-hit payload. Standard line detection produced 15 apparent columns from decorative cell borders. Strict line detection found the correct five columns, with four data rows on page 1 and thirteen on page 2. The new extractor produced 106 chunks across the whole PDF, including one chunk per catalog row.

| Check | Original | Updated |
| --- | --- | --- |
| Reported recommendation answer | 1 correct project out of 17 | 17 exact project codes and names out of 17 |
| Complete catalog definitions in context | 1 of 17 at K=5 for each broad question | 17 of 17 at adaptive K=17 for each |
| Recommendation citation pages | Page 1 | Four rows from page 1 and thirteen from page 2 |
| Recommendation retrieval, warm local run | 42 ms and 37 ms across the two prompts | 1.07 ms and 1.04 ms |
| Catalog generation time, updated | — | 0 ms, rendered from verified extracted rows |
| Synthetic list answers using the previous and new RAG paths | 9 project codes, 3,079 ms total | 17 exact rows, approximately 1 ms total |

The retrieval comparison excludes database loading and cold MiniLM initialization. The synthetic old path used live Gemini (29 ms retrieval and 3,051 ms generation). The updated catalog path needs no model call. Separate synthetic live checks succeeded for a P4 technology question (36 ms retrieval, 2,354 ms generation) and an overview (59 ms retrieval, 3,242 ms generation). The private PDF was processed locally.

The 12 requested questions were checked against the actual PDF at the retrieval stage. Both complete-list answers and their citations were verified against the catalog rows. P4 and P12 requests selected their defining rows. CSE, SAP and cybersecurity requests surfaced their relevant rows or cross-references. The presentation request retrieved guidance from page 5 and the overview included evidence from all five pages. P18 and the capital-of-Japan query had no hits and use the exact insufficient-information fallback. Private role and overview answers were not sent to Gemini, so this verifies the evidence supplied for them rather than their generated wording.

Automated fixtures cover multi-page and headerless financial tables, academic numbered lists, multi-column technical documents, selected-document overview and follow-ups, and versioned re-indexing with saved citations. Quote matching validates the source of a citation. It does not guarantee the correctness or completeness of arbitrary generated prose. Unruled or complex tables can fall back to prose extraction, and large overviews use bounded page and section coverage.

Final regression results were 37 backend tests passed with 92% statement coverage, 9 frontend tests passed, and a successful Vite production build. Alembic reported no model drift after applying revision `0002`. The reported PDF was re-indexed in place from 38 to 106 chunks. Cold model initialization, re-indexing, and local checks for both list questions took 25.16 seconds. The PDF checksum remained unchanged.

## Phase 3 verification

| Check | Result |
| --- | --- |
| Phase 2 baseline | 24 backend and 5 frontend tests passed |
| Backend on PostgreSQL 17.12 with cached MiniLM | 31 passed, 94% statement coverage |
| PostgreSQL migrations | Initial revision upgraded an empty database and isolated schemas. Alembic found no model drift. |
| Frontend | 9 tests passed and Vite production build succeeded |
| Local browser | Phase 3 landing and registration rendered on port 5174. Opening the private dashboard while signed out showed the sign-in form. |
| Live RAG | Two synthetic answers using `gemini-3.5-flash-lite`, each with one verified citation to `cedar-smoke.pdf` p. 2 |
| Process restart | A separate Uvicorn process was stopped and recreated. The synthetic user signed in again and opened the same PDF, read the same chat, and searched the saved FAISS index. |
| User isolation | Two test users exercised cross-owner document, preview, search, upload status, chat and profile access. |
| Recovery and failure | A corrupted and a missing index rebuilt from database vectors. Simulated disk failure rolled back the document and removed its PDF file. Concurrent identical uploads left one PDF and one index shard. Searching during deletion left no stale result after deletion. |

Automated Gemini calls were mocked. The HTTP smoke test used real Gemini and MiniLM, a unique PostgreSQL schema, private temporary storage, and two synthetic users. It checked registration, login, upload, follow-up, citation preview, logout, login after restart, semantic search, cross-user denial and deletion. Historical citation metadata survived deletion. Neither test touched the Phase 2 workspace's PDF.

| Live synthetic operation | Retrieval | Generation | Total |
| --- | ---: | ---: | ---: |
| First two-page upload, cold | — | — | 11,979 ms |
| Opening-time question | 11 ms | 1,636 ms | 1,731 ms |
| Closing-time follow-up | 24 ms | 1,556 ms | 1,635 ms |
| Semantic search after restart, cold | — | — | 6,644 ms |
| Warm semantic search | — | — | 57 ms |

These timings include the costs present in each observed request. The cold requests include loading MiniLM. The two answers measure this smoke test only.

To reproduce automated testing, set `ASKMYDOCS_TEST_DATABASE_URL` in the current PowerShell session to a disposable PostgreSQL database where the login can create schemas. The tests create and remove a uniquely named schema. For the opt-in real-embedding regression, ensure the public MiniLM model is downloadable or already cached.

```powershell
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
$env:RUN_REAL_EMBEDDINGS = '1'
Push-Location backend
..\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing
Pop-Location
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

Without the test database URL, the PostgreSQL cases are skipped. Without `RUN_REAL_EMBEDDINGS`, the MiniLM regression is skipped. See the [database and migration guide](database.md).

## Earlier phases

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

## Phase 5

See the [Phase 5 checkpoint](phase5-report.md) for paired live and mocked measurements, and [performance](performance.md) for the local PostgreSQL workload. The fixture rubric checks facts and citations separately. Full suite coverage measures app statements.

## Phase 5.1

See the [live regression and holdout results](phase5.1-report.md) and the [four-case diagnosis](accuracy-improvements.md).

## Phase 6

The [local release checkpoint](phase6-report.md) records backend, PostgreSQL, frontend preview, security, private catalog and unresolved Linux checks.
