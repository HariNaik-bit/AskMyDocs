# PDF and FAISS storage

PostgreSQL keeps users, conversations, citation metadata, extracted chunks and their vector bytes. Each document now records where its original PDF is stored. Existing records migrate to the local filesystem location. New installs keep local PDF and FAISS storage enabled by default.

## Configure an isolated cloud deployment

Use PostgreSQL with revision `0004` and a Supabase **private** bucket approved for the demo. Create a server-side secret key in the Supabase project and store it only in the backend secret settings. A legacy service-role JWT is also supported. Access to the object-storage provider is confined to the backend. The key has project-wide privileges, so use a dedicated demo project. No public PDF URL or direct browser credential is issued. [Supabase private buckets](https://supabase.com/docs/guides/storage/buckets/fundamentals) · [Supabase API keys](https://supabase.com/docs/guides/getting-started/api-keys)

```dotenv
PDF_STORAGE_BACKEND=supabase
SUPABASE_STORAGE_URL=https://PROJECT_REF.supabase.co
SUPABASE_STORAGE_BUCKET=private-pdfs
SUPABASE_STORAGE_KEY=PASTE_ONLY_IN_BACKEND_SECRET_SETTINGS
FAISS_CACHE_ENABLED=false
CONTAINER_HEALTH_PATH=/health
```

Create a private bucket with allowed MIME type `application/pdf` and a PDF upload limit at least as large as the app's configured 10 MiB default. Supabase Free documents a 50 MB project file-size cap. Use `/ready` once to verify PostgreSQL and bucket privacy. Routine liveness uses `/health` to avoid keeping Neon awake or repeatedly contacting Supabase. Before any write, the API checks that the bucket is private. Browser access goes through the existing authenticated, owner-scoped endpoints. Object keys are generated from the authenticated owner's UUID and a separate random storage UUID. The API verifies size and SHA-256 before rendering a remote PDF or reindexing it. Project and bucket identifiers are recorded to reject mismatched configuration. [Supabase upload limits](https://supabase.com/docs/guides/storage/uploads/file-limits)

With `FAISS_CACHE_ENABLED=false`, the API builds the same FAISS indexes in memory from PostgreSQL vectors. It need not re-embed stored chunks to recover after a fresh container starts. It still encodes queries with the current embedding engine and applies the same retrieval rules. With the cache enabled, FAISS files remain disposable, but the original PDF is required for page previews and extraction upgrades. Reserve enough PostgreSQL storage and egress to load vectors for the applicable documents.

## Transactions and recovery

Before uploading a remote PDF, the server commits a cleanup reservation. A successful upload clears that reservation in the same transaction that publishes the document and vectors. An interrupted request or ambiguous remote write leaves a cleanup record eligible after 15 minutes. The cleanup worker locks the record and checks for a live document before removing any object.

Removing a document makes its API record inaccessible immediately and commits a durable delete record. The API tries to delete the object after that commit. Provider errors defer cleanup. Run the following from the deployed backend environment as an operator or approved scheduled job. The command only processes due records for the configured bucket. It processes five at a time by default and reports counts. Retry delayed entries and verify failures in the provider's dashboard without copying document data into logs.

```text
python -m app.services.pdf_cleanup --limit 5
```

Do not point a cloud deployment at a private development database. A mixed installation reads each document from its recorded storage location. Back up PostgreSQL and PDFs together. Any later import of existing documents needs a separately approved copy, SHA-256 verification, owner/citation validation and a read test after restart before updating references. Keep original files during that process. Revision `0004` refuses downgrade while cloud documents or cleanup records remain.
