"""Cross-instance controls for the Vercel preview."""
from datetime import timedelta
from hashlib import sha256
from threading import local

from fastapi import HTTPException
from sqlalchemy import MetaData, delete, func, insert, select
from sqlalchemy.exc import SQLAlchemyError

from app.models import PreviewUsageEvent

DAY = timedelta(days=1)


class SharedUsage:
    def __init__(self, factory, category, *, schema=None):
        self.factory = factory
        self.category = category
        if schema not in (None, "askmydocs_preview_vercel"):
            raise ValueError("Unapproved shared usage schema")
        self.table = PreviewUsageEvent.__table__.to_metadata(MetaData(), schema=schema)

    def reserve(self, key, limit, *, cost=1, window=timedelta(minutes=1)):
        bucket = sha256(f"{self.category}:{key!r}".encode()).hexdigest()
        lock = int.from_bytes(bytes.fromhex(bucket[:16]), byteorder="big", signed=True)
        event = self.table
        with self.factory.begin() as db:
            db.execute(select(func.pg_advisory_xact_lock(lock)))
            now = db.scalar(select(func.clock_timestamp()))
            db.execute(delete(event).where(event.c.bucket == bucket, event.c.seen_at <= now - window))
            used = db.scalar(select(func.coalesce(func.sum(event.c.cost), 0)).where(event.c.bucket == bucket))
            if used + cost > limit:
                return False
            db.execute(insert(event).values(bucket=bucket, seen_at=now, cost=cost))
        return True

    def check(self, key, limit):
        try:
            allowed = self.reserve(key, limit)
        except SQLAlchemyError:
            raise HTTPException(503, "Rate limits are temporarily unavailable.") from None
        if not allowed:
            raise HTTPException(429, "Too many requests. Try again in a minute.", headers={"Retry-After": "60"})

    def allow_read(self, max_bytes, limit):
        try:
            allowed = self.reserve("private-pdf", limit, cost=max_bytes, window=31 * DAY)
        except SQLAlchemyError:
            raise OSError("The private storage usage guard is unavailable.") from None
        if not allowed:
            raise OSError("The private storage transfer allowance has been reached.")


class SharedPDFSlot:
    """Hold a PostgreSQL session lock while processing one PDF across instances."""

    def __init__(self, engine):
        self.engine = engine
        self.state = local()

    def acquire(self, blocking=False):
        # All callers use nonblocking admission and retry or defer when busy.
        connection = self.engine.connect()
        try:
            acquired = connection.scalar(select(func.pg_try_advisory_lock(0x41534B504446)))
            connection.commit()
        except BaseException:
            connection.invalidate()
            connection.close()
            raise
        if not acquired:
            connection.close()
            return False
        self.state.connection = connection
        return True

    def release(self):
        connection = self.state.connection
        del self.state.connection
        try:
            connection.execute(select(func.pg_advisory_unlock(0x41534B504446)))
            connection.commit()
        finally:
            # A failed unlock must never return a session-level lock to the pool.
            connection.invalidate()
            connection.close()
