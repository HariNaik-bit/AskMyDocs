"""Reserve provider capacity in PostgreSQL before each outbound Gemini attempt."""
from datetime import timedelta
from math import ceil

from sqlalchemy import delete, func, select, insert
from sqlalchemy.exc import SQLAlchemyError

from app.models import GeminiCallReservation
from app.rag.gemini import GeminiBudgetExceeded, ProviderUnavailable

# PostgreSQL releases this app-specific lock when the transaction ends.
GEMINI_BUDGET_LOCK = 0x41534B4D594149
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


class GeminiBudget:
    def __init__(self, factory, *, per_minute: int, per_day: int, schema: str | None = None):
        self.factory = factory
        from sqlalchemy import MetaData
        if schema not in (None, "askmydocs_preview_vercel"):
            raise ValueError("Unapproved shared Gemini schema")
        self.table = GeminiCallReservation.__table__.to_metadata(MetaData(), schema=schema)
        self.per_minute = per_minute
        self.per_day = per_day

    def reserve(self):
        try:
            with self.factory.begin() as db:
                db.execute(select(func.pg_advisory_xact_lock(GEMINI_BUDGET_LOCK)))
                now = db.scalar(select(func.clock_timestamp()))
                cutoff = now - MINUTE
                event = self.table
                recent = event.c.reserved_at > cutoff
                db.execute(delete(event).where(event.c.reserved_at <= now - DAY))
                day_count, day_first, minute_count, minute_first = db.execute(select(
                    func.count(),
                    func.min(event.c.reserved_at),
                    func.count().filter(recent),
                    func.min(event.c.reserved_at).filter(recent),
                )).one()
                waits = []
                if day_count >= self.per_day:
                    waits.append((day_first + DAY - now).total_seconds())
                if minute_count >= self.per_minute:
                    waits.append((minute_first + MINUTE - now).total_seconds())
                if waits:
                    raise GeminiBudgetExceeded(max(1, ceil(max(waits))))
                db.execute(insert(event).values(reserved_at=now))
        except SQLAlchemyError:
            raise ProviderUnavailable("Could not verify the Gemini call budget. Try again shortly.") from None
