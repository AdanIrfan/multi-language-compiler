import { CodeEditor, escapeHtml } from "./editor.js";
import { EXAMPLES, LANGUAGES } from "./examples.js";

// ─────────────────────────────────────────────────────────────
// Configuration & persistence
// ─────────────────────────────────────────────────────────────
const LIVE_PREVIEW_PORTS = ["3000", "5500"];
const API_ORIGIN = LIVE_PREVIEW_PORTS.includes(window.location.port) ? "http://127.0.0.1:8000" : window.location.origin;
const REQUEST_TIMEOUT_MS = 45_000;
const MAX_TOKEN_ROWS = 3000;
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

const store = {
  get(key, fallback = null) {
    try {
      const v = localStorage.getItem(`cs.${key}`);
      return v === null ? fallback : v;
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`cs.${key}`, value);
      return true;
    } catch {
      return false;
    }
  },
};

const $ = (sel) => document.querySelector(sel);
const el = {
  runBtn: $("#run-btn"),
  runLabel: $("#run-btn .run-label"),
  runKbd: $("#run-kbd"),
  emptyRun: $("#empty-run-btn"),
  langButtons: [...document.querySelectorAll(".lang-option")],
  exampleSelect: $("#example-select"),
  fileName: $("#file-name"),
  modified: $("#modified-badge"),
  copyCode: $("#copy-code-btn"),
  reset: $("#reset-btn"),
  clear: $("#clear-btn"),
  stdinPanel: $("#stdin-panel"),
  stdinToggle: $("#stdin-toggle"),
  stdinBody: $("#stdin-body"),
  stdinInput: $("#stdin-input"),
  stdinCount: $("#stdin-count"),
  tabs: [...document.querySelectorAll('[role="tab"]')],
  problemsBadge: $("#problems-badge"),
  runSummary: $("#run-summary"),
  statusChip: $("#status-chip"),
  runMeta: $("#run-meta"),
  progress: $("#progress"),
  consoleEmpty: $("#console-empty"),
  consoleOut: $("#console-output"),
  panels: {
    problems: $("#panel-problems"),
    tokens: $("#panel-tokens"),
    tree: $("#panel-tree"),
    tac: $("#panel-tac"),
    table: $("#panel-table"),
    log: $("#panel-log"),
  },
  copyOutput: $("#copy-output-btn"),
  clearOutput: $("#clear-output-btn"),
  serverStatus: $("#server-status"),
  themeBtn: $("#theme-btn"),
  helpBtn: $("#help-btn"),
  helpDialog: $("#help-dialog"),
  helpClose: $("#help-close"),
  helpLimits: $("#help-limits"),
  statusLanguage: $("#status-language"),
  statusCursor: $("#status-cursor"),
  statusSize: $("#status-size"),
  statusSaved: $("#status-saved"),
  statusLimits: $("#status-limits"),
  splitter: $("#splitter"),
  workspace: $("#workspace"),
  toasts: $("#toast-region"),
};

const state = {
  language: LANGUAGES[store.get("language")] ? store.get("language") : "C",
  running: false,
  result: null,
  lastRunLanguage: null,
};

// ─────────────────────────────────────────────────────────────
// Editor
// ─────────────────────────────────────────────────────────────
const editor = new CodeEditor($("#editor"), {
  onChange: (text) => {
    saveCode(text);
    updateFileState();
  },
  onCursor: ({ line, col, selection }) => {
    el.statusCursor.textContent = `Ln ${line}, Col ${col}${selection ? ` (${selection} selected)` : ""}`;
  },
  onRun: () => run(),
});

function starter(language) {
  return EXAMPLES[language][0];
}

function savedCode(language) {
  return store.get(`code.${language}`);
}

let saveTimer = null;
function saveCode(text) {
  window.clearTimeout(saveTimer);
  el.statusSaved.textContent = "Saving…";
  saveTimer = window.setTimeout(() => {
    const ok = store.set(`code.${state.language}`, text);
    el.statusSaved.textContent = ok ? "Saved locally" : "Not saved (storage unavailable)";
  }, 250);
}

