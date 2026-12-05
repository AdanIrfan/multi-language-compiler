// Browser end-to-end tests for Compiler Studio.
// Starts the real server (python3 main.py) on a free port and drives the UI
// in Chromium with playwright-core. Usage:  cd tests/e2e && npm install && npm test
// Env: CHROMIUM_PATH (optional browser binary), PYTHON (default python3),
//      E2E_SCREENSHOTS=dir to save screenshots.

import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const SHOTS = process.env.E2E_SCREENSHOTS;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

function freePort() {
  return new Promise((resolve) => {
    const srv = createServer();
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

async function startServer() {
  const port = await freePort();
  const proc = spawn(process.env.PYTHON || "python3", ["main.py", "--port", String(port), "--no-browser"], {
    cwd: ROOT, stdio: ["ignore", "pipe", "pipe"],
  });
  const base = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 50; i++) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.ok) return { proc, base };
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100));
  }
  proc.kill();
  throw new Error("server did not start");
}

// ── tiny test harness ───────────────────────────────────────────
const results = [];
function assert(cond, message) {
  if (!cond) throw new Error(message);
}
function assertEq(actual, expected, message) {
  if (actual !== expected) throw new Error(`${message}\n   expected: ${JSON.stringify(expected)}\n   actual:   ${JSON.stringify(actual)}`);
}

const { proc, base } = await startServer();
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});

