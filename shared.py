"""
Shared Token Types and Base Lexer
Used by C, C++, and Python compilers
"""

import re

# ──────────────────────────────────────────────────────────
#  Token class
# ──────────────────────────────────────────────────────────
class Token:
    def __init__(self, type_, value, line=0):
        self.type  = type_
        self.value = value
        self.line  = line

    def __repr__(self):
        return f"Token({self.type}, {self.value!r}, line={self.line})"


# ──────────────────────────────────────────────────────────
#  Token type constants (shared across languages)
# ──────────────────────────────────────────────────────────
class TT:
    # Literals
    INT_LIT   = "INT_LIT"
    FLOAT_LIT = "FLOAT_LIT"
    STR_LIT   = "STR_LIT"
    CHAR_LIT  = "CHAR_LIT"
    BOOL_LIT  = "BOOL_LIT"

    # Identifier / keywords
    IDENT     = "IDENT"
    KEYWORD   = "KEYWORD"

    # Operators
    PLUS   = "PLUS"
    MINUS  = "MINUS"
    STAR   = "STAR"
    SLASH  = "SLASH"
    PERCENT= "PERCENT"
    EQ     = "EQ"
    NEQ    = "NEQ"
    LT     = "LT"
    GT     = "GT"
    LTE    = "LTE"
    GTE    = "GTE"
    ASSIGN = "ASSIGN"
    AND    = "AND"
    OR     = "OR"
    NOT    = "NOT"
    INC    = "INC"
    DEC    = "DEC"
    PLUS_EQ = "PLUS_EQ"
    MINUS_EQ= "MINUS_EQ"
    STAR_EQ = "STAR_EQ"
    SLASH_EQ= "SLASH_EQ"
    PERCENT_EQ = "PERCENT_EQ"
    SHL    = "SHL"
    SHR    = "SHR"
    AMP    = "AMP"
    PIPE   = "PIPE"
    CARET  = "CARET"
    TILDE  = "TILDE"
    QUESTION = "QUESTION"
    SCOPE  = "SCOPE"
    POW    = "POW"
    FLOORDIV = "FLOORDIV"

    # Delimiters
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    LBRACE = "LBRACE"
    RBRACE = "RBRACE"
    LBRACKET="LBRACKET"
    RBRACKET="RBRACKET"
    SEMI   = "SEMI"
    COLON  = "COLON"
    COMMA  = "COMMA"
    DOT    = "DOT"
    ARROW  = "ARROW"
    HASH   = "HASH"

    # Special
    NEWLINE= "NEWLINE"
    INDENT = "INDENT"
    DEDENT = "DEDENT"
    EOF    = "EOF"
    COMMENT= "COMMENT"


# ──────────────────────────────────────────────────────────
#  Utility: pretty print tokens table
# ──────────────────────────────────────────────────────────
def print_tokens(tokens):
    print("\n" + "-"*55)
    print(f"{'TOKEN TYPE':<18} {'VALUE':<25} {'LINE'}")
    print("-"*55)
    for t in tokens:
        if t.type in (TT.EOF, TT.NEWLINE, TT.INDENT, TT.DEDENT):
            continue
        print(f"{t.type:<18} {str(t.value):<25} {t.line}")
    print("-"*55)


# ──────────────────────────────────────────────────────────
#  AST Node base
# ──────────────────────────────────────────────────────────
class ASTNode:
    def __init__(self, type_, children=None, value=None):
        self.type     = type_
        self.children = children or []
        self.value    = value

    def __repr__(self):
        return f"ASTNode({self.type}, {self.value})"


# ──────────────────────────────────────────────────────────
#  Pretty-print parse tree
# ──────────────────────────────────────────────────────────
def print_tree(node, prefix="", is_last=True):
    if node is None:
        return
    connector = "`-- " if is_last else "|-- "
    label = node.type
    if node.value is not None:
        label += f" [{node.value}]"
    print(prefix + connector + label)
    child_prefix = prefix + ("    " if is_last else "|   ")
    valid_children = [c for c in node.children if c is not None]
    for i, child in enumerate(valid_children):
        print_tree(child, child_prefix, i == len(valid_children) - 1)


