from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
from secrets import token_urlsafe
import sys
from threading import Event
from types import SimpleNamespace
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.api.preview_uploads import router
from app.core.config import Settings
from app.core.security import access_token
from app.database import session_factory
from app.models import AuthSession, Document, DocumentChunk, GeminiCallReservation, PendingPDFCleanup, PreviewUpload, User, utcnow
from app.services.document_info import document_info
from app.services.object_storage import SupabasePDFStorage
from app.services.pdf import extract_pages
from app.services.preview_controls import SharedPDFSlot, SharedUsage

LIMIT = 10 * 1024**2
ORIGIN = "https://synthetic-preview-fixture.supabase.co"
BUCKET = "private-pdfs"
SYNTHETIC = "sb_secret_synthetic"
PDF = runpy.run_path(str(ROOT / "scripts/hostless_smoke.py"))["synthetic_pdf"](12)
assert len(PDF) == LIMIT
pg = URL.create("postgresql+psycopg", username="postgres", password=os.environ["ASKMYDOCS_POC_DB_PASSWORD"],
                host="127.0.0.1", port=int(os.environ["ASKMYDOCS_POC_DB_PORT"]), database="postgres")
factories = [session_factory(pg.render_as_string(hide_password=False)) for _ in range(2)]
cfg = Config(str(ROOT / "backend/alembic.ini"))
cfg.attributes["url"] = pg
objects, tokens = {}, {}
started, continue_upload = Event(), Event()


def transport(request):
    path, method = request.url.path.removeprefix("/storage/v1/"), request.method
    if path.startswith("object/upload/sign/") and method == "PUT":
        key = path.removeprefix(f"object/upload/sign/{BUCKET}/")
        grant = request.url.params.get("token")
        assert request.headers.get("apikey") is None and request.headers.get("authorization") is None
        if tokens.get(grant) != key or key in objects:
            return httpx.Response(403)
        objects[key] = request.content
        return httpx.Response(200, json={})
    assert request.headers["apikey"] == SYNTHETIC and "Authorization" not in request.headers
    if path == f"bucket/{BUCKET}":
        return httpx.Response(200, json={"public": False})
    if path.startswith("object/upload/sign/") and method == "POST":
        assert request.headers["x-upsert"] == "false"
        key = path.removeprefix(f"object/upload/sign/{BUCKET}/")
        token = uuid4().hex
        tokens[token] = key
        # Deliberately send an unexpected origin to exercise server-side pinning.
        return httpx.Response(200, json={"url": f"https://different.invalid/{path}?token={token}"})
    if path.startswith("object/authenticated/") and method == "GET":
        key = path.removeprefix(f"object/authenticated/{BUCKET}/")
        return httpx.Response(200, content=objects[key]) if key in objects else httpx.Response(404)
    if path == f"object/{BUCKET}" and method == "DELETE":
        for key in json.loads(request.content)["prefixes"]:
            objects.pop(key, None)
        return httpx.Response(200, json=[])
    raise AssertionError((method, path))


class FakeIndexingLibrary:
    """Exercise the real API, lease and Storage adapter. Indexing is isolated from FAISS."""
    def __init__(self, remote):
        self.remote_pdfs = remote

    def upload(self, db, owner, name, data, upload_id, *, document_id, on_stage, on_commit):
        pages = extract_pages(data, 200)
        on_stage("embedding")
        if name == "blocking.pdf":
            started.set()
            assert continue_upload.wait(15)
        row = Document(id=document_id, owner_id=owner, original_name=name, storage_backend="supabase",
                       storage_scope=self.remote_pdfs.scope, size=len(data), page_count=len(pages),
                       content_hash=sha256(data).hexdigest(), chunk_count=1, embedding_model="synthetic-test-only",
                       chunk_size=700, chunk_overlap=100, index_hash="0" * 64)
        db.add(row)
        on_commit(db)
        db.commit()
        return document_info(row)

    def get(self, db, owner, doc_id):
        row = db.scalar(select(Document).where(Document.id == doc_id, Document.owner_id == owner))
        if row is None:
            raise KeyError(doc_id)
        return row


