import json
import logging
from socket import gaierror
from ssl import SSLCertVerificationError
from types import SimpleNamespace

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.preview_health_host import deployment_health_host
from app.main import create_app
from app.services import readiness


STABLE_HOST = "protected.example.invalid"
GENERATED_HOST = "askmydocs-preview-abcdefghj-example.vercel.app"
PREVIEW_SCHEMA = "askmydocs_preview_vercel"
STORAGE_KEY = "sb_secret_synthetic-never-log-this"
PASSWORD = "synthetic-db-password-never-log-this"
TOKEN = "synthetic-token-never-log-this"
DOCUMENT = "synthetic-private-document-never-log-this"
DB_URL = (f"postgresql://user:{PASSWORD}@db.example.invalid/db"
          f"?sslmode=verify-full&sslrootcert=system&channel_binding=require"
          f"&options=-csearch_path%3D{PREVIEW_SCHEMA}")


class FakeDatabase:
    def __init__(self):
        self.kw = {"bind": SimpleNamespace(url=make_url(DB_URL), dispose=lambda: None)}
        self.failure = {}
        self.schema = (PREVIEW_SCHEMA, True)
        self.revisions = ["0006"]
        self.tls_active = True
        self.tls_parameters = {
            "sslmode": "verify-full", "sslrootcert": "system", "channel_binding": "require",
        }
        self.queries = []
        self.closed = False

    def __call__(self):
        return self

    def execute(self, statement):
        sql = str(statement)
        if sql == "SELECT 1":
            check = "neon_connection"
        elif "current_schema()" in sql:
            check = "preview_schema"
        elif "alembic_version" in sql:
            assert f"{PREVIEW_SCHEMA}.alembic_version" in sql
            check = "preview_revision_0006"
        else:
            assert "gemini_call_reservations" in sql
            check = "gemini_quota_table"
        self.queries.append(check)
        if check in self.failure:
            raise OperationalError(None, None, self.failure[check])
        return SimpleNamespace(one=lambda: self.schema,
                               scalars=lambda: SimpleNamespace(all=lambda: self.revisions))

    def connection(self):
        return SimpleNamespace(connection=SimpleNamespace(driver_connection=SimpleNamespace(
            info=SimpleNamespace(get_parameters=lambda: self.tls_parameters),
            pgconn=SimpleNamespace(ssl_in_use=self.tls_active),
        )))

    def close(self):
        self.closed = True


@pytest.fixture
def diagnostic_app(monkeypatch, generator, tmp_path):
    database = FakeDatabase()
    bundle = tmp_path / "ca-certificates.crt"
    bundle.write_bytes(b"synthetic test of readable nonempty CA file")
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    monkeypatch.setattr(readiness, "DEBIAN_CA_BUNDLE", bundle)
    monkeypatch.setattr(readiness.pq, "__impl__", "binary")
    settings = Settings(
        _env_file=None, app_env="production", database_url=DB_URL, vercel_preview=True,
        pdf_storage_backend="supabase", faiss_cache_enabled=False, refresh_cookie_secure=True,
        gemini_api_key=TOKEN, jwt_secret_key="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        cors_origins=[f"https://{STABLE_HOST}"], trusted_hosts=[STABLE_HOST],
        supabase_storage_url="https://synthetic.supabase.co", supabase_storage_bucket="private-pdfs",
        supabase_storage_key=STORAGE_KEY,
    )
    for key, value in (("VERCEL", "1"), ("VERCEL_ENV", "preview"), ("VERCEL_URL", GENERATED_HOST)):
        monkeypatch.setenv(key, value)
    monkeypatch.setattr("app.main.session_factory", lambda _url: database)
    storage = SimpleNamespace(status=200, payload={"public": False}, cause=None, timeout=False)

    def handler(request):
        assert request.method == "GET" and request.url.path == "/storage/v1/bucket/private-pdfs"
        assert request.headers["apikey"] == STORAGE_KEY and "authorization" not in request.headers
        if storage.cause:
            raise httpx.ConnectError(f"Authorization: Bearer {TOKEN}", request=request) from storage.cause
        if storage.timeout:
            raise httpx.ConnectTimeout(TOKEN, request=request)
        return httpx.Response(storage.status, json=storage.payload)

    app = create_app(settings, generator=generator, storage_transport=httpx.MockTransport(handler))
    with TestClient(app, base_url=f"https://{GENERATED_HOST}") as client:
        yield client, database, storage


