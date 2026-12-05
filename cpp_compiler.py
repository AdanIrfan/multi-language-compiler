"""
C++ Compiler Module
Extends the C compiler with: cout/cin streams, getline, std::string,
bool, auto, `using namespace`, `std::` qualified names, namespaces,
classes (parsed and shown in the tree/TAC; objects are not executed)
and templates (parsed only).
"""

from shared import TT, ASTNode, Token, Execution, ProgramError, print_tokens, print_tree, print_parse_table  # noqa: F401
from c_compiler import (
    CLexer, CParser, CTACGen, CSemanticChecker, CASTInterpreter, CCompiler,
    ReturnException, BreakException, ContinueException,  # noqa: F401  (re-exported)
    C_KEYWORDS, TYPE_KEYWORDS, base_type, simulate_c,  # noqa: F401
)

# ─────────────────────────────────────────────
# Additional C++ keywords
# ─────────────────────────────────────────────
CPP_EXTRA_KEYWORDS = {
    'class', 'public', 'private', 'protected', 'new', 'delete', 'this',
    'namespace', 'using', 'template', 'typename', 'virtual', 'override',
    'cout', 'cin', 'endl', 'string', 'bool', 'true', 'false', 'nullptr',
    'try', 'catch', 'throw', 'const', 'auto', 'inline', 'friend', 'operator',
    'std', 'vector', 'map', 'set', 'pair', 'getline', 'cerr',
}

CPP_TYPES = TYPE_KEYWORDS | {'string', 'auto'}
UNSUPPORTED_TYPES = {'vector', 'map', 'set', 'pair'}


# ─────────────────────────────────────────────
# C++ Lexer (inherits C Lexer, adds keywords)
# ─────────────────────────────────────────────
class CppLexer(CLexer):
    KEYWORDS = C_KEYWORDS | CPP_EXTRA_KEYWORDS


def strip_std_qualifiers(tokens):
    """`std::cout` → `cout` for the parser (the token table keeps the original)."""
    out = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.value == 'std' and i + 1 < len(tokens) and tokens[i + 1].type == TT.SCOPE:
            i += 2
            continue
        out.append(tok)
        i += 1
    return out