function flushSave() {
  window.clearTimeout(saveTimer);
  store.set(`code.${state.language}`, editor.value);
  store.set(`stdin.${state.language}`, el.stdinInput.value);
  el.statusSaved.textContent = "Saved locally";
}

function updateFileState() {
  const text = editor.value;
  const isTemplate = EXAMPLES[state.language].some((ex) => ex.code === text);
  el.modified.hidden = isTemplate || !text;
  const lines = text ? text.split("\n").length : 0;
  el.statusSize.textContent = `${lines} ${lines === 1 ? "line" : "lines"} · ${text.length} chars`;
  const match = EXAMPLES[state.language].find((ex) => ex.code === text);
  el.exampleSelect.value = match ? match.id : "";
}

// ─────────────────────────────────────────────────────────────
// Language switching (keeps each language's code)
// ─────────────────────────────────────────────────────────────
function setLanguage(language, { focus = false } = {}) {
  if (!LANGUAGES[language]) return;
  if (state.language !== language) flushSave();
  state.language = language;
  store.set("language", language);
  const meta = LANGUAGES[language];
  document.documentElement.setAttribute("data-language", language);

  el.langButtons.forEach((btn) => {
    const selected = btn.dataset.language === language;
    btn.setAttribute("aria-checked", String(selected));
    btn.tabIndex = selected ? 0 : -1;
  });
  el.fileName.textContent = meta.file;
  el.statusLanguage.textContent = language === "Python" ? "Python 3" : language;

  el.exampleSelect.replaceChildren(
    new Option("Examples…", "", true, false),
    ...EXAMPLES[language].map((ex) => new Option(ex.title, ex.id)),
  );
  el.exampleSelect.options[0].disabled = true;

  editor.setLanguage(meta.highlighter, meta.comment);
  editor.value = savedCode(language) ?? starter(language).code;
  el.stdinInput.value = store.get(`stdin.${language}`) ?? (starter(language).stdin || "");
  updateStdinCount();
  updateFileState();
  if (state.result && state.lastRunLanguage === language) {
    editor.setErrors(state.result.diagnostics);
  }
  if (focus) editor.focus();
}

el.langButtons.forEach((btn, index) => {
  btn.addEventListener("click", () => setLanguage(btn.dataset.language, { focus: false }));
  btn.addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const count = el.langButtons.length;
    let next = index;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (index + 1) % count;
    if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (index - 1 + count) % count;
    if (e.key === "Home") next = 0;
    if (e.key === "End") next = count - 1;
    setLanguage(el.langButtons[next].dataset.language);
    el.langButtons[next].focus();
  });
});

// ─────────────────────────────────────────────────────────────
// Editor actions with undo toasts
// ─────────────────────────────────────────────────────────────
function replaceCode(text, message, stdin) {
  const previous = editor.value;
  const previousStdin = el.stdinInput.value;
  editor.value = text;
  if (stdin !== undefined) {
    el.stdinInput.value = stdin;
    updateStdinCount();
    if (stdin) setStdinOpen(true);
  }
  flushSave();
  updateFileState();
  editor.setErrors([]);
  if (previous && previous !== text) {
    toast(message, {
      action: "Undo",
      onAction: () => {
        editor.value = previous;
        el.stdinInput.value = previousStdin;
        updateStdinCount();
        flushSave();
        updateFileState();
      },
    });
  }
}

el.exampleSelect.addEventListener("change", () => {
  const example = EXAMPLES[state.language].find((ex) => ex.id === el.exampleSelect.value);
  if (example) replaceCode(example.code, `Loaded “${example.title}”`, example.stdin || "");
  editor.focus();
});
el.reset.addEventListener("click", () => {
  const ex = starter(state.language);
  replaceCode(ex.code, "Editor reset to the starter template", ex.stdin || "");
});
el.clear.addEventListener("click", () => {
  replaceCode("", "Editor cleared");
  editor.focus();
});
el.copyCode.addEventListener("click", () => copyText(editor.value, "Code copied to clipboard"));

