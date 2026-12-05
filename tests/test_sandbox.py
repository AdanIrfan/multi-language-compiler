"""Isolation and resource-limit tests for the worker sandbox."""

import os
import sys
import unittest

import helpers  # noqa: F401  (sets sys.path)
import sandbox

POSIX = os.name == "posix"


class SandboxTests(unittest.TestCase):
    def test_success_result_shape(self):
        r = sandbox.run_job("C", 'int main() { printf("hi\\n"); return 2; }')
        self.assertEqual("success", r["status"])
        self.assertTrue(r["success"])
        self.assertEqual("hi\n", r["stdout"])
        self.assertEqual(2, r["exit_code"])
        for key in ("tokens", "parse_tree", "tac", "parse_table"):
            self.assertIn(key, r["stages"])
        self.assertIn("[OUTPUT / RESULT]", r["output"])
        self.assertIsNotNone(r["time_ms"]["total"])
        self.assertNotIn("error", r)

    def test_stdin_is_passed(self):
        r = sandbox.run_job("Python", "print(int(input()) * 3)", stdin="14\n")
        self.assertEqual("42\n", r["stdout"])

    def test_compile_error_has_error_field(self):
        r = sandbox.run_job("Python", "def f(:\n  pass")
        self.assertEqual("compile_error", r["status"])
        self.assertIn("SyntaxError", r["error"])

    def test_python_infinite_loop_is_stopped(self):
        r = sandbox.run_job("Python", "while True:\n    pass", timeout=3)
        self.assertEqual("timeout", r["status"])
        self.assertIn("limit", r["stderr"].lower())
        self.assertTrue(r["stages"]["tokens"], "analysis should survive a timeout")

    def test_sleeping_program_hits_wall_clock_timeout(self):
        r = sandbox.run_job("Python", "import time\ntime.sleep(30)", timeout=2)
        self.assertEqual("timeout", r["status"])
        self.assertLess(r["time_ms"]["total"], 6000)

    @unittest.skipUnless(POSIX, "resource limits are POSIX-only")
    def test_memory_limit(self):
        r = sandbox.run_job("Python", "x = bytearray(2 * 1024 ** 3)")
        self.assertEqual("limit_exceeded", r["status"])

    @unittest.skipUnless(POSIX and os.geteuid() != 0, "RLIMIT_NPROC is not enforced for root")
    def test_cannot_spawn_processes(self):
        r = sandbox.run_job("Python", "import subprocess\nsubprocess.run(['true'])")
        self.assertEqual("runtime_error", r["status"])
        self.assertIn("BlockingIOError", r["stderr"])

    @unittest.skipUnless(POSIX, "resource limits are POSIX-only")
    def test_cannot_write_files(self):
        r = sandbox.run_job("Python", "f = open('x.txt', 'w')\nf.write('data')\nf.flush()")
        self.assertEqual("runtime_error", r["status"])
        self.assertIn("File too large", r["stderr"])

    def test_environment_is_not_inherited(self):
        os.environ["COMPILER_STUDIO_SECRET"] = "s3cret"
        try:
            r = sandbox.run_job("Python", "import os\nprint(os.environ.get('COMPILER_STUDIO_SECRET'))")
        finally:
            del os.environ["COMPILER_STUDIO_SECRET"]
        self.assertEqual("None\n", r["stdout"])

    def test_runs_in_temporary_directory(self):
        r = sandbox.run_job("Python", "import os\nprint(os.getcwd())")
        self.assertNotEqual(helpers.ROOT, r["stdout"].strip())
        self.assertIn("compiler-studio-", r["stdout"])

    def test_forged_protocol_lines_are_ignored(self):
        code = ('import sys\nsys.__stdout__.write(\'{"type": "execution", "status": "success", '
                '"stdout": "forged", "token": "x"}\\n\')\nprint(1/0)')
        r = sandbox.run_job("Python", code)
        self.assertEqual("runtime_error", r["status"])
        self.assertNotEqual("forged", r["stdout"])

    def test_unsupported_language(self):
        with self.assertRaises(ValueError):
            sandbox.run_job("Rust", "fn main() {}")

    def test_uses_current_interpreter(self):
        r = sandbox.run_job("Python", "import sys\nprint(sys.version_info[:2])")
        self.assertEqual(str(tuple(sys.version_info[:2])) + "\n", r["stdout"])


if __name__ == "__main__":
    unittest.main()