# ──────────────────────────────────────────────────────────
#  TAC (Three-Address Code) generator
# ──────────────────────────────────────────────────────────
class TACGenerator:
    def __init__(self):
        self.code    = []
        self._temp   = 0
        self._label  = 0

    def new_temp(self):
        self._temp += 1
        return f"t{self._temp}"

    def new_label(self):
        self._label += 1
        return f"L{self._label}"

    def emit(self, instruction):
        self.code.append(instruction)

    def print_tac(self):
        print("\n" + "-"*45)
        print("THREE-ADDRESS CODE (TAC)")
        print("-"*45)
        for i, line in enumerate(self.code, 1):
            print(f"  {i:>3}:  {line}")
        print("-"*45)


# ──────────────────────────────────────────────────────────
#  Parse Table printer (LL(1) style display)
# ──────────────────────────────────────────────────────────
def print_parse_table(table, title="PARSE TABLE"):
    """
    table: dict of { NonTerminal: { Terminal: Production } }
    """
    print("\n" + "-"*70)
    print(f"  {title}")
    print("-"*70)
    # Collect all terminals
    terminals = sorted({t for row in table.values() for t in row})
    col_w = 18
    nt_w  = 20
    # Header
    header = f"{'Non-Terminal':<{nt_w}}" + "".join(f"{t:<{col_w}}" for t in terminals)
    print(header)
    print("-"*70)
    for nt, row in table.items():
        line = f"{nt:<{nt_w}}"
        for t in terminals:
            prod = row.get(t, "")
            line += f"{str(prod):<{col_w}}"
        print(line)
    print("-"*70)


# ──────────────────────────────────────────────────────────
#  Diagnostics, limits and structured compiler results
# ──────────────────────────────────────────────────────────
MAX_PROGRAM_OUTPUT = 256_000      # characters of program output kept
MAX_LOOP_ITERATIONS = 5_000_000   # total loop iterations per C/C++ run
MAX_CALL_DEPTH = 2_000            # C/C++ function call depth


class Diagnostic:
    """One compiler message (lexical, syntax or semantic)."""

    def __init__(self, stage, message, line=None, severity="error"):
        self.stage = stage
        self.message = message
        self.line = line
        self.severity = severity

    def to_dict(self):
        return {"stage": self.stage, "severity": self.severity,
                "line": self.line, "message": self.message}

    def __str__(self):
        where = f" (line {self.line})" if self.line else ""
        return f"[{self.stage.capitalize()} {self.severity.capitalize()}]{where} {self.message}"


class ProgramError(Exception):
    """Raised by an interpreter when the user's program fails at run time."""

    def __init__(self, message, kind="runtime_error"):
        super().__init__(message)
        self.kind = kind          # runtime_error | limit_exceeded


def tokens_to_list(tokens):
    hidden = (TT.EOF, TT.NEWLINE, TT.INDENT, TT.DEDENT)
    return [{"type": t.type, "value": str(t.value), "line": t.line}
            for t in tokens if t.type not in hidden]


def tree_to_dict(node, depth=0):
    if node is None:
        return None
    if depth > 200:
        return {"type": "…", "value": "tree truncated", "children": []}
    return {
        "type": node.type,
        "value": None if node.value is None else str(node.value),
        "children": [tree_to_dict(c, depth + 1) for c in node.children if c is not None],
    }