// ─────────────────────────────────────────────────────────────
// stdin panel
// ─────────────────────────────────────────────────────────────
function setStdinOpen(open) {
  el.stdinPanel.dataset.open = String(open);
  el.stdinToggle.setAttribute("aria-expanded", String(open));
  el.stdinBody.hidden = !open;
  store.set("stdinOpen", open ? "1" : "0");
}
function updateStdinCount() {
  const text = el.stdinInput.value;
  const lines = text ? text.replace(/\n$/, "").split("\n").length : 0;
  el.stdinCount.textContent = lines ? `${lines} ${lines === 1 ? "line" : "lines"}` : "";
}
el.stdinToggle.addEventListener("click", () => {
  const open = el.stdinPanel.dataset.open !== "true";
  setStdinOpen(open);
  if (open) el.stdinInput.focus();
});
el.stdinInput.addEventListener("input", () => {
  updateStdinCount();
  store.set(`stdin.${state.language}`, el.stdinInput.value);
});
el.stdinInput.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
    e.preventDefault();
    run();
  }
});

// ─────────────────────────────────────────────────────────────
// Tabs
// ─────────────────────────────────────────────────────────────
function selectTab(tab, { focus = false } = {}) {
  el.tabs.forEach((t) => {
    const selected = t === tab;
    t.setAttribute("aria-selected", String(selected));
    t.tabIndex = selected ? 0 : -1;
    document.getElementById(t.getAttribute("aria-controls")).hidden = !selected;
  });
  if (focus) tab.focus();
  tab.scrollIntoView({ block: "nearest", inline: "nearest" });
}
el.tabs.forEach((tab, index) => {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (e) => {
    const keys = { ArrowRight: 1, ArrowLeft: -1 };
    if (keys[e.key]) {
      e.preventDefault();
      selectTab(el.tabs[(index + keys[e.key] + el.tabs.length) % el.tabs.length], { focus: true });
    } else if (e.key === "Home" || e.key === "End") {
      e.preventDefault();
      selectTab(el.tabs[e.key === "Home" ? 0 : el.tabs.length - 1], { focus: true });
    }
  });
});
const tabById = (id) => document.getElementById(`tab-${id}`);

// ─────────────────────────────────────────────────────────────
// Running code
// ─────────────────────────────────────────────────────────────
const STATUS = {
  success: { label: "Success", tone: "success", icon: "i-check" },
  compile_error: { label: "Compilation failed", tone: "danger", icon: "i-x-circle" },
  runtime_error: { label: "Runtime error", tone: "danger", icon: "i-alert" },
  timeout: { label: "Time limit exceeded", tone: "warning", icon: "i-clock" },
  limit_exceeded: { label: "Resource limit exceeded", tone: "warning", icon: "i-alert" },
  internal_error: { label: "Internal error", tone: "danger", icon: "i-alert" },
  request_error: { label: "Request rejected", tone: "danger", icon: "i-alert" },
  connection_error: { label: "Server unreachable", tone: "danger", icon: "i-alert" },
  busy: { label: "Server busy", tone: "warning", icon: "i-clock" },
};

function icon(id) {
  return `<svg class="icon" aria-hidden="true"><use href="#${id}"/></svg>`;
}

function setRunning(running) {
  state.running = running;
  el.runBtn.disabled = running;
  el.emptyRun.disabled = running;
  el.runBtn.classList.toggle("is-running", running);
  el.runBtn.setAttribute("aria-busy", String(running));
  el.runLabel.textContent = running ? "Running…" : "Run";
  el.progress.hidden = !running;
  el.langButtons.forEach((b) => { b.disabled = running; });
}

