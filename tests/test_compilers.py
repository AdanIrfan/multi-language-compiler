"""Compiler pipeline tests: every language, the standard scenarios.

Infinite loops for Python are only tested through the sandbox
(tests/test_sandbox.py), because in-process execution has no timeout.
"""

import unittest

from helpers import compile_source

C_HEADER = "#include <stdio.h>\n"
CPP_HEADER = "#include <iostream>\nusing namespace std;\n"


class Mixin:
    language = None

    def run_ok(self, code, expected, stdin=""):
        analysis, execution, log = compile_source(self.language, code, stdin)
        self.assertEqual([], [d.message for d in analysis.errors], log)
        self.assertEqual("success", execution.status, execution.stderr)
        self.assertEqual(expected, execution.stdout)
        return analysis, execution, log

    def run_status(self, code, status, stdin=""):
        analysis, execution, log = compile_source(self.language, code, stdin)
        self.assertEqual(status, execution.status, log)
        return analysis, execution, log


class CTests(Mixin, unittest.TestCase):
    language = "C"

    def test_hello_world_and_all_stages(self):
        analysis, execution, log = self.run_ok(
            C_HEADER + 'int main() {\n    printf("Hello, World!\\n");\n    return 0;\n}', "Hello, World!\n")
        self.assertEqual(0, execution.exit_code)
        for stage in ("[1/5] LEXICAL", "[2/5] SYNTAX", "[3/5] PARSE TREE", "[4/5] THREE-ADDRESS", "[5/5] PARSE TABLE", "[OUTPUT / RESULT]"):
            self.assertIn(stage, log)
        data = analysis.to_dict()
        self.assertTrue(any(t["value"] == "printf" for t in data["tokens"]))
        self.assertEqual("Program", data["parse_tree"]["type"])
        self.assertIn("FUNC_BEGIN main", data["tac"])
        self.assertIn("Program", data["parse_table"])

    def test_variables_and_arithmetic(self):
        self.run_ok('int main() {\n int a = 17, b = 5; float f = 2.5;\n'
                    ' printf("%d %d %d %d %d\\n", a + b, a - b, a * b, a / b, a % b);\n'
                    ' printf("%.2f %5d|%-4d|%%\\n", f * 2, a, b);\n int c = 7 / 2.0;\n'
                    ' printf("%d %d %d\\n", c, -7 / 2, -7 % 2);\n return 0;\n}',
                    "22 12 85 3 2\n5.00    17|5   |%\n3 -3 -1\n")

    def test_int_overflow_wraps_like_32_bit(self):
        self.run_ok('int main() { int x = 2147483647; x = x + 1; printf("%d\\n", x); return 0; }',
                    "-2147483648\n")

    def test_conditionals_and_switch(self):
        self.run_ok('int main() {\n int x = 15;\n if (x > 20) printf("big\\n");\n else if (x > 10) printf("medium\\n");\n'
                    ' else printf("small\\n");\n switch (x % 3) { case 0: printf("zero\\n"); case 1: printf("one\\n"); break;'
                    ' default: printf("other\\n"); }\n printf("%d\\n", x > 10 ? 1 : 2);\n return 0;\n}',
                    "medium\nzero\none\n1\n")

    def test_loops_have_no_silent_iteration_cap(self):
        self.run_ok('int main() {\n long s = 0;\n for (int i = 1; i <= 20000; i++) { s += i; }\n printf("%ld\\n", s);\n'
                    ' int k = 0; do { k++; } while (k < 3);\n int w = 0; while (1) { w++; if (w == 5) break; if (w % 2) continue; }\n'
                    ' printf("%d %d\\n", k, w);\n return 0;\n}', "200010000\n3 5\n")

    def test_functions_recursion_and_globals(self):
        self.run_ok('int counter = 0;\nint fib(int n) { counter++; if (n < 2) return n; return fib(n - 1) + fib(n - 2); }\n'
                    'void bump(void) { counter = counter + 100; }\n'
                    'int main() { printf("%d\\n", fib(15)); bump(); printf("%d\\n", counter); return 0; }',
                    "610\n2073\n")

    def test_deep_recursion(self):
        self.run_ok('int sum(int n) { if (n == 0) return 0; return n + sum(n - 1); }\n'
                    'int main() { printf("%d\\n", sum(1500)); return 0; }', "1125750\n")

    def test_scanf_input(self):
        self.run_ok(C_HEADER + 'int main() {\n int a, b; float f; char name[20];\n scanf("%d %d", &a, &b);\n'
                    ' scanf("%f %s", &f, name);\n printf("%d %.1f %s\\n", a + b, f, name);\n return 0;\n}',
                    "7 2.5 Ada\n", stdin="3 4\n2.5 Ada\n")

    def test_scanf_eof_returns_minus_one(self):
        self.run_ok('int main() { int x = 9; int r = scanf("%d", &x); printf("%d %d\\n", r, x); return 0; }', "-1 9\n")

    def test_arrays_and_strings(self):
        self.run_ok('int main() {\n int arr[5] = {1, 2, 3};\n int s = 0;\n for (int i = 0; i < 5; i++) s += arr[i];\n'
                    ' arr[4] = 10; arr[0] += 5; arr[1]++;\n char word[] = "hey";\n'
                    ' printf("%d %d %d %d %s %d\\n", s, arr[4], arr[0], arr[1], word, (int) sizeof(arr));\n return 0;\n}',
                    "6 10 6 3 hey 20\n")

    def test_short_circuit_evaluation(self):
        self.run_ok('int main() { int b = 0; if (b != 0 && 10 / b > 1) printf("x"); else printf("safe\\n"); return 0; }',
                    "safe\n")

    def test_syntax_error_is_reported_and_not_executed(self):
        analysis, execution, _ = self.run_status('int main() {\n    int x = ;\n    printf("hi\\n")\n    return 0;\n}',
                                                 "compile_error")
        lines = sorted(d.line for d in analysis.errors)
        self.assertEqual([2, 3], lines)
        self.assertEqual("", execution.stdout)

    def test_lexer_errors(self):
        analysis, _, _ = self.run_status('int main() { int x = 5 @ 2; printf("unterminated); return 0; }', "compile_error")
        messages = " ".join(d.message for d in analysis.errors)
        self.assertIn("Unexpected character '@'", messages)
        self.assertIn("Missing terminating", messages)

    def test_undeclared_identifier_and_function(self):
        analysis, _, _ = self.run_status('int main() {\n printf("%d", y);\n foo();\n return 0;\n}', "compile_error")
        messages = [(d.line, d.message) for d in analysis.errors]
        self.assertIn((2, "'y' undeclared (first use in this function)"), messages)
        self.assertIn((3, "call to undeclared function 'foo'"), messages)

    def test_missing_main(self):
        analysis, _, _ = self.run_status('int add(int a, int b) { return a + b; }', "compile_error")
        self.assertIn("main", analysis.errors[0].message)

    def test_runtime_errors(self):
        for code, fragment in [
            ('int main() { int z = 0; printf("%d", 10 / z); return 0; }', "division by zero"),
            ('int main() { int a[3]; a[3] = 1; return 0; }', "out of bounds"),
            ('int f(int n) { return f(n + 1); }\nint main() { return f(0); }', "stack overflow"),
        ]:
            _, execution, _ = self.run_status(code, "runtime_error")
            self.assertIn(fragment, execution.stderr)

    def test_output_before_runtime_error_is_kept(self):
        _, execution, _ = self.run_status('int main() { printf("before\\n"); int z = 0; return 1 / z; }', "runtime_error")
        self.assertEqual("before\n", execution.stdout)

    def test_infinite_loop_hits_execution_limit(self):
        _, execution, _ = self.run_status('int main() { while (1) { } return 0; }', "limit_exceeded")
        self.assertIn("possible infinite loop", execution.stderr)

    def test_exit_code(self):
        _, execution, _ = self.run_ok('int main() { return 3; }', "")
        self.assertEqual(3, execution.exit_code)

    def test_large_source(self):
        code = "int main() {\n int s = 0;\n" + " s = s + 1;\n" * 3000 + ' printf("%d\\n", s);\n return 0;\n}'
        self.run_ok(code, "3000\n")

    def test_empty_source_reports_missing_main(self):
        self.run_status("", "compile_error")

    def test_legacy_simulate_c_api(self):
        from c_compiler import CLexer, CParser, simulate_c
        tree = CParser(CLexer('int main() { printf("ok"); return 0; }').tokenize()).parse()
        self.assertEqual("ok", simulate_c(tree))


