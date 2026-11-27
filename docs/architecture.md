# Phase 2 architecture

- **Document intake.** FastAPI checks the byte limit while reading the request body. PyMuPDF validates the PDF and extracts text page by page. SHA-256 detects byte-identical duplicates.
- **Page-aware indexing.** LangChain's recursive text splitter prefers paragraph and line boundaries. Each chunk keeps its original page number. Sentence Transformers creates vectors locally, and each PDF has a FAISS index. A change to the embedding model requires rebuilding the indexes.
- **Retrieval.** The API searches only selected indexes, applies the cosine cutoff, and merges the strongest results. For follow-ups it searches both the new question and a query that includes the previous question.
- **Generation.** Gemini receives structured input with the question, recent questions and excerpts. System instructions treat the entire payload as untrusted, restrict answers to evidence, and request machine-readable quotes and IDs. The server verifies the returned evidence and assigns the citation metadata.
- **Preview.** The server renders individual pages as PNG, allowing the UI to open the cited page without embedding the input PDF in the browser.
- **Storage and trust boundary.** The checkpoint uses a single process on loopback with ephemeral data. PostgreSQL, authentication, per-user indexes and deployment controls are later phases. A Gemini key adds generation access and allows relevant excerpts and question text to leave the machine.
