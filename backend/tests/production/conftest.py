import os
from pathlib import Path
from secrets import token_urlsafe

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.api import auth, release
from app.core.config import Settings
from app.core.release_access import ReleaseBoundary
from app.core.security import passwords
from app.database import postgres_url
from app.services.preview_controls import SharedUsage

@pytest.fixture(scope="session")
def factory():
    raw = os.environ.get("ASKMYDOCS_TEST_DATABASE_URL", "")
    if not raw or os.environ.get("ASKMYDOCS_DISPOSABLE_TEST") != "1":
        pytest.skip("Use run-isolated-tests.py for an owned disposable database")
    url = postgres_url(raw)
    assert url.host == "127.0.0.1" and url.database == "postgres"
    engine = create_engine(url, hide_parameters=True, pool_size=12)
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    cfg.attributes["url"] = url
    command.upgrade(cfg, "head")
    command.check(cfg)
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA askmydocs_preview_vercel"))
    cfg.attributes["url"] = url.update_query_dict({"options": "-csearch_path=askmydocs_preview_vercel"})
    command.upgrade(cfg, "0006")
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture(autouse=True)
def clear(factory):
    with factory.begin() as db:
        db.execute(text("TRUNCATE public.users, public.release_invitations, public.release_consents, "
                        "public.release_document_approvals, public.pending_pdf_cleanup, public.preview_usage_events, "
                        "public.gemini_call_reservations, askmydocs_preview_vercel.gemini_call_reservations, "
                        "askmydocs_preview_vercel.preview_usage_events CASCADE"))


@pytest.fixture
def settings(factory):
    # Synthetic loopback SQL transport is used only by this disposable test fixture.
    return Settings(_env_file=None, database_url=str(factory.kw["bind"].url),
                    jwt_secret_key=token_urlsafe(48)).model_copy(update={
        "vercel_production": True, "app_env": "production", "refresh_cookie_secure": True,
        "cors_origins": ["https://testserver"], "trusted_hosts": ["testserver"],
        "pdf_storage_backend": "supabase", "faiss_cache_enabled": False,
    })


@pytest.fixture
def client(factory, settings, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    app = FastAPI()
    app.state.settings = settings
    app.state.db = factory
    app.state.jwt_secret = settings.jwt_secret_key
    app.state.dummy_password_hash = passwords.hash("synthetic-password-only")
    app.state.auth_limits = SharedUsage(factory, "auth")
    app.state.ai_limits = SharedUsage(factory, "ai")
    app.include_router(auth.router)
    app.include_router(release.router)
    @app.get("/private")
    def private(user: auth.CurrentUser):
        return {"id": str(user.id)}
    # Use a private /api route to exercise ingress too.
    @app.get("/api/private")
    def api_private(user: auth.CurrentUser):
        return {"id": str(user.id)}
    app.add_middleware(ReleaseBoundary, factory=factory, settings=settings)
    with TestClient(app, base_url="https://testserver", headers={
        "x-vercel-ip-country": "IN", "x-vercel-forwarded-for": "8.8.8.8",
        "X-AskMyDocs-Session": "1", "Origin": "https://testserver",
    }) as client:
        yield client
