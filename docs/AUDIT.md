# Project Audit — Multi-Language Compiler (Compiler Studio)

Audit of commit `2120b5c` (initial commit), done before any changes.

## 1. Architecture and technology stack

| Layer | Implementation |
|---|---|
| Compiler engine | Pure Python 3, no dependencies. One module per language: `c_compiler.py`, `cpp_compiler.py` (extends the C classes), `python_compiler.py`. Shared token types, AST node, tree printer, TAC base class and parse-table printer live in `shared.py`. |
| Pipeline (per language) | Hand-written lexer → recursive-descent parser → parse tree → three-address code (TAC) → representative LL(1) parse table → "result". Every stage `print()`s to stdout. |
| Execution ("result") | **C / C++**: a tree-walking interpreter over the AST (`CASTInterpreter`, `CppASTInterpreter`). **Python**: the user's source is run with `exec()` **inside the server process**. |
| Backend | `web_server.py`: stdlib `ThreadingHTTPServer` on `127.0.0.1`. `GET /` serves the three frontend files, `GET /api/health`, `POST /api/compile {language, code}` → `{output}` (200) or `{error, output}` (422). Output is captured with `contextlib.redirect_stdout`. CORS allow-list for Live Server ports 3000/5500. |
| Frontend | `frontend/index.html`, `app.js`, `styles.css`: vanilla JS, no build. Plain `<textarea>` with a line-number gutter, three language tabs, Load example / Clear / Compile buttons, one `<pre>` with the whole compiler log. |
| Other entry points | `main.py`: default starts the web server and opens a browser; `--cli` is an interactive terminal menu; `--gui` is a Tkinter desktop app. |
| Database / env vars | None. |
| Tests / lint / CI | **None.** No test files, no linter configuration, no CI. |
| Packaging | No `requirements.txt` (only the stdlib is used). No `.gitignore`; compiled `__pycache__/*.pyc` files were committed. |

## 2. Supported languages

C, C++ and Python, all three in the backend, CLI, GUI and web UI. Unsupported language names get HTTP 400.

What each language actually supports is a **subset**, which the UI does not say:

* **C**: `int/float/char/double/long/short` scalars, `if/else`, `while`, `for`, functions and recursion, `return`, `break/continue`, `printf` with `%d %i %f %s %c`. **Missing:** arrays, `scanf` (a no-op), `&`, `do…while`, prefix `++i`, `*= /= %=`, ternary, multiple declarators (`int a, b;`), printf width/precision.
* **C++**: the C subset plus `cout <<`, `using namespace`, `class` bodies (skipped at run time), `namespace`, `template` (parsed only). `cin` is a no-op.
* **Python**: runs on real CPython via `exec`, so runtime behaviour is correct. The custom lexer/parser that produce the tree/TAC handle only a simple subset (no subscripts, attributes, `**`, `//` or f-strings in the tree).

## 3. Main workflow

Browser → `POST /api/compile` → `COMPILERS[language](code).compile()` under `redirect_stdout` → the full text log comes back → the frontend shows it in one `<pre>`. The status is "SUCCESS" whenever HTTP 200 comes back, which happens even when the program has syntax or runtime errors.

## 4. Baseline test results (original code, run through the real HTTP API)

Run with a black-box probe (13 scenarios per language) against `python3 main.py --port 8765`.

