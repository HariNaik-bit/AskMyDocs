from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.database import session_factory
from app.rag.gemini import GeminiBudgetExceeded, GeminiGenerator, ProviderUnavailable
from app.models import GeminiCallReservation, utcnow
from app.services.gemini_budget import GeminiBudget
from test_phase3_postgres import pytestmark, test_url


def test_shared_budget_survives_restart_and_expires(test_url):
    first = session_factory(test_url)
    restarted = session_factory(test_url)

    def budget(factory):
        return GeminiBudget(factory, per_minute=2, per_day=3)

    def reserve():
        try:
            budget(first).reserve()
        except GeminiBudgetExceeded:
            return False
        return True

    try:
        with ThreadPoolExecutor(max_workers=4) as workers:
            assert sum(workers.map(lambda _: reserve(), range(4))) == 2
        with pytest.raises(GeminiBudgetExceeded) as minute:
            budget(restarted).reserve()
        assert 1 <= minute.value.retry_after <= 60

        with first.begin() as db:
            db.execute(update(GeminiCallReservation).values(reserved_at=utcnow() - timedelta(minutes=2)))
        budget(restarted).reserve()
        with pytest.raises(GeminiBudgetExceeded) as day:
            budget(restarted).reserve()
        assert day.value.retry_after > 60

        with first.begin() as db:
            db.execute(update(GeminiCallReservation).values(reserved_at=utcnow() - timedelta(hours=25)))
        budget(restarted).reserve()
    finally:
        first.kw["bind"].dispose()
        restarted.kw["bind"].dispose()


def test_quota_errors_prevent_google_sdk_access(monkeypatch):
    def should_not_call(**kwargs):
        pytest.fail("Gemini SDK must not run if quota verification fails")

    class UnavailableFactory:
        def begin(self):
            raise OperationalError("test connection", {}, RuntimeError("private connection detail"))

    monkeypatch.setattr("app.rag.gemini.genai.Client", should_not_call)
    budget = GeminiBudget(UnavailableFactory(), per_minute=2, per_day=3)
    generator = GeminiGenerator("test-key", "test-model", reserve=budget.reserve)
    with pytest.raises(ProviderUnavailable, match="Could not verify") as failure:
        generator.generate({"question": "Example"})
    assert "private connection detail" not in str(failure.value)
