"""Protects the local API from other websites and other machines.

* binds to loopback (see run.py)
* Host header must be one we serve (defeats DNS rebinding)
* Origin, when present, must be ours (defeats cross-site requests)
* every /api and /ws call needs the per-launch token (header or ?token=)
"""
from __future__ import annotations

import hmac
from urllib.parse import parse_qs

from .config import get_settings

PUBLIC_PATHS = {"/api/health"}


def _headers(scope) -> dict[str, str]:
    return {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}


def check_request(scope) -> tuple[bool, str]:
    s = get_settings()
    h = _headers(scope)
    if h.get("host", "") not in s.allowed_hosts:
        return False, "Host not allowed"
    origin = h.get("origin")
    if origin and origin not in s.allowed_origins:
        return False, "Origin not allowed"
    path = scope["path"]
    if scope["type"] == "http" and (path in PUBLIC_PATHS or not (path.startswith("/api") or path.startswith("/ws"))):
        return True, ""
    qs = parse_qs(scope.get("query_string", b"").decode())
    token = h.get("x-ch-token") or (qs.get("token") or [""])[0]
    if not token or not hmac.compare_digest(token, s.token):
        return False, "Missing or invalid token"
    return True, ""


class GuardMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        ok, why = check_request(scope)
        if ok:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await receive()
            return await send({"type": "websocket.close", "code": 4403})
        body = ('{"error":{"code":"forbidden","message":"%s"}}' % why).encode()
        await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
