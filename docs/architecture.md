# AskMyDocs architecture

Phase 4 adds [local OCR](ocr.md) and a [bounded tool router and evidence checks](advanced-rag.md). Private exports are generated locally. Chat streams progress before a checked final result.

- **Document intake.** FastAPI bounds request size, validates PDF bytes with PyMuPDF, and extracts text page by page. PostgreSQL enforces the per-user SHA-256 duplicate rule.
- **Page-aware indexing.** LangChain splits each page. Sentence Transformers encodes the chunks locally. Each user's library has one FAISS shard per PDF, with the vector order matching the chunk positions in PostgreSQL.
- **Ownership.** The verified JWT supplies identity. The database lookup checks its session, and resource queries include the authenticated owner. The browser obtains private previews through authenticated fetches and releases temporary object URLs.
- **Retrieval.** The application loads eligible owner shards, applies the cosine threshold, and merges matches. Follow-up retrieval uses the latest prior saved question alongside the new query. Semantic search shares the ranker and skips Gemini.
- **Generation.** Gemini receives questions and excerpts as untrusted input. The API verifies the returned quote and adds source metadata from its own records. PostgreSQL persists answers, selected documents and citation snapshots.
- **Persistence.** Database records hold vector bytes for recovery. A damaged FAISS shard is rebuilt with an atomic replacement. The backend authenticates access to files in the private storage roots. Restarts preserve committed PDFs and chat history.

See the [database schema and storage design](database.md) and the [authentication diagram and isolation details](security.md).

## Evaluation data flow

Synthetic PDFs run through the existing extraction, OCR, embedding and retrieval stack. The evaluator can use an offline mock or a separately budgeted Gemini client. The dashboard consumes a generated aggregate snapshot and retains the authenticated per-user activity section.

## Release topology

The production candidate uses a same-origin frontend proxy, a single FastAPI process, private persistent PDF and FAISS storage, and PostgreSQL over verified TLS. See the [deployment diagram and runbook](deployment.md).