def verify_preview_settings():
    values = dict(
        _env_file=None, app_env="production", vercel_preview=True, faiss_cache_enabled=False,
        pdf_storage_backend="supabase", supabase_storage_url=ORIGIN, supabase_storage_bucket=BUCKET,
        supabase_storage_key=SYNTHETIC, jwt_secret_key=token_urlsafe(48),
        refresh_cookie_secure=True, trusted_hosts=["preview.example.invalid"],
        cors_origins=["https://preview.example.invalid"], gemini_api_key="synthetic-test-only",
    )
    base = "postgresql://synthetic:synthetic@ep-preview.example.invalid/neondb"
    query = "?sslmode=verify-full&sslrootcert=system&channel_binding=require&options=-csearch_path%3D"
    Settings(database_url=base + query + "askmydocs_preview_synthetic", **values)
    for invalid in (
        base + query + "public",
        base + query.replace("=require", "=prefer") + "askmydocs_preview_synthetic",
        base.replace("ep-preview.", "ep-preview-pooler.") + query + "askmydocs_preview_synthetic",
    ):
        try:
            Settings(database_url=invalid, **values)
        except ValueError:
            continue
        raise AssertionError("Preview accepted unsafe connectivity settings")
    print("PASS preview requires an isolated schema, direct connection and strict Neon TLS")


def claims(factory, owner, jwt_secret, settings):
    with factory.begin() as db:
        session = AuthSession(id=uuid4(), user_id=owner, refresh_hash="0" * 64,
                              expires_at=utcnow() + timedelta(days=1))
        db.add(session)
    return {"Authorization": "Bearer " + access_token(settings, jwt_secret, owner, session.id)}


def post_ticket(client, auth, *, body=PDF, name="blocking.pdf"):
    return client.post("/api/documents/uploads/tickets", headers=auth,
                       json={"filename": name, "size": len(body), "sha256": sha256(body).hexdigest()})