# ─────────────────────────────────────────────
# C++ Parser (extends CParser with streams, class, namespace)
# ─────────────────────────────────────────────
class CppParser(CParser):
    DECL_TYPES = CPP_TYPES
    CALLABLE_KEYWORDS = CParser.CALLABLE_KEYWORDS | {'getline'}

    def __init__(self, tokens):
        super().__init__(tokens)
        self.class_names = set()

    def parse_top_level(self):
        tok = self.current()
        if tok.type == TT.EOF:
            return None
        if tok.type == TT.KEYWORD:
            if tok.value == 'namespace':
                return self.parse_namespace()
            if tok.value in ('class',) or (tok.value == 'struct' and self.peek(2).type == TT.LBRACE):
                return self.parse_class()
            if tok.value == 'using':
                return self.parse_using()
            if tok.value == 'template':
                return self.parse_template()
        return super().parse_top_level()

    def parse_namespace(self):
        self.advance()
        name = self.consume(TT.IDENT)
        node = ASTNode("Namespace", value=name.value)
        if self.match(TT.LBRACE):
            self.advance()
            body = ASTNode("Block")
            while not self.match(TT.RBRACE) and not self.match(TT.EOF):
                start = self.pos
                item = self.parse_top_level()
                if item:
                    body.children.append(item)
                if self.pos == start:
                    self.advance()
            self.consume(TT.RBRACE)
            node.children.append(body)
        return node

    def parse_class(self):
        self.advance()   # 'class' / 'struct'
        name = self.consume(TT.IDENT)
        self.class_names.add(name.value)
        node = ASTNode("ClassDef", value=name.value)
        if self.match(TT.LBRACE):
            self.advance()
            while not self.match(TT.RBRACE) and not self.match(TT.EOF):
                start = self.pos
                member = self.parse_class_member(name.value)
                if member:
                    node.children.append(member)
                if self.pos == start:
                    self.advance()
            self.consume(TT.RBRACE)
        self.consume(TT.SEMI)
        return node

    def parse_class_member(self, class_name):
        tok = self.current()
        if tok.type == TT.KEYWORD and tok.value in ('public', 'private', 'protected'):
            self.advance()
            self.consume(TT.COLON)
            return ASTNode("AccessSpec", value=tok.value)
        if tok.type == TT.IDENT and tok.value == class_name and self.peek().type == TT.LPAREN:
            name = self.advance()        # constructor
            return self.parse_function(Token(TT.KEYWORD, 'void', name.line), name)
        return self.parse_top_level()

    def parse_using(self):
        self.advance()
        node = ASTNode("UsingDecl")
        while not self.match(TT.SEMI) and not self.match(TT.EOF):
            node.children.append(ASTNode("Token", value=self.advance().value))
        self.consume(TT.SEMI)
        return node

    def parse_template(self):
        self.advance()
        node = ASTNode("Template")
        if self.match(TT.LT):
            self.advance()
            while not self.match(TT.GT) and not self.match(TT.EOF):
                node.children.append(ASTNode("TemplateParam", value=self.advance().value))
            self.consume(TT.GT)
        node.children.append(self.parse_top_level())
        return node

    def parse_statement(self):
        tok = self.current()
        if tok.type == TT.KEYWORD and tok.value in ('cout', 'cerr', 'cin'):
            return self.parse_stream_stmt()
        if tok.type == TT.KEYWORD and tok.value == 'new':
            return self.parse_new_stmt()
        if tok.type == TT.KEYWORD and tok.value in UNSUPPORTED_TYPES:
            self.error(f"'std::{tok.value}' is not supported by this compiler")
            self.skip_to_statement_end()
            return None
        if tok.type == TT.IDENT and tok.value in self.class_names and self.peek().type == TT.IDENT:
            self.error(f"creating objects of class '{tok.value}' is not supported by this compiler")
            self.skip_to_statement_end()
            return None
        return super().parse_statement()

    def parse_stream_stmt(self):
        stream = self.advance()
        node = ASTNode("StreamOp", value=stream.value)
        node.line = stream.line
        op = TT.SHR if stream.value == 'cin' else TT.SHL
        wrong = TT.SHL if op == TT.SHR else TT.SHR
        if not self.match(op):
            self.consume(op)
        while self.match(op) or self.match(wrong):
            if self.match(wrong):
                self.error(f"invalid operator '{self.current().value}' for '{stream.value}'")
            self.advance()
            if stream.value == 'cin':
                target = self.parse_postfix()
                if target.type not in ("Identifier", "Index"):
                    self.error("cin >> requires a variable")
                node.children.append(target)
            else:
                node.children.append(self.parse_additive_operand())
        self.consume(TT.SEMI)
        return node

    def parse_additive_operand(self):
        tok = self.current()
        if tok.type == TT.KEYWORD and tok.value == 'endl':
            self.advance()
            return ASTNode("Endl", value="endl")
        return self.parse_additive()

    def parse_primary(self):
        tok = self.current()
        if tok.type == TT.KEYWORD and tok.value in ('cin', 'cout', 'cerr'):
            self.advance()          # e.g. getline(cin, line)
            node = ASTNode("Identifier", value=tok.value)
            node.line = tok.line
            return node
        return super().parse_primary()

    def parse_new_stmt(self):
        self.advance()
        self.error("'new' (dynamic allocation) is not supported by this compiler")
        self.skip_to_statement_end()
        return None


# ─────────────────────────────────────────────
# Semantic checks
# ─────────────────────────────────────────────
class CppSemanticChecker(CSemanticChecker):
    BUILTINS = CSemanticChecker.BUILTINS | {'getline'}
    PREDEFINED = CSemanticChecker.PREDEFINED | {'cout', 'cin', 'cerr', 'endl', 'nullptr'}

    def collect(self, tree):
        super().collect(tree)

        def walk(node):
            for child in node.children:
                if child.type in ("FuncDef", "FuncDecl"):
                    self.functions.add(child.value)
                    if child.type == "FuncDef":
                        self.functions_defined.add(child.value)
                elif child.type in ("Namespace", "Block", "Template"):
                    walk(child)
        walk(tree)

    def visit(self, node, in_scanf=False):
        if node is None:
            return
        if node.type == "ClassDef":
            # class members are visible inside its methods
            self.scopes.append({c.value.split()[-1] for c in node.children
                                if c.type in ("VarDecl", "ArrayDecl")})
            for child in node.children:
                if child.type == "DeclList":
                    self.scopes[-1].update(d.value.split()[-1] for d in child.children)
            self.visit_children(node)
            self.scopes.pop()
            return
        if node.type in ("UsingDecl", "AccessSpec", "TemplateParam", "Endl"):
            return
        super().visit(node, in_scanf)


