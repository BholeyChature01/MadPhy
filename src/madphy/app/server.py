"""Local HTTP server for the app page: static files plus ``POST /api/<method>`` to AppApi.

Bound to 127.0.0.1 only. Every API call must carry the per-launch token in the
``X-MadPhy-Token`` header; a custom header makes browsers send a CORS preflight, which this
server never answers, so other web pages cannot call the API. Only methods named in
:data:`madphy.app.api.EXPOSED` are reachable.
"""

from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from madphy.app.api import EXPOSED, AppApi
from madphy.core.errors import MadPhyError
from madphy.core.spec import format_validation_error

__all__ = ["STATIC", "start_server"]

STATIC = Path(__file__).resolve().parent / "static"
# Explicit types: Windows' registry can map .js to text/plain, which breaks module scripts.
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def _handler(api: AppApi, token: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # quiet console
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            rel = self.path.split("?")[0].lstrip("/") or "index.html"
            target = (STATIC / rel).resolve()
            if (
                not target.is_relative_to(STATIC)
                or not target.is_file()
                or target.suffix not in _TYPES
            ):
                self._send(404, b"not found", "text/plain")
                return
            self._send(200, target.read_bytes(), _TYPES[target.suffix])

        def do_POST(self) -> None:
            if not secrets.compare_digest(self.headers.get("X-MadPhy-Token", ""), token):
                self._send(403, b"forbidden", "text/plain")
                return
            name = self.path.removeprefix("/api/")
            if not self.path.startswith("/api/") or name not in EXPOSED:
                self._send(404, b"unknown method", "text/plain")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                args = json.loads(self.rfile.read(length) or b"{}").get("args", [])
                out: dict[str, Any] = {"ok": True, "result": getattr(api, name)(*args)}
            except ValidationError as exc:
                out = {"ok": False, "error": format_validation_error(exc)}
            except MadPhyError as exc:
                out = {"ok": False, "error": str(exc)}
            except Exception as exc:  # shown on the page, never swallowed
                out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            self._send(200, json.dumps(out).encode(), "application/json")

    return Handler


def start_server(api: AppApi, port: int = 0) -> tuple[ThreadingHTTPServer, str, str]:
    """Serve on 127.0.0.1 in a daemon thread. Returns (server, page URL with token, token)."""
    token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(api, token))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/?t={token}", token
