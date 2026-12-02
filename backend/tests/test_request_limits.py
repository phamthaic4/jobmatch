"""Real ASGI body, concurrency, rate, cancellation and CORS guardrail regressions."""

import asyncio
from dataclasses import replace

import pytest
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app import request_limits
from app.config import Settings
from app.request_limits import JSON_BODY_BYTES, UPLOAD_BODY_BYTES, RequestLimitsMiddleware


def make_app(**overrides):
    app = FastAPI()

    @app.post("/extract-skills")
    @app.post("/match")
    @app.post("/interview-prep")
    async def read_body(request: Request):
        return {"bytes": len(await request.body())}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    app.add_middleware(RequestLimitsMiddleware, config=replace(Settings(), **overrides))
    app.add_middleware(CORSMiddleware, allow_origins=["https://web.example"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
    return app


@pytest.mark.parametrize("path,limit", [("/match", JSON_BODY_BYTES), ("/interview-prep", JSON_BODY_BYTES),
                                       ("/extract-skills", UPLOAD_BODY_BYTES)])
def test_body_limit_applies_to_declared_and_chunked_uploads(path, limit):
    client = TestClient(make_app())
    assert client.post(path, content=b"x" * (limit + 1)).status_code == 413
    assert client.post(path, content=iter([b"x" * limit, b"x"])).status_code == 413
    response = client.post(path, content=b"x" * limit)
    assert response.status_code == 200
    assert response.json()["bytes"] == limit


@pytest.mark.parametrize("value", ["invalid", "-1"])
def test_invalid_content_length_is_actionable(value):
    assert TestClient(make_app()).post("/match", content=b"x", headers={"Content-Length": value}).status_code == 400


def test_production_rate_limit_expires_and_does_not_block_health_or_preflight(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(request_limits, "monotonic", lambda: clock[0])
    client = TestClient(make_app(rate_limits_enabled=True, requests_per_minute=2))
    for _ in range(2):
        assert client.post("/match", content=b"{}").status_code == 200
    headers = {"Origin": "https://web.example"}
    denied = client.post("/match", content=b"{}", headers=headers)
    assert denied.status_code == 429
    assert denied.headers["Retry-After"] == "60"
    assert denied.headers["Access-Control-Allow-Origin"] == "https://web.example"
    assert client.get("/health").status_code == 200
    assert client.options("/match", headers={**headers, "Access-Control-Request-Method": "POST"}).status_code == 200
    clock[0] += 60
    assert client.post("/match", content=b"{}").status_code == 200


def test_gemini_quota_is_separate_and_cannot_be_bypassed_with_forwarded_ip():
    client = TestClient(make_app(rate_limits_enabled=True, interview_requests_per_minute=1))
    assert client.post("/interview-prep", content=b"{}").status_code == 200
    denied = client.post("/interview-prep", content=b"{}", headers={"X-Forwarded-For": "192.0.2.123"})
    assert denied.status_code == 429
    assert client.post("/match", content=b"{}").status_code == 200


def test_development_has_no_minute_quota():
    client = TestClient(make_app(requests_per_minute=1))
    for _ in range(3):
        assert client.post("/match", content=b"{}").status_code == 200


def test_only_exact_allowed_origins_receive_cors_headers():
    client = TestClient(make_app())
    for origin in ("https://evil.example", "https://web.example.evil.example"):
        response = client.options("/match", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
        assert response.status_code == 400
        assert "Access-Control-Allow-Origin" not in response.headers


def scope(path="/extract-skills", document=False):
    return {"type": "http", "method": "POST", "path": path,
            "headers": [(b"content-type", b"multipart/form-data; boundary=x")] if document else []}


async def body_message():
    return {"type": "http.request", "body": b"{}", "more_body": False}


def test_two_parallel_text_requests_work_but_excess_and_second_document_are_rejected():
    async def scenario():
        release = asyncio.Event()
        entered = asyncio.Queue()

        async def endpoint(scope, receive, send):
            await receive()
            entered.put_nowait(True)
            await release.wait()

        middleware = RequestLimitsMiddleware(endpoint, Settings())
        messages = []

        async def send(message):
            messages.append(message)

        first = asyncio.create_task(middleware(scope(), body_message, send))
        await entered.get()
        second = asyncio.create_task(middleware(scope(), body_message, send))
        await entered.get()
        await middleware(scope(), body_message, send)
        assert messages[-2]["status"] == 503
        release.set()
        await asyncio.gather(first, second)
        assert middleware._active == {"all": 0, "document": 0, "interview": 0}

        release.clear()
        first = asyncio.create_task(middleware(scope(document=True), body_message, send))
        await entered.get()
        await middleware(scope(document=True), body_message, send)
        assert messages[-2]["status"] == 503
        release.set()
        await first

    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["exception", "cancel", "disconnect", "timeout"])
def test_failure_paths_release_slots(failure):
    async def scenario():
        entered = asyncio.Event()
        parked = asyncio.Event()
        messages = []

        async def endpoint(scope, receive, send):
            entered.set()
            if failure == "exception":
                raise RuntimeError("upstream failed")
            await parked.wait()

        async def receive():
            if failure == "disconnect":
                return {"type": "http.disconnect"}
            if failure == "timeout":
                raise asyncio.TimeoutError
            return await body_message()

        async def send(message):
            messages.append(message)

        middleware = RequestLimitsMiddleware(endpoint, Settings())
        request = asyncio.create_task(middleware(scope(), receive, send))
        if failure == "cancel":
            await entered.wait()
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
        elif failure == "exception":
            with pytest.raises(RuntimeError):
                await request
        else:
            await request
            if failure == "timeout":
                assert messages[0]["status"] == 408
        assert middleware._active == {"all": 0, "document": 0, "interview": 0}

    asyncio.run(scenario())
