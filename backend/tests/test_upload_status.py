from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from legacy_app import create_app
from conftest import FakeEncoder


def test_upload_reports_embedding_and_cleans_up_on_completion(sample_pdf, generator):
    entered = Event()
    release = Event()

    class PausedEncoder(FakeEncoder):
        def encode(self, texts):
            entered.set()
            assert release.wait(5)
            return super().encode(texts)

    app = create_app(Settings(_env_file=None), encoder=PausedEncoder(), generator=generator)
    upload_id = uuid4()
    status_url = f"/api/documents/uploads/{upload_id}"
    with TestClient(app) as client, ThreadPoolExecutor() as pool:
        pending = pool.submit(client.post, "/api/documents/upload",
                              params={"filename": "status-test.pdf", "upload_id": str(upload_id)},
                              headers={"Content-Type": "application/pdf"}, content=sample_pdf)
        try:
            assert entered.wait(5)
            assert client.get(status_url).json() == {"stage": "embedding"}
            assert client.get("/api/documents").json() == []
        finally:
            release.set()
        assert pending.result(timeout=5).status_code == 201
        assert client.get(status_url).status_code == 404
        assert len(client.get("/api/documents").json()) == 1
