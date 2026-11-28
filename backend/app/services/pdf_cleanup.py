"""Retry remote PDF removals recorded in PostgreSQL, scoped to the configured bucket."""
import argparse
from datetime import timedelta
from logging import getLogger

from sqlalchemy import select

from app.core.config import Settings
from app.database import session_factory
from app.models import Document, PendingPDFCleanup, utcnow
from app.services.object_storage import SupabasePDFStorage

logger = getLogger(__name__)
RETRY_INTERVAL = timedelta(minutes=15)


def remote_pdf_storage(settings, *, transport=None):
    if not settings.supabase_storage_url:
        return None
    return SupabasePDFStorage(settings.supabase_storage_url, settings.supabase_storage_bucket,
                              settings.supabase_storage_key, max_bytes=settings.max_pdf_mb * 1024 * 1024,
                              transport=transport)


def cleanup_ready_pdfs(db, storage, *, limit=5, storage_id=None):
    query = select(PendingPDFCleanup).where(PendingPDFCleanup.storage_scope == storage.scope,
                                            PendingPDFCleanup.available_at <= utcnow())
    if storage_id is not None:
        query = query.where(PendingPDFCleanup.storage_id == storage_id)
    cleanup = db.scalars(query.order_by(PendingPDFCleanup.available_at).limit(limit)
                         .with_for_update(skip_locked=True)).all()
    settled = retrying = 0
    for item in cleanup:
        live_document = db.scalar(select(Document.id).where(Document.storage_id == item.storage_id))
        if live_document is None:
            try:
                storage.delete(item.owner_id, item.storage_id)
            except OSError:
                item.available_at = utcnow() + RETRY_INTERVAL
                retrying += 1
                continue
        db.delete(item)
        settled += 1
    db.commit()
    if retrying:
        logger.warning("Private PDF cleanup will retry %d item(s).", retrying)
    return settled, retrying


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, choices=range(1, 21), default=5)
    args = parser.parse_args()
    settings = Settings()
    storage = remote_pdf_storage(settings)
    if storage is None or not settings.database_url:
        parser.error("Configure PostgreSQL and Supabase Storage before running cleanup.")
    factory = session_factory(settings.database_url)
    try:
        with factory() as db:
            settled, retrying = cleanup_ready_pdfs(db, storage, limit=args.limit)
        print(f"Settled {settled} cleanup record(s); {retrying} scheduled for retry.")
    finally:
        storage.close()
        factory.kw["bind"].dispose()


if __name__ == "__main__":
    main()