# ─────────────────────────────────────────────
# C++ TAC Gen (extends C TAC with cout/cin/class)
# ─────────────────────────────────────────────
class CppTACGen(CTACGen):
    def gen(self, node):
        if node is None:
            return
        t = node.type
        if t == "StreamOp":
            if node.value in ("cout", "cerr"):
                for c in node.children:
                    self.emit("PRINT \"\\n\"" if c.type == "Endl" else f"PRINT {self.gen_expr(c)}")
            else:
                for c in node.children:
                    self.emit(f"READ {self.gen_expr(c)}")
        elif t == "ClassDef":
            self.emit(f"CLASS_BEGIN {node.value}")
            for c in node.children:
                self.gen(c)
            self.emit(f"CLASS_END {node.value}")
        elif t == "Namespace":
            self.emit(f"NAMESPACE_BEGIN {node.value}")
            for c in node.children:
                self.gen(c)
            self.emit(f"NAMESPACE_END {node.value}")
        elif t == "Template":
            for c in node.children:
                if c.type != "TemplateParam":
                    self.gen(c)
        elif t in ("UsingDecl", "AccessSpec", "TemplateParam", "Token"):
            pass  # meta/declarative
        else:
            super().gen(node)

    def gen_expr(self, node):
        if node.type == "Endl":
            return '"\\n"'
        return super().gen_expr(node)


# ─────────────────────────────────────────────
# C++ Parse Table
# ─────────────────────────────────────────────
def get_cpp_parse_table():
    return {
        "Program":      {"int": "TopDecl", "void": "TopDecl", "float": "TopDecl", "class": "ClassDef", "namespace": "NamespaceDef", "using": "UsingDecl", "$": "ε"},
        "TopDecl":      {"int": "Type id FuncOrVar", "void": "Type id (Params) Block", "float": "Type id = Expr ;"},
        "FuncOrVar":    {"(": "( Params ) Block", "=": "= Expr ;", ";": ";"},
        "ClassDef":     {"class": "class id { MemberList } ;"},
        "MemberList":   {"public": "AccessSpec : MemberList", "private": "AccessSpec : MemberList", "int": "TopDecl MemberList", "}": "ε"},
        "AccessSpec":   {"public": "public", "private": "private", "protected": "protected"},
        "NamespaceDef": {"namespace": "namespace id { Program }"},
        "UsingDecl":    {"using": "using namespace id ;"},
        "Stmt":         {"if": "IfStmt", "while": "WhileStmt", "for": "ForStmt", "return": "return Expr ;", "cout": "cout StreamTail ;", "cin": "cin StreamTail ;", "id": "id AssignOrCall", "{": "Block"},
        "StreamTail":   {"<<": "<< Expr StreamTail", ">>": ">> Expr StreamTail", ";": "ε"},
        "IfStmt":       {"if": "if ( Expr ) Stmt ElseClause"},
        "ElseClause":   {"else": "else Stmt", ";": "ε", "}": "ε"},
        "WhileStmt":    {"while": "while ( Expr ) Stmt"},
        "ForStmt":      {"for": "for ( ForInit ; Expr ; Expr ) Stmt"},
        "Expr":         {"id": "id | Literal | ( Expr ) | Expr BinOp Expr"},
    }


