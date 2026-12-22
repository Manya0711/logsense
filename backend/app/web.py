"""Serve the built web UI from the API process, for single-service deployments.

The Compose setup serves the UI from nginx; hosts that run one service (Render's free
plan, for one) set STATIC_DIR instead. This mirrors nginx.conf.template: the same
security headers, long-lived caching for hashed assets, and the SPA shell for every
client-side route.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse

from app.core.errors import NotFoundError

logger = logging.getLogger(__name__)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}
# Only on UI responses: the API docs at /docs load Swagger UI from a CDN.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
ASSET_CACHE = "public, max-age=31536000, immutable"


def mount_web_ui(app: FastAPI, static_dir: Path) -> bool:
    """Serve `static_dir` (a Vite build) at `/`. Call after the API routes are added."""
    root = static_dir.resolve()
    index = root / "index.html"
    if not index.is_file():
        logger.warning("STATIC_DIR %s has no index.html; the web UI is not served.", root)
        return False

    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def _security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    def _page(path: Path, cache: str) -> FileResponse:
        return FileResponse(
            path, headers={"Cache-Control": cache, "Content-Security-Policy": CONTENT_SECURITY_POLICY}
        )

    @app.get("/{path:path}", include_in_schema=False)
    def web_ui(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise NotFoundError("Resource not found.")
        candidate = (root / path).resolve()
        if path and candidate.is_relative_to(root) and candidate.is_file():
            return _page(candidate, ASSET_CACHE if path.startswith("assets/") else "no-cache")
        if path.startswith("assets/"):
            raise NotFoundError("Resource not found.")
        # Client-side routes (/anomalies/42, /settings, ...) all get the SPA shell.
        return _page(index, "no-cache")

    logger.info("Serving the web UI from %s", root)
    return True
