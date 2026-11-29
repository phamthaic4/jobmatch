"""API tests.

The `/match` and `/interview-prep` tests need no checkpoint and no network:
the scorer is pure Python and Gemini is mocked at the httpx transport. The
`slow` ones exercise the real PhoBERT model in `models/phobert-ner`.

    python -m pytest                  # everything (needs the checkpoint)
    python -m pytest -m "not slow"    # skip the model tests
"""

import json
import sys
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services import gemini as gemini_service  # noqa: E402

MODEL_DIR = ROOT / "models" / "phobert-ner"

JD_TEXT = (
    "Ứng tuyển Backend Developer. Yêu cầu 3 năm kinh nghiệm với Python, FastAPI, "
    "PostgreSQL, Docker và Kubernetes. Có kinh nghiệm với CI/CD, Redis, Elasticsearch."
)

CV_SKILLS = ["python", "fastapi", "postgresql"]
JD_SKILLS = ["python", "fastapi", "postgresql", "docker", "kubernetes"]

GEMINI_QUESTIONS = [
    {
        "skill": "docker",
        "question": "Vì sao COPY source trước khi pip install làm hỏng cache build?",
        "difficulty": "intermediate",
        "why": "Kiểm tra hiểu biết về layer caching.",
    },
    {
        "skill": "kubernetes",
        "question": "Pod và Deployment khác nhau ở điểm nào?",
        "difficulty": "basic",
        "why": "Kiểm tra khái niệm nền tảng.",
    },
    {
        "skill": "docker",
        "question": "Bạn giới hạn CPU/RAM cho container thế nào?",
        "difficulty": "advanced",
        "why": "Kiểm tra kinh nghiệm vận hành thật.",
    },
    {
        "skill": "kubernetes",
        "question": "Khi nào dùng ConfigMap thay vì Secret?",
        "difficulty": "intermediate",
        "why": "Kiểm tra ý thức bảo mật cấu hình.",
    },
    {
        "skill": "docker",
        "question": "Multi-stage build giải quyết vấn đề gì?",
        "difficulty": "intermediate",
        "why": "Kiểm tra kỹ năng tối ưu image.",
    },
]


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def _gemini_ok(questions=GEMINI_QUESTIONS) -> dict:
    text = json.dumps({"questions": questions}, ensure_ascii=False)
    return {
        "candidates": [
            {"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}
        ]
    }


def _mock_gemini(monkeypatch, handler, api_key: str = "test-key"):
    monkeypatch.setattr(gemini_service, "_TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(
        gemini_service, "settings", replace(settings, google_api_key=api_key)
    )


# --------------------------------------------------------------------------- #
# /health and /extract-skills
# --------------------------------------------------------------------------- #


def test_health_reports_model_state(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert "backend" in body
    assert isinstance(body["gemini_configured"], bool)
    assert body["ocr_enabled"] is settings.enable_ocr


@pytest.mark.parametrize("enabled", [False, True])
def test_health_distinguishes_ocr_opt_in_from_model_health(client, monkeypatch, enabled):
    import app.main as main

    monkeypatch.setattr(main, "settings", replace(settings, enable_ocr=enabled))
    assert client.get("/health").json()["ocr_enabled"] is enabled


def test_openapi_schema_is_served(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    for path in ("/extract-skills", "/match", "/interview-prep"):
        assert path in paths


def test_empty_text_is_rejected(client):
    response = client.post("/extract-skills", json={"text": ""})
    assert response.status_code == 422


@pytest.mark.slow
def test_extract_skills_from_a_job_description(client):
    response = client.post("/extract-skills", json={"text": JD_TEXT})
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == len(body["skills"])
    assert "python" in body["skills"]
    assert "postgresql" in body["skills"]
    assert "docker" in body["skills"]
    assert body["latency_ms"] > 0


@pytest.mark.slow
def test_spans_point_at_the_skill_in_the_source_text(client):
    response = client.post("/extract-skills", json={"text": JD_TEXT})
    body = response.json()
    for span in body["spans"]:
        assert JD_TEXT[span["start"] : span["end"]].lower().startswith(
            span["skill"].split()[0].lower()
        )


@pytest.mark.slow
def test_normalize_flag_controls_casing(client):
    raw = client.post("/extract-skills", json={"text": "Kinh nghiệm K8S, ReactJS.", "normalize": False})
    normalized = client.post(
        "/extract-skills", json={"text": "Kinh nghiệm K8S, ReactJS.", "normalize": True}
    )
    assert "K8S" in raw.json()["skills"]
    assert "kubernetes" in normalized.json()["skills"]


# --------------------------------------------------------------------------- #
# /match — no model, no network
# --------------------------------------------------------------------------- #


def test_match_returns_gap_and_hybrid_score(client):
    response = client.post("/match", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS})
    assert response.status_code == 200

    body = response.json()
    assert body["matched"] == CV_SKILLS
    assert body["missing"] == ["docker", "kubernetes"]
    assert body["extra"] == []
    assert body["matched_count"] == 3
    assert body["missing_count"] == 2
    assert body["extra_count"] == 0

    breakdown = body["score_breakdown"]
    assert breakdown["overlap_ratio"] == pytest.approx(0.6)
    assert breakdown["tfidf_weight"] == 0.6
    assert breakdown["overlap_weight"] == 0.4
    assert "0.6 * tfidf_cosine + 0.4 * overlap_ratio" in breakdown["formula"]

    recomputed = 0.6 * breakdown["tfidf_cosine"] + 0.4 * breakdown["overlap_ratio"]
    assert body["score"] == pytest.approx(round(recomputed, 4))


def test_match_normalises_synonyms_so_k8s_satisfies_kubernetes(client):
    response = client.post(
        "/match",
        json={"cv_skills": ["K8S", "ReactJS"], "jd_skills": ["kubernetes", "react"]},
    )
    body = response.json()
    assert body["missing"] == []
    assert body["score"] == 1.0


def test_match_rejects_an_empty_job_description(client):
    response = client.post("/match", json={"cv_skills": ["python"], "jd_skills": []})
    assert response.status_code == 422


def test_match_rejects_a_blank_skill_only_job_description(client):
    response = client.post("/match", json={"cv_skills": ["python"], "jd_skills": ["  ", ""]})
    assert response.status_code == 422


def test_match_works_with_no_cv_skills(client):
    response = client.post("/match", json={"cv_skills": [], "jd_skills": JD_SKILLS})
    body = response.json()
    assert body["missing"] == JD_SKILLS
    assert body["score"] == 0.0


# --------------------------------------------------------------------------- #
# /interview-prep — Gemini mocked at the transport
# --------------------------------------------------------------------------- #


def test_interview_prep_returns_questions_for_the_gap(client, monkeypatch):
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-goog-api-key")
        return httpx.Response(200, json=_gemini_ok())

    _mock_gemini(monkeypatch, handler)

    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 200

    body = response.json()
    assert body["missing_skills"] == ["docker", "kubernetes"]
    assert body["focus_skills"] == ["docker", "kubernetes"]
    assert len(body["questions"]) == 5
    assert body["questions"][0] == GEMINI_QUESTIONS[0]
    assert body["model"] == settings.gemini_model
    assert body["latency_ms"] >= 0

    # the request itself: key in the header, not the URL
    assert captured["api_key"] == "test-key"
    assert "key=" not in captured["url"]
    assert ":generateContent" in captured["url"]

    # the two settings that keep the call fast and parseable
    config = captured["body"]["generationConfig"]
    assert config["thinkingConfig"] == {"thinkingBudget": 0}
    assert config["responseMimeType"] == "application/json"
    assert "responseSchema" in config

    prompt = captured["body"]["contents"][0]["parts"][0]["text"]
    assert "docker, kubernetes" in prompt


@pytest.mark.parametrize("no_proxy", ["localhost,127.0.0.1", "localhost,[::1]"])
def test_gemini_client_initializes_with_real_proxy_parsing(monkeypatch, no_proxy):
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.setenv("NO_PROXY", no_proxy)
    monkeypatch.setattr(gemini_service, "_TRANSPORT", None)
    with gemini_service._client() as http_client:
        assert http_client.trust_env is ("[::1]" not in no_proxy)


def test_interview_prep_survives_a_bracketed_ipv6_no_proxy(client, monkeypatch):
    """httpx 0.28 cannot parse ``NO_PROXY=[::1]`` — the call must still work."""
    monkeypatch.setenv("NO_PROXY", "localhost,.localhost,127.0.0.1,127.0.0.0/8,[::1],::1")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_gemini_ok())

    _mock_gemini(monkeypatch, handler)

    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 200
    assert len(response.json()["questions"]) == 5


def test_interview_prep_falls_back_to_jd_when_nothing_is_missing(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_gemini_ok())

    _mock_gemini(monkeypatch, handler)

    response = client.post(
        "/interview-prep", json={"cv_skills": JD_SKILLS, "jd_skills": JD_SKILLS}
    )
    body = response.json()
    assert response.status_code == 200
    assert body["missing_skills"] == []
    assert body["focus_skills"] == JD_SKILLS


def test_interview_prep_without_api_key_returns_503(client, monkeypatch):
    _mock_gemini(monkeypatch, lambda request: httpx.Response(200, json=_gemini_ok()), api_key="")

    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 503
    assert "GOOGLE_API_KEY" in response.json()["detail"]


def test_interview_prep_retries_a_temporary_failure(client, monkeypatch):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(
                503, json={"error": {"message": "This model is experiencing high demand"}}
            )
        return httpx.Response(200, json=_gemini_ok())

    _mock_gemini(monkeypatch, handler)
    monkeypatch.setattr(gemini_service, "BACKOFF_SECONDS", 0)

    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 200
    assert calls["count"] == 2


def test_interview_prep_reports_a_permanent_gemini_error_as_502(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "API key not valid"}})

    _mock_gemini(monkeypatch, handler)

    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 502
    assert "API key not valid" in response.json()["detail"]