# ─────────────────────────────────────────────
# C++ AST Interpreter (reuses the C interpreter,
# adds cout/cin/getline, strings and bool output)
# ─────────────────────────────────────────────
class CppASTInterpreter(CASTInterpreter):
    """Extends the C interpreter with C++-specific nodes (cout, cin, StreamOp)."""

    def _exec_stmt(self, node):
        if node is None:
            return
        t = node.type

        if t == "StreamOp" and node.value in ("cout", "cerr"):
            parts = []
            for child in node.children:
                if child.type == "Endl":
                    parts.append("\n")
                    continue
                parts.append(self.to_stream_text(self._eval(child), child))
            text = "".join(parts)
            if node.value == "cout":
                self.write(text)
            else:
                self.errors.append(text)
            return

        if t == "StreamOp" and node.value == "cin":
            for target in node.children:
                self._read_into(target)
            return

        if t in ("ClassDef", "Namespace", "UsingDecl", "Template",
                 "AccessSpec", "TemplateParam", "Token"):
            return

        super()._exec_stmt(node)

    @property
    def errors(self):
        if not hasattr(self, "_errors"):
            self._errors = []
        return self._errors

    def to_stream_text(self, value, node):
        if isinstance(value, float):
            if value == int(value) and abs(value) < 1e16:
                return str(int(value))
            return f"{value:.6g}"
        if isinstance(value, list):
            if base_type(getattr(value, 'elem_type', '')) == 'char':
                return self.to_c_string(value)
            return f"0x{id(value) & 0xffffff:x}"
        if node.type == "CharLiteral" or self._is_char_expr(node):
            return chr(value) if isinstance(value, int) else str(value)
        return str(value)

    def _is_char_expr(self, node):
        if node.type == "Identifier":
            values, types = self._lookup(node.value)
            return types is not None and base_type(types.get(node.value, '')) == 'char'
        if node.type == "Index":
            arr = self._eval(node.children[0])
            return base_type(getattr(arr, 'elem_type', '')) == 'char'
        return False

    def _target_type(self, target):
        if target.type == "Identifier":
            _, types = self._lookup(target.value)
            if types is None:
                raise ProgramError(f"use of undeclared identifier '{target.value}'")
            return types.get(target.value, 'auto')
        if target.type == "Index":
            return getattr(self._eval(target.children[0]), 'elem_type', 'int')
        return 'auto'

    def _read_into(self, target):
        ctype = base_type(self._target_type(target))
        if ctype == 'string' or ctype == 'auto':
            value = self.stdin.read_token()
        elif ctype == 'char':
            self.stdin.skip_ws()
            ch = self.stdin.read_char()
            value = None if ch is None else ord(ch)
        else:
            value = self.stdin.read_number(ctype not in ('float', 'double'))
        if value is None:
            return False          # like a failed stream: variable is left unchanged
        self._assign(target, value)
        return True

    def _eval(self, node):
        if node is None:
            return 0
        if node.type == "Endl":
            return "\n"
        if node.type == "FuncCall" and node.value == "getline" and "getline" not in self.functions:
            if len(node.children) != 2:
                raise ProgramError("getline expects (cin, string_variable)")
            line = self.stdin.read_line()
            if line is None:
                return 0
            self._assign(node.children[1], line)
            return 1
        return super()._eval(node)

    def _collect_functions(self, node):
        """Collect FuncDef from all scopes including namespaces/classes."""
        if node is None:
            return
        for child in node.children:
            if child is None:
                continue
            if child.type == "FuncDef":
                self.functions[child.value] = child
            elif child.type in ("Namespace", "Program", "Block", "Template"):
                self._collect_functions(child)


def simulate_cpp(tree, stdin=""):
    interp = CppASTInterpreter(tree, stdin)
    result = interp.run()
    if not result.strip():
        return "[C++ simulation] No output produced."
    return result


# ─────────────────────────────────────────────
# Main C++ Compiler class
# ─────────────────────────────────────────────
class CppCompiler(CCompiler):
    LANGUAGE = "C++"
    RULE = "─"
    lexer_class = CppLexer
    parser_class = CppParser
    checker_class = CppSemanticChecker
    tac_class = CppTACGen
    interpreter_class = CppASTInterpreter

    def prepare_tokens(self, tokens):
        return strip_std_qualifiers(tokens)

    def parse_table(self):
        return get_cpp_parse_table()

    def execute(self, tree):
        interp = self.interpreter_class(tree, self.stdin)
        try:
            exit_code = interp.execute()
            return Execution("success", "".join(interp.output), "".join(interp.errors), exit_code)
        except ProgramError as e:
            stderr = "".join(interp.errors) + f"Runtime error: {e}"
            return Execution(e.kind, "".join(interp.output), stderr, None)