class CppTests(Mixin, unittest.TestCase):
    language = "C++"

    def test_hello_world(self):
        self.run_ok(CPP_HEADER + 'int main() {\n    cout << "Hello, World!" << endl;\n    return 0;\n}', "Hello, World!\n")

    def test_expressions_in_cout(self):
        self.run_ok(CPP_HEADER + 'int main() {\n int a = 17, b = 5;\n cout << a + b << " " << a * b << " " << a / b << " " << a % b << endl;\n'
                    ' double d = 7.5; cout << d << " " << (a > b) << endl;\n return 0;\n}', "22 85 3 2\n7.5 1\n")

    def test_cout_does_not_add_newlines(self):
        self.run_ok(CPP_HEADER + 'int main() { for (int i = 0; i < 3; i++) { cout << i << " "; } cout << "\\n"; return 0; }',
                    "0 1 2 \n")

    def test_conditionals_loops_functions(self):
        self.run_ok(CPP_HEADER + 'int sq(int x) { return x * x; }\nint main() {\n int total = 0;\n'
                    ' for (int i = 1; i <= 4; i++) { if (i % 2 == 0) total += sq(i); }\n'
                    ' bool ok = total == 20;\n cout << total << " " << ok << endl;\n return 0;\n}', "20 1\n")

    def test_cin_and_getline(self):
        self.run_ok(CPP_HEADER + 'int main() {\n int n; string word; char c;\n cin >> n >> word >> c;\n string rest;\n getline(cin, rest);\n'
                    ' getline(cin, rest);\n cout << n * 2 << " " << word << " " << c << " [" << rest << "]" << endl;\n return 0;\n}',
                    "42 hi x [a full line]\n", stdin="21 hi x\na full line\n")

    def test_std_qualified_names_and_strings(self):
        self.run_ok('#include <iostream>\n#include <string>\nint main() {\n std::string s = "hi";\n s = s + "!";\n'
                    ' std::cout << s << std::endl;\n return 0;\n}', "hi!\n")

    def test_arrays(self):
        self.run_ok(CPP_HEADER + 'int main() { int a[3] = {4, 5, 6}; cout << a[0] + a[2] << endl; return 0; }', "10\n")

    def test_class_definitions_still_parse(self):
        with open(__import__("os").path.join(__import__("helpers").ROOT, "sample_cpp.txt")) as f:
            code = f.read().replace("END", "")
        analysis, execution, _ = self.run_status(code, "success")
        self.assertIn("CLASS_BEGIN Rectangle", analysis.tac)
        self.assertIn("a is less than b", execution.stdout)

    def test_missing_semicolon(self):
        analysis, _, _ = self.run_status(CPP_HEADER + 'int main() {\n    cout << "x" << endl\n    return 0;\n}', "compile_error")
        self.assertEqual(4, analysis.errors[0].line)
        self.assertIn("expected ';'", analysis.errors[0].message)

    def test_unsupported_features_are_reported(self):
        analysis, _, _ = self.run_status(CPP_HEADER + 'int main() { vector<int> v; return 0; }', "compile_error")
        self.assertIn("not supported", analysis.errors[0].message)

    def test_runtime_error(self):
        _, execution, _ = self.run_status(CPP_HEADER + 'int main() { int z = 0; cout << 5 % z << endl; return 0; }', "runtime_error")
        self.assertIn("modulo by zero", execution.stderr)

    def test_infinite_loop(self):
        self.run_status(CPP_HEADER + 'int main() { for (;;) { } return 0; }', "limit_exceeded")


