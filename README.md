# AskMyDocs

Upload PDFs, ask a question, and open the exact page behind a cited answer. AskMyDocs can also search document contents by meaning without calling Gemini.

## Phase 3

- Secure registration, sign-in, short-lived JWT sessions, and password and profile management.
- PostgreSQL-backed documents, conversations, messages, citations, and authentication sessions.
- Persistent local PDF files and per-user FAISS shards with index recovery from PostgreSQL vectors.
- A document workspace with upload progress, processing stages, authorized previews, and natural-language search.
- Saved chats, follow-ups, regeneration, Markdown, and page-level citations.
- A private dashboard with live counts and recent activity.

When asking a question, relevant excerpts and recent questions may be sent to Gemini. Upload and semantic search use a local embedding model. Use documents you are authorized to send to the provider.

## Architecture

```mermaid
flowchart LR
    UI["React and Vite"] <-->|JWT and refresh cookie| API["FastAPI"]
    API --> DB["PostgreSQL"]
    API --> PDF["Private PDF storage"]
    API --> M["MiniLM and LangChain"]
    M --> F["Owner-scoped FAISS shards"]
    F -->|Retrieved text| G["Gemini"]
    G --> V["Server-side citation validation"]
    V --> DB
```

The parser records the original one-based page number before chunking. It preserves detected table rows, headers, headings, and list items. Retrieval blends MiniLM cosine similarity with lexical ranking and exact identifiers. Broad questions can include section neighbors and continuation pages. For an identifiable catalog or numbered list, AskMyDocs can render the retrieved entries directly from the document with one citation per item. Other answers use Gemini and server-verified evidence quotes.

Apply migration `0003` before starting Phase 4. Existing PDFs and conversations stay in place. Scan OCR runs during uploads. Owners can reprocess older mixed PDFs with the re-index endpoint.

## Run on Windows

Use Python 3.12, Node 22.12+ or 24, and PostgreSQL 15 or later. See the [PostgreSQL and Neon guide](docs/database.md) for an empty database and migration setup. This workspace already has a separate local development database configured on port 55433.

Run from the repository root. Reuse the existing virtual environment when present:

```powershell
if (-not (Test-Path .venv\Scripts\python.exe)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm.cmd --prefix frontend ci
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

Set `DATABASE_URL` in `backend/.env` before migrating. For live answers, configure `GEMINI_API_KEY` using [Google AI Studio](https://aistudio.google.com/apikey). `gemini-3.5-flash-lite` is the verified model. Uploads, previews, and semantic search work without that key. The first upload can take longer while the embedding model initializes. The local JWT signing key is generated on first configured startup if needed.

Start the backend and frontend in separate PowerShell terminals:

```powershell
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd --prefix frontend run dev
```

[Workspace](http://127.0.0.1:5173) · [Swagger](http://127.0.0.1:8000/docs) · [Health](http://127.0.0.1:8000/health)

For a parallel run while Phase 2 still occupies 8000 and 5173, use `--port 8001` on the Uvicorn command and run:

```powershell
$env:ASKMYDOCS_API_ORIGIN = 'http://127.0.0.1:8001'
npm.cmd --prefix frontend run dev -- --port 5174
```

[Parallel workspace](http://127.0.0.1:5174) · [Parallel Swagger](http://127.0.0.1:8001/docs)

## Environment variables

| Setting | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string |
| `JWT_SECRET_KEY`, `JWT_SECRET_PATH`, `JWT_ALGORITHM` | Backend signing key, optional local key-file path and allowed HMAC algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | Access token and session lifetime, default 10 minutes and 7 days |
| `REFRESH_COOKIE_SECURE` | Enable for HTTPS deployments |
| `CORS_ORIGINS`, `TRUSTED_HOSTS` | JSON arrays of allowed origins and hosts |
| `PDF_STORAGE_PATH`, `FAISS_STORAGE_PATH` | Private persistent roots, default under `backend/data` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Backend provider credential and model |
| `EMBEDDING_MODEL`, `CHUNK_SIZE`, `CHUNK_OVERLAP` | Model and page-aware chunk configuration |
| `RETRIEVAL_COUNT`, `MIN_SIMILARITY`, `CHAT_CONTEXT_QUESTIONS` | Retrieval and bounded prior-question context |
| `RAG_CONTEXT_CHARS`, `RAG_CONTEXT_CHUNKS`, `RAG_OUTPUT_TOKENS` | Maximum context characters and chunks, and broad-answer output token limit |
| `MAX_PDF_MB` (`MAX_UPLOAD_SIZE` alias, in MB), `MAX_PDF_PAGES`, `MAX_DOCUMENTS` | Upload and per-user library limits |

## Development and verification

- [API reference](docs/api.md)
- [Architecture](docs/architecture.md)
- [Database and storage](docs/database.md)
- [Authentication and user isolation](docs/security.md)
- [Verification results and commands](docs/verification.md)
- [Development plan](DEVELOPMENT_PLAN.md) and [progress](PROGRESS.md)

Phase 4 adds [local OCR](docs/ocr.md), [advanced tools and evidence checks](docs/advanced-rag.md), progress streaming, and private exports. Comprehensive evaluation and deployment remain later phases.

## Phase 5 evaluation

Run the 50-case synthetic benchmark in local, mocked or explicitly budgeted live mode. See [reproduction commands](docs/evaluation.md), the [paired results](docs/phase5-report.md) and [performance measurements](docs/performance.md). The dashboard shows benchmark aggregates separately from private activity. Production deployment remains Phase 6.

Phase 5.1 adds a [live regression and fresh holdout report](docs/phase5.1-report.md), [dependency audit](docs/dependency-audit.md), and [single-worker resource profile](docs/resource-profile.md). Use a supported Node 22.12+ or Node 24 release for frontend tests.

## Release candidate

AskMyDocs addresses the time and uncertainty of searching long PDFs manually. It retrieves relevant source passages before generating an answer, then links the user back to the original pages.

![AskMyDocs landing page captured from local execution](docs/screenshots/landing.png)

[Narrow viewport capture](docs/screenshots/landing-narrow.png)

| Area | Documentation |
| --- | --- |
| How it works | [Architecture](docs/architecture.md), [database and auth](docs/database.md), [OCR](docs/ocr.md), [API](docs/api.md) |
| Quality and security | [Evaluation](docs/evaluation.md), [Phase 5.1 results](docs/phase5.1-report.md), [security](docs/security.md), [resource profile](docs/resource-profile.md) |
| Local and hosted setup | [Docker and deployment](docs/deployment.md), [production variables](docs/production-configuration.md), [Hostless release runbook](docs/hostless-release.md), [card-free cloud comparison](docs/cloud-free-deployment.md), [storage and recovery](docs/storage.md), [Phase 6 status](docs/phase6-report.md) |
| Portfolio | [Resume bullets](docs/resume-project.md), [interview guide](docs/interview-preparation.md), [demo script](docs/demo-video-script.md) |

The Phase 5.1 live holdout measured 18/20 strict fact matches and a 2.60-second mean on 20 synthetic questions. Public URLs and production measurements await approval and verification. The benchmark does not cover every document type. Current engineering limits include one-worker in-memory quotas, local volume storage, and incomplete handling of noisy OCR and unsupported paraphrases.

Public source repository and [Linux CI verification](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46144377777) are available on [GitHub](https://github.com/HariNaik-bit/AskMyDocs). The live demo remains pending cloud approval.
