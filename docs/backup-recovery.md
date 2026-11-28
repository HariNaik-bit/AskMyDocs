# Backup and recovery

Use a short maintenance window to pause writes while capturing both the database and mounted data volume. Keep the backup encrypted with access limited to the operator. Use provider snapshots where available and export a second copy. Use PostgreSQL tools compatible with the server version.

```powershell
# Supply host, user, database and TLS through libpq environment or a dedicated service.
# Keep credentials out of command arguments and history.
pg_dump --format=custom --file ".release-backups/askmydocs.dump"
# From a host with the data volume mounted, archive both directories.
tar -czf .release-backups/askmydocs-files.tar.gz -C <mounted-data-root> pdf faiss
```

Restore the database into a new empty temporary database. Use `pg_restore --exit-on-error --no-owner --no-privileges --dbname=<isolated-test-db> .release-backups/askmydocs.dump`. Restore the archive into a fresh volume. Confirm ownership and permissions, migrate the copy if required, then check login, page previews, citations, and conversation access. Allow the index recovery path to rebuild a missing shard from PostgreSQL vectors. Verify fallback recovery on a synthetic copy.

For rollback, deploy the previous immutable image digest only if its code supports the live schema. If the schema is incompatible, restore to a fresh isolated environment before switching traffic. Never restore on top of active data during a rehearsal. Rotate the Gemini key in the backend dashboard and replace the old key only after smoke verification. Rotating the JWT secret invalidates existing access tokens. For an incident, also revoke refresh sessions and force reauthentication.

The backup design is documented. An end-to-end restore rehearsal and host replacement remain pending until a Linux/container or approved cloud environment is available.
