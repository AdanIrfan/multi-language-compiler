// Lightweight code editor: a transparent <textarea> layered over a
// syntax-highlighted <pre>. No dependencies, works with a strict CSP.

const C_KEYWORDS = "if else while for do return break continue switch case default sizeof struct union typedef enum static extern const goto".split(" ");
const C_TYPES = "int float char double void long short unsigned signed bool".split(" ");
const C_BUILTINS = "printf scanf puts putchar getchar abs fabs sqrt pow floor ceil strlen exit main NULL true false".split(" ");
const CPP_KEYWORDS = C_KEYWORDS.concat("class public private protected new delete this namespace using template typename virtual override try catch throw inline friend operator nullptr".split(" "));
const CPP_TYPES = C_TYPES.concat("string auto vector map set pair".split(" "));
const CPP_BUILTINS = C_BUILTINS.concat("cout cin cerr endl std getline".split(" "));
const PY_KEYWORDS = "if elif else while for in not and or is def return class import from as pass break continue lambda try except finally raise with yield del global nonlocal assert async await match case".split(" ");
const PY_CONSTANTS = "True False None self".split(" ");
const PY_BUILTINS = "print range len input int float str bool list dict set tuple type sum min max sorted enumerate zip map filter abs round open isinstance super".split(" ");

