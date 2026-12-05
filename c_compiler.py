"""
C Compiler Module
Lexer → Parser (recursive descent) → Semantic check → Parse Tree → TAC
→ Parse Table → AST interpreter (the "Output / Result" stage).

Supported C subset: scalar types (int, char, float, double, long, short,
unsigned, bool), one-dimensional arrays, string literals / char arrays,
if/else, while, do-while, for, switch, break/continue, functions and
recursion, global variables, all arithmetic / relational / logical /
bitwise operators, compound assignment, ++/--, ternary, casts, printf,
scanf, puts, putchar and a few <math.h>/<stdlib.h> helpers.
"""

import math
import re
import sys

from shared import (
    Token, TT, ASTNode, TACGenerator, BaseCompiler, Diagnostic, Execution,
    ProgramError, MAX_CALL_DEPTH, MAX_LOOP_ITERATIONS, MAX_PROGRAM_OUTPUT,
    print_tokens, print_tree, print_parse_table,  # noqa: F401  (re-exported)
)

# ─────────────────────────────────────────────
# C Keywords
# ─────────────────────────────────────────────
C_KEYWORDS = {
    'int', 'float', 'char', 'double', 'void', 'long', 'short', 'unsigned', 'signed',
    'if', 'else', 'while', 'for', 'do', 'return', 'break', 'continue',
    'switch', 'case', 'default',
    'struct', 'union', 'typedef', 'enum', 'sizeof', 'static', 'extern', 'const',
    'printf', 'scanf', 'include', 'define', 'main', 'bool', 'true', 'false',
}

TYPE_KEYWORDS = {'int', 'float', 'char', 'double', 'void', 'long', 'short',
                 'unsigned', 'signed', 'bool', 'const', 'static', 'extern'}

# Functions the interpreter provides (from stdio.h, stdlib.h, math.h, string.h)
C_BUILTINS = {'printf', 'scanf', 'puts', 'putchar', 'getchar', 'abs', 'fabs',
              'sqrt', 'pow', 'floor', 'ceil', 'strlen', 'exit'}

SYMBOLS = {
    TT.SEMI: "';'", TT.RPAREN: "')'", TT.LPAREN: "'('", TT.RBRACE: "'}'",
    TT.LBRACE: "'{'", TT.RBRACKET: "']'", TT.LBRACKET: "'['", TT.COLON: "':'",
    TT.IDENT: "identifier", TT.ASSIGN: "'='", TT.COMMA: "','",
}

ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', '0': '\0', '\\': '\\', '"': '"',
           "'": "'", 'a': '\a', 'b': '\b', 'f': '\f', 'v': '\v'}


def describe(tok):
    if tok.type == TT.EOF:
        return "end of input"
    if tok.type == TT.STR_LIT:
        return "string literal"
    return f"'{tok.value}'"


# ─────────────────────────────────────────────
# C Lexer
# ─────────────────────────────────────────────
class CLexer:
    KEYWORDS = C_KEYWORDS

    THREE = {'<<=': TT.ASSIGN, '>>=': TT.ASSIGN}
    TWO = {
        '==': TT.EQ, '!=': TT.NEQ, '<=': TT.LTE, '>=': TT.GTE,
        '&&': TT.AND, '||': TT.OR, '++': TT.INC, '--': TT.DEC,
        '+=': TT.PLUS_EQ, '-=': TT.MINUS_EQ, '*=': TT.STAR_EQ, '/=': TT.SLASH_EQ,
        '%=': TT.PERCENT_EQ, '->': TT.ARROW, '<<': TT.SHL, '>>': TT.SHR, '::': TT.SCOPE,
    }
    ONE = {
        '+': TT.PLUS, '-': TT.MINUS, '*': TT.STAR, '/': TT.SLASH,
        '%': TT.PERCENT, '=': TT.ASSIGN, '<': TT.LT, '>': TT.GT,
        '!': TT.NOT, '(': TT.LPAREN, ')': TT.RPAREN,
        '{': TT.LBRACE, '}': TT.RBRACE, '[': TT.LBRACKET, ']': TT.RBRACKET,
        ';': TT.SEMI, ':': TT.COLON, ',': TT.COMMA, '.': TT.DOT,
        '&': TT.AMP, '|': TT.PIPE, '^': TT.CARET, '~': TT.TILDE, '?': TT.QUESTION,
    }

    def __init__(self, source):
        self.source = source
        self.pos = 0
        self.line = 1
        self.tokens = []
        self.diagnostics = []

    def error(self, ch, message=None):
        msg = message or f"Unexpected character '{ch}'"
        print(f"[Lexer Error] {msg} at line {self.line}")
        self.diagnostics.append(Diagnostic("lexer", msg, self.line))

    def peek(self, offset=1):
        i = self.pos + offset
        return self.source[i] if i < len(self.source) else ''

    def current(self):
        return self.source[self.pos] if self.pos < len(self.source) else ''

    def advance(self):
        ch = self.source[self.pos]
        self.pos += 1
        if ch == '\n':
            self.line += 1
        return ch

    def add(self, type_, value, line=None):
        self.tokens.append(Token(type_, value, self.line if line is None else line))

    def _read_quoted(self, quote):
        """Read a string/char literal body, decoding escapes. Returns (text, closed)."""
        src = self.source
        self.pos += 1
        out = []
        while self.pos < len(src) and src[self.pos] != quote:
            ch = src[self.pos]
            if ch == '\n':
                return ''.join(out), False
            if ch == '\\' and self.pos + 1 < len(src):
                self.pos += 1
                esc = src[self.pos]
                out.append(ESCAPES.get(esc, esc))
            else:
                out.append(ch)
            self.pos += 1
        if self.pos >= len(src):
            return ''.join(out), False
        self.pos += 1  # closing quote
        return ''.join(out), True

    def tokenize(self):
        src = self.source
        self.pos = 0

        while self.pos < len(src):
            ch = src[self.pos]

            if ch in ' \t\r\n\f\v':
                if ch == '\n':
                    self.line += 1
                self.pos += 1
                continue

            if ch == '/' and self.peek() == '/':
                while self.pos < len(src) and src[self.pos] != '\n':
                    self.pos += 1
                continue

            if ch == '/' and self.peek() == '*':
                start_line = self.line
                self.pos += 2
                closed = False
                while self.pos < len(src):
                    if src[self.pos] == '*' and self.peek() == '/':
                        self.pos += 2
                        closed = True
                        break
                    if src[self.pos] == '\n':
                        self.line += 1
                    self.pos += 1
                if not closed:
                    self.line, saved = start_line, self.line
                    self.error('/*', "Unterminated comment")
                    self.line = saved
                continue

            if ch == '#':
                start = self.pos
                while self.pos < len(src) and src[self.pos] != '\n':
                    self.pos += 1
                self.add(TT.HASH, src[start:self.pos].strip())
                continue

            if ch == '"':
                text, closed = self._read_quoted('"')
                if not closed:
                    self.error('"', "Missing terminating \" character")
                self.add(TT.STR_LIT, text)
                continue

            if ch == "'":
                text, closed = self._read_quoted("'")
                if not closed:
                    self.error("'", "Missing terminating ' character")
                elif len(text) != 1:
                    self.error("'", "Character literal must contain exactly one character"
                               if text else "Empty character constant")
                self.add(TT.CHAR_LIT, text[:1])
                continue

            if ch.isdigit() or (ch == '.' and self.peek().isdigit()):
                m = re.match(r'0[xX][0-9a-fA-F]+[uUlL]*|(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?[fFuUlL]*',
                             src[self.pos:])
                text = m.group(0)
                self.pos += len(text)
                if text[:2].lower() == '0x':
                    self.add(TT.INT_LIT, str(int(text.rstrip('uUlL'), 16)))
                else:
                    core = text.rstrip('fFuUlL')
                    is_float = any(c in core for c in '.eE')
                    self.add(TT.FLOAT_LIT if is_float else TT.INT_LIT, core)
                continue

            if ch.isalpha() or ch == '_':
                start = self.pos
                while self.pos < len(src) and (src[self.pos].isalnum() or src[self.pos] == '_'):
                    self.pos += 1
                word = src[start:self.pos]
                self.add(TT.KEYWORD if word in self.KEYWORDS else TT.IDENT, word)
                continue

            three = src[self.pos:self.pos + 3]
            if three in self.THREE:
                self.add(self.THREE[three], three)
                self.pos += 3
                continue
            two = src[self.pos:self.pos + 2]
            if two in self.TWO:
                self.add(self.TWO[two], two)
                self.pos += 2
                continue
            if ch in self.ONE:
                self.add(self.ONE[ch], ch)
                self.pos += 1
                continue

            self.error(ch)
            self.pos += 1

        self.add(TT.EOF, 'EOF')
        return self.tokens


