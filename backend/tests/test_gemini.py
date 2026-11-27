from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from google.genai import errors
from httpx import ConnectError, ReadTimeout

from app.rag.gemini import GeminiGenerator, ProviderUnavailable, SYSTEM_INSTRUCTION
from app.schemas.workspace import GeneratedAnswer


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ('{"answer":"9 a.m.","insufficient":false,"evidence":[]}', True),
        ("Not JSON", False),
        (None, False),
    ],
)
def test_sdk_adapter_sends_structured_untrusted_payload(monkeypatch, text, valid):
    def generate_content(*, model, contents, config):
        assert model == "test-model"
        assert contents == '{"question": "Example"}'
        assert config.system_instruction == SYSTEM_INSTRUCTION
        assert config.response_schema is GeneratedAnswer
        return SimpleNamespace(text=text)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr("app.rag.gemini.genai.Client", lambda **kwargs: nullcontext(client))
    result = GeminiGenerator("test-key", "test-model").generate({"question": "Example"})
    assert isinstance(result, GeneratedAnswer) is valid


def test_sdk_provider_failure_is_sanitized(monkeypatch):
    def generate_content(**kwargs):
        raise errors.APIError(429, {"error": {"message": "sensitive provider detail"}})

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr("app.rag.gemini.genai.Client", lambda **kwargs: nullcontext(client))
    with pytest.raises(ProviderUnavailable) as caught:
        GeminiGenerator("test-key", "test-model").generate({"question": "Example"})
    assert "sensitive provider detail" not in str(caught.value)


@pytest.mark.parametrize(("failure", "message"), [
    (errors.APIError(400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}), "API key"),
    (errors.APIError(403, {"error": {}}), "permissions"),
    (errors.APIError(404, {"error": {}}), "model is unavailable"),
    (errors.APIError(429, {"error": {}}), "quota"),
    (errors.APIError(503, {"error": {}}), "temporarily unavailable"),
    (ConnectError("private URL"), "Check your connection"),
    (ReadTimeout("private URL"), "took too long"),
])
def test_provider_errors_have_actionable_public_messages(monkeypatch, failure, message):
    def generate_content(**kwargs):
        raise failure

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr("app.rag.gemini.genai.Client", lambda **kwargs: nullcontext(client))
    with pytest.raises(ProviderUnavailable, match=message):
        GeminiGenerator("test-key", "test-model").generate({})
