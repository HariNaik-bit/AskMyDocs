from uuid import uuid4

import httpx
import pytest

from app.services.object_storage import SupabasePDFStorage


def adapter(handler, max_bytes=100):
    return SupabasePDFStorage("https://example.supabase.co", "private-pdfs", "test-service-role-key",
                              max_bytes=max_bytes, transport=httpx.MockTransport(handler))


def test_owner_scoped_storage_across_client_restart():
    objects = {}
    owner, other, item = uuid4(), uuid4(), uuid4()

    def service(request):
        assert request.headers["authorization"] == "Bearer test-service-role-key"
        assert request.url.path.startswith("/storage/v1/")
        path = request.url.path.removeprefix("/storage/v1/")
        if path == "bucket/private-pdfs":
            return httpx.Response(200, json={"public": False})
        if request.method == "POST":
            assert request.headers["x-upsert"] == "false"
            objects[path.removeprefix("object/private-pdfs/")] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            import json
            for key in json.loads(request.content)["prefixes"]:
                objects.pop(key, None)
            return httpx.Response(200, json=[])
        assert path.startswith("object/authenticated/private-pdfs/")
        payload = objects.get(path.removeprefix("object/authenticated/private-pdfs/"))
        return httpx.Response(200, content=payload) if payload else httpx.Response(404)

    store = adapter(service)
    store.require_private_bucket()
    store.write(owner, item, b"%PDF-synthetic")
    store.close()

    restored = adapter(service)
    try:
        assert restored.read(owner, item) == b"%PDF-synthetic"
        with pytest.raises(FileNotFoundError):
            restored.read(other, item)
        restored.delete(other, item)
        assert restored.read(owner, item) == b"%PDF-synthetic"
        restored.delete(owner, item)
        restored.delete(owner, item)
        with pytest.raises(FileNotFoundError):
            restored.read(owner, item)
    finally:
        restored.close()


def test_public_bucket_redirects_oversize_and_failed_requests():
    def service(request):
        if request.url.path.endswith("/bucket/private-pdfs"):
            return httpx.Response(200, json={"public": public})
        if request.method == "POST":
            return httpx.Response(307, headers={"Location": "https://external.example"})
        if request.method == "DELETE":
            return httpx.Response(500, text="provider internal details")
        return httpx.Response(200, content=b"x" * 101)

    public = True
    store = adapter(service)
    owner, item = uuid4(), uuid4()
    try:
        with pytest.raises(OSError, match="must be private"):
            store.require_private_bucket()
        with pytest.raises(OSError, match="must be private"):
            store.write(owner, item, b"%PDF-test")
        public = False
        with pytest.raises(OSError, match="temporarily unavailable"):
            store.write(owner, item, b"%PDF-test")
        with pytest.raises(OSError, match="exceeds"):
            store.write(owner, item, b"x" * 101)
        with pytest.raises(OSError, match="exceeds"):
            store.read(owner, item)
        with pytest.raises(OSError, match="temporarily unavailable"):
            store.delete(owner, item)
    finally:
        store.close()
