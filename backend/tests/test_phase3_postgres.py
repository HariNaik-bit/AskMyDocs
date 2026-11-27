"""Integration tests against an isolated PostgreSQL schema, with Gemini mocked."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Event
from uuid import uuid4

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import Settings
from app.database import postgres_url
from app.main import create_app
from app.models import Document, User, utcnow
from conftest import FakeEncoder, make_pdf

pytestmark = pytest.mark.skipif(not os.getenv("ASKMYDOCS_TEST_DATABASE_URL"),
                                reason="set ASKMYDOCS_TEST_DATABASE_URL to an isolated PostgreSQL database")
SESSION = {"X-AskMyDocs-Session": "1"}
PASSWORD = "TestingPassword123"
SAMPLE = make_pdf("The aquarium closes at 6 p.m.", "The observatory opens at 9 a.m.")


@pytest.fixture(scope="module")
def test_url():
    url = postgres_url(os.environ["ASKMYDOCS_TEST_DATABASE_URL"])
    schema = f"phase3_{uuid4().hex}"
    engine = create_engine(url, hide_parameters=True)
    with engine.begin() as conn:
        assert int(conn.exec_driver_sql("SHOW server_version_num").scalar_one()) >= 150000
        conn.execute(CreateSchema(schema))
    scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["url"] = scoped
    try:
        command.upgrade(config, "head")
        command.check(config)
        yield scoped.render_as_string(hide_password=False)
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@pytest.fixture
def settings(test_url, tmp_path):
    return Settings(_env_file=None, database_url=test_url, jwt_secret_key="integration-secret-only-" * 3,
                    pdf_storage_path=tmp_path / "pdf", faiss_storage_path=tmp_path / "vectors", min_similarity=0.5)


@pytest.fixture
def app(settings, generator):
    return create_app(settings, encoder=FakeEncoder(), generator=generator)


@pytest.fixture
def client(app):
    with TestClient(app) as instance:
        yield instance


def signup(client, email=None, password=PASSWORD):
    email = email or f"test-{uuid4().hex}@example.com"
    response = client.post("/api/auth/register", headers=SESSION,
                           json={"email": email, "password": password,
                                 "confirm_password": password, "full_name": "Sample User"})
    return email, response


def login(client, email, password=PASSWORD):
    result = client.post("/api/auth/login", headers=SESSION, json={"email": email, "password": password})
    assert result.status_code == 200, result.text
    return {"Authorization": f"Bearer {result.json()['access_token']}"}


def upload(client, auth, name="observatory.pdf", content=SAMPLE, **params):
    return client.post("/api/documents/upload", params={"filename": name, **params},
                       content=content, headers={**auth, "Content-Type": "application/pdf"})


def test_auth_validation_and_constraints(client, app):
    email, response = signup(client)
    assert response.status_code == 201
    assert "password" not in response.text
    assert signup(client, email.upper())[1].status_code == 409
    assert signup(client, "invalid-email")[1].status_code == 422
    weak = signup(client, password="weak")[1]
    assert weak.status_code == 422 and "weak" not in weak.text
    registration = client.post("/api/auth/register", headers=SESSION, json={
        "full_name": "Sample User", "email": "test@example.com",
        "password": "PasswordWithoutNumber", "confirm_password": "PasswordWithoutNumber",
    })
    assert registration.status_code == 422
    assert "PasswordWithoutNumber" not in registration.text
    assert client.get("/api/documents").status_code == 401
    assert client.get("/api/documents", headers={"Authorization": "Bearer invalid"}).status_code == 401
    incorrect = client.post("/api/auth/login", headers=SESSION, json={"email": email, "password": "invalid"})
    assert incorrect.status_code == 401 and incorrect.json()["detail"] == "Invalid email or password."
    auth = login(client, email)
    claims = jwt.decode(auth["Authorization"].split()[1], app.state.jwt_secret, algorithms=["HS256"],
                        issuer="askmydocs")
    claims["exp"] = utcnow() - timedelta(seconds=1)
    expired = jwt.encode(claims, app.state.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    with app.state.db() as db:
        stored = db.scalar(select(User).where(User.email == email))
        assert stored.password_hash.startswith("$argon2id$")
        assert stored.password_hash != PASSWORD


def test_cookie_rotation_logout_and_password_change(client, app):
    email, _ = signup(client)
    old_access = login(client, email)
    old_cookie = client.cookies.get("askmydocs_refresh")
    assert old_cookie
    assert client.post("/api/auth/refresh").status_code == 403
    assert client.post("/api/auth/refresh", headers={**SESSION, "Origin": "https://untrusted.example"}).status_code == 403
    result = client.post("/api/auth/refresh", headers={**SESSION, "Origin": "http://127.0.0.1:5174"})
    new_cookie = client.cookies.get("askmydocs_refresh")
    assert result.status_code == 200 and old_cookie != new_cookie
    assert "httponly" in result.headers["set-cookie"].lower()
    with TestClient(app) as replay:
        replay.cookies.set("askmydocs_refresh", old_cookie, path="/api/auth")
        assert replay.post("/api/auth/refresh", headers=SESSION).status_code == 401
    assert client.patch("/api/auth/me", headers=old_access, json={"full_name": "Updated User"}).json()["full_name"] == "Updated User"
    assert client.post("/api/auth/logout", headers=SESSION).status_code == 204
    assert client.get("/api/auth/me", headers=old_access).status_code == 401
    auth = login(client, email)
    values = {"current_password": "wrong", "password": "ReplacementPassword123",
              "confirm_password": "ReplacementPassword123"}
    assert client.post("/api/auth/change-password", headers={**SESSION, **auth}, json=values).status_code == 400
    values["current_password"] = PASSWORD
    assert client.post("/api/auth/change-password", headers={**SESSION, **auth}, json=values).status_code == 204
    assert client.get("/api/auth/me", headers=auth).status_code == 401
    assert client.post("/api/auth/login", headers=SESSION, json={"email": email, "password": PASSWORD}).status_code == 401
    assert client.get("/api/auth/me", headers=login(client, email, values["password"])).status_code == 200


def test_document_conversation_and_citations_survive_restart(settings, generator):
    app = create_app(settings, encoder=FakeEncoder(), generator=generator)
    with TestClient(app) as client:
        email, _ = signup(client)
        auth = login(client, email)
        created = upload(client, auth)
        assert created.status_code == 201, created.text
        doc = created.json()
        assert upload(client, auth, name="copy.pdf").status_code == 409
        assert upload(client, auth, "second.pdf", make_pdf("Separate synthetic record")).status_code == 201
        chat = client.post("/api/conversations", headers=auth).json()
        question = {"question": "When does the observatory open?", "conversation_id": chat["id"],
                    "document_ids": [doc["id"]]}
        answer = client.post("/api/chat/ask", headers=auth, json=question)
        assert answer.status_code == 200, answer.text
        assert answer.json()["citations"][0]["page"] == 2
        followup = client.post("/api/chat/ask", headers=auth, json={**question, "question": "When does it open?"})
        assert followup.status_code == 200
        assert generator.payloads[-1]["previous_questions"] == [question["question"]]
        assert client.post("/api/chat/ask", headers=auth, json={**question, "regenerate": True}).status_code == 200
        assert client.post("/api/auth/logout", headers=SESSION).status_code == 204

    restarted = create_app(settings, encoder=FakeEncoder(), generator=generator)
    with TestClient(restarted) as client:
        auth = login(client, email)
        base = f"/api/documents/{doc['id']}"
        assert client.get(f"{base}/preview?page=2", headers=auth).content.startswith(bytes.fromhex("89504e47"))
        assert client.get(f"{base}/status", headers=auth).json() == {"stage": "ready"}
        assert client.get(f"{base}/pages/3", headers=auth).status_code == 404
        search = {"query": "observatory", "document_ids": [doc["id"]]}
        assert client.post("/api/documents/search", headers=auth, json=search).json()[0]["page"] == 2
        dashboard = client.get("/api/dashboard", headers=auth).json()
        assert (dashboard["document_count"], dashboard["conversation_count"], dashboard["question_count"]) == (2, 1, 2)
        with restarted.state.db() as db:
            row = db.scalar(select(Document).where(Document.original_name == "observatory.pdf",
                                                   Document.id == doc["id"]))
            path = restarted.state.library.indexes.path(row.owner_id, row.storage_id)
            pdf_path = restarted.state.library.pdfs.path(row.owner_id, row.storage_id)
        path.write_bytes(b"corrupted")
        assert client.post("/api/documents/search", headers=auth, json=search).json()[0]["page"] == 2
        assert path.read_bytes() != b"corrupted"
        path.unlink()
        assert client.post("/api/documents/search", headers=auth, json=search).status_code == 200
        assert path.exists() and pdf_path.exists()
        assert client.delete(base, headers=auth).status_code == 204
        assert not path.exists() and not pdf_path.exists()
        chat_url = f"/api/conversations/{chat['id']}"
        saved = client.get(f"{chat_url}/messages", headers=auth).json()
        assert len(saved) == 4
        assert saved[1]["citations"][0]["document_id"] is None
        assert saved[1]["citations"][0]["document_name"] == "observatory.pdf"
        assert saved[1]["citations"][0]["excerpt"] == "The observatory opens at 9 a.m."
        assert client.patch(chat_url, headers=auth, json={"title": "Renamed"}).json()["title"] == "Renamed"
        assert client.delete(f"{chat_url}/messages", headers=auth).status_code == 204
        assert client.get(f"{chat_url}/messages", headers=auth).json() == []
        assert client.delete(chat_url, headers=auth).status_code == 204


def test_two_user_data_and_upload_stage_isolation(settings, generator):
    entered, release = Event(), Event()

    class PausedEncoder(FakeEncoder):
        def encode(self, texts):
            if not entered.is_set():
                entered.set()
                assert release.wait(10)
            return super().encode(texts)

    app = create_app(settings, encoder=PausedEncoder(), generator=generator)
    with TestClient(app) as a, TestClient(app) as b, ThreadPoolExecutor() as pool:
        email_a, _ = signup(a)
        email_b, _ = signup(b)
        auth_a, auth_b = login(a, email_a), login(b, email_b)
        upload_id = str(uuid4())
        future = pool.submit(upload, b, auth_b, upload_id=upload_id)
        try:
            assert entered.wait(8)
            status = f"/api/documents/uploads/{upload_id}"
            assert a.get(status, headers=auth_a).status_code == 404
            assert b.get(status, headers=auth_b).json() == {"stage": "embedding"}
        finally:
            release.set()
        doc = future.result(timeout=10).json()
        assert a.get("/api/documents", headers=auth_a).json() == []
        doc_url = f"/api/documents/{doc['id']}"
        for suffix in ["", "/status", "/preview", "/pages/1"]:
            assert a.get(doc_url + suffix, headers=auth_a).status_code == 404
        assert a.delete(doc_url, headers=auth_a).status_code == 404
        assert a.get(f"{doc_url}/preview").status_code == 401
        assert a.post("/api/documents/search", headers=auth_a, json={"query": "observatory"}).json() == []
        query = {"query": "observatory", "document_ids": [doc["id"]]}
        assert a.post("/api/documents/search", headers=auth_a, json=query).status_code == 404
        assert a.post("/api/chat/ask", headers=auth_a, json={"question": "observatory", "document_ids": [doc["id"]]}).status_code == 404
        assert upload(a, auth_a).status_code == 201  # Identical bytes are allowed for a different owner.
        matches = a.post("/api/documents/search", headers=auth_a, json={"query": "observatory"}).json()
        assert matches and all(match["document_id"] != doc["id"] for match in matches)
        chat = b.post("/api/conversations", headers=auth_b).json()
        assert a.get("/api/conversations", headers=auth_a).json() == []
        chat_url = f"/api/conversations/{chat['id']}"
        assert a.get(chat_url, headers=auth_a).status_code == 404
        assert a.get(f"{chat_url}/messages", headers=auth_a).status_code == 404
        assert a.patch(chat_url, headers=auth_a, json={"title": "Intrusion attempt"}).status_code == 404
        assert a.delete(chat_url, headers=auth_a).status_code == 404
        assert a.post("/api/chat/ask", headers=auth_a, json={"conversation_id": chat["id"],
                      "question": "observatory"}).status_code == 404
        b_id = b.get("/api/auth/me", headers=auth_b).json()["id"]
        assert a.patch(f"/api/auth/me?user_id={b_id}", headers=auth_a, json={"full_name": "Only A"}).status_code == 200
        assert b.get("/api/auth/me", headers=auth_b).json()["full_name"] == "Sample User"


def test_upload_failure_rolls_back_database_and_files(client, app, monkeypatch):
    email, _ = signup(client)
    auth = login(client, email)
    store = app.state.library.indexes
    original = store.write

    def fail(*args):
        raise OSError("Simulated full disk")

    monkeypatch.setattr(store, "write", fail)
    assert upload(client, auth).status_code == 503
    assert client.get("/api/documents", headers=auth).json() == []
    assert not list(app.state.library.pdfs.root.rglob("*.pdf"))
    monkeypatch.setattr(store, "write", original)
    assert upload(client, auth).status_code == 201


def test_concurrent_upload_and_delete_keep_index_and_files_consistent(client, app):
    email, _ = signup(client)
    auth = login(client, email)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(upload, client, auth, "first.pdf")
        second = pool.submit(upload, client, auth, "second.pdf")
        results = [first.result(timeout=12), second.result(timeout=12)]
        assert sorted(response.status_code for response in results) == [201, 409]
        doc = next(response.json() for response in results if response.status_code == 201)
        assert len(list(app.state.library.pdfs.root.rglob("*.pdf"))) == 1
        assert len(list(app.state.library.indexes.root.rglob("*.faiss"))) == 1
        query = {"query": "observatory", "document_ids": [doc["id"]]}
        search = pool.submit(client.post, "/api/documents/search", headers=auth, json=query)
        deletion = pool.submit(client.delete, f"/api/documents/{doc['id']}", headers=auth)
        assert search.result(timeout=12).status_code in (200, 404)
        assert deletion.result(timeout=12).status_code == 204
    assert client.post("/api/documents/search", headers=auth, json=query).status_code == 404
    assert not list(app.state.library.pdfs.root.rglob("*.pdf"))
    assert not list(app.state.library.indexes.root.rglob("*.faiss"))


def test_rate_limit_returns_retry_after(client):
    for _ in range(15):
        response = client.post("/api/auth/login", headers=SESSION, json={
            "email": "missing@example.com", "password": "invalid",
        })
        assert response.status_code == 401
    response = client.post("/api/auth/login", headers=SESSION, json={
        "email": "missing@example.com", "password": "invalid",
    })
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
