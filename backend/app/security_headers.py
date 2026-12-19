"""StitchHaven: security headers on every response (SECURITY.md "Web protections").

The Content-Security-Policy allows only this server. The built ``index.html`` has a
small inline script (it sets the theme before first paint); its SHA-256 hash is read
at startup and allowed by hash, so no ``'unsafe-inline'`` is needed for scripts.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response

_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL | re.I)


def inline_script_hashes(index_html: str) -> list[str]:
    hashes = []
    for body in _INLINE_SCRIPT.findall(index_html):
        digest = hashlib.sha256(body.encode()).digest()
        hashes.append("'sha256-" + base64.b64encode(digest).decode() + "'")
    return hashes


def build_csp(frontend_dist: Path | None) -> str:
    script_src = ["'self'"]
    if frontend_dist is not None and (frontend_dist / "index.html").is_file():
        script_src += inline_script_hashes((frontend_dist / "index.html").read_text("utf-8"))
    return "; ".join(
        [
            "default-src 'self'",
            "script-src " + " ".join(script_src),
            # React sets style attributes; inline styles can't run code.
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            "connect-src 'self'",
            "worker-src 'self'",
            "manifest-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "frame-ancestors 'none'",
            "form-action 'self'",
        ]
    )


def install_security_headers(app: FastAPI, frontend_dist: Path | None) -> None:
    csp = build_csp(frontend_dist)

    @app.middleware("http")
    async def _headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