# ─────────────────────────────────────────────
# C Parser (Recursive Descent)
# ─────────────────────────────────────────────
class ParseAbort(Exception):
    """Too many syntax errors; stop parsing."""


class CParser:
    MAX_ERRORS = 25
    DECL_TYPES = TYPE_KEYWORDS
    CALLABLE_KEYWORDS = {'printf', 'scanf', 'main'}

    def __init__(self, tokens):
        self.tokens = [t for t in tokens if t.type not in (TT.HASH, TT.COMMENT)]
        self.pos = 0
        self.diagnostics = []

    # ── token helpers ──────────────────────────
    def current(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else self.tokens[-1]

    def peek(self, offset=1):
        i = self.pos + offset
        return self.tokens[i] if i < len(self.tokens) else self.tokens[-1]

    def match(self, type_=None, value=None):
        tok = self.current()
        if type_ and tok.type != type_:
            return False
        if value and tok.value != value:
            return False
        return True

    def error(self, message, tok=None):
        tok = tok or self.current()
        line = tok.line or (self.tokens[self.pos - 1].line if self.pos else 1)
        if any(d.line == line and d.message == message for d in self.diagnostics):
            return
        print(f"[Parser Error] {message} at line {line}")
        self.diagnostics.append(Diagnostic("syntax", message, line))
        if len(self.diagnostics) >= self.MAX_ERRORS:
            raise ParseAbort()

    def advance(self):
        tok = self.current()
        if tok.type != TT.EOF:
            self.pos += 1
        return tok

    def consume(self, type_=None, value=None):
        """Consume the current token. If it is not the expected one, report
        an error and do not consume it (the missing token is assumed), except
        for identifiers which are skipped so parsing can progress."""
        tok = self.current()
        if type_ is None and value is None:
            return self.advance()
        ok = (type_ is None or tok.type == type_) and (value is None or tok.value == value)
        if ok:
            return self.advance()
        expected = f"'{value}'" if value else SYMBOLS.get(type_, type_)
        prev = self.tokens[self.pos - 1] if self.pos else tok
        if type_ in (TT.SEMI, TT.RPAREN, TT.RBRACKET, TT.RBRACE) and tok.line != prev.line:
            self.error(f"expected {expected} after {describe(prev)}", prev)
        else:
            self.error(f"expected {expected} before {describe(tok)}", tok)
        if type_ == TT.IDENT and tok.type not in (TT.EOF, TT.SEMI, TT.RBRACE):
            self.advance()
        return Token(type_ or tok.type, value or '?', tok.line)

    def is_type_start(self):
        tok = self.current()
        return tok.type == TT.KEYWORD and tok.value in self.DECL_TYPES

    # ── program structure ──────────────────────
    def parse(self):
        node = ASTNode("Program")
        try:
            while not self.match(TT.EOF):
                start = self.pos
                stmt = self.parse_top_level()
                if stmt:
                    node.children.append(stmt)
                if self.pos == start:
                    self.advance()
        except ParseAbort:
            pass
        return node

    def parse_top_level(self):
        if self.match(TT.EOF):
            return None
        if self.is_type_start():
            return self.parse_decl_or_func()
        return self.parse_statement()

    def parse_type(self):
        words = []
        line = self.current().line
        while self.is_type_start():
            words.append(self.advance().value)
        type_name = ' '.join(w for w in words if w not in ('const', 'static', 'extern')) or 'int'
        if type_name in ('unsigned', 'signed', 'long', 'short', 'long long', 'unsigned long'):
            type_name += ' int'
        while self.match(TT.STAR):
            self.advance()
            type_name += '*'
        return Token(TT.KEYWORD, type_name, line)

    def parse_name(self):
        tok = self.current()
        if tok.type == TT.IDENT or (tok.type == TT.KEYWORD and tok.value in self.CALLABLE_KEYWORDS):
            return self.advance()
        return self.consume(TT.IDENT)

    def parse_decl_or_func(self):
        type_tok = self.parse_type()
        name_tok = self.parse_name()
        if self.match(TT.LPAREN):
            return self.parse_function(type_tok, name_tok)
        return self.parse_var_decl(type_tok, name_tok)

    def parse_function(self, type_tok, name_tok):
        node = ASTNode("FuncDef", value=name_tok.value)
        node.line = name_tok.line
        node.children.append(ASTNode("ReturnType", value=type_tok.value))
        self.consume(TT.LPAREN)
        params = ASTNode("Params")
        if self.match(TT.KEYWORD, 'void') and self.peek().type == TT.RPAREN:
            self.advance()
        while not self.match(TT.RPAREN) and not self.match(TT.EOF):
            start = self.pos
            ptype = self.parse_type() if self.is_type_start() else self.consume(TT.KEYWORD, 'int')
            pname = self.advance().value if self.match(TT.IDENT) else ''
            if self.match(TT.LBRACKET):
                self.advance()
                if not self.match(TT.RBRACKET):
                    self.parse_expr()
                self.consume(TT.RBRACKET)
                ptype = Token(TT.KEYWORD, ptype.value + '[]', ptype.line)
            params.children.append(ASTNode("Param", value=f"{ptype.value} {pname}".strip()))
            if self.match(TT.COMMA):
                self.advance()
            elif not self.match(TT.RPAREN):
                self.consume(TT.RPAREN)
                break
            if self.pos == start:
                self.advance()
        self.consume(TT.RPAREN)
        node.children.append(params)
        if self.match(TT.LBRACE):
            node.children.append(self.parse_block())
        else:
            self.consume(TT.SEMI)
            node.type = "FuncDecl"   # prototype only
        return node

    def parse_block(self):
        node = ASTNode("Block")
        self.consume(TT.LBRACE)
        while not self.match(TT.RBRACE) and not self.match(TT.EOF):
            start = self.pos
            stmt = self.parse_statement()
            if stmt:
                node.children.append(stmt)
            if self.pos == start:
                self.error(f"unexpected {describe(self.current())}")
                self.advance()
        self.consume(TT.RBRACE)
        return node

    def parse_var_decl(self, type_tok=None, name_tok=None):
        if type_tok is None:
            type_tok = self.parse_type()
        decls = []
        while True:
            if name_tok is None:
                name_tok = self.parse_name()
            decls.append(self.parse_declarator(type_tok, name_tok))
            name_tok = None
            if self.match(TT.COMMA):
                self.advance()
                continue
            break
        self.consume(TT.SEMI)
        return decls[0] if len(decls) == 1 else ASTNode("DeclList", children=decls)

    def parse_declarator(self, type_tok, name_tok):
        base = type_tok.value
        if self.match(TT.LBRACKET):
            self.advance()
            node = ASTNode("ArrayDecl", value=f"{base} {name_tok.value}")
            size = ASTNode("Size")
            if not self.match(TT.RBRACKET):
                size.children.append(self.parse_ternary())
            self.consume(TT.RBRACKET)
            node.children.append(size)
            if self.match(TT.ASSIGN):
                self.advance()
                if self.match(TT.LBRACE):
                    node.children.append(self.parse_init_list())
                else:
                    node.children.append(self.parse_assignment())
            return node
        node = ASTNode("VarDecl", value=f"{base} {name_tok.value}")
        if self.match(TT.ASSIGN):
            self.advance()
            node.children.append(self.parse_init_list() if self.match(TT.LBRACE)
                                 else self.parse_assignment())
        return node

    def parse_init_list(self):
        node = ASTNode("InitList")
        self.consume(TT.LBRACE)
        while not self.match(TT.RBRACE) and not self.match(TT.EOF):
            node.children.append(self.parse_assignment())
            if self.match(TT.COMMA):
                self.advance()
            elif not self.match(TT.RBRACE):
                break
        self.consume(TT.RBRACE)
        return node

    # ── statements ─────────────────────────────
    def parse_statement(self):
        tok = self.current()
        if tok.type == TT.KEYWORD:
            handler = {
                'if': self.parse_if, 'while': self.parse_while, 'for': self.parse_for,
                'do': self.parse_do_while, 'switch': self.parse_switch,
                'return': self.parse_return,
            }.get(tok.value)
            if handler:
                return handler()
            if tok.value in ('break', 'continue'):
                self.advance()
                self.consume(TT.SEMI)
                return ASTNode(tok.value.capitalize() + "Stmt")
            if tok.value in ('case', 'default'):
                self.error(f"'{tok.value}' label not within a switch statement")
                self.advance()
                return None
            if tok.value in ('struct', 'union', 'typedef', 'enum'):
                self.error(f"'{tok.value}' is not supported by this compiler")
                self.skip_to_statement_end()
                return None
            if self.is_type_start():
                return self.parse_var_decl()
        if tok.type == TT.LBRACE:
            return self.parse_block()
        if tok.type == TT.SEMI:
            self.advance()
            return ASTNode("EmptyStmt")
        return self.parse_expr_statement()

    def skip_to_statement_end(self):
        depth = 0
        while not self.match(TT.EOF):
            t = self.advance().type
            if t == TT.LBRACE:
                depth += 1
            elif t == TT.RBRACE:
                depth -= 1
                if depth <= 0:
                    if self.match(TT.SEMI):
                        self.advance()
                    return
            elif t == TT.SEMI and depth == 0:
                return

    def parse_expr_statement(self):
        expr = self.parse_expr()
        self.consume(TT.SEMI)
        if expr.type in ("Assignment", "FuncCall", "PostfixOp") or \
                (expr.type == "UnaryOp" and expr.value in ('++', '--')):
            return expr
        return ASTNode("ExprStmt", children=[expr])

    def parse_body(self):
        return self.parse_block() if self.match(TT.LBRACE) else self.parse_statement()

    def parse_condition(self):
        self.consume(TT.LPAREN)
        if self.match(TT.RPAREN):
            self.error("expected expression before ')'")
            cond = ASTNode("Literal", value="0")
        else:
            cond = self.parse_expr()
        self.consume(TT.RPAREN)
        return ASTNode("Condition", children=[cond])

    def parse_if(self):
        self.advance()
        node = ASTNode("IfStmt")
        node.children.append(self.parse_condition())
        node.children.append(self.parse_body())
        if self.match(TT.KEYWORD, 'else'):
            self.advance()
            node.children.append(ASTNode("ElseClause", children=[self.parse_body()]))
        return node

    def parse_while(self):
        self.advance()
        node = ASTNode("WhileStmt")
        node.children.append(self.parse_condition())
        node.children.append(self.parse_body())
        return node

    def parse_do_while(self):
        self.advance()
        node = ASTNode("DoWhileStmt")
        body = self.parse_body()
        self.consume(TT.KEYWORD, 'while')
        cond = self.parse_condition()
        self.consume(TT.SEMI)
        node.children = [body, cond]
        return node

    def parse_for(self):
        self.advance()
        node = ASTNode("ForStmt")
        self.consume(TT.LPAREN)
        init = ASTNode("ForInit")
        if self.match(TT.SEMI):
            self.advance()
        elif self.is_type_start():
            init.children.append(self.parse_var_decl())
        else:
            init.children.append(self.parse_expr())
            self.consume(TT.SEMI)
        node.children.append(init)
        cond = ASTNode("Condition")
        if not self.match(TT.SEMI):
            cond.children.append(self.parse_expr())
        self.consume(TT.SEMI)
        node.children.append(cond)
        upd = ASTNode("ForUpdate")
        if not self.match(TT.RPAREN):
            upd.children.append(self.parse_expr())
        self.consume(TT.RPAREN)
        node.children.append(upd)
        node.children.append(self.parse_body())
        return node

    def parse_switch(self):
        self.advance()
        node = ASTNode("SwitchStmt")
        node.children.append(self.parse_condition())
        self.consume(TT.LBRACE)
        clause = None
        while not self.match(TT.RBRACE) and not self.match(TT.EOF):
            start = self.pos
            if self.match(TT.KEYWORD, 'case'):
                self.advance()
                clause = ASTNode("CaseClause", children=[ASTNode("Label", children=[self.parse_ternary()])])
                self.consume(TT.COLON)
                node.children.append(clause)
            elif self.match(TT.KEYWORD, 'default'):
                self.advance()
                self.consume(TT.COLON)
                clause = ASTNode("DefaultClause")
                node.children.append(clause)
            else:
                stmt = self.parse_statement()
                if clause is None:
                    self.error("statement in switch before any 'case' label")
                elif stmt:
                    clause.children.append(stmt)
            if self.pos == start:
                self.advance()
        self.consume(TT.RBRACE)
        return node

    def parse_return(self):
        self.advance()
        node = ASTNode("ReturnStmt")
        if not self.match(TT.SEMI):
            node.children.append(self.parse_expr())
        self.consume(TT.SEMI)
        return node

    # Kept for compatibility with the original API
    def parse_func_call_stmt(self):
        return self.parse_expr_statement()

    def parse_assign_or_call(self):
        return self.parse_expr_statement()

    # ── expressions (precedence climbing) ──────
    def parse_expr(self):
        left = self.parse_assignment()
        while self.match(TT.COMMA):
            self.advance()
            right = self.parse_assignment()
            left = ASTNode("Comma", children=[left, right])
        return left

    ASSIGN_OPS = (TT.ASSIGN, TT.PLUS_EQ, TT.MINUS_EQ, TT.STAR_EQ, TT.SLASH_EQ, TT.PERCENT_EQ)

    def parse_assignment(self):
        left = self.parse_ternary()
        if self.current().type in self.ASSIGN_OPS:
            op = self.advance()
            if left.type not in ("Identifier", "Index"):
                self.error("lvalue required as left operand of assignment", op)
            right = self.parse_assignment()
            return ASTNode("Assignment", value=op.value, children=[left, right])
        return left

    def parse_ternary(self):
        cond = self.parse_or()
        if self.match(TT.QUESTION):
            self.advance()
            then = self.parse_expr()
            self.consume(TT.COLON)
            other = self.parse_ternary()
            return ASTNode("Ternary", children=[cond, then, other])
        return cond

    def _binary(self, next_level, types):
        left = next_level()
        while self.current().type in types:
            op = self.advance()
            right = next_level()
            left = ASTNode("BinOp", value=op.value, children=[left, right])
        return left

    def parse_or(self):
        return self._binary(self.parse_and, (TT.OR,))

    def parse_and(self):
        return self._binary(self.parse_bitor, (TT.AND,))

    def parse_bitor(self):
        return self._binary(self.parse_bitxor, (TT.PIPE,))

    def parse_bitxor(self):
        return self._binary(self.parse_bitand, (TT.CARET,))

    def parse_bitand(self):
        return self._binary(self.parse_equality, (TT.AMP,))

    def parse_equality(self):
        return self._binary(self.parse_relational, (TT.EQ, TT.NEQ))

    def parse_relational(self):
        return self._binary(self.parse_shift, (TT.LT, TT.GT, TT.LTE, TT.GTE))

    def parse_shift(self):
        return self._binary(self.parse_additive, (TT.SHL, TT.SHR))

    def parse_additive(self):
        return self._binary(self.parse_multiplicative, (TT.PLUS, TT.MINUS))

    def parse_multiplicative(self):
        return self._binary(self.parse_unary, (TT.STAR, TT.SLASH, TT.PERCENT))

    def parse_unary(self):
        tok = self.current()
        if tok.type in (TT.NOT, TT.MINUS, TT.PLUS, TT.TILDE):
            self.advance()
            return ASTNode("UnaryOp", value=tok.value, children=[self.parse_unary()])
        if tok.type in (TT.INC, TT.DEC):
            self.advance()
            target = self.parse_unary()
            if target.type not in ("Identifier", "Index"):
                self.error(f"lvalue required as operand of '{tok.value}'", tok)
            return ASTNode("UnaryOp", value=tok.value, children=[target])
        if tok.type == TT.AMP:
            self.advance()
            return ASTNode("AddrOf", children=[self.parse_unary()])
        if tok.type == TT.STAR:
            self.advance()
            return ASTNode("Deref", children=[self.parse_unary()])
        if tok.type == TT.KEYWORD and tok.value == 'sizeof':
            self.advance()
            if self.match(TT.LPAREN) and self.peek().type == TT.KEYWORD and self.peek().value in self.DECL_TYPES:
                self.advance()
                type_tok = self.parse_type()
                self.consume(TT.RPAREN)
                return ASTNode("SizeOf", value=type_tok.value)
            return ASTNode("SizeOf", children=[self.parse_unary()])
        if tok.type == TT.LPAREN and self.peek().type == TT.KEYWORD and self.peek().value in self.DECL_TYPES:
            self.advance()
            type_tok = self.parse_type()
            self.consume(TT.RPAREN)
            return ASTNode("Cast", value=type_tok.value, children=[self.parse_unary()])
        return self.parse_postfix()

    def parse_postfix(self):
        node = self.parse_primary()
        while True:
            tok = self.current()
            if tok.type == TT.LBRACKET:
                self.advance()
                index = self.parse_expr()
                self.consume(TT.RBRACKET)
                node = ASTNode("Index", children=[node, index])
            elif tok.type in (TT.INC, TT.DEC):
                if node.type not in ("Identifier", "Index"):
                    self.error(f"lvalue required as operand of '{tok.value}'", tok)
                self.advance()
                node = ASTNode("PostfixOp", value=tok.value, children=[node])
            elif tok.type in (TT.DOT, TT.ARROW):
                self.error(f"member access with '{tok.value}' is not supported by this compiler", tok)
                self.advance()
                if self.match(TT.IDENT) or self.match(TT.KEYWORD):
                    self.advance()
            else:
                return node

    def parse_call(self, name_tok):
        node = ASTNode("FuncCall", value=name_tok.value)
        self.consume(TT.LPAREN)
        while not self.match(TT.RPAREN) and not self.match(TT.EOF) and not self.match(TT.SEMI):
            node.children.append(self.parse_assignment())
            if self.match(TT.COMMA):
                self.advance()
            elif not self.match(TT.RPAREN):
                break
        self.consume(TT.RPAREN)
        return node

    def parse_primary(self):
        tok = self.current()
        if tok.type in (TT.INT_LIT, TT.FLOAT_LIT):
            self.advance()
            return ASTNode("Literal", value=tok.value)
        if tok.type == TT.STR_LIT:
            self.advance()
            value = tok.value
            while self.match(TT.STR_LIT):    # adjacent literals concatenate
                value += self.advance().value
            return ASTNode("StrLiteral", value=value)
        if tok.type == TT.CHAR_LIT:
            self.advance()
            return ASTNode("CharLiteral", value=tok.value)
        if tok.type == TT.KEYWORD and tok.value in ('true', 'false'):
            self.advance()
            return ASTNode("BoolLiteral", value=tok.value)
        if tok.type == TT.IDENT or (tok.type == TT.KEYWORD and tok.value in self.CALLABLE_KEYWORDS):
            self.advance()
            node = self.parse_call(tok) if self.match(TT.LPAREN) else ASTNode("Identifier", value=tok.value)
            node.line = tok.line
            return node
        if tok.type == TT.LPAREN:
            self.advance()
            node = self.parse_expr()
            self.consume(TT.RPAREN)
            return ASTNode("Grouped", children=[node])
        self.error(f"expected expression before {describe(tok)}", tok)
        if tok.type not in (TT.SEMI, TT.RBRACE, TT.RPAREN, TT.EOF):
            self.advance()
        return ASTNode("Unknown", value=tok.value)


# ─────────────────────────────────────────────
# Semantic checks (undeclared names, missing main, unsupported features)
# ─────────────────────────────────────────────
class CSemanticChecker:
    BUILTINS = C_BUILTINS
    PREDEFINED = {'NULL', 'EOF', 'true', 'false', 'RAND_MAX', 'INT_MAX', 'INT_MIN'}

    def __init__(self):
        self.diagnostics = []
        self.scopes = [set(self.PREDEFINED)]
        self.functions = set(self.BUILTINS)
        self.line = None

    def error(self, message):
        if not any(d.message == message and d.line == self.line for d in self.diagnostics):
            self.diagnostics.append(Diagnostic("semantic", message, self.line))

    def declared(self, name):
        return any(name in s for s in self.scopes)

    def declare(self, name):
        self.scopes[-1].add(name)

    def check(self, tree):
        self.collect(tree)
        if 'main' not in self.functions_defined:
            self.diagnostics.append(Diagnostic("linker", "undefined reference to 'main' (no main function defined)"))
        self.visit(tree)
        return self.diagnostics

    def collect(self, tree):
        self.functions_defined = set()
        for child in tree.children:
            if child.type in ("FuncDef", "FuncDecl"):
                self.functions.add(child.value)
                if child.type == "FuncDef":
                    self.functions_defined.add(child.value)

    def visit(self, node, in_scanf=False):
        if node is None:
            return
        t = node.type
        self.line = getattr(node, 'line', self.line)
        if t == "FuncDef":
            self.scopes.append(set())
            for c in node.children:
                if c.type == "Params":
                    for p in c.children:
                        name = p.value.split()[-1] if p.value else ''
                        self.declare(name)
            for c in node.children:
                if c.type == "Block":
                    self.visit_children(c)
            self.scopes.pop()
            return
        if t in ("Block", "ForStmt"):
            self.scopes.append(set())
            self.visit_children(node)
            self.scopes.pop()
            return
        if t in ("VarDecl", "ArrayDecl"):
            self.visit_children(node)       # initialiser sees outer names
            self.declare(node.value.split()[-1])
            return
        if t == "Identifier":
            if not self.declared(node.value):
                if node.value in self.functions:
                    return
                self.error(f"'{node.value}' undeclared (first use in this function)")
            return
        if t == "FuncCall":
            if node.value not in self.functions and not self.declared(node.value):
                self.error(f"call to undeclared function '{node.value}'")
            for c in node.children:
                self.visit(c, in_scanf=node.value == 'scanf')
            return
        if t == "AddrOf" and not in_scanf:
            self.error("pointers are not supported: '&' may only be used for scanf arguments")
        if t == "Deref":
            self.error("pointer dereference ('*p') is not supported by this compiler")
        self.visit_children(node, in_scanf)

    def visit_children(self, node, in_scanf=False):
        for c in node.children:
            self.visit(c, in_scanf)


# ─────────────────────────────────────────────
# C TAC Generator
# ─────────────────────────────────────────────
class CTACGen(TACGenerator):
    def __init__(self):
        super().__init__()
        self.loop_labels = []   # (continue_label, break_label)

    def gen(self, node):
        if node is None:
            return
        t = node.type

        if t in ("Program", "Block", "ForInit", "ElseClause", "DeclList", "Params",
                 "ReturnType", "Condition", "EmptyStmt", "Param"):
            for c in node.children:
                self.gen(c)

        elif t == "FuncDef":
            self.emit(f"FUNC_BEGIN {node.value}")
            for c in node.children:
                self.gen(c)
            self.emit(f"FUNC_END {node.value}")

        elif t == "FuncDecl":
            self.emit(f"; prototype {node.value}")

        elif t == "VarDecl":
            if node.children:
                name = node.value.split()[-1]
                self.emit(f"{name} = {self.gen_expr(node.children[0])}")

        elif t == "ArrayDecl":
            name = node.value.split()[-1]
            size = node.children[0].children
            self.emit(f"{name} = ALLOC_ARRAY {self.gen_expr(size[0]) if size else '?'}")
            if len(node.children) > 1:
                init = node.children[1]
                if init.type == "InitList":
                    for i, item in enumerate(init.children):
                        self.emit(f"{name}[{i}] = {self.gen_expr(item)}")
                else:
                    self.emit(f"{name} = {self.gen_expr(init)}")

        elif t == "IfStmt":
            cond = self.gen_expr(node.children[0].children[0])
            lelse, lend = self.new_label(), self.new_label()
            self.emit(f"IF NOT {cond} GOTO {lelse}")
            self.gen(node.children[1])
            self.emit(f"GOTO {lend}")
            self.emit(f"{lelse}:")
            if len(node.children) > 2:
                self.gen(node.children[2])
            self.emit(f"{lend}:")

        elif t == "WhileStmt":
            lstart, lend = self.new_label(), self.new_label()
            self.emit(f"{lstart}:")
            cond = self.gen_expr(node.children[0].children[0])
            self.emit(f"IF NOT {cond} GOTO {lend}")
            self.loop_labels.append((lstart, lend))
            self.gen(node.children[1])
            self.loop_labels.pop()
            self.emit(f"GOTO {lstart}")
            self.emit(f"{lend}:")

        elif t == "DoWhileStmt":
            lstart, lcond, lend = self.new_label(), self.new_label(), self.new_label()
            self.emit(f"{lstart}:")
            self.loop_labels.append((lcond, lend))
            self.gen(node.children[0])
            self.loop_labels.pop()
            self.emit(f"{lcond}:")
            cond = self.gen_expr(node.children[1].children[0])
            self.emit(f"IF {cond} GOTO {lstart}")
            self.emit(f"{lend}:")

        elif t == "ForStmt":
            self.gen(node.children[0])
            lstart, lupd, lend = self.new_label(), self.new_label(), self.new_label()
            self.emit(f"{lstart}:")
            if node.children[1].children:
                cond = self.gen_expr(node.children[1].children[0])
                self.emit(f"IF NOT {cond} GOTO {lend}")
            self.loop_labels.append((lupd, lend))
            self.gen(node.children[3])
            self.loop_labels.pop()
            self.emit(f"{lupd}:")
            for upd in node.children[2].children:
                self.gen_expr(upd)
            self.emit(f"GOTO {lstart}")
            self.emit(f"{lend}:")

        elif t == "SwitchStmt":
            value = self.gen_expr(node.children[0].children[0])
            lend = self.new_label()
            labels = []
            for clause in node.children[1:]:
                label = self.new_label()
                labels.append(label)
                if clause.type == "CaseClause":
                    case_val = self.gen_expr(clause.children[0].children[0])
                    self.emit(f"IF {value} == {case_val} GOTO {label}")
            default = [lab for lab, c in zip(labels, node.children[1:]) if c.type == "DefaultClause"]
            self.emit(f"GOTO {default[0] if default else lend}")
            self.loop_labels.append((None, lend))
            for label, clause in zip(labels, node.children[1:]):
                self.emit(f"{label}:")
                for stmt in clause.children:
                    if stmt.type != "Label":
                        self.gen(stmt)
            self.loop_labels.pop()
            self.emit(f"{lend}:")

        elif t == "BreakStmt":
            self.emit(f"GOTO {self.loop_labels[-1][1]}" if self.loop_labels else "BREAK")

        elif t == "ContinueStmt":
            target = next((c for c, _ in reversed(self.loop_labels) if c), None)
            self.emit(f"GOTO {target}" if target else "CONTINUE")

        elif t == "ReturnStmt":
            self.emit(f"RETURN {self.gen_expr(node.children[0])}" if node.children else "RETURN")

        elif t == "ExprStmt":
            for c in node.children:
                self.gen_expr(c)

        else:
            self.gen_expr(node)

    def gen_expr(self, node):
        t = node.type
        if t == "Literal":
            return str(node.value)
        if t == "StrLiteral":
            return '"' + node.value.encode('unicode_escape').decode('ascii') + '"'
        if t == "CharLiteral":
            return repr(node.value)
        if t == "BoolLiteral":
            return str(node.value)
        if t == "Identifier":
            return str(node.value)
        if t == "Grouped":
            return self.gen_expr(node.children[0])
        if t == "Index":
            base = self.gen_expr(node.children[0])
            idx = self.gen_expr(node.children[1])
            tmp = self.new_temp()
            self.emit(f"{tmp} = {base}[{idx}]")
            return tmp
        if t == "Assignment":
            target, value = node.children
            rhs = self.gen_expr(value)
            if target.type == "Index":
                lhs = f"{self.gen_expr(target.children[0])}[{self.gen_expr(target.children[1])}]"
            else:
                lhs = self.gen_expr(target)
            if node.value == '=':
                self.emit(f"{lhs} = {rhs}")
            else:
                self.emit(f"{lhs} = {lhs} {node.value[0]} {rhs}")
            return lhs
        if t in ("UnaryOp", "PostfixOp") and node.value in ('++', '--'):
            target = self.gen_expr(node.children[0]) if node.children[0].type != "Index" else \
                f"{self.gen_expr(node.children[0].children[0])}[{self.gen_expr(node.children[0].children[1])}]"
            if t == "PostfixOp":
                tmp = self.new_temp()
                self.emit(f"{tmp} = {target}")
                self.emit(f"{target} = {target} {node.value[0]} 1")
                return tmp
            self.emit(f"{target} = {target} {node.value[0]} 1")
            return target
        if t in ("UnaryOp", "Cast", "AddrOf", "Deref"):
            v = self.gen_expr(node.children[0])
            tmp = self.new_temp()
            op = {"Cast": f"({node.value})", "AddrOf": "&", "Deref": "*"}.get(t, node.value)
            self.emit(f"{tmp} = {op}{v}")
            return tmp
        if t == "BinOp":
            left = self.gen_expr(node.children[0])
            right = self.gen_expr(node.children[1])
            tmp = self.new_temp()
            self.emit(f"{tmp} = {left} {node.value} {right}")
            return tmp
        if t == "Ternary":
            cond = self.gen_expr(node.children[0])
            tmp, lelse, lend = self.new_temp(), self.new_label(), self.new_label()
            self.emit(f"IF NOT {cond} GOTO {lelse}")
            self.emit(f"{tmp} = {self.gen_expr(node.children[1])}")
            self.emit(f"GOTO {lend}")
            self.emit(f"{lelse}:")
            self.emit(f"{tmp} = {self.gen_expr(node.children[2])}")
            self.emit(f"{lend}:")
            return tmp
        if t == "Comma":
            self.gen_expr(node.children[0])
            return self.gen_expr(node.children[1])
        if t == "SizeOf":
            return f"sizeof({node.value or self.gen_expr(node.children[0])})"
        if t == "InitList":
            return "{" + ", ".join(self.gen_expr(c) for c in node.children) + "}"
        if t == "FuncCall":
            args = [self.gen_expr(c) for c in node.children]
            tmp = self.new_temp()
            self.emit(f"{tmp} = CALL {node.value}({', '.join(args)})")
            return tmp
        return "?"


# ─────────────────────────────────────────────
# C Parse Table (LL(1) representative)
# ─────────────────────────────────────────────
def get_c_parse_table():
    return {
        "Program":     {"int": "TopDecl", "void": "TopDecl", "float": "TopDecl", "$": "ε"},
        "TopDecl":     {"int": "Type id (Params) Block | Type id = Expr ;", "void": "Type id (Params) Block", "float": "Type id = Expr ;"},
        "Type":        {"int": "int", "float": "float", "void": "void", "char": "char"},
        "Stmt":        {"if": "IfStmt", "while": "WhileStmt", "for": "ForStmt", "do": "DoWhile", "switch": "SwitchStmt", "return": "return Expr ;", "id": "id = Expr ; | FuncCall ;", "{": "Block", ";": "ε"},
        "IfStmt":      {"if": "if ( Expr ) Stmt ElseClause"},
        "ElseClause":  {"else": "else Stmt", "id": "ε", ";": "ε", "}": "ε"},
        "WhileStmt":   {"while": "while ( Expr ) Stmt"},
        "DoWhile":     {"do": "do Stmt while ( Expr ) ;"},
        "ForStmt":     {"for": "for ( ForInit Expr ; Expr ) Stmt"},
        "Declarator":  {"id": "id ArraySuffix Init"},
        "ArraySuffix": {"[": "[ Expr ] ", "=": "ε", ";": "ε", ",": "ε"},
        "Expr":        {"id": "Expr → AddExpr RelOp AddExpr | AddExpr", "num": "AddExpr", "(": "( Expr )"},
        "AddExpr":     {"id": "MulExpr AddExpr'", "num": "MulExpr AddExpr'"},
        "AddExpr'":    {"+": "+ MulExpr AddExpr'", "-": "- MulExpr AddExpr'", ")": "ε", ";": "ε"},
        "MulExpr":     {"id": "Primary MulExpr'", "num": "Primary MulExpr'"},
        "MulExpr'":    {"*": "* Primary MulExpr'", "/": "/ Primary MulExpr'", "+": "ε", ")": "ε", ";": "ε"},
        "Primary":     {"id": "id | id [ Expr ] | id ( Args )", "num": "num", "(": "( Expr )"},
    }


# ─────────────────────────────────────────────
# Runtime support
# ─────────────────────────────────────────────
class ReturnException(Exception):
    def __init__(self, value):
        super().__init__()
        self.value = value


class BreakException(Exception):
    pass


class ContinueException(Exception):
    pass


class ExitException(Exception):
    def __init__(self, code):
        super().__init__()
        self.code = code


class CArray(list):
    """A C array: a fixed-size Python list that remembers its element type."""

    def __init__(self, items, elem_type, name):
        super().__init__(items)
        self.elem_type = elem_type
        self.name = name


class InputStream:
    """stdin for scanf / cin / getchar."""

    def __init__(self, text):
        self.text = text or ""
        self.pos = 0

    def skip_ws(self):
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    def at_eof(self):
        return self.pos >= len(self.text)

    def read_token(self):
        self.skip_ws()
        start = self.pos
        while self.pos < len(self.text) and not self.text[self.pos].isspace():
            self.pos += 1
        return self.text[start:self.pos] if self.pos > start else None

    def read_number(self, integer):
        self.skip_ws()
        pattern = r'[+-]?\d+' if integer else r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?'
        m = re.match(pattern, self.text[self.pos:])
        if not m:
            return None
        self.pos += len(m.group(0))
        return int(m.group(0)) if integer else float(m.group(0))

    def read_char(self):
        if self.at_eof():
            return None
        ch = self.text[self.pos]
        self.pos += 1
        return ch

    def read_line(self):
        if self.at_eof():
            return None
        end = self.text.find('\n', self.pos)
        end = len(self.text) if end == -1 else end
        line = self.text[self.pos:end]
        self.pos = end + 1
        return line.rstrip('\r')


INT_TYPES = {'int', 'long', 'short', 'char', 'bool', 'unsigned', 'signed'}
FORMAT_RE = re.compile(r'%([-+ 0#]*)(\d+|\*)?(?:\.(\d+|\*))?(hh|h|ll|l|L|z|j|t)?([diouxXeEfFgGcsp%])')


def base_type(ctype):
    """'unsigned long int' → 'int', 'double' → 'double', 'char*' → 'char*'."""
    words = ctype.replace('[]', '').split()
    if not words:
        return 'int'
    last = words[-1]
    if last in ('int', 'long', 'short', 'signed', 'unsigned'):
        return 'long' if 'long' in words else 'int'
    return last


def c_trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


class CASTInterpreter:
    def __init__(self, tree, stdin=""):
        self.tree = tree
        self.output = []
        self.output_size = 0
        self.globals = {}            # name -> value
        self.global_types = {}       # name -> declared type
        self.functions = {}          # name -> FuncDef node
        self.call_stack = []         # frames: list of [values, types] scopes
        self.iterations = 0
        self.stdin = InputStream(stdin)
        self.exit_code = 0
        self._collect_functions(tree)

    def _collect_functions(self, node):
        for child in node.children:
            if child and child.type == "FuncDef":
                self.functions[child.value] = child

    # ── output ─────────────────────────────────
    def write(self, text):
        self.output_size += len(text)
        if self.output_size > MAX_PROGRAM_OUTPUT:
            self.output.append(text[:max(0, MAX_PROGRAM_OUTPUT - (self.output_size - len(text)))])
            raise ProgramError(f"Output limit exceeded (more than {MAX_PROGRAM_OUTPUT:,} characters)",
                               kind="limit_exceeded")
        self.output.append(text)

    # ── scopes ─────────────────────────────────
    def _scopes(self):
        return self.call_stack[-1] if self.call_stack else []

    def push_scope(self):
        if self.call_stack:
            self.call_stack[-1].append(({}, {}))

    def pop_scope(self):
        if self.call_stack:
            self.call_stack[-1].pop()

    def _lookup(self, name):
        for values, types in reversed(self._scopes()):
            if name in values:
                return values, types
        if name in self.globals:
            return self.globals, self.global_types
        return None, None

    def _env(self):
        scopes = self._scopes()
        return scopes[-1][0] if scopes else self.globals

    def declare(self, name, value, ctype):
        scopes = self._scopes()
        values, types = scopes[-1] if scopes else (self.globals, self.global_types)
        types[name] = ctype
        values[name] = value if isinstance(value, list) else self.coerce(value, ctype)

    def _get(self, name):
        values, _ = self._lookup(name)
        if values is None:
            raise ProgramError(f"use of undeclared identifier '{name}'")
        return values[name]

    def _set(self, name, value):
        values, types = self._lookup(name)
        if values is None:            # implicit declaration (lenient)
            self.declare(name, value, 'auto')
            return value
        if isinstance(values[name], list) and not isinstance(value, list):
            raise ProgramError(f"assignment to array '{name}' is not allowed")
        values[name] = self.coerce(value, types.get(name, 'auto'))
        return values[name]

    def coerce(self, value, ctype):
        if ctype in ('auto', None) or isinstance(value, list):
            return value
        b = base_type(ctype)
        if ctype.endswith('*') or b == 'string':
            return value
        if b in ('float', 'double'):
            if isinstance(value, str):
                raise ProgramError(f"cannot convert string to '{ctype}'")
            return float(value)
        if b in INT_TYPES or b == 'long':
            if isinstance(value, str):
                if len(value) == 1:
                    return ord(value)
                raise ProgramError(f"cannot convert string to '{ctype}'")
            if isinstance(value, float):
                if math.isnan(value) or math.isinf(value):
                    raise ProgramError(f"cannot convert {value} to '{ctype}'")
                value = int(value)           # truncation toward zero
            value = int(value)
            if b == 'bool':
                return 1 if value else 0
            bits = 64 if b == 'long' else 8 if b == 'char' else 32
            if 'unsigned' in ctype:
                return value % (1 << bits)
            value &= (1 << bits) - 1
            return value - (1 << bits) if value >= 1 << (bits - 1) else value
        return value

    # ── entry point ────────────────────────────
    def run(self):
        """Run the program. Returns the printed output (legacy API)."""
        try:
            self.execute()
        except ProgramError as e:
            self.output.append(f"\n[Runtime error: {e}]")
        return "".join(self.output)

    def execute(self):
        """Run main(); raises ProgramError on failure. Returns exit code."""
        old_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old_limit, 100_000))
        try:
            for child in self.tree.children:      # global variables
                if child.type in ("VarDecl", "ArrayDecl", "DeclList"):
                    self._exec_stmt(child)
            if "main" not in self.functions:
                raise ProgramError("undefined reference to 'main'")
            self.exit_code = self._call_func("main", [])
        except ExitException as e:
            self.exit_code = e.code
        except RecursionError:
            raise ProgramError("stack overflow: recursion is too deep")
        finally:
            sys.setrecursionlimit(old_limit)
        try:
            self.exit_code = int(self.exit_code)
        except (TypeError, ValueError):
            self.exit_code = 0
        return self.exit_code

    def tick(self):
        self.iterations += 1
        if self.iterations > MAX_LOOP_ITERATIONS:
            raise ProgramError(
                f"Execution limit exceeded: more than {MAX_LOOP_ITERATIONS:,} loop iterations "
                "(possible infinite loop)", kind="limit_exceeded")

    # ── function calls ─────────────────────────
    def _call_func(self, name, arg_values, arg_nodes=None):
        builtin = getattr(self, f"_builtin_{name}", None)
        if builtin and name not in self.functions:
            return builtin(arg_values)
        if name not in self.functions:
            raise ProgramError(f"call to undefined function '{name}'")
        if len(self.call_stack) >= MAX_CALL_DEPTH:
            raise ProgramError(f"stack overflow: more than {MAX_CALL_DEPTH} nested function calls")
        node = self.functions[name]
        params_node = next((c for c in node.children if c.type == "Params"), None)
        params = params_node.children if params_node else []
        if len(arg_values) != len(params):
            raise ProgramError(f"function '{name}' expects {len(params)} argument(s) but got {len(arg_values)}")
        ret_type = next((c.value for c in node.children if c.type == "ReturnType"), 'int')
        frame = [({}, {})]
        for param, value in zip(params, arg_values):
            ptype, _, pname = param.value.rpartition(' ')
            frame[0][1][pname] = ptype
            frame[0][0][pname] = value if isinstance(value, list) else self.coerce(value, ptype)
        self.call_stack.append(frame)
        ret = 0
        try:
            block = next((c for c in node.children if c.type == "Block"), None)
            if block:
                self._exec_block(block, new_scope=False)
        except ReturnException as r:
            ret = r.value
        except (BreakException, ContinueException):
            raise ProgramError("'break' or 'continue' used outside of a loop")
        finally:
            self.call_stack.pop()
        if ret_type == 'void':
            return 0
        return self.coerce(ret, ret_type)

    def format_printf(self, fmt, args):
        out = []
        pos = 0
        ai = 0
        for m in FORMAT_RE.finditer(fmt):
            out.append(fmt[pos:m.start()])
            pos = m.end()
            flags, width, prec, _length, conv = m.groups()
            if conv == '%':
                out.append('%')
                continue

            def next_arg():
                nonlocal ai
                if ai >= len(args):
                    raise ProgramError(f"printf: missing argument for '{m.group(0)}'")
                ai += 1
                return args[ai - 1]
            if width == '*':
                width = str(int(next_arg()))
            if prec == '*':
                prec = str(int(next_arg()))
            val = next_arg()
            spec = '%' + flags + (width or '') + ('.' + prec if prec is not None else '')
            if conv == 's':
                text = self.to_c_string(val)
                out.append((spec + 's') % text)
            elif conv == 'c':
                ch = val if isinstance(val, str) else chr(int(val) % 0x110000)
                out.append((spec + 's') % ch[:1])
            elif conv in 'di':
                out.append((spec + 'd') % int(self.number(val)))
            elif conv == 'u':
                out.append((spec + 'd') % (int(self.number(val)) % (1 << 32)))
            elif conv in 'oxX':
                out.append((spec + conv) % (int(self.number(val)) % (1 << 32)))
            elif conv == 'p':
                out.append('0x%x' % id(val))
            else:
                out.append((spec + conv) % float(self.number(val)))
        out.append(fmt[pos:])
        return ''.join(out)

    def number(self, val):
        if isinstance(val, str) and len(val) == 1:
            return ord(val)
        if isinstance(val, (int, float)):
            return val
        raise ProgramError("format expects a number but got a string or array")

    def to_c_string(self, val):
        if isinstance(val, list):
            chars = []
            for code in val:
                if code == 0:
                    break
                chars.append(chr(int(code)))
            return ''.join(chars)
        return str(val)

    def _builtin_printf(self, args):
        if not args:
            raise ProgramError("printf requires a format string")
        text = self.format_printf(self.to_c_string(args[0]), args[1:])
        self.write(text)
        return len(text)

    def _builtin_puts(self, args):
        self.write(self.to_c_string(args[0] if args else "") + "\n")
        return 1

    def _builtin_putchar(self, args):
        ch = chr(int(self.number(args[0])))
        self.write(ch)
        return ord(ch)

    def _builtin_getchar(self, args):
        ch = self.stdin.read_char()
        return -1 if ch is None else ord(ch)

    def _builtin_abs(self, args):
        return abs(int(self.number(args[0])))

    def _builtin_fabs(self, args):
        return abs(float(self.number(args[0])))

    def _builtin_sqrt(self, args):
        value = float(self.number(args[0]))
        return math.sqrt(value) if value >= 0 else float('nan')

    def _builtin_pow(self, args):
        try:
            return math.pow(float(self.number(args[0])), float(self.number(args[1])))
        except (OverflowError, ValueError):
            return float('nan')

    def _builtin_floor(self, args):
        return float(math.floor(self.number(args[0])))

    def _builtin_ceil(self, args):
        return float(math.ceil(self.number(args[0])))

    def _builtin_strlen(self, args):
        return len(self.to_c_string(args[0]))

    def _builtin_exit(self, args):
        raise ExitException(int(self.number(args[0])) if args else 0)

    def _scanf(self, nodes):
        if not nodes or nodes[0].type != "StrLiteral":
            raise ProgramError("scanf requires a string literal format")
        fmt = nodes[0].value
        targets = nodes[1:]
        assigned = 0
        ti = 0
        pos = 0
        for m in FORMAT_RE.finditer(fmt):
            literal = fmt[pos:m.start()]
            pos = m.end()
            for ch in literal:
                if ch.isspace():
                    self.stdin.skip_ws()
                elif not self.stdin.at_eof() and self.stdin.text[self.stdin.pos] == ch:
                    self.stdin.pos += 1
                else:
                    return assigned
            conv = m.group(5)
            if conv == '%':
                continue
            if ti >= len(targets):
                raise ProgramError(f"scanf: missing argument for '{m.group(0)}'")
            target = targets[ti]
            ti += 1
            if target.type == "AddrOf":
                target = target.children[0]
            if conv in 'diu':
                value = self.stdin.read_number(True)
            elif conv in 'eEfFgG':
                value = self.stdin.read_number(False)
            elif conv == 'c':
                value = self.stdin.read_char()
                value = None if value is None else ord(value)
            else:  # %s
                word = self.stdin.read_token()
                if word is not None:
                    arr = self._eval(target)
                    if isinstance(arr, list):
                        if len(word) + 1 > len(arr):
                            raise ProgramError(f"scanf: input '{word}' overflows array '{arr.name}'")
                        for i, ch in enumerate(word + '\0'):
                            arr[i] = ord(ch)
                    else:
                        self._assign(target, word)
                    assigned += 1
                    continue
                value = None
            if value is None:
                return assigned if assigned or not self.stdin.at_eof() else -1
            self._assign(target, value)
            assigned += 1
        return assigned

    # ── statements ─────────────────────────────
    def _exec_block(self, node, new_scope=True):
        if new_scope:
            self.push_scope()
        try:
            for child in node.children:
                if child:
                    self._exec_stmt(child)
        finally:
            if new_scope:
                self.pop_scope()

    def _exec_stmt(self, node):
        t = node.type

        if t == "Block":
            self._exec_block(node)

        elif t == "DeclList":
            for child in node.children:
                self._exec_stmt(child)

        elif t == "VarDecl":
            ctype, _, name = node.value.rpartition(' ')
            if node.children:
                init = node.children[0]
                val = self._eval(init.children[0]) if init.type == "InitList" and init.children else \
                    0 if init.type == "InitList" else self._eval(init)
            else:
                val = "" if base_type(ctype) == 'string' else 0
            self.declare(name, val, ctype)

        elif t == "ArrayDecl":
            self._declare_array(node)

        elif t == "IfStmt":
            if self.truthy(self._eval(node.children[0].children[0])):
                self._exec_stmt(node.children[1])
            elif len(node.children) > 2:
                self._exec_stmt(node.children[2].children[0])

        elif t == "WhileStmt":
            while self.truthy(self._eval(node.children[0].children[0])):
                self.tick()
                try:
                    self._exec_stmt(node.children[1])
                except BreakException:
                    break
                except ContinueException:
                    continue

        elif t == "DoWhileStmt":
            while True:
                self.tick()
                try:
                    self._exec_stmt(node.children[0])
                except BreakException:
                    break
                except ContinueException:
                    pass
                if not self.truthy(self._eval(node.children[1].children[0])):
                    break

        elif t == "ForStmt":
            self.push_scope()
            try:
                for init in node.children[0].children:
                    self._exec_stmt(init)
                cond = node.children[1].children
                while not cond or self.truthy(self._eval(cond[0])):
                    self.tick()
                    try:
                        self._exec_stmt(node.children[3])
                    except BreakException:
                        break
                    except ContinueException:
                        pass
                    for upd in node.children[2].children:
                        self._eval(upd)
            finally:
                self.pop_scope()

        elif t == "SwitchStmt":
            value = self._eval(node.children[0].children[0])
            clauses = node.children[1:]
            start = None
            for i, clause in enumerate(clauses):
                if clause.type == "CaseClause" and self._eval(clause.children[0].children[0]) == value:
                    start = i
                    break
            if start is None:
                start = next((i for i, c in enumerate(clauses) if c.type == "DefaultClause"), None)
            if start is not None:
                try:
                    for clause in clauses[start:]:
                        for stmt in clause.children:
                            if stmt.type != "Label":
                                self._exec_stmt(stmt)
                except BreakException:
                    pass

        elif t == "ReturnStmt":
            raise ReturnException(self._eval(node.children[0]) if node.children else 0)

        elif t == "BreakStmt":
            raise BreakException()
        elif t == "ContinueStmt":
            raise ContinueException()

        elif t in ("EmptyStmt", "ReturnType", "Params", "Param", "FuncDef", "FuncDecl"):
            pass

        elif t == "ExprStmt":
            for c in node.children:
                self._eval(c)

        else:
            self._eval(node)

    def _declare_array(self, node):
        ctype, _, name = node.value.rpartition(' ')
        size_node = node.children[0]
        init = node.children[1] if len(node.children) > 1 else None
        elem = base_type(ctype)
        init_values = []
        if init is not None:
            if init.type == "InitList":
                init_values = [self._eval(c) for c in init.children]
            else:
                value = self._eval(init)
                if not isinstance(value, str):
                    raise ProgramError(f"invalid initializer for array '{name}'")
                init_values = [ord(c) for c in value] + [0]
        if size_node.children:
            size = self._eval(size_node.children[0])
            if not isinstance(size, int) or size <= 0:
                raise ProgramError(f"size of array '{name}' must be a positive integer")
            if size > 10_000_000:
                raise ProgramError(f"array '{name}' is too large")
            if len(init_values) > size:
                if init is not None and init.type != "InitList" and len(init_values) == size + 1:
                    init_values = init_values[:size]
                else:
                    raise ProgramError(f"too many initializers for array '{name}'")
        else:
            if init is None:
                raise ProgramError(f"array size missing in '{name}'")
            size = len(init_values)
        default = 0.0 if elem in ('float', 'double') else 0
        items = [self.coerce(v, ctype) for v in init_values] + [default] * (size - len(init_values))
        self.declare(name, CArray(items, ctype, name), ctype + '[]')

    def truthy(self, value):
        if isinstance(value, list):
            return True
        return bool(value)

    # ── lvalues ────────────────────────────────
    def _index_ref(self, node):
        arr = self._eval(node.children[0])
        idx = self._eval(node.children[1])
        if not isinstance(arr, list) and not isinstance(arr, str):
            raise ProgramError("subscripted value is not an array")
        if not isinstance(idx, int):
            raise ProgramError("array subscript is not an integer")
        if idx < 0 or idx >= len(arr):
            name = getattr(arr, 'name', 'array')
            raise ProgramError(f"array index {idx} is out of bounds for '{name}' (size {len(arr)})")
        return arr, idx

    def _assign(self, target, value):
        if target.type == "Identifier":
            return self._set(target.value, value)
        if target.type == "Index":
            arr, idx = self._index_ref(target)
            if isinstance(arr, str):
                raise ProgramError("string literals are read-only")
            arr[idx] = self.coerce(value, getattr(arr, 'elem_type', 'auto'))
            return arr[idx]
        if target.type == "Grouped":
            return self._assign(target.children[0], value)
        raise ProgramError("expression is not assignable")

    # ── expressions ────────────────────────────
    def _eval(self, node):
        if node is None:
            return 0
        t = node.type

        if t == "Literal":
            text = str(node.value)
            try:
                return int(text)
            except ValueError:
                return float(text)
        if t == "StrLiteral":
            return node.value
        if t == "CharLiteral":
            return ord(node.value[0]) if node.value else 0
        if t == "BoolLiteral":
            return 1 if node.value == 'true' else 0
        if t == "Identifier":
            return self._get(node.value)
        if t == "Grouped":
            return self._eval(node.children[0])
        if t == "Index":
            arr, idx = self._index_ref(node)
            value = arr[idx]
            return ord(value) if isinstance(value, str) else value

        if t == "Assignment":
            target, expr = node.children
            value = self._eval(expr)
            if node.value != '=':
                value = self.binop(node.value[:-1], self._eval(target), value)
            return self._assign(target, value)

        if t in ("UnaryOp", "PostfixOp") and node.value in ('++', '--'):
            target = node.children[0]
            old = self._eval(target)
            new = self._assign(target, old + (1 if node.value == '++' else -1))
            return old if t == "PostfixOp" else new

        if t == "UnaryOp":
            v = self._eval(node.children[0])
            if node.value == '-':
                return -self.number(v)
            if node.value == '+':
                return self.number(v)
            if node.value == '!':
                return int(not self.truthy(v))
            if node.value == '~':
                return ~int(self.number(v))
            return v

        if t == "Cast":
            return self.coerce(self._eval(node.children[0]), node.value)

        if t == "SizeOf":
            sizes = {'char': 1, 'bool': 1, 'short': 2, 'int': 4, 'float': 4, 'long': 8, 'double': 8}
            if node.value:
                return 8 if node.value.endswith('*') else sizes.get(base_type(node.value), 4)
            v = self._eval(node.children[0])
            if isinstance(v, list):
                return len(v) * sizes.get(base_type(getattr(v, 'elem_type', 'int')), 4)
            return 8 if isinstance(v, float) else 4

        if t == "AddrOf":
            raise ProgramError("pointers are not supported (only &variable inside scanf)")
        if t == "Deref":
            raise ProgramError("pointer dereference is not supported")

        if t == "BinOp":
            op = node.value
            if op == '&&':
                return int(self.truthy(self._eval(node.children[0])) and
                           self.truthy(self._eval(node.children[1])))
            if op == '||':
                return int(self.truthy(self._eval(node.children[0])) or
                           self.truthy(self._eval(node.children[1])))
            return self.binop(op, self._eval(node.children[0]), self._eval(node.children[1]))

        if t == "Ternary":
            branch = 1 if self.truthy(self._eval(node.children[0])) else 2
            return self._eval(node.children[branch])

        if t == "Comma":
            self._eval(node.children[0])
            return self._eval(node.children[1])

        if t == "FuncCall":
            if node.value == 'scanf' and 'scanf' not in self.functions:
                return self._scanf(node.children)
            args = [self._eval(c) for c in node.children]
            return self._call_func(node.value, args, node.children)

        if t == "InitList":
            raise ProgramError("braced initializer list is only allowed in a declaration")

        raise ProgramError(f"cannot evaluate '{node.value or t}'")

    def binop(self, op, left, right):
        if isinstance(left, str) or isinstance(right, str):
            if op == '+' and isinstance(left, str) and isinstance(right, str):
                return left + right
            if op in ('==', '!='):
                return int((left == right) == (op == '=='))
            if op in ('<', '>', '<=', '>=') and isinstance(left, str) and isinstance(right, str):
                return int({'<': left < right, '>': left > right,
                            '<=': left <= right, '>=': left >= right}[op])
            raise ProgramError(f"invalid operands to binary '{op}' (string)")
        if isinstance(left, list) or isinstance(right, list):
            raise ProgramError(f"invalid operands to binary '{op}' (array)")
        both_int = isinstance(left, int) and isinstance(right, int)
        if op == '+':
            return left + right
        if op == '-':
            return left - right
        if op == '*':
            return left * right
        if op == '/':
            if right == 0:
                if both_int:
                    raise ProgramError("Floating point exception: integer division by zero")
                return math.copysign(math.inf, left) if left else math.nan
            return c_trunc_div(left, right) if both_int else left / right
        if op == '%':
            if not both_int:
                raise ProgramError("invalid operands to binary '%' (operands must be integers)")
            if right == 0:
                raise ProgramError("Floating point exception: modulo by zero")
            return left - right * c_trunc_div(left, right)
        if op in ('<<', '>>', '&', '|', '^'):
            if not both_int:
                raise ProgramError(f"invalid operands to binary '{op}' (operands must be integers)")
            if op == '<<':
                return left << right
            if op == '>>':
                return left >> right
            return {'&': left & right, '|': left | right, '^': left ^ right}[op]
        if op == '<':
            return int(left < right)
        if op == '>':
            return int(left > right)
        if op == '<=':
            return int(left <= right)
        if op == '>=':
            return int(left >= right)
        if op == '==':
            return int(left == right)
        if op == '!=':
            return int(left != right)
        raise ProgramError(f"unsupported operator '{op}'")


