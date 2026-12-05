# Compiler Studio: Multi-Language Compiler

An educational compiler and online-IDE-style workspace for **C, C++ and Python**.
Each program goes through every compiler stage, and each stage can be inspected:

**lexer → parser → semantic checks → parse tree → three-address code (TAC) → LL(1) parse table → execution**

C and C++ programs are executed by an AST interpreter. Python programs run on the real CPython interpreter. Every run happens in an isolated, resource-limited process.

## Quick start

Requirements: Python 3.8+. No third-party packages are needed to run the app.

```bash
python3 main.py              # browser IDE at http://127.0.0.1:8000 (opens a browser)
python3 main.py --no-browser # same, without opening a browser
python3 main.py --port 9000  # another port
python3 main.py --cli        # interactive terminal mode
python3 main.py --gui        # Tkinter desktop app
```

On Windows use `py main.py`. Open the app through the server URL, not by opening `frontend/index.html` directly.

## Features

- **Code editor**: syntax highlighting for C, C++ and Python, line numbers, current line, error markers in the gutter, auto-indent, bracket and quote pairing, Tab / Shift+Tab, Ctrl+/ comments.
- **Run** with the button or Ctrl/Cmd+Enter. The button is disabled while a run is in progress, so a program cannot be submitted twice.
- **Program input** panel feeds `scanf`, `cin`, `getline` and `input()`.
- **Output tabs**:
  - *Console*: stdout, errors, status, exit code, compile/run time
  - *Problems*: diagnostics with line numbers; click one to jump to the line
  - *Tokens*: filterable table
  - *Parse tree*: collapsible
  - *TAC*
  - *Parse table*
  - *Full log*: the classic text output
- Example programs for every language. Reset and clear can be undone.
- Each language keeps its own code, saved automatically in the browser.
- Dark and light themes, a resizable split view, and responsive layouts for desktop, tablet and mobile.
- Keyboard accessible: ARIA tabs and radio group, labelled controls, skip link, reduced-motion support.

### Supported language subsets

| Language | Supported | Not supported |
|---|---|---|
| C | `int char float double long short unsigned bool`, 1-D arrays, strings/char arrays, `if/else`, `switch`, `while`, `do…while`, `for`, `break/continue`, functions, recursion, globals, all arithmetic/relational/logical/bitwise/compound/ternary operators, casts, `sizeof`, `printf` (flags/width/precision), `scanf`, `puts`, `putchar`, `getchar`, `abs`, `sqrt`, `pow`, `floor`, `ceil`, `strlen`, `exit` | pointers (except `&x` in `scanf`), structs, multi-dimensional arrays, dynamic memory |
| C++ | the C subset plus `cout`, `cin`, `getline`, `endl`, `std::` names, `string`, `bool`, `auto`; `class`, `namespace` and `template` are parsed and shown in the tree and TAC | creating objects, STL containers, `new`/`delete`, references |
| Python | the full language and standard library (runs on CPython) | spawning processes, writing files (blocked by the sandbox) |

Using an unsupported feature produces a clear compile error. It is never silently ignored.

## Architecture

```
frontend/            static UI (vanilla JS modules, no build step)
  index.html  styles.css  app.js  editor.js  examples.js  theme.js  favicon.svg
web_server.py        stdlib HTTP server: static files + JSON API (127.0.0.1 only)
sandbox.py           runs each job in an isolated worker process with limits
compile_worker.py    the worker: applies rlimits, runs the pipeline, streams JSON
shared.py            tokens, AST, TAC base, diagnostics, BaseCompiler pipeline
c_compiler.py        C lexer, parser, semantic checker, TAC, interpreter
cpp_compiler.py      C++ extensions on top of the C classes
python_compiler.py   Python lexer/parser/TAC + CPython execution
main.py              entry point: web (default), --cli, --gui
tests/               unittest suites + browser e2e (tests/e2e)
docs/AUDIT.md        audit of the original project and baseline results
```

### API

`POST /api/compile` with `{"language": "C" | "C++" | "Python", "code": "...", "stdin": "..."}` (`stdin` is optional).

```jsonc
{
  "status": "success | compile_error | runtime_error | timeout | limit_exceeded | internal_error",
  "success": true,
  "stdout": "...", "stderr": "...", "exit_code": 0,
  "diagnostics": [{"stage": "syntax", "severity": "error", "line": 3, "message": "expected ';' ..."}],
  "stages": {"tokens": [...], "parse_tree": {...}, "tac": [...], "parse_table": {...}},
  "output": "full classic compiler log",
  "time_ms": {"compile": 1.2, "execute": 0.3, "total": 48.0},
  "error": "first error message (only when not successful)"
}
```

Request problems (bad JSON, unknown language, empty code, body > 1 MB, stdin > 100,000 chars) return 4xx with `{"error": ...}`. A busy server returns 503.

Other endpoints: `GET /api/health` and `GET /api/languages` (languages and limits).

## Security model

Untrusted code never runs inside the web server. Each compile request starts a fresh `python -I compile_worker.py` process with:

- a 10 s wall-clock timeout, after which the process is killed
- RLIMIT_CPU 6 s and RLIMIT_AS 512 MB
- RLIMIT_FSIZE 0, so no file writes
- RLIMIT_NPROC 0, so no fork or subprocesses
- an empty environment and a throw-away working directory
- program output capped at 256,000 characters
- at most 4 concurrent jobs
- C/C++ interpretation additionally capped at 5,000,000 loop iterations and 2,000 nested calls

The server binds to `127.0.0.1` only. The rlimits are POSIX-only: on Windows only the timeout applies. This is process-level isolation, not a container. Before exposing the app to other users, also run the worker inside a container or VM sandbox.

## Testing

```bash
cd tests
python3 -m unittest discover -v          # compiler, sandbox, API and gcc/g++ differential tests

cd e2e                                   # browser end-to-end tests (dev only)
npm install
npx playwright-core install chromium     # if no Playwright Chromium is cached
npm test
```

Set `E2E_SCREENSHOTS=/some/dir` to save screenshots. The differential tests are skipped when `gcc`/`g++` are missing.
