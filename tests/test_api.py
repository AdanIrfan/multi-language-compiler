"""HTTP API tests against a real server instance on a random port."""

import json
import threading
import unittest
import urllib.error
import urllib.request

import helpers  # noqa: F401
from web_server import make_server


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, path, body=None, method=None, headers=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()

    def compile(self, **body):
        status, _, content = self.request("/api/compile", body)
        return status, json.loads(content)

    def test_health(self):
        status, _, content = self.request("/api/health")
        self.assertEqual(200, status)
        self.assertEqual("ok", json.loads(content)["status"])

    def test_languages(self):
        status, _, content = self.request("/api/languages")
        data = json.loads(content)
        self.assertEqual(["C", "C++", "Python"], [lang["id"] for lang in data["languages"]])
        self.assertIn("wall_seconds", data["limits"])

    def test_frontend_assets(self):
        for path, ctype in [("/", "text/html"), ("/styles.css", "text/css"), ("/app.js", "text/javascript"),
                            ("/editor.js", "text/javascript"), ("/examples.js", "text/javascript"), ("/theme.js", "text/javascript"),
                            ("/favicon.svg", "image/svg+xml"), ("/favicon.ico", "image/svg+xml")]:
            status, headers, _ = self.request(path)
            self.assertEqual(200, status, path)
            self.assertIn(ctype, headers["Content-Type"], path)
            self.assertIn("default-src 'self'", headers["Content-Security-Policy"])

    def test_unknown_path_and_traversal(self):
        for path in ("/nope", "/../web_server.py", "/frontend/app.js", "/%2e%2e/main.py"):
            status, _, _ = self.request(path)
            self.assertEqual(404, status, path)

    def test_compile_each_language(self):
        cases = {
            "C": ('int main() { int n; scanf("%d", &n); printf("%d\\n", n * n); return 0; }', "9\n"),
            "C++": ('#include <iostream>\nusing namespace std;\nint main() { int n; cin >> n; cout << n * n << endl; return 0; }', "9\n"),
            "Python": ("n = int(input())\nprint(n * n)", "9\n"),
        }
        for language, (code, expected) in cases.items():
            status, data = self.compile(language=language, code=code, stdin="3")
            self.assertEqual(200, status, data)
            self.assertEqual("success", data["status"], data)
            self.assertEqual(expected, data["stdout"])
            self.assertIn("output", data)          # legacy field kept

    def test_compile_error_and_runtime_error_statuses(self):
        _, data = self.compile(language="C", code="int main() { int x = ; return 0; }")
        self.assertEqual("compile_error", data["status"])
        self.assertEqual(1, data["diagnostics"][0]["line"])
        _, data = self.compile(language="Python", code="print(1/0)")
        self.assertEqual("runtime_error", data["status"])
        self.assertIn("ZeroDivisionError", data["stderr"])

    def test_timeout_does_not_hang_server(self):
        _, data = self.compile(language="Python", code="while True:\n    pass")
        self.assertEqual("timeout", data["status"])
        status, _, _ = self.request("/api/health")
        self.assertEqual(200, status)

    def test_concurrent_requests_do_not_mix_output(self):
        results = {}

        def work(i):
            results[i] = self.compile(language="Python", code=f"for _ in range(200):\n    print({i})")[1]["stdout"]
        threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for i in range(6):
            self.assertEqual(f"{i}\n" * 200, results[i])

    def test_validation_errors(self):
        for body, code in [
            ({"language": "Rust", "code": "x"}, 400),
            ({"language": "C", "code": "   "}, 400),
            ({"language": "C"}, 400),
            ({"language": "C", "code": "int main(){}", "stdin": 5}, 400),
            ({"language": "C", "code": "int main(){}", "stdin": "x" * 100_001}, 413),
        ]:
            status, data = self.compile(**body)
            self.assertEqual(code, status, body)
            self.assertIn("error", data)
        status, _, _ = self.request("/api/compile", raw=b"not json")
        self.assertEqual(400, status)
        status, _, _ = self.request("/api/compile", raw=b"[1, 2]")
        self.assertEqual(400, status)
        status, _, _ = self.request("/api/compile", raw=b"x" * 1_000_001)
        self.assertEqual(413, status)

    def test_cors(self):
        status, headers, _ = self.request("/api/compile", method="OPTIONS", headers={"Origin": "http://localhost:5500"})
        self.assertEqual(204, status)
        self.assertEqual("http://localhost:5500", headers["Access-Control-Allow-Origin"])
        status, _, _ = self.request("/api/compile", method="OPTIONS", headers={"Origin": "http://evil.example"})
        self.assertEqual(403, status)


if __name__ == "__main__":
    unittest.main()