async function run() {
  if (state.running) return;
  const code = editor.value;
  if (!code.trim()) {
    toast("Write some code before running");
    editor.focus();
    return;
  }
  flushSave();
  setRunning(true);
  const language = state.language;
  showChip({ label: `Compiling ${language}…`, tone: "running", spinner: true }, "");

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const started = performance.now();
  let result;
  try {
    const response = await fetch(`${API_ORIGIN}/api/compile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language, code, stdin: el.stdinInput.value }),
      signal: controller.signal,
    });
    const isJson = (response.headers.get("content-type") || "").includes("application/json");
    const data = isJson ? await response.json() : null;
    if (!data) {
      result = clientError("connection_error", `The server answered HTTP ${response.status} without a compiler response. Start the app with: python3 main.py`);
    } else if (!response.ok && !data.status) {
      result = clientError(response.status === 503 ? "busy" : "request_error", data.error || `HTTP ${response.status}`);
    } else if (!response.ok && data.status && !data.stages) {
      result = clientError(data.status === "busy" ? "busy" : "internal_error", data.error || `HTTP ${response.status}`);
    } else {
      result = data;
    }
    setServerStatus("online");
  } catch (error) {
    const aborted = error.name === "AbortError";
    result = clientError("connection_error", aborted
      ? `No response after ${REQUEST_TIMEOUT_MS / 1000} seconds.`
      : `Could not reach the Compiler Studio server at ${API_ORIGIN}.\nStart it from the project folder with:\n\n    python3 main.py\n\nthen open http://127.0.0.1:8000`);
    if (!aborted) setServerStatus("offline");
  } finally {
    window.clearTimeout(timer);
  }
  result.roundTripMs = performance.now() - started;
  state.result = result;
  state.lastRunLanguage = language;
  setRunning(false);
  renderResult(result, language);
}

function clientError(status, message) {
  return { status, success: false, stdout: "", stderr: message, diagnostics: [], stages: null, output: "", clientSide: true };
}

// ─────────────────────────────────────────────────────────────
// Rendering results
// ─────────────────────────────────────────────────────────────
function showChip({ label, tone, icon: iconId, spinner }, metaHtml) {
  el.runSummary.hidden = false;
  el.statusChip.dataset.tone = tone;
  el.statusChip.innerHTML = (spinner ? '<span class="spinner" aria-hidden="true"></span>' : icon(iconId)) + escapeHtml(label);
  el.runMeta.innerHTML = metaHtml;
}

function fmtMs(ms) {
  if (ms === null || ms === undefined) return "–";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.max(ms, 0.1).toFixed(ms < 10 ? 1 : 0)} ms`;
}

function renderResult(result, language) {
  const meta = STATUS[result.status] || STATUS.internal_error;
  const parts = [`<span>${escapeHtml(language)}</span>`];
  if (result.exit_code !== null && result.exit_code !== undefined) parts.push(`<span>Exit code <b>${result.exit_code}</b></span>`);
  if (result.time_ms) {
    if (result.time_ms.compile !== null) parts.push(`<span>Compile <b>${fmtMs(result.time_ms.compile)}</b></span>`);
    if (result.time_ms.execute !== null && result.status !== "compile_error") parts.push(`<span>Run <b>${fmtMs(result.time_ms.execute)}</b></span>`);
    parts.push(`<span>Total <b>${fmtMs(result.time_ms.total)}</b></span>`);
  }
  showChip(meta, parts.join(""));

  renderConsole(result, meta);
  const diagnostics = result.diagnostics || [];
  renderProblems(diagnostics);
  editor.setErrors(diagnostics.filter((d) => d.severity === "error"));
  renderTokens(result.stages);
  renderTree(result.stages);
  renderTac(result.stages);
  renderParseTable(result.stages);
  renderLog(result.output);
  el.copyOutput.disabled = false;
  el.clearOutput.disabled = false;

  if (result.status === "compile_error" && diagnostics.length) selectTab(tabById("problems"));
  else selectTab(tabById("console"));
}

function renderConsole(result, meta) {
  el.consoleEmpty.hidden = true;
  el.consoleOut.hidden = false;
  el.consoleOut.replaceChildren();
  const block = (cls, text) => {
    const div = document.createElement("div");
    div.className = `console-block ${cls}`;
    div.textContent = text;
    el.consoleOut.append(div);
    return div;
  };
  if (result.stdout) block("console-stdout", result.stdout);
  if (result.status === "compile_error") {
    const errors = (result.diagnostics || []).filter((d) => d.severity === "error");
    const lines = errors.map((d) => `${d.line ? `Line ${d.line}: ` : ""}${d.message}`);
    block("console-stderr", `${errors.length} compilation error${errors.length === 1 ? "" : "s"} — the program was not run.\n\n${lines.join("\n")}`);
  } else if (result.stderr) {
    const b = block("console-stderr", result.stderr);
    if (meta.tone === "warning") b.classList.add("is-warning");
  }
  if (!result.stdout && !result.stderr && result.status === "success") {
    block("console-note", "The program finished without printing anything.");
  }
  if (result.status === "success" || result.exit_code !== null && result.exit_code !== undefined) {
    if (!result.clientSide && result.exit_code !== null && result.exit_code !== undefined) {
      block("console-exit", `Process exited with code ${result.exit_code}`);
    }
  }
}

function renderProblems(diagnostics) {
  const panel = el.panels.problems;
  const errors = diagnostics.filter((d) => d.severity === "error");
  el.problemsBadge.hidden = diagnostics.length === 0;
  el.problemsBadge.textContent = String(diagnostics.length);
  el.problemsBadge.classList.toggle("is-warning", errors.length === 0 && diagnostics.length > 0);
  if (!diagnostics.length) {
    panel.innerHTML = emptyHtml("No problems", "The lexer, parser and semantic checks found no errors.");
    return;
  }
  const list = document.createElement("ul");
  list.className = "problem-list";
  for (const d of diagnostics) {
    const li = document.createElement("li");
    const btn = document.createElement(d.line ? "button" : "div");
    btn.className = `problem${d.severity === "warning" ? " is-warning" : ""}`;
    if (d.line) {
      btn.type = "button";
      btn.title = `Go to line ${d.line}`;
      btn.addEventListener("click", () => editor.goToLine(d.line));
    }
    btn.innerHTML = `${icon(d.severity === "warning" ? "i-alert" : "i-x-circle")}
      <span><span class="problem-message">${escapeHtml(d.message)}</span>
      <span class="problem-stage">${escapeHtml(d.stage)} ${escapeHtml(d.severity)}</span></span>
      <span class="problem-line">${d.line ? `Ln ${d.line}` : ""}</span>`;
    li.append(btn);
    list.append(li);
  }
  panel.replaceChildren(list);
}

function emptyHtml(title, text) {
  return `<div class="empty-state compact"><h2>${escapeHtml(title)}</h2><p>${escapeHtml(text)}</p></div>`;
}

function noStages(panel) {
  panel.innerHTML = emptyHtml("Nothing to show", "Run a program to see this compiler stage.");
}

function renderTokens(stages) {
  const panel = el.panels.tokens;
  if (!stages || !stages.tokens) return noStages(panel);
  const tokens = stages.tokens;
  panel.innerHTML = `
    <div class="view-toolbar"><span><b>${tokens.length}</b> tokens</span>
      <input type="search" placeholder="Filter by type or value" aria-label="Filter tokens"></div>
    <table class="data-table"><thead><tr><th class="num">#</th><th>Type</th><th>Value</th><th class="num">Line</th></tr></thead><tbody></tbody></table>`;
  const tbody = panel.querySelector("tbody");
  const filter = panel.querySelector("input");
  const draw = () => {
    const q = filter.value.trim().toLowerCase();
    const rows = [];
    let shown = 0;
    tokens.forEach((t, i) => {
      if (q && !t.type.toLowerCase().includes(q) && !t.value.toLowerCase().includes(q)) return;
      if (shown++ >= MAX_TOKEN_ROWS) return;
      rows.push(`<tr><td class="num">${i + 1}</td><td><span class="token-type" data-kind="${escapeHtml(t.type)}">${escapeHtml(t.type)}</span></td>`
        + `<td class="token-value">${escapeHtml(JSON.stringify(t.value).slice(1, -1))}</td><td class="num">${t.line}</td></tr>`);
    });
    tbody.innerHTML = rows.join("") || `<tr><td colspan="4" class="table-note">No tokens match “${escapeHtml(q)}”.</td></tr>`;
    if (shown > MAX_TOKEN_ROWS) tbody.insertAdjacentHTML("beforeend", `<tr><td colspan="4" class="table-note">Showing the first ${MAX_TOKEN_ROWS} of ${shown} tokens.</td></tr>`);
  };
  filter.addEventListener("input", draw);
  draw();
}

