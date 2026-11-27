import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from legacy_app import create_app
from conftest import make_pdf


@pytest.mark.skipif(os.getenv("RUN_REAL_EMBEDDINGS") != "1", reason="requires local or downloadable model weights")
def test_real_embeddings_rank_and_cite_the_expected_page(generator):
    with TestClient(create_app(Settings(_env_file=None), generator=generator)) as client:
        pdf = make_pdf("The aquarium closes at 5 p.m.", "The observatory opens at 9 a.m.")
        uploaded = client.post("/api/documents/upload?filename=handbook.pdf",
                               headers={"content-type": "application/pdf"}, content=pdf)
        assert uploaded.status_code == 201, uploaded.text
        response = client.post("/api/chat/ask", json={"question": "When does the observatory open?"})
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["citations"][0]["page"] == 2
        assert result["citations"][0]["excerpt"] == "The observatory opens at 9 a.m."