def run_interpreter(interp):
    """Run an interpreter and return an Execution result."""
    try:
        exit_code = interp.execute()
        return Execution("success", "".join(interp.output), "", exit_code)
    except ProgramError as e:
        return Execution(e.kind, "".join(interp.output), f"Runtime error: {e}", None)


def simulate_c(tree, stdin=""):
    interp = CASTInterpreter(tree, stdin)
    result = interp.run()
    if not result.strip():
        return "[C simulation] No output produced."
    return result


# ─────────────────────────────────────────────
# Main C Compiler class
# ─────────────────────────────────────────────
class CCompiler(BaseCompiler):
    LANGUAGE = "C"
    RULE = "-"
    lexer_class = CLexer
    parser_class = CParser
    checker_class = CSemanticChecker
    tac_class = CTACGen
    interpreter_class = CASTInterpreter

    def lex(self):
        lexer = self.lexer_class(self.code)
        tokens = lexer.tokenize()
        return tokens, lexer.diagnostics

    def parse(self, tokens):
        parser = self.parser_class(self.prepare_tokens(tokens))
        tree = parser.parse()
        return tree, parser.diagnostics

    def prepare_tokens(self, tokens):
        return tokens

    def check(self, tree):
        return self.checker_class().check(tree)

    def make_tac(self):
        return self.tac_class()

    def parse_table(self):
        return get_c_parse_table()

    def execute(self, tree):
        return run_interpreter(self.interpreter_class(tree, self.stdin))