function countNodes(node) {
  return 1 + node.children.reduce((sum, c) => sum + countNodes(c), 0);
}

function treeHtml(node, depth) {
  const label = `<span class="node-type">${escapeHtml(node.type)}</span>${node.value !== null && node.value !== undefined
    ? `<span class="node-value">${escapeHtml(JSON.stringify(node.value).slice(1, -1))}</span>` : ""}`;
  if (!node.children.length) return `<li><div class="leaf">${label}</div></li>`;
  return `<li><details${depth < 3 ? " open" : ""}><summary>${label}<span class="node-count">${node.children.length}</span></summary>`
    + `<ul>${node.children.map((c) => treeHtml(c, depth + 1)).join("")}</ul></details></li>`;
}

function renderTree(stages) {
  const panel = el.panels.tree;
  if (!stages || !stages.parse_tree) return noStages(panel);
  panel.innerHTML = `
    <div class="view-toolbar"><span><b>${countNodes(stages.parse_tree)}</b> nodes</span>
      <span class="view-actions">
        <button type="button" data-tree="open">${icon("i-expand")}Expand all</button>
        <button type="button" data-tree="close">${icon("i-collapse")}Collapse all</button>
      </span></div>
    <div class="tree" role="tree" aria-label="Parse tree"><ul>${treeHtml(stages.parse_tree, 0)}</ul></div>`;
  panel.querySelectorAll("[data-tree]").forEach((btn) => btn.addEventListener("click", () => {
    const open = btn.dataset.tree === "open";
    panel.querySelectorAll("details").forEach((d) => { d.open = open; });
  }));
}

