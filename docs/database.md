# PostgreSQL and persistent storage

Revision `0003` adds per-page OCR metadata and the owner-scoped `operations` table. Operations linked to a message are removed with that message. Downgrading to `0002` removes new OCR and operation metadata. Back up that metadata before downgrading.

## Relational schema

```mermaid
erDiagram
    USERS ||--o{ AUTH_SESSIONS : owns
    USERS ||--o{ DOCUMENTS : owns
    USERS ||--o{ CONVERSATIONS : owns
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    CONVERSATIONS ||--o{ MESSAGES : contains
    MESSAGES ||--o{ CITATIONS : supports
    DOCUMENTS o|--o{ CITATIONS : referenced_by
```

| Table | Details |
| --- | --- |
| `users` | UUID, normalized unique email, full name, Argon2id hash, timestamps |
| `auth_sessions` | Owner, refresh-token hash, creation, expiry, and revocation |
| `documents` | Owner, original filename, generated storage UUID, bytes, pages, hash, status, count, model, splitter settings and index digest |
| `document_chunks` | Document, ordered position, source page, chunk text and float32 vector |
| `conversations` | Owner, title, creation and update times |
| `messages` | Conversation, ordered position, role, text, selected document UUIDs, timestamp and response duration |
| `citations` | Assistant message, nullable document FK, saved filename, page and supporting excerpt |

The document uniqueness rule is scoped to the owner and content hash. Deleting a PDF cascades to its chunks and clears the live document reference on citations. The historical filename, page and quote remain. Deleting a conversation cascades to messages and citations.

## Local PostgreSQL

Install PostgreSQL 15 or later, or start a local PostgreSQL container. Create a dedicated login role with a generated password and make it owner of an empty database using pgAdmin, psql or your PostgreSQL installer. Keep the role restricted to this database. Enter its connection URL as `DATABASE_URL` in `backend/.env`. Use URL encoding for reserved characters in the password.

This workspace has a standalone PostgreSQL instance under `.tools/phase3-postgres` on port 55433. The local development database is separate from the synthetic integration database. If this cluster is stopped, start it from the repository root:

```powershell
$pgRoot = Join-Path $PWD '.tools\phase3-postgres'
& (Join-Path $pgRoot 'pgsql\bin\pg_ctl.exe') -D (Join-Path $pgRoot 'data') -l (Join-Path $pgRoot 'postgres.log') -o '-h 127.0.0.1 -p 55433' -w start
```

## Neon

1. Create a Neon project with a PostgreSQL database and choose **Connect** in its dashboard.
2. Select the database and role. Use the direct connection string for migrations. Production requires `sslmode=verify-full`; set `sslrootcert=system` in the Linux container connection string.
3. Put that string in `backend/.env` as `DATABASE_URL`. SQLAlchemy accepts the supplied `postgresql://` form and selects psycopg.
4. Set a strong `JWT_SECRET_KEY` through the backend's environment and configure persistent PDF storage before using a remote deployment.

Neon stores relational data and chunk vectors. An ephemeral backend can use private Supabase PDF storage and rebuild FAISS from PostgreSQL. [Neon connection guide](https://neon.com/docs/connect/connect-from-any-app) · [Storage setup](storage.md)

## Migrations

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini check
```

Alembic reads the same configuration as FastAPI. The initial revision creates seven tables. The API uses PostgreSQL explicitly and returns a setup error for private operations when the database URL is absent.

## PDF and FAISS files

The local adapter stores PDF bytes and FAISS shards under separate configured roots, each arranged by owner UUID and internal storage UUID. A user query first selects owned database records and then loads only their shards. The vector ordinal corresponds to each stored chunk's position. Index files are atomically replaced and digest-checked before native deserialization. Recovery rebuilds a corrupt or missing shard from PostgreSQL vectors. An embedding-model change regenerates vectors from persisted chunk text. Split settings are recorded at upload time and apply to new uploads.

Upload errors roll back database changes and clean up files written by the request. Deleting a document commits the ownership change before removing its files. A machine crash or filesystem permission failure can leave an inaccessible orphan, so production monitoring and backups should cover the database and both storage roots. Keep these roots writable only by the backend account. File storage is local to one backend instance.

## Moving Phase 2 documents

Phase 2 did not persist PDFs or browser chat in a database. Open the new workspace after migrations, create an account, and re-upload from the original PDFs. Existing Phase 2 API processes and documents were preserved during the work. The new database starts without those documents.

## Phase 5

Evaluation data is fixture-based and aggregate results are published through an explicit export. Phase 5 does not add a migration or store benchmark inputs beside user records.
