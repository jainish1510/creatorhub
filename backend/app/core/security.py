"""Protects the local API from other websites and other machines.

* binds to loopback (see run.py)
* Host header must be one we serve (defeats DNS rebinding)
* Origin, when present, must be ours (defeats cross-site requests)
* every /api and /ws call needs the per-launch token (header or ?token=)
"""
from __future__ import annotations

import hmac
import json
from urllib.parse import parse_qs

from .config import get_settings

PUBLIC_PATHS = {"/api/health"}
MAX_JSON_BODY = 16 * 1024 * 1024  # every non-upload request body
UPLOAD_PATHS = ("/api/assets/upload",)
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
SEC_HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
               (b"cross-origin-opener-policy", b"same-origin"), (b"cross-origin-resource-policy", b"same-origin"),
               (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"), (b"content-security-policy", CSP.encode())]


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
    if h.get("sec-fetch-site") == "cross-site":  # browsers set this; a page on another site can never be us
        return False, "Cross-site request refused"
    path = scope["path"]
    if scope["type"] == "http" and (path in PUBLIC_PATHS or not (path.startswith("/api") or path.startswith("/ws"))):
        return True, ""
    qs = parse_qs(scope.get("query_string", b"").decode())
    token = h.get("x-ch-token") or (qs.get("token") or [""])[0]
    if not token or not hmac.compare_digest(token, s.token):
        return False, "Missing or invalid token"
    return True, ""


_TOO_LARGE = json.dumps({"error": {"code": "too_large", "message": "Request body is too large"}}).encode()


class GuardMiddleware:
    """Pure ASGI (no per-request thread hop): host/origin/token check, body-size cap, security headers."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        ok, why = check_request(scope)
        if not ok:
            if scope["type"] == "websocket":
                await receive()
                return await send({"type": "websocket.close", "code": 4403})
            return await _reply(send, 403, "forbidden", why)
        if scope["type"] == "websocket":
            return await self.app(scope, receive, send)

        exceeded = False
        cap = None if scope["path"].startswith(UPLOAD_PATHS) else MAX_JSON_BODY
        if cap is not None:
            declared = _headers(scope).get("content-length", "")
            if declared.isdigit() and int(declared) > cap:
                return await _reply(send, 413, "too_large", "Request body is too large")
            seen = 0

            async def limited():
                nonlocal seen, exceeded
                msg = await receive()
                if msg["type"] == "http.request":
                    seen += len(msg.get("body", b""))
                    if seen > cap:  # chunked bodies that lie (or omit) content-length: stop feeding the app
                        exceeded = True
                        return {"type": "http.request", "body": b"", "more_body": False}
                return msg

            inner = limited
        else:
            inner = receive

        async def send_with_headers(msg):
            if exceeded:  # whatever the app made of the truncated body, the answer is 413
                if msg["type"] == "http.response.start":
                    await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(_TOO_LARGE)).encode()), *SEC_HEADERS]})
                elif msg["type"] == "http.response.body" and not msg.get("more_body"):
                    await send({"type": "http.response.body", "body": _TOO_LARGE})
                return
            if msg["type"] == "http.response.start":
                names = {k.lower() for k, _ in msg.get("headers", [])}
                msg = {**msg, "headers": list(msg.get("headers", [])) + [(k, v) for k, v in SEC_HEADERS if k not in names]}
            await send(msg)

        await self.app(scope, inner, send_with_headers)


async def _reply(send, status: int, code: str, why: str):
    body = json.dumps({"error": {"code": code, "message": why}}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *SEC_HEADERS]})
    await send({"type": "http.response.body", "body": body})