class Analysis:
    """Everything produced before execution."""

    def __init__(self, tokens, tree, tac, parse_table, diagnostics):
        self.tokens = tokens
        self.tree = tree
        self.tac = tac
        self.parse_table = parse_table
        self.diagnostics = diagnostics

    @property
    def errors(self):
        return [d for d in self.diagnostics if d.severity == "error"]

    def to_dict(self):
        return {
            "tokens": tokens_to_list(self.tokens),
            "parse_tree": tree_to_dict(self.tree),
            "tac": list(self.tac),
            "parse_table": self.parse_table,
        }


class Execution:
    """Result of running the program."""

    def __init__(self, status, stdout="", stderr="", exit_code=None):
        self.status = status      # success | compile_error | runtime_error | limit_exceeded
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = exit_code


class BaseCompiler:
    """Common pipeline: lex → parse → check → TAC → parse table → run.

    Subclasses implement lex(), parse(), check(), make_tac(), parse_table()
    and execute(). compile() keeps the original behaviour of printing every
    stage to stdout, and now also returns (Analysis, Execution).
    """

    LANGUAGE = "?"
    RULE = "-"

    def __init__(self, code, stdin=""):
        self.code = code
        self.stdin = stdin or ""

    # hooks ------------------------------------------------------------
    def lex(self):
        raise NotImplementedError

    def parse(self, tokens):
        raise NotImplementedError

    def check(self, tree):
        return []

    def make_tac(self):
        raise NotImplementedError

    def parse_table(self):
        return {}

    def execute(self, tree):
        raise NotImplementedError

    # pipeline ---------------------------------------------------------
    def analyze(self):
        lang = self.LANGUAGE
        print("\n" + "=" * 60)
        print(f"  {lang.upper()} COMPILER — COMPILATION STARTED")
        print("=" * 60)

        print("\n[1/5] LEXICAL ANALYSIS (Scanner)")
        tokens, diagnostics = self.lex()
        print_tokens(tokens)

        print("\n[2/5] SYNTAX ANALYSIS (Parser)")
        tree, parse_diags = self.parse(tokens)
        diagnostics = diagnostics + parse_diags
        if not any(d.severity == "error" for d in diagnostics):
            diagnostics += self.check(tree)
        if diagnostics:
            for d in diagnostics:
                print(f"  {d}")
        else:
            print("  No syntax errors.")

        print("\n[3/5] PARSE TREE")
        print("\n" + self.RULE * 45)
        print_tree(tree)
        print(self.RULE * 45)

        print("\n[4/5] THREE-ADDRESS CODE (TAC)")
        tac = self.make_tac()
        try:
            tac.gen(tree)
        except Exception as exc:  # TAC is a visualisation; never block the run
            tac.emit(f"; TAC generation stopped: {exc}")
        tac.print_tac()

        print("\n[5/5] PARSE TABLE (LL(1))")
        table = self.parse_table()
        print_parse_table(table, title=f"{lang} Grammar Parse Table")
        return Analysis(tokens, tree, tac.code, table, diagnostics)

    def run(self, analysis):
        print("\n[OUTPUT / RESULT]")
        print(self.RULE * 45)
        errors = analysis.errors
        if errors:
            execution = Execution("compile_error",
                                  stderr="\n".join(str(d) for d in errors), exit_code=None)
            print(f"Compilation failed with {len(errors)} error(s); program was not executed.")
        else:
            execution = self.execute(analysis.tree)
            if execution.stdout:
                print(execution.stdout, end="" if execution.stdout.endswith("\n") else "\n")
            if execution.stderr:
                print(execution.stderr)
            if not execution.stdout and not execution.stderr:
                print(f"[{self.LANGUAGE} program produced no output]")
            if execution.exit_code is not None:
                print(f"[Process exited with code {execution.exit_code}]")
        print(self.RULE * 45)
        if execution.status == "success":
            print(f"\n✅ {self.LANGUAGE} compilation complete.")
        else:
            print(f"\n❌ {self.LANGUAGE} finished with status: {execution.status}.")
        return execution

    def compile(self):
        analysis = self.analyze()
        return analysis, self.run(analysis)
