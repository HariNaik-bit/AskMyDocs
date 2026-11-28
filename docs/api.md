# AskMyDocs API

## Phase 4 additions

| Endpoint | Operation |
| --- | --- |
| `POST /api/documents/{id}/summarize` | Summarize by format, page range, or section |
| `POST /api/documents/compare` | Compare selected PDFs with optional criteria |
| `POST /api/documents/questions`, `POST /api/documents/keywords` | Generate cited prompts or keywords |
| `POST /api/documents/{id}/reindex` | Re-extract an owned PDF with OCR when configured |
| `POST /api/chat/stream` | Authenticated SSE with progress, final, and error events |
| `GET /api/conversations/{id}/export?format=md` | Owned Markdown, text (`txt`), or PDF export |
| `GET /api/analytics` | Owner-scoped measured aggregates |

Uploads emit an `ocr` stage when recognizing scans. Document status includes OCR page results when available. Reuse the optional `request_id` when retrying the same interrupted chat payload. Reusing it for a different payload returns HTTP 409.

The Vite development server proxies `/api` and `/health` to FastAPI. Swagger and the OpenAPI document are available at the backend's `/docs` and `/openapi.json`.

Use `Authorization: Bearer <access-token>` for private endpoints. The browser sends the HttpOnly cookie with refresh and logout. Registration, login, refresh, logout and password changes require `X-AskMyDocs-Session: 1` and reject unexpected request origins.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | API process health |
| POST | `/api/auth/register`, `/api/auth/login` | Create an account or start a session |
| POST | `/api/auth/refresh`, `/api/auth/logout` | Rotate or revoke a refresh session |
| GET, PATCH | `/api/auth/me` | View or update your name and profile |
| POST | `/api/auth/change-password` | Verify current password, set a new password and revoke sessions |
| POST | `/api/documents/upload?filename=example.pdf` | Upload a PDF and index it before returning 201 |
| GET | `/api/documents`, `/api/documents/{id}` | List or inspect your PDFs |
| GET | `/api/documents/uploads/{upload_id}` | Active processing stage for a client-supplied upload UUID |
| GET | `/api/documents/{id}/status` | Persisted document status |
| GET | `/api/documents/{id}/pages/{page}`, `/api/documents/{id}/preview?page=1` | Authorized PNG page preview |
| DELETE | `/api/documents/{id}` | Delete an owned document and index shard |
| POST | `/api/documents/search` | Search owned document contents without Gemini |
| POST, GET | `/api/conversations` | Create or list saved conversations |
| GET, PATCH, DELETE | `/api/conversations/{id}` | Inspect, rename or delete a conversation |
| GET, DELETE | `/api/conversations/{id}/messages` | Load or clear saved conversation messages |
| POST | `/api/chat/ask` | Ask, append to a conversation, or regenerate the latest answer |
| GET | `/api/dashboard` | Owner-scoped counts and recent records |

The upload body is raw PDF bytes with `Content-Type: application/pdf`. The optional `upload_id` lets the UI observe `queued`, `extracting`, `embedding`, or `indexing`. Stage polling returns 404 before processing starts and after it finishes. The upload response is authoritative. The browser uploads files in a batch individually.

Search accepts `query` and optional `document_ids`. Chat accepts `question`, optional `document_ids`, and an optional `conversation_id`. An omitted document list searches all owned PDFs. An empty list searches none. Follow-up context comes from saved questions. With `regenerate: true`, the server reuses the latest saved question and selection and replaces its assistant answer.

The API returns 401 for missing or invalid credentials, 403 for invalid session origins, 404 for missing or foreign resources, 409 for duplicates or concurrent conversation changes, 413 for oversized uploads, 415 for the wrong media type, 422 for invalid payloads, 429 for rate limits, and 503 for unavailable dependencies or provider errors. Missing evidence returns a successful response with the standard fallback and zero citations.

## Synthetic benchmark results

Phase 5 generates a frontend snapshot from the offline evaluation command. The authenticated analytics endpoint retains per-user operational metrics.
