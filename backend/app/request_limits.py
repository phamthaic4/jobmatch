"""Small single-worker demo guardrails, not authentication or a distributed quota."""

import asyncio
import math
from collections import deque
from threading import Lock
from time import monotonic

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import Settings

UPLOAD_BODY_BYTES = 5 * 1024 * 1024 + 64 * 1024
JSON_BODY_BYTES = 64 * 1024
GUARDED_PATHS = {"/extract-skills", "/match", "/interview-prep"}


class RequestLimitsMiddleware:
    def __init__(self, app: ASGIApp, config: Settings):
        self.app = app
        self.config = config
        self._lock = Lock()
        self._active = {"all": 0, "document": 0, "interview": 0}
        self._history: dict[str, deque[float]] = {"all": deque(), "interview": deque()}

    def _acquire(self, group: str) -> tuple[int, str, int] | None:
        with self._lock:
            if self._active["all"] >= self.config.max_concurrent_requests or (
                group != "all" and self._active[group] >= 1
            ):
                return 503, "Máy chủ đang bận. Vui lòng thử lại sau.", 1
            keys = ("all", "interview") if group == "interview" else ("all",)
            if self.config.rate_limits_enabled:
                now = monotonic()
                for key in keys:
                    history = self._history[key]
                    while history and history[0] <= now - 60:
                        history.popleft()
                    limit = self.config.interview_requests_per_minute if key == "interview" else self.config.requests_per_minute
                    if len(history) >= limit:
                        return 429, "Đã đạt giới hạn yêu cầu của bản demo. Vui lòng thử lại sau.", max(1, math.ceil(60 - (now - history[0])))
                for key in keys:
                    self._history[key].append(now)
            self._active["all"] += 1
            if group != "all":
                self._active[group] += 1
        return None

    def _release(self, group: str) -> None:
        with self._lock:
            self._active["all"] -= 1
            if group != "all":
                self._active[group] -= 1

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "").rstrip("/")
        if scope["type"] != "http" or scope["method"] != "POST" or path not in GUARDED_PATHS:
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope["headers"]}
        is_document = path == "/extract-skills" and headers.get(b"content-type", b"").lower().startswith(b"multipart/form-data")
        group = "document" if is_document else "interview" if path == "/interview-prep" else "all"
        maximum = UPLOAD_BODY_BYTES if path == "/extract-skills" else JSON_BODY_BYTES

        async def reject(status: int, detail: str, retry: int | None = None) -> None:
            response = JSONResponse({"detail": detail}, status, headers={"Retry-After": str(retry)} if retry else None)
            await response(scope, receive, send)

        try:
            declared_size = int(headers.get(b"content-length", b"0"))
        except ValueError:
            await reject(400, "Content-Length không hợp lệ.")
            return
        if declared_size < 0:
            await reject(400, "Content-Length không hợp lệ.")
            return
        if declared_size > maximum:
            await reject(413, "Nội dung yêu cầu vượt quá giới hạn dung lượng.")
            return
        rejection = self._acquire(group)
        if rejection:
            await reject(*rejection)
            return
        try:
            # Bound the whole upload before JSON/multipart parsing, including chunked bodies.
            body = bytearray()
            deadline = monotonic() + self.config.body_timeout_seconds
            while True:
                try:
                    message = await asyncio.wait_for(receive(), max(0, deadline - monotonic()))
                except asyncio.TimeoutError:
                    await reject(408, "Tải nội dung quá thời gian. Vui lòng thử lại.")
                    return
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > maximum:
                    await reject(413, "Nội dung yêu cầu vượt quá giới hạn dung lượng.")
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            delivered = False

            async def bounded_receive() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, bounded_receive, send)
        finally:
            self._release(group)