class PythonTests(Mixin, unittest.TestCase):
    language = "Python"

    def test_hello_world(self):
        analysis, _, _ = self.run_ok('print("Hello, World!")', "Hello, World!\n")
        self.assertIn('PRINT "Hello, World!"', analysis.tac)

    def test_arithmetic(self):
        self.run_ok('a = 17\nb = 5\nprint(a + b, a - b, a * b, a / b, a // b, a % b, a ** 2)', "22 12 85 3.4 3 2 289\n")

    def test_conditionals_loops_functions(self):
        self.run_ok('def fib(n):\n    return n if n < 2 else fib(n - 1) + fib(n - 2)\n'
                    'for i in range(3):\n    if i == 1:\n        continue\n    print(i, fib(10 + i))\n', "0 55\n2 144\n")

    def test_input(self):
        self.run_ok('name = input("Name: ")\nage = int(input())\nprint(f"Hi {name}, {age + 1}")', "Name: Hi Ada, 37\n",
                    stdin="Ada\n36\n")

    def test_collections(self):
        self.run_ok('xs = [3, 1, 2]\nxs.sort()\nd = {"a": 1}\nprint(xs[0], xs[-1], len(xs), d["a"], xs[1:])', "1 3 3 1 [2, 3]\n")

    def test_parse_tree_handles_subscripts_and_methods(self):
        analysis, _, _ = self.run_ok('xs = [1, 2]\nxs.append(3)\nprint(xs[2] ** 2)', "9\n")
        types = set()

        def walk(node):
            types.add(node.type)
            for c in node.children:
                walk(c)
        walk(analysis.tree)
        self.assertTrue({"MethodCall", "Subscript"} <= types)

    def test_syntax_error_has_line_and_is_not_executed(self):
        analysis, execution, _ = self.run_status('print("ok")\ndef f(:\n    pass', "compile_error")
        self.assertEqual(2, analysis.errors[0].line)
        self.assertEqual("", execution.stdout)

    def test_indentation_error(self):
        analysis, _, _ = self.run_status('if True:\nprint("x")', "compile_error")
        self.assertIn("IndentationError", analysis.errors[0].message)

    def test_runtime_error_traceback(self):
        _, execution, _ = self.run_status('print("before")\nprint(1 / 0)', "runtime_error")
        self.assertEqual("before\n", execution.stdout)
        self.assertIn("ZeroDivisionError", execution.stderr)
        self.assertIn("line 2", execution.stderr)
        self.assertNotIn("python_compiler.py", execution.stderr)   # internal frames hidden

    def test_input_without_stdin(self):
        _, execution, _ = self.run_status('input()', "runtime_error")
        self.assertIn("EOFError", execution.stderr)

    def test_sys_exit(self):
        _, execution, _ = self.run_status('import sys\nprint("bye")\nsys.exit(4)', "runtime_error")
        self.assertEqual(4, execution.exit_code)
        self.assertEqual("bye\n", execution.stdout)

    def test_output_limit(self):
        _, execution, _ = self.run_status('while True:\n    print("spam" * 1000)', "limit_exceeded")
        self.assertIn("Output limit", execution.stderr)

    def test_large_source(self):
        self.run_ok("s = 0\n" + "s = s + 1\n" * 3000 + "print(s)", "3000\n")


class SampleFileTests(unittest.TestCase):
    def test_sample_files_compile_and_run(self):
        import os
        from helpers import ROOT
        expected = {"c": "Factorial of 5 = 120", "cpp": "x = 5", "python": "120"}
        for name, lang in (("c", "C"), ("cpp", "C++"), ("python", "Python")):
            with open(os.path.join(ROOT, f"sample_{name}.txt")) as f:
                code = f.read().replace("\nEND", "\n")
            _, execution, log = compile_source(lang, code)
            self.assertEqual("success", execution.status, log)
            self.assertIn(expected[name], execution.stdout)


if __name__ == "__main__":
    unittest.main()
