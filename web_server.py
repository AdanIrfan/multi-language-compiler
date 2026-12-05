"""Local web frontend and compile API for Compiler Studio."""

import json
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
MAX_REQUEST_BYTES = 1_000_000
ALLOWED_FRONTEND_ORIGINS = {
    "http://127.0.0.1:3000",
    "http://localhost:3000",
    "http://127.0.0.1:5500",
    "http://localhost:5500",
}

sys.path.insert(0, BASE_DIR)

from c_compiler import CCompiler  # noqa: E402
from cpp_compiler import CppCompiler  # noqa: E402
from python_compiler import PythonCompiler  # noqa: E402
import sandbox  # noqa: E402

COMPILERS = {
    "C": CCompiler,
    "C++": CppCompiler,
    "Python": PythonCompiler,
}
MAX_STDIN_CHARS = 100_000

FRONTEND_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/editor.js": ("editor.js", "text/javascript; charset=utf-8"),
    "/examples.js": ("examples.js", "text/javascript; charset=utf-8"),
    "/theme.js": ("theme.js", "text/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.ico": ("favicon.svg", "image/svg+xml"),
}


class CompilerStudioHandler(BaseHTTPRequestHandler):
    server_version = "CompilerStudio/1.0"

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json(200, {"status": "ok", "service": "Compiler Studio"})
            return
        if path == "/api/languages":
            self._send_json(200, {
                "languages": [{"id": key, **meta} for key, meta in sandbox.LANGUAGES.items()],
                "limits": {
                    "wall_seconds": sandbox.WALL_TIMEOUT_SECONDS,
                    "cpu_seconds": sandbox.CPU_LIMIT_SECONDS,
                    "memory_mb": sandbox.MEMORY_LIMIT_MB,
                    "max_request_bytes": MAX_REQUEST_BYTES,
                    "max_stdin_chars": MAX_STDIN_CHARS,
                },
            })
            return

        asset = FRONTEND_FILES.get(path)
        if asset is None:
            self.send_error(404, "Not found")
            return

        filename, content_type = asset
        try:
            with open(os.path.join(FRONTEND_DIR, filename), "rb") as frontend_file:
                content = frontend_file.read()
        except OSError:
            self.send_error(500, "Frontend assets could not be read")
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self' http://127.0.0.1:8000 http://localhost:8000; img-src 'self' data:; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self):
        if urlparse(self.path).path != "/api/compile":
            self._send_json(404, {"error": "Not found"})
            return

        origin = self.headers.get("Origin")
        if origin not in ALLOWED_FRONTEND_ORIGINS:
            self._send_json(403, {"error": "Frontend origin is not allowed"})
            return

        self.send_response(204)
        self._add_cors_headers(origin)
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        if urlparse(self.path).path != "/api/compile":
            self._send_json(404, {"error": "Not found"})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length"})
            return
        if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
            # Drain a bounded amount so the client can read the 413 instead of
            # seeing a reset connection, then close the connection.
            remaining = min(max(content_length, 0), 8 * MAX_REQUEST_BYTES)
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
            self.close_connection = True
            self._send_json(413, {"error": "Request must be between 1 byte and 1 MB"})
            return

        try:
            request = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON"})
            return

        if not isinstance(request, dict):
            self._send_json(400, {"error": "Request body must be a JSON object"})
            return

        language = request.get("language")
        code = request.get("code")
        stdin = request.get("stdin", "")
        if language not in COMPILERS:
            self._send_json(400, {"error": "Choose C, C++, or Python"})
            return
        if not isinstance(code, str) or not code.strip():
            self._send_json(400, {"error": "Enter source code before compiling"})
            return
        if stdin is None:
            stdin = ""
        if not isinstance(stdin, str):
            self._send_json(400, {"error": "Program input (stdin) must be text"})
            return
        if len(stdin) > MAX_STDIN_CHARS:
            self._send_json(413, {"error": f"Program input is limited to {MAX_STDIN_CHARS:,} characters"})
            return

        try:
            result = sandbox.run_job(language, code, stdin)
        except sandbox.SandboxBusy as exc:
            self._send_json(503, {"error": str(exc), "status": "busy"})
            return
        except Exception as exc:  # never leak a stack trace to the client
            self.log_message("compile job failed: %r", exc)
            self._send_json(500, {"error": "Internal compiler error", "status": "internal_error"})
            return

        self._send_json(500 if result["status"] == "internal_error" else 200, result)

    def _send_json(self, status, payload):
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        origin = self.headers.get("Origin")
        if origin in ALLOWED_FRONTEND_ORIGINS:
            self._add_cors_headers(origin)
        self.end_headers()
        self.wfile.write(content)

    def _add_cors_headers(self, origin):
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")

    def log_message(self, format_string, *args):
        print(f"[Compiler Studio] {self.address_string()} - {format_string % args}")


def make_server(port=8000):
    if not 0 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    server = ThreadingHTTPServer(("127.0.0.1", port), CompilerStudioHandler)
    server.daemon_threads = True
    return server


def run_web_server(port=8000, open_browser=True):
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    server = make_server(port)
    url = f"http://127.0.0.1:{port}"
    print(f"Compiler Studio is running at {url}")
    print("Press Ctrl+C to stop the server.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nCompiler Studio stopped.")
    finally:
        server.server_close()
