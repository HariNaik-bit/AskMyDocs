# Production storage

PostgreSQL keeps users, conversations, citation metadata, extracted chunks and vector bytes. The data volume keeps original PDFs and per-document FAISS files in owner-scoped directories. Existing versions can rebuild indexes from stored vectors. Rebuilding indexes does not reconstruct the original PDFs, which are needed to view the cited pages.

Keep PostgreSQL and the private volume independently persistent. A single writable volume and worker are the starting layout. The health probe checks access to both storage locations. Mount `/data` as persistent storage and confirm write access by application UID 10001. Keep private storage outside the frontend document root. Recovery relies on backups when a host or volume is replaced.

An object store is a future scaling option that needs a private reader, owner-scoped object keys and a deletion consistency plan. The current release uses one durable volume and PostgreSQL. Any move to that architecture requires an isolated restore rehearsal.
