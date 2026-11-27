from sqlalchemy import select

from app.models import Document
from app.services.layout import EXTRACTION_VERSION
from test_phase3_postgres import app, client, settings, test_url, pytestmark, login, signup, upload
from test_rag_completeness import project_pdf


def test_legacy_catalog_reindexes_without_losing_existing_citations(client, app):
    email, registered = signup(client)
    assert registered.status_code == 201
    auth = login(client, email)
    saved = upload(client, auth, name="catalog.pdf", content=project_pdf())
    assert saved.status_code == 201
    info = saved.json()
    body = {"question": "List all 17 projects.", "document_ids": [info["id"]]}
    original = client.post("/api/chat/ask", json=body, headers=auth).json()
    assert len(original["citations"]) == 17
    with app.state.db() as db:
        doc = db.scalar(select(Document).where(Document.id == info["id"]))
        doc.extraction_version = 0
        old_storage_id = doc.storage_id
        db.commit()
    result = client.post("/api/chat/ask", json={**body, "conversation_id": original["conversation_id"]}, headers=auth)
    assert result.status_code == 200
    assert len(result.json()["citations"]) == 17
    with app.state.db() as db:
        doc = db.scalar(select(Document).where(Document.id == info["id"]))
        assert doc.extraction_version == EXTRACTION_VERSION
        assert doc.storage_id == old_storage_id
    saved_messages = client.get(f"/api/conversations/{original['conversation_id']}/messages", headers=auth).json()
    citation_key = lambda item: (item["document_id"], item["page"], item["excerpt"])
    assert sorted(map(citation_key, saved_messages[1]["citations"])) == sorted(map(citation_key, original["citations"]))
