"""The hosted smoke tool must never call Gemini without explicit opt-in."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "smoke_deployment.py"
SPEC = importlib.util.spec_from_file_location("smoke_deployment", SCRIPT)
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


@pytest.fixture
def smoke_api(monkeypatch):
    calls = []

    def request(base, path, method="GET", body=None, headers=None):
        calls.append((path, method))
        if method == "OPTIONS":
            if headers["Origin"] == "https://web.example":
                return 200, {"Access-Control-Allow-Origin": "https://web.example"}, {}
            return 400, {}, {}
        if path == "/ready":
            return 200, {}, {"model_loaded": True, "ocr_enabled": True}
        if path == "/extract-skills":
            return 200, {"Access-Control-Allow-Origin": "https://web.example"}, {"skills": ["python", "docker"]}
        if path == "/match":
            return 200, {"Access-Control-Allow-Origin": "https://web.example"}, {"missing": [], "score": 1}
        if path == "/interview-prep":
            return 200, {"Access-Control-Allow-Origin": "https://web.example"}, {"questions": [{"question": "synthetic"}]}
        raise AssertionError(f"Unexpected smoke request: {path}")

    monkeypatch.setattr(smoke, "request", request)
    return calls


def test_default_smoke_has_no_gemini_or_document_side_effects(smoke_api):
    summary = smoke.run("https://api.example", "https://web.example")
    assert summary["ready"]
    assert summary["parallel_text_extractions"] == 2
    assert summary["synthetic_ocr_documents"] == 0
    assert not summary["gemini_called"]
    assert ("/interview-prep", "POST") not in smoke_api
    assert smoke_api.count(("/extract-skills", "POST")) == 2


def test_gemini_smoke_requires_explicit_opt_in(smoke_api):
    assert smoke.run("https://api.example", interview=True)["gemini_called"]
    assert smoke_api.count(("/interview-prep", "POST")) == 1


def test_ocr_smoke_uses_only_generated_documents(smoke_api):
    summary = smoke.run("https://api.example", ocr=True)
    assert summary["synthetic_ocr_documents"] == 3
    assert smoke_api.count(("/extract-skills", "POST")) == 5
    assert ("/interview-prep", "POST") not in smoke_api


def test_failed_readiness_does_not_attempt_extraction(monkeypatch):
    calls = []

    def request(*args, **kwargs):
        calls.append(args[1])
        return 503, {}, {"model_loaded": False}

    monkeypatch.setattr(smoke, "request", request)
    with pytest.raises(RuntimeError, match="/ready"):
        smoke.run("https://api.example")
    assert calls == ["/ready"]
