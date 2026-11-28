from time import perf_counter
import os

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.schemas.workspace import Evidence, GeneratedAnswer
from app.services.workspace import INSUFFICIENT, RagEngine
from test_phase4_tools import document
from test_phase3_postgres import SESSION, login, settings, signup, test_url
from conftest import FakeEncoder


def test_production_settings_reject_http_and_weak_secrets():
    settings = dict(app_env="production", database_url="postgresql://user@cloud.invalid/db?sslmode=verify-full",
                    gemini_api_key="synthetic", jwt_secret_key="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz012345",
                    cors_origins=["https://demo.example.com"], trusted_hosts=["testserver"],
                    refresh_cookie_secure=True)
    Settings(_env_file=None, **settings)
    for change in ({"cors_origins": ["http://demo.example.com"]}, {"refresh_cookie_secure": False},
                   {"jwt_secret_key": "x" * 60}, {"database_url": "postgresql://user@cloud.invalid/db"}):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **(settings | change))


def test_readiness_failure_is_separate_from_liveness():
    with TestClient(create_app(Settings(_env_file=None, database_url=""))) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/ready")
        assert response.status_code == 503 and response.json() == {"status": "unavailable"}
        assert response.headers["x-content-type-options"] == "nosniff"
        assert len(response.headers["x-request-id"]) == 32


@pytest.mark.skipif(not os.getenv("ASKMYDOCS_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
def test_secure_cookie_refresh_and_untrusted_origin(settings):
    settings = settings.model_copy(update={"refresh_cookie_secure": True,
                                           "cors_origins": ["https://workspace.example.com"]})
    app = create_app(settings, encoder=FakeEncoder())
    with TestClient(app, base_url="https://testserver") as client:
        email, registered = signup(client)
        assert registered.status_code == 201
        login(client, email)
        refresh = "/api/auth/refresh"
        assert client.post(refresh, headers=SESSION | {"Origin": "https://outside.example.com"}).status_code == 403
        rotated = client.post(refresh, headers=SESSION | {"Origin": "https://workspace.example.com"})
        assert rotated.status_code == 200
        cookie = rotated.headers["set-cookie"].lower()
        assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie
        assert client.get("/ready").json()["status"] == "ready"


@pytest.mark.parametrize(("text", "expected"), [
    ("Document A closes at 16:00 [1], while Document B closes at 17:00 [2].",
     "Document A closes at 16:00, while Document B closes at 17:00."),
    ("Document A closes at 16:00 [99].", INSUFFICIENT),
    ("Document A closes at 17:00 [1].", INSUFFICIENT),
])
def test_evidenced_source_markers_do_not_become_numeric_claims(text, expected):
    first = document("first", "The deck closes at 16:00.")
    second = document("second", "The deck closes at 17:00.")

    class Provider:
        def generate(self, payload):
            return GeneratedAnswer(insufficient=False, answer=text, evidence=[
                Evidence(source_id=1, quote=first.index.chunks[0].text),
                Evidence(source_id=2, quote=second.index.chunks[0].text),
            ])

    results = RagEngine(Settings(_env_file=None), Provider()).generate_verified(
        {"question": "Compare deck closing times.", "response_mode": "comparison"},
        [(doc.info, doc.index.chunks[0]) for doc in (first, second)], deadline=perf_counter() + 3)
    assert results.answer == expected
    assert len(results.citations) == (0 if expected == INSUFFICIENT else 2)