remote = SupabasePDFStorage(ORIGIN, BUCKET, SYNTHETIC, max_bytes=LIMIT, transport=httpx.MockTransport(transport))
try:
    verify_preview_settings()
    with factories[0]() as db:
        assert db.scalar(text("SELECT current_database()")) == "postgres"
        assert db.scalar(text("SELECT current_user")) == "postgres"
        assert not db.scalar(text("SELECT to_regclass('public.alembic_version') IS NOT NULL"))
    command.upgrade(cfg, "0005")
    with factories[0].begin() as db:
        alice = User(full_name="Synthetic Alice", email="alice@example.com", password_hash="test")
        bob = User(full_name="Synthetic Bob", email="bob@example.com", password_hash="test")
        db.add_all([alice, bob])
        db.flush()
        owner, other = alice.id, bob.id
        legacy = Document(owner_id=owner, original_name="legacy.pdf", size=1, page_count=1, content_hash="legacy",
                          chunk_count=1, embedding_model="original", chunk_size=700, chunk_overlap=100, index_hash="legacy")
        db.add(legacy)
        db.flush()
        legacy_id = legacy.id
        db.add(DocumentChunk(document_id=legacy_id, page=1, position=0, text="Synthetic", vector=b"legacy-vector"))
        db.add(GeminiCallReservation(reserved_at=utcnow()))
    command.upgrade(cfg, "0006")
    command.upgrade(cfg, "0007")
    command.check(cfg)
    command.downgrade(cfg, "0006")
    with factories[0]() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0006"

    secret = token_urlsafe(48)
    settings = SimpleNamespace(access_token_expire_minutes=10, jwt_algorithm="HS256", vercel_production=False)
    headers = claims(factories[0], owner, secret, settings)
    other_headers = claims(factories[1], other, secret, settings)
    clients = []
    for factory in factories:
        app = FastAPI()
        app.state.db = factory
        app.state.settings = settings
        app.state.jwt_secret = secret
        app.state.auth_limits = SharedUsage(factory, "auth")
        app.state.upload_slots = SharedPDFSlot(factory.kw["bind"])
        app.state.library = FakeIndexingLibrary(remote)
        app.include_router(router)
        clients.append(TestClient(app))
    first, second = clients
    assert post_ticket(first, {}).status_code == 401
    assert post_ticket(first, headers, body=PDF + b"x").status_code == 413
    issued = post_ticket(first, headers)
    assert issued.status_code == 201, issued.text
    body = issued.json()
    ticket_id = UUID(body["id"])
    upload_url = body["upload_url"]
    assert upload_url.startswith(ORIGIN + "/") and SYNTHETIC not in upload_url
    with httpx.Client(transport=httpx.MockTransport(transport)) as browser:
        assert browser.put(upload_url, content=PDF, headers={"Content-Type": "application/pdf"}).status_code == 200
        assert browser.put(upload_url, content=PDF).status_code == 403
    path = f"/api/documents/uploads/tickets/{ticket_id}"
    assert second.get(path, headers=other_headers).status_code == 404
    assert second.post(path + "/finalize", headers=other_headers).status_code == 404

    with ThreadPoolExecutor(max_workers=2) as executor:
        future = executor.submit(first.post, path + "/finalize", headers=headers)
        try:
            assert started.wait(12)
            stage = second.get(path, headers=headers)
            assert stage.json() == {"stage": "embedding"}
            assert second.post(path + "/finalize", headers=headers).status_code == 202
        finally:
            continue_upload.set()
        finalized = future.result(timeout=15)
    assert finalized.status_code == 201 and finalized.json()["id"] == str(ticket_id)
    assert second.post(path + "/finalize", headers=headers).status_code == 200

    hostile = post_ticket(first, headers, name="invalid.pdf", body=b"not a pdf").json()
    with httpx.Client(transport=httpx.MockTransport(transport)) as browser:
        assert browser.put(hostile["upload_url"], content=b"not a pdf").status_code == 200
    invalid = first.post(f'/api/documents/uploads/tickets/{hostile["id"]}/finalize', headers=headers)
    assert invalid.status_code == 422
    print("PASS 10 MiB signed route, pinned host, no overwrite, owner checks, concurrent lease, replay and invalid PDF")

    usage = [SharedUsage(factory, "test") for factory in factories]
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(lambda i: usage[i % 2].reserve("window", 2), range(8))) == 2
    budget = SharedUsage(factories[0], "transfer-test")
    budget.allow_read(LIMIT, LIMIT)
    try:
        budget.allow_read(LIMIT, LIMIT)
    except OSError:
        pass
    else:
        raise AssertionError("Egress quota did not refuse over-budget read")
    print("PASS cross-instance rate window and transfer budget refusal")

    os.environ["CRON_SECRET"] = token_urlsafe(48)
    assert first.get("/api/documents/uploads/cleanup").status_code == 403
    with factories[0].begin() as db:
        for row in db.scalars(select(PendingPDFCleanup)):
            row.available_at = utcnow() - timedelta(minutes=1)
    cleanup = second.get("/api/documents/uploads/cleanup", headers={"Authorization": f"Bearer {os.environ['CRON_SECRET']}"})
    assert cleanup.json() == {"settled": 2, "retrying": 0} and not objects
    with factories[0].begin() as db:
        row = db.get(PreviewUpload, ticket_id)
        row.lease_until = utcnow() + timedelta(minutes=1)
    try:
        command.downgrade(cfg, "0005")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Downgrade ignored active lease")
    with factories[0].begin() as db:
        db.get(PreviewUpload, ticket_id).lease_until = None
    command.downgrade(cfg, "0005")
    with factories[1]() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0005"
        assert db.scalar(select(DocumentChunk.vector).where(DocumentChunk.document_id == legacy_id)) == b"legacy-vector"
        assert db.scalar(select(GeminiCallReservation.id)) is not None
        assert db.get(Document, ticket_id) is not None
    command.upgrade(cfg, "0006")
    command.upgrade(cfg, "0007")
    command.check(cfg)
    command.downgrade(cfg, "0006")
    print("PASS cleanup, active-lease rollback guard, 0006 to 0005 preservation, re-upgrade and no schema drift")
finally:
    remote.close()
    for factory in factories:
        factory.kw["bind"].dispose()