def events(caplog):
    result = {}
    for record in caplog.records:
        if record.name != "uvicorn.error":
            continue
        data = json.loads(record.getMessage())
        assert set(data) == {"check", "status", "error_category", "elapsed_ms"}
        assert data["check"] not in result
        assert isinstance(data["elapsed_ms"], (int, float)) and data["elapsed_ms"] >= 0
        assert record.exc_info is None
        result[data["check"]] = (data["status"], data["error_category"])
    for secret in (DB_URL, PASSWORD, STORAGE_KEY, TOKEN, DOCUMENT, "Authorization:"):
        assert secret not in caplog.text
    return result


def test_readiness_records_only_allowlisted_fields(diagnostic_app, caplog):
    client, database, _storage = diagnostic_app
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        response = client.get("/ready", headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200 and response.json()["status"] == "ready"
    assert database.closed
    assert events(caplog) == dict.fromkeys(
        ["debian_ca_bundle", "neon_connection", "neon_strict_tls",
         "preview_schema", "preview_revision_0006", "gemini_quota_table",
         "neon_session_cleanup", "supabase_private_bucket"], ("pass", None),
    )


@pytest.mark.parametrize(("message", "category"), [
    ("could not translate host name", "dns"),
    ("could not load system root certificates", "tls_trust_store"),
    ("SSL error: certificate verify failed", "tls_certificate"),
    ("server certificate does not match host name", "tls_hostname"),
    ("channel binding required, but server did not offer it", "channel_binding"),
    ("password authentication failed", "password_authentication"),
    ("connection refused", "connection_refused"),
    ("timeout expired", "timeout"),
    ("unexpected startup failure", "connection"),
])
def test_neon_failure_is_classified_without_driver_text(diagnostic_app, caplog, message, category):
    client, database, _storage = diagnostic_app
    database.failure["neon_connection"] = psycopg.OperationalError(f"{message}: {DB_URL} {TOKEN} {DOCUMENT}")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        response = client.get("/ready")
    assert response.status_code == 503 and response.json() == {"status": "unavailable"}
    assert database.queries == ["neon_connection"] and database.closed
    recorded = events(caplog)
    assert recorded["neon_connection"] == ("fail", category)
    assert recorded["supabase_private_bucket"] == ("pass", None)


@pytest.mark.parametrize(("check", "error_type", "category"), [
    ("preview_schema", psycopg.errors.InsufficientPrivilege, "permission_denied"),
    ("preview_schema", psycopg.errors.InvalidSchemaName, "schema_missing"),
    ("gemini_quota_table", psycopg.errors.UndefinedTable, "table_missing"),
    ("gemini_quota_table", psycopg.errors.UndefinedColumn, "column_missing"),
    ("gemini_quota_table", psycopg.errors.InsufficientPrivilege, "permission_denied"),
])
def test_schema_and_quota_failures_are_separate(diagnostic_app, caplog, check, error_type, category):
    client, database, _storage = diagnostic_app
    database.failure[check] = error_type(f"{DOCUMENT} {TOKEN}")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").status_code == 503
    assert events(caplog)[check] == ("fail", category)


def test_readiness_requires_the_isolated_schema(diagnostic_app, caplog):
    client, database, _storage = diagnostic_app
    database.schema = ("public", True)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").status_code == 503
    assert events(caplog)["preview_schema"] == ("fail", "schema_mismatch")
    assert "gemini_quota_table" not in database.queries


@pytest.mark.parametrize(("status", "category"), [
    (401, "authentication"), (403, "permission_denied"), (404, "bucket_not_found"),
    (502, "upstream_error"), (200, "bucket_not_private"),
])
def test_supabase_status_and_bucket_privacy_fail_closed(diagnostic_app, caplog, status, category):
    client, _database, storage = diagnostic_app
    storage.status = status
    storage.payload = {"public": True, "message": f"{STORAGE_KEY} {DOCUMENT}"}
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").json() == {"status": "unavailable"}
    assert events(caplog)["supabase_private_bucket"] == ("fail", category)


@pytest.mark.parametrize(("cause", "category"), [
    (gaierror(-2, TOKEN), "dns"),
    (SSLCertVerificationError(1, TOKEN), "tls_certificate"),
    (ConnectionRefusedError(TOKEN), "connection"),
    (None, "timeout"),
])
def test_supabase_connectivity_failure_has_no_raw_error(diagnostic_app, caplog, cause, category):
    client, _database, storage = diagnostic_app
    storage.cause = cause
    storage.timeout = cause is None
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").status_code == 503
    assert events(caplog)["supabase_private_bucket"] == ("fail", category)


def test_generated_host_is_limited_to_health_gets(diagnostic_app):
    client, _database, _storage = diagnostic_app
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health", headers={"Host": STABLE_HOST}).status_code == 200
    assert client.get("/health", headers={"Host": "other.vercel.app"}).status_code == 400
    assert client.get("/health", headers={"Host": f"www.{GENERATED_HOST}"}).status_code == 400
    assert client.post("/ready").status_code == 400
    assert client.get("/").status_code == 400
    assert client.get("/api/auth/me").status_code == 400


@pytest.mark.parametrize(("environment", "url"), [
    ("production", GENERATED_HOST), ("preview", "*.vercel.app"),
    ("preview", f"https://{GENERATED_HOST}"), ("preview", "outside.example.invalid"),
])
def test_generated_host_is_exact_and_preview_only(monkeypatch, environment, url):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", environment)
    monkeypatch.setenv("VERCEL_URL", url)
    assert deployment_health_host() is None


@pytest.mark.parametrize("case", ["incorrect_path", "missing", "empty"])
def test_ca_bundle_has_to_be_present_and_readable(diagnostic_app, caplog, monkeypatch, case):
    client, _database, _storage = diagnostic_app
    if case == "incorrect_path":
        monkeypatch.setenv("SSL_CERT_FILE", TOKEN)
    elif case == "missing":
        readiness.DEBIAN_CA_BUNDLE.unlink()
    else:
        readiness.DEBIAN_CA_BUNDLE.write_bytes(b"")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").json() == {"status": "unavailable"}
    assert events(caplog)["debian_ca_bundle"][0] == "fail"


@pytest.mark.parametrize(("key", "value"), [
    ("sslmode", "require"), ("sslrootcert", TOKEN), ("channel_binding", "prefer"),
])
def test_live_driver_options_are_checked(diagnostic_app, caplog, key, value):
    client, database, _storage = diagnostic_app
    database.tls_parameters[key] = value
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").status_code == 503
    assert events(caplog)["neon_strict_tls"] == ("fail", "tls")
    assert database.queries == ["neon_connection"]


def test_live_driver_must_report_tls_active(diagnostic_app, caplog):
    client, database, _storage = diagnostic_app
    database.tls_active = False
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").status_code == 503
    assert events(caplog)["neon_strict_tls"] == ("fail", "tls")


@pytest.mark.parametrize("versions", [[], ["0005"], ["0006", "0006"], [TOKEN]])
def test_version_probe_requires_single_preview_revision(diagnostic_app, caplog, versions):
    client, database, _storage = diagnostic_app
    database.revisions = versions
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        assert client.get("/ready").status_code == 503
    assert events(caplog)["preview_revision_0006"] == ("fail", "revision_mismatch")
    assert "gemini_quota_table" not in database.queries