| Scenario | C | C++ | Python |
|---|---|---|---|
| Hello world | PASS | PASS | PASS |
| Variables / arithmetic | **FAIL**: `%.2f` printed literally | **FAIL**: `int a = 17, b = 5;` → parse errors, `cout << a + b` printed `17` | PASS |
| Conditionals | PASS | PASS | PASS |
| Loops | **FAIL**: loops silently stop at 10,000 iterations (sum 1..20000 gave 50005000), `do…while` ran once | PASS | PASS |
| Functions / recursion | PASS | PASS | PASS |
| User input | **FAIL**: `&` is a lexer error, `scanf` ignored, no stdin | **FAIL**: `cin` ignored | **FAIL**: no stdin, so `input()` → EOFError |
| Arrays | **FAIL**: parse errors, printed `0 0` | **FAIL** | PASS |
| Invalid syntax | **FAIL**: parser errors printed but reported as SUCCESS | **FAIL**: missing `;` not detected at all | **FAIL**: shown as "Runtime Error", status SUCCESS |
| Runtime error (÷0) | **FAIL**: silently evaluates to `0` | **FAIL**: `5 % 0` printed `5` | Reported, but status SUCCESS |
| Undeclared variable | **FAIL**: silently `0` | n/a | (real Python) |
| Empty source | PASS (400) | PASS (400) | PASS (400) |
| Large source (3000 lines) | PASS | not run | PASS |
| Infinite loop | **FAIL**: silently cut off, reported SUCCESS | **FAIL**: same | **CRITICAL FAIL**: request never returns; the server thread spins at 100% CPU forever |
| Unsupported language | PASS (400) | | |

## 5. Bugs and weaknesses found

### Security / reliability (critical)
1. **Arbitrary code execution in the server process.** Python submissions go to `exec()` with full builtins, inside the web server. Any submission can read or write files, spawn processes, or kill the server.
2. **No timeout or resource limits.** `while True: pass` hangs a server thread for good; memory bombs can take the host down.
3. **`redirect_stdout` is process-global**, but the server is threaded, so concurrent requests can mix their outputs.
4. No limit on concurrent compilations.

### Correctness
5. The C/C++ interpreter ends loops after 10,000 iterations **without telling anyone**, so programs give wrong answers.
6. Errors are swallowed: division by zero → `0`, undeclared identifiers → `0`, calls to undefined functions → `0`, missing `main` → "No output produced".
7. Syntax errors are printed but compilation still "succeeds" and the program still runs on a broken tree.
8. `&&` and `||` do not short-circuit, so `b != 0 && a / b > 1` evaluates `a / b`.
9. `printf` ignores width/precision/length (`%5d`, `%.2f`, `%ld`, `%lf`, `%%`).
10. Assigning to an `int` does not truncate (`int c = 7 / 2.0;` stores `3.5`).
11. C++ `cout << a + b` parses only a primary expression, so `a + b` prints `a`.
12. Missing C features, listed in section 2.
13. Python syntax errors are labelled "Runtime Error".
14. An unterminated string or comment is consumed silently with no diagnostic.

### API / frontend
15. Every finished compile is reported as **SUCCESS**; there is no structured status, no separate program output, no execution time, no stdin.
16. Switching language **throws away the user's code** without warning, because the tab click loads the example.
17. "Clear" leaves the old output on screen.
18. The fonts named in CSS (DM Sans, Space Grotesk, DM Mono) are never loaded, so the page falls back to generic fonts.
19. No syntax highlighting, auto-indent or theme switch, and the output is a single plain log.
20. The error help text is Windows-only (`py main.py`, PowerShell).
21. `/favicon.ico` returns 404, which shows up as a console error.
22. The sample `.txt` files end with `END`. On review this is intentional (it is the CLI input terminator for pasting), so they were kept; the tests strip it.

## 6. Missing or incomplete functionality

* Program input (stdin) for all three languages.
* Execution isolation, limits, and a timeout status.
* Structured results: separate stages, diagnostics with line numbers, exit code, timing.
* Tests of any kind.
* A `.gitignore`, a README and start instructions.

## 7. Testing infrastructure

None existed. Python's stdlib `unittest` and the locally installed Playwright Chromium (`~/.cache/ms-playwright`) are available, so tests can be added without new project dependencies.

## 8. Resolution

All the issues above were addressed on branch `feature/audit-fixes-redesign`, except where the README lists a remaining limitation. See README.md for the new architecture, the security model and how to run the tests.