def test_interview_prep_rejects_malformed_gemini_json(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        payload = {
            "candidates": [
                {"content": {"parts": [{"text": "not json at all"}]}, "finishReason": "STOP"}
            ]
        }
        return httpx.Response(200, json=payload)

    _mock_gemini(monkeypatch, handler)

    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 502


@pytest.mark.parametrize("payload", [
    [],
    {"candidates": [None]},
    {"candidates": [{"content": {"parts": [{"text": None}]}}]},
    {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]},
])
def test_interview_prep_rejects_invalid_response_shapes(client, monkeypatch, payload):
    _mock_gemini(monkeypatch, lambda request: httpx.Response(200, json=payload))
    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 502


@pytest.mark.parametrize("field,value", [("why", ""), ("skill", None), ("question", 42),
                                          ("difficulty", "unknown")])
def test_interview_prep_rejects_incomplete_questions(client, monkeypatch, field, value):
    questions = [dict(question) for question in GEMINI_QUESTIONS]
    questions[0][field] = value
    _mock_gemini(monkeypatch, lambda request: httpx.Response(200, json=_gemini_ok(questions)))
    response = client.post(
        "/interview-prep", json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS}
    )
    assert response.status_code == 502


def test_interview_prep_rejects_wrong_question_count(client, monkeypatch):
    _mock_gemini(monkeypatch, lambda request: httpx.Response(200, json=_gemini_ok()))
    response = client.post(
        "/interview-prep",
        json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS, "num_questions": 1},
    )
    assert response.status_code == 502


def test_interview_prep_rejects_an_empty_job_description(client):
    response = client.post("/interview-prep", json={"cv_skills": ["python"], "jd_skills": []})
    assert response.status_code == 422


def test_interview_prep_caps_the_question_count(client):
    response = client.post(
        "/interview-prep",
        json={"cv_skills": CV_SKILLS, "jd_skills": JD_SKILLS, "num_questions": 50},
    )
    assert response.status_code == 422
