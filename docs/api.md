# Phase 2 API

The Vite development proxy forwards `/api` and `/health` to FastAPI on port 8000. The local backend exposes Swagger at `/docs`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Process health |
| POST | `/api/documents/upload?filename=example.pdf` | Stream and index a single PDF, returning metadata |
| GET | `/api/documents/uploads/{upload_id}` | Report the active processing stage for a client-supplied upload UUID |
| GET | `/api/documents` | List indexed PDFs |
| GET | `/api/documents/{id}` | Look up PDF metadata |
| GET | `/api/documents/{id}/pages/{page}` | Render a one-based PDF page as PNG |
| DELETE | `/api/documents/{id}` | Remove the PDF and its vectors |
| POST | `/api/chat/ask` | Send a JSON question with optional document IDs and previous questions |

The upload body is the PDF itself with `Content-Type: application/pdf`. The frontend uploads each file in a batch separately so one failure leaves the other files usable.

The optional `upload_id` query parameter lets clients poll for `queued`, `extracting`, `embedding`, or `indexing`. The status endpoint returns 404 before server processing starts and after it finishes. The original upload response gives the final result.

```powershell
$pdf = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/documents/upload?filename=sample.pdf' -Method Post -ContentType 'application/pdf' -InFile '.\sample.pdf'
$body = @{ question = 'What is the main finding?'; document_ids = @($pdf.id) } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/chat/ask' -Method Post -ContentType 'application/json' -Body $body
```

An omitted `document_ids` searches all indexed PDFs. An empty array selects zero PDFs. Provide up to three prior questions for follow-ups. The answer includes verified citations and observed retrieval and generation durations in milliseconds. When evidence is insufficient, the response has an empty citation array and the standard fallback sentence.

The API returns 404 for missing PDFs/pages, 409 for duplicate uploads or a full workspace, 413 for oversized files, 415 for the wrong media type, 422 for invalid payloads, and 503 when the embedding model or provider is unavailable.
