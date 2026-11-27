import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from legacy_app import create_app
from app.schemas.workspace import GeneratedAnswer


class FakeEncoder:
    def encode(self, texts):
        return np.array([
            [float("observatory" in text.lower()), float("aquarium" in text.lower()), 0.05]
            for text in texts
        ], dtype=np.float32)


class FakeGenerator:
    def __init__(self):
        self.payloads = []
        self.mode = "normal"

    def generate(self, payload):
        self.payloads.append(payload)
        if self.mode == "insufficient":
            return GeneratedAnswer(insufficient=True, answer="", evidence=[])
        return GeneratedAnswer.model_validate({
            "insufficient": False,
            "answer": "The observatory opens at **9 a.m.**",
            "evidence": [
                {"source_id": 99 if self.mode == "bad_id" else 1,
                 "quote": "The observatory opens at 9 a.m." if self.mode != "bad_quote" else "This quote was fabricated."},
            ],
        })


@pytest.fixture
def generator():
    return FakeGenerator()


@pytest.fixture
def client(generator):
    app = create_app(Settings(_env_file=None, min_similarity=0.5), encoder=FakeEncoder(), generator=generator)
    with TestClient(app) as test_client:
        yield test_client


def make_pdf(*pages):
    with pymupdf.open() as pdf:
        for text in pages:
            pdf.new_page().insert_text((50, 50), text)
        return pdf.tobytes()


@pytest.fixture
def sample_pdf():
    return make_pdf("The aquarium closes at 5 p.m.", "The observatory opens at 9 a.m.")