function highlightTac(line) {
  const escaped = escapeHtml(line);
  if (/^L\d+:$/.test(line)) return `<span class="tac-label">${escaped}</span>`;
  return escaped
    .replace(/\b(FUNC_BEGIN|FUNC_END|IF NOT|IF|GOTO|RETURN|CALL|PRINT|READ|LEN|ALLOC_ARRAY|ALLOC|CLASS_BEGIN|CLASS_END|NAMESPACE_BEGIN|NAMESPACE_END)\b/g, '<span class="tac-op">$1</span>')
    .replace(/\b(L\d+)\b/g, '<span class="tac-label">$1</span>')
    .replace(/\b(t\d+)\b/g, '<span class="tac-temp">$1</span>');
}

function renderTac(stages) {
  const panel = el.panels.tac;
  if (!stages || !stages.tac) return noStages(panel);
  if (!stages.tac.length) {
    panel.innerHTML = emptyHtml("No instructions", "This program produced no three-address code.");
    return;
  }
  panel.innerHTML = `<div class="view-toolbar"><span><b>${stages.tac.length}</b> instructions</span></div>`
    + `<pre class="code-view">${stages.tac.map((line, i) =>
      `<div class="code-line"><span class="ln">${i + 1}</span><span class="lc">${highlightTac(line)}</span></div>`).join("")}</pre>`;
}