function makeRules(lang) {
  if (lang === "python") {
    return {
      keywords: new Set(PY_KEYWORDS),
      types: new Set(PY_CONSTANTS),
      builtins: new Set(PY_BUILTINS),
      patterns: [
        ["comment", /#[^\n]*/y],
        ["string", /[rRbBuUfF]{0,2}("""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?)/y],
        ["decorator", /@[A-Za-z_][\w.]*/y],
      ],
    };
  }
  const cpp = lang === "cpp";
  return {
    keywords: new Set(cpp ? CPP_KEYWORDS : C_KEYWORDS),
    types: new Set(cpp ? CPP_TYPES : C_TYPES),
    builtins: new Set(cpp ? CPP_BUILTINS : C_BUILTINS),
    patterns: [
      ["comment", /\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/y],
      ["preprocessor", /#[^\n]*/y],
      ["string", /"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?/y],
    ],
  };
}

const NUMBER = /(?:0[xX][\da-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)[fFlLuUjJ]*/y;
const IDENT = /[A-Za-z_]\w*/y;
const OPERATOR = /<<=|>>=|[-+*/%=!<>&|^~?:]+|\.(?!\d)/y;

export function escapeHtml(text) {
  return text.replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch]);
}

/** Tokenise source text into HTML with span classes for highlighting. */
export function highlight(text, lang) {
  const rules = makeRules(lang);
  let html = "";
  let i = 0;
  const n = text.length;
  const span = (cls, s) => `<span class="tok-${cls}">${escapeHtml(s)}</span>`;
  outer: while (i < n) {
    for (const [cls, re] of rules.patterns) {
      re.lastIndex = i;
      const m = re.exec(text);
      if (m && m[0].length) {
        html += span(cls, m[0]);
        i += m[0].length;
        continue outer;
      }
    }
    const ch = text[i];
    if (/[A-Za-z_]/.test(ch)) {
      IDENT.lastIndex = i;
      const word = IDENT.exec(text)[0];
      let cls = null;
      if (rules.keywords.has(word)) cls = "keyword";
      else if (rules.types.has(word)) cls = "type";
      else if (rules.builtins.has(word)) cls = "builtin";
      else if (/^\s*\(/.test(text.slice(i + word.length, i + word.length + 40))) cls = "function";
      html += cls ? span(cls, word) : escapeHtml(word);
      i += word.length;
      continue;
    }
    if (/[\d.]/.test(ch)) {
      NUMBER.lastIndex = i;
      const m = NUMBER.exec(text);
      if (m && m[0].length && m[0] !== ".") {
        html += span("number", m[0]);
        i += m[0].length;
        continue;
      }
    }
    OPERATOR.lastIndex = i;
    const op = OPERATOR.exec(text);
    if (op && op[0].length) {
      html += span("operator", op[0]);
      i += op[0].length;
      continue;
    }
    html += escapeHtml(ch);
    i += 1;
  }
  return html;
}

const PAIRS = { "(": ")", "[": "]", "{": "}", '"': '"', "'": "'" };
const CLOSERS = new Set([")", "]", "}"]);

export class CodeEditor {
  constructor(root, { onChange, onCursor, onRun } = {}) {
    this.root = root;
    this.onChange = onChange || (() => {});
    this.onCursor = onCursor || (() => {});
    this.onRun = onRun || (() => {});
    this.lang = "c";
    this.commentToken = "//";
    this.errors = new Map();
    this.lineCount = 0;

    root.classList.add("code-editor");
    root.innerHTML = `
      <div class="ce-gutter" aria-hidden="true"><div class="ce-gutter-inner"></div></div>
      <div class="ce-body">
        <div class="ce-active-line" aria-hidden="true"></div>
        <pre class="ce-highlight" aria-hidden="true"><code></code></pre>
        <textarea class="ce-input" spellcheck="false" autocapitalize="off" autocomplete="off"
          autocorrect="off" wrap="off" aria-label="Source code editor" aria-multiline="true"></textarea>
      </div>`;
    this.gutter = root.querySelector(".ce-gutter-inner");
    this.body = root.querySelector(".ce-body");
    this.pre = root.querySelector(".ce-highlight");
    this.code = root.querySelector(".ce-highlight code");
    this.input = root.querySelector(".ce-input");
    this.activeLine = root.querySelector(".ce-active-line");

    this.input.addEventListener("input", () => this.handleInput());
    this.input.addEventListener("scroll", () => this.syncScroll());
    this.input.addEventListener("keydown", (e) => this.handleKey(e));
    ["keyup", "click", "select", "focus"].forEach((ev) => this.input.addEventListener(ev, () => this.updateCursor()));
    this.input.addEventListener("blur", () => root.classList.remove("is-focused"));
    this.input.addEventListener("focus", () => root.classList.add("is-focused"));
    this.gutter.addEventListener("click", (e) => {
      const line = e.target.closest(".ce-line-number");
      if (line) this.goToLine(Number(line.dataset.line));
    });
    if (typeof ResizeObserver !== "undefined") {
      new ResizeObserver(() => this.syncScroll()).observe(this.body);
    }
    this.render();
  }

  get value() {
    return this.input.value;
  }

  set value(text) {
    this.input.value = text;
    this.input.setSelectionRange(0, 0);
    this.input.scrollTop = 0;
    this.input.scrollLeft = 0;
    this.errors.clear();
    this.render();
    this.updateCursor();
  }

  setLanguage(lang, commentToken) {
    this.lang = lang;
    this.commentToken = commentToken;
    this.render();
  }

  setErrors(diagnostics) {
    this.errors = new Map();
    for (const d of diagnostics || []) {
      if (!d.line) continue;
      const prev = this.errors.get(d.line);
      this.errors.set(d.line, prev ? `${prev}\n${d.message}` : d.message);
    }
    this.renderGutter();
  }

  focus() {
    this.input.focus({ preventScroll: true });
  }

  goToLine(line) {
    const lines = this.input.value.split("\n");
    const target = Math.max(1, Math.min(line, lines.length));
    let pos = 0;
    for (let i = 0; i < target - 1; i++) pos += lines[i].length + 1;
    this.input.focus();
    this.input.setSelectionRange(pos, pos + lines[target - 1].length);
    const lh = this.lineHeight();
    const top = (target - 1) * lh;
    if (top < this.input.scrollTop || top > this.input.scrollTop + this.input.clientHeight - lh * 2) {
      this.input.scrollTop = Math.max(0, top - this.input.clientHeight / 3);
    }
    this.updateCursor();
  }

  lineHeight() {
    return parseFloat(getComputedStyle(this.input).lineHeight) || 20;
  }

  handleInput() {
    if (this.errors.size) {
      this.errors.clear();
    }
    this.render();
    this.updateCursor();
    this.onChange(this.input.value);
  }

  render() {
    // trailing newline keeps the last (empty) line measurable
    this.code.innerHTML = highlight(this.input.value, this.lang) + "\n";
    this.renderGutter();
    this.syncScroll();
  }

  renderGutter() {
    const count = this.input.value.split("\n").length;
    this.lineCount = count;
    const parts = [];
    for (let i = 1; i <= count; i++) {
      const err = this.errors.get(i);
      parts.push(err
        ? `<div class="ce-line-number has-error" data-line="${i}" title="${escapeHtml(err)}">${i}</div>`
        : `<div class="ce-line-number" data-line="${i}">${i}</div>`);
    }
    this.gutter.innerHTML = parts.join("");
    this.root.style.setProperty("--gutter-chars", String(Math.max(2, String(count).length)));
    this.markCurrentLine();
  }

  syncScroll() {
    const { scrollTop, scrollLeft } = this.input;
    this.pre.style.transform = `translate(${-scrollLeft}px, ${-scrollTop}px)`;
    this.gutter.style.transform = `translateY(${-scrollTop}px)`;
    this.positionActiveLine();
  }

  currentLine() {
    return this.input.value.slice(0, this.input.selectionStart).split("\n").length;
  }

  updateCursor() {
    const before = this.input.value.slice(0, this.input.selectionStart);
    const line = before.split("\n").length;
    const col = before.length - before.lastIndexOf("\n");
    this.onCursor({ line, col, selection: this.input.selectionEnd - this.input.selectionStart });
    this.markCurrentLine();
    this.positionActiveLine();
  }

  markCurrentLine() {
    const line = this.currentLine();
    const prev = this.gutter.querySelector(".is-current");
    if (prev) prev.classList.remove("is-current");
    const el = this.gutter.children[line - 1];
    if (el) el.classList.add("is-current");
  }

  positionActiveLine() {
    const lh = this.lineHeight();
    const padTop = parseFloat(getComputedStyle(this.input).paddingTop) || 0;
    const top = padTop + (this.currentLine() - 1) * lh - this.input.scrollTop;
    this.activeLine.style.transform = `translateY(${top}px)`;
    this.activeLine.style.height = `${lh}px`;
  }

  // ── editing helpers ──────────────────────────────
  insert(text, selectStart, selectEnd) {
    // execCommand keeps the native undo stack; fall back if unavailable
    this.input.focus();
    const ok = document.execCommand && document.execCommand("insertText", false, text);
    if (!ok) {
      const { selectionStart: s, selectionEnd: e } = this.input;
      this.input.setRangeText(text, s, e, "end");
      this.handleInput();
    }
    if (selectStart !== undefined) {
      this.input.setSelectionRange(selectStart, selectEnd ?? selectStart);
      this.updateCursor();
    }
  }

  replaceRange(start, end, text, selStart, selEnd) {
    this.input.setSelectionRange(start, end);
    this.insert(text, selStart, selEnd);
  }

  indentUnit() {
    return "    ";
  }

  handleKey(e) {
    const ta = this.input;
    const { selectionStart: s, selectionEnd: end, value } = ta;
    const mod = e.ctrlKey || e.metaKey;

    if (mod && e.key === "Enter") {
      e.preventDefault();
      this.onRun();
      return;
    }
    if (mod && (e.key === "/" || e.code === "Slash")) {
      e.preventDefault();
      this.toggleComment();
      return;
    }
    if (e.key === "Tab" && !mod && !e.altKey) {
      if (e.shiftKey || value.slice(s, end).includes("\n")) {
        e.preventDefault();
        this.indentLines(e.shiftKey ? -1 : 1);
        return;
      }
      e.preventDefault();
      this.insert(this.indentUnit());
      return;
    }
    if (e.key === "Escape") {
      ta.blur();      // lets keyboard users leave the editor (Tab is captured)
      return;
    }
    if (e.key === "Enter" && !mod && !e.altKey) {
      e.preventDefault();
      const lineStart = value.lastIndexOf("\n", s - 1) + 1;
      const line = value.slice(lineStart, s);
      const indent = line.match(/^[ \t]*/)[0];
      const prevChar = value.slice(lineStart, s).trimEnd().slice(-1);
      const nextChar = value[end];
      const opens = this.lang === "python" ? prevChar === ":" : prevChar === "{";
      if (this.lang !== "python" && prevChar === "{" && nextChar === "}") {
        const inner = "\n" + indent + this.indentUnit();
        this.insert(inner + "\n" + indent, s + inner.length);
        return;
      }
      this.insert("\n" + indent + (opens || prevChar === "(" || prevChar === "[" ? this.indentUnit() : ""));
      return;
    }
    if (e.key === "Backspace" && s === end && s > 0 && !mod) {
      const prev = value[s - 1];
      const lineStart = value.lastIndexOf("\n", s - 1) + 1;
      const before = value.slice(lineStart, s);
      if (PAIRS[prev] && value[s] === PAIRS[prev]) {
        e.preventDefault();
        this.replaceRange(s - 1, s + 1, "", s - 1);
        return;
      }
      if (before.length && /^ +$/.test(before) && before.length % 4 === 0) {
        e.preventDefault();
        this.replaceRange(s - 4, s, "", s - 4);
        return;
      }
    }
    if (!mod && !e.altKey && e.key.length === 1) {
      const ch = e.key;
      if ((CLOSERS.has(ch) || ch === '"' || ch === "'") && s === end && value[s] === ch) {
        e.preventDefault();
        ta.setSelectionRange(s + 1, s + 1);
        this.updateCursor();
        return;
      }
      if (ch === "}" && s === end && this.lang !== "python") {
        const lineStart = value.lastIndexOf("\n", s - 1) + 1;
        const before = value.slice(lineStart, s);
        if (/^ +$/.test(before) && before.length >= 4) {
          e.preventDefault();
          this.replaceRange(s - 4, s, "}", s - 3);
          return;
        }
      }
      if (PAIRS[ch]) {
        const next = value[end] || "";
        const prev = value[s - 1] || "";
        const isQuote = ch === '"' || ch === "'";
        if (s !== end) {
          e.preventDefault();
          const selected = value.slice(s, end);
          this.insert(ch + selected + PAIRS[ch], s + 1, end + 1);
          return;
        }
        if ((!next || /[\s)\]};,]/.test(next)) && !(isQuote && /\w/.test(prev))) {
          e.preventDefault();
          this.insert(ch + PAIRS[ch], s + 1);
        }
      }
    }
  }

  selectedLineRange() {
    const { selectionStart: s, selectionEnd: e, value } = this.input;
    const start = value.lastIndexOf("\n", s - 1) + 1;
    let stop = e > s && value[e - 1] === "\n" ? e - 1 : e;
    const nl = value.indexOf("\n", stop);
    stop = nl === -1 ? value.length : nl;
    return [start, stop];
  }

  indentLines(direction) {
    const [start, stop] = this.selectedLineRange();
    const lines = this.input.value.slice(start, stop).split("\n");
    const unit = this.indentUnit();
    const updated = lines.map((l) => {
      if (direction > 0) return unit + l;
      const m = l.match(/^( {1,4}|\t)/);
      return m ? l.slice(m[0].length) : l;
    });
    const text = updated.join("\n");
    this.replaceRange(start, stop, text, start, start + text.length);
  }

  toggleComment() {
    const [start, stop] = this.selectedLineRange();
    const token = this.commentToken;
    const lines = this.input.value.slice(start, stop).split("\n");
    const nonEmpty = lines.filter((l) => l.trim());
    const allCommented = nonEmpty.length && nonEmpty.every((l) => l.trimStart().startsWith(token));
    const minIndent = Math.min(...nonEmpty.map((l) => l.match(/^\s*/)[0].length), Infinity);
    const updated = lines.map((l) => {
      if (!l.trim()) return l;
      if (allCommented) return l.replace(new RegExp(`^(\\s*)${token.replace(/[/]/g, "\\/")} ?`), "$1");
      return l.slice(0, minIndent) + token + " " + l.slice(minIndent);
    });
    const text = updated.join("\n");
    this.replaceRange(start, stop, text, start, start + text.length);
  }
}
