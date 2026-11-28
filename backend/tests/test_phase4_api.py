import json
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest

from test_phase3_postgres import app, client, settings, test_url, pytestmark, signup, login, upload
from test_phase4_tools import raster_pdf


def test_progress_replay_analytics_and_owned_exports(client):
    email, _ = signup(client)
    auth = login(client, email)
    doc = upload(client, auth).json()
    request_id = str(uuid4())
    payload = {"question": "When does the observatory open?", "document_ids": [doc["id"]],
               "request_id": request_id}
    stream = client.post("/api/chat/stream", headers=auth, json=payload)
    assert stream.status_code == 200
    assert "event: progress" in stream.text
    data = next(line[6:] for typ, line, *_ in (
        event.splitlines() for event in stream.text.strip().split("\n\n")
    ) if typ == "event: final")
    result = json.loads(data)
    assert result["support"] == "supported" and len(result["citations"]) == 1
    assert client.post("/api/chat/ask", headers=auth, json=payload).json()["conversation_id"] == result["conversation_id"]
    changed = client.post("/api/chat/ask", headers=auth, json={**payload, "question": "A different question"})
    assert changed.status_code == 409
    analytics = client.get("/api/analytics", headers=auth).json()
    assert analytics["tool_usage"] == {"search": 1}
    assert analytics["verified_citations"] == 1
    conversation = result["conversation_id"]
    for fmt in ("md", "txt", "pdf"):
        response = client.get(f"/api/conversations/{conversation}/export", headers=auth, params={"format": fmt})
        assert response.status_code == 200
        assert response.headers["content-disposition"].endswith(f'.{fmt}"')
        if fmt == "pdf":
            with pymupdf.open(stream=response.content, filetype="pdf") as pdf:
                text = " ".join(page.get_text() for page in pdf)
        else:
            text = response.text
        assert "observatory.pdf" in text and "page 2" in text
    other, _ = signup(client)
    other_token = login(client, other)
    assert client.get(f"/api/conversations/{conversation}/export", headers=other_token).status_code == 404
    assert client.post("/api/documents/compare", headers=other_token, json=payload).status_code == 404
    assert client.get("/api/analytics", headers=other_token).json()["tool_usage"] == {}


def test_regeneration_reuses_saved_page_range(client):
    email, _ = signup(client)
    auth = login(client, email)
    doc = upload(client, auth).json()
    first = client.post("/api/chat/ask", headers=auth, json={
        "question": "Give me the notes", "tool": "summary",
        "page_from": 2, "page_to": 2, "document_ids": [doc["id"]],
    }).json()
    assert first["tool"] == "summary"
    regenerated = client.post("/api/chat/ask", headers=auth, json={
        "question": "Regenerate", "regenerate": True, "conversation_id": first["conversation_id"],
    }).json()
    assert regenerated["tool"] == "summary"
    assert [citation["page"] for citation in regenerated["citations"]] == [2]


def test_mixed_pdf_ocr_is_indexed_with_page_provenance(client):
    data = Path(__file__).resolve().parents[2] / ".tools" / "tessdata"
    if not (data / "eng.traineddata").exists():
        pytest.skip("Embedded Tesseract English data is unavailable")
    email, _ = signup(client)
    auth = login(client, email)
    response = upload(client, auth, name="mixed.pdf", content=raster_pdf(mixed=True))
    assert response.status_code == 201
    doc = response.json()
    assert [page["page"] for page in doc["ocr_pages"]] == [1]
    assert doc["ocr_pages"][0]["status"].startswith("recognized")
    result = client.post("/api/documents/search", headers=auth, json={
        "query": "Orchid batteries", "document_ids": [doc["id"]],
    }).json()
    assert any(item["page"] == 1 and "Orchid batteries" in item["excerpt"] for item in result)