async function newPage(viewport = { width: 1440, height: 900 }, colorScheme = "dark") {
  const ctx = await browser.newContext({ viewport, colorScheme, permissions: ["clipboard-read", "clipboard-write"] });
  const page = await ctx.newPage();
  page.problems = [];
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") page.problems.push(`console ${m.type()}: ${m.text()}`); });
  page.on("pageerror", (e) => page.problems.push(`pageerror: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 400 && !r.url().includes("/api/compile")) page.problems.push(`HTTP ${r.status()} ${r.url()}`); });
  await page.goto(base + "/");
  await page.waitForSelector('#server-status[data-state="online"]');
  return page;
}

async function test(name, fn, opts = {}) {
  const page = await newPage(opts.viewport, opts.colorScheme);
  const t0 = Date.now();
  try {
    await fn(page);
    if (!opts.allowConsoleErrors) assert(page.problems.length === 0, `browser problems:\n   ${page.problems.join("\n   ")}`);
    results.push({ name, ok: true, ms: Date.now() - t0 });
    console.log(`  PASS  ${name} (${Date.now() - t0} ms)`);
  } catch (err) {
    results.push({ name, ok: false, err });
    console.log(`  FAIL  ${name}\n        ${err.message.split("\n").join("\n        ")}`);
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `FAIL-${name.replace(/\W+/g, "_")}.png`) }).catch(() => {});
  } finally {
    if (SHOTS && opts.shot) await page.screenshot({ path: path.join(SHOTS, `${opts.shot}.png`), fullPage: !!opts.fullPage }).catch(() => {});
    await page.context().close();
  }
}

// ── helpers ─────────────────────────────────────────────────────
const editorValue = (page) => page.$eval(".ce-input", (t) => t.value);
async function setCode(page, code) {
  await page.$eval(".ce-input", (t, c) => {
    t.value = c;
    t.dispatchEvent(new Event("input", { bubbles: true }));
  }, code);
}
async function runAndWait(page, trigger = () => page.click("#run-btn")) {
  await trigger();
  await page.waitForFunction(() => {
    const chip = document.querySelector("#status-chip");
    return chip && chip.dataset.tone && chip.dataset.tone !== "running" && !document.querySelector("#run-btn").disabled;
  }, null, { timeout: 30_000 });
  return {
    tone: await page.$eval("#status-chip", (c) => c.dataset.tone),
    label: await page.$eval("#status-chip", (c) => c.textContent.trim()),
    console: await page.$eval("#console-output", (c) => c.innerText),
  };
}
const selectLanguage = (page, lang) => page.click(`.lang-option[data-language="${lang}"]`);
const selectedTab = (page) => page.$eval('[role="tab"][aria-selected="true"]', (t) => t.id);

console.log(`Compiler Studio e2e — ${base}`);

// ── tests ───────────────────────────────────────────────────────
await test("page loads with starter code, all assets, no console errors", async (page) => {
  assertEq(await page.title(), "Compiler Studio", "title");
  assert((await editorValue(page)).includes("int main()"), "C starter code shown");
  assertEq(await page.textContent("#file-name"), "main.c", "file name");
  assert((await page.$$(".ce-highlight .tok-keyword")).length > 0, "syntax highlighting applied");
  assert((await page.$$(".ce-line-number")).length >= 8, "line numbers rendered");
  assert(await page.isVisible("#console-empty"), "empty state visible");
  assert((await page.textContent("#status-limits")).includes("Sandboxed"), "limits shown");
}, { shot: "01-initial" });

for (const [lang, expected, file] of [["C", "Sum: 15", "main.c"], ["C++", "Product: 96", "main.cpp"], ["Python", "Hello, Alice!", "main.py"]]) {
  await test(`${lang}: starter program compiles and runs`, async (page) => {
    await selectLanguage(page, lang);
    assertEq(await page.textContent("#file-name"), file, "file name follows language");
    assertEq(await page.getAttribute(`.lang-option[data-language="${lang}"]`, "aria-checked"), "true", "radio checked");
    const r = await runAndWait(page);
    assertEq(r.tone, "success", `status chip (${r.label})`);
    assert(r.console.includes(expected), `stdout contains ${expected}: ${r.console}`);
    assert((await page.textContent("#run-meta")).includes("Exit code"), "exit code shown");
  }, { shot: `02-run-${lang.replace("+", "p").replace("+", "p")}` });
}

for (const [lang, ids] of [["C", ["hello", "control", "functions", "arrays", "input"]], ["C++", ["hello", "control", "functions", "arrays", "input"]], ["Python", ["hello", "control", "functions", "collections", "input"]]]) {
  await test(`${lang}: every example program runs successfully`, async (page) => {
    await selectLanguage(page, lang);
    for (const id of ids) {
      await page.selectOption("#example-select", id);
      const r = await runAndWait(page);
      assertEq(r.tone, "success", `${lang}/${id}: ${r.label}\n${r.console}`);
      assert(r.console.trim().length > 0, `${lang}/${id} produced output`);
    }
  });
}

await test("typing in the editor and running with Ctrl+Enter", async (page) => {
  await selectLanguage(page, "Python");
  await page.click("#clear-btn");
  await page.click(".ce-input");
  await page.keyboard.type('total = 0\nfor i in range(5):\ntotal += i\n');
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.type('print("total", total)');
  const code = await editorValue(page);
  assertEq(code, 'total = 0\nfor i in range(5):\n    total += i\nprint("total", total)', "auto-indent after ':' and outdent");
  const r = await runAndWait(page, () => page.keyboard.press("Control+Enter"));
  assertEq(r.tone, "success", r.label);
  assert(r.console.includes("total 10"), r.console);
});

await test("editor helpers: brace auto-indent, bracket pairing, Ctrl+/ comment", async (page) => {
  await page.click("#clear-btn");
  await page.click(".ce-input");
  await page.keyboard.type("int main() {");
  await page.keyboard.press("Enter");
  await page.keyboard.type('printf("hi");');
  let code = await editorValue(page);
  assertEq(code, 'int main() {\n    printf("hi");\n}', "braces/parens/quotes auto-closed and indented");
  await page.keyboard.press("Control+/");
  code = await editorValue(page);
  assert(code.includes('    // printf("hi");'), `line commented: ${code}`);
  await page.keyboard.press("Control+/");
  assert((await editorValue(page)).includes('    printf("hi");'), "comment toggled off");
});

await test("compile errors: problems tab, gutter markers, jump to line", async (page) => {
  await page.selectOption("#example-select", "error");
  const r = await runAndWait(page);
  assertEq(r.tone, "danger", "danger chip");
  assert(r.label.includes("Compilation failed"), r.label);
  assertEq(await selectedTab(page), "tab-problems", "problems tab auto-selected");
  assertEq(await page.textContent("#problems-badge"), "1", "badge count");
  assert((await page.textContent("#panel-problems")).includes("expected ';'"), "message shown");
  assert((await page.$$(".ce-line-number.has-error")).length >= 1, "gutter marker");
  await page.click("#panel-problems .problem");
  const line = await page.$eval("#status-cursor", (s) => s.textContent);
  assert(line.startsWith("Ln 4,"), `cursor moved to error line: ${line}`);
  await page.click("#tab-console");
  assert((await page.textContent("#console-output")).includes("was not run"), "console explains");
}, { shot: "03-compile-error" });

await test("semantic error: undeclared identifier reported with line", async (page) => {
  await setCode(page, "int main() {\n    int a = 1;\n    printf(\"%d\", b);\n    return 0;\n}\n");
  await runAndWait(page);
  const text = await page.textContent("#panel-problems");
  assert(text.includes("'b' undeclared") && text.includes("Ln 3"), text);
});

await test("runtime error is shown distinctly with partial output", async (page) => {
  await selectLanguage(page, "C++");
  await page.selectOption("#example-select", "error");
  const r = await runAndWait(page);
  assertEq(r.tone, "danger", r.label);
  assert(r.label.includes("Runtime error"), r.label);
  assert(r.console.includes("1\n2\n3"), "output before the error kept");
  assert(await page.isVisible(".console-stderr"), "stderr block styled");
  assert((await page.textContent(".console-stderr")).includes("out of bounds"), "error message");
}, { shot: "04-runtime-error" });

await test("Python traceback for runtime errors", async (page) => {
  await selectLanguage(page, "Python");
  await page.selectOption("#example-select", "error");
  const r = await runAndWait(page);
  assert(r.console.includes("ZeroDivisionError") && r.console.includes("line 2"), r.console);
});

await test("program input (stdin) panel feeds scanf", async (page) => {
  await setCode(page, '#include <stdio.h>\nint main() {\n    int a, b;\n    scanf("%d %d", &a, &b);\n    printf("%d\\n", a * b);\n    return 0;\n}\n');
  await page.click("#stdin-toggle");
  assertEq(await page.getAttribute("#stdin-toggle", "aria-expanded"), "true", "expanded");
  await page.fill("#stdin-input", "6 7");
  assertEq(await page.textContent("#stdin-count"), "1 line", "count badge");
  const r = await runAndWait(page);
  assert(r.console.startsWith("42"), r.console);
}, { shot: "05-stdin" });

await test("switching languages keeps each language's code", async (page) => {
  await setCode(page, 'int main() { printf("mine"); return 0; }');
  await selectLanguage(page, "Python");
  assert((await editorValue(page)).includes("def greet"), "python starter");
  await setCode(page, 'print("py mine")');
  await selectLanguage(page, "C");
  assertEq(await editorValue(page), 'int main() { printf("mine"); return 0; }', "C code restored");
  assert(await page.isVisible("#modified-badge"), "edited badge");
  await page.reload();
  await page.waitForSelector('#server-status[data-state="online"]');
  assertEq(await editorValue(page), 'int main() { printf("mine"); return 0; }', "persisted across reload");
  await selectLanguage(page, "Python");
  assertEq(await editorValue(page), 'print("py mine")', "python code persisted");
});

await test("clear, undo and reset", async (page) => {
  const original = await editorValue(page);
  await page.click("#clear-btn");
  assertEq(await editorValue(page), "", "cleared");
  await page.click(".toast button");
  assertEq(await editorValue(page), original, "undo restores");
  await setCode(page, "garbage");
  await page.click("#reset-btn");
  assertEq(await editorValue(page), original, "reset to starter");
  assert(await page.isHidden("#modified-badge"), "badge hidden for template");
});

await test("empty code is not submitted", async (page) => {
  let requests = 0;
  page.on("request", (r) => { if (r.url().includes("/api/compile")) requests++; });
  await page.click("#clear-btn");
  await page.click("#run-btn");
  await page.waitForSelector(".toast");
  assert((await page.textContent("#toast-region")).includes("Write some code"), "toast");
  assertEq(requests, 0, "no request sent");
});

await test("compiler stage tabs: tokens, tree, TAC, table, log", async (page) => {
  await runAndWait(page);
  await page.click("#tab-tokens");
  const rows = await page.$$("#panel-tokens tbody tr");
  assert(rows.length > 10, `token rows ${rows.length}`);
  await page.fill("#panel-tokens input", "KEYWORD");
  const filtered = await page.$$eval("#panel-tokens tbody .token-type", (els) => els.map((e) => e.textContent));
  assert(filtered.length > 0 && filtered.every((t) => t === "KEYWORD"), "filter works");
  await page.click("#tab-tree");
  assert((await page.textContent("#panel-tree")).includes("FuncDef"), "tree has FuncDef");
  await page.click('#panel-tree [data-tree="close"]');
  assertEq(await page.$$eval("#panel-tree details[open]", (d) => d.length), 0, "collapse all");
  await page.click('#panel-tree [data-tree="open"]');
  assert(await page.$$eval("#panel-tree details", (d) => d.every((x) => x.open)), "expand all");
  await page.click("#tab-tac");
  assert((await page.textContent("#panel-tac")).includes("FUNC_BEGIN main"), "TAC");
  await page.click("#tab-table");
  assert((await page.$$("#panel-table tbody tr")).length > 5, "parse table rows");
  await page.click("#tab-log");
  assert((await page.textContent("#panel-log")).includes("[1/5] LEXICAL ANALYSIS"), "full log");
  await page.click("#tab-console");
  await page.keyboard.press("ArrowRight");
  assertEq(await selectedTab(page), "tab-problems", "arrow keys move between tabs");
}, { shot: "06-stages" });

await test("copy and clear output", async (page) => {
  await runAndWait(page);
  await page.click("#copy-output-btn");
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  assert(clip.includes("Sum: 15"), `clipboard: ${clip}`);
  await page.click("#clear-output-btn");
  assert(await page.isVisible("#console-empty"), "empty state back");
  assert(await page.isHidden("#run-summary"), "summary hidden");
  assert(await page.isDisabled("#clear-output-btn"), "clear disabled when empty");
});

await test("run button is disabled during execution (no double submit)", async (page) => {
  await selectLanguage(page, "Python");
  await setCode(page, "import time\ntime.sleep(1.2)\nprint('done')");
  let requests = 0;
  page.on("request", (r) => { if (r.url().includes("/api/compile")) requests++; });
  await page.click("#run-btn");
  await page.waitForTimeout(150);
  assert(await page.isDisabled("#run-btn"), "disabled while running");
  assertEq(await page.textContent("#run-btn .run-label"), "Running…", "label");
  assert(await page.isDisabled('.lang-option[data-language="C"]'), "language locked while running");
  await page.keyboard.press("Control+Enter");
  await page.waitForFunction(() => !document.querySelector("#run-btn").disabled, null, { timeout: 20000 });
  assertEq(requests, 1, "only one request");
  assert((await page.textContent("#console-output")).includes("done"), "result shown");
});

await test("infinite loop ends with a time limit status", async (page) => {
  await selectLanguage(page, "Python");
  await setCode(page, "while True:\n    pass\n");
  const r = await runAndWait(page);
  assertEq(r.tone, "warning", r.label);
  assert(r.label.includes("Time limit"), r.label);
  assert(r.console.toLowerCase().includes("limit"), r.console);
  await page.click("#tab-tokens");
  assert((await page.$$("#panel-tokens tbody tr")).length > 0, "stages still available after timeout");
});

await test("server unreachable shows a helpful error", async (page) => {
  await page.route("**/api/compile", (route) => route.abort("connectionrefused"));
  const r = await runAndWait(page);
  assertEq(r.tone, "danger", r.label);
  assert(r.label.includes("unreachable"), r.label);
  assert(r.console.includes("python3 main.py"), r.console);
  assertEq(await page.getAttribute("#server-status", "data-state"), "offline", "status pill");
}, { allowConsoleErrors: true });

await test("theme toggle switches and persists", async (page) => {
  assertEq(await page.getAttribute("html", "data-theme"), "dark", "starts dark");
  await page.click("#theme-btn");
  assertEq(await page.getAttribute("html", "data-theme"), "light", "light");
  assertEq(await page.getAttribute("#theme-btn", "aria-label"), "Switch to dark theme", "label");
  await page.reload();
  assertEq(await page.getAttribute("html", "data-theme"), "light", "persisted");
}, { shot: "07-light" });

await test("reference dialog opens and closes with Escape", async (page) => {
  await page.click("#help-btn");
  assert(await page.isVisible("#help-dialog"), "dialog open");
  assert((await page.textContent("#help-limits")).includes("MB memory"), "limits from API");
  await page.keyboard.press("Escape");
  assert(await page.isHidden("#help-dialog"), "dialog closed");
}, { shot: "08-help" });

await test("splitter resizes panes with mouse and keyboard", async (page) => {
  const before = (await page.$(".editor-pane").then((e) => e.boundingBox())).width;
  const box = await (await page.$("#splitter")).boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x - 300, box.y + box.height / 2, { steps: 5 });
  await page.mouse.up();
  const after = (await page.$(".editor-pane").then((e) => e.boundingBox())).width;
  assert(after < before - 200, `editor narrower: ${before} -> ${after}`);
  await page.focus("#splitter");
  const v1 = Number(await page.getAttribute("#splitter", "aria-valuenow"));
  await page.keyboard.press("ArrowRight");
  assertEq(Number(await page.getAttribute("#splitter", "aria-valuenow")), v1 + 2, "keyboard resize");
});

for (const [name, viewport] of [["tablet", { width: 820, height: 1180 }], ["mobile", { width: 390, height: 844 }], ["small-mobile", { width: 320, height: 640 }]]) {
  await test(`responsive ${name}: no horizontal overflow, run works`, async (page) => {
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert(overflow <= 0, `page overflows horizontally by ${overflow}px`);
    assert(await page.isHidden("#splitter"), "splitter hidden when stacked");
    const r = await runAndWait(page);
    assertEq(r.tone, "success", r.label);
    for (const sel of ["#run-btn", "#theme-btn", "#help-btn", ".lang-option[data-language=Python]", "#example-select"]) {
      const b = await (await page.$(sel)).boundingBox();
      assert(b && b.x >= 0 && b.x + b.width <= viewport.width + 1, `${sel} within viewport`);
    }
  }, { viewport, shot: `09-${name}`, fullPage: true });
}

await test("keyboard: language radio group arrows and skip link", async (page) => {
  await page.focus('.lang-option[data-language="C"]');
  await page.keyboard.press("ArrowRight");
  assertEq(await page.getAttribute('.lang-option[data-language="C++"]', "aria-checked"), "true", "arrow selects next language");
  await page.keyboard.press("End");
  assertEq(await page.getAttribute('.lang-option[data-language="Python"]', "aria-checked"), "true", "End selects last");
  const unlabeled = await page.$$eval("button", (bs) => bs.filter((b) => !b.offsetParent ? false : !(b.getAttribute("aria-label") || b.textContent.trim())).length);
  assertEq(unlabeled, 0, "all visible buttons have accessible names");
});

await browser.close();
proc.kill();

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length} passed, ${failed.length} failed`);
process.exit(failed.length ? 1 : 0);
