# AskMyDocs

Ask questions about a collection of PDFs and open the page behind an answer. AskMyDocs addresses a common research problem: locating the evidence behind a fact scattered across several documents.

## Phase 2 checkpoint

The local workspace supports batch upload and drag and drop, duplicate detection, document filtering and removal, PDF page previews, document-scoped questions, follow-ups, Markdown answers, verifiable source excerpts, copy and regenerate actions, and a responsive light/dark interface.

This checkpoint is a **single-user local prototype**. PDFs and FAISS indexes live in backend memory and are discarded when the API stops. One open browser page holds the chat transcript. Run both services on loopback. Phase 3 introduces identity, access controls and persistence.

Questions, recent questions and selected excerpts may be sent to Google Gemini. Use documents you are authorized to share with the provider. The first upload downloads the configured public embedding model if it is absent from the local cache.

The first upload after starting the API also loads the embedding model into memory. The upload bar measures transferred bytes. Once the file is sent, the library shows the active server stage with an indeterminate indicator. A restart clears the current in-memory PDF library.

## Architecture

```mermaid
flowchart LR
    R["React · Vite · Tailwind"] <-->|Local HTTP| A["FastAPI"]
    A --> P["PyMuPDF page extraction"]
    P --> L["LangChain page-aware splitting"]
    L --> S["Sentence Transformers"]
    A -->|Question embedding| S
    S --> F["FAISS cosine search"]
    F -->|Matching excerpts| G["Gemini structured answer"]
    G --> V["Validate quote and source ID"]
    V --> A
    A -->|Page previews| P
```

The PDF parser records the original one-based page number before chunking. FAISS ranks normalized embeddings by inner product, equivalent to cosine similarity. The API resolves each verified evidence ID to a retrieved chunk, checks that its quote occurs in that chunk, and attaches the filename and page from server metadata. Quote verification confirms the evidence exists. Broader claim-level grounding and factual accuracy are evaluated in later phases.

## Local setup on Windows

Use 64-bit Python 3.12, Node 22.12+ or 24, and npm. Run from the repository root. This workspace also has a local Python installer-managed interpreter at `.tools\python\python.exe`. Use it in place of `py -3.12` if the Windows launcher is unavailable.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm.cmd --prefix frontend ci
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

Set `GEMINI_API_KEY` in `backend\.env` with a [Google AI Studio API key](https://aistudio.google.com/apikey). The key stays on the backend. The health endpoint, uploads, and previews work without a key. Generating a live Gemini answer requires a key with access to the configured model.

The verified default is `gemini-3.5-flash-lite`. Changing `GEMINI_MODEL` takes effect when the API restarts.

Open two PowerShell terminals from the repository root.

```powershell
# Backend
$env:HF_HOME = Join-Path $PWD '.tools\huggingface'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
# Frontend
npm.cmd --prefix frontend run dev
```

- [Workspace](http://127.0.0.1:5173)
- [Swagger UI](http://127.0.0.1:8000/docs)
- [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)
- [Health](http://127.0.0.1:8000/health)

| Environment variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Backend provider credentials and model |
| `EMBEDDING_MODEL` | Local model used for documents and queries |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | Character limits for page-aware splitting |
| `RETRIEVAL_COUNT`, `MIN_SIMILARITY` | Top-K and cosine cutoff |
| `MAX_PDF_MB`, `MAX_PDF_PAGES`, `MAX_DOCUMENTS` | Local workspace limits |

## Project layout

```text
frontend/src/components/   Library, chat, evidence and preview
frontend/src/pages/        Workspace and user interactions
frontend/src/services/     HTTP and upload progress
frontend/tests/            UI behavior with mocked network calls
backend/app/api/           REST routes and validation
backend/app/rag/           Chunking, embeddings, FAISS and Gemini
backend/app/services/      PDF processing and workspace state
backend/app/schemas/       Request, response and evidence contracts
backend/tests/             API and pipeline tests
docs/                      Architecture, API and verification
```

## Tests and evaluation

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing
Pop-Location
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

Test doubles make the automated QA independent of provider credentials. See [verification details](docs/verification.md) for measured results and limitations. See [API reference](docs/api.md) for endpoint examples.

## Roadmap

[Development plan](DEVELOPMENT_PLAN.md) · [Progress](PROGRESS.md)

Next is PostgreSQL, JWT authentication, user isolation and persistent history. OCR, tool routing, evaluation, CI and deployment follow in later phases.
