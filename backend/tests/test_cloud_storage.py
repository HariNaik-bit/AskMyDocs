"""PostgreSQL and app restart integration with a mocked private Storage API."""
from datetime import timedelta
import json
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.database import postgres_url
from app.main import create_app
from app.models import Document, PendingPDFCleanup, utcnow
from app.services.pdf_cleanup import cleanup_ready_pdfs
from conftest import FakeEncoder, make_pdf
from test_phase3_postgres import login, pytestmark, settings, signup, test_url, upload


class PrivateBucket:
    def __init__(self):
        self.objects = {}
        self.reads = 0
        self.fail_write = False
        self.fail_delete = False

    def __call__(self, request):
        assert request.headers["apikey"] == "sb_secret_synthetic"
        assert "authorization" not in request.headers
        path = request.url.path.removeprefix("/storage/v1/")
        if path == "bucket/private-pdfs":
            return httpx.Response(200, json={"public": False})
        if request.method == "POST":
            assert request.headers["x-upsert"] == "false"
            key = path.removeprefix("object/private-pdfs/")
            assert key not in self.objects
            self.objects[key] = request.content
            return httpx.Response(503 if self.fail_write else 200)
        if request.method == "DELETE":
            assert path == "object/private-pdfs"
            if self.fail_delete:
                return httpx.Response(502)
            for key in json.loads(request.content)["prefixes"]:
                self.objects.pop(key, None)
            return httpx.Response(200, json=[])
        assert path.startswith("object/authenticated/private-pdfs/")
        self.reads += 1
        content = self.objects.get(path.removeprefix("object/authenticated/private-pdfs/"))
        return httpx.Response(200, content=content) if content else httpx.Response(404)


@pytest.fixture
def cloud_settings(settings):
    return settings.model_copy(update={
        "pdf_storage_backend": "supabase",
        "supabase_storage_url": "https://example.supabase.co",
        "supabase_storage_bucket": "private-pdfs",
        "supabase_storage_key": "sb_secret_synthetic",
        "faiss_cache_enabled": False,
    })


def cloud_app(settings, generator, bucket):
    return create_app(settings, encoder=FakeEncoder(), generator=generator,
                      storage_transport=httpx.MockTransport(bucket))


def test_remote_pdf_and_database_vectors_survive_backend_restart(settings, cloud_settings, generator):
    with TestClient(create_app(settings, encoder=FakeEncoder(), generator=generator)) as client:
        owner, registered = signup(client)
        assert registered.status_code == 201
        preexisting = upload(client, login(client, owner), "local.pdf", make_pdf("Older local file."))
        assert preexisting.status_code == 201

    bucket = PrivateBucket()
    first = cloud_app(cloud_settings, generator, bucket)
    with TestClient(first) as client:
        auth = login(client, owner)
        saved = upload(client, auth)
        assert saved.status_code == 201
        doc_id = saved.json()["id"]
        assert client.get("/ready").status_code == 200
        with first.state.db() as db:
            doc = db.get(Document, doc_id)
            stored_key = f"{doc.owner_id.hex}/{doc.storage_id.hex}.pdf"
            assert list(bucket.objects) == [stored_key]
            assert not first.state.library.pdfs.path(doc.owner_id, doc.storage_id).exists()
            assert not list(settings.faiss_storage_path.glob(f"*/{doc.storage_id.hex}.faiss"))
            assert db.get(PendingPDFCleanup, doc.storage_id) is None

    migration = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    migration.attributes["url"] = postgres_url(settings.database_url)
    with pytest.raises(DBAPIError, match="Move remote PDFs and resolve pending cleanup"):
        command.downgrade(migration, "0003")

    second = cloud_app(cloud_settings, generator, bucket)
    with TestClient(second) as client:
        auth = login(client, owner)
        other, registered = signup(client)
        assert registered.status_code == 201
        foreign_auth = login(client, other)
        preview = f"/api/documents/{doc_id}/preview?page=2"
        assert client.get(preview).status_code == 401
        assert client.get(preview, headers=foreign_auth).status_code == 404
        assert client.delete(f"/api/documents/{doc_id}", headers=foreign_auth).status_code == 404
        assert bucket.reads == 0
        response = client.get(preview, headers=auth)
        assert response.status_code == 200 and response.content.startswith(b"\x89PNG")
        assert response.headers["Cache-Control"] == "no-store"
        local_preview = f"/api/documents/{preexisting.json()['id']}/preview"
        assert client.get(local_preview, headers=auth).status_code == 200
        search = client.post("/api/documents/search", headers=auth,
                             json={"query": "When does the observatory open?", "document_ids": [doc_id]})
        assert search.status_code == 200
        assert any(result["page"] == 2 and "observatory" in result["excerpt"] for result in search.json())
        assert bucket.reads == 1
        original = bucket.objects[stored_key]
        bucket.objects[stored_key] = make_pdf("Unexpected private bytes.", "Another page.")
        assert client.get(preview, headers=auth).status_code == 503
        bucket.objects[stored_key] = original
        assert client.delete(f"/api/documents/{doc_id}", headers=auth).status_code == 204
        assert stored_key not in bucket.objects


def test_failed_remote_operations_leave_durable_cleanup(cloud_settings, generator):
    bucket = PrivateBucket()
    application = cloud_app(cloud_settings, generator, bucket)
    with TestClient(application) as client:
        owner, _ = signup(client)
        auth = login(client, owner)
        bucket.fail_write = True
        assert upload(client, auth).status_code == 503
        assert client.get("/api/documents", headers=auth).json() == []
        assert len(bucket.objects) == 1
        bucket.fail_write = False
        response = upload(client, auth)
        assert response.status_code == 201
        bucket.fail_delete = True
        assert client.delete(f"/api/documents/{response.json()['id']}", headers=auth).status_code == 204
        assert client.get("/api/documents", headers=auth).json() == []
        assert len(bucket.objects) == 2
        with application.state.db() as db:
            keys = {key.rsplit("/", 1)[1].removesuffix(".pdf") for key in bucket.objects}
            rows = [row for row in db.scalars(select(PendingPDFCleanup)) if row.storage_id.hex in keys]
            assert len(rows) == 2
            assert all(row.available_at > utcnow() for row in rows)
            for row in rows:
                row.available_at = utcnow() - timedelta(seconds=1)
            db.commit()

    bucket.fail_delete = False
    restarted = cloud_app(cloud_settings, generator, bucket)
    with TestClient(restarted), restarted.state.db() as db:
        assert cleanup_ready_pdfs(db, restarted.state.library.remote_pdfs) == (2, 0)
        assert bucket.objects == {}
        assert cleanup_ready_pdfs(db, restarted.state.library.remote_pdfs) == (0, 0)
