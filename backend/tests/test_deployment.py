"""Production configuration, readiness and container entrypoint; no model/network."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main, serve
from app.config import LOCAL_ORIGINS, Settings


@pytest.fixture(autouse=True)
def clean_deployment_environment(monkeypatch):
    for key in ("JOBMATCH_ENV", "JOBMATCH_CORS_ORIGINS", "PORT", "JOBMATCH_MAX_CONCURRENT_REQUESTS",
                "JOBMATCH_REQUESTS_PER_MINUTE", "JOBMATCH_INTERVIEW_REQUESTS_PER_MINUTE", "JOBMATCH_BODY_TIMEOUT_SECONDS"):
        monkeypatch.delenv(key, raising=False)


def test_development_has_explicit_local_origins_and_no_global_rate_quota():
    config = Settings.from_env()
    assert config.cors_origins == LOCAL_ORIGINS
    assert not config.rate_limits_enabled
    assert config.max_concurrent_requests == 2


def test_production_denies_cross_origin_by_default_and_enables_quotas(monkeypatch):
    monkeypatch.setenv("JOBMATCH_ENV", "production")
    config = Settings.from_env()
    assert config.cors_origins == ()
    assert config.rate_limits_enabled
    assert config.interview_requests_per_minute == 6


def test_cors_configuration_is_exact_and_deduplicated(monkeypatch):
    monkeypatch.setenv("JOBMATCH_ENV", "production")
    monkeypatch.setenv("JOBMATCH_CORS_ORIGINS", " https://jobmatch.example/,https://jobmatch.example,http://127.0.0.1:3000 ")
    assert Settings.from_env().cors_origins == ("https://jobmatch.example", "http://127.0.0.1:3000")


@pytest.mark.parametrize("origin", ["*", "https://*.vercel.app", "null", "https://web.example/path",
                                      "https://user:secret@web.example", "https://web.example?query=1",
                                      "https://web.example#fragment", "https://white space.example",
                                      "https://web.example:invalid", "https://web.example:0"])
def test_invalid_cors_origins_fail_configuration(monkeypatch, origin):
    monkeypatch.setenv("JOBMATCH_CORS_ORIGINS", origin)
    with pytest.raises(ValueError):
        Settings.from_env()


def test_public_production_origins_require_https(monkeypatch):
    monkeypatch.setenv("JOBMATCH_ENV", "production")
    monkeypatch.setenv("JOBMATCH_CORS_ORIGINS", "http://web.example")
    with pytest.raises(ValueError, match="HTTPS"):
        Settings.from_env()


@pytest.mark.parametrize("key,value", [("JOBMATCH_MAX_CONCURRENT_REQUESTS", "1"),
                                      ("JOBMATCH_REQUESTS_PER_MINUTE", "0"),
                                      ("JOBMATCH_INTERVIEW_REQUESTS_PER_MINUTE", "-1"),
                                      ("JOBMATCH_BODY_TIMEOUT_SECONDS", "0"),
                                      ("JOBMATCH_ENV", "typo")])
def test_invalid_guardrail_configuration_fails(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        Settings.from_env()


@pytest.mark.parametrize("value,expected", [(None, 8000), ("8765", 8765)])
def test_entrypoint_uses_platform_port_and_one_worker(monkeypatch, value, expected):
    if value is not None:
        monkeypatch.setenv("PORT", value)
    run = MagicMock()
    monkeypatch.setattr(serve.uvicorn, "run", run)
    serve.main()
    run.assert_called_once_with("app.main:app", host="0.0.0.0", port=expected, workers=1)


@pytest.mark.parametrize("value", ["", "abc", "0", "-1", "65536"])
def test_invalid_port_is_not_silently_ignored(monkeypatch, value):
    monkeypatch.setenv("PORT", value)
    with pytest.raises(ValueError, match="PORT"):
        serve.server_port()


@pytest.mark.parametrize("loaded", [True, False])
def test_readiness_reports_startup_failure_without_reloading_on_probes(monkeypatch, loaded):
    extractor = MagicMock(return_value=SimpleNamespace(backend="test", model_dir="test-model"))
    if not loaded:
        extractor.side_effect = RuntimeError("model unavailable")
    monkeypatch.setattr(main, "get_extractor", extractor)
    with TestClient(main.app) as client:
        for _ in range(3):
            assert client.get("/health").status_code == 200
            response = client.get("/ready")
            assert response.status_code == (200 if loaded else 503)
            assert response.json()["model_loaded"] is loaded
        extractor.assert_called_once()
