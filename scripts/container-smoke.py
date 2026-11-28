"""Synthetic Compose smoke test, executed inside the backend container."""
import json
import sys
from urllib.request import Request, urlopen

import pymupdf


def call(path, *, method="GET", body=None, headers=None):
    # Match the public loopback Host while routing through Compose's private DNS.
    headers = {"Host": "localhost:5180"} | (headers or {})
    if isinstance(body, dict):
        body = json.dumps(body).encode()
        headers = headers | {"Content-Type": "application/json"}
    with urlopen(Request("http://frontend:8080" + path, method=method, data=body,
                         headers=headers), timeout=95) as response:
        payload = response.read()
        return json.loads(payload) if "application/json" in response.headers.get("Content-Type", "") else payload


assert call("/health")["status"] == "ok"
assert call("/ready")["status"] == "ready"
assert b'id="root"' in call("/chat")
session = {"X-AskMyDocs-Session": "1"}
user = {"email": "compose-smoke@example.org", "password": "LocalSmokeDemo2026"}
existing = "--verify-existing" in sys.argv
if not existing:
    call("/api/auth/register", method="POST", body=user | {
        "full_name": "Compose Smoke", "confirm_password": user["password"]}, headers=session)
token = call("/api/auth/login", method="POST", body=user, headers=session)["access_token"]
auth = {"Authorization": "Bearer " + token}
if not existing:
    with pymupdf.open() as source, pymupdf.open() as pdf:
        page = source.new_page()
        page.insert_text((45, 70), "The synthetic observatory opens at nine.", fontsize=22)
        raster = pdf.new_page()
        raster.insert_image(raster.rect, pixmap=page.get_pixmap(dpi=150))
        document = call("/api/documents/upload?filename=observatory.pdf", method="POST",
                        body=pdf.tobytes(), headers=auth | {"Content-Type": "application/pdf"})
    assert document["page_count"] == 1
    assert any(page["status"].startswith("recognized") for page in document["ocr_pages"])
documents = call("/api/documents", headers=auth)
assert len(documents) == 1
document_id = documents[0]["id"]
hits = call("/api/documents/search", method="POST", headers=auth,
            body={"query": "When does the observatory open?", "document_ids": [document_id]})
assert any("observatory" in hit["excerpt"].casefold() and hit["page"] == 1 for hit in hits)
assert call(f"/api/documents/{document_id}/preview?page=1", headers=auth).startswith(b"\x89PNG")
print("Compose health, same-origin proxy, authentication, OCR, indexing and preview passed.")
