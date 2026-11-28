# Placement interview guide

| Question | Short answer |
| --- | --- |
| What problem does AskMyDocs solve? | Users can search multiple PDFs and check generated answers on the original cited pages. |
| What is RAG and why use it? | Retrieve evidence before generating the answer. Gemini receives relevant passages from the selected private documents, which lets it answer document-specific questions and cite their sources. |
| What are embeddings and why MiniLM? | Embeddings are numerical representations of text. MiniLM is compact enough to run on a CPU. |
| Why FAISS? | FAISS compares the query vector to chunk vectors quickly. AskMyDocs stores per-document indexes on a private volume and can rebuild them from stored vectors. |
| What is hybrid retrieval? | It combines semantic similarity, lexical scores and exact identifiers so codes and paraphrased questions both work. |
| What is chunking? | Break a page into meaningful pieces while preserving its number. Table rows and list items retain useful structure. |
| How are tables extracted? | PyMuPDF locates tables, then the backend stores headers and row values together. |
| How does OCR work? | The backend detects a raster-heavy page, renders it at bounded resolution, and extracts text using Tesseract while keeping its original page number. |
| How do summarization and comparison work? | The router sets the task. Summary partitions scoped content within a budget. Comparison gathers evidence by document and verifies attribution. |
| How are hallucinations reduced? | Enforce selected-document scope, provide structured evidence and verify quotes before reporting citations. The app can abstain when evidence is insufficient. |
| How are citations checked? | The backend resolves retrieved source IDs, matches exact supporting text, checks certain values, and attaches the actual document and page. |
| How is accuracy measured? | Frozen synthetic questions have labeled facts and evidence. We report strict fact matching, partial credit, retrieval and separate citation correctness and completeness. |
| How does authentication work? | Argon2id hashes passwords. Short-lived access JWTs authorize requests. A rotating HttpOnly cookie restores the session. |
| Why PostgreSQL? | It stores relational user and document data, conversations and chunk/vector metadata with transactional consistency. |
| How is user data isolated? | Every private query checks the authenticated owner. Original PDFs and indexes are stored under owner-scoped IDs. |
| Why Docker and CI? | Docker packages OCR and CPU model dependencies. CI checks application tests, migrations, advisories, builds and an isolated smoke scenario. |
| What was challenging? | List questions were initially incomplete. Structure-aware row extraction and deterministic catalog rendering recovered all 17 rows of a regression PDF. |
| What are the limits? | The synthetic benchmark is small, lexical checks miss some paraphrases, OCR degrades on noisy scans, and deployed concurrency remains unverified. |
| How would it scale? | Profile one worker first, then move PDFs to private object storage, coordinate quotas across workers, and offload long uploads to a queue. |

Useful entry points include `backend/app/services/workspace.py` for routing and answer assembly, `backend/app/rag/retrieval.py` for search, `backend/app/api/auth.py` for session handling and `backend/evaluation/runner.py` for benchmarks.
