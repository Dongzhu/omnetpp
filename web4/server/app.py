"""Zero-dependency HTTP server for the Aether Web 4.0 lab."""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .platform import Platform

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
MAX_BODY = 8 * 1024 * 1024


class AetherHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "AetherWeb4/1.0"

    platform: Platform = None  # type: ignore[assignment]

    # --------------------------------------------------------------- helpers
    def _send(self, status: int, payload: bytes, content_type: str,
              extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _json(self, status: int, data: dict) -> None:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send(status, payload, "application/json; charset=utf-8")

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("request body too large")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _api(self, method: str) -> None:
        try:
            body = self._read_body() if method == "POST" else {}
            status, data = self.platform.handle(method, self.path, body)
        except ValueError as exc:
            status, data = 400, {"error": str(exc)}
        except Exception as exc:  # pragma: no cover - defensive
            status, data = 500, {"error": f"{type(exc).__name__}: {exc}"}
        self._json(status, data)

    def _static(self) -> None:
        path = self.path.split("?")[0]
        if path in ("/", ""):
            path = "/index.html"
        candidate = (WEB_ROOT / path.lstrip("/")).resolve()
        try:
            candidate.relative_to(WEB_ROOT)
        except ValueError:
            self._send(403, b"forbidden", "text/plain")
            return
        if not candidate.is_file():
            candidate = WEB_ROOT / "index.html"
        try:
            payload = candidate.read_bytes()
        except OSError:
            self._send(404, b"not found", "text/plain")
            return
        ctype, _ = mimetypes.guess_type(str(candidate))
        if candidate.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif candidate.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif candidate.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif candidate.suffix == ".svg":
            ctype = "image/svg+xml"
        self._send(200, payload, ctype or "application/octet-stream")

    # --------------------------------------------------------------- verbs
    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(204, b"", "text/plain")

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/api/"):
            self._api("GET")
        else:
            self._static()

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if self.path.startswith("/api/"):
            self._api("POST")
        else:
            self._send(405, b"method not allowed", "text/plain")

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("AETHER_QUIET"):
            return
        sys.stderr.write("[aether] %s - %s\n" % (self.address_string(), fmt % args))


def build_server(host: str = "0.0.0.0", port: int = 8090) -> ThreadingHTTPServer:
    AetherHandler.platform = Platform()
    server = ThreadingHTTPServer((host, port), AetherHandler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aether Web 4.0 experiment lab")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args(argv)
    server = build_server(args.host, args.port)
    host, port = server.server_address[:2]
    print(f"Aether Web 4.0 lab listening on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