function renderParseTable(stages) {
  const panel = el.panels.table;
  const table = stages && stages.parse_table;
  if (!table || !Object.keys(table).length) return noStages(panel);
  const terminals = [...new Set(Object.values(table).flatMap((row) => Object.keys(row)))].sort();
  const head = `<tr><th scope="col">Non-terminal</th>${terminals.map((t) => `<th scope="col">${escapeHtml(t)}</th>`).join("")}</tr>`;
  const body = Object.entries(table).map(([nt, row]) =>
    `<tr><th scope="row">${escapeHtml(nt)}</th>${terminals.map((t) => `<td>${escapeHtml(row[t] || "")}</td>`).join("")}</tr>`).join("");
  panel.innerHTML = `<div class="parse-table-wrap"><table class="parse-table"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
}

function renderLog(output) {
  const panel = el.panels.log;
  if (!output) {
    panel.innerHTML = emptyHtml("No log yet", "The complete compiler log appears here after a run.");
    return;
  }
  const pre = document.createElement("pre");
  pre.className = "log-view";
  pre.textContent = output.replace(/^\n+/, "");
  panel.replaceChildren(pre);
}

function clearOutput() {
  state.result = null;
  el.runSummary.hidden = true;
  el.consoleOut.hidden = true;
  el.consoleOut.replaceChildren();
  el.consoleEmpty.hidden = false;
  el.problemsBadge.hidden = true;
  Object.values(el.panels).forEach((p) => noStages(p));
  editor.setErrors([]);
  el.copyOutput.disabled = true;
  el.clearOutput.disabled = true;
  selectTab(tabById("console"));
}

el.clearOutput.addEventListener("click", clearOutput);
el.copyOutput.addEventListener("click", () => {
  const r = state.result;
  if (!r) return;
  const current = el.tabs.find((t) => t.getAttribute("aria-selected") === "true").id;
  let text;
  if (current === "tab-log") text = r.output;
  else if (current === "tab-tac" && r.stages) text = r.stages.tac.join("\n");
  else if (current === "tab-problems") text = (r.diagnostics || []).map((d) => `${d.line ? `Line ${d.line}: ` : ""}${d.message}`).join("\n");
  else text = [r.stdout, r.stderr].filter(Boolean).join("\n");
  copyText(text || "", "Output copied to clipboard");
});

el.runBtn.addEventListener("click", run);
el.emptyRun.addEventListener("click", run);

// ─────────────────────────────────────────────────────────────
// Clipboard, toasts
// ─────────────────────────────────────────────────────────────
async function copyText(text, message) {
  try {
    await navigator.clipboard.writeText(text);
    toast(message);
  } catch {
    toast("Clipboard access is not available in this browser");
  }
}

function toast(message, { action, onAction, timeout = 4000 } = {}) {
  const node = document.createElement("div");
  node.className = "toast";
  node.setAttribute("role", "status");
  const span = document.createElement("span");
  span.textContent = message;
  node.append(span);
  const dismiss = () => {
    node.classList.add("is-leaving");
    window.setTimeout(() => node.remove(), 200);
  };
  if (action) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = action;
    btn.addEventListener("click", () => {
      onAction();
      dismiss();
    });
    node.append(btn);
  }
  while (el.toasts.children.length >= 3) el.toasts.firstChild.remove();
  el.toasts.append(node);
  window.setTimeout(dismiss, action ? timeout + 2000 : timeout);
}

// ─────────────────────────────────────────────────────────────
// Theme, help dialog, server status, splitter
// ─────────────────────────────────────────────────────────────
function applyThemeLabel() {
  const theme = document.documentElement.getAttribute("data-theme");
  el.themeBtn.setAttribute("aria-label", theme === "dark" ? "Switch to light theme" : "Switch to dark theme");
}
el.themeBtn.addEventListener("click", () => {
  const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  store.set("theme", next);
  applyThemeLabel();
});

el.helpBtn.addEventListener("click", () => el.helpDialog.showModal());
el.helpClose.addEventListener("click", () => el.helpDialog.close());
el.helpDialog.addEventListener("click", (e) => {
  if (e.target === el.helpDialog) el.helpDialog.close();   // click on backdrop
});

function setServerStatus(stateName, label) {
  el.serverStatus.dataset.state = stateName;
  el.serverStatus.querySelector(".status-label").textContent = label || {
    online: "Compiler online", offline: "Server offline", connecting: "Connecting…",
  }[stateName];
  el.serverStatus.title = el.serverStatus.querySelector(".status-label").textContent;
}

async function checkServer() {
  try {
    const response = await fetch(`${API_ORIGIN}/api/languages`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    setServerStatus("online");
    const l = data.limits;
    const text = `Limits per run: ${l.wall_seconds} s wall time, ${l.cpu_seconds} s CPU, ${l.memory_mb} MB memory, `
      + `no file writes or subprocesses; source up to ${Math.round(l.max_request_bytes / 1000)} KB.`;
    el.helpLimits.textContent = text;
    el.statusLimits.title = text;
    el.statusLimits.querySelector("span").textContent = `Sandboxed · ${l.wall_seconds} s · ${l.memory_mb} MB`;
  } catch {
    setServerStatus("offline");
  }
}

function setSplit(percent) {
  const value = Math.min(75, Math.max(25, percent));
  el.workspace.style.setProperty("--split", `${value}%`);
  el.splitter.setAttribute("aria-valuenow", String(Math.round(value)));
  return value;
}
setSplit(Number(store.get("split", "52")) || 52);
el.splitter.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  el.splitter.setPointerCapture(e.pointerId);
  el.splitter.classList.add("is-dragging");
  document.body.classList.add("is-resizing");
  const rect = el.workspace.getBoundingClientRect();
  const move = (ev) => setSplit(((ev.clientX - rect.left) / rect.width) * 100);
  const up = (ev) => {
    el.splitter.releasePointerCapture(ev.pointerId);
    el.splitter.classList.remove("is-dragging");
    document.body.classList.remove("is-resizing");
    el.splitter.removeEventListener("pointermove", move);
    el.splitter.removeEventListener("pointerup", up);
    store.set("split", el.splitter.getAttribute("aria-valuenow"));
  };
  el.splitter.addEventListener("pointermove", move);
  el.splitter.addEventListener("pointerup", up);
});
el.splitter.addEventListener("keydown", (e) => {
  const step = e.shiftKey ? 10 : 2;
  const current = Number(el.splitter.getAttribute("aria-valuenow"));
  const map = { ArrowLeft: -step, ArrowRight: step, Home: -100, End: 100 };
  if (map[e.key] === undefined) return;
  e.preventDefault();
  store.set("split", String(setSplit(current + map[e.key])));
});
el.splitter.addEventListener("dblclick", () => store.set("split", String(setSplit(52))));

// Global shortcuts
document.addEventListener("keydown", (e) => {
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key === "Enter" && !e.defaultPrevented) {
    e.preventDefault();
    run();
  } else if (mod && e.key.toLowerCase() === "s") {
    e.preventDefault();
    flushSave();
    toast("Saved in this browser");
  }
});
window.addEventListener("beforeunload", flushSave);

// ─────────────────────────────────────────────────────────────
// Init
// ─────────────────────────────────────────────────────────────
if (IS_MAC) {
  el.runKbd.textContent = "⌘ ↵";
  document.querySelectorAll(".mod-key").forEach((k) => { k.textContent = "⌘"; });
  el.runBtn.setAttribute("aria-keyshortcuts", "Meta+Enter");
}
applyThemeLabel();
setStdinOpen(store.get("stdinOpen") === "1");
setLanguage(state.language);
clearOutput();
checkServer();
