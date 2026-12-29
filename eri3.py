#!/usr/bin/env python3
"""Eri v0.3 — the language built for the AI era: software you can trust.

Superset of Ola v0.2 (Vows, Grants, Examples), plus:
  * DATA     — lists, records, indexing, field access, for-loops,
               and the everyday builtins (push, split, join, keys, ...).
  * GRANT NET — `fetch()` joins pay()/read_file() as a gated power.
  * RECEIPTS — every vow checked and every power used is written into a
               hash-chained receipt log (the ROLLBACK pattern, applied to
               programs). A run can testify about itself, and anyone can
               verify the testimony wasn't rewritten:
                   eri3.py <file.ola> --receipts
                   eri3.py verify <file.ola.receipts.json>

Usage:
  eri3.py <file.ola> [--receipts]   run (examples skipped)
  eri3.py check <file.ola>          run program + examples
  eri3.py verify <receipts.json>    verify a receipt chain
"""
import sys, os, json, hashlib, time, re, math, struct, shutil
import ast, base64, platform
from array import array

import eriid
import erigen

# ---------------------------------------------------------------- errors
class OlaError(Exception):
    pass

# ---------------------------------------------------------------- lexer
KEYWORDS = {"let", "fn", "return", "if", "else", "while", "true", "false",
            "and", "or", "not", "print", "grant", "requires", "ensures",
            "example", "check", "for", "in", "atomic", "budget", "hand", "bridge",
            "session",
            "shape", "where", "import", "lazy", "retain",
            "parallel", "branch"}

class Token:
    def __init__(self, kind, value, line):
        self.kind, self.value, self.line = kind, value, line
    def __repr__(self):
        return f"Token({self.kind}, {self.value!r})"

def tokenize(src):
    toks, i, line = [], 0, 1
    while i < len(src):
        c = src[i]
        if c == "\n":
            toks.append(Token("NEWLINE", "\n", line)); line += 1; i += 1
        elif c in " \t\r":
            i += 1
        elif c == "#":
            while i < len(src) and src[i] != "\n":
                i += 1
        elif c == '"':
            j = i + 1; buf = []
            while j < len(src) and src[j] != '"':
                if src[j] == "\\" and j + 1 < len(src):
                    esc = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
                    buf.append(esc.get(src[j + 1], src[j + 1])); j += 2
                else:
                    buf.append(src[j]); j += 1
            if j >= len(src):
                raise OlaError(f"line {line}: unterminated string")
            toks.append(Token("STRING", "".join(buf), line)); i = j + 1
        elif c == "'":
            # WRITABILITY-006 item 2: single-quoted text, accepted
            # as sugar (owner's ruling, 2026-12-28). A single-quoted
            # literal is a text of any length, tokenized exactly as
            # the double-quoted form (same escapes); the canonical
            # hand is double-quoted — unparse and every sealed or
            # measured rendering emit "..." only. Purely additive:
            # "'" could not appear as code in any earlier program
            # (it faulted here), so no existing program changes.
            j = i + 1; buf = []
            while j < len(src) and src[j] != "'":
                if src[j] == "\\" and j + 1 < len(src):
                    esc = {"n": "\n", "t": "\t", "'": "'", "\\": "\\"}
                    buf.append(esc.get(src[j + 1], src[j + 1])); j += 2
                else:
                    buf.append(src[j]); j += 1
            if j >= len(src):
                raise OlaError(f"line {line}: unterminated string")
            toks.append(Token("STRING", "".join(buf), line)); i = j + 1
        elif c.isdigit():
            j = i
            while j < len(src) and (src[j].isdigit() or src[j] == "."):
                j += 1
            text = src[i:j]
            toks.append(Token("NUMBER", float(text) if "." in text else int(text), line))
            i = j
        elif c.isalpha() or c == "_":
            j = i
            while j < len(src) and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            toks.append(Token("KW" if word in KEYWORDS else "IDENT", word, line))
            i = j
        elif src[i:i + 2] in ("==", "!=", "<=", ">=", "+=", "-=", "//"):
            toks.append(Token("OP", src[i:i + 2], line)); i += 2
        elif c in "+-*/%(){}<>=,;[]:.":
            toks.append(Token("OP", c, line)); i += 1
        else:
            raise OlaError(f"line {line}: unexpected character {c!r}")
    toks.append(Token("EOF", None, line))
    return toks

# ---------------------------------------------------------------- parser
class Parser:
    def __init__(self, toks, known_shapes=None):
        self.toks, self.pos = toks, 0
        # shapes defined by imported modules are known before the
        # importing file is parsed, so `Deal{...}` parses as a shape
        # construction even when Deal lives in another file
        self.shape_names = set(known_shapes or ())
        # WRITABILITY-006 item 1: loop nesting at the point being
        # parsed, for the contextual break/continue claim in
        # parse_stmt. Incremented around while/for bodies, reset
        # to 0 around fn/lambda/example/branch bodies (a function
        # boundary always resets it: loop control belongs to the
        # loop in its own function, never to an outer one).
        self.loop_depth = 0

    def peek(self, ahead=0):
        return self.toks[min(self.pos + ahead, len(self.toks) - 1)]

    def next(self):
        t = self.toks[self.pos]; self.pos += 1; return t

    def at_op(self, *ops):
        t = self.peek()
        return t.kind == "OP" and t.value in ops

    def at_kw(self, *kws):
        t = self.peek()
        return t.kind == "KW" and t.value in kws

    def expect_op(self, op):
        t = self.next()
        if t.kind != "OP" or t.value != op:
            raise OlaError(f"line {t.line}: expected {op!r}, got {t.value!r}")

    def skip_seps(self):
        while self.peek().kind == "NEWLINE" or self.at_op(";"):
            self.next()

    def skip_newlines(self):
        while self.peek().kind == "NEWLINE":
            self.next()

    def parse_program(self):
        stmts = []
        self.skip_seps()
        while self.peek().kind != "EOF":
            stmts.append(self.parse_stmt())
            self.skip_seps()
        return stmts

    def parse_block(self):
        self.expect_op("{")
        stmts = []
        self.skip_seps()
        while not self.at_op("}"):
            if self.peek().kind == "EOF":
                raise OlaError("unterminated block")
            stmts.append(self.parse_stmt())
            self.skip_seps()
        self.expect_op("}")
        return stmts

    def try_lvalue(self):
        """Parse IDENT ( [expr] | .field )* '=' expr, or backtrack."""
        save = self.pos
        try:
            if self.peek().kind != "IDENT":
                return None
            node = ("var", self.next().value)
            while True:
                if self.at_op("["):
                    self.next()
                    idx = self.parse_expr()
                    self.expect_op("]")
                    node = ("index", node, idx)
                elif self.at_op("."):
                    self.next()
                    k = self.next()
                    if k.kind != "IDENT":
                        raise OlaError("expected a field name after '.'")
                    node = ("index", node, ("str", k.value))
                else:
                    break
            if self.at_op("="):
                self.next()
                return (node, self.parse_expr())
            self.pos = save
            return None
        except OlaError:
            self.pos = save
            return None

    def try_multiset(self):
        """TOKEN-DESIGN-PASS-002 F11: IDENT (',' IDENT)+ '=' expr
        (',' expr)* — parallel assignment. Decided by a token
        scan first, so a non-match consumes nothing and a match
        faults in the open (a count mismatch names itself)."""
        i = self.pos
        def tok(j):
            return self.toks[j] if j < len(self.toks) else self.toks[-1]
        if tok(i).kind != "IDENT":
            return None
        names = [tok(i).value]; i += 1
        commas = 0
        while tok(i).kind == "OP" and tok(i).value == "," \
                and tok(i + 1).kind == "IDENT":
            names.append(tok(i + 1).value); i += 2; commas += 1
        if commas == 0 or not (tok(i).kind == "OP" and tok(i).value == "="):
            return None
        self.pos = i + 1
        exprs = [self.parse_expr()]
        while self.at_op(","):
            self.next(); self.skip_newlines()
            exprs.append(self.parse_expr())
        if len(exprs) != len(names):
            raise OlaError(
                f"a parallel assignment binds {len(names)} names "
                f"but {len(exprs)} values were given")
        return ("setmulti", names, exprs)

    def try_augassign(self):
        """TOKEN-DESIGN-PASS-002 F6: target ('+='|'-=') expr, or
        backtrack. Desugars to exactly the longhand: t = t + e."""
        save = self.pos
        try:
            if self.peek().kind != "IDENT":
                return None
            node = ("var", self.next().value)
            while True:
                if self.at_op("["):
                    self.next()
                    idx = self.parse_expr()
                    self.expect_op("]")
                    node = ("index", node, idx)
                elif self.at_op("."):
                    self.next()
                    k = self.next()
                    if k.kind != "IDENT":
                        raise OlaError("expected a field name after '.'")
                    node = ("index", node, ("str", k.value))
                else:
                    break
            if self.at_op("+=", "-="):
                op = self.next().value[0]
                rhs = self.parse_expr()
                return (node, ("binop", op, node, rhs))
            self.pos = save
            return None
        except OlaError:
            self.pos = save
            return None

    def parse_stmt(self):
        if self.at_kw("import"):
            self.next()
            spec = self.next()
            if spec.kind != "STRING":
                raise OlaError(f"line {spec.line}: expected a module "
                               f"path in quotes after 'import'")
            return ("import", spec.value)
        if self.at_kw("let"):
            self.next()
            name = self.next()
            if name.kind != "IDENT":
                raise OlaError(f"line {name.line}: expected a name after 'let'")
            if self.at_op(","):
                # TOKEN-DESIGN-PASS-002 F11: parallel declaration —
                # let a, b = e1, e2. Every right-hand side is parsed
                # here and evaluated before any name is bound (see
                # exec_stmt "letmulti").
                names = [name.value]
                while self.at_op(","):
                    self.next()
                    n = self.next()
                    if n.kind != "IDENT":
                        raise OlaError(f"line {n.line}: expected a name "
                                       f"in a parallel declaration")
                    names.append(n.value)
                self.expect_op("=")
                exprs = [self.parse_expr()]
                while self.at_op(","):
                    self.next(); self.skip_newlines()
                    exprs.append(self.parse_expr())
                if len(exprs) != len(names):
                    raise OlaError(
                        f"line {name.line}: a parallel declaration "
                        f"binds {len(names)} names but {len(exprs)} "
                        f"values were given")
                return ("letmulti", names, exprs)
            self.expect_op("=")
            return ("let", name.value, self.parse_expr())
        if self.at_kw("grant"):
            self.next()
            names = []
            while self.peek().kind == "IDENT" or (self.peek().kind == "KW" and self.peek().value in ("hand", "bridge")):
                names.append(self.next().value)
                if self.at_op(","):
                    self.next()
            if not names:
                raise OlaError("'grant' needs at least one capability name")
            return ("grant", names)
        if self.at_kw("shape"):
            self.next()
            name = self.next()
            if name.kind != "IDENT":
                raise OlaError(f"line {name.line}: expected a shape name")
            self.shape_names.add(name.value)
            self.expect_op("{")
            fields = []
            self.skip_seps()
            while not self.at_op("}"):
                fname = self.next()
                if fname.kind != "IDENT":
                    raise OlaError(f"line {fname.line}: expected a field "
                                   f"name in shape {name.value}")
                self.expect_op(":")
                rule = self.next()
                if rule.kind != "IDENT":
                    raise OlaError(f"line {rule.line}: expected a rule "
                                   f"for field {fname.value}")
                where = None
                if self.at_kw("where"):
                    self.next()
                    where = self.parse_expr()
                fields.append((fname.value, rule.value, where))
                if self.at_op(","):
                    self.next()
                self.skip_seps()
            self.expect_op("}")
            return ("shape", name.value, fields)
        if self.at_kw("atomic"):
            self.next()
            self.skip_newlines()
            return ("atomic", self.parse_block())
        if self.at_kw("budget"):
            self.next()
            cap = self.next()
            if cap.kind != "IDENT" and not (cap.kind == "KW" and cap.value in ("hand", "bridge")):
                raise OlaError(f"line {cap.line}: expected a capability "
                               f"name after 'budget'")
            return ("budget", cap.value, self.parse_expr())
        if self.at_kw("hand"):
            # The testified hand (SPEC §15): a policy declaration,
            # in the declaration family with grant/budget/retain.
            #   hand root <expr>     hand allow <expr>
            #   hand excerpt <expr>
            self.next()
            sub = self.next()
            if sub.kind != "IDENT" or sub.value not in ("root", "allow", "excerpt", "timeout"):
                raise OlaError(f"line {sub.line}: 'hand' declares a policy — hand root \"<path>\", hand allow \"<command>\", hand excerpt <chars> or hand timeout <seconds>")
            return ("hand", sub.value, self.parse_expr())
        if self.at_kw("bridge"):
            # The testified engine bridge (SPEC §16): a policy
            # declaration in the grant/budget/retain family.
            #   bridge root <expr>      bridge excerpt <expr>
            #   bridge engine <name-expr> <path-expr>
            self.next()
            sub = self.next()
            if sub.kind != "IDENT" or sub.value not in ("root", "engine", "excerpt"):
                raise OlaError(f"line {sub.line}: 'bridge' declares a policy — bridge root \"<path>\", bridge engine \"<name>\" \"<path>\" or bridge excerpt <chars>")
            if sub.value == "engine":
                return ("bridge", "engine", self.parse_expr(), self.parse_expr())
            return ("bridge", sub.value, self.parse_expr())
        if self.at_kw("session"):
            # Testified sessions (SPEC §20): a policy declaration
            # in the grant/budget/retain family, riding the hand's
            # policy.   session max <n>        session idle <ms>
            #   session lifetime <seconds>
            self.next()
            sub = self.next()
            if sub.kind != "IDENT" or sub.value not in ("max", "lifetime", "idle"):
                raise OlaError(f"line {sub.line}: 'session' declares a policy — session max <interactions>, session lifetime <seconds> or session idle <milliseconds>")
            return ("session", sub.value, self.parse_expr())
        if self.at_kw("retain"):
            # the Rollback stone (v1.23): a testimony retention
            # rule — 'retain segment S window W'. Fixed word
            # order, like the declaration it is; the values are
            # ordinary expressions, judged when the declaration
            # executes (and pre-run by the checker when literal).
            self.next()
            k1 = self.next()
            if k1.kind != "IDENT" or k1.value != "segment":
                raise OlaError(f"line {k1.line}: 'retain' declares "
                               f"a segment size then a window — "
                               f"retain segment 100 window 500")
            seg = self.parse_expr()
            k2 = self.next()
            if k2.kind != "IDENT" or k2.value != "window":
                raise OlaError(f"line {k2.line}: 'retain' declares "
                               f"a segment size then a window — "
                               f"retain segment 100 window 500")
            win = self.parse_expr()
            return ("retain", seg, win)
        if self.at_kw("print"):
            self.next()
            return ("print", self.parse_expr())
        if self.at_kw("check"):
            self.next()
            return ("check", self.parse_expr())
        if self.at_kw("example"):
            self.next()
            name = self.next()
            if name.kind not in ("STRING", "IDENT"):
                raise OlaError(f"line {name.line}: expected an example name")
            self.skip_newlines()
            save_depth = self.loop_depth
            self.loop_depth = 0
            try:
                ex_body = self.parse_block()
            finally:
                self.loop_depth = save_depth
            return ("example", name.value, ex_body)
        if self.at_kw("return"):
            self.next()
            if self.peek().kind == "NEWLINE" or self.at_op(";", "}"):
                return ("return", None)
            return ("return", self.parse_expr())
        if self.at_kw("if"):
            self.next()
            cond = self.parse_expr()
            self.skip_newlines()
            then = self.parse_block()
            otherwise = None
            save = self.pos
            self.skip_seps()
            if self.at_kw("else"):
                self.next()
                self.skip_newlines()
                if self.at_kw("if"):
                    # TOKEN-DESIGN-PASS-002 F9: an else-if chain is
                    # exactly an if nested in the else block.
                    otherwise = [self.parse_stmt()]
                else:
                    otherwise = self.parse_block()
            else:
                self.pos = save
            return ("if", cond, then, otherwise)
        if self.at_kw("while"):
            self.next()
            cond = self.parse_expr()
            self.skip_newlines()
            self.loop_depth += 1
            try:
                body = self.parse_block()
            finally:
                self.loop_depth -= 1
            return ("while", cond, body)
        if self.at_kw("for"):
            self.next()
            var = self.next()
            if var.kind != "IDENT":
                raise OlaError(f"line {var.line}: expected a name after 'for'")
            if not self.at_kw("in"):
                raise OlaError(f"line {var.line}: expected 'in' in for loop")
            self.next()
            iterable = self.parse_expr()
            self.skip_newlines()
            self.loop_depth += 1
            try:
                body = self.parse_block()
            finally:
                self.loop_depth -= 1
            return ("for", var.value, iterable, body)
        if self.at_kw("fn"):
            self.next()
            name = self.next()
            if name.kind != "IDENT":
                raise OlaError(f"line {name.line}: expected a function name")
            self.expect_op("(")
            params = []
            if not self.at_op(")"):
                while True:
                    p = self.next()
                    if p.kind != "IDENT":
                        raise OlaError(f"line {p.line}: expected a parameter name")
                    params.append(p.value)
                    if self.at_op(","):
                        self.next(); continue
                    break
            self.expect_op(")")
            self.skip_newlines()
            requires = ensures = None
            if self.at_kw("requires"):
                self.next()
                requires = self.parse_expr()
                self.skip_newlines()
            if self.at_kw("ensures"):
                self.next()
                ensures = self.parse_expr()
            self.skip_newlines()
            save_depth = self.loop_depth
            self.loop_depth = 0
            try:
                body = self.parse_block()
            finally:
                self.loop_depth = save_depth
            return ("fn", name.value, params, requires, ensures, body)
        if self.peek().kind == "IDENT" \
                and self.peek().value in ("break", "continue") \
                and self.loop_depth > 0 \
                and (self.peek(1).kind in ("NEWLINE", "EOF")
                     or (self.peek(1).kind == "OP"
                         and self.peek(1).value in (";", "}"))):
            # WRITABILITY-006 item 1: break / continue as real loop
            # statements (owner's ruling, 2026-12-28). Contextual
            # keywords: the claim is only a bare break/continue in
            # statement position inside a loop body — every other
            # use of the words (a let's name, a read, an index, a
            # call) parses exactly as before, so programs that use
            # them as variable names keep working. Outside a loop
            # the words stay ordinary names (an unbound one faults
            # 'undefined name', as before).
            return (self.next().value,)
        lv = self.try_lvalue()
        if lv is not None:
            return ("settarget", lv[0], lv[1])
        ms = self.try_multiset()
        if ms is not None:
            return ms
        aug = self.try_augassign()
        if aug is not None:
            return ("settarget", aug[0], aug[1])
        return ("expr", self.parse_expr())

    def parse_expr(self):
        return self.parse_cond()

    def parse_cond(self):
        # TOKEN-DESIGN-PASS-002 F5: the conditional expression
        # A if C else B — looser than 'or' on every side; the
        # else branch is itself a conditional expression.
        value = self.parse_or()
        if self.at_kw("if"):
            self.next()
            cond = self.parse_or()
            t = self.next()
            if t.kind != "KW" or t.value != "else":
                raise OlaError(
                    f"line {t.line}: a conditional expression is "
                    f"'A if C else B' — the 'else' is missing")
            other = self.parse_cond()
            return ("ifexpr", cond, value, other)
        return value

    def _binop(self, sub, ops, kw_ops=()):
        left = sub()
        while True:
            t = self.peek()
            if (t.kind == "OP" and t.value in ops) or (t.kind == "KW" and t.value in kw_ops):
                op = self.next().value
                self.skip_newlines()
                left = ("binop", op, left, sub())
            else:
                return left

    def parse_or(self):
        return self._binop(self.parse_and, (), ("or",))

    def parse_and(self):
        return self._binop(self.parse_eq, (), ("and",))

    def parse_eq(self):
        return self._binop(self.parse_cmp, ("==", "!="))

    def parse_cmp(self):
        # TOKEN-DESIGN-PASS-002 F8: 'in' / 'not in' ride at
        # comparison precedence, in the same left-associative
        # chain as <, <=, >, >=.
        left = self.parse_term()
        while True:
            t = self.peek()
            if t.kind == "OP" and t.value in ("<", "<=", ">", ">="):
                op = self.next().value
                self.skip_newlines()
                left = ("binop", op, left, self.parse_term())
            elif t.kind == "KW" and t.value == "in":
                self.next()
                self.skip_newlines()
                left = ("binop", "in", left, self.parse_term())
            elif t.kind == "KW" and t.value == "not" \
                    and self.peek(1).kind == "KW" \
                    and self.peek(1).value == "in":
                self.next(); self.next()
                self.skip_newlines()
                left = ("binop", "not in", left, self.parse_term())
            else:
                return left

    def parse_term(self):
        return self._binop(self.parse_factor, ("+", "-"))

    def parse_factor(self):
        return self._binop(self.parse_unary, ("*", "/", "//", "%"))

    def parse_unary(self):
        if self.at_op("-"):
            self.next()
            return ("neg", self.parse_unary())
        if self.at_kw("not"):
            self.next()
            return ("not", self.parse_unary())
        if self.at_kw("lazy"):
            # Render-on-observation (v1.10): `lazy` binds like
            # `not` — it defers the one expression to its right.
            # Defer a compound expression by parenthesizing it:
            # lazy (a + b). See the Lazy class for the semantics.
            self.next()
            self.skip_newlines()
            return ("lazy", self.parse_unary())
        return self.parse_call()

    def parse_call(self):
        expr = self.parse_postfix_target()
        while self.at_op("("):
            self.next()
            args = []
            self.skip_newlines()
            if not self.at_op(")"):
                while True:
                    args.append(self.parse_expr())
                    self.skip_newlines()
                    if self.at_op(","):
                        self.next(); self.skip_newlines(); continue
                    break
            self.expect_op(")")
            expr = ("call", expr, args)
            expr = self.parse_postfix_rest(expr)
        return expr

    def parse_postfix_target(self):
        return self.parse_postfix_rest(self.parse_primary())

    def parse_postfix_rest(self, expr):
        while True:
            if self.at_op("["):
                self.next()
                self.skip_newlines()
                if self.at_op(":"):
                    # TOKEN-DESIGN-PASS-002 F3: slicing — xs[a:b],
                    # xs[a:], xs[:b], xs[:]. A step is a parse
                    # fault (the ':' after a second bound is not
                    # consumed here, so expect_op("]") refuses it).
                    lo = None
                else:
                    first = self.parse_expr()
                    self.skip_newlines()
                    if not self.at_op(":"):
                        self.expect_op("]")
                        expr = ("index", expr, first)
                        continue
                    lo = first
                self.next()  # the ':'
                self.skip_newlines()
                hi = None
                if not self.at_op("]"):
                    hi = self.parse_expr()
                    self.skip_newlines()
                self.expect_op("]")
                expr = ("slice", expr, lo, hi)
            elif self.at_op("."):
                self.next()
                k = self.next()
                if k.kind != "IDENT":
                    raise OlaError(f"line {k.line}: expected a field name after '.'")
                expr = ("index", expr, ("str", k.value))
            else:
                return expr

    def _parse_pairs(self, closer):
        pairs = []
        self.skip_newlines()
        if not self.at_op(closer):
            while True:
                k = self.next()
                if k.kind not in ("IDENT", "STRING"):
                    raise OlaError(f"line {k.line}: expected a field name")
                self.expect_op(":")
                pairs.append((k.value, self.parse_expr()))
                self.skip_newlines()
                if self.at_op(","):
                    self.next(); self.skip_newlines(); continue
                break
        self.expect_op(closer)
        return pairs

    def parse_primary(self):
        t = self.next()
        if t.kind == "KW" and t.value == "parallel":
            # Structured concurrency (SPEC §13): a parallel block
            # is an expression — it evaluates to the list of its
            # branches' results, collected in DECLARED branch
            # order. Branches are lexically scoped: each is a
            # block introduced by `branch`, all are joined before
            # the block's value exists, and no branch can outlive
            # the block. There is no spawn/join surface — a task
            # that is not written inside the block cannot exist.
            self.skip_newlines()
            self.expect_op("{")
            branches = []
            self.skip_seps()
            while not self.at_op("}"):
                if self.peek().kind == "EOF":
                    raise OlaError("unterminated parallel block")
                b = self.next()
                if b.kind != "KW" or b.value != "branch":
                    raise OlaError(
                        f"line {b.line}: a parallel block holds "
                        f"only 'branch' blocks — got {b.value!r}")
                self.skip_newlines()
                save_depth = self.loop_depth
                self.loop_depth = 0
                try:
                    branches.append(self.parse_block())
                finally:
                    self.loop_depth = save_depth
                self.skip_seps()
            self.expect_op("}")
            if not branches:
                raise OlaError("'parallel' needs at least one "
                               "'branch' block")
            return ("parallel", branches)
        if t.kind == "KW" and t.value == "fn":
            # TOKEN-DESIGN-PASS-002 F10: an anonymous function
            # expression — fn(params) { body }. No requires /
            # ensures: vows live on named declarations.
            self.expect_op("(")
            params = []
            if not self.at_op(")"):
                while True:
                    p = self.next()
                    if p.kind != "IDENT":
                        raise OlaError(f"line {p.line}: expected a "
                                       f"parameter name")
                    params.append(p.value)
                    if self.at_op(","):
                        self.next(); continue
                    break
            self.expect_op(")")
            self.skip_newlines()
            save_depth = self.loop_depth
            self.loop_depth = 0
            try:
                body = self.parse_block()
            finally:
                self.loop_depth = save_depth
            return ("lambda", params, body)
        if t.kind == "NUMBER":
            return ("num", t.value)
        if t.kind == "STRING":
            return ("str", t.value)
        if t.kind == "IDENT":
            if t.value in self.shape_names and self.at_op("{"):
                self.next()  # the '{'
                return ("shape_make", t.value, self._parse_pairs("}"))
            return ("var", t.value)
        if t.kind == "KW" and t.value in ("true", "false"):
            return ("bool", t.value == "true")
        if t.kind == "OP" and t.value == "(":
            self.skip_newlines()
            e = self.parse_expr()
            self.skip_newlines()
            self.expect_op(")")
            return e
        if t.kind == "OP" and t.value == "[":
            items = []
            self.skip_newlines()
            if not self.at_op("]"):
                while True:
                    items.append(self.parse_expr())
                    self.skip_newlines()
                    if self.at_op(","):
                        self.next(); self.skip_newlines(); continue
                    break
            self.expect_op("]")
            return ("list", items)
        if t.kind == "OP" and t.value == "{":
            return ("record", self._parse_pairs("}"))
        raise OlaError(f"line {t.line}: unexpected token {t.value!r}")

# ---------------------------------------------------------------- unparse
def unparse(node):
    kind = node[0]
    if kind == "num": return fmt(node[1])
    if kind == "str": return '"' + node[1] + '"'
    if kind == "bool": return "true" if node[1] else "false"
    if kind == "var": return node[1]
    if kind == "neg": return "-" + unparse(node[1])
    if kind == "not": return "not " + unparse(node[1])
    if kind == "lazy": return "lazy " + unparse(node[1])
    if kind == "binop": return f"{unparse(node[2])} {node[1]} {unparse(node[3])}"
    if kind == "call":
        return (unparse(node[1]) + "("
                + ", ".join(unparse(a) for a in node[2]) + ")")
    if kind == "index": return unparse(node[1]) + "[...]"
    if kind == "slice":
        lo = unparse(node[2]) if node[2] is not None else ""
        hi = unparse(node[3]) if node[3] is not None else ""
        return f"{unparse(node[1])}[{lo}:{hi}]"
    if kind == "ifexpr":
        return (f"{unparse(node[2])} if {unparse(node[1])} "
                f"else {unparse(node[3])}")
    if kind == "lambda": return "fn(...) {...}"
    if kind == "list": return "[...]"
    if kind == "record": return "{...}"
    return "?"

# ---------------------------------------------------------------- modules
# Libraries (v1.8): a program grows by importing modules —
#
#     import "std/text"        # the standard library
#     import "helpers/util"    # a local file, util.eri, beside the program
#
# and then names what it borrowed with the module's name:
# text.shout("hi"). One import form, module-qualified access — the
# grammar stays small enough for an AI author to hold whole.
#
# A module is an .eri file (pre-rename libraries: .ola) holding ONLY
# definitions (fn / shape /
# let / example) and its own imports — never a main program, never
# grants (the importing program grants; a library asks for nothing).
# Its definitions are renamed into the importer's namespace
# (text.shout becomes text__shout under the hood), its shapes keep
# their plain names (shape names are global; two modules exporting
# the same shape name is a load fault), and a module is loaded once
# per program however many paths reach it.
#
# THE OLA DIFFERENCE — a module proves itself at import. When a
# module is imported, its own `example` blocks run (in run mode and
# check mode alike, in the interpreter and in compiled code, at the
# same point in the program, so receipts stay identical across
# implementations). A module whose examples fail is REFUSED — the
# import raises before the program goes any further, naming the
# module and the failure. A library that cannot pass its own
# examples does not get to be part of anyone's program.

STDLIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "std")
_IMPORT_RE = re.compile(r'^\s*import\s+"([^"]+)"', re.M)

class _Module:
    def __init__(self, spec, alias, path):
        self.spec, self.alias, self.path = spec, alias, path
        self.names = set()    # top-level fn/let names it defines
        self.imports = {}     # alias -> _Module (its own imports)
        self.program = None   # parsed statements, unexpanded

def _module_alias(spec):
    base = spec.rstrip("/").split("/")[-1]
    alias = re.sub(r"[^A-Za-z0-9_]", "_", base)
    if not alias or alias[0].isdigit():
        alias = "_" + alias
    return alias

# ------------------------------------------------------------ capsule
# REPAIR-INVENTORY-003 (2.9.5) — the execution capsule. A
# --capsule run is a checked run whose every code load, at
# every epoch, is served from a verified materialization of
# the gate-verified trees: the capsule. REPAIR-INVENTORY-002
# demonstrated that under 2.9.3 the bytes a checked run
# executes can differ from the inventory its receipt seals —
# the divergence entering between the gate's recomputation
# and the load, including by the executing program's own
# file powers (its S2 construction leaves no trace at all
# once the tree is restored). The capsule closes that window
# by construction: materialize the verified trees, verify
# the materialization before use, root the checker, the
# parser, the bindings and the call-time loads in it and
# nowhere else, refuse writes into it by name, digest-check
# call-time loads at load time, and re-verify the whole
# capsule before the receipt seals. The enforcement is this
# toolchain's own loader and file-power layer — in-process,
# not an OS guarantee (charter §4.2). Threat model
# eri-capsule-tm-1 (charter §3): a same-authority process
# mutating the tree or the capsule, and the program itself
# through its granted powers; outside it, named in the
# charter. Every hook below is inert unless
# RUNTIME["capsule"] is set, so non-capsule runs are
# untouched; the checker subprocess learns the mode from
# ERI_CAPSULE_MODE, and only for the std/ posture.
#
# REPAIR-INVENTORY-004 (2.9.7) — authenticated capsule
# identity, under eri-capsule-tm-2. The supplement to 003
# established the boundary the capsule could not cross:
# the materialization manifest is anchored by nothing
# outside the capsule, so a consistent rewrite of live
# tree, capsule, and manifest together is indistinguishable
# from a genuinely authored history in the sealed record.
# This repair anchors the manifest: its identity (a single
# digest of the complete manifest map) is authenticated
# against a commitment held outside the run's writable
# boundary (a signature by a separately held key, or an
# anchor in a witnessed STRATA store), the identity and
# the commitment are sealed into the receipt's capsule
# terms, non-regular files are refused by name in capsule
# mode, and the load paths are single-read — the bytes
# digest-checked are the bytes executed, on the tree path,
# the call-time paths, and the bindings-time re-reads.
# The commitment holder is a named component of tm-2 with
# a named custody position; the claims a run may make name
# the custody class its commitment was demonstrated under.
# tm-3 (REPAIR-HOST-REGISTRATION-001, under the owner's
# §4.4 ruling) redraws the host-module boundary: a host
# module is screened against its registration — by
# placement inside the toolchain's tree, or by a
# registration record presented out-of-band — before any
# import, and an unregistered or mismatched module
# refuses by name (HOST_REGISTRATION_REFUSED) with the
# refusal stating that it was not imported and did not
# run. Custody for registrations is SAME-OPERATOR; the
# record's authority is its placement.

CAPSULE_THREAT_MODEL = "eri-capsule-tm-3"
CAPSULE_REFUSAL_CLASSES = (
    "CAPSULE_DIGEST_DISAGREES", "CAPSULE_LINK_ESCAPES",
    "CAPSULE_LOAD_DIGEST_DISAGREES", "CAPSULE_LOAD_OUTSIDE",
    "CAPSULE_LOAD_REFUSED", "CAPSULE_NO_LOCKFILE",
    "CAPSULE_HOST_TABLE_REFUSED", "CAPSULE_STD_REFUSED",
    "CAPSULE_VM_REFUSED", "CAPSULE_WRITE_REFUSED",
    "CAPSULE_COMMITMENT_DISAGREES",
    "CAPSULE_COMMITMENT_MISSING",
    "CAPSULE_COMMITMENT_UNAVAILABLE",
    "CAPSULE_NONREGULAR_REFUSED")


# ------------------------------------------------- 004: anchor
# Authenticated capsule identity (REPAIR-INVENTORY-004).
# The helpers below implement the freeze's mechanism
# contract: the manifest identity (§3.1), the commitment
# seam (§3.2/§3.3/§3.7), and the non-regular disposition
# (§3.5). They are inert unless a capsule run configures an
# anchor (ERI_CAPSULE_ANCHOR) or a commitment record stands
# beside the capsule; the disposition walk runs on every
# capsule verify, anchored or not.

CAPSULE_COMMITMENT_DOMAIN = "eri-capsule-commitment-1:"


def _capsule_type_name(mode):
    import stat as _stat
    for name, pred in (("fifo", _stat.S_ISFIFO),
                       ("socket", _stat.S_ISSOCK),
                       ("block device", _stat.S_ISBLK),
                       ("character device", _stat.S_ISCHR),
                       ("directory", _stat.S_ISDIR),
                       ("symlink", _stat.S_ISLNK),
                       ("regular file", _stat.S_ISREG)):
        if pred(mode):
            return name
    return "unknown type"


def _capsule_assert_regular_tree(root):
    """The §5 disposition walk, over lstat only — it reads
    nothing, so it can run before any byte of the capsule is
    trusted. Every file the capsule holds must be a regular
    file, or a symlink whose target stays inside the capsule
    and is itself a regular file (a directory link inside
    the capsule is an escape or a non-regular target: the
    materialization dereferences directory links, so a
    verified capsule holds none). Anything else refuses by
    name before it can be read, served, or block a read."""
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            rel = os.path.relpath(p, root)
            st = os.lstat(p)
            if os.path.islink(p):
                tgt = os.path.realpath(p)
                if tgt != root and not tgt.startswith(
                        root + os.sep):
                    raise OlaError(
                        f"CAPSULE_LINK_ESCAPES — the link "
                        f"'{rel}' inside the capsule resolves "
                        f"outside it; capsule mode refuses the "
                        f"tree by name (REPAIR-INVENTORY-004)")
                if not os.path.isfile(tgt):
                    raise OlaError(
                        f"CAPSULE_NONREGULAR_REFUSED — the "
                        f"link '{rel}' inside the capsule "
                        f"resolves to a "
                        f"{_capsule_type_name(os.lstat(tgt).st_mode)}"
                        f"; capsule mode does not serve it "
                        f"(REPAIR-INVENTORY-004, disposition "
                        f"table)")
                continue
            if name in dirnames:
                continue
            if not os.path.isfile(p):
                raise OlaError(
                    f"CAPSULE_NONREGULAR_REFUSED — "
                    f"'{rel}' inside the capsule is a "
                    f"{_capsule_type_name(st.st_mode)}; "
                    f"capsule mode serves regular files "
                    f"only and refuses this by name "
                    f"(REPAIR-INVENTORY-004, disposition "
                    f"table)")


def _capsule_manifest_identity(man):
    """The manifest identity: SHA-256 over the canonical
    serialization of the complete manifest map (sorted
    keys, tight separators — an injective form for this
    map type, fixed at the 004 freeze)."""
    canon = json.dumps(man, sort_keys=True,
                       separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _capsule_anchor_config():
    """The commitment seam's configuration, from the
    environment (§3.7 of the freeze). Returns None when no
    anchor is configured (unanchored capsule mode), else a
    dict naming the form and its machinery. A form named
    without its machinery is a misconfiguration the run
    refuses by name, never a silent fall-back to
    unanchored."""
    form = os.environ.get("ERI_CAPSULE_ANCHOR")
    if not form:
        return None
    if form not in ("signature", "strata", "pin"):
        raise OlaError(
            f"CAPSULE_COMMITMENT_UNAVAILABLE — "
            f"ERI_CAPSULE_ANCHOR names '{form}', which is "
            f"not a commitment form this toolchain knows "
            f"(signature | strata | pin); the run is "
            f"refused rather than proceed unanchored "
            f"(REPAIR-INVENTORY-004)")
    cfg = {"form": form,
           "commit_cmd": os.environ.get(
               "ERI_CAPSULE_COMMIT_CMD"),
           "verify_cmd": os.environ.get(
               "ERI_CAPSULE_VERIFY_CMD"),
           "pubkey_path": os.environ.get(
               "ERI_CAPSULE_COMMIT_PUBKEY")}
    if form == "signature" and not cfg["pubkey_path"]:
        raise OlaError(
            "CAPSULE_COMMITMENT_UNAVAILABLE — the "
            "signature commitment form needs the pinned "
            "commitment public key (ERI_CAPSULE_COMMIT_PUBKEY)"
            "; without the pin there is nothing to "
            "authenticate against, and the run is refused "
            "rather than proceed unanchored "
            "(REPAIR-INVENTORY-004)")
    if form == "strata" and not cfg["verify_cmd"]:
        raise OlaError(
            "CAPSULE_COMMITMENT_UNAVAILABLE — the strata "
            "commitment form needs its verify command "
            "(ERI_CAPSULE_VERIFY_CMD) to cross-check the "
            "anchor at authentication time; the run is "
            "refused rather than proceed unanchored "
            "(REPAIR-INVENTORY-004)")
    return cfg


def _capsule_commitment_path(root):
    """The commitment record stands beside the capsule root
    in the store directory — never inside the capsule, whose
    manifest is the record's subject, not its container."""
    return root + ".commitment.json"


def _capsule_pinned_key(cfg):
    """The run-side trust root for the signature form: the
    commitment public key the operator pinned out-of-band.
    Returns (raw public key bytes, key_id)."""
    try:
        with open(cfg["pubkey_path"]) as f:
            pk = bytes.fromhex(f.read().strip())
    except (OSError, ValueError) as e:
        raise OlaError(
            f"CAPSULE_COMMITMENT_UNAVAILABLE — the pinned "
            f"commitment public key at "
            f"{cfg['pubkey_path']} cannot be read ({e}); "
            f"the run is refused (REPAIR-INVENTORY-004)")
    if len(pk) != 32:
        raise OlaError(
            "CAPSULE_COMMITMENT_UNAVAILABLE — the pinned "
            "commitment public key is not a 32-byte Ed25519 "
            "key; the run is refused (REPAIR-INVENTORY-004)")
    return pk, hashlib.sha256(pk).hexdigest()


def _capsule_check_commitment_record(rec, identity, cfg,
                                       rec_path):
    """Validate a commitment record against the manifest
    identity as it stands and the pinned trust root. Any
    defect refuses CAPSULE_COMMITMENT_DISAGREES: the record
    as presented does not authenticate this manifest.
    Returns the commitment terms the receipt will carry.
    `rec_path` is where the record stands on disk (the
    strata verify command cross-checks the record at that
    path against the anchor and its witness)."""
    if not isinstance(rec, dict):
        raise OlaError(
            "CAPSULE_COMMITMENT_DISAGREES — the commitment "
            "record is not a commitment object; it does not "
            "authenticate this capsule "
            "(REPAIR-INVENTORY-004)")
    if rec.get("manifest_identity") != identity:
        raise OlaError(
            "CAPSULE_COMMITMENT_DISAGREES — the commitment "
            f"record names manifest identity "
            f"{rec.get('manifest_identity')}, but the "
            f"capsule's manifest as it stands recomputes "
            f"to {identity}; the commitment is not this "
            f"capsule's (REPAIR-INVENTORY-004)")
    form = cfg["form"]
    if form == "signature":
        pk, key_id = _capsule_pinned_key(cfg)
        if rec.get("form") != "eri-capsule-commitment-1" \
                or rec.get("key_id") != key_id:
            raise OlaError(
                "CAPSULE_COMMITMENT_DISAGREES — the "
                "commitment record is not a signature by "
                "the pinned commitment key (its key_id is "
                f"{rec.get('key_id')}, the pinned key is "
                f"{key_id}); a commitment under any other "
                f"key is a different commitment "
                f"(REPAIR-INVENTORY-004)")
        try:
            sig = bytes.fromhex(rec.get("signature") or "")
        except ValueError:
            sig = b""
        deg = eriid.degenerate_signature(sig, pk) \
            if len(sig) == 64 else "signature_malformed"
        if deg is not None:
            raise OlaError(
                f"CAPSULE_COMMITMENT_DISAGREES — the "
                f"commitment signature is degenerate "
                f"({deg}); it authenticates nothing "
                f"(REPAIR-INVENTORY-004)")
        msg = (CAPSULE_COMMITMENT_DOMAIN
               + identity).encode("utf-8")
        if not eriid.checkvalid(sig, msg, pk):
            raise OlaError(
                "CAPSULE_COMMITMENT_DISAGREES — the "
                "commitment signature does not verify over "
                "this capsule's manifest identity under the "
                "pinned commitment key "
                "(REPAIR-INVENTORY-004)")
        return {"form": "signature",
                "key_id": rec["key_id"],
                "signature": rec["signature"],
                "custody": rec.get("custody"),
                "holder": rec.get("holder")}
    if form == "strata":
        proof = rec.get("proof") or {}
        if rec.get("form") != "eri-capsule-anchor-1" \
                or not proof.get("signer") \
                or not proof.get("head"):
            raise OlaError(
                "CAPSULE_COMMITMENT_DISAGREES — the "
                "commitment record carries no anchor proof "
                "(store signer + witnessed head) for this "
                "capsule (REPAIR-INVENTORY-004)")
        import subprocess as _sp
        try:
            proc = _sp.run(
                cfg["verify_cmd"].split()
                + [rec_path, identity],
                capture_output=True, text=True, timeout=120)
        except (OSError, _sp.SubprocessError) as e:
            raise OlaError(
                f"CAPSULE_COMMITMENT_UNAVAILABLE — the "
                f"anchor verify command could not run "
                f"({e}); the run is refused "
                f"(REPAIR-INVENTORY-004)")
        if proc.returncode != 0:
            raise OlaError(
                "CAPSULE_COMMITMENT_DISAGREES — the anchor "
                "cross-check refuses this capsule: "
                + (proc.stdout.strip().splitlines()
                   or ["anchor disagreement"])[-1]
                + " (REPAIR-INVENTORY-004)")
        return {"form": "strata-anchor",
                "signer": proof.get("signer"),
                "entries": proof.get("entries"),
                "signed_through": proof.get("signed_through"),
                "head": proof.get("head"),
                "custody": rec.get("custody"),
                "holder": rec.get("holder")}
    return {"form": "consumer-pin"}


def _capsule_read_commitment(root):
    """The commitment record beside the capsule, or None.
    A record that cannot be read or parsed is a record that
    does not authenticate: CAPSULE_COMMITMENT_DISAGREES."""
    p = _capsule_commitment_path(root)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "rb") as f:
            return json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise OlaError(
            f"CAPSULE_COMMITMENT_DISAGREES — the commitment "
            f"record beside the capsule cannot be read "
            f"({e}); it does not authenticate this capsule "
            f"(REPAIR-INVENTORY-004)")


def _capsule_authenticate(root, cfg, identity=None):
    """Authenticate the capsule's manifest against its
    commitment, before any epoch reads from the capsule.
    Returns the commitment terms for the receipt, or None
    in the pin configuration (no run-time authentication —
    detection at judgment is that form's chartered nature).
    A capsule with no record under a form that requires one
    refuses CAPSULE_COMMITMENT_MISSING."""
    if identity is None:
        identity = _capsule_manifest_identity(
            _capsule_manifest(root))
    if cfg["form"] == "pin":
        return None
    rec = _capsule_read_commitment(root)
    if rec is None:
        raise OlaError(
            "CAPSULE_COMMITMENT_MISSING — this capsule "
            "stands under no commitment: no commitment "
            "record stands beside it, and a run does not "
            "commit a capsule it merely found. Commit it "
            "by the operator's act (eri run --capsule "
            "--capsule-commit) or remove the capsule store "
            "to re-materialize (REPAIR-INVENTORY-004)")
    return _capsule_check_commitment_record(
        rec, identity, cfg, _capsule_commitment_path(root))


def _capsule_obtain_commitment(root, cfg, identity):
    """Make a commitment for a capsule this process
    materialized (or that the operator's --capsule-commit
    act presents after verify-before-use): invoke the
    configured commitment command with the manifest path
    and the identity; the returned record is validated
    before it is stored — a record that does not
    authenticate is never written down as one."""
    if cfg["form"] == "pin":
        return None
    if not cfg["commit_cmd"]:
        raise OlaError(
            "CAPSULE_COMMITMENT_UNAVAILABLE — no commitment "
            "command is configured (ERI_CAPSULE_COMMIT_CMD)"
            ", so no commitment can be made for this "
            "capsule; the run is refused rather than "
            "proceed unanchored (REPAIR-INVENTORY-004)")
    import subprocess as _sp
    man_path = os.path.join(root, "capsule-manifest.json")
    try:
        proc = _sp.run(
            cfg["commit_cmd"].split() + [man_path, identity],
            capture_output=True, text=True, timeout=180)
    except (OSError, _sp.SubprocessError) as e:
        raise OlaError(
            f"CAPSULE_COMMITMENT_UNAVAILABLE — the "
            f"commitment command could not run ({e}); no "
            f"commitment was made (REPAIR-INVENTORY-004)")
    if proc.returncode != 0:
        raise OlaError(
            "CAPSULE_COMMITMENT_UNAVAILABLE — the "
            "commitment command refused or failed (exit "
            f"{proc.returncode}: "
            f"{proc.stderr.strip()[:200]}); no commitment "
            f"was made (REPAIR-INVENTORY-004)")
    try:
        rec = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise OlaError(
            "CAPSULE_COMMITMENT_UNAVAILABLE — the "
            "commitment command returned no readable "
            "commitment record; no commitment was made "
            "(REPAIR-INVENTORY-004)")
    # the record is staged at a scratch path, validated
    # there (the strata form's cross-check reads it), and
    # only then moved beside the capsule: a record that
    # does not authenticate is never written down as one
    final_path = _capsule_commitment_path(root)
    tmp_path = final_path + f".tmp-{os.getpid()}"
    with open(tmp_path, "w") as f:
        f.write(json.dumps(rec, sort_keys=True, indent=1)
                + "\n")
    try:
        terms = _capsule_check_commitment_record(
            rec, identity, cfg, tmp_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
    os.rename(tmp_path, final_path)
    return terms


def _capsule_check_bytes(path, data, what):
    cap = RUNTIME["capsule"]
    want = cap["manifest"].get(os.path.abspath(path))
    if want is None or hashlib.sha256(data).hexdigest() != want:
        raise OlaError(
            f"CAPSULE_LOAD_DIGEST_DISAGREES — {what} no longer "
            f"recomputes to the digest the capsule was "
            f"verified under; the load is refused "
            f"(REPAIR-INVENTORY-003)")


def _capsule_translate(path):
    """The capsule counterpart of a resolved path, or a named
    refusal. A path already inside the capsule stands; a path
    under the lockdir translates to its counterpart; anything
    else is a load the capsule cannot serve."""
    cap = RUNTIME["capsule"]
    ap = os.path.abspath(path)
    root = cap["root"]
    if ap == root or ap.startswith(root + os.sep):
        return ap
    lockdir = cap["lockdir"]
    if ap.startswith(lockdir + os.sep):
        cand = os.path.join(root, os.path.relpath(ap, lockdir))
        if os.path.exists(cand):
            return cand
    raise OlaError(
        f"CAPSULE_LOAD_OUTSIDE — '{path}' resolves outside "
        f"the execution capsule; capsule mode serves loads "
        f"from the capsule only (REPAIR-INVENTORY-003)")


def _capsule_calltime_path(path, what):
    """Confine a call-time importlib load (the STRATA module,
    the replication module) to the capsule, digest-checked
    at load time (charter §4.1.5). Outside capsule mode
    this is the identity."""
    cand, _data = _capsule_calltime_bytes(path, what)
    return cand


def _capsule_calltime_bytes(path, what):
    """The confinement above, returning the checked bytes
    as well as the confined path. REPAIR-INVENTORY-004
    (objective 4): the call-time loaders execute the module
    from THIS byte string — the one whose digest was just
    checked — and never re-read the path, so no second,
    unprotected read stands between the check and the
    execution."""
    if RUNTIME.get("capsule") is None:
        return path, None
    cap = RUNTIME["capsule"]
    ap = os.path.abspath(path)
    root, lockdir = cap["root"], cap["lockdir"]
    if ap.startswith(root + os.sep):
        cand = ap
    elif ap.startswith(lockdir + os.sep):
        cand = os.path.join(root, os.path.relpath(ap, lockdir))
    else:
        raise OlaError(
            f"CAPSULE_LOAD_REFUSED — {what} resolves outside "
            f"every locked tree ({path}); capsule mode "
            f"refuses the load and discloses the refusal "
            f"class in the receipt's terms "
            f"(REPAIR-INVENTORY-003, coverage paths 4–5)")
    if not os.path.exists(cand):
        raise OlaError(
            f"CAPSULE_LOAD_REFUSED — {what} is not in the "
            f"capsule ({path}); capsule mode refuses the "
            f"load (REPAIR-INVENTORY-003, coverage paths 4–5)")
    with open(cand, "rb") as f:
        data = f.read()
    _capsule_check_bytes(cand, data, what)
    return cand, data


class _CapsuleBytesLoader:
    """An importlib loader that executes exactly the byte
    string it was handed — the digest-checked bytes of a
    capsule call-time load (REPAIR-INVENTORY-004). It reads
    nothing from the filesystem: there is no second read
    for an attacker to interpose on."""

    def __init__(self, data, filename):
        self._data = data
        self._filename = filename

    def create_module(self, spec):
        return None

    def exec_module(self, mod):
        code = compile(self._data, self._filename, "exec")
        exec(code, mod.__dict__)


def _calltime_module(name, path, what):
    """Load a call-time module (the STRATA module, the
    replication module). Outside capsule mode this is the
    standing importlib load, unchanged. In capsule mode the
    module is confined and digest-checked by
    _capsule_calltime_bytes and executed from the checked
    bytes themselves (REPAIR-INVENTORY-004, objective 4)."""
    import importlib.util
    if RUNTIME.get("capsule") is None:
        spec = importlib.util.spec_from_file_location(
            name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    cand, data = _capsule_calltime_bytes(path, what)
    loader = _CapsuleBytesLoader(data, cand)
    spec = importlib.util.spec_from_file_location(
        name, cand, loader=loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _capsule_refuse_write(path):
    """Charter §4.1.4: for the duration of a capsule run the
    runtime's file powers refuse any write whose target
    resolves inside the capsule, by name."""
    cap = RUNTIME.get("capsule")
    if cap is None:
        return
    root = os.path.realpath(cap["root"])
    ap = os.path.realpath(path)
    if ap == root or ap.startswith(root + os.sep):
        raise OlaError(
            f"CAPSULE_WRITE_REFUSED — '{path}' resolves "
            f"inside the execution capsule; a capsule run's "
            f"file powers do not write the verified tree "
            f"(REPAIR-INVENTORY-003)")


def _capsule_copy_tree(src_dir, dst_dir, pkg_real, rel_base,
                       ancestors):
    os.makedirs(dst_dir, exist_ok=True)
    for name in sorted(os.listdir(src_dir)):
        s = os.path.join(src_dir, name)
        d = os.path.join(dst_dir, name)
        rel = os.path.join(rel_base, name) if rel_base else name
        if os.path.islink(s) and os.path.isdir(s):
            tgt = os.path.realpath(s)
            if tgt in ancestors:
                raise OlaError(
                    f"CAPSULE_LINK_ESCAPES — the directory "
                    f"link '{rel}' inside the package loops; "
                    f"capsule mode refuses the tree by name")
            _capsule_copy_tree(s, d, pkg_real, rel,
                               ancestors | {tgt})
        elif os.path.isdir(s):
            _capsule_copy_tree(
                s, d, pkg_real, rel,
                ancestors | {os.path.realpath(s)})
        elif os.path.islink(s):
            resolved = os.path.realpath(s)
            if resolved == pkg_real or resolved.startswith(
                    pkg_real + os.sep):
                if not os.path.isfile(resolved):
                    raise OlaError(
                        f"CAPSULE_NONREGULAR_REFUSED — the "
                        f"file link '{rel}' inside the "
                        f"package resolves to a "
                        f"{_capsule_type_name(os.lstat(resolved).st_mode)}"
                        f"; the target's type governs, and "
                        f"capsule mode serves regular files "
                        f"only (REPAIR-INVENTORY-004, "
                        f"disposition table)")
                os.symlink(os.readlink(s), d)
            else:
                raise OlaError(
                    f"CAPSULE_LINK_ESCAPES — the file link "
                    f"'{rel}' inside the package points "
                    f"outside it; capsule mode refuses the "
                    f"tree by name (REPAIR-INVENTORY-003)")
        else:
            if not os.path.isfile(s):
                raise OlaError(
                    f"CAPSULE_NONREGULAR_REFUSED — "
                    f"'{rel}' inside the package is a "
                    f"{_capsule_type_name(os.lstat(s).st_mode)}"
                    f"; capsule mode serves regular files "
                    f"only and refuses this by name "
                    f"(REPAIR-INVENTORY-004, disposition "
                    f"table)")
            with open(s, "rb") as f:
                data = f.read()
            with open(d, "wb") as f:
                f.write(data)


def _capsule_materialize(root, lockdir, path, src, pkgs):
    """Build the capsule at `root` (a fresh directory): each
    locked package tree copied entire (directory links
    dereferenced, in-package file links preserved), every
    loose *.eri / *.ola under the lockdir copied at its
    relative path, the lockfile copied in so the capsule root is
    itself a judgeable tree, and the entry program written
    from the exact source bytes this run executes — never
    re-read from disk."""
    os.makedirs(root)
    with open(os.path.join(lockdir, "eri.lock.json"),
              "rb") as f:
        lock_bytes = f.read()
    with open(os.path.join(root, "eri.lock.json"), "wb") as f:
        f.write(lock_bytes)
    for name in sorted(pkgs):
        live = os.path.join(lockdir, name)
        _capsule_copy_tree(live, os.path.join(root, name),
                           os.path.realpath(live), "",
                           {os.path.realpath(live)})
    entry_base = os.path.basename(path)
    for dirpath, dirnames, filenames in os.walk(lockdir):
        rel_dir = os.path.relpath(dirpath, lockdir)
        keep = []
        for d in dirnames:
            if rel_dir == "." and (d == ".eri-capsule"
                                   or d in pkgs):
                continue
            keep.append(d)
        dirnames[:] = keep
        for fn in sorted(filenames):
            # REPAIR-CAPSULE-LOOSE-ERI-001: the loose
            # surface serves .eri modules on the same
            # terms as .ola; when both names stand, the
            # resolver's precedence (.eri first) decides
            # the load, exactly as outside capsule mode
            if not (fn.endswith(".eri")
                    or fn.endswith(".ola")):
                continue
            rel = fn if rel_dir == "." else os.path.join(
                rel_dir, fn)
            if rel == entry_base:
                continue
            s = os.path.join(dirpath, fn)
            d = os.path.join(root, rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            # REPAIR-INVENTORY-004 (§5 disposition): the
            # loose surface serves regular files only. A
            # link's target governs — it must stand inside
            # the program's tree and be a regular file —
            # and any other type refuses by name here,
            # before a byte of it is read (the as-built
            # code read a FIFO loose module as a stream,
            # which is the supplement's S4 surface)
            if os.path.islink(s):
                tgt = os.path.realpath(s)
                lock_real = os.path.realpath(lockdir)
                if tgt != lock_real and not tgt.startswith(
                        lock_real + os.sep):
                    raise OlaError(
                        f"CAPSULE_LINK_ESCAPES — the loose "
                        f"module link '{rel}' points outside "
                        f"the program's tree; capsule mode "
                        f"refuses it by name "
                        f"(REPAIR-INVENTORY-004)")
                if not os.path.isfile(tgt):
                    raise OlaError(
                        f"CAPSULE_NONREGULAR_REFUSED — the "
                        f"loose module link '{rel}' resolves "
                        f"to a "
                        f"{_capsule_type_name(os.lstat(tgt).st_mode)}"
                        f"; capsule mode serves regular "
                        f"files only (REPAIR-INVENTORY-004, "
                        f"disposition table)")
            elif not os.path.isfile(s):
                raise OlaError(
                    f"CAPSULE_NONREGULAR_REFUSED — the "
                    f"loose module '{rel}' is a "
                    f"{_capsule_type_name(os.lstat(s).st_mode)}"
                    f"; capsule mode serves regular files "
                    f"only and refuses this by name "
                    f"(REPAIR-INVENTORY-004, disposition "
                    f"table)")
            with open(s, "rb") as f:
                data = f.read()
            with open(d, "wb") as f:
                f.write(data)
    with open(os.path.join(root, entry_base), "wb") as f:
        f.write(src.encode())
    # the materialization manifest: the digest of every file
    # the capsule holds, recorded as materialized. Package
    # files are independently anchored by the lockfile and
    # the entry by the executed source, but the loose
    # surface has no other anchor — this manifest is what a
    # later verification (before use, and again at seal)
    # holds the capsule to.
    man = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root)
            with open(p, "rb") as f:
                man[rel] = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(root, "capsule-manifest.json"),
              "w") as f:
        f.write(json.dumps(man, sort_keys=True, indent=1)
                + "\n")


def _capsule_manifest(root):
    """The capsule's materialization manifest, read back:
    {relative path: sha256} as recorded when the capsule
    was built."""
    with open(os.path.join(root, "capsule-manifest.json"),
              "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def _capsule_manifest_holds(root, man):
    """Every file the manifest names still recomputes to
    its recorded digest, and the capsule holds no file the
    manifest does not name."""
    seen = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root)
            if rel == "capsule-manifest.json":
                continue
            with open(p, "rb") as f:
                seen[rel] = hashlib.sha256(f.read()).hexdigest()
    return seen == man


def _capsule_verify(root, pkgs, entry_digest, entry_base,
                    lockdir):
    """Verify-before-use (charter §4.1.2): every package in
    the capsule recomputes to the lockfile's inventory
    digest; the entry recomputes to the executed source's
    digest; the whole capsule still recomputes to its
    materialization manifest; and the loose surface still
    recomputes to the program as it stands in the live
    tree (a capsule is a pinned artifact: when the loose
    modules change, the operator removes the capsule store
    to re-materialize — the refusal names the remedy).
    Disagreement refuses by name, before execution. The
    run's load manifest is the verified manifest, keyed by
    absolute capsule path."""
    import eripkg
    # REPAIR-INVENTORY-004 (§5): the disposition walk runs
    # first, over lstat only — a non-regular file swapped
    # into the capsule (a FIFO where a module stood) is
    # refused by name here, before any read of it could
    # block or serve stream bytes as a digest
    _capsule_assert_regular_tree(root)
    for name in sorted(pkgs):
        try:
            inv = eripkg._inventory_of_tree(
                os.path.join(root, name))
        except Exception as e:
            raise OlaError(
                f"CAPSULE_DIGEST_DISAGREES — the capsule's "
                f"package '{name}' could not be inventoried "
                f"({e}); the run is refused before execution "
                f"(REPAIR-INVENTORY-003)")
        recomputed = eripkg._inventory_digest(inv)
        if recomputed != pkgs[name]:
            raise OlaError(
                f"CAPSULE_DIGEST_DISAGREES — the capsule's "
                f"package '{name}' recomputes to "
                f"{recomputed}, not the verified inventory "
                f"digest {pkgs[name]}; the run is refused "
                f"before execution (REPAIR-INVENTORY-003)")
    with open(os.path.join(root, entry_base), "rb") as f:
        if hashlib.sha256(f.read()).hexdigest() != entry_digest:
            raise OlaError(
                "CAPSULE_DIGEST_DISAGREES — the capsule's "
                "entry program no longer recomputes to the "
                "source this run executes; the run is "
                "refused before execution "
                "(REPAIR-INVENTORY-003)")
    try:
        man = _capsule_manifest(root)
    except (OSError, ValueError) as e:
        raise OlaError(
            f"CAPSULE_DIGEST_DISAGREES — the capsule's "
            f"materialization manifest cannot be read ({e}); "
            f"the run is refused before execution "
            f"(REPAIR-INVENTORY-003)")
    if not _capsule_manifest_holds(root, man):
        raise OlaError(
            "CAPSULE_DIGEST_DISAGREES — the capsule no "
            "longer recomputes to the manifest it was "
            "materialized under; the run is refused before "
            "execution (REPAIR-INVENTORY-003)")
    for rel in sorted(man):
        # REPAIR-CAPSULE-LOOSE-ERI-001: the loose-surface
        # cross-check covers .eri entries on identical
        # terms to .ola entries — a changed loose .eri
        # module refuses by the same name below
        if not (rel.endswith(".eri")
                or rel.endswith(".ola")) \
                or rel == entry_base \
                or rel.split("/")[0] in pkgs:
            continue
        live = os.path.join(lockdir, rel)
        if not os.path.isfile(live):
            # the comparison is a byte identity, so it
            # applies to regular files; a non-regular live
            # path (a FIFO, a device) is a stream, not a
            # byte string — it cannot be re-read for the
            # same bytes, and the capsule's copy of it
            # stands on the materialization manifest alone
            continue
        try:
            with open(live, "rb") as f:
                live_digest = hashlib.sha256(
                    f.read()).hexdigest()
        except OSError:
            live_digest = None
        if live_digest != man[rel]:
            raise OlaError(
                f"CAPSULE_DIGEST_DISAGREES — the loose "
                f"module '{rel}' no longer recomputes to "
                f"the digest the capsule was materialized "
                f"under: the program's loose modules "
                f"changed, or the capsule was altered. A "
                f"capsule is a pinned artifact — remove "
                f"the capsule store (.eri-capsule) to "
                f"re-materialize from the program as it "
                f"stands (REPAIR-INVENTORY-003)")
    return {os.path.join(root, rel): d
            for rel, d in man.items()}


def _capsule_reverify(cap):
    """Seal-time re-verification (charter §4.1.6): the
    capsule still recomputes to its identity, whole —
    package digests, the entry digest, and the
    materialization manifest over every file it holds.
    REPAIR-INVENTORY-004: the disposition walk runs again
    (a non-regular file swapped in mid-run refuses the
    seal by name), and an anchored capsule's manifest
    identity is recomputed and re-authenticated, so the
    identity the receipt is about to carry is the identity
    of the bytes that ran, authenticated at both ends of
    the run. The specific refusal is recorded on the cap
    for the seal message."""
    import eripkg
    try:
        _capsule_assert_regular_tree(cap["root"])
    except OlaError as e:
        cap["seal_refusal"] = str(e)
        return False
    cfg = cap.get("anchor_cfg")
    if cfg is not None and cfg["form"] != "pin":
        try:
            identity = _capsule_manifest_identity(
                _capsule_manifest(cap["root"]))
            if identity != cap.get("manifest_identity"):
                cap["seal_refusal"] = (
                    "CAPSULE_COMMITMENT_DISAGREES — the "
                    "capsule's manifest identity at seal "
                    f"({identity}) is not the identity this "
                    "run authenticated "
                    f"({cap.get('manifest_identity')}); no "
                    "capsule receipt is sealed "
                    "(REPAIR-INVENTORY-004)")
                return False
            _capsule_authenticate(cap["root"], cfg, identity)
        except OlaError as e:
            cap["seal_refusal"] = str(e)
            return False
    try:
        for name in sorted(cap["packages"]):
            inv = eripkg._inventory_of_tree(
                os.path.join(cap["root"], name))
            if eripkg._inventory_digest(inv) \
                    != cap["packages"][name]:
                return False
        with open(cap["entry_path"], "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() \
                    != cap["entry_digest"]:
                return False
        if not _capsule_manifest_holds(
                cap["root"], _capsule_manifest(cap["root"])):
            return False
    except (OSError, ValueError, eripkg.InventoryLinkEscape):
        return False
    return True


def _capsule_setup(path, lockdir, src, host_module,
                   host_answers, want_commit=False):
    """Materialize (or reuse) and verify this run's capsule;
    returns the capsule state for RUNTIME. Every refusal is
    by name (OlaError). Charter §4.1, steps 1–2."""
    import eripkg
    if not os.path.exists(os.path.join(lockdir,
                                       "eri.lock.json")):
        raise OlaError(
            "CAPSULE_NO_LOCKFILE — capsule mode needs a "
            "lockfile beside the program: the capsule's "
            "identity is the lockfile's inventory digest, "
            "and this run has none (REPAIR-INVENTORY-003)")
    lock = eripkg._read_lock(lockdir)
    pkgs = {}
    for name in sorted(lock.get("packages", {})):
        e = lock["packages"][name]
        if e.get("files") is None \
                or not e.get("inventory_sha256"):
            raise OlaError(
                f"CAPSULE_NO_LOCKFILE — package '{name}' "
                f"has no recorded inventory; the capsule's "
                f"identity is the inventory digest (re-add "
                f"the package to establish one)")
        pkgs[name] = e["inventory_sha256"]
    if not pkgs:
        raise OlaError(
            "CAPSULE_NO_LOCKFILE — the lockfile beside the "
            "program records no packages; there is no "
            "verified identity to materialize "
            "(REPAIR-INVENTORY-003)")
    # Coverage path 6: the host table loaded at startup,
    # before the gate. Under tm-3 (REPAIR-HOST-
    # REGISTRATION-001, §4.4) the loader screened the
    # module against its registration BEFORE importing
    # it; when that screening record stands for this
    # module, screening is the admission authority here:
    # setup cross-checks the live bytes against the
    # screened digest and discloses the module's identity
    # (path + digest, as before) plus the registration
    # that admitted it. When no screening record stands —
    # a direct internal call that bypassed main(), outside
    # the CLI surface — the legacy placement disposition
    # below runs exactly as shipped. An answers file
    # loads no code; its identity is disclosed likewise.
    terms_host = {}
    if host_module:
        mp = os.path.abspath(host_module)
        reg = RUNTIME.get("host_registration")
        if reg is not None \
                and reg.get("path") == os.path.realpath(
                    host_module):
            with open(mp, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
            if digest != reg["sha256"]:
                raise OlaError(
                    f"HOST_REGISTRATION_REFUSED — the host "
                    f"module {host_module} changed after "
                    f"screening: its bytes now hash to "
                    f"{digest}, but the registration that "
                    f"admitted it names {reg['sha256']}; "
                    f"the run does not proceed on a "
                    f"registration that no longer matches "
                    f"(REPAIR-HOST-REGISTRATION-001, threat "
                    f"model eri-capsule-tm-3)")
            terms_host["module"] = {"path": mp,
                                    "sha256": digest}
            terms_reg = {"form": reg["form"]}
            if reg["form"] == "record":
                terms_reg["record_path"] = reg["record_path"]
                terms_reg["record_sha256"] = \
                    reg["record_sha256"]
            terms_host["registration"] = terms_reg
        else:
            tdir = os.path.dirname(os.path.abspath(__file__))
            if not mp.startswith(tdir + os.sep):
                raise OlaError(
                    f"CAPSULE_HOST_TABLE_REFUSED — the host "
                    f"module {host_module} loads from outside "
                    f"the toolchain's own tree; capsule mode "
                    f"refuses to start (REPAIR-INVENTORY-003, "
                    f"coverage path 6)")
            with open(mp, "rb") as f:
                terms_host["module"] = {
                    "path": mp,
                    "sha256": hashlib.sha256(
                        f.read()).hexdigest()}
    if host_answers:
        with open(host_answers, "rb") as f:
            terms_host["answers"] = {
                "path": os.path.abspath(host_answers),
                "sha256": hashlib.sha256(f.read()).hexdigest()}
    entry_digest = hashlib.sha256(src.encode()).hexdigest()
    key = hashlib.sha256(json.dumps(
        {"packages": pkgs, "entry": entry_digest},
        sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    root = os.path.join(lockdir, ".eri-capsule", key)
    fresh = not os.path.isdir(root)
    if fresh:
        # build beside the store and rename into place, so
        # a capsule root that exists was complete when it
        # was built; verification below is the judge either
        # way
        tmp = root + f".tmp-{os.getpid()}"
        if os.path.exists(tmp):
            shutil.rmtree(tmp)
        try:
            _capsule_materialize(tmp, lockdir, path, src, pkgs)
            os.rename(tmp, root)
        except BaseException:
            if os.path.exists(tmp):
                shutil.rmtree(tmp, ignore_errors=True)
            raise
    # a capsule run writes no bytecode caches anywhere:
    # the interpreter's own __pycache__ write beside a
    # capsule-served module would otherwise land inside the
    # verified tree (found by this program's B2: the seal
    # check caught the interpreter writing into the capsule)
    sys.dont_write_bytecode = True
    # REPAIR-INVENTORY-004: the anchor. When a commitment
    # record already stands beside the capsule, authenticate
    # FIRST — before the digest checks — so the commitment
    # is the first catcher for any rewrite that moves the
    # manifest (the freeze's A1/A2 attribution). The
    # regularity walk precedes the manifest read (it reads
    # nothing, so a swapped-in stream cannot block or serve
    # the read); an unreadable manifest defers to
    # verify-before-use's own named refusal below.
    cfg = _capsule_anchor_config()
    commitment = None
    identity = None
    if cfg is not None and cfg["form"] != "pin":
        try:
            _capsule_assert_regular_tree(root)
            identity = _capsule_manifest_identity(
                _capsule_manifest(root))
        except OlaError:
            raise
        except (OSError, ValueError):
            identity = None
        if identity is not None and os.path.exists(
                _capsule_commitment_path(root)):
            commitment = _capsule_authenticate(
                root, cfg, identity)
    manifest = _capsule_verify(root, pkgs, entry_digest,
                               os.path.basename(path), lockdir)
    if cfg is not None:
        if identity is None:
            identity = _capsule_manifest_identity(
                _capsule_manifest(root))
        if cfg["form"] == "pin":
            commitment = {"form": "consumer-pin"}
        elif commitment is None:
            if fresh or want_commit:
                # a commitment is made only for a capsule
                # this process materialized, or by the
                # operator's explicit --capsule-commit act
                # — never silently for a capsule a run
                # merely found
                commitment = _capsule_obtain_commitment(
                    root, cfg, identity)
            else:
                # refuses CAPSULE_COMMITMENT_MISSING by name
                commitment = _capsule_authenticate(
                    root, cfg, identity)
    terms = {"mode": "capsule",
             "threat_model": CAPSULE_THREAT_MODEL,
             "packages": pkgs,
             "refusal_classes": list(CAPSULE_REFUSAL_CLASSES),
             "engine": "tree-walker",
             "build_epoch": "compiled-backend artifacts "
                            "belong to the build epoch; "
                            "capsule mode neither serves "
                            "nor claims them"}
    if cfg is not None:
        # REPAIR-INVENTORY-004 (§4.1.4 of its charter): the
        # bindings carry the manifest identity and the
        # commitment's own identity, so a judge holding the
        # commitment can re-authenticate the run — the
        # authentication is re-performable, not merely
        # asserted
        terms["manifest_identity"] = identity
        terms["commitment"] = commitment
    if terms_host:
        terms["host_table"] = terms_host
    return {"root": root, "lockdir": lockdir, "packages": pkgs,
            "manifest": manifest, "terms": terms,
            "entry_path": os.path.join(
                root, os.path.basename(path)),
            "entry_digest": entry_digest,
            "anchor_cfg": cfg, "commitment": commitment,
            "manifest_identity": identity}


def _resolve_module_path(spec, base_dir):
    if spec.startswith("std/"):
        if RUNTIME.get("capsule") is not None \
                or os.environ.get("ERI_CAPSULE_MODE"):
            raise OlaError(
                f"CAPSULE_STD_REFUSED — capsule mode refuses "
                f"the std/ load '{spec}': std/ bytes are not "
                f"under a pinned identity in this mode, and "
                f"the refusal is disclosed in the receipt's "
                f"terms (REPAIR-INVENTORY-003, coverage "
                f"path 9)")
        stem = os.path.join(STDLIB_DIR, spec[4:])
    else:
        stem = os.path.join(base_dir, spec)
    # REPAIR-RESOLVER-001: since the 2026-12-21 rename a module
    # is authored and installed under the .eri name — that is
    # the name `pkg add` installs (the lockfile records
    # greeter.eri, never greeter.ola) and the name the std
    # shelf is staged under. The pre-repair resolver appended
    # .ola only, so a fetched package's module never resolved
    # (prove_package step 7 failed on the whole shipped 2.9.x
    # line). Resolve .eri FIRST; fall back to the pre-rename
    # .ola name so packages and libraries published before the
    # rename keep working — the fallback preserves old
    # artifacts as they are, it does not rename them.
    p = None
    for ext in (".eri", ".ola"):
        cand = os.path.normpath(stem + ext)
        if os.path.exists(cand):
            p = cand
            break
    if p is None:
        raise OlaError(f"IMPORT FAILED: no module at '{spec}' "
                       f"(looked for {stem}.eri and "
                       f"{stem}.ola)")
    if RUNTIME.get("capsule") is not None:
        p = _capsule_translate(p)
    return p

def _scan_imports(src):
    return _IMPORT_RE.findall(src)

def _load_module_tree(spec, base_dir, cache, loading):
    """Parse a module file and, recursively, everything it imports.
    Returns (module, [shape names defined in it and its deps])."""
    path = _resolve_module_path(spec, base_dir)
    key = os.path.abspath(path)
    if key in cache:
        return cache[key]
    if key in loading:
        raise OlaError(f"IMPORT FAILED: circular import — "
                       f"'{spec}' reaches itself")
    if RUNTIME.get("capsule") is not None:
        # the load is digest-checked against the verified
        # capsule at load time (charter §4.1.3/§4.1.5), and
        # — REPAIR-INVENTORY-004, objective 4 — the bytes
        # checked are the bytes parsed: one read, checked,
        # then decoded from the same byte string (with the
        # text mode's universal-newline translation applied
        # to the decoded text). There is no second read for
        # a swap to interpose on
        with open(path, "rb") as f:
            _data = f.read()
        _capsule_check_bytes(path, _data, f"module '{spec}'")
        src = _data.decode("utf-8").replace(
            "\r\n", "\n").replace("\r", "\n")
    else:
        with open(path) as f:
            src = f.read()
    mod = _Module(spec, _module_alias(spec), path)
    loading = loading | {key}
    shapes = []
    for sub in _scan_imports(src):
        submod, subshapes = _load_module_tree(
            sub, os.path.dirname(path), cache, loading)
        prev = mod.imports.get(submod.alias)
        if prev is not None and prev is not submod:
            raise OlaError(
                f"IMPORT FAILED: '{spec}' imports two different "
                f"modules that would both be named '{submod.alias}'")
        mod.imports[submod.alias] = submod
        shapes += subshapes
    program = Parser(tokenize(src),
                     known_shapes=set(shapes)).parse_program()
    mod.program = program
    for s in program:
        if s[0] in ("fn", "let"):
            mod.names.add(s[1])
        elif s[0] == "shape":
            shapes.append(s[1])
    cache[key] = (mod, shapes)
    return mod, shapes

def _local_names(stmts):
    """Names bound inside a statement list (lets, for-vars, nested
    fns) — references to these are local, never module references."""
    names = set()
    def walk(node):
        if isinstance(node, tuple):
            if node and node[0] in ("let", "for", "fn"):
                names.add(node[1])
            if node and node[0] == "letmulti":
                # TOKEN-DESIGN-PASS-002 F11: every parallel
                # name is a local
                for n in node[1]:
                    names.add(n)
            for x in node:
                walk(x)
        elif isinstance(node, list):
            for x in node:
                walk(x)
    for s in stmts:
        walk(s)
    return names

def _rename_expr(node, own, prefix, amap, protected):
    if isinstance(node, list):
        return [_rename_expr(x, own, prefix, amap, protected)
                for x in node]
    if not isinstance(node, tuple) or not node:
        return node
    if node[0] == "index" and len(node) == 3:
        base, idx = node[1], node[2]
        if (isinstance(base, tuple) and base[0] == "var"
                and isinstance(idx, tuple) and idx[0] == "str"
                and base[1] in amap):
            return ("var", amap[base[1]] + idx[1])
    if node[0] == "var":
        if node[1] in own and node[1] not in protected:
            return ("var", prefix + node[1])
        return node
    return tuple(_rename_expr(x, own, prefix, amap, protected)
                 for x in node)

def _rename_block(stmts, own, prefix, amap, protected):
    return [_rename_stmt(x, own, prefix, amap, protected)
            for x in stmts]

def _rename_stmt(node, own, prefix, amap, protected=frozenset()):
    kind = node[0]
    if kind == "fn":
        _, name, params, req, ens, body = node
        vow_protected = set(params) | {"result"}
        inner = set(protected) | set(params) | _local_names(body)
        return ("fn",
                prefix + name if name in own else name,
                params,
                _rename_expr(req, own, prefix, amap, vow_protected)
                if req is not None else None,
                _rename_expr(ens, own, prefix, amap, vow_protected)
                if ens is not None else None,
                _rename_block(body, own, prefix, amap, inner))
    if kind == "let":
        return ("let",
                prefix + node[1] if node[1] in own else node[1],
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "shape":
        fields = []
        for fname, rule, where in node[2]:
            w = (_rename_expr(where, own, prefix, amap, {fname})
                 if where is not None else None)
            fields.append((fname, rule, w))
        return ("shape", node[1], fields)
    if kind == "example":
        inner = set(protected) | _local_names(node[2])
        return ("example", node[1],
                _rename_block(node[2], own, prefix, amap, inner))
    if kind in ("print", "check", "expr"):
        return (kind, _rename_expr(node[1], own, prefix, amap,
                                   protected))
    if kind == "return":
        return ("return",
                _rename_expr(node[1], own, prefix, amap, protected)
                if node[1] is not None else None)
    if kind == "hand":
        return ("hand", node[1],
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "bridge":
        if node[1] == "engine":
            return ("bridge", "engine",
                    _rename_expr(node[2], own, prefix, amap, protected),
                    _rename_expr(node[3], own, prefix, amap, protected))
        return ("bridge", node[1],
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "session":
        return ("session", node[1],
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "budget":
        return ("budget", node[1],
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "retain":
        return ("retain",
                _rename_expr(node[1], own, prefix, amap, protected),
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "settarget":
        return ("settarget",
                _rename_expr(node[1], own, prefix, amap, protected),
                _rename_expr(node[2], own, prefix, amap, protected))
    if kind == "letmulti":
        # TOKEN-DESIGN-PASS-002 F11: like "let", per name
        return ("letmulti",
                [prefix + n if n in own else n for n in node[1]],
                [_rename_expr(e, own, prefix, amap, protected)
                 for e in node[2]])
    if kind == "setmulti":
        return ("setmulti",
                [prefix + n if n in own and n not in protected
                 else n for n in node[1]],
                [_rename_expr(e, own, prefix, amap, protected)
                 for e in node[2]])
    if kind == "if":
        return ("if",
                _rename_expr(node[1], own, prefix, amap, protected),
                _rename_block(node[2], own, prefix, amap, protected),
                _rename_block(node[3], own, prefix, amap, protected)
                if node[3] is not None else None)
    if kind == "while":
        return ("while",
                _rename_expr(node[1], own, prefix, amap, protected),
                _rename_block(node[2], own, prefix, amap, protected))
    if kind == "for":
        return ("for", node[1],
                _rename_expr(node[2], own, prefix, amap, protected),
                _rename_block(node[3], own, prefix, amap, protected))
    if kind == "atomic":
        return ("atomic",
                _rename_block(node[1], own, prefix, amap, protected))
    return node  # grant / import: nothing to rename

def _expand_module(mod, seen):
    """A module's (defs, examples), fully renamed, dependencies
    first. A module already expanded anywhere in this program
    contributes nothing again — it is loaded once."""
    key = os.path.abspath(mod.path)
    if key in seen:
        return [], []
    seen.add(key)
    defs, examples = [], []
    for sub in mod.imports.values():
        d, e = _expand_module(sub, seen)
        defs += d
        examples += e
    prefix = mod.alias + "__"
    amap = {a: a + "__" for a in mod.imports}
    for s in mod.program:
        if s[0] == "import":
            continue
        if s[0] == "example":
            examples.append(_rename_stmt(s, mod.names, prefix, amap))
        elif s[0] in ("fn", "let", "shape"):
            defs.append(_rename_stmt(s, mod.names, prefix, amap))
        else:
            raise OlaError(
                f"MODULE REFUSED: '{mod.spec}' contains a "
                f"'{s[0]}' statement — modules hold definitions "
                f"(fn / shape / let / example) and imports only, "
                f"never a main program, and they grant nothing")
    return defs, examples

def _contains_import(node):
    if isinstance(node, tuple):
        if node and node[0] == "import":
            return True
        return any(_contains_import(x) for x in node)
    if isinstance(node, list):
        return any(_contains_import(x) for x in node)
    return False

def _expand_imports(program, base_dir, cache):
    if not any(s[0] == "import" for s in program):
        if _contains_import(program):
            raise OlaError("IMPORT FAILED: 'import' belongs at the "
                           "top level of the program")
        return program
    for s in program:
        if s[0] != "import" and _contains_import(s):
            raise OlaError("IMPORT FAILED: 'import' belongs at the "
                           "top level of the program")
    mods = {}
    for s in program:
        if s[0] == "import":
            mod, _ = _load_module_tree(s[1], base_dir, cache, set())
            prev = mods.get(mod.alias)
            if prev is not None and prev is not mod:
                raise OlaError(
                    f"IMPORT FAILED: '{s[1]}' and '{prev.spec}' "
                    f"would both be named '{mod.alias}' — module "
                    f"names come from their file names and must be "
                    f"unique in a program")
            mods[mod.alias] = mod
    amap = {a: a + "__" for a in mods}
    seen, out = set(), []
    for s in program:
        if s[0] == "import":
            mod = mods[_module_alias(s[1])]
            defs, examples = _expand_module(mod, seen)
            if defs or examples:
                out.append(("module", mod.alias, mod.spec,
                            defs, examples))
        else:
            out.append(_rename_stmt(s, set(), "", amap))
    return out

def _host_fault(e):
    """Translate a host (CPython) exception raised while running
    an Ola program into the language's own fault (v1.24, stone
    #34). Before this, ordinary program errors — 1/0, "a" - 1,
    1 < "a", unbounded recursion, a deeply-nested expression —
    leaked a Python traceback to the user: the fault was real
    but its words were the host's, not Ola's. The runtime now
    names every one of them itself. Genuine OlaErrors pass
    through untouched."""
    if isinstance(e, OlaError):
        return e
    if isinstance(e, RecursionError):
        return OlaError(
            "STACK BROKEN: the program recursed too deeply for "
            "the host interpreter — a function calling itself "
            "without end, or an expression nested beyond reason. "
            "Ola faults it by name instead of dying in the host")
    if isinstance(e, ZeroDivisionError):
        return OlaError(
            "ARITHMETIC FAULT: division by zero — nothing can "
            "be divided into zero parts")
    if isinstance(e, OverflowError):
        return OlaError(f"ARITHMETIC FAULT: {e}")
    if isinstance(e, (TypeError, ValueError, IndexError,
                      KeyError, AttributeError)):
        return OlaError(f"FAULT: {type(e).__name__} — {e}")
    return OlaError(f"FAULT: {type(e).__name__} — {e}")


def parse_program_source(src, base_dir="."):
    """Parse source text and expand its imports. Module shapes are
    collected first (so shape constructions parse), then the real
    expansion loads every imported module for good — a broken import
    named by an actual import statement faults here, in the open."""
    try:
        return _parse_program_source(src, base_dir)
    except RecursionError as e:
        raise _host_fault(e)


def _parse_program_source(src, base_dir="."):
    cache, shapes = {}, []
    for spec in _scan_imports(src):
        try:
            _, mshapes = _load_module_tree(spec, base_dir, cache, set())
            shapes += mshapes
        except OlaError:
            pass  # re-loaded (and re-faulted) during expansion
    program = Parser(tokenize(src),
                     known_shapes=set(shapes)).parse_program()
    return _expand_imports(program, base_dir, cache)

def load_program(path):
    with open(path) as f:
        src = f.read()
    return parse_program_source(
        src, os.path.dirname(os.path.abspath(path)))

# ---------------------------------------------------------------- runtime
class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value

class BreakSignal(Exception):
    """WRITABILITY-006 item 1: 'break' leaving the innermost
    loop. Raised only by the ("break",) statement, which the
    parser emits only inside a loop body in the same function —
    so the signal is always caught by that loop's executor and
    can never cross a function boundary."""

class ContinueSignal(Exception):
    """WRITABILITY-006 item 1: 'continue' skipping to the
    innermost loop's next turn. Same containment as BreakSignal."""

class Env:
    def __init__(self, parent=None):
        self.vars, self.parent = {}, parent
    def get(self, name):
        env = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise OlaError(f"undefined name {name!r}"
                       + _member_teaching(name))
    def has(self, name):
        try:
            self.get(name); return True
        except OlaError:
            return False
    def set_local(self, name, value):
        self.vars[name] = value
    def assign(self, name, value):
        env = self
        while env is not None:
            if name in env.vars:
                env.vars[name] = value
                return
            env = env.parent
        raise OlaError(f"cannot assign to undefined name {name!r}")

class BranchEnv(Env):
    """The scope of one branch of a parallel block (SPEC §13).
    A branch READS the enclosing scope (the values as they stand
    at block entry), but its own `let`s are private and it may
    not assign to a name that belongs to an enclosing scope:
    branches communicate only through their return values, which
    the join collects in declared order. (Writing through a
    container obtained from the enclosing scope is not policed
    name-by-name; the block's execution order is the declared
    order in every carrying backend, so even that is
    deterministic — the barrier guards the plain-name case,
    which is the case that would silently couple branches.)"""
    def assign(self, name, value):
        if name in self.vars:
            self.vars[name] = value
            return
        raise OlaError(
            f"PARALLEL REFUSED: a branch assigns to '{name}', "
            f"which belongs to the enclosing scope — branches "
            f"are isolated: keep writes branch-local with 'let' "
            f"and return the result (results are collected in "
            f"declared branch order)")

# ------------------------------------------------- parallel (SPEC §13)
# Verb classes refused BY NAME inside a branch of a parallel
# block, because no merge discipline can make them
# deterministic: live resources whose testimony depends on
# WHEN the branch happens to run (a socket, a channel, a real
# network reach, the wall clock), deferred observation (a lazy
# render's firing point is its observation, which a branch
# cannot order against its siblings), and declarations that
# would rewrite the block's own rules mid-flight (grant,
# budget, retain, atomic, a nested parallel). The checker
# (eri4) faults the same names pre-run, kind 'parallel'.
PARALLEL_REFUSED_CALLS = {
    "serve": "a server is a socket held open in the present tense",
    "ws_connect": "a live channel's testimony depends on when it runs",
    "ws_send": "a live channel's testimony depends on when it runs",
    "ws_receive": "a live channel's testimony depends on when it runs",
    "ws_close": "a live channel's testimony depends on when it runs",
    "ws_exchange": "a live channel's testimony depends on when it runs",
    "http_fetch": "a real network reach — status and timing are the world's, not the program's",
    "fetch": "a real network reach — status and timing are the world's, not the program's",
    "probe": "a real network reach — status and timing are the world's, not the program's",
    "sync": "a merge with a live peer — its testimony depends on when it runs",
    "now": "the wall clock — its value depends on when the branch happens to run",
    "halt": "it publishes to the commons — shared state outside the block's merge",
    "alert": "it raises a flag on the host with a wall-clock timestamp",
    "tabulate": "deferred observation — a lazy render fires at its observation point, which a branch cannot order against its siblings",
    "host_call": "a live host is the world — its answers depend on when the branch happens to run, not on the program (SPEC §14)",
    "hand_run": "a live command is the world — its output depends on when the branch happens to run, not on the program (SPEC §15)",
    "hand_spawn": "hand_spawn is excluded by name (SPEC §15)",
    "bridge_run": "a live engine is the world — its output depends on when the branch happens to run, not on the program (SPEC §16)",
    "session_open": "a live process is the world — its answers depend on when the branch happens to run, not on the program (SPEC §20)",
    "session_send": "a live process is the world — its answers depend on when the branch happens to run, not on the program (SPEC §20)",
    "session_close": "a live process is the world — its ending depends on when the branch happens to run, not on the program (SPEC §20)",
}
PARALLEL_REFUSED_STMTS = {
    "atomic": "an atomic block rolls back shared state — a rollback spanning branches has no declared order to roll back in",
    "retain": "a retention rule rewrites the testimony discipline mid-run",
    "budget": "budgets partition at the block, from the program's declarations — a branch cannot redeclare them",
    "parallel": "parallel blocks do not nest — the partition rule is defined one level deep",
}

def _parallel_branch_offence(node):
    """Walk one branch's AST (statements and expressions,
    including function bodies defined inside the branch) and
    return (name, reason) for the first construct refused in a
    branch, else None. Grants are reported as ('grant', ...) —
    the caller raises GRANT BROKEN for them, mirroring the
    grant-in-block rule."""
    if isinstance(node, list):
        for x in node:
            r = _parallel_branch_offence(x)
            if r is not None:
                return r
        return None
    if not isinstance(node, tuple) or not node:
        return None
    kind = node[0]
    if kind == "grant":
        return ("grant", "a grant inside a branch grants nothing")
    if kind in PARALLEL_REFUSED_STMTS:
        return (kind, PARALLEL_REFUSED_STMTS[kind])
    if kind == "lazy":
        return ("lazy", "deferred observation — a lazy render "
                        "fires at its observation point, which a "
                        "branch cannot order against its siblings")
    if kind == "call" and len(node) >= 2 \
            and isinstance(node[1], tuple) \
            and node[1][0] == "var" \
            and node[1][1] in PARALLEL_REFUSED_CALLS:
        return (node[1][1], PARALLEL_REFUSED_CALLS[node[1][1]])
    for x in node:
        r = _parallel_branch_offence(x)
        if r is not None:
            return r
    return None

class Function:
    def __init__(self, name, params, requires, ensures, body, env):
        self.name, self.params = name, params
        self.requires, self.ensures = requires, ensures
        self.body, self.env = body, env

RUNTIME = {"grants": set(), "mode": "run", "checks": 0, "examples": 0,
           "ledger": [], "receipts": [], "chain": "GENESIS", "fn_stack": [],
           "budgets": {},
           "spent": {"money": 0, "net": 0, "files": 0, "tensor": 0,
                     "serve": 0},
           "atomic_stack": [], "shapes": {}, "alerts": 0,
           "digest": 2,
           "dom": {}, "dom_handlers": {},
           "channels": {}, "chan_seq": 0,
           "chain_len": 0, "retention": None, "seg": None,
           "serving": False,
           "branch_ctx": None, "branch_receipts": None,
           "branch_prints": None,
           "hand_policy": {"root": None, "allow": [], "excerpt": 0, "timeout": 10},
           "bridge_policy": {"root": None, "engines": {}, "excerpt": 0},
           "session_policy": {"max": None, "lifetime": None, "idle": 200},
           "sessions": {}, "sess_seq": 0,
           "host_manifest": None, "host_manifest_src": None,
           "host_table": {},
           "base_dir": "."}

class ShapedRecord(dict):
    """A record born from a shape. It re-validates on every mutation —
    an invalid state cannot be reached, even after construction."""
    __shape__ = None

def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)

def _check_shape(name, data, env):
    """Raise OlaError unless data satisfies shape `name` exactly.
    Nested plain records are wrapped into their shapes in place."""
    fields = RUNTIME["shapes"].get(name)
    if fields is None:
        raise OlaError(f"SHAPE BROKEN: '{name}' is not a declared shape")
    declared = {f for f, _, _ in fields}
    for key in data:
        if key not in declared:
            raise OlaError(f"SHAPE BROKEN: {name} has no field "
                           f"called '{key}'")
    for fname, rule, where in fields:
        if fname not in data:
            raise OlaError(f"SHAPE BROKEN: {name} is missing its "
                           f"'{fname}' field")
        v = data[fname]
        if rule != "anything":
            # validation is an observation: a typed field holds a
            # value, not a promise, so a lazy field renders here
            # and the record keeps what was rendered. An
            # `anything` field is never looked at, so a promise
            # stored in one stays a promise.
            if isinstance(v, Lazy):
                v = v.force()
                data[fname] = v
            elif isinstance(v, LazySeq):
                v = v.materialize()
                data[fname] = v
        if rule == "text":
            ok = isinstance(v, str)
        elif rule == "number":
            ok = _is_number(v)
        elif rule == "cents":
            ok = _is_number(v) and v >= 0
        elif rule == "count":
            ok = _is_number(v) and float(v).is_integer() and v >= 0
        elif rule == "bool":
            ok = isinstance(v, bool)
        elif rule == "tensor":
            # the tensor stone (v1.13): a shaped record may hold
            # a tensor by rule; its dimensions are the where
            # rule's business (tshape() is in scope there)
            ok = isinstance(v, Tensor)
        elif rule == "anything":
            ok = True
        elif rule in RUNTIME["shapes"]:
            if isinstance(v, ShapedRecord) and v.__shape__ == rule:
                ok = True
            elif isinstance(v, dict):
                _check_shape(rule, v, env)
                wrapped = ShapedRecord(v)
                wrapped.__shape__ = rule
                data[fname] = wrapped
                ok = True
            else:
                ok = False
        else:
            raise OlaError(f"SHAPE BROKEN: unknown rule '{rule}' for "
                           f"{name}.{fname}")
        if not ok:
            raise OlaError(f"SHAPE BROKEN: {name}.{fname} must be "
                           f"{rule}, got {fmt(v)}")
        if where is not None:
            wenv = Env(env)
            wenv.set_local(fname, data[fname])
            if not truthy(eval_expr(where, wenv)):
                raise OlaError(f"SHAPE BROKEN: {name}.{fname} failed "
                               f"its where rule, got {fmt(data[fname])}")
    return data

def _make_shape(name, data, env):
    _check_shape(name, data, env)
    rec = ShapedRecord(data)
    rec.__shape__ = name
    receipt("shape", f"{name} made — valid by construction")
    return rec

def _spend(cap, amount):
    """Charge a use against the program's declared budget for a power.
    Grants bound WHAT a program may touch; budgets bound HOW MUCH."""
    # Hardened (v1.24, stone #34): a charge must be a number and
    # the limit it is judged against must be a number — before
    # this, a text budget or a non-numeric charge died as a host
    # TypeError traceback instead of a named fault. A NEGATIVE
    # charge is refused outright in the money verbs themselves
    # (_checked_amount in pay, as transfer/issue/deal already
    # did): a negative payment used to REDUCE the spent total,
    # so pay(-100) then pay(200) passed under 'budget money 100'.
    if not _is_number(amount):
        raise OlaError(
            f"BUDGET BROKEN: a charge against 'budget {cap}' must "
            f"be a number, got {fmt(amount)}")
    limit = RUNTIME["budgets"].get(cap)
    if limit is not None and not _is_number(limit):
        raise OlaError(
            f"BUDGET BROKEN: 'budget {cap}' was declared as "
            f"{fmt(limit)}, which is not a number — a budget is "
            f"a number or it is nothing")
    _bctx = RUNTIME.get("branch_ctx")
    if _bctx is not None:
        # A charge inside a branch (SPEC §13) lands against the
        # branch's PARTITION of the remaining budget, not the
        # program total; the join merges branch spending into
        # the program's counters. An unspent partition does NOT
        # flow to sibling branches.
        _bctx["spent"][cap] = _bctx["spent"].get(cap, 0) + amount
        _share = _bctx["shares"].get(cap)
        if _share is not None and _bctx["spent"][cap] > _share:
            raise OlaError(
                f"BUDGET EXCEEDED: branch {_bctx['index']} of a "
                f"parallel block tried to reach "
                f"{fmt(_bctx['spent'][cap])} against 'budget "
                f"{cap} {fmt(limit)}' — its partition of the "
                f"remaining budget is {fmt(_share)}, and an "
                f"unspent partition does not flow to sibling "
                f"branches")
        return
    RUNTIME["spent"][cap] = RUNTIME["spent"].get(cap, 0) + amount
    limit = RUNTIME["budgets"].get(cap)
    if limit is not None and RUNTIME["spent"][cap] > limit:
        raise OlaError(
            f"BUDGET EXCEEDED: the program declared 'budget {cap} "
            f"{fmt(limit)}' but tried to reach "
            f"{fmt(RUNTIME['spent'][cap])}")

def _chain_hash(i, kind, detail, prev, data=None):
    # Canonical form is a plain pipe-joined string so that ANY Ola
    # implementation (interpreter, JS compiler, future ports) produces
    # byte-identical chains — a receipt verifies across languages.
    # Entries that captured replay data bind it into the hash with one
    # more segment; entries without it keep the original form, so every
    # chain written before Replay still verifies.
    base = f"{i}|{kind}|{detail}|{prev}"
    if data is not None:
        base += f"|{data}"
    return hashlib.sha256(base.encode()).hexdigest()

def receipt(kind, detail, data=None):
    # Inside a branch of a parallel block (SPEC §13), receipts
    # are BUFFERED, not sealed: the join seals them onto the
    # chain in declared branch order, each branch's receipts
    # contiguous, so the sealed chain is identical regardless
    # of how the branches were scheduled.
    _buf = RUNTIME.get("branch_receipts")
    if _buf is not None:
        _buf.append((kind, detail, data))
        return
    # the index is the chain's own count, not the length of
    # the list that happens to hold the live entries: under a
    # retention rule (v1.23) the list is only the window, and
    # an entry's number is its place in the whole testimony.
    # With no retention the two counts are the same number,
    # so every chain written before this stone is unchanged.
    i = RUNTIME["chain_len"]
    h = _chain_hash(i, kind, detail, RUNTIME["chain"], data)
    entry = {"i": i, "kind": kind, "detail": detail,
             "prev": RUNTIME["chain"], "hash": h}
    if data is not None:
        entry["data"] = data
    RUNTIME["receipts"].append(entry)
    RUNTIME["chain"] = h
    RUNTIME["chain_len"] = i + 1

# ------------------------------------------------- the authority leg
# Credibility program item 4 (closing review gap A2): every run
# seals, as entry 0, a GENESIS entry whose detail is the
# canonical-JSON authority leg — the record of what the run was
# authorized to do, bound before anything ran:
#   source_sha256  the exact program text that produced the chain
#   eri            the engine version that sealed it
#   grants         the capabilities the program declared
#   budgets        the budgets it declared
#   hand / bridge / sessions / retain
#                  the policies it declared (null when undeclared)
#   ceilings       the host ceilings in force (ERI_HAND_ROOT /
#                  ERI_HAND_ALLOW / ERI_BRIDGE_ROOT /
#                  ERI_BRIDGE_ALLOW), verbatim from the
#                  environment — what the host imposed, beside
#                  what the program declared; the effective
#                  policy is their documented combination
#                  (SPEC §15/§16 intersection rules)
# Declaration values bind as themselves when literal; a computed
# declaration value binds as {"expr": "<source text>"} — the
# declaration as written is what a reviewer judges. The leg is
# an ordinary entry in the open kind vocabulary: every judge
# that verifies a pre-leg chain verifies a legged chain in its
# own terms (hashes recompute generically; nothing about the
# leg is required to verify any other entry), and a non-Eri
# producer can emit the same leg — it is the receipt
# standard's authority block (see standard/ERI-RECEIPTS-1.md).
ERI_VERSION = "2.10.3"

_CEIL_SENTINELS = {
    "hand_root": "ERI-CEIL-HAND-ROOT",
    "hand_allow": "ERI-CEIL-HAND-ALLOW",
    "bridge_root": "ERI-CEIL-BRIDGE-ROOT",
    "bridge_allow": "ERI-CEIL-BRIDGE-ALLOW",
}


def _leg_value(node):
    """A declaration value for the authority leg: a literal
    binds as itself; anything computed binds as its source
    text under {"expr": ...}."""
    if isinstance(node, tuple) and node:
        if node[0] in ("num", "str", "bool"):
            return node[1]
        if node[0] == "neg" and len(node) > 1 \
                and isinstance(node[1], tuple) \
                and node[1] and node[1][0] == "num":
            return -node[1][1]
    return {"expr": unparse(node)}


def _authority_obj(src, program, ceilings):
    grants = []
    budgets = {}
    hand = None
    bridge = None
    sessions = None
    retain = None

    def scan(stmts):
        nonlocal hand, bridge, sessions, retain
        for st in stmts or []:
            if not isinstance(st, tuple) or not st:
                continue
            k = st[0]
            if k == "grant":
                for n in st[1]:
                    if n not in grants:
                        grants.append(n)
            elif k == "budget":
                budgets[st[1]] = _leg_value(st[2])
            elif k == "hand":
                if hand is None:
                    hand = {"allow": [], "excerpt": 0,
                            "root": None, "timeout": 10}
                if st[1] == "allow":
                    v = _leg_value(st[2])
                    if v not in hand["allow"]:
                        hand["allow"].append(v)
                elif st[1] in ("root", "excerpt", "timeout"):
                    hand[st[1]] = _leg_value(st[2])
            elif k == "bridge":
                if bridge is None:
                    bridge = {"engines": {}, "excerpt": 0,
                              "root": None}
                if st[1] == "engine":
                    bridge["engines"][_leg_value(st[2])] = \
                        _leg_value(st[3])
                elif st[1] in ("root", "excerpt"):
                    bridge[st[1]] = _leg_value(st[2])
            elif k == "session":
                if sessions is None:
                    sessions = {"idle": 200, "lifetime": None,
                                "max": None}
                if st[1] in ("idle", "lifetime", "max"):
                    sessions[st[1]] = _leg_value(st[2])
            elif k == "retain":
                retain = {"segment": _leg_value(st[1]),
                          "window": _leg_value(st[2])}
            elif k == "module":
                scan(st[3])

    scan(program)
    return {
        "bridge": bridge,
        "budgets": budgets,
        "ceilings": ceilings,
        "eri": ERI_VERSION,
        "producer": {"name": "eri", "namespace": "ola:",
                     "version": ERI_VERSION},
        "grants": sorted(grants),
        "hand": hand,
        "leg": 1,
        "retain": retain,
        "sessions": sessions,
        "source_sha256": hashlib.sha256(src.encode()).hexdigest(),
    }


def _env_ceilings():
    hroot, hallow = _hand_ceiling()
    broot, ballow = _bridge_ceiling()
    return {"bridge_allow": ballow, "bridge_root": broot,
            "hand_allow": hallow, "hand_root": hroot}


def _leg_canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def authority_leg_detail(src, program):
    """The genesis entry's detail for a run of this program
    under this process's host ceilings — with the REPAIR-001
    bindings (dependency / argument / output commitments)
    computed for this live run."""
    obj = _authority_obj(src, program, _env_ceilings())
    obj["bindings"] = _bindings_obj(
        src, RUNTIME.get("base_dir", "."),
        RUNTIME.get("engine_name", "interpreter"),
        RUNTIME.get("engine_runtime",
                    "python-" + platform.python_version()))
    return _leg_canon(obj)


def authority_leg_template(src, program, base_dir=".", engine="js",
                           live=True):
    """The same leg with the four ceiling values replaced by
    sentinel strings — the compiled backends embed this and
    substitute the ceilings their own host presents at run
    time, so the sealed bytes are the interpreter's. The
    bindings ride the same discipline: dependency digests are
    compile-time facts; with live=True the argument commitment
    and the runtime string are sentinels the backend
    substitutes at run time; with live=False (a backend whose
    runtime cannot substitute them yet) they seal as null /
    static, and its chains stand PARTIALLY BOUND, saying so."""
    ceilings = {k: v for k, v in _CEIL_SENTINELS.items()}
    # sentinel keys are the object's own key names
    ceilings = {"bridge_allow": _CEIL_SENTINELS["bridge_allow"],
                "bridge_root": _CEIL_SENTINELS["bridge_root"],
                "hand_allow": _CEIL_SENTINELS["hand_allow"],
                "hand_root": _CEIL_SENTINELS["hand_root"]}
    obj = _authority_obj(src, program, ceilings)
    obj["bindings"] = _bindings_template(src, base_dir, engine,
                                         live)
    return _leg_canon(obj)


# ------------------------------------------------------------ bindings
# REPAIR-001 (Independent Usage Review 001, P0-1): the genesis
# of a run COMMITS to what the run was — the exact source
# (source_sha256, sealed since the 2.6 leg), the resolved
# transitive dependency sources, the invocation arguments, and
# the printed output — so a replay checks the record against
# the program in front of it instead of re-enacting testimony
# about a program that may have changed since. The fields are
# additive: verifiers that predate them judge the chain exactly
# as before, and a chain without them is LEGACY SCOPE — it
# verifies and replays as it always did, labeled in plain words
# as chain/event replay only.

def _dependency_digests(src, base_dir):
    """The resolved transitive dependency sources of a program:
    [{"spec": ..., "sha256": ...}] sorted by (spec, digest), one
    entry per distinct (spec, resolved file) the loader would
    load, the digest over the file's raw bytes. Resolution
    mirrors the loader's: 'std/...' against the tree's std/,
    anything else relative to the importing file's directory.
    None when any import cannot be resolved — the run itself
    faults on that in the open, and an unresolvable tree
    commits to nothing."""
    found = {}

    def visit(spec, bdir, seen):
        try:
            path = _resolve_module_path(spec, bdir)
        except OlaError:
            return False
        key = os.path.abspath(path)
        if key in seen:
            return True
        seen = seen | {key}
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            return False
        digest = hashlib.sha256(raw).hexdigest()
        # REPAIR-INVENTORY-004 (objective 4): in capsule
        # mode this re-read is checked against the verified
        # manifest like every other read — the bindings may
        # not name bytes the capsule was not verified under
        _cap = RUNTIME.get("capsule")
        if _cap is not None:
            _want = _cap["manifest"].get(key)
            if _want is not None and _want != digest:
                raise OlaError(
                    f"CAPSULE_LOAD_DIGEST_DISAGREES — the "
                    f"dependency '{spec}' no longer "
                    f"recomputes to the digest the capsule "
                    f"was verified under; the bindings "
                    f"refuse it (REPAIR-INVENTORY-004)")
        found[(spec, digest)] = {"spec": spec, "sha256": digest}
        ok = True
        for sub in _scan_imports(raw.decode("utf-8", "replace")):
            if not visit(sub, os.path.dirname(path), seen):
                ok = False
        return ok

    for spec in _scan_imports(src):
        if not visit(spec, base_dir, set()):
            return None
    return [found[k] for k in sorted(found)]


def _args_canon(args):
    return json.dumps(list(args), ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def _args_salt(src, deps):
    """The argument commitment's salt, DERIVED from the program
    (its source digest + its dependency digests), never random.
    Eri's chains are reproducible — the same program, run twice
    with the same arguments, seals the identical genesis on
    every backend — and a per-run random salt would make every
    head unique and quietly repeal that property (the VM
    conformance proof caught exactly that within the hour).
    Derivation keeps the salt's real protection: commitments
    are program-bound, so no precomputed table can match
    arguments to commitments across programs. What it does not
    buy is secrecy from a guesser: a holder of the record can
    test a guessed argument list against the commitment for
    THIS program and learn whether the guess is right. The
    commitment hides arguments from readers of the record; it
    is not encryption, and it does not pretend to be."""
    material = ("eri-bind-args-v1"
                + hashlib.sha256(src.encode()).hexdigest()
                + _leg_canon(deps))
    return hashlib.sha256(material.encode()).hexdigest()[:32]


def _args_commitment(args, salt):
    """A salted hash commitment to the invocation arguments.
    The record carries the commitment, never the arguments: a
    reader of the testimony learns THAT a replay's arguments
    match, not WHAT they were."""
    commit = hashlib.sha256(
        bytes.fromhex(salt) + _args_canon(args)).hexdigest()
    return {"salt": salt, "commit": commit}


def _args_commitment_holds(recorded, args):
    if not isinstance(recorded, dict):
        return False
    try:
        return _args_commitment(
            args, recorded["salt"])["commit"] == recorded["commit"]
    except (KeyError, TypeError, ValueError):
        return False


def _bindings_obj(src, base_dir, engine, runtime):
    deps = _dependency_digests(src, base_dir)
    b = {"v": 1,
         "deps": deps,
         "args": _args_commitment(RUNTIME.get("program_args") or [],
                                  _args_salt(src, deps)),
         "backend": {"engine": engine, "runtime": runtime},
         "output": "sha256-v1"}
    chk = RUNTIME.get("checked")
    if chk:
        # P1-B: a --checked run seals the passed check into the
        # same commitments — the check verdict, its counts, and
        # the exact source + dependency digests it judged, so
        # the run's testimony states what was checked, on what.
        b["check"] = {"verdict": "pass",
                      "examples": chk.get("examples"),
                      "checks": chk.get("checks"),
                      "source_sha256": hashlib.sha256(
                          src.encode()).hexdigest(),
                      "deps": deps}
    lock = _lock_binding(base_dir)
    if lock is not None:
        b["lock"] = lock
    cap = RUNTIME.get("capsule")
    if cap is not None:
        # REPAIR-INVENTORY-003 (§6.1): a capsule run's
        # bindings state the capsule's identity — per
        # package, the inventory digest the capsule
        # recomputes to (the capsule identity IS that
        # digest for a path-preserving materialization;
        # the bridge is proven by the program's B4, not
        # asserted here) — plus the mode marker, the
        # threat-model version, and the refusal classes in
        # force. Additive like "lock": a plain run's record
        # is unchanged.
        b["capsule"] = cap["terms"]
    return b


def _lock_binding(base_dir):
    """The lockfile identity a pinned run stands under (2.9.2,
    deep-trial finding 1): when an eri.lock.json stands beside
    the program, the genesis bindings name it — the lockfile's
    own digest, and per package the pin (name, version, archive
    sha256) plus the install inventory's digest — beside the
    actual dependency digests bound above. So a receipt that
    claims a pinned run identifies the pin it ran under, not
    only the files it happened to load. A run with no lockfile
    binds nothing here; the field is additive, and judged from
    the record alone, like every binding. (Since
    REPAIR-INVENTORY-001, a CHECKED run reaches this binding
    only after the gate has recomputed the inventory digest
    from the tree and found it equal to the stored value it
    copies here — for checked runs the copied value is the
    recomputed one; plain runs are unchanged and unenforced,
    exactly as before.)"""
    p = os.path.join(base_dir, "eri.lock.json")
    try:
        with open(p, "rb") as f:
            raw = f.read()
        lock = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        return None
    pkgs = []
    for name in sorted(lock.get("packages", {})):
        e = lock["packages"][name]
        item = {"name": e.get("name", name),
                "version": e.get("version"),
                "sha256": e.get("sha256")}
        if e.get("inventory_sha256"):
            item["inventory_sha256"] = e["inventory_sha256"]
        pkgs.append(item)
    if not pkgs:
        return None
    return {"lockfile_sha256": hashlib.sha256(raw).hexdigest(),
            "packages": pkgs}


def _bindings_template(src, base_dir, engine, live=True):
    deps = _dependency_digests(src, base_dir)
    if live:
        # the salt is a compile-time fact (derived from the
        # program, like the digests); only the commitment —
        # which needs the run's actual arguments — and the
        # runtime string are sentinels
        args = {"salt": _args_salt(src, deps),
                "commit": "ERI-BIND-ARGS-COMMIT"}
        runtime = "ERI-BIND-RUNTIME"
    else:
        args = None
        runtime = engine
    return {"v": 1,
            "deps": deps,
            "args": args,
            "backend": {"engine": engine, "runtime": runtime},
            "output": "sha256-v1"}


_BINDING_PARTS = ("source", "dependencies", "arguments", "output")


def _chain_scope(data):
    """What a chain's testimony binds (REPAIR-001). Returns
    (label, parts): label is 'legacy' when the genesis carries
    no bindings, 'bound' when source, dependencies, arguments
    and an output commitment are all sealed, 'partial' between;
    parts names the committed components. Judged from the
    record alone — the same reading the standalone verifier
    makes."""
    gen = None
    if data and isinstance(data[0], dict) \
            and data[0].get("kind") == "genesis":
        try:
            gen = json.loads(data[0].get("detail") or "")
        except (ValueError, TypeError):
            gen = None
    if not isinstance(gen, dict) \
            or not isinstance(gen.get("bindings"), dict):
        return "legacy", []
    b = gen["bindings"]
    parts = []
    if gen.get("source_sha256"):
        parts.append("source")
    if isinstance(b.get("deps"), list):
        parts.append("dependencies")
    if isinstance(b.get("args"), dict):
        parts.append("arguments")
    if b.get("output") == "sha256-v1" and any(
            isinstance(e, dict) and e.get("kind") == "output"
            for e in data):
        parts.append("output")
    if all(p in parts for p in _BINDING_PARTS):
        return "bound", parts
    return "partial", parts


def _note_output(text):
    """Feed one printed line into the run's output commitment
    (REPAIR-001): the genesis declares the method; the run's
    'output' entry seals the digest of exactly what the print
    statement put on stdout, line by line, in emission order
    (branch prints in their flushed order, as they print)."""
    h = RUNTIME.get("out_hash")
    if h is None:
        h = RUNTIME["out_hash"] = hashlib.sha256()
    data = (text + "\n").encode("utf-8")
    h.update(data)
    RUNTIME["out_bytes"] = RUNTIME.get("out_bytes", 0) + len(data)
    RUNTIME["out_lines"] = RUNTIME.get("out_lines", 0) + 1


def _seal_output_commitment():
    h = RUNTIME.get("out_hash")
    digest = h.hexdigest() if h is not None \
        else hashlib.sha256(b"").hexdigest()
    receipt("output",
            f"output commitment sha256={digest} "
            f"bytes={RUNTIME.get('out_bytes', 0)} "
            f"lines={RUNTIME.get('out_lines', 0)}")


def _seal_genesis(src, program):
    rp = RUNTIME.get("replay")
    if rp is not None:
        # Replay re-enacts the RECORDED run: its authority leg
        # is the recorded one, sealed verbatim. The replay
        # host's own ceilings govern whether the replay may
        # run at all, but they are not the recorded run's
        # authority — re-sealing them would diverge every
        # cross-host replay at entry 0 (the hand-unavailable
        # replay is exactly that case). A recorded chain with
        # no genesis entry (pre-leg testimony) replays with
        # none: historical chains replay in their own terms.
        detail = rp.get("recorded_genesis")
        if detail is not None:
            receipt("genesis", detail)
        return
    receipt("genesis", authority_leg_detail(src, program))


def _replay_take(what):
    """In replay mode, hand back the next recorded power entry so the
    builtin answers from testimony instead of touching the world.
    Returns None in a normal run."""
    rp = RUNTIME.get("replay")
    if not rp:
        return None
    if rp["pos"] >= len(rp["queue"]):
        raise OlaError(
            f"REPLAY DIVERGED: the program used {what}, which the "
            f"recorded run never did")
    e = rp["queue"][rp["pos"]]
    rp["pos"] += 1
    return e

def _replay_expect(entry, detail):
    if entry["detail"] != detail:
        raise OlaError(
            f"REPLAY DIVERGED at entry {entry['i']}: the record says "
            f"'{entry['detail']}' but the program now does '{detail}'")

def _replay_data(entry, what):
    if "data" not in entry:
        raise OlaError(
            f"REPLAY IMPOSSIBLE at entry {entry['i']}: this receipt "
            f"predates replay recording — no captured {what}. Re-run "
            f"the program to record a replayable run")
    return entry["data"]

def _atomic_write(path, text):
    """Write a file atomically (stone #40): the content
    lands in a sibling temp file, is flushed to disk, and
    is renamed over the target — a kill at any moment
    leaves the OLD file whole or the NEW file whole,
    never a torn half of either. Testimony writes go
    through here, so a flush interrupted by a crash
    resolves to a complete snapshot or the one before
    it, never to a partial file that later reads as
    testimony."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        dfd = os.open(os.path.dirname(
            os.path.abspath(path)), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


SIGNATURE_FORMAT = "ola-signature-2"
SIGNATURE_PROFILES = ("v1", "legacy")


def _parse_sidecar_text(text):
    """Parse a sidecar's JSON text pair-preservingly
    (TESTIFY 005). Returns (side, dup): side is the ordinary
    dict — the last value of a repeated key wins, exactly as
    every parser here has always read it — and dup is the
    first duplicated declaration field ("format" before
    "profile") among the text's TOP-LEVEL keys, or None.
    A declaration two judges could read two ways is refused
    by name (TESTIFY 005 FREEZE §3 step 0); it is never
    normalized."""
    tops = []

    def _hook(pairs):
        tops.append(pairs)
        return dict(pairs)

    side = json.loads(text, object_pairs_hook=_hook)
    dup = None
    if isinstance(side, dict) and tops:
        keys = [k for k, _v in tops[-1]]
        for field in ("format", "profile"):
            if keys.count(field) > 1:
                dup = field
                break
    return side, dup


def _signature_judgment(side, head, pk, sig,
                        require_profile=None,
                        require_declared=False,
                        dup_field=None):
    """Judge a non-segmented sidecar's signature under
    TESTIFY 004's declaration semantics (Shape B). Returns a
    dict: outcome (valid / invalid / mismatch / unknown /
    malformed / policy / pin / degenerate), the raw profile
    where one is established, the exact fault token where
    the outcome is a refusal, and the verdict-line suffix
    the naming serializations fix (FREEZE §3). The
    segmented form is judged elsewhere and is untouched:
    its signature lives inside the manifest it signs."""
    degen = eriid.degenerate_signature(sig, pk)
    if degen is not None:
        return {"outcome": "degenerate", "error": degen,
                "profile": None, "suffix": None}
    # TESTIFY 005: presence is a property of the sidecar TEXT.
    # A key present with a null value is declaration material
    # present — it is not an absent key, and it never reaches
    # the compatibility branch (FREEZE §3).
    fmt_present = "format" in side
    prof_present = "profile" in side
    fmt = side.get("format")
    prof = side.get("profile")
    if dup_field is not None:
        return {"outcome": "malformed",
                "error": "signature_declaration_malformed: "
                         "duplicate_" + dup_field,
                "profile": None, "suffix": None}
    if fmt_present and fmt is None:
        return {"outcome": "malformed",
                "error": "signature_declaration_malformed: "
                         "format_null",
                "profile": None, "suffix": None}
    if prof_present and prof is None:
        return {"outcome": "malformed",
                "error": "signature_declaration_malformed: "
                         "profile_null",
                "profile": None, "suffix": None}
    if fmt is not None and not isinstance(fmt, str):
        return {"outcome": "malformed",
                "error": "signature_declaration_malformed: "
                         "format_not_a_string",
                "profile": None, "suffix": None}
    if prof is not None and not isinstance(prof, str):
        return {"outcome": "malformed",
                "error": "signature_declaration_malformed: "
                         "profile_not_a_string",
                "profile": None, "suffix": None}
    if fmt is not None and fmt != SIGNATURE_FORMAT:
        return {"outcome": "unknown",
                "error": f"signature_format_unknown: {fmt}",
                "profile": prof, "suffix": None}
    if fmt_present != prof_present:
        detail = ("profile_without_format" if not fmt_present
                  else "format_without_profile")
        return {"outcome": "malformed",
                "error": "signature_declaration_malformed: "
                         + detail,
                "profile": prof, "suffix": None}
    if fmt is not None:
        suffix = (f" [profile: {prof}; declared: "
                  f"{SIGNATURE_FORMAT}]")
        if prof not in SIGNATURE_PROFILES:
            return {"outcome": "unknown",
                    "error": "signature_profile_unknown: "
                             + prof,
                    "profile": prof, "suffix": suffix}
        msg = (f"receipt-chain-v2:{fmt}:{prof}:{head}"
               ).encode()
        if not eriid.checkvalid(sig, msg, pk):
            return {"outcome": "mismatch",
                    "error": "signature_profile_mismatch: "
                             + prof,
                    "profile": prof, "suffix": suffix}
        if require_profile is not None \
                and prof != require_profile:
            return {"outcome": "pin",
                    "error": "signature_profile_pin_mismatch: "
                             f"required {require_profile}; "
                             f"declared {prof}",
                    "profile": prof, "suffix": suffix}
        return {"outcome": "valid", "error": None,
                "profile": prof, "suffix": suffix,
                "declaration": "declared"}
    # historical form: the compatibility policy
    if require_declared:
        return {"outcome": "policy",
                "error": "compatibility_declined",
                "profile": None,
                "suffix": " [profile: none; policy: "
                          "compatibility_declined]"}
    profile = None
    if eriid.checkvalid(
            sig, ("receipt-chain-v1:" + head).encode(), pk):
        profile = "v1"
    elif eriid.checkvalid(sig, head.encode(), pk):
        profile = "legacy"
    if profile is None:
        return {"outcome": "invalid",
                "error": "signature_invalid",
                "profile": None,
                "suffix": " [profile: none; inferred: "
                          "compatibility policy]"}
    suffix = (f" [profile: {profile}; inferred: "
              f"compatibility policy]")
    if require_profile is not None:
        return {"outcome": "pin",
                "error": "signature_profile_pin_unsatisfied: "
                         f"required {require_profile}; "
                         "no authenticated declaration",
                "profile": profile, "suffix": suffix}
    return {"outcome": "valid", "error": None,
            "profile": profile, "suffix": suffix,
            "declaration": "inferred"}


def _dump_receipts(out, receipt_list):
    """Write a receipts file and its signature sidecar, in
    exactly the form main() writes at the end of a run — the
    one writer every flush goes through, so a chain flushed
    mid-run (the server, stone #29) is byte-for-byte the
    chain the run's end would have written.

    Under a declared retention rule in a serving run (the
    Rollback stone, v1.23), the writer is the segment
    manager instead: the file at `out` becomes a manifest
    and the testimony lives in segment files and seals.
    The manager is born at the first flush that finds a
    server bound and a rule declared; a run that never
    serves keeps the legacy form byte-for-byte, rule or
    no rule — retention is a discipline for testimony
    that would otherwise never stop growing."""
    if RUNTIME.get("seg_blocked"):
        # a resume was refused (stone #40): the testimony
        # on disk is another life of this program, and
        # this run — which has already faulted with the
        # refusal — writes NOTHING over it. The family's
        # own files stay exactly as they were found.
        return
    seg = RUNTIME.get("seg")
    if seg is None and RUNTIME.get("retention") \
            and RUNTIME.get("serving") \
            and RUNTIME.get("mode") == "run":
        try:
            seg = _SegChain(out, RUNTIME["retention"])
        except OlaError as ex:
            RUNTIME["seg_blocked"] = str(ex)
            raise
        RUNTIME["seg"] = seg
    if seg is not None:
        seg.dump()
        return
    _atomic_write(out, json.dumps(receipt_list, indent=1))
    sk, pk = eriid.load_identity()
    # TESTIFY 004 (Shape B): a fresh seal is new-format
    # material — the sidecar declares its format and
    # profile, and both are inside the signed message. The
    # declared profile is the run's signing profile
    # (--signature-profile; default legacy, the profile
    # this toolchain's runs have historically signed
    # under).
    _prof = RUNTIME.get("signature_profile") or "legacy"
    _msg = (f"receipt-chain-v2:{SIGNATURE_FORMAT}:{_prof}:"
            f"{RUNTIME['chain']}").encode()
    sig = eriid.sign(_msg, sk, pk)
    sig_out = out.replace(".receipts.json", ".receipts.sig.json")
    _atomic_write(sig_out, json.dumps(
        {"pubkey": pk.hex(), "head": RUNTIME["chain"],
         "signature": sig.hex(), "format": SIGNATURE_FORMAT,
         "profile": _prof}, indent=1))


# ------------------------------------------------- the Rollback stone
# Stone #33 (v1.23): testimony that can age — the Rollback
# strategy (a window, flagged keepers, and a letting-go
# you can prove) brought into the language.
#
# The problem, measured (ROLLBACK-MEMORY-MEASURED.md):
# a serve program seals ~77 receipts per request, holds
# the WHOLE chain in RAM, and rewrites the whole chain
# file after every request — quadratic write volume,
# unbounded memory, across a server's declared lifetime.
# One-shot runs are untouched by all of this: a fresh
# process starts a fresh chain and overwrites a small
# file. Retention is for residents.
#
# The declaration, in the budget family:
#
#     retain segment 100 window 500
#
# Entries are grouped into segments of S consecutive
# entries. The live chain — in RAM and on disk — holds
# only the newest W entries (the window, a whole number
# of segments). When the window overflows, the oldest
# segment EXPIRES, as a witnessed act in three movements:
#   1. an 'expiry' receipt is sealed into the live chain
#      attesting the segment's seal (its span, its head,
#      the rule, the moment) — the letting-go is itself
#      testimony, signed like everything else;
#   2. a seal record — the segment's hash-only
#      attestation, carrying the attestation entry's
#      hash — is appended to the seals file (append-only;
#      seals are never rewritten);
#   3. the segment's entries leave memory and their
#      file is deleted. The content is gone; the proof
#      remains, and the chain verifies SEAMLESSLY across
#      the boundary: a seal stands in the walk exactly
#      where its segment stood, contributing the head
#      the next entry already points to.
#
# On disk, for a program x.ola with retention:
#   x.ola.receipts.json       the manifest (small: the
#                             rule, the totals, the head,
#                             the live segment index) —
#                             rewritten per flush, bounded
#   x.ola.seg-NNNNNN.json     one file per live segment,
#                             written while the segment
#                             grows, frozen when it closes,
#                             deleted when it expires
#   x.ola.seals.jsonl         the seals, one per line,
#                             appended at expiry, never
#                             rewritten
#   x.ola.receipts.sig.json   the sidecar: the signature
#                             now covers a digest of the
#                             manifest, which names the
#                             last seal's hash — so every
#                             seal is under the author's
#                             signature, not just the head.
#
# Replay after expiry is stated plainly, here and in
# DESIGN: seals verify forever, but a run can only be
# RE-LIVED while its testimony is live. Expiry trades
# replayability for bounded retention — the program's
# own declared trade, never a silent one.

def _retain_rule(seg_v, win_v):
    """Judge a retention rule's two numbers — the one
    wording the checker (for literals) and the runtime
    (for computed values) share."""
    if not _is_number(seg_v) or not float(seg_v).is_integer() \
            or seg_v < 1:
        raise OlaError(
            f"RETAIN BROKEN: the segment size must be a whole "
            f"number of entries, 1 or more, got {fmt(seg_v)}")
    if not _is_number(win_v) or not float(win_v).is_integer() \
            or win_v < seg_v:
        raise OlaError(
            f"RETAIN BROKEN: the window ({fmt(win_v)} entries) "
            f"must hold at least one whole segment "
            f"({fmt(seg_v)} entries)")
    if int(win_v) % int(seg_v) != 0:
        raise OlaError(
            f"RETAIN BROKEN: the window ({fmt(win_v)} entries) "
            f"must be a whole number of segments of "
            f"{fmt(seg_v)} — testimony is let go one whole "
            f"segment at a time")
    return int(seg_v), int(win_v)


def _declare_retention(seg_v, win_v):
    seg_n, win_n = _retain_rule(seg_v, win_v)
    seg = RUNTIME.get("seg")
    if seg is not None and (seg.S, seg.W) != (seg_n, win_n):
        raise OlaError(
            f"RETAIN BROKEN: testimony has already segmented "
            f"under 'segment {seg.S} window {seg.W}' — the "
            f"retention rule cannot change mid-run")
    RUNTIME["retention"] = (seg_n, win_n)


def _seg_canon(obj):
    """The canonical JSON a seal, an attestation and a
    manifest digest are all hashed over — one form, so a
    value hashed at writing time rehashes identically at
    verification time."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


# -------------------------------------- restart-proof testimony
# Stone #40 (v1.30): testimony belongs to the PROGRAM,
# not to the process. Stone #33's machinery treated a
# serving run's chain as that run's own: a restarted
# program began a fresh manifest while its seals went
# into the PREVIOUS life's append-only seals file, and
# the family no longer verified — found live on the box
# (Fleet Status: 12 seals on disk against a manifest
# that knew 1). Now, when the segment manager is born
# over an existing family, it RESUMES it:
#
#   * the manifest is the COMMIT RECORD. Since this
#     stone it carries its author's signature inside it
#     (the digest is taken over the manifest without
#     its 'pubkey'/'signature' fields), written in one
#     atomic rename — manifest and signature can no
#     longer be torn apart by a kill between two file
#     writes. The sidecar is still written, as a copy
#     the status page reads; the manifest is the
#     authority. (Families written before this stone
#     carry no embedded signature; for them the
#     sidecar's signature over the manifest digest
#     remains the authority, exactly as in v1.23.)
#   * a flush writes in commit order: segment files,
#     then appended seals, then the sidecar, then the
#     manifest — and only AFTER the manifest names a
#     letting-go are the expired segment's files pruned.
#     Anything on disk that no signed manifest names —
#     a seal appended but never committed, entries
#     flushed into a segment past the manifest's word,
#     a segment file the manifest never heard of — is
#     UNCOMMITTED SCRAP. Resume alone may clear scrap,
#     and only scrap: it truncates seals and segment
#     tails back to the manifest's word and removes
#     orphan files, then re-judges the whole family
#     before adopting it. What a signed manifest names
#     is never altered by a resume.
#   * adoption is judged, not assumed: the family must
#     verify whole (the verifier's own walk), the
#     manifest's rule must be the rule this program
#     declares (a changed rule across a restart is
#     RETAIN BROKEN — testimony is never reinterpreted
#     under a new rule), and the family's author must
#     be THIS installation's identity (a foreign
#     family's testimony is refused by name, never
#     adopted). A family that fails any of these is
#     left exactly as found, and the run faults with
#     the refusal — writing nothing over it.
#   * the current run's own fresh entries (sealed since
#     the process started, on a chain of their own) are
#     REBASED onto the resumed chain — renumbered,
#     re-linked, re-hashed — and a 'testimony resumed'
#     entry seals the adoption itself, so the restart
#     is a witnessed event inside the testimony it
#     continues. A restart is a pause, not a new life.

def _manifest_digest(manifest):
    """The digest a segmented manifest is signed over:
    the canonical manifest without its signature fields
    (stone #40's embedded form)."""
    body = {k: v for k, v in manifest.items()
            if k not in ("pubkey", "signature")}
    return hashlib.sha256(_seg_canon(body).encode()).hexdigest()


def _family_author(out, manifest):
    """Judge who authored a testimony family and whether
    its signature holds. Returns (pubkey_bytes, ok, how)
    — how names the form judged: 'embedded' (the
    manifest's own signature, stone #40) or 'sidecar'
    (the v1.23 form). A missing or malformed signature
    record answers ok=False."""
    if manifest.get("signature") and manifest.get("pubkey"):
        try:
            pk = bytes.fromhex(manifest["pubkey"])
            sig = bytes.fromhex(manifest["signature"])
        except (ValueError, TypeError):
            return None, False, "embedded"
        digest = _manifest_digest(manifest)
        return pk, eriid.checkvalid(
            sig, digest.encode(), pk), "embedded"
    sig_path = out.replace(".receipts.json",
                           ".receipts.sig.json")
    try:
        with open(sig_path) as f:
            side = json.load(f)
        pk = bytes.fromhex(side["pubkey"])
        sig = bytes.fromhex(side["signature"])
    except (OSError, ValueError, KeyError, TypeError,
            json.JSONDecodeError):
        return None, False, "sidecar"
    digest = hashlib.sha256(
        _seg_canon(manifest).encode()).hexdigest()
    ok = side.get("manifest") == digest and eriid.checkvalid(
        sig, digest.encode(), pk)
    return pk, ok, "sidecar"


class _SegChain:
    """The segment manager: owns a serving run's testimony
    on disk once retention is declared. The live entries
    are RUNTIME["receipts"] itself (shared, never copied);
    this class tracks the seals, the totals and which
    segment files are owed a write."""

    def __init__(self, out, rule):
        self.out = out
        self.S, self.W = rule
        self.seals_path = out.replace(".receipts.json",
                                      ".seals.jsonl")
        self.seals_count = 0
        self.sealed_entries = 0
        self.last_seal_hash = "GENESIS"
        self.flushed = {}      # segment index -> entries written
        self.compacting = False
        self.pending_seals = []   # seals sealed in RAM, not
                                  # yet appended (stone #40:
                                  # appended by dump, in
                                  # commit order)
        self.pending_prune = []   # segment indexes whose
                                  # files go only after the
                                  # manifest names the seal
        self._resume()

    # ------------------------------------------ resume (stone #40)

    def _refuse(self, msg):
        raise OlaError(f"TESTIMONY RESUME REFUSED — {msg}")

    def _resume(self):
        """Adopt the testimony family already on disk, if
        there is one. No family (or only a legacy chain
        file, which a fresh segmented run replaces as it
        always has) means a fresh start and no work here.
        A segmented family is reconciled, judged, and —
        only if it stands whole, under this program's
        rule, by this installation's hand — continued."""
        if not os.path.exists(self.out):
            return
        try:
            with open(self.out) as f:
                manifest = json.load(f)
        except (OSError, json.JSONDecodeError):
            return  # not readable as a manifest; the
                    # writer's fresh start is the standing
                    # behaviour for anything else
        if not isinstance(manifest, dict) \
                or manifest.get("format") != "ola-testimony-2":
            return  # a legacy chain file: fresh start
        # the rule is the family's constitution — a
        # restart under a different one is a refusal,
        # never a reinterpretation
        if (manifest.get("segment"), manifest.get("window")) \
                != (self.S, self.W):
            raise OlaError(
                f"RETAIN BROKEN: the testimony on disk was "
                f"segmented under 'segment "
                f"{manifest.get('segment')} window "
                f"{manifest.get('window')}', but this "
                f"program declares 'segment {self.S} "
                f"window {self.W}' — the retention rule "
                f"cannot change across a restart, and the "
                f"old testimony is not reinterpreted "
                f"under a new one")
        # authorship: the family must be THIS
        # installation's testimony, signed and holding
        _, my_pk = eriid.load_identity()
        pk, sig_ok, _how = _family_author(self.out, manifest)
        if pk is None:
            self._refuse(
                "the testimony on disk carries no usable "
                "signature record — this installation "
                "cannot prove the testimony is its own, "
                "and unproven testimony is not adopted")
        if pk != my_pk:
            self._refuse(
                f"the testimony on disk was signed by "
                f"{eriid.fingerprint(pk)}, but this "
                f"installation is {eriid.fingerprint(my_pk)} "
                f"— a program does not adopt another "
                f"identity's testimony")
        if not sig_ok:
            self._refuse(
                "the signature over the testimony's "
                "manifest does not hold — the record was "
                "rewritten or its last writing was "
                "interrupted before it could be signed "
                "whole; what cannot be proven is not "
                "adopted")
        self._clear_scrap(manifest)
        judged = _judge_segmented(self.out, manifest)
        if judged:
            self._refuse(judged[1])
        # adopt: the family's live entries become this
        # run's chain, and the run's own fresh entries
        # are rebased onto its head — renumbered,
        # re-linked, re-hashed — so the testimony
        # continues as ONE chain
        _seals, live, _f = _load_segmented(self.out, manifest)
        total = manifest["entries_total"]
        head = manifest["head"]
        fresh = list(RUNTIME["receipts"])
        prev = head
        for j, e in enumerate(fresh):
            e["i"] = total + j
            e["prev"] = prev
            e["hash"] = _chain_hash(e["i"], e["kind"],
                                    e["detail"], e["prev"],
                                    e.get("data"))
            prev = e["hash"]
        RUNTIME["receipts"] = live + fresh
        RUNTIME["chain"] = prev
        RUNTIME["chain_len"] = total + len(fresh)
        self.seals_count = manifest["seals_count"]
        self.sealed_entries = manifest["sealed_entries"]
        self.last_seal_hash = manifest["last_seal"]
        self.flushed = {d["segment"]: d["count"]
                        for d in manifest["segments"]}
        self._drop_orphans(manifest)
        receipt(
            "run",
            f"testimony resumed — {total} entries on "
            f"disk ({manifest['live_entries']} live, "
            f"{manifest['sealed_entries']} resting in "
            f"{manifest['seals_count']} seals) continue "
            f"under retain segment {self.S} window "
            f"{self.W}; the chain did not restart")

    def _clear_scrap(self, manifest):
        """Remove what no signed manifest names (stone
        #40's commit order makes such scrap possible
        whenever a flush is interrupted): seal lines
        past the manifest's count — including a torn
        final line — and segment entries flushed past a
        descriptor's word. Nothing the manifest names
        is touched; a loss INSIDE the manifest's word
        is not scrap and is left for the judge."""
        base = os.path.dirname(os.path.abspath(self.out))
        seals_name = manifest["seals_file"]
        seals_path = os.path.join(base, seals_name)
        want = manifest["seals_count"]
        if os.path.exists(seals_path):
            with open(seals_path) as f:
                lines = f.read().splitlines()
            good = []
            for line in lines:
                if not line.strip():
                    continue
                try:
                    json.loads(line)
                except json.JSONDecodeError:
                    break  # a torn tail: everything from
                           # here was never committed
                good.append(line)
            if len(good) > want:
                good = good[:want]
            if len(good) != len([l for l in lines
                                 if l.strip()]):
                _atomic_write(
                    seals_path,
                    "".join(l + "\n" for l in good))
        elif want:
            pass  # a seals file the manifest counts is
                  # missing entirely — the judge names it
        for desc in manifest["segments"]:
            p = os.path.join(base, desc["file"])
            if not os.path.exists(p):
                continue  # missing testimony: the judge
                          # names it; scrap-clearing never
                          # invents or excuses a loss
            try:
                with open(p) as f:
                    part = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue  # unreadable: the judge names it
            if isinstance(part, list) \
                    and len(part) > desc["count"]:
                tail = part[desc["count"]:]
                head_e = part[desc["count"] - 1] \
                    if desc["count"] else None
                chains = head_e is not None and all(
                    tail[k]["i"] == desc["to"] + 1 + k and
                    tail[k]["prev"] == (
                        head_e["hash"] if k == 0
                        else tail[k - 1]["hash"])
                    for k in range(len(tail)))
                if chains:
                    # entries a dying flush wrote past
                    # the manifest's word: never signed,
                    # never committed — the segment goes
                    # back to exactly what was attested
                    _atomic_write(
                        p, json.dumps(part[:desc["count"]],
                                      indent=1))
                    self.flushed[desc["segment"]] = \
                        desc["count"]

    def _drop_orphans(self, manifest):
        """Segment files no manifest descriptor names —
        a sealed segment whose prune was interrupted,
        or a new segment a dying flush began — are
        removed once the family has been adopted. They
        are not testimony (nothing signed ever named
        them); leaving them would litter the family's
        directory with plausible-looking fragments."""
        base = os.path.dirname(os.path.abspath(self.out))
        keep = {d["file"] for d in manifest["segments"]}
        stem = os.path.basename(self.out).replace(
            ".receipts.json", ".seg-")
        try:
            names = os.listdir(base)
        except OSError:
            return
        for n in names:
            if n.startswith(stem) and n.endswith(".json") \
                    and n not in keep:
                try:
                    os.remove(os.path.join(base, n))
                except OSError:
                    pass

    def seg_path(self, k):
        return self.out.replace(
            ".receipts.json", f".seg-{k:06d}.json")

    def _expire_oldest(self, live):
        """Expire the oldest live segment: witness the
        letting-go in the chain, append its seal, then let
        the content go. The order is the proof — the
        attestation is sealed BEFORE the seal rests, so a
        seal without a witness in the chain cannot be
        produced by this machinery at all."""
        seg_entries = live[:self.S]
        first, last = seg_entries[0], seg_entries[-1]
        if len(seg_entries) != self.S \
                or first["i"] % self.S != 0 \
                or last["i"] != first["i"] + self.S - 1:
            # the window only ever lets go of whole,
            # aligned segments — anything else is a bug in
            # this machinery, and it stops the run rather
            # than seal a seal that does not describe the
            # testimony it replaces
            raise OlaError(
                "RETAIN BROKEN: the window's edge does not "
                "fall on a whole segment — the retention "
                "machinery refuses to seal a partial one")
        core = {"seal": first["i"] // self.S,
                "from": first["i"], "to": last["i"],
                "count": len(seg_entries), "head": last["hash"],
                "prev": first["prev"],
                "rule": f"segment {self.S} window {self.W}",
                "expired_at": time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        self.compacting = True
        try:
            receipt("expiry",
                    f"segment {core['seal']} expired — "
                    f"{core['count']} entries let go into "
                    f"their seal under retain {core['rule']}",
                    data=_seg_canon(core))
        finally:
            self.compacting = False
        att = RUNTIME["receipts"][-1]
        seal = dict(core)
        seal["attested_by"] = att["hash"]
        seal["attested_at"] = att["i"]
        seal["seal_prev"] = self.last_seal_hash
        seal["witnessed"] = [e["hash"] for e in seg_entries
                             if e["kind"] == "expiry"]
        line = _seg_canon(seal)
        # stone #40's commit order: the seal line is
        # appended and the segment file pruned by dump(),
        # around the manifest that names them — the seal
        # is QUEUED here, never written ahead of the
        # flush that commits it, so an interrupted flush
        # leaves at most uncommitted scrap (which a
        # resume clears), never a committed-looking seal
        # no manifest knows
        self.pending_seals.append(line)
        self.pending_prune.append(core["seal"])
        self.last_seal_hash = hashlib.sha256(
            line.encode()).hexdigest()
        self.seals_count += 1
        self.sealed_entries += core["count"]
        del live[:self.S]
        self.flushed.pop(core["seal"], None)

    def _compact(self):
        live = RUNTIME["receipts"]
        while len(live) > self.W and not self.compacting:
            self._expire_oldest(live)

    def _write_segments(self):
        live = RUNTIME["receipts"]
        by_seg = {}
        for e in live:
            by_seg.setdefault(e["i"] // self.S, []).append(e)
        for k, entries in by_seg.items():
            if self.flushed.get(k) != len(entries):
                _atomic_write(self.seg_path(k),
                              json.dumps(entries, indent=1))
                self.flushed[k] = len(entries)
        return by_seg

    def dump(self):
        # commit order (stone #40): segment files first,
        # then the queued seals are appended, then the
        # sidecar, then the MANIFEST — the one atomic
        # write that commits everything before it — and
        # only then are expired segments' files pruned.
        # A kill anywhere before the manifest lands
        # leaves the previous signed snapshot governing,
        # with at most uncommitted scrap beside it.
        self._compact()
        by_seg = self._write_segments()
        if self.pending_seals:
            with open(self.seals_path, "a") as f:
                for line in self.pending_seals:
                    f.write(line + "\n")
                f.flush()
                os.fsync(f.fileno())
            self.pending_seals = []
        live = RUNTIME["receipts"]
        manifest = {
            "format": "ola-testimony-2",
            "segment": self.S, "window": self.W,
            "entries_total": RUNTIME["chain_len"],
            "sealed_entries": self.sealed_entries,
            "live_entries": len(live),
            "live_from": (live[0]["i"] if live
                          else RUNTIME["chain_len"]),
            "head": RUNTIME["chain"],
            "seals_file": os.path.basename(self.seals_path),
            "seals_count": self.seals_count,
            "last_seal": self.last_seal_hash,
            "segments": [
                {"segment": k,
                 "file": os.path.basename(self.seg_path(k)),
                 "from": entries[0]["i"], "to": entries[-1]["i"],
                 "count": len(entries)}
                for k, entries in sorted(by_seg.items())],
        }
        # the signature rides INSIDE the manifest now
        # (stone #40): one file, one atomic rename, so
        # the commit and its attestation can never be
        # torn apart. The sidecar below is a copy for
        # readers (the status page); the manifest is
        # the authority.
        digest = _manifest_digest(manifest)
        sk, pk = eriid.load_identity()
        sig = eriid.sign(digest.encode(), sk, pk)
        manifest["pubkey"] = pk.hex()
        manifest["signature"] = sig.hex()
        sig_out = self.out.replace(".receipts.json",
                                   ".receipts.sig.json")
        _atomic_write(sig_out, json.dumps(
            {"pubkey": pk.hex(), "head": RUNTIME["chain"],
             "manifest": digest,
             "signature": sig.hex()}, indent=1))
        _atomic_write(self.out, json.dumps(manifest, indent=1))
        for k in self.pending_prune:
            p = self.seg_path(k)
            if os.path.exists(p):
                os.remove(p)
        self.pending_prune = []


def _flush_receipts():
    """Write the chain as it stands, if this run is keeping
    receipts on disk. A long-lived run (a server) flushes
    after every request: testimony that exists only in a
    running process's memory is testimony a crash can take
    back, so the record reaches disk while it is still
    being made. Quiet when the run keeps no receipts file —
    the in-memory chain is untouched either way."""
    out = RUNTIME.get("receipts_file")
    if out:
        _dump_receipts(out, RUNTIME["receipts"])


def _load_segmented(path, manifest):
    """Load a segmented chain's seals and live entries.
    Returns (seals, entries, fault) — fault a named string
    when the testimony on disk is not the testimony the
    manifest describes."""
    base = os.path.dirname(os.path.abspath(path))
    seals = []
    seals_path = os.path.join(base, manifest["seals_file"])
    if manifest["seals_count"] or os.path.exists(seals_path):
        try:
            with open(seals_path) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        seals.append(json.loads(line))
        except OSError as e:
            return None, None, (
                f"the seals file {manifest['seals_file']} "
                f"cannot be read ({e.strerror or e}) — "
                f"testimony was removed and no manifest "
                f"reading can stand in for it")
        except json.JSONDecodeError as e:
            return None, None, (
                f"the seals file {manifest['seals_file']} "
                f"is not seal testimony ({e})")
    entries = []
    for desc in manifest["segments"]:
        p = os.path.join(base, desc["file"])
        try:
            with open(p) as f:
                part = json.load(f)
        except OSError:
            return None, None, (
                f"segment file {desc['file']} is missing — "
                f"entries {desc['from']}–{desc['to']} were "
                f"removed and no seal attests them")
        except json.JSONDecodeError as e:
            return None, None, (
                f"segment file {desc['file']} is not "
                f"testimony ({e})")
        if len(part) != desc["count"] or not part \
                or part[0]["i"] != desc["from"] \
                or part[-1]["i"] != desc["to"]:
            return None, None, (
                f"segment file {desc['file']} does not hold "
                f"the entries the manifest says it holds "
                f"({desc['from']}–{desc['to']})")
        entries.extend(part)
    return seals, entries, None


def _judge_segmented(path, manifest):
    """Walk a segmented family and judge it (the Rollback
    stone, v1.23): seals stand where their segments stood,
    every letting-go must be witnessed by an attestation
    in the chain itself, and the totals must be the
    manifest's own. Returns None when the family stands
    whole, else a (style, message) fault — style
    'testimony' for a TESTIMONY BROKEN verdict, 'chain'
    for the RECEIPT CHAIN BROKEN line. The verifier
    prints the fault; a resume (stone #40) refuses with
    it. The signature is NOT judged here — authorship is
    _family_author's question."""
    seals, entries, fault = _load_segmented(path, manifest)
    if fault:
        return ("testimony", fault)
    if len(seals) != manifest["seals_count"]:
        return ("testimony",
                f"the seals file holds {len(seals)} seals but "
                f"the manifest says {manifest['seals_count']} — "
                f"a seal was added or taken away")
    idx, link = 0, "GENESIS"
    prev_seal_hash = "GENESIS"
    seal_by_index = {}
    for seal in seals:
        if seal["from"] != idx:
            return ("testimony",
                    f"seal for segment {seal['seal']} claims "
                    f"entries from {seal['from']} but the chain "
                    f"stands at {idx} — a segment is missing or "
                    f"a seal was moved")
        if seal["prev"] != link:
            return ("testimony",
                    f"seal for segment {seal['seal']} does not "
                    f"stand on the chain before it — its 'prev' "
                    f"is not the testimony it claims to follow")
        if seal["count"] != seal["to"] - seal["from"] + 1:
            return ("testimony",
                    f"seal for segment {seal['seal']} says "
                    f"{seal['count']} entries across "
                    f"{seal['from']}–{seal['to']} — the count "
                    f"does not match the span")
        if seal["seal_prev"] != prev_seal_hash:
            return ("testimony",
                    f"seal for segment {seal['seal']} does not "
                    f"follow the seal before it — a seal was "
                    f"rewritten")
        prev_seal_hash = hashlib.sha256(
            _seg_canon(seal).encode()).hexdigest()
        seal_by_index[seal["seal"]] = seal
        idx = seal["to"] + 1
        link = seal["head"]
    attestations = {}   # entry hash -> (entry index, core)
    expiry_entries = []
    for e in entries:
        h = _chain_hash(e["i"], e["kind"], e["detail"],
                        e["prev"], e.get("data"))
        if e["i"] != idx or e["prev"] != link or e["hash"] != h:
            return ("chain",
                    f"RECEIPT CHAIN BROKEN at entry {idx} "
                    f"({e.get('kind')}: {e.get('detail')}) — "
                    f"the record was rewritten")
        if e["kind"] == "expiry":
            try:
                core = json.loads(e["data"])
            except (KeyError, json.JSONDecodeError):
                return ("testimony",
                        f"the expiry attestation at entry "
                        f"{e['i']} does not carry its seal — "
                        f"the letting-go was not witnessed in "
                        f"the chain's own words")
            attestations[e["hash"]] = (e["i"], core)
            expiry_entries.append(e)
        idx += 1
        link = h
    if idx != manifest["entries_total"]:
        return ("testimony",
                f"the testimony holds {idx} entries but the "
                f"manifest says {manifest['entries_total']}")
    if link != manifest["head"]:
        return ("testimony",
                "the chain's head is not the head the manifest "
                "names")
    if prev_seal_hash != manifest["last_seal"]:
        return ("testimony",
                "the seals do not end where the manifest says "
                "they end — a seal was rewritten")
    if sum(s["count"] for s in seals) != manifest["sealed_entries"]:
        return ("testimony",
                "the seals' counts do not add up to the "
                "manifest's sealed entries")
    # every letting-go witnessed, every witness accounted for
    witnessed = {}
    for seal in seals:
        for hsh in seal["witnessed"]:
            witnessed[hsh] = seal
    for seal in seals:
        ab = seal["attested_by"]
        if ab in attestations:
            at_i, core = attestations[ab]
            same = all(core.get(k) == seal.get(k) for k in
                       ("seal", "from", "to", "count", "head",
                        "prev", "rule", "expired_at"))
            if not same or at_i != seal["attested_at"] \
                    or at_i <= seal["to"]:
                return ("testimony",
                        f"seal for segment {seal['seal']} does "
                        f"not match the attestation that "
                        f"witnessed its expiry — one of them "
                        f"was rewritten")
        elif ab in witnessed:
            holder = witnessed[ab]
            if holder["seal"] <= seal["seal"] \
                    or not (holder["from"] <= seal["attested_at"]
                            <= holder["to"]):
                return ("testimony",
                        f"the attestation for segment "
                        f"{seal['seal']} is witnessed from a "
                        f"segment that cannot hold it — the "
                        f"witness was moved")
        else:
            return ("testimony",
                    f"segment {seal['seal']} was compacted "
                    f"without an expiry attestation — no entry "
                    f"in the chain witnesses its letting-go")
    for e in expiry_entries:
        core = attestations[e["hash"]][1]
        seal = seal_by_index.get(core.get("seal"))
        if seal is None or seal["attested_by"] != e["hash"]:
            return ("testimony",
                    f"the expiry attestation at entry {e['i']} "
                    f"names segment {core.get('seal')}, but no "
                    f"such seal rests in the testimony — the "
                    f"attestation was forged or its seal was "
                    f"taken away")
    return None


def _sig_refusal_line(sig, pk):
    """The refusal line for a signature leg. Degenerate
    material is refused BY NAME — eriid.degenerate_signature,
    the standalone verifier's vocabulary
    (signature_degenerate_*) — so the in-tree refusal names
    the same case the standalone verifier names
    (CRYPTOGRAPHIC ASSURANCE 001 repair); anything else keeps
    the plain line."""
    degen = eriid.degenerate_signature(sig, pk)
    if degen is not None:
        return (f"⚠ SIGNATURE INVALID — {degen}: the named "
                f"author did not sign this chain head")
    return ("⚠ SIGNATURE INVALID — the named author did not "
            "sign this chain head")


def _verify_segmented(path, manifest):
    """Judge a segmented chain (the Rollback stone, v1.23):
    the walk crosses compaction boundaries — a seal stands
    where its segment stood — and every letting-go must be
    witnessed by an attestation entry in the chain itself.
    Returns a process exit code, printing its verdict."""
    judged = _judge_segmented(path, manifest)
    if judged:
        style, msg = judged
        if style == "chain":
            print(msg)
        else:
            print(f"TESTIMONY BROKEN — {msg}")
        return 1
    idx = manifest["entries_total"]
    link = manifest["head"]
    live_n = manifest["live_entries"]
    print(f"RECEIPT CHAIN VALID — {idx} entries "
          f"({live_n} live, {manifest['sealed_entries']} "
          f"resting in {manifest['seals_count']} seals), head "
          f"{link[:16]}… nothing was rewritten")
    if manifest.get("signature") and manifest.get("pubkey"):
        # stone #40's embedded form: the manifest carries
        # its author's signature; the sidecar, when
        # present, is a copy and must agree with it — a
        # sidecar that names a different signing is a
        # torn or tampered record, and says so
        pk, ok, _how = _family_author(path, manifest)
        sig_path = path.replace(".receipts.json",
                                ".receipts.sig.json")
        if ok and os.path.exists(sig_path):
            try:
                with open(sig_path) as f:
                    side = json.load(f)
                ok = side.get("pubkey") == manifest["pubkey"] \
                    and side.get("signature") \
                    == manifest["signature"] \
                    and side.get("head") == link \
                    and side.get("manifest") \
                    == _manifest_digest(manifest)
            except (OSError, json.JSONDecodeError):
                ok = False
        if ok:
            print(f"✍ signed by {eriid.fingerprint(pk)} — "
                  f"this testimony has an author, and the "
                  f"signature holds")
        else:
            try:
                _msig = bytes.fromhex(manifest["signature"])
            except (ValueError, KeyError, TypeError):
                _msig = b""
            print(_sig_refusal_line(_msig, pk))
            print(f"  verification policy: {eriid.VERIFICATION_POLICY}")
            return 1
        print(f"  verification policy: {eriid.VERIFICATION_POLICY}")
        return 0
    sig_path = path.replace(".receipts.json",
                            ".receipts.sig.json")
    if os.path.exists(sig_path):
        try:
            with open(sig_path) as f:
                side = json.load(f)
        except (OSError, json.JSONDecodeError):
            print("⚠ SIGNATURE RECORD MALFORMED — "
                  "authorship unproven")
            return 1
        try:
            pk = bytes.fromhex(side["pubkey"])
            sig = bytes.fromhex(side["signature"])
        except (ValueError, KeyError, TypeError):
            print("⚠ SIGNATURE RECORD MALFORMED — "
                  "authorship unproven")
            return 1
        digest = hashlib.sha256(
            _seg_canon(manifest).encode()).hexdigest()
        if side.get("head") == link \
                and side.get("manifest") == digest \
                and eriid.checkvalid(sig, digest.encode(), pk):
            print(f"✍ signed by {eriid.fingerprint(pk)} — "
                  f"this testimony has an author, and the "
                  f"signature holds")
        else:
            print(_sig_refusal_line(sig, pk))
            print(f"  verification policy: {eriid.VERIFICATION_POLICY}")
            return 1
    else:
        print("  (unsigned testimony — no author on record)")
    print(f"  verification policy: {eriid.VERIFICATION_POLICY}")
    return 0


def verify_receipts(path, require_profile=None,
                    require_declared=False):
    try:
        with open(path) as f:
            data = json.load(f)
    except OSError as e:
        print(f"ola: cannot read {path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    except json.JSONDecodeError as e:
        print(f"ola: {path} is not a receipts file ({e})",
              file=sys.stderr)
        return 1
    if isinstance(data, dict) \
            and data.get("format") == "ola-testimony-2":
        # Hardened (v1.24): malformed segmented testimony —
        # a manifest or seal missing a field, an entry that
        # is not a record — must break BY NAME, never as a
        # host KeyError/TypeError traceback.
        try:
            return _verify_segmented(path, data)
        except (KeyError, TypeError, ValueError, IndexError,
                AttributeError) as e:
            print(f"TESTIMONY BROKEN — the testimony is "
                  f"malformed: it is missing a field or a "
                  f"field holds the wrong kind of value "
                  f"({type(e).__name__}: {e}) — testimony "
                  f"that cannot be read cannot be believed")
            return 1
    # Hardened (v1.24): a receipts file that is not a list of
    # entry records — a bare string, a number, entries with
    # fields missing — broke the verifier with a traceback.
    # It now breaks by name, like any other forgery.
    if not isinstance(data, list):
        print("RECEIPT CHAIN BROKEN — the file is not a "
              "receipt chain (it does not hold a list of "
              "entries)")
        return 1
    prev = "GENESIS"
    for i, e in enumerate(data):
        if not isinstance(e, dict) or not all(
                k in e for k in ("i", "kind", "detail",
                                 "prev", "hash")):
            print(f"RECEIPT CHAIN BROKEN at entry {i} — the "
                  f"entry is not a complete receipt record; "
                  f"testimony with a field missing was "
                  f"rewritten or truncated")
            return 1
        h = _chain_hash(e["i"], e["kind"], e["detail"], e["prev"],
                        e.get("data"))
        if e["i"] != i or e["prev"] != prev or e["hash"] != h:
            print(f"RECEIPT CHAIN BROKEN at entry {i} ({e.get('kind')}: "
                  f"{e.get('detail')}) — the record was rewritten")
            print(f"  verification policy: {eriid.VERIFICATION_POLICY}")
            return 1
        prev = h
    print(f"RECEIPT CHAIN VALID — {len(data)} entries, "
          f"head {prev[:16]}… nothing was rewritten")
    # Q10 repair: every verdict names the verification policy
    # it was reached under (draft section 8). Verdicts printed
    # before this line existed are pre-policy verdicts.
    print(f"  verification policy: {eriid.VERIFICATION_POLICY}")
    sig_path = path.replace(".receipts.json", ".receipts.sig.json")
    if os.path.exists(sig_path):
        try:
            with open(sig_path) as f:
                side, side_dups = _parse_sidecar_text(f.read())
        except (OSError, ValueError):
            print("⚠ SIGNATURE RECORD MALFORMED — authorship unproven")
            return 1
        try:
            pk = bytes.fromhex(side["pubkey"])
            sig = bytes.fromhex(side["signature"])
        except (ValueError, KeyError, TypeError):
            print("⚠ SIGNATURE RECORD MALFORMED — authorship unproven")
            return 1
        if side.get("head") != prev:
            print(_sig_refusal_line(sig, pk))
            return 1
        _sj = _signature_judgment(
            side, prev, pk, sig,
            require_profile=require_profile,
            require_declared=require_declared,
            dup_field=side_dups)
        if _sj["outcome"] == "valid":
            print(f"✍ signed by {eriid.fingerprint(pk)} — this "
                  f"testimony has an author, and the signature "
                  f"holds{_sj['suffix'] or ''}")
        elif _sj["outcome"] == "degenerate":
            print(_sig_refusal_line(sig, pk))
            return 1
        elif _sj["outcome"] in ("unknown", "policy", "pin"):
            print(f"⚠ SIGNATURE REFUSED — {_sj['error']}"
                  f"{_sj['suffix'] or ''}")
            return 1
        elif _sj["outcome"] == "malformed":
            print(f"⚠ SIGNATURE RECORD MALFORMED — "
                  f"{_sj['error']}")
            return 1
        else:
            print(f"⚠ SIGNATURE INVALID — {_sj['error']}"
                  f"{_sj['suffix'] or ''}")
            return 1
    else:
        print("  (unsigned testimony — no author on record)")
    # REPAIR-001: state the chain's binding scope in plain
    # words — what the testimony commits to, and what it does
    # not. A legacy chain is not a failed chain; it is a chain
    # whose proof covers the recorded events only.
    _label, _parts = _chain_scope(data)
    if _label == "legacy":
        print("  scope: LEGACY — this chain predates replay "
              "binding; it proves the recorded events, not the "
              "source, its dependencies, the invocation "
              "arguments, or the printed output")
    elif _label == "bound":
        print("  scope: BOUND — the genesis commits to the "
              "source, its dependencies and the invocation "
              "arguments, and the run seals an output "
              "commitment; 'eri replay' checks all four")
    else:
        _missing = [p for p in _BINDING_PARTS if p not in _parts]
        print(f"  scope: PARTIALLY BOUND — committed: "
              f"{', '.join(_parts) or 'nothing'}; not committed: "
              f"{', '.join(_missing)}")
    return 0

def truthy(v):
    # truthiness is an observation: asking whether a lazy value
    # holds renders it (see the Lazy class, v1.10). A lazy
    # sequence's truth is its stated count, exactly as a list's
    # truth is its length — no element renders for it.
    if isinstance(v, Lazy):
        v = v.force()
    return bool(v)

def fmt(v):
    if v is True: return "true"
    if v is False: return "false"
    if v is None: return "nothing"
    if isinstance(v, Lazy):
        # printing is an observation of the whole value
        return fmt(v.force())
    if isinstance(v, LazySeq):
        return fmt(v.materialize())
    if isinstance(v, Tensor):
        return _tensor_fmt(v)
    if isinstance(v, Channel):
        return (f"<channel #{v.id} {v.url} "
                f"({'closed' if v.closed else 'open'})>")
    if isinstance(v, Session):
        return (f"<session #{v.id} {v.argv[0]} "
                f"({'closed' if v.closed else 'open'})>")
    if isinstance(v, float) and v.is_integer(): return str(int(v))
    if isinstance(v, list):
        return "[" + ", ".join(fmt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {fmt(x)}" for k, x in v.items()) + "}"
    return str(v)

# ------------------------------------------------- render-on-observation
# The stone (v1.10): render only what is observed. A game does
# not render the street behind your back; an Ola program does
# not compute a value nobody looks at.
#
# Two forms, one idea — a value that is a promise until observed:
#
#   lazy <expr>          defers ANY expression. The expression
#                        runs the first time the value is
#                        observed, and only then: under the
#                        grants and budgets in force AT RENDER
#                        TIME (a lazy value carries its
#                        computation, not a snapshot of the
#                        rules), with its names resolved in the
#                        scope where it was written, as they
#                        stand at render time — exactly the
#                        rule a function body already lives by.
#                        The result is kept: render once, then
#                        it stays rendered (memoized).
#
#   tabulate(n, f)       a lazy SEQUENCE: the count is stated
#                        up front and element i is f(i). Elements
#                        render in order — observing index k
#                        renders every element up to k, each at
#                        most once — because a sequence is a
#                        prefix that grows, never a scattering
#                        of holes. len() is free (the count was
#                        stated, not computed); iteration renders
#                        as it is consumed and an abandoned
#                        iteration leaves the tail unrendered.
#
# OBSERVATION — the complete list of what renders a lazy value:
# indexing it, iterating it, printing it (fmt), comparing or
# doing arithmetic with it, testing its truth (if / while /
# check / not / and / or), a vow expression touching it, asking
# type_of it, handing it to a builtin (builtins are strict —
# they receive rendered scalars; a lazy sequence reaches them
# through the sequence protocol above), and validating it
# against a typed shape field. NOT observations: binding it
# (let), assigning it, passing it to a user function, returning
# it, or storing it in a list or record — a promise may travel
# and be stored as a promise, and renders where it is finally
# looked at.
#
# A render is an event in the receipt chain, in observation
# order: a scalar render seals one "render" entry when it
# completes; a sequence seals one when rendering begins and one
# when it stands fully rendered. Powers used inside a deferred
# computation fire at render time and receipt there, in order —
# so replay, which re-runs the same program, renders at the
# same points and reproduces the same chain. A render that
# faults (a broken vow inside it, a blown budget) faults like
# the eager computation would, at the observation point, and
# seals no render entry — the testimony shows the attempt's
# effects, never a render that did not finish.
#
# A lazy value that observes ITSELF while rendering — directly,
# through another lazy value, or through its own sequence's
# element function — faults LAZY LOOP instead of hanging: a
# value cannot be its own input.
#
# Known limit, stated plainly: atomic rollback un-does the
# EFFECTS of a render inside the block (payments, files,
# budgets) but cannot un-render the value — it was observed,
# and its memoized result stands. Re-observing it does not
# re-fire the rolled-back powers.

class Lazy:
    """A deferred expression and the scope it was written in.
    States: pending -> rendering -> rendered. The middle state
    is the self-observation guard."""
    def __init__(self, expr, env):
        self.expr, self.env = expr, env
        self.state = "pending"
        self.value = None

    def force(self):
        if self.state == "rendered":
            return self.value
        if self.state == "rendering":
            raise OlaError(
                "LAZY LOOP: a lazy value was observed while it "
                "was rendering — a value cannot observe itself")
        self.state = "rendering"
        try:
            v = eval_expr(self.expr, self.env)
            while isinstance(v, Lazy):
                v = v.force()
        except BaseException:
            # a failed render renders nothing; the value stays a
            # promise (a later observation would try again — in
            # practice the fault ends the run, as eager faults do)
            self.state = "pending"
            raise
        self.value = v
        self.state = "rendered"
        receipt("render", f"lazy rendered: {unparse(self.expr)}")
        return v

    def __eq__(self, other):
        # comparing is an observation (see the stone comment)
        return self.force() == _force(other)

    def __ne__(self, other):
        return not self.__eq__(other)


class LazySeq:
    """A lazy sequence from tabulate(count, f): element i is
    f(i), rendered in prefix order on first observation and
    memoized in the cache. `rendering` is the re-entrancy guard:
    while an element renders, ANY further render demand on this
    sequence is a cycle (the demanded element's prefix includes
    the one mid-render), so it faults LAZY LOOP rather than
    leaving a hole in the prefix."""
    def __init__(self, count, fn):
        self.count, self.fn = count, fn
        self.cache = []
        self.began = False
        self.rendering = False

    def _render_next(self):
        if self.rendering:
            raise OlaError(
                "LAZY LOOP: a lazy sequence was observed from "
                "inside its own element — an element cannot be "
                "its own input")
        i = len(self.cache)
        if not self.began:
            self.began = True
            receipt("render",
                    f"lazy sequence began rendering: "
                    f"{self.count} elements, one at a time")
        self.rendering = True
        try:
            v = call_function(self.fn, [i])
        finally:
            self.rendering = False
        self.cache.append(v)
        if len(self.cache) == self.count:
            receipt("render",
                    f"lazy sequence fully rendered: "
                    f"{self.count} elements")

    def materialize(self):
        """Render every remaining element; returns the real
        list. Full observation (printing, equality, push) pays
        for the whole sequence — that is the honest price of
        looking at all of it."""
        while len(self.cache) < self.count:
            self._render_next()
        if not self.began:
            # an empty sequence: nothing began, and being asked
            # for everything is its whole render
            self.began = True
            receipt("render",
                    f"lazy sequence fully rendered: "
                    f"{self.count} elements")
        return self.cache

    def _norm(self, idx, what):
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise TypeError("a lazy sequence is indexed by a "
                            "whole number")
        if idx < 0:
            idx += self.count
        if idx < 0 or idx >= self.count:
            raise IndexError(f"lazy sequence {what} out of range")
        return idx

    def __getitem__(self, idx):
        idx = self._norm(idx, "index")
        while len(self.cache) <= idx:
            self._render_next()
        return self.cache[idx]

    def __setitem__(self, idx, value):
        idx = self._norm(idx, "assignment")
        while len(self.cache) <= idx:
            self._render_next()
        self.cache[idx] = value

    def __iter__(self):
        i = 0
        while i < self.count:
            yield self[i]
            i += 1

    def __len__(self):
        # free: the count was stated at construction, never
        # computed — asking it renders nothing
        return self.count

    def __contains__(self, target):
        for x in self:
            if _force(x) == _force(target):
                return True
        return False

    def __eq__(self, other):
        if isinstance(other, LazySeq):
            other = other.materialize()
        if isinstance(other, list):
            return self.materialize() == other
        return NotImplemented

    def __ne__(self, other):
        r = self.__eq__(other)
        return r if r is NotImplemented else not r

    def append(self, value):
        # push() is full observation of the container: the new
        # element stands after every rendered one, so all of
        # them render, then the sequence grows past its stated
        # count by the one element added by hand
        self.materialize()
        self.cache.append(value)
        self.count += 1
        return self


def _force(v):
    """Render a scalar lazy value; anything else passes through
    untouched (a lazy sequence forces element-wise, through its
    own protocol — never wholesale by accident)."""
    return v.force() if isinstance(v, Lazy) else v


def _builtin_tabulate(args):
    count, f = args
    if not _is_number(count) or not float(count).is_integer() \
            or count < 0:
        raise OlaError(f"tabulate expects a whole count of "
                       f"elements, got {fmt(count)}")
    if not isinstance(f, Function):
        raise OlaError("tabulate expects a function that "
                       "computes an element from its index")
    return LazySeq(int(count), f)

# ------------------------------------------------- the tensor (v1.13)
# Stone #23, the first stone of the math path (his order, Dec 20:
# heavy signal processing / ML math, queued next). A tensor is a
# dense block of numbers packed contiguously — array('d') here,
# Float64Array in the JS compiler, a double* in the native
# backend — with its shape carried as part of the value. The
# operations are WHOLE-tensor operations, never element loops in
# user code:
#
#   tensor(data) / tensor(flat, shape)   construction from lists
#   zeros(shape) / ones(shape) / eye(n) / tensor_range(n)
#   a + b, a - b, a * b, a / b, -a      element-wise; a scalar
#                                        broadcasts on either side
#   dot(a, b)          1-D inner product
#   matmul(a, b)       2-D matrix product
#   transpose(a)       axes reversed (2-D: rows become columns)
#   reshape(a, shape)  same elements, new shape; one -1 inferred
#   tsum(a) / tmean(a) reductions, summed in element order
#   tshape(a) / tsize(a) / tat(a, [i, j]) / tset(a, [i, j], v)
#   tlist(a)           back to nested Ola lists
#   a[i]               a number (1-D) or a sub-tensor copy (n-D)
#   len(a)             the first dimension, as lists count theirs
#   type_of(a)         "tensor"
#
# THE differentiator is the shape vow: shapes are part of the
# value, so a dimension mismatch is a fault, never a silent
# truncation. When both shapes are statically known the checker
# (eri4.py) faults the mismatch BEFORE the run, with both shapes
# named; a shape only known at run time faults at the operation,
# with the same words. Element-wise operations accept identical
# shapes or a scalar — and, since stone #25 (v1.15), a STATED
# broadcast rule: shapes align on the trailing axis, a dimension
# pair is compatible when equal or one of them is 1, a missing
# leading dimension counts as 1, and the result takes the larger
# dimension per axis. The rule is written here and in DESIGN.md,
# the checker applies it to statically known shapes before the
# run, and a pair that does not broadcast faults by name. (Stones
# #23/#24 deliberately had no broadcasting at all; #25 adopted
# the rule on purpose, as a contract, not as a quiet relaxation.)
#
# Budgets: `budget tensor N` bounds the total elements a program
# allocates in tensors (construction and every operation result
# charge their size). The charge is judged BEFORE the allocation
# — a tensor that would cross the line is refused by name and
# never exists. One tensor is also capped at 2^28 elements
# whatever the budget says, so a typo'd shape faults cleanly
# instead of eating the machine.
#
# Receipts: every construction and whole-tensor operation seals
# one "tensor" entry — the operation, the shapes, and a digest
# of the packed doubles (shape string, a pipe, then the
# little-endian bytes), never a dump of the elements. Summation
# order is fixed (element order; matmul accumulates over the
# inner dimension in order) and NaN is canonicalized on store,
# so the digest — and therefore the chain — is byte-identical
# across interpreter, JS and native, and replay reproduces it.
#
# The digest is VERSIONED (stone #26, v1.16). Version 1 is the
# original rule — SHA-256 over the canonical bytes, first 16
# hex, written "sha256:<hex>". Version 2 — the default since
# v1.16 — is XXH64 (seed 0) over the SAME canonical bytes, all
# 16 hex of the 64-bit hash, written "digest2:xxh64:<hex>".
# v1's SHA-256 cost ~150 MB/s in the native port against
# arithmetic a hundred times faster; the receipt had become
# the program. XXH64 runs at GB/s in every backend (below) and
# the chain links stay SHA-256 exactly as always, so the
# tamper-evidence is unchanged in kind: a forged tensor breaks
# its digest, a forged digest breaks the chain seal, and the
# seal is still signed. A run seals ONE version throughout:
# fresh runs seal v2 (OLA_TENSOR_DIGEST=1 selects v1), and
# replay reads the version out of the recorded chain and
# re-executes under it, so a v1 chain still replays exactly.
# The verifier's chain check is digest-agnostic — it hashes
# the detail strings, whichever version they carry — so v1
# and v2 chains both verify under it, byte-identically to
# how they were written.
# Queries (tshape/tsize/tat/tlist/len/type_of) and element writes
# (tset, a[i] = v) seal nothing, as list reads and writes don't.
#
# Division is IEEE, as signal math expects: x/0 is inf, 0/0 is
# nan, inside tensors. (Scalar 1/0 still faults as it always
# has.) Equality is shape-and-elements, NaN unequal to itself.
# Ordering a tensor (<, >, ...) faults: a tensor has no order.
# A for loop over a tensor faults too — tensors move whole;
# index a row or reduce instead. Convolution and FFT stand on
# this value as the operations block below (stone #24, v1.14):
# this stone is the value, its shapes, and the whole-tensor
# verbs they stand on. Stone #27 (v1.17) adds the ML layer —
# matvec and the activations relu / sigmoid / tanh / softmax —
# in the ML block after the parity verbs below: inference math
# only, riding a portable exp kernel so the transcendental
# results digest identically on every backend.

TENSOR_MAX_ELEMENTS = 1 << 28
TENSOR_MAX_DIMS = 8
_CANON_NAN = struct.unpack("<d", bytes.fromhex("000000000000f87f"))[0]

class Tensor:
    """Dense numbers, packed: shape (tuple) + array('d') data in
    row-major order. The shape is part of the value — it travels
    with the data through every operation and every receipt.
    `gop` is the autograd graph node (stone #28): None for a
    leaf, else (op, inputs, aux) naming the operation that made
    this value and the values it was made from. The graph rides
    on the values themselves — there is no global tape to
    rewind — so it is exactly as immutable and replayable as
    the values are."""
    __slots__ = ("shape", "data", "gop")

    def __init__(self, shape, data):
        self.shape = tuple(shape)
        self.data = data
        self.gop = None

    @property
    def size(self):
        return len(self.data)

    def __len__(self):
        return self.shape[0]

    def __bool__(self):
        return len(self.data) > 0

    def __eq__(self, other):
        return (isinstance(other, Tensor)
                and self.shape == other.shape
                and list(self.data) == list(other.data))

    def __ne__(self, other):
        r = self.__eq__(other)
        return r if r is NotImplemented else not r

    __hash__ = None

def _shape_str(shape):
    return "[" + ", ".join(str(d) for d in shape) + "]"

def _default_digest_version():
    """The digest version a fresh run seals: v2, unless the
    operator pins v1 with OLA_TENSOR_DIGEST=1 (the escape hatch
    for reproducing a pre-v1.16 chain without replay)."""
    return 1 if os.environ.get("OLA_TENSOR_DIGEST") == "1" else 2

def _digest_version():
    return RUNTIME.get("digest") or _default_digest_version()

def _tensor_digest_v1(parts):
    """Digest version 1: SHA-256 over (shape, packed doubles)
    parts, first 16 hex. The packed form is little-endian IEEE
    doubles on every backend this project runs on; NaN was
    canonicalized on store, so the digest binds the exact
    content."""
    h = hashlib.sha256()
    for shape, data in parts:
        h.update(_shape_str(shape).encode())
        h.update(b"|")
        h.update(data.tobytes())
    return h.hexdigest()[:16]

# --- XXH64 (digest version 2) -------------------------------------
# The published XXH64 algorithm (Yann Collet), seed 0, over the
# same canonical byte stream v1 hashes. One function, three
# homes: this interpreter (pure Python below, or the system
# libxxhash through ctypes when the machine offers it — same
# function, same values, only the speed differs), the JS
# runtime (32-bit limbs), and the native runtime (uint64_t).
# The reference vectors ("" -> ef46db3751d8e999, "a" ->
# d24ec4f1a98c6e5b, "abc" -> 44bc2cf5ad770999) are exercised
# in proofs/prove_speed.py against every implementation.
_XXH_P1 = 11400714785074694791
_XXH_P2 = 14029467366897019727
_XXH_P3 = 1609587929392839161
_XXH_P4 = 9650029242287828579
_XXH_P5 = 2870177450012600261
_XXH_M = 0xFFFFFFFFFFFFFFFF

def _xxh64_pure(data):
    """XXH64 in pure Python — the portability floor. It is
    ~13 MB/s where hashlib's SHA-256 does ~900: on a machine
    with no libxxhash this is the honest price of the v2
    digest, paid only by the interpreter (the reference, not
    the race). The values are the function's, either way."""
    P1, P2, P3, P4, P5 = (_XXH_P1, _XXH_P2, _XXH_P3, _XXH_P4,
                          _XXH_P5)
    M = _XXH_M
    n = len(data)
    p = 0
    if n >= 32:
        w = struct.unpack(f"<{n // 8}Q", data[:n // 8 * 8])
        v1 = (P1 + P2) & M
        v2 = P2
        v3 = 0
        v4 = (-P1) & M
        i = 0
        limit = n - 32
        while p <= limit:
            x = (v1 + w[i] * P2) & M
            v1 = (((x << 31) | (x >> 33)) & M) * P1 & M
            x = (v2 + w[i + 1] * P2) & M
            v2 = (((x << 31) | (x >> 33)) & M) * P1 & M
            x = (v3 + w[i + 2] * P2) & M
            v3 = (((x << 31) | (x >> 33)) & M) * P1 & M
            x = (v4 + w[i + 3] * P2) & M
            v4 = (((x << 31) | (x >> 33)) & M) * P1 & M
            i += 4
            p += 32
        h = (((v1 << 1) | (v1 >> 63)) & M) \
            + (((v2 << 7) | (v2 >> 57)) & M) \
            + (((v3 << 12) | (v3 >> 52)) & M) \
            + (((v4 << 18) | (v4 >> 46)) & M)
        h &= M
        for v in (v1, v2, v3, v4):
            x = (v * P2) & M
            x = (((x << 31) | (x >> 33)) & M) * P1 & M
            h ^= x
            h = (h * P1 + P4) & M
    else:
        h = P5
    h = (h + n) & M
    while p <= n - 8:
        (lane,) = struct.unpack_from("<Q", data, p)
        x = (lane * P2) & M
        x = (((x << 31) | (x >> 33)) & M) * P1 & M
        h ^= x
        h = (((h << 27) | (h >> 37)) & M) * P1 & M
        h = (h + P4) & M
        p += 8
    if p <= n - 4:
        (lane32,) = struct.unpack_from("<I", data, p)
        h ^= (lane32 * P1) & M
        h = (((h << 23) | (h >> 41)) & M) * P2 & M
        h = (h + P3) & M
        p += 4
    while p < n:
        h ^= (data[p] * P5) & M
        h = (((h << 11) | (h >> 53)) & M) * P1 & M
        p += 1
    h ^= h >> 33
    h = (h * P2) & M
    h ^= h >> 29
    h = (h * P3) & M
    h ^= h >> 32
    return h

_XXH_LIB = "unset"

def _xxh64(data):
    """XXH64 (seed 0) of a byte string. Uses the system
    libxxhash through ctypes when the machine offers it
    (GB/s); otherwise the pure-Python reference above. The
    choice is a speed choice only — both compute the same
    published function, and prove_speed.py holds them to the
    same vectors."""
    global _XXH_LIB
    if _XXH_LIB == "unset":
        _XXH_LIB = None
        try:
            import ctypes
            for name in ("libxxhash.so.0", "libxxhash.so",
                         "libxxhash.dylib", "xxhash.dll"):
                try:
                    lib = ctypes.CDLL(name)
                except OSError:
                    continue
                lib.XXH64.restype = ctypes.c_uint64
                lib.XXH64.argtypes = [ctypes.c_char_p,
                                       ctypes.c_size_t,
                                       ctypes.c_uint64]
                _XXH_LIB = lib
                break
        except Exception:
            _XXH_LIB = None
    if _XXH_LIB is not None:
        return _XXH_LIB.XXH64(data, len(data), 0)
    return _xxh64_pure(data)

def _tensor_digest_v2(parts):
    """Digest version 2: XXH64 (seed 0) over the same
    canonical byte stream v1 hashes — per part, the shape
    string, a pipe, then the packed little-endian doubles —
    rendered as all 16 hex of the 64-bit hash (v1 truncated
    SHA-256 to the same width; v2's width is the whole hash,
    nothing is thrown away)."""
    buf = bytearray()
    for shape, data in parts:
        buf += _shape_str(shape).encode()
        buf += b"|"
        buf += data.tobytes()
    return f"{_xxh64(bytes(buf)):016x}"

def _tensor_tag(parts):
    """The digest as it appears in a receipt detail, version
    marker first: 'sha256:<hex>' under v1, 'digest2:xxh64:<hex>'
    under v2. The marker IS the version — a reader (or the
    replay machinery) can tell which rule sealed a chain from
    the chain alone."""
    if _digest_version() == 1:
        return "sha256:" + _tensor_digest_v1(parts)
    return "digest2:xxh64:" + _tensor_digest_v2(parts)

def _tensor_receipt(detail, parts):
    receipt("tensor", f"{detail} {_tensor_tag(parts)}")

def _canon(x):
    return _CANON_NAN if x != x else x

def _tensor_size(shape):
    n = 1
    for d in shape:
        n *= d
    return n

def _tensor_charge(shape):
    """Judge an allocation against the cap and the declared
    budget BEFORE anything is allocated, then charge it. The
    budget fault carries _spend's exact words; unlike _spend the
    charge does not land when it is refused — the tensor never
    existed, so it spent nothing."""
    size = _tensor_size(shape)
    if size > TENSOR_MAX_ELEMENTS:
        raise OlaError(
            f"TENSOR TOO LARGE: {_shape_str(shape)} is {size} "
            f"elements — the limit is {TENSOR_MAX_ELEMENTS} "
            f"elements in one tensor")
    _bctx = RUNTIME.get("branch_ctx")
    if _bctx is not None:
        # tensor charges inside a branch judge against the
        # branch's partition (SPEC §13), with this function's
        # own discipline: a refused charge does not land.
        _share = _bctx["shares"].get("tensor")
        _bspent = _bctx["spent"].get("tensor", 0)
        if _share is not None and _bspent + size > _share:
            raise OlaError(
                f"BUDGET EXCEEDED: branch {_bctx['index']} of a "
                f"parallel block tried to reach "
                f"{fmt(_bspent + size)} against 'budget tensor "
                f"{fmt(RUNTIME['budgets'].get('tensor'))}' — "
                f"its partition of the remaining budget is "
                f"{fmt(_share)}, and an unspent partition does "
                f"not flow to sibling branches")
        _bctx["spent"]["tensor"] = _bspent + size
        return size
    limit = RUNTIME["budgets"].get("tensor")
    spent = RUNTIME["spent"].get("tensor", 0)
    if limit is not None and spent + size > limit:
        raise OlaError(
            f"BUDGET EXCEEDED: the program declared 'budget "
            f"tensor {fmt(limit)}' but tried to reach "
            f"{fmt(spent + size)}")
    RUNTIME["spent"]["tensor"] = spent + size
    return size

def _parse_shape(v, who, allow_infer=False):
    """A shape argument: a whole number (1-D) or a list of whole
    numbers. With allow_infer, one -1 is left for reshape."""
    if _is_number(v):
        dims = [v]
    elif isinstance(v, list):
        dims = list(v)
    else:
        raise OlaError(f"{who} needs a shape — a list of whole "
                       f"numbers like [2, 3] — got {fmt(v)}")
    out = []
    for d in dims:
        d = _force(d)
        if not _is_number(d) or not float(d).is_integer():
            raise OlaError(f"{who} shape dimensions must be "
                           f"whole numbers, got {fmt(d)} in "
                           f"{fmt(v)}")
        d = int(d)
        if d < 0 and not (allow_infer and d == -1):
            raise OlaError(f"{who} shape dimensions cannot be "
                           f"negative, got {d} in {fmt(v)}")
        out.append(d)
    if not out:
        raise OlaError(f"{who} needs at least one dimension — "
                       f"a shape like [3] or [2, 3], got []")
    if len(out) > TENSOR_MAX_DIMS:
        raise OlaError(f"{who} shape {fmt(v)} has {len(out)} "
                       f"dimensions — the limit is "
                       f"{TENSOR_MAX_DIMS}")
    if allow_infer and out.count(-1) > 1:
        raise OlaError(f"{who} can infer at most one dimension "
                       f"(-1), got {fmt(v)}")
    return tuple(out)

def _tensor_from_nested(v, who="tensor"):
    """Infer (shape, flat floats) from nested lists of numbers.
    Ragged data faults: a tensor is rectangular or it is not a
    tensor."""
    v = _force(v)
    if isinstance(v, LazySeq):
        v = v.materialize()
    if _is_number(v):
        raise OlaError(f"{who} needs a list of numbers (or "
                       f"nested lists), got the number {fmt(v)} — "
                       f"a tensor has at least one dimension")
    if isinstance(v, Tensor):
        raise OlaError(f"{who} data must be numbers in lists, "
                       f"not a tensor — tensor(t) copies a tensor")
    if not isinstance(v, list):
        raise OlaError(f"{who} needs a list of numbers, "
                       f"got {fmt(v)}")

    def walk(x, depth):
        x = _force(x)
        if isinstance(x, LazySeq):
            x = x.materialize()
        if _is_number(x):
            return (), [_canon(float(x))]
        if isinstance(x, list):
            if not x:
                return (0,), []
            shapes, flat = [], []
            for item in x:
                s, f = walk(item, depth + 1)
                shapes.append(s)
                flat.extend(f)
            first = shapes[0]
            if any(s != first for s in shapes):
                raise OlaError(
                    "tensor data is ragged — every sub-list at "
                    "the same depth must have the same length")
            return (len(x),) + first, flat
        raise OlaError(f"tensor elements must be numbers, "
                       f"got {fmt(x)}")

    shape, flat = walk(v, 0)
    if len(shape) > TENSOR_MAX_DIMS:
        raise OlaError(f"tensor data nests {len(shape)} deep — "
                       f"the limit is {TENSOR_MAX_DIMS} dimensions")
    return shape, flat

def _tensor_fmt(t):
    if t.size > 24:
        shown = ", ".join(fmt(x) for x in t.data[:24])
        return f"tensor {_shape_str(t.shape)} [{shown}, …]"
    def render(shape, offset):
        if len(shape) == 1:
            return ("[" + ", ".join(
                fmt(t.data[offset + i]) for i in range(shape[0]))
                + "]")
        step = _tensor_size(shape[1:])
        return ("[" + ", ".join(
            render(shape[1:], offset + i * step)
            for i in range(shape[0])) + "]")
    return f"tensor {_shape_str(t.shape)} {render(t.shape, 0)}"

def _type_name(v):
    if isinstance(v, Tensor):
        return f"tensor {_shape_str(v.shape)}"
    if isinstance(v, Channel):
        return "channel"
    if isinstance(v, Session):
        return "session"
    return _builtin_type_of([v])

def _fdiv(x, y):
    """IEEE division: Python raises on a zero denominator where
    signal math wants inf/nan with the signs carried through."""
    if y == 0.0:
        if x == 0.0 or x != x:
            return _CANON_NAN
        sign = math.copysign(1.0, x) * math.copysign(1.0, y)
        return math.copysign(math.inf, sign)
    return _canon(x / y)

_TENSOR_VERBS = {"+": "add", "-": "sub", "*": "mul", "/": "div"}

def _broadcast_shape(sa, sb, verb):
    """The stated broadcast rule (stone #25): shapes align on
    the trailing axis; a dimension pair is compatible when the
    dimensions are equal or one of them is 1; a missing leading
    dimension counts as 1; the result takes the larger dimension
    on each axis. Incompatible pairs fault by name, naming the
    first axis (counted from the left of the aligned result)
    where the shapes disagree."""
    nd = max(len(sa), len(sb))
    out = []
    for i in range(nd):
        ai = i - (nd - len(sa))
        bi = i - (nd - len(sb))
        da = sa[ai] if ai >= 0 else 1
        db = sb[bi] if bi >= 0 else 1
        if da != db and da != 1 and db != 1:
            raise OlaError(
                f"TENSOR SHAPE MISMATCH: cannot {verb} "
                f"{_shape_str(sa)} and {_shape_str(sb)} — the "
                f"shapes do not broadcast (dimension {i}: "
                f"{da} against {db}; broadcasting needs equal "
                f"dimensions or a 1)")
        out.append(max(da, db))
    return tuple(out)

def _broadcast_strides(shape, result_shape):
    """Per-result-axis strides into an operand: 0 on axes where
    the operand stretches (its dimension is 1 or missing)."""
    strides = [0] * len(result_shape)
    acc = 1
    for i in range(len(shape) - 1, -1, -1):
        ri = i + (len(result_shape) - len(shape))
        strides[ri] = 0 if shape[i] == 1 else acc
        acc *= shape[i]
    return strides

def _tensor_binop(op, a, b):
    """Element-wise + - * / between two tensors, or a tensor and
    a scalar on either side. Two tensors combine under the
    stated broadcast rule (see _broadcast_shape): identical
    shapes are the common case, a dimension of 1 stretches, and
    anything else faults with both shapes named."""
    verb = _TENSOR_VERBS[op]
    a_t, b_t = isinstance(a, Tensor), isinstance(b, Tensor)
    if a_t and b_t:
        if a.shape != b.shape:
            shape = _broadcast_shape(a.shape, b.shape, verb)
            _tensor_charge(shape)
            astr = _broadcast_strides(a.shape, shape)
            bstr = _broadcast_strides(b.shape, shape)
            rstr = []
            acc = 1
            for d in reversed(shape):
                rstr.append(acc)
                acc *= d
            rstr.reverse()
            ad, bd = a.data, b.data
            vals = []
            for flat in range(_tensor_size(shape)):
                rem, ao, bo = flat, 0, 0
                for i in range(len(shape)):
                    coord, rem = divmod(rem, rstr[i])
                    ao += coord * astr[i]
                    bo += coord * bstr[i]
                x, y = ad[ao], bd[bo]
                if op == "+":
                    vals.append(_canon(x + y))
                elif op == "-":
                    vals.append(_canon(x - y))
                elif op == "*":
                    vals.append(_canon(x * y))
                else:
                    vals.append(_fdiv(x, y))
            out = array("d", vals)
            detail = (f"tensor {verb} {_shape_str(a.shape)} "
                      f"{op} {_shape_str(b.shape)} -> "
                      f"{_shape_str(shape)}")
            result = _gop(Tensor(shape, out), "binop" + op,
                          (a, b))
            _tensor_receipt(detail, [(shape, out)])
            return result
        shape = a.shape
        _tensor_charge(shape)
        ad, bd = a.data, b.data
        if op == "+":
            out = array("d", [_canon(x + y)
                              for x, y in zip(ad, bd)])
        elif op == "-":
            out = array("d", [_canon(x - y)
                              for x, y in zip(ad, bd)])
        elif op == "*":
            out = array("d", [_canon(x * y)
                              for x, y in zip(ad, bd)])
        else:
            out = array("d", [_fdiv(x, y)
                              for x, y in zip(ad, bd)])
        detail = (f"tensor {verb} {_shape_str(shape)} {op} "
                  f"{_shape_str(shape)} -> {_shape_str(shape)}")
    elif a_t or b_t:
        t, s = (a, b) if a_t else (b, a)
        if not _is_number(s):
            raise OlaError(
                f"cannot {verb} {_type_name(a)} and "
                f"{_type_name(b)} — a tensor combines only "
                f"with a tensor of the same shape or a scalar")
        s = float(s)
        shape = t.shape
        _tensor_charge(shape)
        td = t.data
        if op == "+":
            out = array("d", [_canon(x + s) for x in td])
        elif op == "-":
            if a_t:
                out = array("d", [_canon(x - s) for x in td])
            else:
                out = array("d", [_canon(s - x) for x in td])
        elif op == "*":
            out = array("d", [_canon(x * s) for x in td])
        else:
            if a_t:
                out = array("d", [_fdiv(x, s) for x in td])
            else:
                out = array("d", [_fdiv(s, x) for x in td])
        left = _shape_str(shape) if a_t else "scalar"
        right = _shape_str(shape) if b_t else "scalar"
        detail = (f"tensor {verb} {left} {op} {right} -> "
                  f"{_shape_str(shape)}")
    else:
        raise OlaError(f"cannot {verb} {_type_name(a)} and "
                       f"{_type_name(b)}")
    result = _gop(Tensor(shape, out), "binop" + op, (a, b))
    _tensor_receipt(detail, [(shape, out)])
    return result

def _tensor_neg(t):
    _tensor_charge(t.shape)
    out = array("d", [_canon(-x) for x in t.data])
    _tensor_receipt(
        f"tensor neg {_shape_str(t.shape)} -> "
        f"{_shape_str(t.shape)}", [(t.shape, out)])
    return _gop(Tensor(t.shape, out), "neg", (t,))

def _need_tensor(v, who):
    if not isinstance(v, Tensor):
        raise OlaError(f"{who} needs a tensor, got "
                       f"{_type_name(v)}")
    return v

def _gop(result, op, inputs, aux=None):
    """Attach the autograd graph node (stone #28) to a fresh
    result: the operation that made it, the values it was made
    from, and any auxiliary fact the backward rule needs (a
    resolved axis, a slice range). Leaves keep gop None."""
    result.gop = (op, inputs, aux)
    return result

def _builtin_tensor(args):
    if len(args) == 1 and isinstance(args[0], Tensor):
        src = args[0]
        _tensor_charge(src.shape)
        out = array("d", src.data)
        _tensor_receipt(
            f"tensor made {_shape_str(src.shape)}",
            [(src.shape, out)])
        return Tensor(src.shape, out)
    if len(args) == 1:
        shape, flat = _tensor_from_nested(args[0])
    elif len(args) == 2:
        shape = _parse_shape(args[1], "tensor")
        _, flat = _tensor_from_nested(args[0])
        if len(flat) != _tensor_size(shape):
            raise OlaError(
                f"TENSOR SHAPE MISMATCH: tensor data has "
                f"{len(flat)} element(s) but shape "
                f"{_shape_str(shape)} needs "
                f"{_tensor_size(shape)}")
    else:
        raise OlaError("tensor takes data, or flat data and a "
                       "shape — tensor([1, 2, 3]) or "
                       "tensor([1, 2, 3, 4], [2, 2])")
    _tensor_charge(shape)
    out = array("d", flat)
    _tensor_receipt(f"tensor made {_shape_str(shape)}",
                    [(shape, out)])
    return Tensor(shape, out)

def _tensor_filled(args, who, value):
    if len(args) != 1:
        raise OlaError(f"{who} takes one shape — {who}([2, 3])")
    shape = _parse_shape(args[0], who)
    size = _tensor_charge(shape)
    out = array("d", [value]) * size
    _tensor_receipt(f"tensor {who} {_shape_str(shape)}",
                    [(shape, out)])
    return Tensor(shape, out)

def _builtin_zeros(args):
    return _tensor_filled(args, "zeros", 0.0)

def _builtin_ones(args):
    return _tensor_filled(args, "ones", 1.0)

def _builtin_eye(args):
    if len(args) != 1 or not _is_number(args[0]) \
            or not float(args[0]).is_integer() or args[0] < 0:
        raise OlaError(f"eye takes a whole size — eye(3) — "
                       f"got {fmt(args[0]) if args else 'nothing'}")
    n = int(args[0])
    shape = (n, n)
    _tensor_charge(shape)
    out = array("d", [0.0]) * (n * n)
    for i in range(n):
        out[i * n + i] = 1.0
    _tensor_receipt(f"tensor eye {_shape_str(shape)}",
                    [(shape, out)])
    return Tensor(shape, out)

def _builtin_tensor_range(args):
    if len(args) != 1 or not _is_number(args[0]) \
            or not float(args[0]).is_integer() or args[0] < 0:
        raise OlaError("tensor_range takes a whole count — "
                       "tensor_range(5) is [0, 1, 2, 3, 4]")
    n = int(args[0])
    shape = (n,)
    _tensor_charge(shape)
    out = array("d", [float(i) for i in range(n)])
    _tensor_receipt(f"tensor range {_shape_str(shape)}",
                    [(shape, out)])
    return Tensor(shape, out)

def _builtin_dot(args):
    if len(args) != 2:
        raise OlaError("dot takes two tensors — dot(a, b)")
    a = _need_tensor(args[0], "dot")
    b = _need_tensor(args[1], "dot")
    if len(a.shape) != 1 or len(b.shape) != 1:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot dot "
            f"{_shape_str(a.shape)} with {_shape_str(b.shape)} "
            f"— dot needs two 1-D tensors (use matmul for "
            f"matrices)")
    if a.shape != b.shape:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot dot "
            f"{_shape_str(a.shape)} with {_shape_str(b.shape)} "
            f"— dot needs two vectors of the same length")
    total = 0.0
    for x, y in zip(a.data, b.data):
        total = _canon(total + x * y)
    _tensor_receipt(
        f"tensor dot {_shape_str(a.shape)} . "
        f"{_shape_str(b.shape)} -> {fmt(total)}",
        [(a.shape, a.data), (b.shape, b.data)])
    return total

def _builtin_matmul(args):
    if len(args) != 2:
        raise OlaError("matmul takes two tensors — matmul(a, b)")
    a = _need_tensor(args[0], "matmul")
    b = _need_tensor(args[1], "matmul")
    if len(a.shape) != 2 or len(b.shape) != 2:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot matmul "
            f"{_shape_str(a.shape)} by {_shape_str(b.shape)} — "
            f"matmul needs two 2-D tensors (use dot for "
            f"vectors, reshape to make a matrix)")
    m, k = a.shape
    k2, n = b.shape
    if k != k2:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot matmul "
            f"{_shape_str(a.shape)} by {_shape_str(b.shape)} — "
            f"the inner dimensions must agree ({k} against {k2})")
    shape = (m, n)
    _tensor_charge(shape)
    ad, bd = a.data, b.data
    out = array("d", [0.0]) * (m * n)
    # i, k, j: each result element accumulates over k in order —
    # the same order on every backend, so the digest agrees.
    for i in range(m):
        a_row = i * k
        o_row = i * n
        for kk in range(k):
            aik = ad[a_row + kk]
            b_row = kk * n
            for j in range(n):
                out[o_row + j] = _canon(
                    out[o_row + j] + aik * bd[b_row + j])
    _tensor_receipt(
        f"tensor matmul {_shape_str(a.shape)} x "
        f"{_shape_str(b.shape)} -> {_shape_str(shape)}",
        [(shape, out)])
    return _gop(Tensor(shape, out), "matmul", (a, b))

def _builtin_matmul_fast(args):
    """matmul_fast (stone #30, v1.20): the NAMED fast path.
    matmul's contract — same shapes, same faults — but the
    receipt names the path that computed the result, because
    the fast path is allowed to be a different summation
    order (the native backend's system BLAS) whose last
    bits are its own. Parity is scoped BY NAME: matmul is
    bit-identical across backends, always; matmul_fast is
    bit-identical between the homes that run the reference
    algorithm (here and in JS, 'path reference'), and the
    native home's receipt says 'path blas' when BLAS
    computed it — testimony stays truthful about what
    computed the number. The result carries no autograd
    node: the fast path is a forward verb, and a loss that
    reaches its parameters only through matmul_fast faults
    in gradients() as a loss that does not depend on them,
    rather than differentiating through a sum whose order
    the receipt itself disclaims."""
    if len(args) != 2:
        raise OlaError("matmul_fast takes two tensors — "
                       "matmul_fast(a, b)")
    a = _need_tensor(args[0], "matmul_fast")
    b = _need_tensor(args[1], "matmul_fast")
    if len(a.shape) != 2 or len(b.shape) != 2:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot matmul_fast "
            f"{_shape_str(a.shape)} by {_shape_str(b.shape)} — "
            f"matmul_fast needs two 2-D tensors (use dot for "
            f"vectors, reshape to make a matrix)")
    m, k = a.shape
    k2, n = b.shape
    if k != k2:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot matmul_fast "
            f"{_shape_str(a.shape)} by {_shape_str(b.shape)} — "
            f"the inner dimensions must agree ({k} against {k2})")
    shape = (m, n)
    _tensor_charge(shape)
    ad, bd = a.data, b.data
    out = array("d", [0.0]) * (m * n)
    for i in range(m):
        a_row = i * k
        o_row = i * n
        for kk in range(k):
            aik = ad[a_row + kk]
            b_row = kk * n
            for j in range(n):
                out[o_row + j] = _canon(
                    out[o_row + j] + aik * bd[b_row + j])
    _tensor_receipt(
        f"tensor matmul_fast {_shape_str(a.shape)} x "
        f"{_shape_str(b.shape)} -> {_shape_str(shape)} "
        f"path reference",
        [(shape, out)])
    return Tensor(shape, out)

def _builtin_transpose(args):
    if len(args) != 1:
        raise OlaError("transpose takes one tensor")
    t = _need_tensor(args[0], "transpose")
    shape = tuple(reversed(t.shape))
    _tensor_charge(shape)
    nd = len(t.shape)
    if nd == 1:
        out = array("d", t.data)
    elif nd == 2:
        rows, cols = t.shape
        out = array("d", [0.0]) * (rows * cols)
        td = t.data
        for i in range(rows):
            for j in range(cols):
                out[j * rows + i] = td[i * cols + j]
    else:
        # general case: reversed axes, walked by strides
        strides = []
        acc = 1
        for d in reversed(t.shape):
            strides.append(acc)
            acc *= d
        strides.reverse()
        out = array("d", [0.0]) * t.size
        for flat in range(t.size):
            rem, coords = flat, []
            for ax in range(nd):
                coords.append(rem // strides[ax])
                rem %= strides[ax]
            # destination flat index under reversed axes: the
            # destination coordinates are the source coordinates
            # reversed, folded row-major over the reversed shape
            dest = 0
            for ax in range(nd - 1, -1, -1):
                dest = dest * t.shape[ax] + coords[ax]
            out[dest] = t.data[flat]
    _tensor_receipt(
        f"tensor transpose {_shape_str(t.shape)} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "transpose", (t,))

def _builtin_reshape(args):
    if len(args) != 2:
        raise OlaError("reshape takes a tensor and a shape — "
                       "reshape(a, [3, 2])")
    t = _need_tensor(args[0], "reshape")
    shape = _parse_shape(args[1], "reshape", allow_infer=True)
    if -1 in shape:
        known = 1
        for d in shape:
            if d != -1:
                known *= d
        if known == 0 or t.size % known != 0:
            raise OlaError(
                f"TENSOR SHAPE MISMATCH: cannot reshape "
                f"{_shape_str(t.shape)} ({t.size} elements) to "
                f"{_shape_str(shape)} — {t.size} does not "
                f"divide by {known}")
        shape = tuple(t.size // known if d == -1 else d
                      for d in shape)
    if _tensor_size(shape) != t.size:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot reshape "
            f"{_shape_str(t.shape)} ({t.size} elements) to "
            f"{_shape_str(shape)} ({_tensor_size(shape)} "
            f"elements) — reshape keeps every element")
    _tensor_charge(shape)
    out = array("d", t.data)
    _tensor_receipt(
        f"tensor reshape {_shape_str(t.shape)} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "reshape", (t,))

def _builtin_tsum(args):
    if len(args) != 1:
        raise OlaError("tsum takes one tensor")
    t = _need_tensor(args[0], "tsum")
    total = 0.0
    for x in t.data:
        total = _canon(total + x)
    _tensor_receipt(
        f"tensor sum {_shape_str(t.shape)} -> {fmt(total)}",
        [(t.shape, t.data)])
    return total

def _builtin_tmean(args):
    if len(args) != 1:
        raise OlaError("tmean takes one tensor")
    t = _need_tensor(args[0], "tmean")
    if t.size == 0:
        raise OlaError(f"tmean of an empty tensor "
                       f"{_shape_str(t.shape)} — there is "
                       f"nothing to average")
    total = 0.0
    for x in t.data:
        total = _canon(total + x)
    mean = _canon(total / t.size)
    _tensor_receipt(
        f"tensor mean {_shape_str(t.shape)} -> {fmt(mean)}",
        [(t.shape, t.data)])
    return mean

def _builtin_tshape(args):
    if len(args) != 1:
        raise OlaError("tshape takes one tensor")
    return list(_need_tensor(args[0], "tshape").shape)

def _builtin_tsize(args):
    if len(args) != 1:
        raise OlaError("tsize takes one tensor")
    return _need_tensor(args[0], "tsize").size

def _tensor_offset(t, idx, who):
    if not isinstance(idx, list):
        raise OlaError(f"{who} needs an index list like "
                       f"[1, 2], got {fmt(idx)}")
    if len(idx) != len(t.shape):
        raise OlaError(f"{who} needs {len(t.shape)} index(es) "
                       f"for shape {_shape_str(t.shape)}, "
                       f"got {len(idx)}")
    offset, stride = 0, 1
    for ax in range(len(t.shape) - 1, -1, -1):
        i = _force(idx[ax])
        if not _is_number(i) or not float(i).is_integer():
            raise OlaError(f"{who} indexes must be whole "
                           f"numbers, got {fmt(i)}")
        i = int(i)
        if i < 0:
            i += t.shape[ax]
        if i < 0 or i >= t.shape[ax]:
            raise OlaError(f"{who} index {fmt(idx)} is outside "
                           f"shape {_shape_str(t.shape)}")
        offset += i * stride
        stride *= t.shape[ax]
    return offset

def _builtin_tat(args):
    if len(args) != 2:
        raise OlaError("tat takes a tensor and an index list — "
                       "tat(a, [1, 2])")
    t = _need_tensor(args[0], "tat")
    return t.data[_tensor_offset(t, args[1], "tat")]

def _builtin_tset(args):
    if len(args) != 3:
        raise OlaError("tset takes a tensor, an index list and "
                       "a value — tset(a, [1, 2], 9)")
    t = _need_tensor(args[0], "tset")
    if not _is_number(args[2]):
        raise OlaError(f"tset value must be a number, got "
                       f"{fmt(args[2])}")
    t.data[_tensor_offset(t, args[1], "tset")] = \
        _canon(float(args[2]))
    # an in-place write retires the value from the autograd
    # graph (stone #28): the graph recorded what the operations
    # made, and a hand-written element is not that any more
    t.gop = None
    return t

def _builtin_tlist(args):
    if len(args) != 1:
        raise OlaError("tlist takes one tensor")
    t = _need_tensor(args[0], "tlist")
    def build(shape, offset):
        if len(shape) == 1:
            return [t.data[offset + i] for i in range(shape[0])]
        step = _tensor_size(shape[1:])
        return [build(shape[1:], offset + i * step)
                for i in range(shape[0])]
    return build(t.shape, 0)

# ------------------------------------------------- operations (v1.14)
# Stone #24, the second stone of the math path: convolution and
# the FFT — the signal-processing gateway the tensor stone was
# laid to stand on.
#
#   conv1d(signal, kernel)   true 1-D convolution, full mode:
#                            out[i] = sum_j a[j] * k[i - j] (the
#                            kernel is flipped, as np.convolve
#                            and scipy convolve flip it), output
#                            [n + m - 1]
#   conv2d(image, kernel)    the same in 2-D, kernel flipped on
#                            both axes, output [h + kh - 1,
#                            w + kw - 1]
#   fft(x)                   the discrete Fourier transform:
#                            a real [n] or a complex [n, 2] in,
#                            a complex [n, 2] out
#   ifft(X)                  its inverse, 1/n scaling included
#
# COMPLEX NUMBERS are interleaved doubles in ONE ordinary
# tensor of shape [n, 2] — column 0 the real part, column 1 the
# imaginary — not a new value kind. The shape vow, the budget
# charge and the digest all work on [n, 2] exactly as they work
# on any tensor, in all three backends, with no new machinery;
# a complex kind would have needed a new value tag in every
# backend for no extra contract power.
#
# THE LENGTH STORY, stated plainly: fft/ifft are radix-2
# Cooley–Tukey, so the length must be a power of two. Anything
# else faults BY NAME. Nothing is ever padded silently — pad
# with zeros yourself, in the open, where the padding is part
# of the program and the receipts.
#
# Accumulation order is fixed everywhere (convolution sums j
# ascending; the FFT is the iterative bit-reversal form, each
# stage's twiddle seeded once from cos/sin and advanced by
# complex multiplication — IEEE operations in an identical
# order on every backend), and NaN is canonicalized on store,
# so the digests — and the chains — agree across interpreter,
# JS and native, exactly as the tensor stone's do. The one
# platform input is the per-stage cos/sin seed: on the machine
# that laid this stone, Python, Node and C agree on those
# values bit for bit (verified for every stage angle of every
# length to 2^22); the proofs assert chain parity at the sizes
# they run.

def _builtin_conv1d(args):
    if len(args) != 2:
        raise OlaError("conv1d takes two tensors — "
                       "conv1d(signal, kernel)")
    a = _need_tensor(args[0], "conv1d")
    k = _need_tensor(args[1], "conv1d")
    if len(a.shape) != 1 or len(k.shape) != 1:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot conv1d "
            f"{_shape_str(a.shape)} with {_shape_str(k.shape)} "
            f"— conv1d needs two 1-D tensors (a signal and a "
            f"kernel)")
    n, m = a.shape[0], k.shape[0]
    if n == 0 or m == 0:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot conv1d "
            f"{_shape_str(a.shape)} with {_shape_str(k.shape)} "
            f"— the signal and kernel must both be non-empty")
    shape = (n + m - 1,)
    _tensor_charge(shape)
    ad, kd = a.data, k.data
    out = array("d", [0.0]) * (n + m - 1)
    for i in range(n + m - 1):
        lo = i - (m - 1)
        if lo < 0:
            lo = 0
        hi = i
        if hi > n - 1:
            hi = n - 1
        acc = 0.0
        for j in range(lo, hi + 1):
            acc = _canon(acc + ad[j] * kd[i - j])
        out[i] = acc
    _tensor_receipt(
        f"tensor conv1d {_shape_str(a.shape)} x "
        f"{_shape_str(k.shape)} -> {_shape_str(shape)}",
        [(shape, out)])
    return _gop(Tensor(shape, out), "barrier:conv1d", (a, k))

def _builtin_conv2d(args):
    if len(args) != 2:
        raise OlaError("conv2d takes two tensors — "
                       "conv2d(image, kernel)")
    a = _need_tensor(args[0], "conv2d")
    k = _need_tensor(args[1], "conv2d")
    if len(a.shape) != 2 or len(k.shape) != 2:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot conv2d "
            f"{_shape_str(a.shape)} with {_shape_str(k.shape)} "
            f"— conv2d needs two 2-D tensors (an image and a "
            f"kernel)")
    h, w = a.shape
    kh, kw = k.shape
    if h == 0 or w == 0 or kh == 0 or kw == 0:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot conv2d "
            f"{_shape_str(a.shape)} with {_shape_str(k.shape)} "
            f"— the image and kernel must be non-empty in "
            f"every dimension")
    shape = (h + kh - 1, w + kw - 1)
    _tensor_charge(shape)
    ad, kd = a.data, k.data
    oh, ow = shape
    out = array("d", [0.0]) * (oh * ow)
    for y in range(oh):
        ulo = y - (kh - 1)
        if ulo < 0:
            ulo = 0
        uhi = y
        if uhi > h - 1:
            uhi = h - 1
        for x in range(ow):
            vlo = x - (kw - 1)
            if vlo < 0:
                vlo = 0
            vhi = x
            if vhi > w - 1:
                vhi = w - 1
            acc = 0.0
            for u in range(ulo, uhi + 1):
                a_row = u * w
                k_row = (y - u) * kw
                o = y * ow + x
                for v in range(vlo, vhi + 1):
                    acc = _canon(acc + ad[a_row + v]
                                 * kd[k_row + (x - v)])
            out[y * ow + x] = acc
    _tensor_receipt(
        f"tensor conv2d {_shape_str(a.shape)} x "
        f"{_shape_str(k.shape)} -> {_shape_str(shape)}",
        [(shape, out)])
    return _gop(Tensor(shape, out), "barrier:conv2d", (a, k))

def _is_pow2(n):
    return n >= 1 and (n & (n - 1)) == 0

def _fft_fault(who, what, shape):
    raise OlaError(f"TENSOR SHAPE MISMATCH: {who} {what} "
                   f"{_shape_str(shape)}")

def _fft_go(re, im, n, invert):
    """Iterative radix-2 Cooley–Tukey over parallel real and
    imaginary arrays of length n (a power of two), in place.
    The operation order — bit-reversal permutation, stages of
    doubling length, twiddle advanced by one complex multiply
    per butterfly — is fixed, so every backend rounds the same
    way and the digests agree."""
    # bit-reversal permutation
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            re[i], re[j] = re[j], re[i]
            im[i], im[j] = im[j], im[i]
    length = 2
    while length <= n:
        ang = (2.0 * math.pi / length) * (1.0 if invert else -1.0)
        wlen_r = math.cos(ang)
        wlen_i = math.sin(ang)
        half = length // 2
        # stone #25: per-stage twiddle table, built by the SAME
        # recurrence from the SAME seed, so every entry is
        # bit-identical to the value the old in-loop advance
        # produced — results and digests do not change
        twr = [0.0] * half
        twi = [0.0] * half
        wr, wi = 1.0, 0.0
        for off in range(half):
            twr[off] = wr
            twi[off] = wi
            wr, wi = _canon(wr * wlen_r - wi * wlen_i), \
                _canon(wr * wlen_i + wi * wlen_r)
        for base in range(0, n, length):
            for off in range(half):
                wr, wi = twr[off], twi[off]
                u = base + off
                v = u + half
                vr = _canon(re[v] * wr - im[v] * wi)
                vi = _canon(re[v] * wi + im[v] * wr)
                re[v] = _canon(re[u] - vr)
                im[v] = _canon(im[u] - vi)
                re[u] = _canon(re[u] + vr)
                im[u] = _canon(im[u] + vi)
        length <<= 1
    if invert:
        for i in range(n):
            re[i] = _canon(re[i] / n)
            im[i] = _canon(im[i] / n)

def _builtin_fft(args):
    if len(args) != 1:
        raise OlaError("fft takes one tensor — fft(signal)")
    t = _need_tensor(args[0], "fft")
    if len(t.shape) == 1:
        n = t.shape[0]
        complex_in = False
    elif len(t.shape) == 2 and t.shape[1] == 2:
        n = t.shape[0]
        complex_in = True
    else:
        _fft_fault("fft", "needs a real [n] or complex [n, 2] "
                   "tensor, got", t.shape)
    if not _is_pow2(n):
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: fft needs a power-of-two "
            f"length, got {n} in {_shape_str(t.shape)} — fft is "
            f"radix-2 and pads nothing; pad the signal yourself "
            f"to the next power of two")
    shape = (n, 2)
    _tensor_charge(shape)
    re = array("d", [0.0]) * n
    im = array("d", [0.0]) * n
    if complex_in:
        for i in range(n):
            re[i] = t.data[2 * i]
            im[i] = t.data[2 * i + 1]
    else:
        for i in range(n):
            re[i] = t.data[i]
    _fft_go(re, im, n, False)
    out = array("d", [0.0]) * (2 * n)
    for i in range(n):
        out[2 * i] = re[i]
        out[2 * i + 1] = im[i]
    _tensor_receipt(
        f"tensor fft {_shape_str(t.shape)} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "barrier:fft", (t,))

def _builtin_ifft(args):
    if len(args) != 1:
        raise OlaError("ifft takes one tensor — ifft(spectrum)")
    t = _need_tensor(args[0], "ifft")
    if len(t.shape) != 2 or t.shape[1] != 2:
        _fft_fault("ifft", "needs a complex [n, 2] tensor, got",
                   t.shape)
    n = t.shape[0]
    if not _is_pow2(n):
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: ifft needs a power-of-two "
            f"length, got {n} in {_shape_str(t.shape)} — ifft "
            f"is radix-2 and pads nothing")
    shape = (n, 2)
    _tensor_charge(shape)
    re = array("d", [0.0]) * n
    im = array("d", [0.0]) * n
    for i in range(n):
        re[i] = t.data[2 * i]
        im[i] = t.data[2 * i + 1]
    _fft_go(re, im, n, True)
    out = array("d", [0.0]) * (2 * n)
    for i in range(n):
        out[2 * i] = re[i]
        out[2 * i + 1] = im[i]
    _tensor_receipt(
        f"tensor ifft {_shape_str(t.shape)} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "barrier:ifft", (t,))

# ---- stone #25: the parity surface — tslice, tstack, trand,
# rfft, the LU family (tsolve, tdet, tinv) and the .npy powers
# tsave/tload. Every fault text, operation order and receipt
# detail here is mirrored word for word in the JS compiler and
# (except the file powers, which it refuses by name) the native
# backend, so a program testifies identically wherever it runs.

def _whole_arg(v, what):
    if not _is_number(v) or not float(v).is_integer():
        raise OlaError(f"{what} must be a whole number, got "
                       f"{fmt(v)}")
    return int(v)

def _builtin_tslice(args):
    if len(args) != 4:
        raise OlaError("tslice takes a tensor, an axis, a start "
                       "and a stop — tslice(t, 0, 1, 3)")
    t = _need_tensor(args[0], "tslice")
    axis = _whole_arg(args[1], "tslice axis")
    start = _whole_arg(args[2], "tslice start")
    stop = _whole_arg(args[3], "tslice stop")
    ax = axis + len(t.shape) if axis < 0 else axis
    if ax < 0 or ax >= len(t.shape):
        raise OlaError(
            f"TENSOR INDEX: tslice axis {axis} does not exist "
            f"in shape {_shape_str(t.shape)}")
    dim = t.shape[ax]
    lo = start + dim if start < 0 else start
    hi = stop + dim if stop < 0 else stop
    if lo < 0 or hi < lo or hi > dim:
        raise OlaError(
            f"TENSOR INDEX: tslice range [{lo}, {hi}) is "
            f"outside axis {ax} of length {dim} in shape "
            f"{_shape_str(t.shape)}")
    shape = t.shape[:ax] + (hi - lo,) + t.shape[ax + 1:]
    _tensor_charge(shape)
    inner = _tensor_size(t.shape[ax + 1:])
    pre = _tensor_size(t.shape[:ax])
    slab = inner * (hi - lo)
    out = array("d", [0.0]) * _tensor_size(shape)
    for o in range(pre):
        src = (o * dim + lo) * inner
        out[o * slab:(o + 1) * slab] = t.data[src:src + slab]
    _tensor_receipt(
        f"tensor tslice {_shape_str(t.shape)} axis {ax} "
        f"[{lo}, {hi}) -> {_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "tslice", (t,), (ax, lo, hi))

def _builtin_tstack(args):
    if len(args) != 3:
        raise OlaError("tstack takes two tensors and an axis — "
                       "tstack(a, b, 0)")
    a = _need_tensor(args[0], "tstack")
    b = _need_tensor(args[1], "tstack")
    axis = _whole_arg(args[2], "tstack axis")
    if len(a.shape) != len(b.shape):
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: tstack needs two tensors "
            f"with the same number of dimensions, got "
            f"{_shape_str(a.shape)} and {_shape_str(b.shape)}")
    ax = axis + len(a.shape) if axis < 0 else axis
    if ax < 0 or ax >= len(a.shape):
        raise OlaError(
            f"TENSOR INDEX: tstack axis {axis} does not exist "
            f"for shape {_shape_str(a.shape)}")
    for i in range(len(a.shape)):
        if i != ax and a.shape[i] != b.shape[i]:
            raise OlaError(
                f"TENSOR SHAPE MISMATCH: cannot stack "
                f"{_shape_str(a.shape)} and "
                f"{_shape_str(b.shape)} along axis {ax} — every "
                f"dimension but the stacking axis must agree "
                f"(dimension {i}: {a.shape[i]} against "
                f"{b.shape[i]})")
    shape = a.shape[:ax] + (a.shape[ax] + b.shape[ax],) \
        + a.shape[ax + 1:]
    _tensor_charge(shape)
    inner = _tensor_size(a.shape[ax + 1:])
    pre = _tensor_size(a.shape[:ax])
    aslab = inner * a.shape[ax]
    bslab = inner * b.shape[ax]
    out = array("d", [0.0]) * _tensor_size(shape)
    for o in range(pre):
        out[o * (aslab + bslab):o * (aslab + bslab) + aslab] = \
            a.data[o * aslab:(o + 1) * aslab]
        out[o * (aslab + bslab) + aslab:(o + 1) * (aslab + bslab)] = \
            b.data[o * bslab:(o + 1) * bslab]
    _tensor_receipt(
        f"tensor tstack {_shape_str(a.shape)} + "
        f"{_shape_str(b.shape)} axis {ax} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "tstack", (a, b), (ax,))

def _builtin_trand(args):
    if len(args) != 2:
        raise OlaError("trand takes a shape and a seed — "
                       "trand([2, 3], 42)")
    shape = _parse_shape(args[0], "trand")
    seed = _whole_arg(args[1], "trand seed")
    state = seed % 4294967296
    if state == 0:
        raise OlaError(
            f"TENSOR VALUE: trand seed {fmt(seed)} gives the "
            f"xorshift32 state 0, which never changes — pick "
            f"any other seed")
    size = _tensor_charge(shape)
    out = array("d", [0.0]) * size
    s = state
    for i in range(size):
        s ^= (s << 13) & 0xFFFFFFFF
        s ^= s >> 17
        s ^= (s << 5) & 0xFFFFFFFF
        out[i] = s / 4294967296.0
    _tensor_receipt(
        f"tensor trand {_shape_str(shape)} seed {fmt(seed)}",
        [(shape, out)])
    return Tensor(shape, out)

def _builtin_rfft(args):
    if len(args) != 1:
        raise OlaError("rfft takes one tensor — rfft(signal)")
    t = _need_tensor(args[0], "rfft")
    if len(t.shape) != 1:
        _fft_fault("rfft", "needs a real [n] tensor, got",
                   t.shape)
    n = t.shape[0]
    if not _is_pow2(n):
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: rfft needs a power-of-two "
            f"length, got {n} in {_shape_str(t.shape)} — rfft "
            f"is radix-2 and pads nothing; pad the signal "
            f"yourself to the next power of two")
    shape = (n // 2 + 1, 2)
    _tensor_charge(shape)
    out = array("d", [0.0]) * (2 * (n // 2 + 1))
    if n == 1:
        out[0] = t.data[0]
    else:
        m = n // 2
        re = array("d", [0.0]) * m
        im = array("d", [0.0]) * m
        for i in range(m):
            re[i] = t.data[2 * i]
            im[i] = t.data[2 * i + 1]
        _fft_go(re, im, m, False)
        # twiddles by recurrence from the stage seed — the seed
        # angle is one of fft's own stage angles and the
        # recurrence is the same arithmetic in every backend,
        # so the values are bit-identical across backends
        ang = -2.0 * math.pi / n
        sr, si = math.cos(ang), math.sin(ang)
        wr, wi = 1.0, 0.0
        for k in range(m + 1):
            k2 = (m - k) % m
            # at k == m the packed spectrum wraps: Z[m] is
            # read as Z[0], which makes the Nyquist bin come
            # out as re(Z[0]) - im(Z[0]), the alternating sum
            zkr, zki = re[k % m], im[k % m]
            zmr, zmi = re[k2], im[k2]
            er, ei = (zkr + zmr) / 2.0, (zki - zmi) / 2.0
            orr, oi = (zki + zmi) / 2.0, (zmr - zkr) / 2.0
            out[2 * k] = _canon(er + _canon(wr * orr - wi * oi))
            out[2 * k + 1] = _canon(ei + _canon(wr * oi + wi * orr))
            wr, wi = _canon(wr * sr - wi * si), \
                _canon(wr * si + wi * sr)
    _tensor_receipt(
        f"tensor rfft {_shape_str(t.shape)} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "barrier:rfft", (t,))

def _lu_factor(lu, n):
    """LU factorization with partial pivoting, in place on a
    flat row-major list; returns the row permutation. The pivot
    rule (first row at or below the diagonal holding the
    strictly largest |value|) and the operation order are the
    cross-backend contract, so tsolve/tdet/tinv produce
    identical numbers in the interpreter, JS and native."""
    perm = list(range(n))
    for col in range(n):
        piv, best = col, abs(lu[col * n + col])
        for r in range(col + 1, n):
            v = abs(lu[r * n + col])
            if v > best:
                best, piv = v, r
        if best == 0.0:
            raise OlaError(
                f"TENSOR SINGULAR: the matrix is singular (a "
                f"zero pivot at step {col}) — it has no "
                f"inverse, so this operation has no answer")
        if piv != col:
            for cix in range(n):
                lu[col * n + cix], lu[piv * n + cix] = \
                    lu[piv * n + cix], lu[col * n + cix]
            perm[col], perm[piv] = perm[piv], perm[col]
        for r in range(col + 1, n):
            factor = _canon(lu[r * n + col] / lu[col * n + col])
            lu[r * n + col] = factor
            for cix in range(col + 1, n):
                lu[r * n + cix] = _canon(
                    lu[r * n + cix]
                    - _canon(factor * lu[col * n + cix]))
    return perm

def _lu_solve(lu, n, perm, x, k):
    """Solve against the factored matrix, in place: x holds
    the right side as n rows of k (row-major) and leaves as the
    solution. Same order as every backend."""
    x[:] = array("d", [x[perm[i] * k + c] for i in range(n)
                       for c in range(k)])
    for i in range(1, n):
        for j in range(i):
            f = lu[i * n + j]
            for c in range(k):
                x[i * k + c] = _canon(
                    x[i * k + c] - _canon(f * x[j * k + c]))
    for i in range(n - 1, -1, -1):
        for j in range(i + 1, n):
            f = lu[i * n + j]
            for c in range(k):
                x[i * k + c] = _canon(
                    x[i * k + c] - _canon(f * x[j * k + c]))
        dv = lu[i * n + i]
        for c in range(k):
            x[i * k + c] = _canon(x[i * k + c] / dv)

def _need_square(t, who):
    if len(t.shape) != 2 or t.shape[0] != t.shape[1]:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: {who} needs a square "
            f"[n, n] matrix, got {_shape_str(t.shape)}")

def _builtin_tsolve(args):
    if len(args) != 2:
        raise OlaError("tsolve takes a matrix and a right "
                       "side — tsolve(a, b)")
    a = _need_tensor(args[0], "tsolve")
    b = _need_tensor(args[1], "tsolve")
    _need_square(a, "tsolve")
    n = a.shape[0]
    if len(b.shape) == 1 and b.shape[0] == n:
        k = 1
    elif len(b.shape) == 2 and b.shape[0] == n:
        k = b.shape[1]
    else:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: tsolve needs the right "
            f"side to be [n] or [n, k] with the same n as the "
            f"matrix {_shape_str(a.shape)}, got "
            f"{_shape_str(b.shape)}")
    _tensor_charge(b.shape)
    lu = array("d", a.data)
    perm = _lu_factor(lu, n)
    out = array("d", b.data)
    _lu_solve(lu, n, perm, out, k)
    _tensor_receipt(
        f"tensor tsolve {_shape_str(a.shape)} x "
        f"{_shape_str(b.shape)} -> {_shape_str(b.shape)}",
        [(b.shape, out)])
    return _gop(Tensor(b.shape, out), "barrier:tsolve", (a, b))

def _perm_sign(perm):
    seen = [False] * len(perm)
    sign = 1
    for i in range(len(perm)):
        if seen[i]:
            continue
        length, j = 0, i
        while not seen[j]:
            seen[j] = True
            j = perm[j]
            length += 1
        if length > 1 and (length - 1) % 2 == 1:
            sign = -sign
    return sign

def _builtin_tdet(args):
    if len(args) != 1:
        raise OlaError("tdet takes one matrix — tdet(a)")
    t = _need_tensor(args[0], "tdet")
    _need_square(t, "tdet")
    n = t.shape[0]
    lu = array("d", t.data)
    perm = _lu_factor(lu, n)
    det = float(_perm_sign(perm))
    for i in range(n):
        det = _canon(det * lu[i * n + i])
    _tensor_receipt(
        f"tensor tdet {_shape_str(t.shape)} -> {fmt(det)}",
        [(t.shape, t.data)])
    return det

def _builtin_tinv(args):
    if len(args) != 1:
        raise OlaError("tinv takes one matrix — tinv(a)")
    t = _need_tensor(args[0], "tinv")
    _need_square(t, "tinv")
    n = t.shape[0]
    shape = (n, n)
    _tensor_charge(shape)
    lu = array("d", t.data)
    perm = _lu_factor(lu, n)
    out = array("d", [0.0]) * (n * n)
    for c in range(n):
        col = array("d", [0.0]) * n
        for i in range(n):
            col[i] = 1.0 if i == c else 0.0
        _lu_solve(lu, n, perm, col, 1)
        for i in range(n):
            out[i * n + c] = col[i]
    _tensor_receipt(
        f"tensor tinv {_shape_str(t.shape)} -> "
        f"{_shape_str(shape)}", [(shape, out)])
    return _gop(Tensor(shape, out), "barrier:tinv", (t,))

# ---------------------------------------------------------------
# Stone #27 — the ML layer (DESIGN v1.17): matvec, and the
# activations relu / sigmoid / tanh / softmax. Inference math
# only; training is a later stone, named as such in ML-REPORT.
#
# The transcendental problem, stated once: sigmoid, tanh and
# softmax all need exp, and a receipt's digest hashes the raw
# result bytes — so exp must return the SAME bits on every
# backend, or the chains fork. Platform libm does not promise
# that: measured on 704,802 values, this machine's glibc exp
# and Node's V8 exp disagree on 7.5% of inputs (about a ulp —
# small, and fatal to a digest). So exp here is a portable
# kernel, one algorithm written once and carried statement for
# statement into all three backends: argument reduction by
# ln 2 in hi/lo parts (the hi part has 32 trailing zero bits,
# so k * ln2_hi is exact), a polynomial whose coefficients are
# the EXACT Taylor coefficients of the reduced problem —
# rational numbers derived from the Bernoulli numbers, not
# fitted digits copied from a table — and a two-step power-
# of-two scaling that stays exact into the subnormals. It is
# validated against the platform libm as an oracle, never
# called at run time: max error 1 ulp over millions of values
# (see proofs/prove_ml.py). sigmoid and tanh are built on it
# and inherit its bit-identity; measured against the true
# values they stay within 2 ulp (sigmoid) and 3 ulp (tanh).
#
# Softmax's axis rule: softmax(t) runs over the LAST axis;
# softmax(t, axis) names one, negative axes counting from the
# end like tslice's. The receipt records the resolved axis.
# The max of each slice is subtracted before exp — the
# stability step a naive softmax skips, and the reason a
# naive one returns NaNs on logits like [1000, 1001, 999]
# where this one returns the exact probabilities (the proof
# shows both). A NaN inside a slice poisons that slice, as
# in NumPy. Whole-tensor softmax is deliberately not a form:
# reshape to one axis and say so.
#
# Bias addition is NOT a verb: a bias vector reaches a matrix
# through the ordinary + operator and stone #25's stated
# broadcasting rule, exactly like any other tensor pair.

_ML_INV_LN2 = 1.4426950408889634
_ML_LN2_HI = 0.6931471803691238
_ML_LN2_LO = 1.9082149292705877e-10
_ML_EXP_HI = 709.782712893384      # exp overflows above this
_ML_EXP_LO = -745.1332191019411    # exp underflows to 0 below
_ML_SMALL = 0.2079441541679836     # 0.3 * ln2: k = 0 inside
# The exact coefficients of g(t) = (x - c)/x^2, t = x^2, where
# c is defined by exp(x) = 1 + x + x*c/(2 - c):
# 1/6, -1/360, 1/15120, -1/604800, 1/23950080,
# -691/653837184000, 7/261534873600.
_ML_EXP_Q = (0.16666666666666666, -0.002777777777777778,
             6.613756613756614e-05, -1.6534391534391535e-06,
             4.17535139757362e-08, -1.0568380277374986e-09,
             2.6765073061369358e-11)
# tanh's small-argument coefficients: tanh(x)/x = 1 + u*P(u),
# u = x^2, P's coefficients the exact Bernoulli rationals
# -1/3, 2/15, -17/315, 62/2835, -1382/155925, ... (12 terms).
_ML_TANH_C = (-0.3333333333333333, 0.13333333333333333,
              -0.05396825396825397, 0.021869488536155203,
              -0.008863235529902197, 0.003592128036572481,
              -0.0014558343870513183, 0.000590027440945586,
              -0.00023912911424355248, 9.691537956929451e-05,
              -3.927832388331683e-05, 1.5918905069328964e-05)

def _ml_pow2(k):
    return struct.unpack("<d", struct.pack("<Q", (k + 1023) << 52))[0]

def _ml_scalbn(y, k):
    if -1022 <= k <= 1023:
        return y * _ml_pow2(k)
    if k < -1022:
        return (y * _ml_pow2(k + 1000)) * _ml_pow2(-1000)
    return (y * _ml_pow2(1000)) * _ml_pow2(k - 1000)

def _ml_exp(x):
    if x != x:
        return x + x
    hi = struct.unpack("<I", struct.pack("<d", x)[4:])[0]
    if (hi & 0x7fffffff) >= 0x7ff00000:
        return math.inf if hi >> 31 == 0 else 0.0
    if x > _ML_EXP_HI:
        return math.inf
    if x < _ML_EXP_LO:
        return 0.0
    if abs(x) <= _ML_SMALL:
        k = 0
        hpart = x
        lpart = 0.0
    else:
        k = int(_ML_INV_LN2 * x + (0.5 if x > 0 else -0.5))
        t = float(k)
        hpart = x - t * _ML_LN2_HI
        lpart = t * _ML_LN2_LO
    r = hpart - lpart
    t2 = r * r
    q = _ML_EXP_Q
    c = r - t2 * (q[0] + t2 * (q[1] + t2 * (q[2] + t2 * (q[3] +
                  t2 * (q[4] + t2 * (q[5] + t2 * q[6]))))))
    if k == 0:
        return 1.0 - ((r * c) / (c - 2.0) - r)
    y = 1.0 - ((lpart - (r * c) / (2.0 - c)) - hpart)
    return _ml_scalbn(y, k)

def _ml_sigmoid(x):
    # Branch form: exp's argument is never positive, so no
    # input — however large — can overflow on its way through.
    if x != x:
        return x + x
    if x >= 0.0:
        return 1.0 / (1.0 + _ml_exp(-x))
    e = _ml_exp(x)
    return e / (1.0 + e)

def _ml_tanh(x):
    if x != x:
        return x + x
    if x == 0.0:
        return x
    ax = abs(x)
    if ax >= 22.0:
        return 1.0 if x > 0 else -1.0
    if ax < 0.25:
        u = x * x
        cs = _ML_TANH_C
        p = cs[-1]
        for c in reversed(cs[:-1]):
            p = c + u * p
        return x * (1.0 + u * p)
    t = _ml_exp(2.0 * ax)
    s = (t - 1.0) / (t + 1.0)
    return s if x > 0 else -s

def _ml_relu(x):
    if x != x:
        return x
    return x if x > 0.0 else 0.0

def _ml_activation(args, who, fn):
    if len(args) != 1:
        raise OlaError(f"{who} takes one tensor — {who}(t)")
    t = _need_tensor(args[0], who)
    _tensor_charge(t.shape)
    out = array("d", [_canon(fn(v)) for v in t.data])
    _tensor_receipt(
        f"tensor {who} {_shape_str(t.shape)} -> "
        f"{_shape_str(t.shape)}", [(t.shape, out)])
    return _gop(Tensor(t.shape, out), who, (t,))

def _builtin_relu(args):
    return _ml_activation(args, "relu", _ml_relu)

def _builtin_sigmoid(args):
    return _ml_activation(args, "sigmoid", _ml_sigmoid)

def _builtin_tanh(args):
    return _ml_activation(args, "tanh", _ml_tanh)

def _builtin_softmax(args):
    if len(args) not in (1, 2):
        raise OlaError("softmax takes a tensor and an optional "
                       "axis — softmax(t) or softmax(t, axis)")
    t = _need_tensor(args[0], "softmax")
    ax = _softmax_axis(args, t)
    _tensor_charge(t.shape)
    out = _softmax_data(t, ax)
    _tensor_receipt(
        f"tensor softmax {_shape_str(t.shape)} axis {ax} -> "
        f"{_shape_str(t.shape)}", [(t.shape, out)])
    return _gop(Tensor(t.shape, out), "softmax", (t,), (ax,))

def _softmax_axis(args, t):
    nd = len(t.shape)
    if len(args) == 1:
        return nd - 1
    axis = _whole_arg(args[1], "softmax axis")
    ax = axis + nd if axis < 0 else axis
    if ax < 0 or ax >= nd:
        raise OlaError(
            f"TENSOR INDEX: softmax axis {axis} does not "
            f"exist in shape {_shape_str(t.shape)}")
    return ax

def _softmax_data(t, ax):
    shape = t.shape
    n = shape[ax]
    stride = 1
    for d in shape[ax + 1:]:
        stride *= d
    block = n * stride
    data = t.data
    out = array("d", [0.0]) * len(data)
    if len(data) == 0:
        return out
    for base in range(0, len(data), block):
        for off in range(stride):
            m = None
            nan = False
            for j in range(n):
                v = data[base + off + j * stride]
                if v != v:
                    nan = True
                elif m is None or v > m:
                    m = v
            if nan:
                m = float("nan")
            total = 0.0
            for j in range(n):
                idx = base + off + j * stride
                e = _ml_exp(data[idx] - m)
                out[idx] = e
                total += e
            for j in range(n):
                idx = base + off + j * stride
                out[idx] = _canon(out[idx] / total)
    return out

def _builtin_matvec(args):
    if len(args) != 2:
        raise OlaError("matvec takes two tensors — matvec(a, v)")
    a = _need_tensor(args[0], "matvec")
    v = _need_tensor(args[1], "matvec")
    if len(a.shape) != 2 or len(v.shape) != 1:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot matvec "
            f"{_shape_str(a.shape)} by {_shape_str(v.shape)} — "
            f"matvec needs a 2-D tensor and a 1-D tensor (a "
            f"matrix and a vector; use matmul for two "
            f"matrices, dot for two vectors)")
    m, n = a.shape
    if v.shape[0] != n:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cannot matvec "
            f"{_shape_str(a.shape)} by {_shape_str(v.shape)} — "
            f"the inner dimensions must agree ({n} against "
            f"{v.shape[0]})")
    shape = (m,)
    _tensor_charge(shape)
    out = array("d", [0.0]) * m
    ad, vd = a.data, v.data
    for i in range(m):
        base = i * n
        acc = 0.0
        for k in range(n):
            acc += ad[base + k] * vd[k]
        out[i] = _canon(acc)
    _tensor_receipt(
        f"tensor matvec {_shape_str(a.shape)} x "
        f"{_shape_str(v.shape)} -> {_shape_str(shape)}",
        [(shape, out)])
    return _gop(Tensor(shape, out), "matvec", (a, v))

# ---------------------------------------------------------------
# Stone #28 — autograd (DESIGN v1.18): tlog, the losses
# cross_entropy / tmse, gradients(), and the optimizers
# sgd_step / adam_state / adam_step. Training, at last — under
# the same discipline as everything since the tensor: the
# shape is a vow, the arithmetic is one algorithm in every
# home, and every step testifies.
#
# THE GRAPH RIDES ON THE VALUES. There is no global tape and
# nothing to rewind: every differentiable operation attaches a
# node to its result — (op, inputs, aux) on Tensor.gop —
# naming what made it and what it was made from. A leaf (a
# tensor no operation made: tensor(), zeros(), trand(), a row
# read, a tload) carries None. gradients(loss, leaves) walks
# the graph from the loss in reverse, applying the per-verb
# backward rules below, and answers one gradient per leaf.
# Because the graph is part of the values, it is exactly as
# immutable and replayable as they are: a replayed run rebuilds
# the identical graph and the identical gradients, and an
# in-place write (tset, a row assignment) retires the value
# from the graph — the graph testifies about operations, and a
# hand-written element is not one.
#
# Scalar reductions (dot, tsum, tmean, tdet) return bare
# numbers, and a bare number cannot carry a graph — their
# results are CONSTANTS to the graph, endpoints by design.
# Losses are therefore built with the loss verbs (or any
# tensor path that ends in one element).
#
# BACKWARD ARITHMETIC, one convention in every home that
# carries the stone (the interpreter and the JS runtime since
# stone #28; the native backend since stone #36, which grew
# its tensor the same graph node): the raw helpers
# below repeat the forward operations on bare data with the
# forward's exact loop orders, sealing nothing and charging
# nothing — the runtime differentiating is machinery, like the
# checker judging, not a program act. Accumulations follow the
# forward's own habit (matmul-family sums canonicalize per
# add, the rest accumulate plainly and canonicalize on store).
#
# TESTIMONY GRANULARITY, designed: a training step's forward
# operations seal as they always have; gradients() seals ONE
# receipt per requested gradient (its digest is the
# testimony); sgd_step / adam_step seal ONE receipt per
# parameter (the new value's digest, the step and rate in the
# detail); adam_state seals the ordinary zeros receipts its
# state tensors are born with. The backward pass's internal
# arithmetic seals nothing of its own. So a step's chain grows
# by (forward ops + gradients asked + parameters stepped)
# entries — linear in the step, never in the graph's size.

_ML_SQRT2 = 1.4142135623730951
# The exact Taylor coefficients of atanh: 1/(2k+1) for
# k = 16 .. 0, rendered as decimals (each is the nearest
# double to the rational, as the exp kernel's constants are).
_ML_LOG_C = (0.030303030303030304, 0.03225806451612903,
             0.034482758620689655, 0.037037037037037035, 0.04,
             0.043478260869565216, 0.047619047619047616,
             0.05263157894736842, 0.058823529411764705,
             0.06666666666666667, 0.07692307692307693,
             0.09090909090909091, 0.1111111111111111,
             0.14285714285714285, 0.2, 0.3333333333333333, 1.0)

def _ml_log(x):
    """The portable log kernel (stone #28) — one algorithm in
    every home, for the same reason exp is one: a receipt
    digest hashes result bytes, and platform libm log does not
    promise the same last bits on every machine. Domain: x > 0
    (the verb faults before the kernel is reached with
    anything else; +inf and NaN pass through as themselves).
    x = m * 2^e with m in [sqrt(2)/2, sqrt(2)); log(m) is
    2 * atanh(s), s = (m - 1) / (m + 1), the series in s^2 with
    the exact coefficients above (|s| <= 0.1716, so the tail
    past s^33 is below 1e-26); the e * ln 2 part rides in the
    exp kernel's hi/lo parts, keeping the sum honest at the
    extremes. Subnormals are scaled up by 2^64 first — an
    exact scaling — and the 64 is taken back out of e."""
    if x != x:
        return x + x
    if x == math.inf:
        return math.inf
    if x == 1.0:
        return 0.0
    bits = struct.unpack("<Q", struct.pack("<d", x))[0]
    field = (bits >> 52) & 0x7FF
    if field == 0:
        x = x * _ml_pow2(64)
        bits = struct.unpack("<Q", struct.pack("<d", x))[0]
        field = (bits >> 52) & 0x7FF
        e = field - 1023 - 64
    else:
        e = field - 1023
    m = struct.unpack("<d", struct.pack(
        "<Q", (1023 << 52) | (bits & ((1 << 52) - 1))))[0]
    if m > _ML_SQRT2:
        m = m * 0.5
        e = e + 1
    s = (m - 1.0) / (m + 1.0)
    s2 = s * s
    p = _ML_LOG_C[0]
    for c in _ML_LOG_C[1:]:
        p = c + s2 * p
    logm = 2.0 * s * p
    return (e * _ML_LN2_HI + logm) + e * _ML_LN2_LO

def _builtin_tlog(args):
    if len(args) != 1:
        raise OlaError("tlog takes one tensor — tlog(t)")
    t = _need_tensor(args[0], "tlog")
    for v in t.data:
        if v != v or v <= 0.0:
            raise OlaError(
                f"TENSOR VALUE: tlog needs positive numbers, "
                f"got {fmt(v)} in {_shape_str(t.shape)} — the "
                f"log of zero or a negative has no real answer, "
                f"and Ola faults rather than return -inf or "
                f"NaN")
    _tensor_charge(t.shape)
    out = array("d", [_canon(_ml_log(v)) for v in t.data])
    _tensor_receipt(
        f"tensor tlog {_shape_str(t.shape)} -> "
        f"{_shape_str(t.shape)}", [(t.shape, out)])
    return _gop(Tensor(t.shape, out), "tlog", (t,))

def _builtin_cross_entropy(args):
    if len(args) != 2:
        raise OlaError("cross_entropy takes logits and targets "
                       "— cross_entropy(logits, targets)")
    z = _need_tensor(args[0], "cross_entropy")
    y = _need_tensor(args[1], "cross_entropy")
    if len(z.shape) != 2 or z.shape != y.shape:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: cross_entropy needs "
            f"logits and targets of the same 2-D shape "
            f"[batch, classes], got {_shape_str(z.shape)} "
            f"and {_shape_str(y.shape)}")
    batch, classes = z.shape
    if batch == 0 or classes == 0:
        raise OlaError(
            f"TENSOR VALUE: cross_entropy needs a non-empty "
            f"[batch, classes], got {_shape_str(z.shape)} — "
            f"there is no loss of nothing")
    _tensor_charge((1,))
    # the stable form: per row, lse = max + log(sum(exp(x -
    # max))), and the loss is the batch mean of
    # -sum_c target * (x - lse) — the log-softmax never
    # materializes, and no logit, however large, overflows
    total = 0.0
    zd, yd = z.data, y.data
    for i in range(batch):
        base = i * classes
        m = None
        nan = False
        for c in range(classes):
            v = zd[base + c]
            if v != v:
                nan = True
            elif m is None or v > m:
                m = v
        if nan:
            m = float("nan")
        s = 0.0
        for c in range(classes):
            s += _ml_exp(zd[base + c] - m)
        lse = m + _ml_log(s)
        for c in range(classes):
            total += yd[base + c] * (zd[base + c] - lse)
    out = array("d", [_canon(-total / batch)])
    _tensor_receipt(
        f"tensor cross_entropy {_shape_str(z.shape)} x "
        f"{_shape_str(y.shape)} -> [1]", [((1,), out)])
    return _gop(Tensor((1,), out), "cross_entropy", (z, y))

def _builtin_tmse(args):
    if len(args) != 2:
        raise OlaError("tmse takes a prediction and a target "
                       "— tmse(pred, target)")
    p = _need_tensor(args[0], "tmse")
    t = _need_tensor(args[1], "tmse")
    if p.shape != t.shape:
        raise OlaError(
            f"TENSOR SHAPE MISMATCH: tmse needs a prediction "
            f"and a target of the same shape, got "
            f"{_shape_str(p.shape)} and {_shape_str(t.shape)}")
    if p.size == 0:
        raise OlaError(
            f"TENSOR VALUE: tmse of an empty tensor "
            f"{_shape_str(p.shape)} — there is nothing to "
            f"average")
    _tensor_charge((1,))
    acc = 0.0
    for i in range(p.size):
        d = p.data[i] - t.data[i]
        acc += d * d
    out = array("d", [_canon(acc / p.size)])
    _tensor_receipt(
        f"tensor tmse {_shape_str(p.shape)} x "
        f"{_shape_str(t.shape)} -> [1]", [((1,), out)])
    return _gop(Tensor((1,), out), "tmse", (p, t))

# ---- the backward engine: raw helpers on bare data

def _raw_matmul(ad, ashape, bd, bshape):
    """matmul on bare data with the forward's exact loop order
    (i, k, j; canonicalized per add) — no receipt, no charge."""
    m, k = ashape
    n = bshape[1]
    out = array("d", [0.0]) * (m * n)
    for i in range(m):
        a_row = i * k
        o_row = i * n
        for kk in range(k):
            aik = ad[a_row + kk]
            b_row = kk * n
            for j in range(n):
                out[o_row + j] = _canon(
                    out[o_row + j] + aik * bd[b_row + j])
    return out

def _raw_transpose(data, shape):
    """transpose on bare data (axes reversed), the forward's
    walk — no receipt, no charge. Returns (shape, data)."""
    nd = len(shape)
    rshape = tuple(reversed(shape))
    if nd == 1:
        return rshape, array("d", data)
    if nd == 2:
        rows, cols = shape
        out = array("d", [0.0]) * (rows * cols)
        for i in range(rows):
            for j in range(cols):
                out[j * rows + i] = data[i * cols + j]
        return rshape, out
    strides = []
    acc = 1
    for d in reversed(shape):
        strides.append(acc)
        acc *= d
    strides.reverse()
    size = _tensor_size(shape)
    out = array("d", [0.0]) * size
    for flat in range(size):
        rem, coords = flat, []
        for ax in range(nd):
            coords.append(rem // strides[ax])
            rem %= strides[ax]
        dest = 0
        for ax in range(nd - 1, -1, -1):
            dest = dest * shape[ax] + coords[ax]
        out[dest] = data[flat]
    return rshape, out

def _bcast_apply(op, xd, xshape, yd, yshape):
    """An element-wise operation over a broadcast pair, on bare
    data — the forward broadcast walk's index math. Returns
    (shape, data)."""
    shape = _broadcast_shape(xshape, yshape, _TENSOR_VERBS[op])
    if xshape == shape and yshape == shape:
        out = array("d", [0.0]) * len(xd)
        for i in range(len(xd)):
            x, y = xd[i], yd[i]
            if op == "+":
                out[i] = _canon(x + y)
            elif op == "-":
                out[i] = _canon(x - y)
            elif op == "*":
                out[i] = _canon(x * y)
            else:
                out[i] = _fdiv(x, y)
        return shape, out
    xstr = _broadcast_strides(xshape, shape)
    ystr = _broadcast_strides(yshape, shape)
    rstr = []
    acc = 1
    for d in reversed(shape):
        rstr.append(acc)
        acc *= d
    rstr.reverse()
    out = array("d", [0.0]) * _tensor_size(shape)
    for flat in range(_tensor_size(shape)):
        rem, xo, yo = flat, 0, 0
        for i in range(len(shape)):
            coord, rem = divmod(rem, rstr[i])
            xo += coord * xstr[i]
            yo += coord * ystr[i]
        x, y = xd[xo], yd[yo]
        if op == "+":
            out[flat] = _canon(x + y)
        elif op == "-":
            out[flat] = _canon(x - y)
        elif op == "*":
            out[flat] = _canon(x * y)
        else:
            out[flat] = _fdiv(x, y)
    return shape, out

def _unbroadcast(gd, gshape, tshape):
    """Sum a gradient of the broadcast result's shape back down
    to an operand's shape: each result element contributes to
    exactly one operand element, visited in ascending flat
    order, canonicalized on each add."""
    if gshape == tshape:
        return array("d", gd)
    out = array("d", [0.0]) * _tensor_size(tshape)
    tstr = _broadcast_strides(tshape, gshape)
    rstr = []
    acc = 1
    for d in reversed(gshape):
        rstr.append(acc)
        acc *= d
    rstr.reverse()
    for flat in range(len(gd)):
        rem, off = flat, 0
        for i in range(len(gshape)):
            coord, rem = divmod(rem, rstr[i])
            off += coord * tstr[i]
        out[off] = _canon(out[off] + gd[flat])
    return out

def _opnd(v, shape):
    """An operand as (data, shape): a tensor as itself, a
    scalar as a full tensor of its value at the result's
    shape."""
    if isinstance(v, Tensor):
        return v.data, v.shape
    return array("d", [float(v)]) * _tensor_size(shape), shape

def _bw_binop(node, g):
    op = node.gop[0][5:]
    a, b = node.gop[1]
    out = []
    aT, bT = isinstance(a, Tensor), isinstance(b, Tensor)
    if op == "+":
        if aT:
            out.append((a, _unbroadcast(g, node.shape, a.shape)))
        if bT:
            out.append((b, _unbroadcast(g, node.shape, b.shape)))
    elif op == "-":
        if aT:
            out.append((a, _unbroadcast(g, node.shape, a.shape)))
        if bT:
            neg = array("d", [_canon(-x) for x in g])
            out.append((b, _unbroadcast(neg, node.shape,
                                        b.shape)))
    elif op == "*":
        if aT:
            bd, bs = _opnd(b, node.shape)
            _, full = _bcast_apply("*", g, node.shape, bd, bs)
            out.append((a, _unbroadcast(full, node.shape,
                                        a.shape)))
        if bT:
            ad, ashp = _opnd(a, node.shape)
            _, full = _bcast_apply("*", g, node.shape, ad, ashp)
            out.append((b, _unbroadcast(full, node.shape,
                                        b.shape)))
    else:  # "/"
        if aT:
            bd, bs = _opnd(b, node.shape)
            _, full = _bcast_apply("/", g, node.shape, bd, bs)
            out.append((a, _unbroadcast(full, node.shape,
                                        a.shape)))
        if bT:
            ad, ashp = _opnd(a, node.shape)
            bd, bs = b.data, b.shape
            _, num = _bcast_apply("*", g, node.shape, ad, ashp)
            _, den = _bcast_apply("*", bd, bs, bd, bs)
            _, quo = _bcast_apply("/", num, node.shape, den, bs)
            neg = array("d", [_canon(-x) for x in quo])
            out.append((b, _unbroadcast(neg, node.shape,
                                        b.shape)))
    return out

def _bw_neg(node, g):
    (t,) = node.gop[1]
    return [(t, array("d", [_canon(-x) for x in g]))]

def _bw_matmul(node, g):
    a, b = node.gop[1]
    _, bt = _raw_transpose(b.data, b.shape)
    _, at = _raw_transpose(a.data, a.shape)
    da = _raw_matmul(g, node.shape, bt, (b.shape[1], b.shape[0]))
    db = _raw_matmul(at, (a.shape[1], a.shape[0]), g, node.shape)
    return [(a, da), (b, db)]

def _bw_matvec(node, g):
    a, v = node.gop[1]
    m, n = a.shape
    da = array("d", [0.0]) * (m * n)
    for i in range(m):
        for j in range(n):
            da[i * n + j] = _canon(g[i] * v.data[j])
    dv = array("d", [0.0]) * n
    for j in range(n):
        acc = 0.0
        for i in range(m):
            acc += a.data[i * n + j] * g[i]
        dv[j] = _canon(acc)
    return [(a, da), (v, dv)]

def _bw_transpose(node, g):
    (t,) = node.gop[1]
    _, back = _raw_transpose(g, node.shape)
    return [(t, back)]

def _bw_reshape(node, g):
    (t,) = node.gop[1]
    return [(t, array("d", g))]

def _bw_tslice(node, g):
    (t,) = node.gop[1]
    ax, lo, hi = node.gop[2]
    out = array("d", [0.0]) * t.size
    inner = _tensor_size(t.shape[ax + 1:])
    pre = _tensor_size(t.shape[:ax])
    slab = inner * (hi - lo)
    for o in range(pre):
        dst = (o * t.shape[ax] + lo) * inner
        out[dst:dst + slab] = g[o * slab:(o + 1) * slab]
    return [(t, out)]

def _bw_tstack(node, g):
    a, b = node.gop[1]
    (ax,) = node.gop[2]
    inner = _tensor_size(a.shape[ax + 1:])
    pre = _tensor_size(a.shape[:ax])
    aslab = inner * a.shape[ax]
    bslab = inner * b.shape[ax]
    da = array("d", [0.0]) * a.size
    db = array("d", [0.0]) * b.size
    for o in range(pre):
        da[o * aslab:(o + 1) * aslab] = \
            g[o * (aslab + bslab):o * (aslab + bslab) + aslab]
        db[o * bslab:(o + 1) * bslab] = \
            g[o * (aslab + bslab) + aslab:(o + 1) * (aslab + bslab)]
    return [(a, da), (b, db)]

def _bw_relu(node, g):
    (t,) = node.gop[1]
    out = array("d", [0.0]) * t.size
    for i in range(t.size):
        # relu's derivative at exactly 0 is 0 — the forward's
        # own rule (x when x > 0, else +0) read as a subgradient
        out[i] = _canon(g[i] * (1.0 if t.data[i] > 0.0 else 0.0))
    return [(t, out)]

def _bw_sigmoid(node, g):
    (t,) = node.gop[1]
    y = node.data
    out = array("d", [0.0]) * len(y)
    for i in range(len(y)):
        out[i] = _canon(g[i] * _canon(y[i] * _canon(1.0 - y[i])))
    return [(t, out)]

def _bw_tanh(node, g):
    (t,) = node.gop[1]
    y = node.data
    out = array("d", [0.0]) * len(y)
    for i in range(len(y)):
        out[i] = _canon(g[i] * _canon(1.0 - _canon(y[i] * y[i])))
    return [(t, out)]

def _bw_softmax(node, g):
    (t,) = node.gop[1]
    (ax,) = node.gop[2]
    y = node.data
    shape = node.shape
    n = shape[ax]
    stride = _tensor_size(shape[ax + 1:])
    block = n * stride
    out = array("d", [0.0]) * len(y)
    for base in range(0, len(y), block):
        for off in range(stride):
            dot = 0.0
            for j in range(n):
                idx = base + off + j * stride
                dot += g[idx] * y[idx]
            for j in range(n):
                idx = base + off + j * stride
                out[idx] = _canon(y[idx] * (g[idx] - dot))
    return [(t, out)]

def _bw_tlog(node, g):
    (t,) = node.gop[1]
    out = array("d", [0.0]) * t.size
    for i in range(t.size):
        out[i] = _fdiv(g[i], t.data[i])
    return [(t, out)]

def _bw_cross_entropy(node, g):
    z, y = node.gop[1]
    batch, classes = z.shape
    scale = g[0]
    # d loss / d logits is (softmax(logits) - targets) / batch,
    # the fused form — the forward's stability is inherited,
    # since the probabilities come from _softmax_data itself
    probs = _softmax_data(z, len(z.shape) - 1)
    dl = array("d", [0.0]) * z.size
    for idx in range(z.size):
        v = _canon(probs[idx] - y.data[idx])
        v = _canon(v / batch)
        dl[idx] = _canon(v * scale)
    # d loss / d targets is -log_softmax(logits) / batch
    dy = array("d", [0.0]) * z.size
    zd = z.data
    for i in range(batch):
        base = i * classes
        m = None
        nan = False
        for c in range(classes):
            v = zd[base + c]
            if v != v:
                nan = True
            elif m is None or v > m:
                m = v
        if nan:
            m = float("nan")
        s = 0.0
        for c in range(classes):
            s += _ml_exp(zd[base + c] - m)
        lse = m + _ml_log(s)
        for c in range(classes):
            idx = base + c
            v = _canon(-(zd[idx] - lse) / batch)
            dy[idx] = _canon(v * scale)
    return [(z, dl), (y, dy)]

def _bw_tmse(node, g):
    p, t = node.gop[1]
    factor = _canon(_canon(2.0 * g[0]) / p.size)
    dp = array("d", [0.0]) * p.size
    dt = array("d", [0.0]) * p.size
    for i in range(p.size):
        dp[i] = _canon(factor * (p.data[i] - t.data[i]))
        dt[i] = _canon(factor * (t.data[i] - p.data[i]))
    return [(p, dp), (t, dt)]

_BACKWARD = {"binop+": _bw_binop, "binop-": _bw_binop,
             "binop*": _bw_binop, "binop/": _bw_binop,
             "neg": _bw_neg, "matmul": _bw_matmul,
             "matvec": _bw_matvec, "transpose": _bw_transpose,
             "reshape": _bw_reshape, "tslice": _bw_tslice,
             "tstack": _bw_tstack, "relu": _bw_relu,
             "sigmoid": _bw_sigmoid, "tanh": _bw_tanh,
             "softmax": _bw_softmax, "tlog": _bw_tlog,
             "cross_entropy": _bw_cross_entropy, "tmse": _bw_tmse}

_GRADIENT_OPS = ("the element-wise operations, matmul, matvec, "
                 "transpose, reshape, tslice, tstack, relu, "
                 "sigmoid, tanh, softmax, tlog, cross_entropy "
                 "and tmse")

def _builtin_gradients(args):
    if len(args) != 2:
        raise OlaError("gradients takes a loss and a list of "
                       "tensors — gradients(loss, [w, b])")
    loss = _need_tensor(args[0], "gradients")
    if loss.size != 1:
        raise OlaError(
            f"GRADIENT: gradients needs a one-element tensor "
            f"as its loss, got {_shape_str(loss.shape)} "
            f"({loss.size} elements) — build the loss with "
            f"cross_entropy or tmse, or reduce the output to "
            f"one element first")
    leaves = args[1]
    if not isinstance(leaves, list) or \
            any(not isinstance(x, Tensor) for x in leaves):
        raise OlaError("gradients needs a list of tensors to "
                       "differentiate against — "
                       "gradients(loss, [w, b])")
    # the graph walk: post-order over the values' own nodes
    # (inputs before the node that consumed them), then the
    # rules run in reverse, so a node's gradient is complete
    # before it is distributed. The walk order is part of the
    # contract — accumulation is floating-point addition, and
    # both homes walk in exactly this order.
    order = []
    seen = set()
    stack = [(loss, False)]
    while stack:
        t, done = stack.pop()
        if done:
            order.append(t)
            continue
        if id(t) in seen:
            continue
        seen.add(id(t))
        stack.append((t, True))
        if t.gop is not None:
            for inp in t.gop[1]:
                if isinstance(inp, Tensor):
                    stack.append((inp, False))
    grads = {id(loss): array("d", [1.0])}
    for node in reversed(order):
        g = grads.get(id(node))
        if g is None or node.gop is None:
            continue
        op = node.gop[0]
        if op.startswith("barrier:"):
            raise OlaError(
                f"GRADIENT REFUSED: the loss depends on "
                f"{op[8:]}, which has no backward rule — the "
                f"gradient does not flow through it (the rules "
                f"cover {_GRADIENT_OPS})")
        rule = _BACKWARD.get(op)
        if rule is None:
            raise OlaError(
                f"GRADIENT REFUSED: no backward rule for "
                f"{op} — the rules cover {_GRADIENT_OPS}")
        for inp, gd in rule(node, g):
            if id(inp) in grads:
                acc = grads[id(inp)]
                for i in range(len(acc)):
                    acc[i] = _canon(acc[i] + gd[i])
            else:
                grads[id(inp)] = gd
    out = []
    for n, leaf in enumerate(leaves):
        gd = grads.get(id(leaf))
        if gd is None:
            raise OlaError(
                f"GRADIENT: the loss does not depend on "
                f"argument {n + 1} ({_shape_str(leaf.shape)}) "
                f"— no recorded operation connects it to the "
                f"loss")
        _tensor_charge(leaf.shape)
        _tensor_receipt(
            f"tensor grad {_shape_str(leaf.shape)} from loss "
            f"{_shape_str(loss.shape)}", [(leaf.shape, gd)])
        out.append(Tensor(leaf.shape, gd))
    return out

def _checked_step_args(args, who):
    """The shared contract of the step verbs: two lists of
    tensors, pairwise the same shapes, and a numeric rate."""
    if len(args) != (3 if who == "sgd_step" else 4):
        raise OlaError(
            f"{who} takes params, grads, "
            + ("a learning rate" if who == "sgd_step"
               else "state and a learning rate")
            + f" — {who}(params, grads, "
            + ("0.1)" if who == "sgd_step"
               else "state, 0.001)"))
    params, grads, lr = args[0], args[1], args[-1]
    if not isinstance(params, list) or not isinstance(grads, list) \
            or len(params) != len(grads) \
            or any(not isinstance(p, Tensor) for p in params) \
            or any(not isinstance(g, Tensor) for g in grads):
        raise OlaError(
            f"{who} needs two lists of tensors of the same "
            f"length — the parameters and their gradients")
    for i, (p, g) in enumerate(zip(params, grads)):
        if p.shape != g.shape:
            raise OlaError(
                f"GRADIENT SHAPE MISMATCH: {who} parameter "
                f"{i + 1} is {_shape_str(p.shape)} but its "
                f"gradient is {_shape_str(g.shape)} — a step "
                f"needs the pair to agree")
    if not _is_number(lr):
        raise OlaError(f"{who} needs a numeric learning rate, "
                       f"got {fmt(lr)}")
    return params, grads, float(lr)

def _builtin_sgd_step(args):
    params, grads, lr = _checked_step_args(args, "sgd_step")
    out = []
    for p, g in zip(params, grads):
        _tensor_charge(p.shape)
        data = array("d", [_canon(p.data[j] - lr * g.data[j])
                           for j in range(p.size)])
        _tensor_receipt(
            f"tensor sgd {_shape_str(p.shape)} lr {fmt(lr)} "
            f"-> {_shape_str(p.shape)}", [(p.shape, data)])
        out.append(Tensor(p.shape, data))
    return out

_ADAM_B1 = 0.9
_ADAM_B2 = 0.999
_ADAM_EPS = 1e-8

def _builtin_adam_state(args):
    if len(args) != 1 or not isinstance(args[0], list) \
            or any(not isinstance(p, Tensor) for p in args[0]):
        raise OlaError("adam_state takes a list of parameter "
                       "tensors — adam_state(params)")
    # the state is ordinary tensors in an ordinary record —
    # the first and second moments, born as the zeros they
    # are (each seals its own zeros receipt, like any zeros)
    ms, vs = [], []
    for p in args[0]:
        ms.append(_tensor_filled([list(p.shape)], "zeros", 0.0))
        vs.append(_tensor_filled([list(p.shape)], "zeros", 0.0))
    return {"m": ms, "v": vs, "t": 0}

def _checked_adam_state(state, params):
    def bad(why):
        raise OlaError(
            f"adam_step's state is not an adam_state record — "
            f"{why}; build it with adam_state(params) and "
            f"carry the record adam_step returns")
    if not isinstance(state, dict):
        bad(f"got {_type_name(state)}")
    ms, vs, t = state.get("m"), state.get("v"), state.get("t")
    if not isinstance(ms, list) or not isinstance(vs, list) \
            or len(ms) != len(params) or len(vs) != len(params) \
            or any(not isinstance(x, Tensor) for x in ms) \
            or any(not isinstance(x, Tensor) for x in vs):
        bad("its m and v must be lists of tensors, one per "
            "parameter")
    for i, p in enumerate(params):
        if ms[i].shape != p.shape or vs[i].shape != p.shape:
            bad(f"state tensor {i + 1} does not match parameter "
                f"{i + 1}'s shape {_shape_str(p.shape)}")
    if not _is_number(t) or not float(t).is_integer() or t < 0:
        bad("its t must be a whole step count, 0 or more")
    return ms, vs, int(t)

def _builtin_adam_step(args):
    params, grads, lr = _checked_step_args(args, "adam_step")
    ms, vs, t0 = _checked_adam_state(args[2], params)
    t = t0 + 1
    # the bias corrections: beta^t by repeated multiplication —
    # the same products in the same order in every home, so
    # the correction is the same double everywhere
    p1 = 1.0
    for _ in range(t):
        p1 *= _ADAM_B1
    p2 = 1.0
    for _ in range(t):
        p2 *= _ADAM_B2
    corr1 = 1.0 - p1
    corr2 = 1.0 - p2
    new_params, new_ms, new_vs = [], [], []
    for i, (p, g) in enumerate(zip(params, grads)):
        _tensor_charge(p.shape)
        m_old, v_old = ms[i].data, vs[i].data
        m_new = array("d", [0.0]) * p.size
        v_new = array("d", [0.0]) * p.size
        data = array("d", [0.0]) * p.size
        for j in range(p.size):
            mn = _canon(_ADAM_B1 * m_old[j]
                        + (1.0 - _ADAM_B1) * g.data[j])
            vn = _canon(_ADAM_B2 * v_old[j]
                        + (1.0 - _ADAM_B2)
                        * (g.data[j] * g.data[j]))
            m_new[j] = mn
            v_new[j] = vn
            mhat = mn / corr1
            vhat = vn / corr2
            # sqrt is the one transcendental the standards pin
            # exactly — IEEE 754 requires it correctly rounded,
            # so every platform's sqrt is the same double and
            # no portable kernel is needed for it
            step = mhat / (math.sqrt(vhat) + _ADAM_EPS)
            data[j] = _canon(p.data[j] - lr * step)
        _tensor_receipt(
            f"tensor adam {_shape_str(p.shape)} step {t} "
            f"lr {fmt(lr)} -> {_shape_str(p.shape)}",
            [(p.shape, data)])
        new_params.append(Tensor(p.shape, data))
        new_ms.append(Tensor(p.shape, m_new))
        new_vs.append(Tensor(p.shape, v_new))
    return {"params": new_params,
            "state": {"m": new_ms, "v": new_vs, "t": t}}

def _npy_bytes(t):
    """The .npy v1.0 form of a tensor: NumPy's own container —
    magic, version, a padded header dict, then the packed
    little-endian doubles. np.save writes exactly these bytes
    and np.load reads them, so this is a byte-for-byte handoff
    between Ola and NumPy, not a lookalike."""
    if len(t.shape) == 1:
        shape_txt = f"({t.shape[0]},)"
    else:
        shape_txt = "(" + ", ".join(str(d) for d in t.shape) + ")"
    header = ("{'descr': '<f8', 'fortran_order': False, "
              f"'shape': {shape_txt}, }}")
    pad = (64 - (10 + len(header) + 1) % 64) % 64
    header = header + " " * pad + "\n"
    return (b"\x93NUMPY\x01\x00"
            + struct.pack("<H", len(header))
            + header.encode("latin1") + t.data.tobytes())

def _npy_parse(raw, path):
    def bad(why):
        raise OlaError(
            f"TENSOR FILE: '{path}' is not a tensor file "
            f"tload can read — {why}")
    if len(raw) < 10 or raw[:6] != b"\x93NUMPY":
        bad("bad magic (not a .npy file)")
    if raw[6] != 1 or raw[7] != 0:
        bad(f"unsupported .npy version {raw[6]}.{raw[7]} "
            f"(tload reads version 1.0)")
    hlen = struct.unpack("<H", raw[8:10])[0]
    if len(raw) < 10 + hlen:
        bad("the header is truncated")
    try:
        header = ast.literal_eval(
            raw[10:10 + hlen].decode("latin1").strip())
    except Exception:
        bad("the header is not a readable dict")
    if not isinstance(header, dict):
        bad("the header is not a readable dict")
    if header.get("descr") != "<f8":
        bad(f"descr is {header.get('descr')!r} — tload reads "
            f"only '<f8' (little-endian float64)")
    if header.get("fortran_order"):
        bad("fortran_order is True — tload reads only "
            "C-order (row-major) data")
    shape = header.get("shape")
    if (not isinstance(shape, tuple) or not shape
            or any(not isinstance(d, int) or isinstance(d, bool)
                   or d < 0 for d in shape)
            or len(shape) > TENSOR_MAX_DIMS):
        bad(f"shape {shape!r} is not a shape tload can hold")
    need = _tensor_size(shape) * 8
    payload = raw[10 + hlen:]
    if len(payload) < need:
        bad(f"the data is truncated ({len(payload)} of "
            f"{need} bytes)")
    data = array("d")
    data.frombytes(payload[:need])
    return tuple(shape), data

def _builtin_tsave(args):
    if len(args) != 2:
        raise OlaError("tsave takes a tensor and a path — "
                       "tsave(t, \"data.npy\")")
    t = _need_tensor(args[0], "tsave")
    if not isinstance(args[1], str):
        raise OlaError(f"tsave needs a file path as text, "
                       f"got {fmt(args[1])}")
    _need("files", "tsave")
    payload = _npy_bytes(t)
    if _checking():
        # a save is a write: inert while checking, as
        # write_file is — the count is the answer
        return len(payload)
    _spend("files", 1)
    detail = (f"tsave {args[1]} ({_shape_str(t.shape)}, "
              f"{len(payload)} bytes)")
    encoded = base64.b64encode(payload).decode()
    e = _replay_take("tsave")
    if e is not None:
        # testified, not repeated: the world is not touched twice
        _replay_expect(e, detail)
        recorded = _replay_data(e, "tensor file bytes")
        if recorded != encoded:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"program now saves different bytes to "
                f"{args[1]} than it recorded")
        receipt("power", e["detail"], encoded)
        return len(payload)
    # capsule mode: refused by name, like write_file
    # (REPAIR-INVENTORY-003, coverage path 7)
    _capsule_refuse_write(args[1])
    try:
        with open(args[1], "wb") as f:
            f.write(payload)
    except OSError as ex:
        raise OlaError(f"cannot write '{args[1]}': "
                       f"{ex.strerror or ex}")
    receipt("power", detail, encoded)
    return len(payload)

def _builtin_tload(args):
    if len(args) != 1:
        raise OlaError("tload takes one path — "
                       "tload(\"data.npy\")")
    if not isinstance(args[0], str):
        raise OlaError(f"tload needs a file path as text, "
                       f"got {fmt(args[0])}")
    _need("files", "tload")
    _spend("files", 1)
    e = _replay_take("tload")
    if e is not None:
        encoded = _replay_data(e, "tensor file bytes")
        raw = base64.b64decode(encoded)
        shape, data = _npy_parse(raw, args[0])
        detail = (f"tload {args[0]} -> {_shape_str(shape)} "
                  f"{_tensor_tag([(shape, data)])}")
        _replay_expect(e, detail)
        _tensor_charge(shape)
        receipt("power", e["detail"], encoded)
        return Tensor(shape, data)
    try:
        with open(args[0], "rb") as f:
            raw = f.read()
    except OSError as ex:
        raise OlaError(f"cannot read '{args[0]}': "
                       f"{ex.strerror or ex}")
    shape, data = _npy_parse(raw, args[0])
    _tensor_charge(shape)
    detail = (f"tload {args[0]} -> {_shape_str(shape)} "
              f"{_tensor_tag([(shape, data)])}")
    receipt("power", detail, base64.b64encode(raw).decode())
    return Tensor(shape, data)

def _tensor_row(t, idx):
    """a[i]: a number for 1-D, a sub-tensor copy otherwise.
    The copy charges the tensor budget (it allocates) but seals
    no receipt — indexing is a read, as list indexing is."""
    if not _is_number(idx) or not float(idx).is_integer():
        raise OlaError(f"cannot read index {fmt(idx)} here")
    i = int(idx)
    if i < 0:
        i += t.shape[0]
    if i < 0 or i >= t.shape[0]:
        raise OlaError(f"cannot read index {fmt(idx)} here")
    if len(t.shape) == 1:
        return t.data[i]
    sub = t.shape[1:]
    step = _tensor_size(sub)
    _tensor_charge(sub)
    return Tensor(sub, array("d", t.data[i * step:(i + 1) * step]))

def _tensor_set_row(t, idx, value):
    """a[i] = v: a number into 1-D; a matching tensor, nested
    list, or scalar fill into a sub-tensor row."""
    if not _is_number(idx) or not float(idx).is_integer():
        raise OlaError(f"cannot write index {fmt(idx)} here")
    i = int(idx)
    if i < 0:
        i += t.shape[0]
    if i < 0 or i >= t.shape[0]:
        raise OlaError(f"cannot write index {fmt(idx)} here")
    if len(t.shape) == 1:
        if not _is_number(value):
            raise OlaError(f"a tensor element must be a number, "
                           f"got {fmt(value)}")
        t.data[i] = _canon(float(value))
        t.gop = None     # a hand write retires the graph (stone #28)
        return
    sub = t.shape[1:]
    step = _tensor_size(sub)
    base = i * step
    value = _force(value)
    if isinstance(value, LazySeq):
        value = value.materialize()
    if _is_number(value):
        for j in range(step):
            t.data[base + j] = _canon(float(value))
        t.gop = None     # a hand write retires the graph (stone #28)
        return
    if isinstance(value, Tensor):
        if value.shape != sub:
            raise OlaError(
                f"TENSOR SHAPE MISMATCH: cannot write "
                f"{_shape_str(value.shape)} into a row of "
                f"{_shape_str(t.shape)} — the row shape is "
                f"{_shape_str(sub)}")
        flat = value.data
    elif isinstance(value, list):
        vshape, flat = _tensor_from_nested(value)
        if vshape != sub:
            raise OlaError(
                f"TENSOR SHAPE MISMATCH: cannot write "
                f"{_shape_str(vshape)} into a row of "
                f"{_shape_str(t.shape)} — the row shape is "
                f"{_shape_str(sub)}")
    else:
        raise OlaError(f"cannot write {fmt(value)} into a "
                       f"tensor row of shape {_shape_str(sub)}")
    t.gop = None         # a hand write retires the graph (stone #28)
    for j in range(step):
        t.data[base + j] = flat[j]

# ---------------------------------------------------------------- builtins
def _need(cap, fname):
    if cap not in RUNTIME["grants"]:
        raise OlaError(f"CAPABILITY DENIED: {fname}() needs 'grant {cap}' "
                       f"at the top of the program")

def _builtin_len(args):
    # len(tensor) is its first dimension (Tensor.__len__)
    return len(args[0])

def _builtin_push(args):
    if isinstance(args[0], Tensor):
        raise OlaError(
            f"push cannot grow a tensor "
            f"{_shape_str(args[0].shape)} — a tensor's shape "
            f"is part of its value; reshape it or build a new "
            f"one")
    args[0].append(args[1])
    return args[0]

def _builtin_keys(args):
    if isinstance(args[0], Tensor):
        raise OlaError(
            f"keys needs a record, got tensor "
            f"{_shape_str(args[0].shape)} — tshape() names a "
            f"tensor's dimensions")
    return list(args[0].keys())

def _builtin_range(args):
    # TOKEN-DESIGN-PASS-002 F2: range(stop), range(start, stop),
    # range(start, stop, step) — Python's range semantics.
    # 2.9.9's one-argument body silently dropped extra
    # arguments (range(1, 4) returned [0]); a wrong count now
    # faults by name, as do a zero step and a non-number.
    if len(args) == 1:
        start, stop, step = 0, args[0], 1
    elif len(args) == 2:
        start, stop, step = args[0], args[1], 1
    elif len(args) == 3:
        start, stop, step = args[0], args[1], args[2]
    else:
        raise OlaError(
            f"range takes 1 to 3 arguments — (stop), "
            f"(start, stop) or (start, stop, step) — "
            f"got {len(args)}")
    for v in (start, stop, step):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise OlaError(f"range needs whole numbers, "
                           f"got {_type_name(v)}")
    start, stop, step = int(start), int(stop), int(step)
    if step == 0:
        raise OlaError("range's step cannot be 0")
    return list(range(start, stop, step))

def _builtin_get(args):
    # TOKEN-DESIGN-PASS-002 F1: get(record, key, default) —
    # the record's value at the key when the key is present
    # (a key holding nothing returns nothing, not the
    # default), else the default.
    if len(args) != 3:
        raise OlaError(f"get takes 3 arguments (record, key, "
                       f"default), got {len(args)}")
    m, k, d = args
    if not isinstance(m, dict):
        raise OlaError(f"get needs a record, "
                       f"got {_type_name(m)}")
    try:
        return m[k] if k in m else d
    except TypeError:
        raise OlaError(f"get: {fmt(k)} cannot be a record key")

def _builtin_fill(args):
    # TOKEN-DESIGN-PASS-002 F4: fill(n, v) — a list of n
    # elements, each the value v (one value in every slot,
    # as pushing the same value n times would leave it).
    if len(args) != 2:
        raise OlaError(f"fill takes 2 arguments (count, "
                       f"value), got {len(args)}")
    n = args[0]
    if isinstance(n, bool) or not isinstance(n, (int, float)) \
            or int(n) != n or n < 0:
        raise OlaError(f"fill needs a whole count of 0 or "
                       f"more, got {fmt(n)}")
    return [args[1] for _ in range(int(n))]

def _builtin_sum(args):
    # TOKEN-DESIGN-PASS-002 F7: sum(xs) — the total of a list
    # of numbers; integers total to an integer; the empty
    # list totals 0.
    if len(args) != 1:
        raise OlaError(f"sum takes 1 argument (a list of "
                       f"numbers), got {len(args)}")
    xs = args[0]
    if isinstance(xs, LazySeq):
        xs = xs.materialize()
    if not isinstance(xs, list):
        raise OlaError(f"sum needs a list of numbers, "
                       f"got {_type_name(xs)}")
    total = 0
    for i, el in enumerate(xs):
        if not _is_number(el):
            raise OlaError(f"sum needs numbers — element {i} "
                           f"is {_type_name(el)}")
        total += el
    return total

def _builtin_sha256(args):
    # G4 (adoption worklist, BUILDABLE item 6): a general content
    # hash for programs. Pure — no grant, no receipt, like upper.
    if not isinstance(args[0], str):
        raise OlaError("sha256 needs text to hash")
    return hashlib.sha256(args[0].encode("utf-8")).hexdigest()


def _builtin_ord(args):
    # G10: character-code pair, with chr below.
    if not isinstance(args[0], str) or len(args[0]) != 1:
        raise OlaError("ord needs exactly one character of text")
    return ord(args[0])


def _builtin_chr(args):
    if not _is_number(args[0]) or not float(args[0]).is_integer() \
            or args[0] < 0 or args[0] > 0x10FFFF:
        raise OlaError("chr needs a whole character code, 0 to 1114111")
    return chr(int(args[0]))


def _builtin_list_dir(args):
    # G5: directory listing under grant files, receipted and
    # replayable exactly like read_file — names only, sorted.
    _need("files", "list_dir")
    _spend("files", 1)
    e = _replay_take("list_dir")
    if e is not None:
        data = _replay_data(e, "directory listing")
        names = json.loads(data)
        _replay_expect(e, f"list_dir {args[0]} ({len(names)} entries)")
        receipt("power", e["detail"], data)
        return names
    try:
        names = sorted(os.listdir(args[0]))
    except OSError as ex:
        raise OlaError(f"cannot list '{args[0]}': {ex.strerror or ex}")
    data = json.dumps(names, separators=(",", ":"))
    receipt("power", f"list_dir {args[0]} ({len(names)} entries)", data)
    return names


def _builtin_program_args(args):
    # G8: the arguments handed to the program after its own path
    # on the runner's command line (eri3.py prog.ola -- a b, or
    # the tokens after the program name). Pure read of the run's
    # own invocation — no grant, no receipt.
    return list(RUNTIME.get("program_args") or [])


def _builtin_program_name(args):
    # G8: the program's own path as invoked.
    return str(RUNTIME.get("program_name") or "")


def _builtin_upper(args):
    return str(args[0]).upper()

def _builtin_lower(args):
    return str(args[0]).lower()

def _builtin_split(args):
    return str(args[0]).split(str(args[1]))

def _builtin_join(args):
    if isinstance(args[0], Tensor):
        raise OlaError(
            f"join needs a list, got tensor "
            f"{_shape_str(args[0].shape)} — tlist() turns a "
            f"tensor back into lists")
    return str(args[1]).join(fmt(x) for x in args[0])

def _identity():
    if "identity" not in RUNTIME:
        RUNTIME["identity"] = eriid.load_identity()
    return RUNTIME["identity"]

_VERIFY_CACHE = {}
_VERIFY_DISK = None
_VERIFY_DISK_PATH = None
_VERIFY_DISK_DIRTY = 0

def _verify_disk_path():
    """Where this judge keeps its verification memory: the
    OLA_VERIFY_CACHE path, or ~/.eri-verify-cache.json.
    'off' (or empty) disables the disk layer entirely."""
    v = os.environ.get("OLA_VERIFY_CACHE")
    if v is not None:
        return None if v.strip().lower() in ("", "off", "none") \
            else v
    return os.path.join(os.path.expanduser("~"),
                        ".eri-verify-cache.json")

def _verify_disk_load():
    global _VERIFY_DISK, _VERIFY_DISK_PATH
    if _VERIFY_DISK is not None:
        return _VERIFY_DISK
    _VERIFY_DISK = {}
    _VERIFY_DISK_PATH = _verify_disk_path()
    if _VERIFY_DISK_PATH:
        try:
            with open(_VERIFY_DISK_PATH) as f:
                data = json.load(f)
            if isinstance(data, dict):
                _VERIFY_DISK = {k: bool(v)
                                for k, v in data.items()}
        except Exception:
            _VERIFY_DISK = {}
    return _VERIFY_DISK

def _verify_disk_flush():
    global _VERIFY_DISK_DIRTY
    _VERIFY_DISK_DIRTY = 0
    if not _VERIFY_DISK_PATH or not _VERIFY_DISK:
        return
    try:
        tmp = _VERIFY_DISK_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_VERIFY_DISK, f)
        os.replace(tmp, _VERIFY_DISK_PATH)
    except Exception:
        pass

def _verify_disk_store(dkey, verdict):
    global _VERIFY_DISK_DIRTY
    disk = _verify_disk_load()
    if _VERIFY_DISK_PATH is None or len(disk) >= 262144:
        return
    disk[dkey] = verdict
    _VERIFY_DISK_DIRTY += 1
    if _VERIFY_DISK_DIRTY >= 128:
        _verify_disk_flush()

import atexit as _atexit
_atexit.register(_verify_disk_flush)

def _checkvalid_cached(sig, msg, pk):
    """Signature verification is a pure function of the bytes:
    the same (signature, message, key) triple has the same
    verdict forever. Long-lived processes (a resident deriving
    its world every cycle, a road re-receiving the same records)
    re-ask the same questions constantly, so the runtime
    remembers verdicts. The mathematics is never skipped for a
    triple it has not seen — only repeated for none.

    §24 adds the judge-local disk layer: verdicts persist
    across processes on the judge's own machine, keyed by the
    sha256 of the full triple — a tampered record is a
    DIFFERENT triple and is verified fresh, so the cache can
    never upgrade a record, only remember a judgement already
    made about these exact bytes. The cache is judge-local
    state, never testimony: it never leaves the machine, and
    deleting it costs time, never correctness."""
    key = (sig, msg, pk)
    hit = _VERIFY_CACHE.get(key)
    if hit is None:
        dkey = hashlib.sha256(
            sig + b"\x00" + msg + b"\x00" + pk).hexdigest()
        dhit = _verify_disk_load().get(dkey)
        if dhit is not None:
            hit = dhit
        else:
            hit = eriid.checkvalid(sig, msg, pk)
            _verify_disk_store(dkey, hit)
        _VERIFY_CACHE[key] = hit
    return hit

def _builtin_my_key(args):
    _, pk = _identity()
    return pk.hex()

def _builtin_fingerprint(args):
    try:
        pk = bytes.fromhex(args[0])
    except (ValueError, TypeError):
        raise OlaError("fingerprint expects a public key (hex)")
    return eriid.fingerprint(pk)

def _builtin_sign(args):
    _need("identity", "sign")
    sk, pk = _identity()
    sig = eriid.sign(str(args[0]).encode(), sk, pk)
    receipt("power", f"sign ({len(str(args[0]))} chars) by "
                     f"{eriid.fingerprint(pk)}")
    return sig.hex()

def _builtin_verify_claim(args):
    # verification is free — anyone may check anyone's word
    text, sig_hex, pk_hex = args
    try:
        sig = bytes.fromhex(sig_hex)
        pk = bytes.fromhex(pk_hex)
    except (ValueError, TypeError):
        return False
    return eriid.checkvalid(sig, str(text).encode(), pk)

def _commons_dir():
    d = os.environ.get(
        "OLA_COMMONS",
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "commons"))
    os.makedirs(d, exist_ok=True)
    return d

def _checking():
    return RUNTIME.get("mode") == "check"

def _builtin_claim(args):
    _need("identity", "claim")
    sk, pk = _identity()
    text = str(args[0])
    fp = eriid.fingerprint(pk)
    detail = f"claim published by {fp}: {text[:48]}"
    name = hashlib.sha256(pk + text.encode()).hexdigest()[:24]
    if _checking():
        # a check must never publish — inert, but shaped like the real thing
        return {"text": text, "by": fp, "id": name}
    e = _replay_take("claim")
    if e is not None:
        _replay_expect(e, detail)
        receipt("power", detail)
    else:
        sig = eriid.sign(text.encode(), sk, pk)
        with open(os.path.join(_commons_dir(), name + ".json"),
                  "w") as f:
            json.dump({"text": text, "pubkey": pk.hex(),
                       "sig": sig.hex()}, f, indent=1)
        receipt("power", detail)
    return {"text": text, "by": fp, "id": name}

def _builtin_read_claims(args):
    # the commons answers only with claims that still verify —
    # a rewritten claim simply has no voice here
    out = []
    d = _commons_dir()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name)) as f:
                c = json.load(f)
            if "text" not in c:
                continue
            pk = bytes.fromhex(c["pubkey"])
            sig = bytes.fromhex(c["sig"])
        except Exception:
            continue
        if _checkvalid_cached(sig, c["text"].encode(), pk):
            out.append({"text": c["text"],
                        "by": eriid.fingerprint(pk),
                        "id": name[:-5]})
    return out


def _standing_claims():
    """Verified claims in the commons, keyed by id."""
    out = {}
    d = _commons_dir()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name)) as f:
                c = json.load(f)
            if "text" not in c:
                continue
            pk = bytes.fromhex(c["pubkey"])
            sig = bytes.fromhex(c["sig"])
        except Exception:
            continue
        if _checkvalid_cached(sig, c["text"].encode(), pk):
            out[name[:-5]] = c
    return out

def _verdict_payload(kind, about, note):
    return f"ola-verdict-v1|{kind}|{about}|{note}"

def _publish_verdict(kind, args):
    _need("identity", kind)
    about = str(args[0])
    note = str(args[1]) if len(args) > 1 else ""
    if not _checking() and about not in _standing_things():
        raise OlaError(f"cannot {kind} claim {about}: "
                       "no standing claim or listing with that id")
    sk, pk = _identity()
    fp = eriid.fingerprint(pk)
    if _checking():
        return {"kind": kind, "about": about, "note": note, "by": fp}
    detail = f"{kind} claim {about} by {fp}"
    e = _replay_take(kind)
    if e is not None:
        _replay_expect(e, detail)
        receipt("power", detail)
    else:
        payload = _verdict_payload(kind, about, note)
        sig = eriid.sign(payload.encode(), sk, pk)
        name = hashlib.sha256(pk + payload.encode()).hexdigest()[:24]
        with open(os.path.join(_commons_dir(), name + ".json"),
                  "w") as f:
            json.dump({"kind": kind, "about": about, "note": note,
                       "pubkey": pk.hex(), "sig": sig.hex()}, f,
                      indent=1)
        receipt("power", detail)
    return {"kind": kind, "about": about, "note": note, "by": fp}

def _builtin_endorse(args):
    return _publish_verdict("endorse", args)

def _builtin_dispute(args):
    return _publish_verdict("dispute", args)

def _verified_verdicts(about):
    out = []
    d = _commons_dir()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name)) as f:
                v = json.load(f)
            if v.get("about") != about or \
                    v.get("kind") not in ("endorse", "dispute"):
                continue
            pk = bytes.fromhex(v["pubkey"])
            sig = bytes.fromhex(v["sig"])
        except Exception:
            continue
        payload = _verdict_payload(v["kind"], about,
                                   v.get("note", ""))
        if _checkvalid_cached(sig, payload.encode(), pk):
            out.append({"kind": v["kind"], "about": about,
                        "note": v.get("note", ""),
                        "by": eriid.fingerprint(pk),
                        "pubkey": v["pubkey"]})
    return out

def _builtin_read_verdicts(args):
    # free, like verification: anyone may inspect the trust web
    return [{k: v[k] for k in ("kind", "about", "note", "by")}
            for v in _verified_verdicts(str(args[0]))]

def _standing_counts(about, author):
    """Distinct verified voices for and against a signed
    statement, the author excluded: self-endorsement counts for
    nothing, one key speaking twice counts once, and a tampered
    verdict never arrives here at all."""
    endorsers, disputers = set(), set()
    for v in _verified_verdicts(about):
        if v["pubkey"] == author:
            continue
        (endorsers if v["kind"] == "endorse"
         else disputers).add(v["pubkey"])
    return len(endorsers), len(disputers)

def _builtin_trust(args):
    # Trust accumulates from OTHER verified voices: the author's
    # own endorsement counts for nothing, and one key endorsing
    # twice still counts once. Forged verdicts never arrive here.
    # Since Discovery (v1.5) a verdict may also attach to a
    # listing — testimony about testimony, either kind.
    about = str(args[0])
    if _checking():
        return {"about": about, "endorsements": 0,
                "disputes": 0, "standing": 0}
    things = _standing_things()
    if about not in things:
        raise OlaError(f"no standing claim or listing with id "
                       f"{about}")
    endorsements, disputes = _standing_counts(about, things[about])
    return {"about": about,
            "endorsements": endorsements,
            "disputes": disputes,
            "standing": endorsements - disputes}

# ---------------------------------------------------------- discovery
# The directory of programs (v1.5). On the old internet a
# directory is a registry somebody owns: you ask a platform who
# exists, and the platform can lie, delist, or charge for the
# answer. Here a listing is testimony, not registration — a
# signed record in the same commons as claims, carried by the
# same road, verified by the same mathematics. A listing's owner
# is definitionally its signer (a record naming someone else as
# owner does not verify, so nobody can list anybody else), and
# an identity's current listing is DERIVED from its verified
# records: the highest-sequence one wins, and a withdrawn one
# leaves the identity unlisted. Discovery answers only from
# verified, current listings, each carrying its trust standing —
# the same distinct-voices count Trust applies to claims, the
# lister's own voice excluded.

def _listing_payload(rec):
    return (f"ola-listing-v1|{rec['owner']}|{rec['name']}|"
            f"{','.join(rec['offers'])}|{rec['desc']}|"
            f"{rec['endpoint']}|{rec['seq']}|"
            f"{1 if rec['withdrawn'] else 0}").encode()

def _verify_listing_record(rec):
    """A listing stands only if it is well-formed AND its owner
    is its signer AND its signature verifies AND its id is the
    hash of its own payload — so no field (name, endpoint, tags)
    can be quietly rewritten after signing, and a listing signed
    by A naming B as owner is not B's listing: it is nothing."""
    try:
        if rec.get("kind") != "listing":
            return False
        pk = bytes.fromhex(rec["pubkey"])
        sig = bytes.fromhex(rec["sig"])
        if len(pk) != 32 or rec["owner"] != rec["pubkey"]:
            return False
        if not isinstance(rec["seq"], int) or \
                isinstance(rec["seq"], bool) or rec["seq"] < 0:
            return False
        if not all(isinstance(rec[k], str)
                   for k in ("name", "desc", "endpoint")):
            return False
        if not isinstance(rec["offers"], list) or \
                not all(isinstance(t, str) for t in rec["offers"]):
            return False
        if not isinstance(rec["withdrawn"], bool):
            return False
        expect = hashlib.sha256(
            _listing_payload(rec)).hexdigest()[:24]
        return rec.get("id") == expect and _checkvalid_cached(
            sig, _listing_payload(rec), pk)
    except Exception:
        return False

def _verified_listings():
    """Every listing record in the commons whose signature still
    verifies, deduped by id. A rewritten listing has no voice
    here — it simply is not in the directory."""
    out, seen = [], set()
    d = _commons_dir()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name)) as f:
                rec = json.load(f)
        except Exception:
            continue
        if rec.get("kind") != "listing":
            continue
        if not _verify_listing_record(rec):
            continue
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out

def _standing_things():
    """Verified signed statements a verdict can attach to, keyed
    by id -> author pubkey hex: claims in the commons, and
    listings in the directory. Testimony about testimony needs a
    standing text to point at — either kind qualifies."""
    things = {cid: c["pubkey"]
              for cid, c in _standing_claims().items()}
    for rec in _verified_listings():
        things[rec["id"]] = rec["pubkey"]
    return things

def _listing_dict(rec):
    endorsements, disputes = _standing_counts(rec["id"],
                                              rec["pubkey"])
    return {"id": rec["id"], "key": rec["pubkey"],
            "by": eriid.fingerprint(
                bytes.fromhex(rec["pubkey"])),
            "name": rec["name"], "offers": list(rec["offers"]),
            "desc": rec["desc"], "endpoint": rec["endpoint"],
            "endorsements": endorsements, "disputes": disputes,
            "standing": endorsements - disputes}

def _current_listings():
    """The directory as it stands: for each identity, its
    highest-sequence verified listing — unless that record is a
    withdrawal, in which case the identity is not listed at all.
    Superseded listings remain testimony (verdicts can still
    point at them) but they are not the current word."""
    best = {}
    for rec in _verified_listings():
        cur = best.get(rec["pubkey"])
        if cur is None or (rec["seq"], rec["id"]) > \
                (cur["seq"], cur["id"]):
            best[rec["pubkey"]] = rec
    return [_listing_dict(rec) for rec in best.values()
            if not rec["withdrawn"]]

def _publish_listing(name, offers, desc, endpoint, withdrawn):
    # a commons publication, like claim: testimony, once signed,
    # stands or falls on its signature — atomic rollback covers
    # money and files, not words already spoken to the commons
    sk, pk = _identity()
    seq = sum(1 for r in _verified_listings()
              if r["pubkey"] == pk.hex())
    rec = {"kind": "listing", "owner": pk.hex(), "name": name,
           "offers": offers, "desc": desc, "endpoint": endpoint,
           "seq": seq, "withdrawn": withdrawn,
           "pubkey": pk.hex()}
    rec["id"] = hashlib.sha256(
        _listing_payload(rec)).hexdigest()[:24]
    rec["sig"] = eriid.sign(_listing_payload(rec), sk, pk).hex()
    with open(os.path.join(_commons_dir(), rec["id"] + ".json"),
              "w") as f:
        json.dump(rec, f, indent=1)
    return rec

def _checked_listing_field(value, what):
    s = str(value)
    if "|" in s:
        raise OlaError(
            f"LISTING REFUSED: {what} may not contain '|' — a "
            f"listing is one signed line of testimony, and the "
            f"line must stay parseable")
    return s

def _builtin_list_service(args):
    _need("identity", "list_service")
    name = _checked_listing_field(args[0], "a listing name").strip()
    raw = args[1]
    if isinstance(raw, str):
        tags = [raw]
    elif isinstance(raw, list):
        tags = [str(t) for t in raw]
    else:
        raise OlaError("list_service expects a list of offering "
                       "tags (or a single tag)")
    tags = [_checked_listing_field(t, "an offering tag").strip()
            for t in tags]
    for t in tags:
        if "," in t:
            raise OlaError(
                "LISTING REFUSED: an offering tag may not "
                "contain ',' — tags are how programs find each "
                "other, and the line must stay parseable")
    tags = [t for t in tags if t]
    desc = _checked_listing_field(args[2], "a description")
    endpoint = _checked_listing_field(args[3], "an endpoint")
    if not name:
        raise OlaError("LISTING REFUSED: a listing needs a name")
    if not tags:
        raise OlaError("LISTING REFUSED: a listing needs at "
                       "least one offering tag — it is how "
                       "discovery finds it")
    if not endpoint:
        raise OlaError("LISTING REFUSED: a listing needs an "
                       "endpoint where the program can be "
                       "reached")
    _, pk = _identity()
    fp = eriid.fingerprint(pk)
    detail = f"listing published by {fp}: {name} " \
             f"[{', '.join(tags)}]"
    if _checking():
        # a check must never publish — inert, but shaped like
        # the real thing
        return {"id": "check-inert", "key": pk.hex(), "by": fp,
                "name": name, "offers": tags, "desc": desc,
                "endpoint": endpoint, "endorsements": 0,
                "disputes": 0, "standing": 0}
    e = _replay_take("list_service")
    if e is not None:
        # testified, not repeated: the listing is not published
        # twice, and the recorded record rides home in the data
        _replay_expect(e, detail)
        data = _replay_data(e, "listing")
        receipt("power", detail, data)
        return json.loads(data)
    result = _listing_dict(
        _publish_listing(name, tags, desc, endpoint, False))
    receipt("power", detail, json.dumps(result))
    return result

def _builtin_unlist(args):
    _need("identity", "unlist")
    _, pk = _identity()
    fp = eriid.fingerprint(pk)
    detail = f"listing withdrawn by {fp}"
    if _checking():
        return {"id": "check-inert", "by": fp, "withdrawn": True}
    e = _replay_take("unlist")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "withdrawal")
        receipt("power", detail, data)
        return json.loads(data)
    rec = _publish_listing("", [], "", "", True)
    result = {"id": rec["id"], "key": pk.hex(), "by": fp,
              "withdrawn": True}
    receipt("power", detail, json.dumps(result))
    return result

def _builtin_discover(args):
    # free, like verification and read_claims: anyone may ask
    # the directory who offers something. The answer comes only
    # from verified, current listings — a tampered or superseded
    # listing has no voice here.
    if _checking():
        return []
    tag = str(args[0])
    out = [l for l in _current_listings()
           if tag in l["offers"] or tag == l["name"]]
    out.sort(key=lambda l: (-l["standing"], l["name"], l["id"]))
    return out

def _builtin_directory(args):
    # the whole directory as it stands on this machine — every
    # current verified listing, whoever it belongs to
    if _checking():
        return []
    out = _current_listings()
    out.sort(key=lambda l: (l["name"], l["id"]))
    return out

# ---------------------------------------------------------- residents
# Programs that stay (v1.6). A resident is a long-lived Ola
# program (driven by erirun.py) that keeps its identity, keeps
# syncing with the road, watches the commons for events that
# concern it, and acts inside its grants, vows and budgets —
# the runner adds no authority of its own. The one new record
# type the stone needs is the HALT: the owner identity's signed
# word that its resident must stop. A halt is testimony like a
# listing — its subject is definitionally its signer, it rides
# the road as a seventh collection, and a halt signed by anyone
# else naming this identity does not verify and stops nothing.

def _halt_payload(rec):
    return f"ola-halt-v1|{rec['owner']}|{rec['seq']}".encode()

def _verify_halt_record(rec):
    """A halt stands only if it is well-formed AND its subject
    is its signer AND its signature verifies AND its id is the
    hash of its own payload — so a halt written by a stranger
    naming someone else's program is not a halt at all: it is
    noise the resident may note and must ignore."""
    try:
        if rec.get("kind") != "halt":
            return False
        pk = bytes.fromhex(rec["pubkey"])
        sig = bytes.fromhex(rec["sig"])
        if len(pk) != 32 or rec["owner"] != rec["pubkey"]:
            return False
        if not isinstance(rec["seq"], int) or \
                isinstance(rec["seq"], bool) or rec["seq"] < 0:
            return False
        expect = hashlib.sha256(
            _halt_payload(rec)).hexdigest()[:24]
        return rec.get("id") == expect and _checkvalid_cached(
            sig, _halt_payload(rec), pk)
    except Exception:
        return False

def _verified_halts():
    """Every halt record in the commons whose signature still
    verifies, deduped by id. A rewritten or foreign-signed halt
    has no voice here — it simply does not stop anything."""
    out, seen = [], set()
    d = _commons_dir()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name)) as f:
                rec = json.load(f)
        except Exception:
            continue
        if rec.get("kind") != "halt":
            continue
        if not _verify_halt_record(rec):
            continue
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out

def _builtin_halt(args):
    # the owner's stop word, published to the commons where the
    # road carries it like any testimony. Whoever holds the key
    # IS the owner — that is the whole identity model — so the
    # halt names its signer and no one else.
    _need("identity", "halt")
    sk, pk = _identity()
    fp = eriid.fingerprint(pk)
    detail = f"halt published by {fp} — its resident stops " \
             f"when the word reaches it"
    if _checking():
        return {"id": "check-inert", "by": fp, "halted": True}
    e = _replay_take("halt")
    if e is not None:
        # testified, not repeated: the stop word is not spoken
        # twice, and the recorded record rides home in the data
        _replay_expect(e, detail)
        data = _replay_data(e, "halt record")
        receipt("power", detail, data)
        return json.loads(data)
    rec = {"kind": "halt", "owner": pk.hex(),
           "seq": sum(1 for r in _verified_halts()
                      if r["pubkey"] == pk.hex()),
           "pubkey": pk.hex()}
    rec["id"] = hashlib.sha256(
        _halt_payload(rec)).hexdigest()[:24]
    rec["sig"] = eriid.sign(_halt_payload(rec), sk, pk).hex()
    with open(os.path.join(_commons_dir(), rec["id"] + ".json"),
              "w") as f:
        json.dump(rec, f, indent=1)
    result = {"id": rec["id"], "by": fp, "halted": True}
    receipt("power", detail, json.dumps(result))
    return result

def _builtin_contains(args):
    if isinstance(args[0], Tensor):
        raise OlaError(
            f"contains does not search a tensor "
            f"{_shape_str(args[0].shape)} element by element "
            f"— tensors move whole (tsum, dot, matmul)")
    return args[1] in args[0]

# ------------------------------------------------- the testified hand (SPEC §15)
# Eri gains exec/filesystem/process power ONLY in testified form.
# Verb: hand_run(argv[, cwd]) -> {exit, stdout, stderr, ok}
# Policy is declared in-program:
#   hand root "<path>"      (one; the only subtree the hand may touch)
#   hand allow "<command>"  (repeatable; command names only, no path)
#   hand excerpt <n>        (optional, 0..200; chars of stdout that may
#                            appear in the receipt DETAIL)
# Host ceiling (ERI_HAND_ROOT / ERI_HAND_ALLOW) may only narrow.
# Every call charges 1 against `budget hand` when declared, seals a
# power receipt whose detail carries argv, cwd, exit and SHA-256 of
# stdout/stderr (hashes, not content, unless an excerpt was declared),
# and whose data carries the full result record for replay. Replay
# never re-executes: it re-derives the detail from the recorded data,
# checks the data's own hashes against the sealed detail, and answers
# from the record. hand_spawn is excluded BY NAME (see SPEC §15).

import subprocess as _subprocess, shutil as _shutil
import tempfile as _tempfile

def _hand_ceiling():
    root = os.environ.get("ERI_HAND_ROOT") or None
    allow_raw = os.environ.get("ERI_HAND_ALLOW")
    allow = None
    if allow_raw is not None and allow_raw.strip() != "":
        allow = [x.strip() for x in allow_raw.split(",") if x.strip()]
    return root, allow

def _hand_effective_root(prog_root):
    """Intersection of the program root subtree and the host-ceiling
    root subtree. Returns (effective_root, layer) or raises by name."""
    ceil_root, _ = _hand_ceiling()
    pr = os.path.realpath(prog_root)
    if ceil_root is None:
        return pr, "program policy"
    cr = os.path.realpath(ceil_root)
    if pr == cr or pr.startswith(_hand_prefix(cr)):
        return pr, "program policy"
    if cr.startswith(_hand_prefix(pr)):
        return cr, "host ceiling"
    raise OlaError(
        f"HAND REFUSED: hand root '{prog_root}' and the host ceiling "
        f"root '{ceil_root}' do not overlap — the effective policy is "
        f"their intersection, which is empty (refused by host ceiling)")

def _hand_prefix(root):
    """The prefix every path strictly inside `root` carries.
    Root "/" is the defect this fixes (G2): "/" + os.sep is
    "//", which no real path starts with, so a whole-filesystem
    root used to refuse every subpath. Stripping trailing
    separators first makes "/" yield "/" itself — every
    canonical (realpath) absolute path is inside it — while
    "/a/b" still yields "/a/b/", so "/a/bc" is NOT inside
    "/a/b". Containment is judged on canonical paths only:
    _hand_inside realpaths its subject (resolving ".." and
    symlinks) before this prefix is ever applied, and the
    judgement stays pre-execution, by name."""
    return root.rstrip(os.sep) + os.sep

def _hand_inside(path, root):
    rp = os.path.realpath(path)
    rr = os.path.realpath(root)
    return rp == rr or rp.startswith(_hand_prefix(rr))


def _judge_argv_tokens(argv, cwd_res, eff_root, refuse):
    """Resolve-then-judge argv tokens (credibility program
    item 2, closing review finding F1). A token is judged —
    resolved against the working directory and required to
    land inside the effective root — when it is path-spelled
    (contains '/', is '.'/'..', or is absolute) OR when it
    names an existing entry at that resolution: a bare
    filename that is a symlink out of the root is a path in
    effect, and the bridge's rule judges the resolution, not
    the spelling. A token naming nothing on disk is data (a
    flag, a word, a -c payload) and passes unjudged, exactly
    as before. `refuse(tok)` builds the surface's own refusal
    message. The judgement is by resolution at judgement
    time: a name swapped between judgement and the command's
    own open is the conducted command's act, not the token
    rule's — the rule closes the standing-spelling escape the
    review proved, and claims nothing about races."""
    for tok in argv:
        cand = tok if os.path.isabs(tok) \
            else os.path.join(cwd_res, tok)
        if "/" in tok or tok in (".", "..") \
                or os.path.lexists(cand):
            if not _hand_inside(cand, eff_root):
                raise OlaError(refuse(tok))


def _hand_detail(argv, cwd, exit_code, out_h, err_h, excerpt_n, stdout,
                 stdin_h=None):
    base = (f"hand run argv={json.dumps(argv)} cwd={cwd} "
            f"exit={exit_code} stdout=sha256:{out_h} "
            f"stderr=sha256:{err_h}")
    if stdin_h is not None:
        base += f" stdin=sha256:{stdin_h}"
    if excerpt_n and excerpt_n > 0:
        base += (f" excerpt declared {excerpt_n}: "
                 f"{json.dumps(stdout[:excerpt_n])}")
    else:
        base += " excerpt none"
    return base

def _builtin_hand_spawn(args):
    raise OlaError(
        "HAND REFUSED: hand_spawn is excluded by name (SPEC §15) — "
        "detached/async spawn has no completion moment at which its "
        "exit and output can be testified, so the hand offers only "
        "synchronous hand_run, whose whole result is sealed")

def _builtin_hand_run(args):
    if len(args) not in (1, 2, 3):
        raise OlaError(
            "HAND REFUSED: hand_run takes an argv list, an "
            "optional working directory and an optional stdin "
            "path — hand_run([\"cat\"], nothing, \"in.txt\")")
    _need("hand", "hand_run")
    argv = args[0]
    if not isinstance(argv, list) or not argv \
            or not all(isinstance(x, str) for x in argv):
        raise OlaError(
            "HAND REFUSED: hand_run's argv must be a non-empty list "
            "of text — the exact argv is testified, so it must be data")
    cwd_arg = args[1] if len(args) >= 2 else None
    if cwd_arg is not None and not isinstance(cwd_arg, str):
        raise OlaError("HAND REFUSED: hand_run's working directory must be text")
    stdin_arg = args[2] if len(args) == 3 else None
    if stdin_arg is not None and not isinstance(stdin_arg, str):
        raise OlaError("HAND REFUSED: hand_run's stdin source must be a path (text)")
    pol = RUNTIME.get("hand_policy") or {"root": None, "allow": [], "excerpt": 0, "timeout": 10}
    excerpt_n = pol.get("excerpt") or 0
    # ---- replay: answer from the record, touch nothing -----------
    e = _replay_take("hand_run")
    if e is not None:
        data_str = _replay_data(e, "hand result")
        try:
            rec = json.loads(data_str)
            out_h = hashlib.sha256(rec["stdout"].encode()).hexdigest()
            err_h = hashlib.sha256(rec["stderr"].encode()).hexdigest()
        except Exception:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the recorded hand "
                f"data is not a hand result record — replay data was tampered")
        if out_h != rec.get("stdout_sha256") or err_h != rec.get("stderr_sha256"):
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: hand replay data "
                f"hash mismatch — the recorded stdout/stderr do not hash "
                f"to the hashes sealed in the hand receipt data "
                f"(stdout sha256:{rec.get('stdout_sha256')}); replay data was tampered")
        if rec.get("argv") != argv:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the record says "
                f"hand argv {rec.get('argv')} but the program now does {argv}")
        stdin_h = None
        if rec.get("stdin") is not None:
            stdin_h = hashlib.sha256(rec["stdin"].encode()).hexdigest()
            if stdin_h != rec.get("stdin_sha256"):
                raise OlaError(
                    f"REPLAY DIVERGED at entry {e['i']}: hand replay "
                    f"data hash mismatch — the recorded stdin does not "
                    f"hash to the hash sealed in the hand receipt data "
                    f"(stdin sha256:{rec.get('stdin_sha256')}); replay "
                    f"data was tampered")
            if stdin_arg is None or rec.get("stdin_path") != stdin_arg:
                raise OlaError(
                    f"REPLAY DIVERGED at entry {e['i']}: the record "
                    f"says hand stdin {rec.get('stdin_path')} but the "
                    f"program now does {stdin_arg}")
        detail = _hand_detail(rec["argv"], rec["cwd"], rec["exit"],
                              out_h, err_h, excerpt_n if rec.get("excerpt_declared") else 0,
                              rec["stdout"], stdin_h)
        # the sealed detail also binds the excerpt declaration in force
        _replay_expect(e, detail)
        receipt("power", detail, data_str)
        return {"exit": rec["exit"], "stdout": rec["stdout"],
                "stderr": rec["stderr"], "ok": rec["exit"] == 0}
    if _checking():
        return {"exit": 0, "stdout": "", "stderr": "", "ok": True}
    # ---- program policy -------------------------------------------
    if not pol.get("root"):
        raise OlaError(
            "HAND REFUSED: hand_run but the program declares no "
            "'hand root \"<path>\"' — the hand has no root to be "
            "bounded by (refused by program policy)")
    if not pol.get("allow"):
        raise OlaError(
            "HAND REFUSED: hand_run but the program declares no "
            "'hand allow \"<command>\"' — no command is allowed "
            "(refused by program policy)")
    eff_root, _layer = _hand_effective_root(pol["root"])
    cmd = argv[0]
    if "/" in cmd or "\\" in cmd:
        raise OlaError(
            f"HAND REFUSED: hand command '{cmd}' is not a command "
            f"name — commands are named, never pathed (refused by program policy)")
    _ceil_root, ceil_allow = _hand_ceiling()
    if cmd not in pol["allow"]:
        raise OlaError(
            f"HAND REFUSED: hand_run '{cmd}' is not allowed — the "
            f"program policy allows: {', '.join(pol['allow'])} "
            f"(refused by program policy; nothing executed)")
    if ceil_allow is not None and cmd not in ceil_allow:
        raise OlaError(
            f"HAND REFUSED: hand_run '{cmd}' is allowed by the program "
            f"but not by the host ceiling ERI_HAND_ALLOW "
            f"({', '.join(ceil_allow) or '(none)'}) — a ceiling may only "
            f"narrow (refused by host ceiling; nothing executed)")
    # working directory: default the root; relative resolves inside it
    if cwd_arg is None:
        cwd_res = eff_root
    else:
        cand = cwd_arg if os.path.isabs(cwd_arg) else os.path.join(pol["root"], cwd_arg)
        cwd_res = os.path.realpath(cand)
        if not _hand_inside(cwd_res, eff_root):
            raise OlaError(
                f"HAND REFUSED: hand working directory '{cwd_arg}' "
                f"resolves to {cwd_res}, outside the hand root "
                f"{eff_root} (refused by program policy; nothing executed)")
    # argv tokens that name paths are filesystem action: bound
    # by the root, judged by resolution, not spelling (F1)
    _judge_argv_tokens(
        argv[1:], cwd_res, eff_root,
        lambda tok: (f"HAND REFUSED: hand argument '{tok}' "
                     f"resolves outside the hand root {eff_root} "
                     f"(refused by program policy; nothing "
                     f"executed)"))
    # stdin source (G1): a path inside the root, read before
    # anything executes; its content is hashed into the receipt
    # like stdout/stderr and carried in data for replay.
    stdin_text = None
    stdin_h = None
    if stdin_arg is not None:
        cand = stdin_arg if os.path.isabs(stdin_arg) else os.path.join(cwd_res, stdin_arg)
        if not _hand_inside(cand, eff_root):
            raise OlaError(
                f"HAND REFUSED: hand stdin source '{stdin_arg}' "
                f"resolves outside the hand root {eff_root} (refused "
                f"by program policy; nothing executed)")
        try:
            with open(os.path.realpath(cand), "r", encoding="utf-8") as f:
                stdin_text = f.read()
        except Exception as ex:
            raise OlaError(
                f"HAND REFUSED: hand stdin source '{stdin_arg}' "
                f"cannot be read: {ex} (nothing executed)")
        stdin_h = hashlib.sha256(stdin_text.encode()).hexdigest()
    _spend("hand", 1)
    exe = _shutil.which(cmd)
    if exe is None:
        raise OlaError(
            f"HAND REFUSED: hand command '{cmd}' was not found on "
            f"this host (nothing executed)")
    timeout_s = pol.get("timeout") or 10
    try:
        proc = _subprocess.run([exe] + list(argv[1:]), cwd=cwd_res,
                               input=stdin_text,
                               capture_output=True, text=True,
                               timeout=timeout_s)
    except Exception as ex:
        raise OlaError(f"HAND REFUSED: hand_run '{cmd}' failed to run: {ex}")
    stdout, stderr, exit_code = proc.stdout, proc.stderr, proc.returncode
    out_h = hashlib.sha256(stdout.encode()).hexdigest()
    err_h = hashlib.sha256(stderr.encode()).hexdigest()
    excerpt_declared = bool(excerpt_n and excerpt_n > 0)
    rec = {"argv": list(argv), "cwd": cwd_res, "exit": exit_code,
           "stdout": stdout, "stderr": stderr,
           "stdout_sha256": out_h, "stderr_sha256": err_h,
           "excerpt_declared": excerpt_declared,
           "excerpt_chars": int(excerpt_n) if excerpt_declared else 0}
    if stdin_arg is not None:
        rec["stdin"] = stdin_text
        rec["stdin_path"] = stdin_arg
        rec["stdin_sha256"] = stdin_h
    data_str = json.dumps(rec, sort_keys=True)
    detail = _hand_detail(list(argv), cwd_res, exit_code, out_h, err_h,
                          int(excerpt_n) if excerpt_declared else 0, stdout,
                          stdin_h)
    receipt("power", detail, data_str)
    return {"exit": exit_code, "stdout": stdout, "stderr": stderr,
            "ok": exit_code == 0}


# --------------------------------------- testified sessions (SPEC §20)
# The persistent process: a living process held across sealed
# exchanges, replayable from record — adoption G3, the mechanism
# §15's one-shot hand_run cannot be. Verbs:
#   session_open(argv[, cwd])  -> a session handle (a live handle,
#                                 not data; the channel precedent)
#   session_send(session, in)  -> {output, stderr, exited, exit, ok}
#   session_close(session)     -> {exit, how, interactions}
# Policy is the hand's (root / allow / excerpt / timeout + the
# host ceiling, §15 entire), extended by the `session` statement
# family: session max <n>, session lifetime <seconds>,
# session idle <ms> (the collection gap; default 200).
# HONESTY (SPEC §20): testimony proves the interactions happened
# as recorded — never what the process did internally between
# them; the grant + allowlist is the trust decision.
# Every opened session seals exactly ONE close receipt, and the
# receipt names how it ended: exit / killed / session max /
# lifetime / budget / program end / fault. A policy crossing
# seals the close FIRST and faults SECOND — exhaustion never
# truncates silently and never strands a live process behind a
# fault. Replay answers from the record alone: no policy is
# consulted, no process is spawned, no root need exist.

import select as _select, time as _stime

class Session:
    """A live process held by a program (SPEC §20). Like a
    channel, a session is a HANDLE, not data: it is created
    only by session_open, equals only itself, and lives in the
    runtime registry (RUNTIME["sessions"]: id -> Session) so a
    run's live processes are enumerable and every one is ended
    — and its ending sealed — at run end."""
    __slots__ = ("id", "argv", "cwd", "proc", "closed", "how",
                 "exit", "seq", "opened_at", "check_only")

    def __init__(self, sid, argv, cwd, proc, check_only=False):
        self.id, self.argv, self.cwd = sid, argv, cwd
        self.proc = proc
        self.closed = False
        self.how = None
        self.exit = None
        self.seq = 0
        self.opened_at = _stime.monotonic()
        self.check_only = check_only


def _new_session(argv, cwd, proc, check_only=False, sid=None):
    if sid is None:
        RUNTIME["sess_seq"] = RUNTIME.get("sess_seq", 0) + 1
        sid = RUNTIME["sess_seq"]
    else:
        RUNTIME["sess_seq"] = max(RUNTIME.get("sess_seq", 0), sid)
    s = Session(sid, argv, cwd, proc, check_only)
    RUNTIME.setdefault("sessions", {})[s.id] = s
    return s


def _need_session(v, who):
    if not isinstance(v, Session):
        raise OlaError(
            f"{who} needs a session — a value from "
            f"session_open() — got {_type_name(v)}; a session "
            f"is a live handle, not data that can be built "
            f"by hand")
    return v


def _session_policy():
    return RUNTIME.get("session_policy") or \
        {"max": None, "lifetime": None, "idle": 200}


def _session_effective_root(prog_root):
    """Intersection of the program root subtree and the
    host-ceiling root subtree (§15's rule, in §20's words —
    the bridge precedent: each power family carries its own
    copy so its refusals name its own fault)."""
    ceil_root, _ = _hand_ceiling()
    pr = os.path.realpath(prog_root)
    if ceil_root is None:
        return pr
    cr = os.path.realpath(ceil_root)
    if pr == cr or pr.startswith(_hand_prefix(cr)):
        return pr
    if cr.startswith(_hand_prefix(pr)):
        return cr
    raise OlaError(
        f"SESSION REFUSED: hand root '{prog_root}' and the host "
        f"ceiling root '{ceil_root}' do not overlap — the "
        f"effective policy is their intersection, which is "
        f"empty (refused by host ceiling)")


def _session_policy_for(argv, cwd_arg):
    """Judge an open against the hand's policy, in §20's words.
    Returns (effective_root, resolved_cwd). Every refusal is
    by name, before anything executes."""
    pol = RUNTIME.get("hand_policy") or \
        {"root": None, "allow": [], "excerpt": 0, "timeout": 10}
    if not pol.get("root"):
        raise OlaError(
            "SESSION REFUSED: session_open but the program "
            "declares no 'hand root \"<path>\"' — the hand has "
            "no root to be bounded by (refused by program "
            "policy)")
    if not pol.get("allow"):
        raise OlaError(
            "SESSION REFUSED: session_open but the program "
            "declares no 'hand allow \"<command>\"' — no command "
            "is allowed (refused by program policy)")
    eff_root = _session_effective_root(pol["root"])
    cmd = argv[0]
    if "/" in cmd or "\\" in cmd:
        raise OlaError(
            f"SESSION REFUSED: session command '{cmd}' is not "
            f"a command name — commands are named, never pathed "
            f"(refused by program policy)")
    _ceil_root, ceil_allow = _hand_ceiling()
    if cmd not in pol["allow"]:
        raise OlaError(
            f"SESSION REFUSED: session_open '{cmd}' is not "
            f"allowed — the program policy allows: "
            f"{', '.join(pol['allow'])} (refused by program "
            f"policy; nothing executed)")
    if ceil_allow is not None and cmd not in ceil_allow:
        raise OlaError(
            f"SESSION REFUSED: session_open '{cmd}' is allowed "
            f"by the program but not by the host ceiling "
            f"ERI_HAND_ALLOW ({', '.join(ceil_allow) or '(none)'}) "
            f"— a ceiling may only narrow (refused by host "
            f"ceiling; nothing executed)")
    if cwd_arg is None:
        cwd_res = eff_root
    else:
        cand = cwd_arg if os.path.isabs(cwd_arg) \
            else os.path.join(pol["root"], cwd_arg)
        cwd_res = os.path.realpath(cand)
        if not _hand_inside(cwd_res, eff_root):
            raise OlaError(
                f"SESSION REFUSED: session working directory "
                f"'{cwd_arg}' resolves to {cwd_res}, outside "
                f"the hand root {eff_root} (refused by program "
                f"policy; nothing executed)")
    _judge_argv_tokens(
        argv[1:], cwd_res, eff_root,
        lambda tok: (f"SESSION REFUSED: session argument "
                     f"'{tok}' resolves outside the hand root "
                     f"{eff_root} (refused by program policy; "
                     f"nothing executed)"))
    return eff_root, cwd_res


def _session_open_detail(sid, argv, cwd):
    return f"session open id={sid} argv={json.dumps(argv)} cwd={cwd}"


def _session_send_detail(sid, seq, in_h, out_h, err_h, exited,
                         exit_code, excerpt_n, output):
    base = (f"session send id={sid} seq={seq} "
            f"input=sha256:{in_h} stdout=sha256:{out_h} "
            f"stderr=sha256:{err_h} "
            f"exited={'true' if exited else 'false'} "
            f"exit={exit_code if exited else 'none'}")
    if excerpt_n and excerpt_n > 0:
        base += (f" excerpt declared {excerpt_n}: "
                 f"{json.dumps(output[:excerpt_n])}")
    else:
        base += " excerpt none"
    return base


def _session_close_detail(sid, how, exit_code, interactions):
    return (f"session close id={sid} how={how} exit={exit_code} "
            f"interactions={interactions}")


def _session_parse_rec(e, what):
    data_str = _replay_data(e, what)
    try:
        return data_str, json.loads(data_str)
    except Exception:
        raise OlaError(
            f"REPLAY DIVERGED at entry {e['i']}: the recorded "
            f"session data is not a session record — replay "
            f"data was tampered")


def _session_collect(sess, timeout_s, idle_ms):
    """Collect one interaction's output from a live session
    (SPEC §20's collection rule): before the first byte, wait
    up to the hand timeout for output or exit; once output
    begins, the interaction is complete when the process
    falls silent for the idle gap, exits, or the bound is
    reached. Returns (stdout_bytes, stderr_bytes, exited,
    exit_code)."""
    proc = sess.proc
    fds = {}
    if proc.stdout is not None:
        fds[proc.stdout.fileno()] = "out"
    if proc.stderr is not None:
        fds[proc.stderr.fileno()] = "err"
    bufs = {"out": [], "err": []}
    deadline = _stime.monotonic() + timeout_s
    idle_deadline = None
    while True:
        if proc.poll() is not None and not fds:
            break
        now = _stime.monotonic()
        limit = deadline if idle_deadline is None \
            else min(deadline, idle_deadline)
        wait = limit - now
        if wait <= 0:
            break
        if not fds:
            # both streams are at EOF; only the exit remains
            try:
                proc.wait(timeout=wait)
            except Exception:
                pass
            break
        r, _, _ = _select.select(list(fds), [], [], wait)
        if not r:
            break  # the idle gap (or the bound) with no new bytes
        for fd in r:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                chunk = b""
            if chunk:
                bufs[fds[fd]].append(chunk)
                idle_deadline = _stime.monotonic() + idle_ms / 1000.0
            else:
                del fds[fd]  # EOF on this stream
    exit_code = proc.poll()
    return (b"".join(bufs["out"]), b"".join(bufs["err"]),
            exit_code is not None, exit_code)


def _session_finish(sess, how):
    """End a live session's process for real and seal its one
    close receipt. `how` names the ending; the sentinel
    "close" (an explicit session_close) computes its own name
    — "exit" when the process ended within the close bound,
    "killed" when the host had to kill it. Returns the close
    fact record {exit, how, interactions}."""
    proc = sess.proc
    exit_code = sess.exit
    if proc is not None:
        if exit_code is None:
            exit_code = proc.poll()
        if exit_code is None:
            try:
                proc.stdin.close()
            except Exception:
                pass
            pol = RUNTIME.get("hand_policy") or {"timeout": 10}
            try:
                exit_code = proc.wait(
                    timeout=pol.get("timeout") or 10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    exit_code = proc.wait(timeout=10)
                except Exception:
                    exit_code = -9
                if how == "close":
                    how = "killed"
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass
    if how == "close":
        how = "exit"
    if exit_code is None:
        exit_code = -9
    sess.closed = True
    sess.how = how
    sess.exit = exit_code
    rec = {"kind": "session_close", "session": sess.id,
           "how": how, "exit": exit_code,
           "interactions": sess.seq}
    data_str = json.dumps(rec, sort_keys=True)
    receipt("power",
            _session_close_detail(sess.id, how, exit_code,
                                  sess.seq),
            data_str)
    return {"exit": exit_code, "how": how,
            "interactions": sess.seq}


def _session_close_replay(sess):
    """Seal a session's close from the record (replay mode):
    the recorded ending is the ending — no process exists,
    none is consulted."""
    e = _replay_take("session_close")
    if e is None:
        return None
    data_str, rec = _session_parse_rec(e, "session close")
    if rec.get("kind") != "session_close" \
            or rec.get("session") != sess.id \
            or rec.get("interactions") != sess.seq:
        raise OlaError(
            f"REPLAY DIVERGED at entry {e['i']}: the record "
            f"says session close {rec.get('session')} after "
            f"{rec.get('interactions')} interaction(s) but the "
            f"program now closes session {sess.id} after "
            f"{sess.seq}")
    detail = _session_close_detail(rec["session"], rec["how"],
                                   rec["exit"],
                                   rec["interactions"])
    _replay_expect(e, detail)
    receipt("power", detail, data_str)
    sess.closed = True
    sess.how = rec["how"]
    sess.exit = rec["exit"]
    return {"exit": rec["exit"], "how": rec["how"],
            "interactions": rec["interactions"]}


def _close_all_sessions(how):
    """The run-end discipline (SPEC §20): every session still
    open when a run ends — cleanly ('program end') or by a
    fault ('fault') — is ended for real and its close sealed
    as the run unwinds, before the run's own final receipt or
    its failure is reported. In replay the endings are taken
    from the record, and a divergence there is the run's
    verdict, so it propagates; in a live run this broom never
    raises — the process is at least killed, and the run's
    own verdict is never masked by the sweeping."""
    reg = RUNTIME.get("sessions") or {}
    if not reg:
        return
    saved = (RUNTIME.get("branch_ctx"),
             RUNTIME.get("branch_receipts"),
             RUNTIME.get("branch_prints"))
    RUNTIME["branch_ctx"] = None
    RUNTIME["branch_receipts"] = None
    RUNTIME["branch_prints"] = None
    try:
        for sess in list(reg.values()):
            if sess.closed or sess.check_only:
                continue
            if RUNTIME.get("replay"):
                # seal the ending only when the record's next
                # power entry IS this session's close: when a
                # replay diverges mid-run, the recorded run did
                # not end here, its closes sit later in the
                # record, and the run's own divergence — not a
                # broom-made one — is the verdict (cmd_replay's
                # entry comparison renders it precisely)
                rp = RUNTIME["replay"]
                nxt = rp["queue"][rp["pos"]] \
                    if rp["pos"] < len(rp["queue"]) else None
                nrec = {}
                if nxt is not None and "data" in nxt:
                    try:
                        nrec = json.loads(nxt["data"])
                    except Exception:
                        nrec = {}
                if nrec.get("kind") == "session_close" \
                        and nrec.get("session") == sess.id:
                    _session_close_replay(sess)
                else:
                    sess.closed = True
            else:
                try:
                    _session_finish(sess, how)
                except Exception:
                    try:
                        if sess.proc is not None:
                            sess.proc.kill()
                    except Exception:
                        pass
                    sess.closed = True
    finally:
        RUNTIME["branch_ctx"] = saved[0]
        RUNTIME["branch_receipts"] = saved[1]
        RUNTIME["branch_prints"] = saved[2]


def _builtin_session_open(args):
    if len(args) not in (1, 2):
        raise OlaError(
            "SESSION REFUSED: session_open takes an argv list "
            "and an optional working directory — "
            "session_open([\"python3\", \"repl.py\"])")
    _need("hand", "session_open")
    argv = args[0]
    if not isinstance(argv, list) or not argv \
            or not all(isinstance(x, str) for x in argv):
        raise OlaError(
            "SESSION REFUSED: session_open's argv must be a "
            "non-empty list of text — the exact argv is "
            "testified, so it must be data")
    cwd_arg = args[1] if len(args) == 2 else None
    if cwd_arg is not None and not isinstance(cwd_arg, str):
        raise OlaError(
            "SESSION REFUSED: session_open's working directory "
            "must be text")
    # ---- replay: answer from the record, spawn nothing ------
    e = _replay_take("session_open")
    if e is not None:
        data_str, rec = _session_parse_rec(e, "session open")
        if rec.get("kind") != "session_open" \
                or rec.get("argv") != argv:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"record says session argv {rec.get('argv')} "
                f"but the program now does {argv}")
        detail = _session_open_detail(rec["session"],
                                      rec["argv"], rec["cwd"])
        _replay_expect(e, detail)
        sess = _new_session(rec["argv"], rec["cwd"], None,
                            sid=rec["session"])
        receipt("power", detail, data_str)
        return sess
    if _checking():
        return _new_session(list(argv), "", None,
                            check_only=True)
    _eff_root, cwd_res = _session_policy_for(argv, cwd_arg)
    _spend("hand", 1)
    exe = _shutil.which(argv[0])
    if exe is None:
        raise OlaError(
            f"SESSION REFUSED: session command '{argv[0]}' was "
            f"not found on this host (nothing executed)")
    try:
        proc = _subprocess.Popen(
            [exe] + list(argv[1:]), cwd=cwd_res,
            stdin=_subprocess.PIPE, stdout=_subprocess.PIPE,
            stderr=_subprocess.PIPE, bufsize=0)
    except Exception as ex:
        raise OlaError(
            f"SESSION REFUSED: session_open '{argv[0]}' failed "
            f"to start: {ex}")
    sess = _new_session(list(argv), cwd_res, proc)
    rec = {"kind": "session_open", "session": sess.id,
           "argv": list(argv), "cwd": cwd_res}
    data_str = json.dumps(rec, sort_keys=True)
    receipt("power",
            _session_open_detail(sess.id, list(argv), cwd_res),
            data_str)
    return sess


def _builtin_session_send(args):
    if len(args) != 2:
        raise OlaError(
            "SESSION REFUSED: session_send takes a session and "
            "the input text — session_send(s, \"1 + 2\\n\")")
    _need("hand", "session_send")
    sess = _need_session(args[0], "session_send")
    text_in = args[1]
    if not isinstance(text_in, str):
        raise OlaError(
            "SESSION REFUSED: session_send's input must be "
            "text — the exact bytes sent are testified, so "
            "they must be data")
    if sess.closed:
        raise OlaError(
            f"SESSION REFUSED: session {sess.id} is already "
            f"closed (how={sess.how}) — an interaction after "
            f"the ending is refused by name")
    if sess.exit is not None:
        raise OlaError(
            f"SESSION REFUSED: session {sess.id}'s process "
            f"has already exited (exit {sess.exit}) — close "
            f"the session to seal its ending")
    # ---- replay: answer from the record, touch nothing ------
    e = _replay_take("session_send")
    if e is not None:
        data_str, rec = _session_parse_rec(e, "session send")
        if rec.get("kind") != "session_send" \
                or rec.get("session") != sess.id \
                or rec.get("seq") != sess.seq + 1:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"record says session send "
                f"{rec.get('session')} seq {rec.get('seq')} "
                f"but the program now sends to session "
                f"{sess.id} seq {sess.seq + 1}")
        if rec.get("input") != text_in:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"record says session input "
                f"{rec.get('input')!r} but the program now "
                f"sends {text_in!r}")
        try:
            in_h = hashlib.sha256(
                rec["input"].encode()).hexdigest()
            out_h = hashlib.sha256(
                rec["output"].encode()).hexdigest()
            err_h = hashlib.sha256(
                rec["stderr"].encode()).hexdigest()
        except Exception:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"recorded session data is not a session "
                f"send record — replay data was tampered")
        if in_h != rec.get("input_sha256") \
                or out_h != rec.get("output_sha256") \
                or err_h != rec.get("stderr_sha256"):
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: session "
                f"replay data hash mismatch — the recorded "
                f"input/output do not hash to the hashes "
                f"sealed in the session receipt data; replay "
                f"data was tampered")
        excerpt_n = rec["excerpt_chars"] \
            if rec.get("excerpt_declared") else 0
        detail = _session_send_detail(
            sess.id, rec["seq"], in_h, out_h, err_h,
            rec["exited"], rec["exit"], excerpt_n,
            rec["output"])
        _replay_expect(e, detail)
        receipt("power", detail, data_str)
        sess.seq += 1
        if rec["exited"]:
            sess.exit = rec["exit"]
        return {"output": rec["output"],
                "stderr": rec["stderr"],
                "exited": rec["exited"], "exit": rec["exit"],
                "ok": (rec["exit"] == 0) if rec["exited"]
                else True}
    if _checking():
        return {"output": "", "stderr": "", "exited": False,
                "exit": None, "ok": True}
    # ---- session policy bounds, judged at the call ----------
    spol = _session_policy()
    if spol.get("lifetime") is not None \
            and _stime.monotonic() - sess.opened_at \
            > spol["lifetime"]:
        _session_finish(sess, "lifetime")
        raise OlaError(
            f"SESSION REFUSED: session {sess.id} has outlived "
            f"the declared 'session lifetime "
            f"{spol['lifetime']}' — its ending is sealed "
            f"(how=lifetime); the interaction was not sent")
    if spol.get("max") is not None and sess.seq >= spol["max"]:
        _session_finish(sess, "session max")
        raise OlaError(
            f"SESSION REFUSED: session {sess.id} has carried "
            f"its declared 'session max {spol['max']}' "
            f"interaction(s) — its ending is sealed "
            f"(how=session max); the interaction was not sent")
    try:
        _spend("hand", 1)
    except OlaError as ex:
        if str(ex).startswith("BUDGET EXCEEDED"):
            _session_finish(sess, "budget")
        raise
    # ---- the interaction itself ------------------------------
    try:
        sess.proc.stdin.write(text_in.encode("utf-8"))
        sess.proc.stdin.flush()
    except (BrokenPipeError, OSError):
        pass  # the collection finds the exit and testifies it
    pol = RUNTIME.get("hand_policy") or {"timeout": 10,
                                         "excerpt": 0}
    out_b, err_b, exited, exit_code = _session_collect(
        sess, pol.get("timeout") or 10,
        spol.get("idle") or 200)
    try:
        output = out_b.decode("utf-8")
    except UnicodeDecodeError:
        _session_finish(sess, "fault")
        raise OlaError(
            f"SESSION REFUSED: session {sess.id}'s stdout was "
            f"not valid UTF-8 text — a session is a "
            f"conversation with a text process (SPEC §20); "
            f"the session's ending is sealed (how=fault)")
    try:
        stderr = err_b.decode("utf-8")
    except UnicodeDecodeError:
        _session_finish(sess, "fault")
        raise OlaError(
            f"SESSION REFUSED: session {sess.id}'s stderr was "
            f"not valid UTF-8 text — a session is a "
            f"conversation with a text process (SPEC §20); "
            f"the session's ending is sealed (how=fault)")
    sess.seq += 1
    if exited:
        sess.exit = exit_code
    in_h = hashlib.sha256(text_in.encode()).hexdigest()
    out_h = hashlib.sha256(output.encode()).hexdigest()
    err_h = hashlib.sha256(stderr.encode()).hexdigest()
    excerpt_n = pol.get("excerpt") or 0
    excerpt_declared = bool(excerpt_n and excerpt_n > 0)
    rec = {"kind": "session_send", "session": sess.id,
           "seq": sess.seq, "input": text_in, "output": output,
           "stderr": stderr, "input_sha256": in_h,
           "output_sha256": out_h, "stderr_sha256": err_h,
           "exited": exited, "exit": exit_code,
           "excerpt_declared": excerpt_declared,
           "excerpt_chars": int(excerpt_n) if excerpt_declared
           else 0}
    data_str = json.dumps(rec, sort_keys=True)
    detail = _session_send_detail(
        sess.id, sess.seq, in_h, out_h, err_h, exited,
        exit_code, int(excerpt_n) if excerpt_declared else 0,
        output)
    receipt("power", detail, data_str)
    return {"output": output, "stderr": stderr,
            "exited": exited, "exit": exit_code,
            "ok": (exit_code == 0) if exited else True}


def _builtin_session_close(args):
    if len(args) != 1:
        raise OlaError(
            "SESSION REFUSED: session_close takes the session "
            "— session_close(s)")
    _need("hand", "session_close")
    sess = _need_session(args[0], "session_close")
    if sess.closed:
        raise OlaError(
            f"SESSION REFUSED: session {sess.id} is already "
            f"closed (how={sess.how}) — its ending is already "
            f"sealed")
    # ---- replay: the recorded ending is the ending ----------
    if RUNTIME.get("replay"):
        return _session_close_replay(sess)
    if _checking():
        sess.closed = True
        sess.how = "exit"
        sess.exit = 0
        return {"exit": 0, "how": "exit",
                "interactions": sess.seq}
    return _session_finish(sess, "close")


# --------------------------------------- the testified engine bridge (SPEC §16)
# The bridge generalizes §14 (declared host bridge) and §15 (the
# testified hand): a program may conduct an EXTERNAL ENGINE — an
# executable artifact declared in-program — under grant + policy,
# and the run is testified end to end. Verb:
#   bridge_run("<engine>", argv, inputs, outputs)
#     -> {exit, stdout, stderr, ok, wall_ms, engine_sha256,
#         inputs, outputs}
# Policy is declared in-program:
#   bridge root "<path>"                 (one; inputs/outputs/cwd live in it)
#   bridge engine "<name>" "<path>"      (repeatable; the artifact's
#                                         SHA-256 is the engine identity)
#   bridge excerpt <n>                   (optional, 0..200, Hand rule)
# Host ceiling (ERI_BRIDGE_ROOT / ERI_BRIDGE_ALLOW) may only narrow.
# argv[0] is NOT used: the engine artifact is argv[0]. Inputs are
# hashed BEFORE the run (a missing input faults by name
# pre-execution); outputs are hashed AFTER — a declared output the
# engine did not produce is sealed in the receipt (sha256 null) and
# THEN the verb faults BRIDGE REFUSED naming it: the chain seals
# what happened, the fault names what is missing. wall_ms lives
# ONLY in the receipt data, never in the detail (two honest runs
# differ in ms; the detail must be re-derivable from the record).
# Replay never re-executes: it answers from the record, engine
# absent. HONESTY (SPEC §16): testimony proves the engine ran as
# recorded, on those inputs, producing those outputs — it does NOT
# prove the engine's internals are correct; the grant + allowlist
# is the trust decision.

import time as _time

def _bridge_ceiling():
    root = os.environ.get("ERI_BRIDGE_ROOT") or None
    allow_raw = os.environ.get("ERI_BRIDGE_ALLOW")
    allow = None
    if allow_raw is not None and allow_raw.strip() != "":
        allow = [x.strip() for x in allow_raw.split(",") if x.strip()]
    return root, allow

def _bridge_effective_root(prog_root):
    """Intersection of program root and host-ceiling root (§15 rule)."""
    ceil_root, _ = _bridge_ceiling()
    pr = os.path.realpath(prog_root)
    if ceil_root is None:
        return pr
    cr = os.path.realpath(ceil_root)
    if pr == cr or pr.startswith(_hand_prefix(cr)):
        return pr
    if cr.startswith(_hand_prefix(pr)):
        return cr
    raise OlaError(
        f"BRIDGE REFUSED: bridge root '{prog_root}' and the host "
        f"ceiling root '{ceil_root}' do not overlap — the effective "
        f"policy is their intersection, which is empty (refused by "
        f"host ceiling)")

def _bridge_file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _bridge_fd_sha(fd):
    """SHA-256 of an open descriptor's bytes, read from the
    descriptor itself (credibility program item 3)."""
    h = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    for chunk in iter(lambda: os.read(fd, 65536), b""):
        h.update(chunk)
    os.lseek(fd, 0, os.SEEK_SET)
    return h.hexdigest()

def _bridge_detail(engine, engine_path, engine_sha, argv, cwd,
                   exit_code, inputs, outputs, out_h, err_h,
                   excerpt_n, stdout):
    base = (f"bridge run engine={engine} engine_sha256={engine_sha} "
            f"engine_path={engine_path} argv={json.dumps(argv)} "
            f"cwd={cwd} exit={exit_code} "
            f"inputs={json.dumps(inputs)} outputs={json.dumps(outputs)} "
            f"stdout=sha256:{out_h} stderr=sha256:{err_h}")
    if excerpt_n and excerpt_n > 0:
        base += (f" excerpt declared {excerpt_n}: "
                 f"{json.dumps(stdout[:excerpt_n])}")
    else:
        base += " excerpt none"
    return base

def _bridge_fact(rec):
    return {"exit": rec["exit"], "stdout": rec["stdout"],
            "stderr": rec["stderr"], "ok": rec["exit"] == 0,
            "wall_ms": rec["wall_ms"],
            "engine_sha256": rec["engine_sha256"],
            "inputs": rec["inputs"], "outputs": rec["outputs"]}

def _builtin_bridge_run(args):
    if len(args) != 4:
        raise OlaError(
            "BRIDGE REFUSED: bridge_run takes an engine name, an argv "
            "list, an inputs list and an outputs list — "
            "bridge_run(\"train\", [\"data.csv\"], [\"data.csv\"], "
            "[\"model.json\"])")
    _need("bridge", "bridge_run")
    engine, argv, inputs, outputs = args
    if not isinstance(engine, str) or not engine:
        raise OlaError(
            "BRIDGE REFUSED: bridge_run's engine name must be text — "
            "the engine is testified, so it must be data")
    for label, lst in (("argv", argv), ("inputs", inputs),
                       ("outputs", outputs)):
        if not isinstance(lst, list) \
                or not all(isinstance(x, str) for x in lst):
            raise OlaError(
                f"BRIDGE REFUSED: bridge_run's {label} must be a list "
                f"of text — the run is testified, so it must be data")
    pol = RUNTIME.get("bridge_policy") or {"root": None, "engines": {}, "excerpt": 0}
    excerpt_n = pol.get("excerpt") or 0
    # ---- replay: answer from the record, engine absent -----------
    e = _replay_take("bridge_run")
    if e is not None:
        data_str = _replay_data(e, "bridge result")
        try:
            rec = json.loads(data_str)
            out_h = hashlib.sha256(rec["stdout"].encode()).hexdigest()
            err_h = hashlib.sha256(rec["stderr"].encode()).hexdigest()
        except Exception:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the recorded bridge "
                f"data is not a bridge result record — replay data was tampered")
        if out_h != rec.get("stdout_sha256") or err_h != rec.get("stderr_sha256"):
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: bridge replay data "
                f"hash mismatch — the recorded stdout/stderr do not hash "
                f"to the hashes sealed in the bridge receipt data "
                f"(stdout sha256:{rec.get('stdout_sha256')}); replay data was tampered")
        if rec.get("engine") != engine or rec.get("argv") != argv:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the record says "
                f"bridge engine {rec.get('engine')} argv {rec.get('argv')} "
                f"but the program now does engine {engine} argv {argv}")
        detail = _bridge_detail(
            rec["engine"], rec["engine_path"], rec["engine_sha256"],
            rec["argv"], rec["cwd"], rec["exit"], rec["inputs"],
            rec["outputs"], out_h, err_h,
            excerpt_n if rec.get("excerpt_declared") else 0,
            rec["stdout"])
        _replay_expect(e, detail)
        receipt("power", detail, data_str)
        missing = [o["path"] for o in rec["outputs"]
                   if o.get("sha256") is None]
        if missing:
            raise OlaError(
                f"BRIDGE REFUSED: bridge engine '{engine}' did not "
                f"produce declared output '{missing[0]}' (the run is "
                f"sealed in the receipt; the missing output is a fact "
                f"about the run)")
        return _bridge_fact(rec)
    if _checking():
        return {"exit": 0, "stdout": "", "stderr": "", "ok": True,
                "wall_ms": 0, "engine_sha256": "",
                "inputs": [{"path": p, "sha256": ""} for p in inputs],
                "outputs": [{"path": p, "sha256": ""} for p in outputs]}
    # ---- program policy -------------------------------------------
    if not pol.get("root"):
        raise OlaError(
            "BRIDGE REFUSED: bridge_run but the program declares no "
            "'bridge root \"<path>\"' — the bridge has no root to be "
            "bounded by (refused by program policy)")
    if not pol.get("engines"):
        raise OlaError(
            "BRIDGE REFUSED: bridge_run but the program declares no "
            "'bridge engine \"<name>\" \"<path>\"' — no engine is "
            "declared (refused by program policy)")
    if engine not in pol["engines"]:
        raise OlaError(
            f"BRIDGE REFUSED: bridge_run engine '{engine}' is not "
            f"declared — the program policy declares: "
            f"{', '.join(sorted(pol['engines']))} (refused by program "
            f"policy; nothing executed)")
    _ceil_root, ceil_allow = _bridge_ceiling()
    if ceil_allow is not None and engine not in ceil_allow:
        raise OlaError(
            f"BRIDGE REFUSED: bridge_run engine '{engine}' is declared "
            f"by the program but not by the host ceiling "
            f"ERI_BRIDGE_ALLOW ({', '.join(ceil_allow) or '(none)'}) — "
            f"a ceiling may only narrow (refused by host ceiling; "
            f"nothing executed)")
    eff_root = _bridge_effective_root(pol["root"])
    cwd_res = eff_root
    # engine artifact: declared path resolves inside the effective
    # root (relative spellings resolve against the declared root);
    # its SHA-256 is the engine identity
    decl_path = pol["engines"][engine]
    cand = decl_path if os.path.isabs(decl_path) \
        else os.path.join(pol["root"], decl_path)
    engine_res = os.path.realpath(cand)
    if not _hand_inside(engine_res, eff_root):
        raise OlaError(
            f"BRIDGE REFUSED: bridge engine '{engine}' artifact "
            f"'{decl_path}' resolves to {engine_res}, outside the "
            f"bridge root {eff_root} (refused by program policy; "
            f"nothing executed)")
    if not os.path.isfile(engine_res):
        raise OlaError(
            f"BRIDGE REFUSED: bridge engine '{engine}' artifact "
            f"'{decl_path}' does not exist (nothing executed)")
    if not os.access(engine_res, os.X_OK):
        raise OlaError(
            f"BRIDGE REFUSED: bridge engine '{engine}' artifact "
            f"'{decl_path}' is not executable (nothing executed)")
    # Engine identity (credibility program item 3, closing
    # review finding F2): open the artifact ONCE, hash the
    # descriptor, and execute the descriptor — never re-open
    # by path. The earlier shape hashed one open and exec'd a
    # second, so a concurrent atomic swap of the artifact
    # could seal one engine's hash over another engine's
    # output (27 of 60 raced receipts in the review's
    # battery). With the descriptor held, the bytes hashed
    # are the bytes that run — or the run refuses before
    # anything executes.
    try:
        _engine_fd = os.open(engine_res, os.O_RDONLY)
    except OSError as ex:
        raise OlaError(
            f"BRIDGE REFUSED: bridge engine '{engine}' artifact "
            f"'{decl_path}' cannot be opened: "
            f"{ex.strerror or ex} (nothing executed)")
    try:
        engine_sha = _bridge_fd_sha(_engine_fd)
    except Exception:
        os.close(_engine_fd)
        raise
    # argv tokens resolve inside the root, judged by resolution,
    # not spelling (the Hand rule, F1's fix applied here too)
    _judge_argv_tokens(
        argv, cwd_res, eff_root,
        lambda tok: (f"BRIDGE REFUSED: bridge argument '{tok}' "
                     f"resolves outside the bridge root "
                     f"{eff_root} (refused by program policy; "
                     f"nothing executed)"))
    def _resolve(p):
        return os.path.realpath(
            p if os.path.isabs(p) else os.path.join(cwd_res, p))
    # inputs hashed BEFORE the run; a missing input faults pre-run
    in_recs = []
    for p in inputs:
        rp = _resolve(p)
        if not _hand_inside(rp, eff_root):
            raise OlaError(
                f"BRIDGE REFUSED: bridge input '{p}' resolves outside "
                f"the bridge root {eff_root} (refused by program "
                f"policy; nothing executed)")
        if not os.path.isfile(rp):
            raise OlaError(
                f"BRIDGE REFUSED: bridge input '{p}' does not exist — "
                f"inputs are hashed before the run (nothing executed)")
        in_recs.append({"path": p, "sha256": _bridge_file_sha(rp)})
    out_paths = []
    for p in outputs:
        rp = _resolve(p)
        if not _hand_inside(rp, eff_root):
            raise OlaError(
                f"BRIDGE REFUSED: bridge output '{p}' resolves outside "
                f"the bridge root {eff_root} (refused by program "
                f"policy; nothing executed)")
        out_paths.append(rp)
    _spend("bridge", 1)
    t0 = _time.monotonic()
    _fd_path = f"/proc/self/fd/{_engine_fd}"
    try:
        if os.path.exists(_fd_path):
            # argv[0] stays the resolved artifact path — the
            # name the testimony gives the engine; the file the
            # kernel executes is the descriptor itself, whose
            # bytes were hashed above.
            proc = _subprocess.run([engine_res] + list(argv),
                                   executable=_fd_path,
                                   pass_fds=(_engine_fd,),
                                   cwd=cwd_res,
                                   capture_output=True, text=True,
                                   timeout=120)
        else:
            # No /proc on this host: execute a private copy of
            # the hashed bytes, sealed inside the effective
            # root and removed after the run — the executed
            # bytes are still exactly the hashed bytes.
            _tmp = None
            try:
                _fd2, _tmp = _tempfile.mkstemp(
                    prefix=".eri-engine-", dir=eff_root)
                with os.fdopen(_fd2, "wb") as _tf:
                    os.lseek(_engine_fd, 0, os.SEEK_SET)
                    for chunk in iter(
                            lambda: os.read(_engine_fd, 65536), b""):
                        _tf.write(chunk)
                os.chmod(_tmp, 0o700)
                proc = _subprocess.run([engine_res] + list(argv),
                                       executable=_tmp,
                                       cwd=cwd_res,
                                       capture_output=True,
                                       text=True, timeout=120)
            finally:
                if _tmp is not None and os.path.exists(_tmp):
                    os.unlink(_tmp)
    except Exception as ex:
        raise OlaError(f"BRIDGE REFUSED: bridge engine '{engine}' failed to run: {ex}")
    finally:
        os.close(_engine_fd)
    wall_ms = int(round((_time.monotonic() - t0) * 1000))
    stdout, stderr, exit_code = proc.stdout, proc.stderr, proc.returncode
    out_h = hashlib.sha256(stdout.encode()).hexdigest()
    err_h = hashlib.sha256(stderr.encode()).hexdigest()
    # outputs hashed AFTER the run; a missing declared output is
    # sealed as sha256 null, then the verb faults by name (below)
    out_recs = []
    missing = []
    for p, rp in zip(outputs, out_paths):
        if os.path.isfile(rp):
            out_recs.append({"path": p, "sha256": _bridge_file_sha(rp)})
        else:
            out_recs.append({"path": p, "sha256": None})
            missing.append(p)
    excerpt_declared = bool(excerpt_n and excerpt_n > 0)
    rec = {"engine": engine, "engine_path": engine_res,
           "engine_sha256": engine_sha, "argv": list(argv),
           "cwd": cwd_res, "inputs": in_recs, "outputs": out_recs,
           "exit": exit_code, "stdout": stdout, "stderr": stderr,
           "stdout_sha256": out_h, "stderr_sha256": err_h,
           "wall_ms": wall_ms,
           "excerpt_declared": excerpt_declared,
           "excerpt_chars": int(excerpt_n) if excerpt_declared else 0}
    data_str = json.dumps(rec, sort_keys=True)
    detail = _bridge_detail(engine, engine_res, engine_sha, list(argv),
                            cwd_res, exit_code, in_recs, out_recs,
                            out_h, err_h,
                            int(excerpt_n) if excerpt_declared else 0,
                            stdout)
    receipt("power", detail, data_str)
    if missing:
        raise OlaError(
            f"BRIDGE REFUSED: bridge engine '{engine}' did not produce "
            f"declared output '{missing[0]}' (the run is sealed in the "
            f"receipt; the missing output is a fact about the run)")
    return _bridge_fact(rec)

# ------------------------------------------------- host bridge (SPEC §14)
# The declared FFI: a program may call functions that live in
# the HOST (the program embedding Eri), but only functions
# DECLARED in a host manifest — a sidecar JSON file named
# `<program>.host.json` beside the program (or named outright
# by --host-manifest / ERI_HOST_MANIFEST). The manifest is a
# declaration, never an implementation: Eri invents no host
# function. Implementations register out-of-band (--host-module
# / --host-answers, or ERI_HOST_MODULE / ERI_HOST_ANSWERS).
# Every call needs `grant host`, is charged 1 against
# `budget host` when one is declared, and seals a power receipt
# whose detail names the function and its canonical arguments
# plus the SHA-256 of the result, and whose `data` carries the
# result itself (canonical JSON, sorted keys) — so replay
# answers from testimony with NO host registered and reproduces
# the chain exactly. The position on size/privacy is §14's:
# testimony is the record, and a host result a program cannot
# afford to testify does not belong behind host_call.

HOST_SHAPES = {"number", "text", "bool", "list", "record",
               "anything", "nothing"}


def _host_shape_ok(v, shape):
    if shape == "anything":
        return True
    if shape == "number":
        return _is_number(v)
    if shape == "text":
        return isinstance(v, str)
    if shape == "bool":
        return isinstance(v, bool)
    if shape == "list":
        return isinstance(v, list)
    if shape == "record":
        return isinstance(v, dict)
    if shape == "nothing":
        return v is None
    return False


def _host_shape_name(v):
    if v is None:
        return "nothing"
    if isinstance(v, bool):
        return "bool"
    if _is_number(v):
        return "number"
    if isinstance(v, str):
        return "text"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "record"
    return type(v).__name__


def _host_dummy(shape):
    return {"number": 0, "text": "", "bool": False, "list": [],
            "record": {}, "anything": None, "nothing": None}.get(
                shape)


def parse_host_manifest(obj, src):
    """Validate a decoded host manifest; return the declaration
    table {name: {"args": [...], "returns": shape}}. Any defect
    is HOST REFUSED, naming the manifest — a manifest that
    cannot be read cannot declare anything."""
    if not isinstance(obj, dict):
        raise OlaError(
            f"HOST REFUSED: the host manifest {src} is not a "
            f"JSON object mapping function names to declarations")
    out = {}
    for name, decl in obj.items():
        if not isinstance(decl, dict) \
                or not isinstance(decl.get("args"), list) \
                or decl.get("returns") not in HOST_SHAPES \
                or any(a not in HOST_SHAPES for a in decl["args"]):
            raise OlaError(
                f"HOST REFUSED: the host manifest {src} declares "
                f"'{name}' badly — a declaration is "
                f"'args': [<shape>, ...] plus 'returns': <shape>, "
                f"with shapes from: {', '.join(sorted(HOST_SHAPES))}")
        out[name] = {"args": list(decl["args"]),
                     "returns": decl["returns"]}
    return out


def load_host_manifest_file(path):
    try:
        with open(path) as f:
            obj = json.load(f)
    except OSError as e:
        raise OlaError(
            f"HOST REFUSED: cannot read the host manifest "
            f"{path}: {e.strerror or e}")
    except json.JSONDecodeError as e:
        raise OlaError(
            f"HOST REFUSED: the host manifest {path} is not "
            f"valid JSON ({e})")
    return parse_host_manifest(obj, path)


def host_manifest_for(program_path, explicit=None):
    """Resolve the manifest path for a program: an explicit
    --host-manifest wins, then ERI_HOST_MANIFEST, then the
    sidecar `<program>.host.json`. Returns None when no
    manifest is named or present."""
    if explicit:
        return explicit
    env = os.environ.get("ERI_HOST_MANIFEST")
    if env:
        return env
    cand = program_path + ".host.json"
    return cand if os.path.exists(cand) else None


HOST_REGISTRATION_FORM = "eri-host-registration-1"


def _host_registration_refused(reason, module_path):
    """The §4.4 refusal (REPAIR-HOST-REGISTRATION-001):
    named, reasoned, and stating the fact the pre-repair
    capsule refusal omitted — the module was NOT imported
    and none of its code ran."""
    return OlaError(
        f"HOST_REGISTRATION_REFUSED — the host module "
        f"{module_path} {reason}; it was NOT imported and "
        f"none of its code ran (REPAIR-HOST-REGISTRATION-001, "
        f"threat model eri-capsule-tm-3)")


def _screen_host_module(module_path, registration_path=None):
    """Pre-registration screening (§4.4): decide, BEFORE
    any import, whether the presented host module is
    registered. Returns the screening record for
    RUNTIME["host_registration"]:

      {"form": "placement", "path", "sha256"} — the
        module's resolved path stands inside the
        toolchain's own tree; placement is registration.
      {"form": "record", "path", "sha256",
       "record_path", "record_sha256"} — a registration
        record presented out-of-band names the module's
        identity (resolved path + SHA-256 of its bytes).

    Returns None in exactly one case: an in-tree module
    that cannot be read — placement admits it and the
    shipped load path's own HOST REFUSED names the
    failure, as before this repair. Every other failure
    refuses by name (HOST_REGISTRATION_REFUSED).
    Reading the module's bytes to hash them is not
    importing it; this function executes no module code.
    """
    tdir = os.path.realpath(
        os.path.dirname(os.path.abspath(__file__)))
    mp = os.path.realpath(module_path)
    try:
        with open(mp, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        digest = None
    if mp.startswith(tdir + os.sep):
        if digest is None:
            return None
        return {"form": "placement", "path": mp,
                "sha256": digest}
    if digest is None:
        raise _host_registration_refused(
            "cannot be read, so no registration can be "
            "checked against its bytes", module_path)
    if not registration_path:
        raise _host_registration_refused(
            "is not registered: it stands outside the "
            "toolchain's own tree and no registration "
            "record was presented to this run "
            "(--host-registration / ERI_HOST_REGISTRATION)",
            module_path)
    rp = os.path.realpath(registration_path)
    try:
        with open(rp, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise _host_registration_refused(
            f"is not registered: the registration record "
            f"{registration_path} cannot be read ({e})",
            module_path)
    try:
        rec = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise _host_registration_refused(
            f"is not registered: the record "
            f"{registration_path} is not JSON, so it is "
            f"not a registration record (form "
            f"{HOST_REGISTRATION_FORM})", module_path)
    if not isinstance(rec, dict) \
            or rec.get("form") != HOST_REGISTRATION_FORM \
            or not isinstance(rec.get("modules"), list):
        raise _host_registration_refused(
            f"is not registered: the record "
            f"{registration_path} does not carry the form "
            f"{HOST_REGISTRATION_FORM}", module_path)
    for entry in rec["modules"]:
        if isinstance(entry, dict) and entry.get("path") \
                and os.path.realpath(str(entry["path"])) == mp:
            if entry.get("sha256") == digest:
                return {"form": "record", "path": mp,
                        "sha256": digest, "record_path": rp,
                        "record_sha256": hashlib.sha256(
                            raw).hexdigest()}
            raise _host_registration_refused(
                f"is registered under a different digest: "
                f"the record names sha256 "
                f"{entry.get('sha256')} for it, but its "
                f"current bytes hash to {digest} — its "
                f"bytes changed after registration",
                module_path)
    raise _host_registration_refused(
        f"is not registered: the record "
        f"{registration_path} carries no entry for it",
        module_path)


def _host_register_cli(rest, host_flags):
    """`eri host register MODULE [--record PATH]` — the
    host operator's registration act (§4.4). Computes the
    module's identity and writes or updates its entry in
    the registration record; with no record named, prints
    the entry as JSON for the operator to place. This
    path reads the module's bytes; it never imports it.
    """
    if len(rest) < 2 or rest[0] != "register":
        print("usage: eri host register <module> "
              "[--record PATH]", file=sys.stderr)
        return 1
    module = rest[1]
    record_path = host_flags.get("registration") \
        or os.environ.get("ERI_HOST_REGISTRATION")
    if "--record" in rest:
        i = rest.index("--record")
        if i + 1 >= len(rest):
            print("usage: --record needs a path",
                  file=sys.stderr)
            return 1
        record_path = rest[i + 1]
    mp = os.path.realpath(module)
    try:
        with open(mp, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
    except OSError as e:
        print(f"eri host register: cannot read the host "
              f"module {module} ({e})", file=sys.stderr)
        return 1
    entry = {"path": mp, "sha256": digest}
    if not record_path:
        print(json.dumps(entry, indent=2))
        return 0
    rec = {"form": HOST_REGISTRATION_FORM, "modules": []}
    if os.path.exists(record_path):
        try:
            with open(record_path) as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        if not (isinstance(old, dict)
                and old.get("form") == HOST_REGISTRATION_FORM
                and isinstance(old.get("modules"), list)):
            print(f"eri host register: the existing record "
                  f"{record_path} is not readable as "
                  f"{HOST_REGISTRATION_FORM}; refusing to "
                  f"overwrite it", file=sys.stderr)
            return 1
        rec = old
    rec["modules"] = [
        e for e in rec["modules"]
        if not (isinstance(e, dict) and e.get("path")
                and os.path.realpath(str(e["path"])) == mp)]
    rec["modules"].append(entry)
    with open(record_path, "w") as f:
        json.dump(rec, f, indent=2)
        f.write("\n")
    print(f"registered {mp} (sha256 {digest}) "
          f"in {record_path}")
    return 0


def _load_host_table(module_path=None, answers_path=None,
                     registration_path=None):
    """Build the registered host table {name: callable} from
    out-of-band registrations. A module contributes its HOST
    dict, else its public callables. An answers file maps a
    name to a constant result, or to {"queue": [...]} consumed
    in call order. Eri itself supplies NO implementation.
    A presented module is screened against its §4.4
    registration (REPAIR-HOST-REGISTRATION-001) BEFORE it
    is imported — this is the loader's only host-module
    import, and no code path reaches it unscreened."""
    table = {}
    module_path = module_path or os.environ.get("ERI_HOST_MODULE")
    answers_path = answers_path \
        or os.environ.get("ERI_HOST_ANSWERS")
    registration_path = registration_path \
        or os.environ.get("ERI_HOST_REGISTRATION")
    if module_path:
        reg = _screen_host_module(module_path,
                                  registration_path)
        if reg is not None:
            RUNTIME["host_registration"] = reg
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "eri_host_module", module_path)
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception as e:
            raise OlaError(
                f"HOST REFUSED: the host module {module_path} "
                f"failed to load ({type(e).__name__}: {e})")
        host = getattr(mod, "HOST", None)
        if isinstance(host, dict):
            table.update(host)
        else:
            for k, v in vars(mod).items():
                if not k.startswith("_") and callable(v):
                    table[k] = v
    if answers_path:
        try:
            with open(answers_path) as f:
                answers = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            raise OlaError(
                f"HOST REFUSED: cannot read the host answers "
                f"file {answers_path} ({e})")
        for name, spec_v in answers.items():
            if isinstance(spec_v, dict) and "queue" in spec_v:
                queue = list(spec_v["queue"])

                def _queued(_q=queue, _n=name):
                    if not _q:
                        raise OlaError(
                            f"HOST REFUSED: the host answers "
                            f"file ran out of recorded answers "
                            f"for '{_n}'")
                    return _q.pop(0)
                table[name] = _queued
            else:
                table[name] = (lambda v: lambda *a: v)(spec_v)
    return table


def _host_detail(name, args, data):
    return (f"host {name}({', '.join(fmt(a) for a in args)}) "
            f"-> sha256:"
            f"{hashlib.sha256(data.encode()).hexdigest()}")


def _builtin_host_call(args):
    if not args or not isinstance(args[0], str):
        raise OlaError(
            "HOST REFUSED: host_call needs the host function's "
            "name (text) as its first argument — "
            "host_call(\"double\", 21)")
    name, rest = args[0], list(args[1:])
    _need("host", "host_call")
    e = _replay_take("host_call")
    if e is not None:
        # replay answers from testimony alone: no manifest, no
        # host table, no host — the recorded result IS the answer
        data = _replay_data(e, "host result")
        detail = _host_detail(name, rest, data)
        _replay_expect(e, detail)
        receipt("power", detail, data)
        return json.loads(data)
    manifest = RUNTIME.get("host_manifest")
    if manifest is None:
        raise OlaError(
            f"HOST REFUSED: host_call('{name}', ...) but the "
            f"program has no host manifest — declare '{name}' "
            f"in a sidecar '<program>.host.json' (or pass "
            f"--host-manifest PATH); an undeclared host function "
            f"is never called")
    decl = manifest.get(name)
    if decl is None:
        raise OlaError(
            f"HOST REFUSED: host function '{name}' is not "
            f"declared in the host manifest "
            f"({RUNTIME.get('host_manifest_src') or 'manifest'}) "
            f"— declared: "
            f"{', '.join(sorted(manifest)) or '(none)'}")
    if len(rest) != len(decl["args"]):
        raise OlaError(
            f"HOST REFUSED: host function '{name}' takes "
            f"{len(decl['args'])} argument(s) per the manifest, "
            f"got {len(rest)}")
    for i, (v, shape) in enumerate(zip(rest, decl["args"]), 1):
        if not _host_shape_ok(v, shape):
            raise OlaError(
                f"HOST REFUSED: host function '{name}' argument "
                f"{i} must be {shape} per the manifest, got "
                f"{_host_shape_name(v)} ({fmt(v)})")
    if _checking():
        # inert in check mode, like every power: shaped like
        # the real thing, touching nothing (SPEC §10)
        return _host_dummy(decl["returns"])
    _spend("host", 1)
    fn = (RUNTIME.get("host_table") or {}).get(name)
    if fn is None:
        raise OlaError(
            f"HOST REFUSED: host function '{name}' is declared "
            f"in the manifest but no host registered it — the "
            f"host supplies implementations out-of-band "
            f"(--host-module / --host-answers); Eri invents none")
    try:
        result = fn(*rest)
    except OlaError:
        raise
    except Exception as ex:
        raise OlaError(
            f"HOST REFUSED: host function '{name}' raised "
            f"{type(ex).__name__}: {ex}")
    if not _host_shape_ok(result, decl["returns"]):
        raise OlaError(
            f"HOST REFUSED: host function '{name}' returned "
            f"{_host_shape_name(result)} ({fmt(result)}), but "
            f"the manifest declares it returns "
            f"{decl['returns']}")
    try:
        data = json.dumps(result, sort_keys=True)
    except (TypeError, ValueError):
        raise OlaError(
            f"HOST REFUSED: host function '{name}' returned a "
            f"value testimony cannot carry (not JSON-shaped) — "
            f"host results must be number/text/bool/list/record")
    detail = _host_detail(name, rest, data)
    receipt("power", detail, data)
    return result


def _builtin_read_file(args):
    _need("files", "read_file")
    _spend("files", 1)
    e = _replay_take("read_file")
    if e is not None:
        content = _replay_data(e, "file content")
        _replay_expect(e, f"read_file {args[0]} ({len(content)} chars)")
        receipt("power", e["detail"], content)
        return content
    try:
        with open(args[0]) as f:
            content = f.read()
    except OSError as ex:
        raise OlaError(f"cannot read '{args[0]}': {ex.strerror or ex}")
    receipt("power", f"read_file {args[0]} ({len(content)} chars)",
            content)
    return content

def _builtin_write_file(args):
    _need("files", "write_file")
    path, content = args
    text = str(content)
    if _checking():
        return len(text)
    _spend("files", 1)
    e = _replay_take("write_file")
    if e is not None:
        # testified, not repeated: the world is not touched twice
        _replay_expect(e, f"write_file {path} ({len(text)} chars)")
        recorded = _replay_data(e, "written content")
        if recorded != text:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the program now "
                f"writes different content to {path} than it recorded")
        receipt("power", e["detail"], text)
        return len(text)
    # capsule mode: writes into the capsule are refused by
    # name (REPAIR-INVENTORY-003, coverage path 7)
    _capsule_refuse_write(path)
    if RUNTIME["atomic_stack"]:
        frame = RUNTIME["atomic_stack"][-1]
        if path not in frame["files"]:
            if os.path.exists(path):
                with open(path) as f:
                    frame["files"][path] = f.read()
            else:
                frame["files"][path] = None
    try:
        with open(path, "w") as f:
            f.write(text)
    except OSError as ex:
        raise OlaError(f"cannot write '{path}': {ex.strerror or ex}")
    receipt("power", f"write_file {path} ({len(text)} chars)", text)
    return len(text)

def _builtin_fetch(args):
    _need("net", "fetch")
    _spend("net", 1)
    e = _replay_take("fetch")
    if e is not None:
        content = _replay_data(e, "fetched content")
        _replay_expect(e, f"fetch {args[0]} ({len(content)} chars)")
        receipt("power", e["detail"], content)
        return content
    import urllib.request, urllib.error
    req = urllib.request.Request(args[0],
                                 headers={"User-Agent": "Ola/0.3"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            content = r.read(200_000).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as ex:
        raise OlaError(f"fetch failed for '{args[0]}': {ex}")
    receipt("power", f"fetch {args[0]} ({len(content)} chars)", content)
    return content

# ------------------------------------------------- the Watch (v1.12)
# A program that works on a real machine must be able to LOOK at
# the world and say what it saw: fetch() brings back a page's
# words, but a watcher needs the facts around the words — did
# anything answer, what status did it give, how long did it
# take — and a way to raise its hand that outlives the run.
# Three verbs, each scoped as narrowly as the powers allow:
#
#   probe(url)      (grant net)   — the facts of one reach:
#                   {url, ok, status, ms, error}. A sick server
#                   (503) is a FACT here, not an exception — the
#                   watcher must be able to testify "it answered
#                   and it is ill", so only a total silence gives
#                   status 0. The timing rides in the receipt's
#                   captured data, never in its detail: two honest
#                   runs take different milliseconds, and replay
#                   must still reproduce the chain byte-for-byte.
#   stat_file(path) (grant files) — a file's metadata, read-only:
#                   {path, exists, size, modified}. Judging a
#                   backup starts with looking at it; this is the
#                   look, and it cannot touch what it measures.
#   alert(text)     (grant alert) — raise a hand: seals a receipt
#                   of its own kind ('alert') into the chain AND
#                   raises the program's flag file — one artifact,
#                   at one place (OLA_ALERT_FILE, else
#                   ola.alert.json beside the program), written by
#                   the runtime the way the receipts themselves
#                   are. The power reaches nothing else: no other
#                   file, no network, no message to anyone. A
#                   later run of the same program that finishes
#                   clean with no alert lowers the flag again —
#                   the flag always states the latest completed
#                   look. In check mode alert is inert; under
#                   replay the receipt re-seals and the flag is
#                   not raised twice.

def _alert_flag_path(base_dir):
    return os.environ.get("OLA_ALERT_FILE") or \
        os.path.join(base_dir or ".", "ola.alert.json")

def _builtin_probe(args):
    _need("net", "probe")
    url = args[0]
    if not isinstance(url, str):
        raise OlaError(f"probe expects a URL (text), got {fmt(url)}")
    if _checking():
        # a check touches nothing — shaped like the real thing
        return {"url": url, "ok": True, "status": 200, "ms": 0,
                "error": ""}
    _spend("net", 1)
    e = _replay_take("probe")
    if e is not None:
        rec = json.loads(_replay_data(e, "probe result"))
        _replay_expect(e, f"probe {url} -> {rec['status']}")
        receipt("power", e["detail"], e["data"])
        return rec
    import http.client, urllib.request, urllib.error
    req = urllib.request.Request(
        url, headers={"User-Agent": "Ola/1.12 (the watch)"})
    started = time.monotonic()
    status, error = 0, ""
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read(65536)
            status = r.status
    except urllib.error.HTTPError as ex:
        # an HTTP error is still an answer — the server testified
        status = ex.code
    except (urllib.error.URLError, OSError,
            http.client.HTTPException) as ex:
        # a transport failure is a fact too — including a body
        # cut short mid-read (IncompleteRead is an HTTPException,
        # not an OSError; stone #25 caught it escaping on a
        # truncated chunked response, which crashed the watcher
        # instead of letting it testify DOWN)
        error = str(getattr(ex, "reason", ex))
    ms = int(round((time.monotonic() - started) * 1000))
    rec = {"url": url, "ok": status > 0, "status": status,
           "ms": ms, "error": error}
    receipt("power", f"probe {url} -> {status}",
            json.dumps(rec, sort_keys=True))
    return rec

# --------------------------------------------- channels + TLS (v1.25)
# Stone #35: two designs land here.
#
# TLS TRUST (designed, Front A): every TLS verb verifies by
# default — system roots, hostname checked, expiry checked
# (tls_trust: "system", the default). The ONLY other value is
# tls_trust: "insecure_UNSAFE", which builds an unverified
# context (no hostname check, CERT_NONE). The word UNSAFE is
# part of the value a program must write, part of the receipt
# data, and part of the receipt DETAIL of every call it
# affects ('[TLS INSECURE_UNSAFE: certificate NOT verified]'),
# so the choice is loud in the program, in the testimony, and
# in any report that quotes either. There is no silent path:
# an unknown tls_trust value faults by name in every verb.
# On a plain http/ws URL the option is recorded but does
# nothing — there is no TLS to mistrust.
_TLS_TRUSTS = ("system", "insecure_UNSAFE")
_TLS_LOUD = " [TLS INSECURE_UNSAFE: certificate NOT verified]"


def _tls_trust(opts, who):
    trust = opts.get("tls_trust", "system")
    if trust not in _TLS_TRUSTS:
        raise OlaError(
            f"{who} tls_trust must be \"system\" (verify, the "
            f"default) or \"insecure_UNSAFE\" (do not verify — "
            f"unsafe, and named so), got {fmt(trust)}")
    return trust


def _tls_context(trust):
    import ssl as _ssl
    if trust == "insecure_UNSAFE":
        ctx = _ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = _ssl.CERT_NONE
        return ctx
    return _ssl.create_default_context()


def _tls_suffix(trust, scheme):
    return _TLS_LOUD if (trust == "insecure_UNSAFE"
                         and scheme in ("https", "wss")) else ""


class Channel:
    """A live WebSocket channel (stone #35, Front B) — a NEW
    value kind, not a record with a socket smuggled inside it
    (the smuggling stone #32 refused, refused still). A
    channel is a HANDLE: it prints as what it is
    (<channel #1 ws://… (open)>), type_of() answers
    "channel", it cannot be sent as JSON, compared as data,
    or stored in a shape, and copying the binding copies the
    handle — two names, one channel, exactly like two names
    for one list. The runtime keeps a registry
    (RUNTIME["channels"]: id -> Channel) so a run's live
    resources are enumerable and are all closed at run end.
    A channel's life is testified per operation (see the
    ws_* verbs below), charged per operation against
    budget net, and REPLAY REFUSES it by name: a live
    channel answers the present, and a recorded run has no
    present to answer (serve's rule, stone #29)."""
    __slots__ = ("id", "url", "sock", "closed", "tls_trust",
                 "timeout_ms", "check_only")

    def __init__(self, cid, url, sock, tls_trust, timeout_ms,
                 check_only=False):
        self.id, self.url, self.sock = cid, url, sock
        self.closed = False
        self.tls_trust, self.timeout_ms = tls_trust, timeout_ms
        self.check_only = check_only


def _new_channel(url, sock, tls_trust, timeout_ms,
                 check_only=False):
    RUNTIME["chan_seq"] = RUNTIME.get("chan_seq", 0) + 1
    ch = Channel(RUNTIME["chan_seq"], url, sock, tls_trust,
                 timeout_ms, check_only)
    RUNTIME.setdefault("channels", {})[ch.id] = ch
    return ch


def _need_channel(v, who):
    if not isinstance(v, Channel):
        raise OlaError(
            f"{who} needs a channel — a value from "
            f"ws_connect() — got {_type_name(v)}; a channel "
            f"is a live handle, not data that can be built "
            f"by hand")
    return v


def _close_channel_sock(ch):
    if ch.sock is not None:
        try:
            ch.sock.close()
        except OSError:
            pass
        ch.sock = None


# --------------------------------------------- networking (v1.22)
# Stone #32: a real HTTP client. fetch() brings back a page's
# text and probe() brings back the facts of one reach; neither
# can speak to an API. http_fetch(method, url[, options]) can:
#
#   http_fetch("GET", url)
#   http_fetch("POST", url, {json: {name: "x"}, headers: {...},
#                            timeout_ms: 5000, follow: true})
#
# It returns a FACT RECORD, never raises for a server's answer
# or a transport failure (probe's contract, inherited):
#   {url, ok, status, ms, error, body, json, headers}
# url is the FINAL url after any redirects; ok is 2xx only;
# status 0 + a named error is total transport failure. A
# caller's own vow may still fault on those facts — that is
# the caller's law, not the verb's.
#
# Options: headers (a record of text -> text), body (text),
# json (any JSON-shaped Ola value — encoded as the body, with
# Content-Type: application/json unless a header already sets
# one; body and json together fault), timeout_ms (a positive
# number; default 15000, covering connect and each read),
# follow (bool; default true).
#
# REDIRECT POLICY: up to 10 redirects are followed when
# follow is true; 303 — and 301/302 for a non-GET/HEAD —
# re-ask as GET with no body (the browser convention 307/308
# do not share: those keep method and body). follow false, a
# redirect with no Location, or the 11th redirect returns the
# 3xx itself as a fact. Response bodies are captured to
# 200,000 bytes (fetch's cap); past it the body is truncated
# and the testimony says so.
#
# THE RECEIPT BODY DECISION (designed, stone #32): the
# receipt detail is 'http_fetch <METHOD> <url> -> <status>' —
# no bodies, no milliseconds (probe's rule: two honest runs
# differ in ms, and replay must reproduce the chain). The
# captured data carries method, urls, status, ms, error,
# response headers, and for BOTH bodies a SHA-256 hash and a
# byte length. The REQUEST body itself is NEVER sealed —
# requests carry secrets (tokens, passwords) and replay never
# re-sends one; on replay the program's request is re-hashed
# and a different request is REPLAY DIVERGED. The RESPONSE
# body IS captured (as resp_body, beside its hash), the one
# deliberate divergence from a hash-only rule, for fetch's
# own reason: a client verb whose testimony cannot reproduce
# its answer cannot replay, and the response is what the
# server chose to say to this caller — it is already in the
# program's hands in the clear. The hash lets a verifier
# check the captured body without trusting it.
_HTTP_METHODS = ("GET", "POST", "PUT", "DELETE", "HEAD",
                 "PATCH")
_HTTP_MAX_BODY = 200_000
_HTTP_MAX_REDIRECTS = 10
_HTTP_OPTIONS = ("headers", "body", "json", "timeout_ms",
                 "follow", "tls_trust")


def _eri_to_json(v, who):
    if v is None or isinstance(v, (bool, str)):
        return v
    if _is_number(v):
        return v
    if isinstance(v, list):
        return [_eri_to_json(x, who) for x in v]
    if isinstance(v, dict):
        return {str(k): _eri_to_json(x, who)
                for k, x in v.items()}
    raise OlaError(
        f"{who} cannot be sent as JSON — it is "
        f"{_type_name(v)}; JSON carries numbers, text, "
        f"bools, nothing, lists and records")


def _http_result(final_url, status, ms, error, body, parsed,
                 headers):
    return {"url": final_url,
            "ok": 200 <= status <= 299,
            "status": status, "ms": ms, "error": error,
            "body": body, "json": parsed, "headers": headers}


def _builtin_http_fetch(args):
    _need("net", "http_fetch")
    if len(args) not in (2, 3):
        raise OlaError(
            "http_fetch takes a method and a URL — "
            "http_fetch(\"GET\", url), with an optional "
            "options record as a third argument")
    method, url = args[0], args[1]
    if not isinstance(method, str) \
            or method.upper() not in _HTTP_METHODS:
        raise OlaError(
            f"http_fetch method must be one of "
            f"{', '.join(_HTTP_METHODS)} (text), got "
            f"{fmt(method)}")
    method = method.upper()
    if not isinstance(url, str):
        raise OlaError(f"http_fetch expects a URL (text), "
                       f"got {fmt(url)}")
    opts = args[2] if len(args) == 3 else {}
    if not isinstance(opts, dict):
        raise OlaError(
            f"http_fetch options must be a record "
            f"({{headers, body, json, timeout_ms, follow}}), "
            f"got {_type_name(opts)}")
    for k in opts:
        if k not in _HTTP_OPTIONS:
            raise OlaError(
                f"http_fetch has no option called '{k}' — "
                f"the options are: {', '.join(_HTTP_OPTIONS)}")
    headers = {}
    if "headers" in opts:
        if not isinstance(opts["headers"], dict):
            raise OlaError(
                "http_fetch headers must be a record of "
                "text -> text")
        for k, v in opts["headers"].items():
            if not isinstance(v, str):
                raise OlaError(
                    f"http_fetch header '{k}' must be text, "
                    f"got {fmt(v)}")
            headers[str(k)] = v
    if "body" in opts and "json" in opts:
        raise OlaError(
            "http_fetch takes a body or a json value, not "
            "both — json IS the body, encoded")
    req_body = b""
    if "json" in opts:
        req_body = json.dumps(
            _eri_to_json(opts["json"], "http_fetch's json"),
            separators=(",", ":"), ensure_ascii=False,
            sort_keys=True).encode("utf-8")
        if not any(k.lower() == "content-type" for k in headers):
            headers["Content-Type"] = "application/json"
    elif "body" in opts:
        if not isinstance(opts["body"], str):
            raise OlaError(
                f"http_fetch body must be text, got "
                f"{fmt(opts['body'])} — a value belongs in "
                f"the json option")
        req_body = opts["body"].encode("utf-8")
    timeout_ms = 15000
    if "timeout_ms" in opts:
        if not _is_number(opts["timeout_ms"]) \
                or opts["timeout_ms"] <= 0:
            raise OlaError(
                f"http_fetch timeout_ms must be a positive "
                f"number of milliseconds, got "
                f"{fmt(opts['timeout_ms'])}")
        timeout_ms = opts["timeout_ms"]
    follow = True
    if "follow" in opts:
        if not isinstance(opts["follow"], bool):
            raise OlaError(
                f"http_fetch follow must be true or false, "
                f"got {fmt(opts['follow'])}")
        follow = opts["follow"]
    tls_trust = _tls_trust(opts, "http_fetch")
    if _checking():
        # a check touches nothing — shaped like the real thing
        return _http_result(url, 200, 0, "", "", None, {})
    _spend("net", 1)
    req_sha = hashlib.sha256(req_body).hexdigest()
    e = _replay_take("http_fetch")
    if e is not None:
        data = json.loads(_replay_data(e, "http_fetch result"))
        _replay_expect(
            e, f"http_fetch {method} {url} -> {data['status']}"
               + _tls_suffix(data.get("tls_trust", "system"),
                             url.split(":", 1)[0].lower()))
        if data["method"] != method \
                or data["req_sha256"] != req_sha:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"record says the program asked "
                f"{data['method']} with request body sha256 "
                f"{data['req_sha256'][:16]}…, but it now asks "
                f"{method} with sha256 {req_sha[:16]}…")
        if data.get("tls_trust", "system") != tls_trust:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"record says tls_trust "
                f"{data.get('tls_trust', 'system')}, but the "
                f"program now asks tls_trust {tls_trust} — "
                f"the trust a call was made under is part of "
                f"what it did")
        receipt("power", e["detail"], e["data"])
        return _http_result(data["final_url"], data["status"],
                            data["ms"], data["error"],
                            data["resp_body"],
                            data["resp_json"], data["headers"])
    import http.client
    from urllib.parse import urljoin, urlsplit
    if urlsplit(url).scheme not in ("http", "https"):
        raise OlaError(
            f"http_fetch only speaks http and https, got "
            f"'{url}'")
    started = time.monotonic()
    cur_method, cur_url, cur_body, cur_headers = \
        method, url, req_body, dict(headers)
    status, error, raw, resp_headers, ctype = 0, "", b"", {}, ""
    truncated = False
    hops = 0
    while True:
        parts = urlsplit(cur_url)
        target = parts.path or "/"
        if parts.query:
            target += "?" + parts.query
        try:
            cls = http.client.HTTPSConnection \
                if parts.scheme == "https" \
                else http.client.HTTPConnection
            kw = {"timeout": timeout_ms / 1000.0}
            if parts.scheme == "https":
                kw["context"] = _tls_context(tls_trust)
            conn = cls(parts.hostname, parts.port, **kw)
            try:
                conn.request(
                    cur_method, target,
                    body=cur_body if cur_body else None,
                    headers=cur_headers)
                resp = conn.getresponse()
                status = resp.status
                resp_headers = {}
                for k, v in resp.getheaders():
                    lk = k.lower()
                    resp_headers[lk] = (
                        resp_headers[lk] + ", " + v
                        if lk in resp_headers else v)
                ctype = resp_headers.get("content-type", "")
                raw = resp.read(_HTTP_MAX_BODY + 1)
            finally:
                conn.close()
        except (OSError, http.client.HTTPException,
                ValueError) as ex:
            # testify the reason, not just its code: an SSL
            # failure's .reason is the bare verify code
            # (CERTIFICATE_VERIFY_FAILED) while its str
            # carries the judged fact ("certificate has
            # expired", "self signed certificate") — the
            # record names the fact (step 3, prove_https h5)
            reason = getattr(ex, "reason", None)
            error = str(reason) if reason is not None \
                else str(ex)
            detail = str(ex)
            if reason is not None and detail \
                    and str(reason) in detail \
                    and len(detail) > len(error):
                error = detail
            status, error, raw, resp_headers = \
                0, error, b"", {}
            break
        truncated = len(raw) > _HTTP_MAX_BODY
        if truncated:
            raw = raw[:_HTTP_MAX_BODY]
        location = resp_headers.get("location")
        if follow and location and status in (301, 302, 303,
                                              307, 308) \
                and hops < _HTTP_MAX_REDIRECTS:
            hops += 1
            if status == 303 or (status in (301, 302)
                                 and cur_method not in
                                 ("GET", "HEAD")):
                cur_method, cur_body = "GET", b""
                cur_headers = {
                    k: v for k, v in cur_headers.items()
                    if k.lower() not in
                    ("content-type", "content-length")}
            cur_url = urljoin(cur_url, location)
            if urlsplit(cur_url).scheme not in ("http",
                                                "https"):
                status, error, raw, resp_headers = \
                    0, (f"redirect led off http/https to "
                        f"'{cur_url}'"), b"", {}
                break
            continue
        break
    ms = int(round((time.monotonic() - started) * 1000))
    body_text = raw.decode("utf-8", "replace")
    parsed = None
    if raw and "json" in ctype.lower():
        try:
            parsed = json.loads(body_text)
        except ValueError:
            parsed = None  # the body stands; json is nothing
    rec = _http_result(cur_url, status, ms, error, body_text,
                       parsed, resp_headers)
    data = {"method": method, "url": url,
            "final_url": cur_url, "status": status,
            "ms": ms, "error": error, "headers": resp_headers,
            "tls_trust": tls_trust,
            "req_sha256": req_sha, "req_bytes": len(req_body),
            "resp_sha256": hashlib.sha256(raw).hexdigest(),
            "resp_bytes": len(raw), "truncated": truncated,
            "resp_body": body_text, "resp_json": parsed}
    receipt("power",
            f"http_fetch {method} {url} -> {status}"
            + _tls_suffix(tls_trust,
                          url.split(":", 1)[0].lower()),
            json.dumps(data, sort_keys=True))
    return rec

# WebSocket (stone #32, the stretch — landed): ws_exchange
# is one full two-way exchange on a real RFC 6455 channel:
# connect, send one text message, receive one message
# (fragmentation assembled, pings answered with pongs),
# close cleanly. It returns the same kind of fact record as
# http_fetch — {url, ok, ms, error, received} — and a dead
# or silent peer is status-by-fact (ok false, error named),
# never a crash. A PERSISTENT channel held across statements
# (a handle the program keeps) is NOT landed: Ola values
# have no live-resource kind, and a socket smuggled inside a
# record would be a value that lies about what it is; the
# exchange verb is the honest subset. Receipts follow the
# http_fetch body decision: the SENT text is hashed, never
# sealed (it may carry secrets); the RECEIVED text is
# captured, because replay must reproduce the answer.
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _ws_read_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise OSError("the peer closed the channel")
        buf += chunk
    return buf


def _ws_read_frame(sock):
    h = _ws_read_exact(sock, 2)
    fin, opcode = bool(h[0] & 0x80), h[0] & 0x0F
    masked, ln = bool(h[1] & 0x80), h[1] & 0x7F
    if ln == 126:
        ln = struct.unpack(">H", _ws_read_exact(sock, 2))[0]
    elif ln == 127:
        ln = struct.unpack(">Q", _ws_read_exact(sock, 8))[0]
    mask = _ws_read_exact(sock, 4) if masked else None
    payload = _ws_read_exact(sock, ln) if ln else b""
    if mask:
        payload = bytes(b ^ mask[i % 4]
                        for i, b in enumerate(payload))
    return fin, opcode, payload


def _ws_send_frame(sock, opcode, payload):
    import os as _os
    mask = _os.urandom(4)
    ln = len(payload)
    if ln < 126:
        head = bytes([0x80 | opcode, 0x80 | ln])
    elif ln <= 0xFFFF:
        head = bytes([0x80 | opcode, 0x80 | 126]) \
            + struct.pack(">H", ln)
    else:
        head = bytes([0x80 | opcode, 0x80 | 127]) \
            + struct.pack(">Q", ln)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(head + mask + masked)


class _WsBufferedSock:
    """Socket wrapper carrying the bytes the handshake read
    overran into (repair, 2026-12-22). _ws_open reads the
    handshake answer in chunks; a peer may legally send its
    first frame in the same segment, so bytes past the
    header terminator are frame bytes, not handshake — the
    pre-repair code discarded them, which lost whole messages
    (or a ping, leaving the peer waiting for a pong that was
    never owed) depending on packet timing. The wrapper
    serves the overrun first, then the raw socket."""

    def __init__(self, sock, buf=b""):
        self._sock = sock
        self._buf = bytearray(buf)

    def recv(self, n):
        if self._buf:
            take = bytes(self._buf[:n])
            del self._buf[:n]
            return take
        return self._sock.recv(n)

    def sendall(self, data):
        return self._sock.sendall(data)

    def close(self):
        return self._sock.close()


def _ws_open(url, timeout_ms, tls_trust="system"):
    """Open a WebSocket channel: TCP (+TLS for wss, under the
    tls_trust rule), the RFC 6455 handshake, and verification
    of Sec-WebSocket-Accept. Raises OSError on any failure;
    callers decide whether that is a fact or a fault."""
    import base64 as _b64, socket as _socket
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    if parts.scheme not in ("ws", "wss"):
        raise OlaError(
            f"a WebSocket channel only speaks ws and wss, "
            f"got '{url}'")
    port = parts.port or (443 if parts.scheme == "wss" else 80)
    sock = _socket.create_connection(
        (parts.hostname, port), timeout=timeout_ms / 1000.0)
    try:
        if parts.scheme == "wss":
            sock = _tls_context(tls_trust).wrap_socket(
                sock, server_hostname=parts.hostname)
        key = _b64.b64encode(os.urandom(16)).decode()
        target = parts.path or "/"
        if parts.query:
            target += "?" + parts.query
        host = parts.hostname if parts.port is None \
            else f"{parts.hostname}:{parts.port}"
        sock.sendall((
            f"GET {target} HTTP/1.1\r\nHost: {host}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                raise OSError("the peer closed during the "
                              "handshake")
            head += chunk
            if len(head) > 65536:
                raise OSError("the handshake answer was "
                              "unreasonably large")
        _hend = head.find(b"\r\n\r\n")
        leftover = head[_hend + 4:] if _hend >= 0 else b""
        head_text = head.split(b"\r\n\r\n", 1)[0].decode(
            "iso-8859-1")
        status_line = head_text.split("\r\n", 1)[0]
        if " 101" not in status_line:
            raise OSError(f"the peer refused the handshake: "
                          f"{status_line}")
        accept = _b64.b64encode(hashlib.sha1(
            (key + _WS_GUID).encode()).digest()).decode()
        if accept.lower() not in head_text.lower():
            raise OSError("the peer's handshake answer did "
                          "not prove it speaks WebSocket "
                          "(bad Sec-WebSocket-Accept)")
    except BaseException:
        try:
            sock.close()
        except OSError:
            pass
        raise
    return _WsBufferedSock(sock, leftover)


def _builtin_ws_exchange(args):
    _need("net", "ws_exchange")
    if len(args) not in (2, 3):
        raise OlaError(
            "ws_exchange takes a URL and a text message — "
            "ws_exchange(url, text), with an optional "
            "options record as a third argument")
    url, text = args[0], args[1]
    if not isinstance(url, str):
        raise OlaError(f"ws_exchange expects a URL (text), "
                       f"got {fmt(url)}")
    if not isinstance(text, str):
        raise OlaError(
            f"ws_exchange message must be text, got "
            f"{fmt(text)}")
    timeout_ms = 15000
    tls_trust = "system"
    if len(args) == 3:
        opts = args[2]
        if not isinstance(opts, dict):
            raise OlaError("ws_exchange options must be a "
                           "record ({timeout_ms, tls_trust})")
        for k in opts:
            if k not in ("timeout_ms", "tls_trust"):
                raise OlaError(
                    f"ws_exchange has no option called "
                    f"'{k}' — the options are timeout_ms and "
                    f"tls_trust")
        if "timeout_ms" in opts:
            if not _is_number(opts["timeout_ms"]) \
                    or opts["timeout_ms"] <= 0:
                raise OlaError(
                    "ws_exchange timeout_ms must be a "
                    "positive number of milliseconds, got "
                    f"{fmt(opts['timeout_ms'])}")
            timeout_ms = opts["timeout_ms"]
        tls_trust = _tls_trust(opts, "ws_exchange")
    if _checking():
        return {"url": url, "ok": True, "ms": 0, "error": "",
                "received": ""}
    _spend("net", 1)
    sent = text.encode("utf-8")
    sent_sha = hashlib.sha256(sent).hexdigest()
    e = _replay_take("ws_exchange")
    if e is not None:
        data = json.loads(_replay_data(e, "ws_exchange result"))
        _replay_expect(
            e, f"ws_exchange {url} -> "
               f"{len(data['received'])} chars received"
               + _tls_suffix(data.get("tls_trust", "system"),
                             url.split(":", 1)[0].lower()))
        if data["sent_sha256"] != sent_sha:
            raise OlaError(
                f"REPLAY DIVERGED at entry {e['i']}: the "
                f"record says the program sent sha256 "
                f"{data['sent_sha256'][:16]}…, but it now "
                f"sends sha256 {sent_sha[:16]}…")
        receipt("power", e["detail"], e["data"])
        return {"url": url, "ok": data["ok"], "ms": data["ms"],
                "error": data["error"],
                "received": data["received"]}
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    if parts.scheme not in ("ws", "wss"):
        raise OlaError(
            f"ws_exchange only speaks ws and wss, got '{url}'")
    started = time.monotonic()
    received, error, ok = "", "", False
    sock = None
    try:
        sock = _ws_open(url, timeout_ms, tls_trust)
        _ws_send_frame(sock, 1, sent)
        chunks, started_msg = [], False
        while True:
            fin, opcode, payload = _ws_read_frame(sock)
            if opcode == 9:      # ping — answer, keep waiting
                _ws_send_frame(sock, 10, payload)
                continue
            if opcode == 8:      # close
                if not started_msg:
                    error = ("the peer closed the channel "
                             "without a message")
                break
            if opcode in (1, 2, 0):
                started_msg = True
                chunks.append(payload)
                if fin:
                    received = b"".join(chunks).decode(
                        "utf-8", "replace")
                    ok = True
                    break
        if ok:
            try:
                _ws_send_frame(sock, 8, b"")
            except OSError:
                pass  # the answer stands; the goodbye is ours
    except (OSError, ValueError) as ex:
        error = str(getattr(ex, "reason", ex) or ex)
        received, ok = "", False
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
    ms = int(round((time.monotonic() - started) * 1000))
    data = {"url": url, "ok": ok, "ms": ms, "error": error,
            "received": received, "sent_sha256": sent_sha,
            "sent_bytes": len(sent),
            "tls_trust": tls_trust}
    receipt("power",
            f"ws_exchange {url} -> {len(received)} chars "
            f"received"
            + _tls_suffix(tls_trust, parts.scheme),
            json.dumps(data, sort_keys=True))
    return {"url": url, "ok": ok, "ms": ms, "error": error,
            "received": received}

# Persistent WebSocket channels (stone #35, Front B — LANDED).
# ws_connect(url[, {timeout_ms, tls_trust}]) -> a channel value
# (the Channel kind above). ws_send(ch, text) -> true, or false
# when the peer is gone (a fact, testified; the channel is then
# closed). ws_receive(ch) -> a FACT record {ok, received,
# error, closed}: a message, a peer-initiated close, and a
# timeout are all facts, never crashes — a timeout leaves the
# channel open, a close (frame or EOF) marks it closed.
# ws_close(ch) -> true the first time, false after; closing is
# FREE (no budget charge — cleanup must never be rationed).
# Charges: connect 1, each send 1, each receive 1, against
# budget net, charged BEFORE the operation — so budget
# exhaustion mid-channel faults BUDGET EXCEEDED in _spend's
# words, the operation does not happen, and the channel is
# left exactly as it was (still open; the fault ends the run,
# as every budget fault does — Ola has no catch). Sending on
# a closed channel faults CHANNEL CLOSED by name; receiving
# on a known-closed channel answers the closed fact for free.
# Receipts, one per operation: connect (url, tls_trust),
# send (sent text hashed, NEVER sealed — ws_exchange's rule),
# receive (received text captured, so the testimony states
# what arrived; the run still cannot be replayed — see
# ws_connect), close. Check mode: ws_connect returns a
# check-only channel holding no socket; send/receive/close
# on it are inert and shaped like the real thing, sealing
# nothing and charging nothing. Replay: ws_connect refuses
# by name (REPLAY IMPOSSIBLE) — silently re-connecting to a
# live peer and calling it a replay would be a lie.

def _ws_opts(opts, who):
    timeout_ms, tls_trust = 15000, "system"
    if opts is None:
        return timeout_ms, tls_trust
    if not isinstance(opts, dict):
        raise OlaError(f"{who} options must be a record "
                       f"({{timeout_ms, tls_trust}})")
    for k in opts:
        if k not in ("timeout_ms", "tls_trust"):
            raise OlaError(
                f"{who} has no option called '{k}' — the "
                f"options are timeout_ms and tls_trust")
    if "timeout_ms" in opts:
        if not _is_number(opts["timeout_ms"]) \
                or opts["timeout_ms"] <= 0:
            raise OlaError(
                f"{who} timeout_ms must be a positive number "
                f"of milliseconds, got {fmt(opts['timeout_ms'])}")
        timeout_ms = opts["timeout_ms"]
    return timeout_ms, _tls_trust(opts, who)


def _builtin_ws_connect(args):
    _need("net", "ws_connect")
    if len(args) not in (1, 2):
        raise OlaError(
            "ws_connect takes a URL — ws_connect(url), with "
            "an optional options record as a second argument")
    url = args[0]
    if not isinstance(url, str):
        raise OlaError(f"ws_connect expects a URL (text), "
                       f"got {fmt(url)}")
    timeout_ms, tls_trust = _ws_opts(
        args[1] if len(args) == 2 else None, "ws_connect")
    if _checking():
        return _new_channel(url, None, tls_trust, timeout_ms,
                            check_only=True)
    if RUNTIME.get("replay"):
        raise OlaError(
            "REPLAY IMPOSSIBLE: ws_connect opens a live "
            "channel — it answers the present, and a recorded "
            "run has no present to answer. Its receipts "
            "verify; a channel run cannot be replayed, and "
            "replay will not silently re-connect")
    _spend("net", 1)
    try:
        sock = _ws_open(url, timeout_ms, tls_trust)
    except OlaError:
        raise
    except (OSError, ValueError) as ex:
        raise OlaError(
            f"CHANNEL REFUSED: ws_connect could not open "
            f"{url}: {str(getattr(ex, 'reason', ex) or ex)}")
    ch = _new_channel(url, sock, tls_trust, timeout_ms)
    scheme = url.split(":", 1)[0].lower()
    data = {"url": url, "channel": ch.id,
            "tls_trust": tls_trust, "timeout_ms": timeout_ms}
    receipt("power",
            f"ws_connect {url} -> channel #{ch.id}"
            + _tls_suffix(tls_trust, scheme),
            json.dumps(data, sort_keys=True))
    return ch


def _builtin_ws_send(args):
    _need("net", "ws_send")
    if len(args) != 2:
        raise OlaError("ws_send takes a channel and a text "
                       "message — ws_send(channel, text)")
    ch = _need_channel(args[0], "ws_send")
    if not isinstance(args[1], str):
        raise OlaError(f"ws_send message must be text, got "
                       f"{fmt(args[1])}")
    if ch.closed:
        raise OlaError(
            f"CHANNEL CLOSED: channel #{ch.id} to {ch.url} "
            f"is closed — ws_send cannot send on it")
    if _checking() or ch.check_only:
        return True
    _spend("net", 1)
    sent = args[1].encode("utf-8")
    sent_sha = hashlib.sha256(sent).hexdigest()
    ok, error = True, ""
    try:
        _ws_send_frame(ch.sock, 1, sent)
    except (OSError, ValueError) as ex:
        ok, error = False, str(getattr(ex, "reason", ex) or ex)
        ch.closed = True
        _close_channel_sock(ch)
    data = {"channel": ch.id, "url": ch.url, "ok": ok,
            "error": error, "sent_sha256": sent_sha,
            "sent_bytes": len(sent)}
    receipt("power",
            f"ws_send channel #{ch.id} -> {len(sent)} bytes "
            f"sent" if ok else
            f"ws_send channel #{ch.id} -> failed (peer gone)",
            json.dumps(data, sort_keys=True))
    return ok


def _builtin_ws_receive(args):
    _need("net", "ws_receive")
    if len(args) != 1:
        raise OlaError("ws_receive takes one channel — "
                       "ws_receive(channel)")
    ch = _need_channel(args[0], "ws_receive")
    if _checking() or ch.check_only:
        return {"ok": True, "received": "", "error": "",
                "closed": False}
    if ch.closed:
        return {"ok": False, "received": "",
                "error": "the channel is closed",
                "closed": True}
    _spend("net", 1)
    received, error, ok, closed = "", "", False, False
    try:
        chunks, started_msg = [], False
        while True:
            fin, opcode, payload = _ws_read_frame(ch.sock)
            if opcode == 9:
                _ws_send_frame(ch.sock, 10, payload)
                continue
            if opcode == 8:
                closed = True
                error = ("the peer closed the channel"
                         if not started_msg else
                         "the peer closed the channel "
                         "mid-message")
                break
            if opcode in (1, 2, 0):
                started_msg = True
                chunks.append(payload)
                if fin:
                    received = b"".join(chunks).decode(
                        "utf-8", "replace")
                    ok = True
                    break
    except (OSError, ValueError) as ex:
        error = str(getattr(ex, "reason", ex) or ex)
        # EOF / a dead socket closes the channel; a timeout
        # (socket.timeout is an OSError whose name says so)
        # leaves it open — the peer may merely be slow.
        if isinstance(ex, TimeoutError) or "timed out" in error:
            closed = False
        else:
            closed = True
    if closed:
        ch.closed = True
        _close_channel_sock(ch)
    data = {"channel": ch.id, "url": ch.url, "ok": ok,
            "error": error, "received": received,
            "closed": closed,
            "recv_sha256": hashlib.sha256(
                received.encode("utf-8")).hexdigest(),
            "recv_bytes": len(received.encode("utf-8"))}
    receipt("power",
            f"ws_receive channel #{ch.id} -> "
            f"{len(received)} chars received" if ok else
            f"ws_receive channel #{ch.id} -> closed"
            if closed else
            f"ws_receive channel #{ch.id} -> no message "
            f"({error})",
            json.dumps(data, sort_keys=True))
    return {"ok": ok, "received": received, "error": error,
            "closed": closed}


def _builtin_ws_close(args):
    _need("net", "ws_close")
    if len(args) != 1:
        raise OlaError("ws_close takes one channel — "
                       "ws_close(channel)")
    ch = _need_channel(args[0], "ws_close")
    if ch.closed:
        return False
    ch.closed = True
    if _checking() or ch.check_only:
        return True
    if ch.sock is not None:
        try:
            _ws_send_frame(ch.sock, 8, b"")
        except OSError:
            pass
        _close_channel_sock(ch)
    data = {"channel": ch.id, "url": ch.url}
    receipt("power", f"ws_close channel #{ch.id} -> closed",
            json.dumps(data, sort_keys=True))
    return True

def _builtin_stat_file(args):
    _need("files", "stat_file")
    path = args[0]
    if not isinstance(path, str):
        raise OlaError(f"stat_file expects a path (text), got "
                       f"{fmt(path)}")
    _spend("files", 1)
    e = _replay_take("stat_file")
    if e is not None:
        rec = json.loads(_replay_data(e, "file stat"))
        _replay_expect(
            e, f"stat_file {path} -> {rec['size']} bytes, "
               f"modified {rec['modified']}")
        receipt("power", e["detail"], e["data"])
        return rec
    try:
        st = os.stat(path)
        rec = {"path": path, "exists": True, "size": st.st_size,
               "modified": int(st.st_mtime)}
    except OSError:
        rec = {"path": path, "exists": False, "size": 0,
               "modified": 0}
    receipt("power",
            f"stat_file {path} -> {rec['size']} bytes, "
            f"modified {rec['modified']}",
            json.dumps(rec, sort_keys=True))
    return rec

def _builtin_alert(args):
    _need("alert", "alert")
    text = str(args[0])
    if _checking():
        # inert in check, like every side-effect power
        return True
    if RUNTIME.get("replay"):
        # testified, not repeated: the receipt re-seals in its
        # place; the flag is not raised a second time
        receipt("alert", text)
        return True
    RUNTIME["alerts"] = RUNTIME.get("alerts", 0) + 1
    flag = _alert_flag_path(RUNTIME.get("base_dir", "."))
    note = {"alert": text, "at": _now(),
            "count": RUNTIME["alerts"]}
    try:
        with open(flag, "w") as f:
            json.dump(note, f, indent=1)
    except OSError as ex:
        raise OlaError(f"alert could not raise its flag at "
                       f"'{flag}': {ex.strerror or ex}")
    receipt("alert", text)
    return True

# ------------------------------------------- STRATA storage (v3 binding)
# STRATA is the fleet's sealed store: a hash-chained, optionally
# signed and encrypted database whose native material is proof
# (~/workspace/projects/strata-db). These verbs give an Eri
# program storage powers UNDER A GRANT, the way probe is net
# under a grant and stat_file is files under a grant:
#
#   grant strata
#   strata_put(store, key, value)     -> {seq, hash}
#   strata_append(store, stream, value) -> {seq, hash}
#   strata_get(store, key)            -> {status, value}
#   strata_read(store, stream)        -> [{position, status, value}]
#   strata_verify(store)              -> {valid, entries, head,
#                                        signed_through}
#   strata_ask(store, query)          -> {plan, head_seq, head,
#                                        matched, records,
#                                        aggregate, groups}
#     (STRATA v4's query layer: the query is an Eri record in
#     STRATA's grammar — a scope, windows, as-of, an aggregate —
#     or the same question as a JSON text. One honest residue:
#     Eri's grammar reserves the word `where`, so an Eri record
#     literal cannot spell the predicate field — predicate-
#     carrying questions ride the verb as JSON text (or as a
#     record built by json.parse, whose keys are runtime data,
#     not literals). The result names the plan that answered
#     and the head it answered against.
#     STRATA v7: the grammar grew `group_by` (the result gains
#     `groups`) and `join` (records arrive as flattened pairs —
#     left_seq/left_name/left_value, right_seq/right_name/
#     right_value, paired). Both ride this same verb; join and
#     grouped questions with predicates ride as JSON text for
#     the same reserved-word reason.)
#   strata_seal_query(store, query)  -> {seq, head_seq, matched,
#                                        plan, aggregate, groups}
#   strata_ask_sql(store, sql)       -> strata_ask's shape, plus
#                                        {returned, sql,
#                                        canonical_query}
#   strata_seal_sql(store, sql)      -> strata_seal_query's
#                                        shape, plus {sql,
#                                        canonical_query}
#     (STRATA v8: the SQL front door. The SQL text is translated
#     by STRATA itself to the canonical ask — the verb carries
#     the translation, the canonical ask as JSON text, and the
#     presentation count (ORDER BY / LIMIT are presentation
#     over the sealed answer, never part of it; `matched` is
#     the sealed count, `returned` what presentation kept).
#     Projected values ride as their JSON text, the binding's
#     standing carrier. SQL outside the declared subset faults
#     in STRATA's words — SQL_REFUSED, by name.)
#   strata_build_view(store, name, query)
#                                    -> {seq, head_seq, matched,
#                                        aggregate}
#   strata_read_view(store, name)    -> {status, head_seq,
#                                        behind_by, records,
#                                        aggregate, departed}
#     (STRATA v6: the two write-weight powers v4 left unbound —
#     sealing a query receipt and building a view — are verbs
#     now, under the same grant and the same replay law: a
#     recorded run replays the recorded result and seals
#     nothing twice.)
#
# The path policy is the discipline: a program names a STORE,
# never a path. Store names are bare names (no separators, no
# dots but one interior kind) resolved under one root — the
# ERI_STRATA_ROOT environment variable, else a `strata-stores`
# directory beside the program. A name that tries to walk out of
# the root is refused by name. Writes open the store under its
# single-writer lock: a second writer is refused by STRATA's own
# STORE_LOCKED, surfaced in STRATA's words. Every call seals a
# power receipt; reads capture their result as replay data, so a
# recorded run replays byte-for-byte without touching the store,
# and a write under replay is testified, not repeated — the store
# already holds it. In check mode every verb is inert and shaped
# like the real thing, as with every other power. A store that
# does not exist yet is created (signed) by the first write;
# reads of a missing store fault STORE MISSING by name.

_STRATA_MOD = None


def _strata_module():
    global _STRATA_MOD
    if _STRATA_MOD is None:
        import importlib.util
        home = os.environ.get("STRATA_HOME") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), os.pardir,
            "strata-db")
        path = os.path.join(home, "strata.py")
        if not os.path.exists(path):
            raise OlaError(
                f"strata verbs cannot find strata.py at {path} — "
                f"set STRATA_HOME to the strata-db project")
        # capsule mode: the call-time load is confined to the
        # capsule, digest-checked at load time, and executed
        # from the checked bytes (REPAIR-INVENTORY-003
        # coverage path 4; REPAIR-INVENTORY-004 objective 4)
        mod = _calltime_module(
            "strata", path, "the STRATA module (strata.py)")
        _STRATA_MOD = mod
    return _STRATA_MOD


def _strata_dir(name, who):
    if not isinstance(name, str) or not name \
            or "/" in name or "\\" in name or ".." in name \
            or name.startswith("."):
        raise OlaError(
            f"{who} names a store, not a path — a bare name like "
            f"'fleet' or 'eri-testimony', got {fmt(name)}")
    root = os.environ.get("ERI_STRATA_ROOT") or os.path.join(
        RUNTIME.get("base_dir", "."), "strata-stores")
    return os.path.join(root, name)


def _strata_open(name, who, writable, create=False):
    strata = _strata_module()
    path = _strata_dir(name, who)
    try:
        if create and not os.path.exists(
                os.path.join(path, "chain.jsonl")):
            return strata.Store.create(path, sign=True)
        return strata.Store.open(path, writable=writable)
    except strata.Fault as f:
        if f.code == "NO_STORE":
            raise OlaError(
                f"STORE MISSING: no strata store named '{name}' "
                f"under the strata root — a write creates one")
        raise OlaError(f"STRATA {f.code}: {f.message}")


def _builtin_strata_put(args):
    _need("strata", "strata_put")
    name, key, value = str(args[0]), str(args[1]), str(args[2])
    _spend("strata", 1)
    if _checking():
        return {"seq": 0, "hash": ""}
    e = _replay_take("strata_put")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata put result"))
        _replay_expect(
            e, f"strata_put {name}/{key} -> seq {rec['seq']}")
        receipt("power", e["detail"], e["data"])
        return rec
    store = _strata_open(name, "strata_put", writable=True,
                         create=True)
    try:
        entry = store.put(key, value)
    finally:
        store.close()
    rec = {"seq": entry["seq"], "hash": entry["payload_hash"]}
    receipt("power", f"strata_put {name}/{key} -> seq {rec['seq']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_append(args):
    _need("strata", "strata_append")
    name, stream, value = str(args[0]), str(args[1]), str(args[2])
    _spend("strata", 1)
    if _checking():
        return {"seq": 0, "hash": ""}
    e = _replay_take("strata_append")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata append result"))
        _replay_expect(
            e, f"strata_append {name}/{stream} -> seq {rec['seq']}")
        receipt("power", e["detail"], e["data"])
        return rec
    store = _strata_open(name, "strata_append", writable=True,
                         create=True)
    try:
        entry = store.append(stream, value)
    finally:
        store.close()
    rec = {"seq": entry["seq"], "hash": entry["payload_hash"]}
    receipt("power",
            f"strata_append {name}/{stream} -> seq {rec['seq']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_get(args):
    _need("strata", "strata_get")
    name, key = str(args[0]), str(args[1])
    _spend("strata", 1)
    if _checking():
        return {"status": "ok", "value": ""}
    e = _replay_take("strata_get")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata get result"))
        _replay_expect(
            e, f"strata_get {name}/{key} -> {rec['status']}")
        receipt("power", e["detail"], e["data"])
        return rec
    store = _strata_open(name, "strata_get", writable=False)
    try:
        r = store.get(key)
    finally:
        store.close()
    rec = {"status": r["status"],
           "value": r["value"].decode("utf-8", "replace")
           if r["value"] is not None else ""}
    receipt("power", f"strata_get {name}/{key} -> {rec['status']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_read(args):
    _need("strata", "strata_read")
    name, stream = str(args[0]), str(args[1])
    _spend("strata", 1)
    if _checking():
        return []
    e = _replay_take("strata_read")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata read result"))
        _replay_expect(
            e, f"strata_read {name}/{stream} -> {len(rec)} items")
        receipt("power", e["detail"], e["data"])
        return rec
    store = _strata_open(name, "strata_read", writable=False)
    try:
        items = store.read_stream(stream)
    finally:
        store.close()
    rec = [{"position": i["position"], "status": i["status"],
            "value": i["value"].decode("utf-8", "replace")
            if i["value"] is not None else ""} for i in items]
    receipt("power",
            f"strata_read {name}/{stream} -> {len(rec)} items",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_verify(args):
    _need("strata", "strata_verify")
    name = str(args[0])
    _spend("strata", 1)
    if _checking():
        return {"valid": True, "entries": 0, "head": "",
                "signed_through": 0}
    e = _replay_take("strata_verify")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata verify result"))
        _replay_expect(
            e, f"strata_verify {name} -> "
               f"{'VALID' if rec['valid'] else 'INVALID'}")
        receipt("power", e["detail"], e["data"])
        return rec
    store = _strata_open(name, "strata_verify", writable=False)
    try:
        v = store.verify()
    finally:
        store.close()
    rec = {"valid": v["valid"], "entries": v["entries"],
           "head": v["head"],
           "signed_through": v["signed_through"]}
    receipt("power",
            f"strata_verify {name} -> "
            f"{'VALID' if rec['valid'] else 'INVALID'}",
            json.dumps(rec, sort_keys=True))
    return rec


def _replication_module():
    import importlib.util
    home = os.environ.get("STRATA_HOME") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), os.pardir,
        "strata-db")
    path = os.path.join(home, "bindings", "replication.py")
    if not os.path.exists(path):
        raise OlaError(
            f"strata anchor verbs cannot find replication.py at "
            f"{path} — set STRATA_HOME to the strata-db project")
    # capsule mode: confined, digest-checked, and executed
    # from the checked bytes, like path 4
    # (REPAIR-INVENTORY-003 coverage path 5;
    # REPAIR-INVENTORY-004 objective 4)
    mod = _calltime_module(
        "eri_strata_replication", path,
        "the STRATA replication module "
        "(bindings/replication.py)")
    return mod


def _builtin_strata_anchor_export(args):
    # G7 (adoption worklist, BUILDABLE item 6): the anchor surface
    # the strata data verbs lacked — STRATA's own replication
    # library judges and signs; Eri carries its statement.
    _need("strata", "strata_anchor_export")
    name = str(args[0])
    _spend("strata", 1)
    if _checking():
        return {"signer": "", "entries": 0, "signed_through": 0,
                "head": "", "exported_at": 0, "sig": ""}
    e = _replay_take("strata_anchor_export")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata anchor statement"))
        _replay_expect(
            e, f"strata_anchor_export {name} -> through "
               f"{rec['signed_through']}")
        receipt("power", e["detail"], e["data"])
        return rec
    repl = _replication_module()
    strata = _strata_module()
    try:
        stmt = repl.export_anchor(_strata_dir(name,
                                              "strata_anchor_export"))
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    rec = {"signer": stmt["signer"], "entries": stmt["entries"],
           "signed_through": stmt["signed_through"],
           "head": stmt["head"], "exported_at": stmt["exported_at"],
           "sig": stmt["sig"]}
    receipt("power",
            f"strata_anchor_export {name} -> through "
            f"{rec['signed_through']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_anchor_check(args):
    # G7: judge a statement against the LIVE store it describes,
    # by STRATA's own check_anchor — Eri reimplements nothing.
    _need("strata", "strata_anchor_check")
    if len(args) != 3:
        raise OlaError(
            "strata_anchor_check takes a store, a statement "
            "record and an expected pubkey hex")
    name = str(args[0])
    _spend("strata", 1)
    if _checking():
        return {"ok": True, "code": "AGREES", "signer": "",
                "signed_through": 0}
    e = _replay_take("strata_anchor_check")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata anchor verdict"))
        _replay_expect(
            e, f"strata_anchor_check {name} -> {rec['code']}")
        receipt("power", e["detail"], e["data"])
        return rec
    stmt = _eri_to_json(args[1], "strata_anchor_check's statement")
    repl = _replication_module()
    strata = _strata_module()
    try:
        v = repl.check_anchor(_strata_dir(name,
                                          "strata_anchor_check"),
                              stmt, str(args[2]))
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    rec = {"ok": bool(v["ok"]), "code": v["code"] or "",
           "signer": v["signer"] or "",
           "signed_through": v["signed_through"] or 0}
    if v.get("live_entries") is not None:
        rec["live_entries"] = v["live_entries"]
    # anchor_age_s is deliberately NOT carried: it is a
    # wall-clock reading of the statement's age, not a judgment
    receipt("power",
            f"strata_anchor_check {name} -> {rec['code']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_anchor_pubkey(args):
    # G7: the store signer's public key hex — the expected-key
    # input strata_anchor_check judges against.
    _need("strata", "strata_anchor_pubkey")
    name = str(args[0])
    _spend("strata", 1)
    if _checking():
        return ""
    e = _replay_take("strata_anchor_pubkey")
    if e is not None:
        rec = _replay_data(e, "strata anchor pubkey")
        _replay_expect(e, f"strata_anchor_pubkey {name} -> {rec}")
        receipt("power", e["detail"], rec)
        return rec
    repl = _replication_module()
    strata = _strata_module()
    try:
        pk = repl.public_key_of(_strata_dir(name,
                                            "strata_anchor_pubkey"))
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    receipt("power", f"strata_anchor_pubkey {name} -> {pk}", pk)
    return pk


def _eri_scalar(v):
    """A JSON scalar as an Eri value: null rides as "" (the
    standing convention for absent values in this binding)."""
    return "" if v is None else v


def _eri_groups(groups):
    """STRATA v7 grouped-ask groups as Eri records."""
    if not groups:
        return []
    out = []
    for g in groups:
        ga = g["aggregate"]
        out.append({"key": _eri_scalar(g["key"]),
                    "matched": g["matched"],
                    "op": ga["op"], "field": ga["field"] or "",
                    "value": ga["value"]
                             if ga["value"] is not None else "",
                    "contributing": ga["contributing"]})
    return out


def _builtin_strata_ask(args):
    _need("strata", "strata_ask")
    if len(args) != 2:
        raise OlaError(
            "strata_ask takes a store and a query — "
            "strata_ask(\"fleet\", {key_prefix: \"deal/\", ...})")
    name = str(args[0])
    _spend("strata", 1)
    if isinstance(args[1], dict):
        q = _eri_to_json(args[1], "strata_ask's query")
    elif isinstance(args[1], str):
        try:
            q = json.loads(args[1])
        except Exception as ex:
            raise OlaError(
                f"strata_ask's query is not valid JSON: {ex}")
    else:
        raise OlaError(
            f"strata_ask's query is a record or a JSON text, got "
            f"{_type_name(args[1])}")
    if _checking():
        return {"plan": "scan", "head_seq": 0, "head": "",
                "matched": 0, "records": [], "aggregate": {},
                "groups": []}
    e = _replay_take("strata_ask")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata ask result"))
        _replay_expect(
            e, f"strata_ask {name} -> {rec['matched']} matched "
               f"via {rec['plan']}")
        receipt("power", e["detail"], e["data"])
        return rec
    strata = _strata_module()
    store = _strata_open(name, "strata_ask", writable=False)
    try:
        res = store.ask(q)
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    finally:
        store.close()

    def side_rec(r):
        return {
            "seq": r["seq"], "kind": r["kind"],
            "name": r["key"] if r["kind"] == "put"
                    else r["stream"],
            "status": r["status"],
            "value": r["value"].decode("utf-8", "replace")
                     if r["value"] is not None else ""}

    records = []
    for r in res["records"]:
        if "left" in r:
            # STRATA v7: a join pair, flattened for Eri — the
            # right side's absence under a left join reads as
            # seq 0 / paired false, never as a phantom record.
            left = side_rec(r["left"])
            right = side_rec(r["right"]) \
                if r["right"] is not None else None
            records.append({
                "left_seq": left["seq"], "left_name": left["name"],
                "left_value": left["value"],
                "right_seq": right["seq"] if right else 0,
                "right_name": right["name"] if right else "",
                "right_value": right["value"] if right else "",
                "paired": right is not None})
        else:
            records.append(side_rec(r))
    agg = res["aggregate"]
    rec = {"plan": res["plan"], "head_seq": res["head_seq"],
           "head": res["head"], "matched": res["matched"],
           "records": records,
           "groups": _eri_groups(res.get("groups")),
           "aggregate": {} if agg is None else {
               "op": agg["op"], "field": agg["field"] or "",
               "value": agg["value"] if agg["value"] is not None
                        else "",
               "contributing": agg["contributing"]}}
    receipt("power",
            f"strata_ask {name} -> {rec['matched']} matched "
            f"via {rec['plan']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _strata_query_arg(v, who):
    if isinstance(v, dict):
        return _eri_to_json(v, who)
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception as ex:
            raise OlaError(f"{who}'s query is not valid JSON: {ex}")
    raise OlaError(
        f"{who}'s query is a record or a JSON text, got "
        f"{_type_name(v)}")


def _strata_agg(agg):
    if agg is None:
        return {}
    return {"op": agg["op"], "field": agg["field"] or "",
            "value": agg["value"] if agg["value"] is not None
                     else "",
            "contributing": agg["contributing"]}


def _builtin_strata_seal_query(args):
    # v6 (STRATA improvements round 2): sealing a query receipt
    # becomes an Eri verb — a WRITE power of the weight v4 named
    # when it kept the binding read-only for questions. It rides
    # the same grant, the same budget, and the same replay law
    # as strata_put: a recorded run replays the recorded result
    # and seals NOTHING twice (the store's entry count is the
    # proof, in the gate that exercises this verb).
    _need("strata", "strata_seal_query")
    if len(args) != 2:
        raise OlaError(
            "strata_seal_query takes a store and a query")
    name = str(args[0])
    _spend("strata", 1)
    q = _strata_query_arg(args[1], "strata_seal_query")
    if _checking():
        return {"seq": 0, "head_seq": 0, "matched": 0,
                "plan": "scan", "aggregate": {}}
    e = _replay_take("strata_seal_query")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata seal query result"))
        _replay_expect(
            e, f"strata_seal_query {name} -> receipt at seq "
               f"{rec['seq']}")
        receipt("power", e["detail"], e["data"])
        return rec
    strata = _strata_module()
    store = _strata_open(name, "strata_seal_query", writable=True)
    try:
        res = store.ask(q, seal=True)
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    finally:
        store.close()
    rec = {"seq": res["receipt"]["seq"],
           "head_seq": res["head_seq"], "matched": res["matched"],
           "plan": res["plan"],
           "groups": _eri_groups(res.get("groups")),
           "aggregate": _strata_agg(res["aggregate"])}
    receipt("power",
            f"strata_seal_query {name} -> receipt at seq "
            f"{rec['seq']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _sql_side_text(v):
    """A value as the binding carries it: a projected record
    (a dict, from the SQL door's presentation) rides as its
    JSON text; stored bytes decode as strata_ask decodes
    them; absence reads as ""."""
    if isinstance(v, dict):
        return json.dumps(v, sort_keys=True)
    if v is not None:
        return v.decode("utf-8", "replace")
    return ""


def _strata_sql_records(res):
    """ask_sql records in strata_ask's flattened Eri shape:
    plain records as {seq, kind, name, status, value}, join
    pairs flattened with paired/right_* as strata_ask."""
    def side_rec(r):
        return {
            "seq": r["seq"], "kind": r["kind"],
            "name": r["key"] if r["kind"] == "put"
                    else r["stream"],
            "status": r["status"],
            "value": _sql_side_text(r["value"])}

    records = []
    for r in res["records"]:
        if "left" in r:
            left = side_rec(r["left"])
            right = side_rec(r["right"]) \
                if r["right"] is not None else None
            records.append({
                "left_seq": left["seq"], "left_name": left["name"],
                "left_value": left["value"],
                "right_seq": right["seq"] if right else 0,
                "right_name": right["name"] if right else "",
                "right_value": right["value"] if right else "",
                "paired": right is not None})
        else:
            records.append(side_rec(r))
    return records


def _builtin_strata_ask_sql(args):
    # v8 (STRATA the SQL front door): the question arrives as
    # SQL text; STRATA translates it to the canonical ask and
    # answers that. Read-only, like strata_ask — sealing a SQL
    # question is strata_seal_sql, the write-weight companion.
    _need("strata", "strata_ask_sql")
    if len(args) != 2 or not isinstance(args[1], str):
        raise OlaError(
            "strata_ask_sql takes a store and a SQL text — "
            "strata_ask_sql(\"fleet\", \"SELECT * FROM deal\")")
    name = str(args[0])
    sql = args[1]
    _spend("strata", 1)
    if _checking():
        return {"plan": "scan", "head_seq": 0, "head": "",
                "matched": 0, "records": [], "aggregate": {},
                "groups": [], "returned": 0, "sql": sql,
                "canonical_query": ""}
    e = _replay_take("strata_ask_sql")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata ask sql result"))
        _replay_expect(
            e, f"strata_ask_sql {name} -> {rec['matched']} matched "
               f"via {rec['plan']}")
        receipt("power", e["detail"], e["data"])
        return rec
    strata = _strata_module()
    store = _strata_open(name, "strata_ask_sql", writable=False)
    try:
        res = store.ask_sql(sql)
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    finally:
        store.close()
    rec = {"plan": res["plan"], "head_seq": res["head_seq"],
           "head": res["head"], "matched": res["matched"],
           "records": _strata_sql_records(res),
           "groups": _eri_groups(res.get("groups")),
           "aggregate": _strata_agg(res["aggregate"]),
           "returned": res["presentation"]["returned"],
           "sql": sql,
           "canonical_query": json.dumps(res["canonical_query"],
                                         sort_keys=True)}
    receipt("power",
            f"strata_ask_sql {name} -> {rec['matched']} matched "
            f"via {rec['plan']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_seal_sql(args):
    # v8: sealing a SQL question — the write-weight companion
    # of strata_ask_sql, as strata_seal_query is of
    # strata_ask. The sealed receipt attests the SQL text
    # alongside the canonical ask (STRATA seals both); replay
    # testifies, never re-seals.
    _need("strata", "strata_seal_sql")
    if len(args) != 2 or not isinstance(args[1], str):
        raise OlaError(
            "strata_seal_sql takes a store and a SQL text")
    name = str(args[0])
    sql = args[1]
    _spend("strata", 1)
    if _checking():
        return {"seq": 0, "head_seq": 0, "matched": 0,
                "plan": "scan", "aggregate": {}, "groups": [],
                "sql": sql, "canonical_query": ""}
    e = _replay_take("strata_seal_sql")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata seal sql result"))
        _replay_expect(
            e, f"strata_seal_sql {name} -> receipt at seq "
               f"{rec['seq']}")
        receipt("power", e["detail"], e["data"])
        return rec
    strata = _strata_module()
    store = _strata_open(name, "strata_seal_sql", writable=True)
    try:
        res = store.ask_sql(sql, seal=True)
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    finally:
        store.close()
    rec = {"seq": res["receipt"]["seq"],
           "head_seq": res["head_seq"], "matched": res["matched"],
           "plan": res["plan"],
           "groups": _eri_groups(res.get("groups")),
           "aggregate": _strata_agg(res["aggregate"]),
           "sql": sql,
           "canonical_query": json.dumps(res["canonical_query"],
                                         sort_keys=True)}
    receipt("power",
            f"strata_seal_sql {name} -> receipt at seq "
            f"{rec['seq']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_build_view(args):
    # v6: build (or rebuild) a named view — the second of the
    # two write-weight powers v4 left unbound. Same discipline
    # as strata_seal_query: replay testifies, never re-seals.
    _need("strata", "strata_build_view")
    if len(args) != 3:
        raise OlaError(
            "strata_build_view takes a store, a view name and "
            "a query")
    name, view_name = str(args[0]), str(args[1])
    _spend("strata", 1)
    q = _strata_query_arg(args[2], "strata_build_view")
    if _checking():
        return {"seq": 0, "head_seq": 0, "matched": 0,
                "aggregate": {}}
    e = _replay_take("strata_build_view")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata build view result"))
        _replay_expect(
            e, f"strata_build_view {name}/{view_name} -> view at "
               f"seq {rec['seq']}")
        receipt("power", e["detail"], e["data"])
        return rec
    strata = _strata_module()
    store = _strata_open(name, "strata_build_view", writable=True)
    try:
        entry = store.build_view(view_name, q)
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    finally:
        store.close()
    rec = {"seq": entry["seq"],
           "head_seq": entry["derived_from_seq"],
           "matched": entry["matched"],
           "aggregate": _strata_agg(entry["aggregate"])}
    receipt("power",
            f"strata_build_view {name}/{view_name} -> view at "
            f"seq {rec['seq']}",
            json.dumps(rec, sort_keys=True))
    return rec


def _builtin_strata_read_view(args):
    # v6: read a view — its sealed answer, its freshness word,
    # and its sources resolved against today's store. A read:
    # replay answers from the recorded result, store untouched.
    _need("strata", "strata_read_view")
    if len(args) != 2:
        raise OlaError(
            "strata_read_view takes a store and a view name")
    name, view_name = str(args[0]), str(args[1])
    _spend("strata", 1)
    if _checking():
        return {"status": "current", "head_seq": 0,
                "behind_by": 0, "records": [], "aggregate": {},
                "departed": 0}
    e = _replay_take("strata_read_view")
    if e is not None:
        rec = json.loads(_replay_data(e, "strata read view result"))
        _replay_expect(
            e, f"strata_read_view {name}/{view_name} -> "
               f"{rec['status']}")
        receipt("power", e["detail"], e["data"])
        return rec
    strata = _strata_module()
    store = _strata_open(name, "strata_read_view", writable=False)
    try:
        res = store.read_view(view_name)
    except strata.Fault as f:
        raise OlaError(f"STRATA {f.code}: {f.message}")
    finally:
        store.close()
    records = []
    for r in res["records"]:
        records.append({
            "seq": r["seq"], "kind": r["kind"],
            "name": r["key"] if r["kind"] == "put"
                    else r["stream"],
            "status": r["status"],
            "value": r["value"].decode("utf-8", "replace")
                     if r["value"] is not None else ""})
    rec = {"status": res["status"],
           "head_seq": res["derived_from_seq"],
           "behind_by": res["behind_by"], "records": records,
           "aggregate": _strata_agg(res["aggregate"]),
           "departed": len(res["departed"])}
    receipt("power",
            f"strata_read_view {name}/{view_name} -> "
            f"{rec['status']}",
            json.dumps(rec, sort_keys=True))
    return rec

# ------------------------------------------------- the Server (v1.19)
# Stone #29: an Ola program must be able to BE a server, not
# only to call one. serve(port, handler[, limit]) listens on
# a port and answers HTTP requests by calling the handler —
# an ordinary Ola function — with a request record
# {method, path, query, body, headers}; the handler returns
# text (served as 200, text/html) or a record
# {status, body, type?}. serve returns the number of
# requests served.
#
# It is a power, and it is treated like one:
#   * grant serve — ungranted, it faults in the checker's
#     pre-run scan (GATED) and at run time in _need's words.
#   * bounded twice over: the optional limit argument, and
#     budget serve N. Reaching the bound is an ENDING, not a
#     breach — the server stops cleanly and serve returns
#     the count; a server whose lifetime runs out has not
#     broken its budget, it has finished it. (Ctrl-C is the
#     other clean ending.)
#   * testimony is PER REQUEST: a 'serve listening' receipt
#     on bind, one receipt per request (method, path,
#     status, bytes) sealed AFTER the handler's own
#     receipts, and a 'serve stopped' receipt at the end —
#     and the chain is flushed to the receipts file (when
#     the run keeps one) after every request and signed, so
#     the record of a server that is killed mid-flight is
#     the record up to its last answered request. Batched
#     sealing was the alternative and was rejected for the
#     same reason as in stone #28: testimony in bulk about
#     requests it did not individually witness is not
#     testimony.
#   * a handler that faults does not kill the server: the
#     request is answered 500 with the fault's words, the
#     fault is what the receipt records, and the server
#     answers the next request. A status endpoint must not
#     be able to fault its own server by reporting a down
#     target — and more generally, no single request may
#     be able to take the server down with it.
#   * check mode: inert — binds nothing, returns 0, shaped
#     like the real thing. Replay: refused by name — a
#     server answers the present, and a recorded run has
#     no present to answer; its receipts verify, but a
#     serving run cannot be replayed.
# Requests are handled one at a time under a lock, like the
# glue this stone retires: the interpreter is one thread of
# testimony, and a chain written by two handlers at once
# would be a chain in no order at all.

_SERVE_MAX_BODY = 1_000_000


def _builtin_serve(args):
    _need("serve", "serve")
    if len(args) not in (2, 3):
        raise OlaError(
            "serve takes a port and a handler — "
            "serve(8791, on_request), with an optional "
            "request limit as a third argument")
    port, handler = args[0], args[1]
    if not _is_number(port) or not float(port).is_integer() \
            or not (1 <= int(port) <= 65535):
        raise OlaError(
            f"serve port must be a whole number between 1 "
            f"and 65535, got {fmt(port)}")
    port = int(port)
    if not isinstance(handler, Function):
        raise OlaError(
            f"serve handler must be a function — "
            f"serve(port, on_request), got "
            f"{_type_name(handler)}")
    if len(handler.params) != 1:
        raise OlaError(
            f"serve handler {handler.name}() takes "
            f"{len(handler.params)} arguments — a handler "
            f"takes exactly one, the request record")
    limit = None
    if len(args) == 3:
        if not _is_number(args[2]) \
                or not float(args[2]).is_integer() or args[2] < 0:
            raise OlaError(
                f"serve limit must be a whole number of "
                f"requests, 0 or more, got {fmt(args[2])}")
        limit = int(args[2])
    if _checking():
        return 0
    if RUNTIME.get("replay"):
        raise OlaError(
            "REPLAY IMPOSSIBLE: serve is a server — it "
            "answers the present, and a recorded run has no "
            "present to answer. Its receipts verify; a "
            "serving run cannot be replayed")
    budget = RUNTIME["budgets"].get("serve")
    if budget is not None:
        remaining = int(budget) - RUNTIME["spent"].get("serve", 0)
        if remaining < 0:
            remaining = 0
        limit = remaining if limit is None \
            else min(limit, remaining)
    # SIGTERM is a clean ending (stone #40): it is how a
    # service manager stops a server — a restart must be
    # a pause in the testimony, not a tear in it. The
    # handler is installed FIRST, before the resume and
    # the bind: a stop asked for during the (possibly
    # slow) work of waking is remembered and honoured
    # the moment the server stands, and a stop asked
    # for while serving shuts the server down through
    # the same path as the bound and Ctrl-C, so the
    # 'serve stopped' receipt seals before the process
    # goes. SIGKILL cannot be answered; that is what
    # the resume's crash honesty is for.
    import threading
    import signal as _signal
    _term = {"server": None, "asked": False}

    def _on_term(signum, frame):
        if _term["server"] is not None:
            threading.Thread(target=_term["server"].shutdown,
                             daemon=True).start()
        else:
            _term["asked"] = True

    try:
        _prev_term = _signal.signal(_signal.SIGTERM,
                                    _on_term)
    except (ValueError, OSError):
        _prev_term = None  # not the main thread: the
                           # default disposition stands
    # stone #40: a serving run under a retention rule
    # resumes its testimony BEFORE the socket binds — the
    # segment manager is engaged here, while a refusal
    # (a changed rule, a foreign or broken family) can
    # still fault the run cleanly, before a single
    # request is answered on testimony that was never
    # adopted. The receipts writer finds the manager
    # already standing when the first flush comes.
    if RUNTIME.get("retention") \
            and RUNTIME.get("receipts_file") \
            and RUNTIME.get("seg") is None \
            and not RUNTIME.get("seg_blocked"):
        try:
            RUNTIME["seg"] = _SegChain(
                RUNTIME["receipts_file"], RUNTIME["retention"])
        except OlaError as ex:
            RUNTIME["seg_blocked"] = str(ex)
            raise

    from http.server import BaseHTTPRequestHandler, \
        ThreadingHTTPServer

    lock = threading.Lock()
    state = {"count": 0, "stop": False}

    def answer(req):
        """Run the handler and map its answer to
        (status, body_text, content_type). A fault is a
        500 with the fault's words — never an escape."""
        try:
            result = call_function(handler, [req])
        except OlaError as ex:
            return 500, f"the handler faulted: {ex}", \
                "text/plain; charset=utf-8"
        except Exception as ex:  # a host fault in the handler
            return 500, f"the handler faulted: {ex}", \
                "text/plain; charset=utf-8"
        if isinstance(result, str):
            return 200, result, "text/html; charset=utf-8"
        if isinstance(result, dict):
            status = result.get("status", 200)
            body = result.get("body", "")
            ctype = result.get("type",
                               "text/html; charset=utf-8")
            if not _is_number(status) \
                    or not float(status).is_integer() \
                    or not (100 <= int(status) <= 599) \
                    or not isinstance(body, str) \
                    or not isinstance(ctype, str):
                return 500, (
                    "the handler returned a record that is "
                    "not an answer: {status, body, type?} "
                    "needs a whole status between 100 and "
                    "599 and a text body"), \
                    "text/plain; charset=utf-8"
            return int(status), body, ctype
        return 500, (
            f"the handler returned {_type_name(result)} — a "
            f"handler returns text, or a record "
            f"{{status, body, type?}}"), \
            "text/plain; charset=utf-8"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass  # the receipts are the log

        def _handle(self, method):
            parsed = self.path.split("?", 1)
            length = 0
            try:
                length = int(self.headers.get(
                    "Content-Length") or 0)
            except ValueError:
                length = 0
            raw = self.rfile.read(
                min(length, _SERVE_MAX_BODY)) if length else b""
            req = {
                "method": method,
                "path": parsed[0],
                "query": parsed[1] if len(parsed) > 1 else "",
                "body": raw.decode("utf-8", "replace"),
                "headers": {k.lower(): v for k, v
                            in self.headers.items()},
            }
            with lock:
                status, text, ctype = answer(req)
                body = text.encode("utf-8")
                receipt(
                    "power",
                    f"serve {method} {req['path']} -> "
                    f"{status} ({len(body)} bytes)")
                _flush_receipts()
                state["count"] += 1
                RUNTIME["spent"]["serve"] = \
                    RUNTIME["spent"].get("serve", 0) + 1
                if limit is not None \
                        and state["count"] >= limit:
                    state["stop"] = True
            try:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length",
                                 str(len(body)))
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the reader left; the receipt stands
            if state["stop"]:
                threading.Thread(target=server.shutdown,
                                 daemon=True).start()

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._handle("PUT")

        def do_DELETE(self):
            self._handle("DELETE")

        def do_HEAD(self):
            self._handle("HEAD")

    try:
        server = ThreadingHTTPServer(("", port), Handler)
    except OSError as ex:
        raise OlaError(
            f"serve could not bind port {port}: "
            f"{ex.strerror or ex}")
    server.daemon_threads = True
    # a server is bound: from here a declared retention
    # rule (v1.23) may segment this run's testimony — the
    # flag the receipts writer consults, set only once a
    # socket is really held, never in check mode
    RUNTIME["serving"] = True
    receipt("power", f"serve listening on port {port}")
    _flush_receipts()
    _term["server"] = server
    if _term["asked"]:
        # a stop was asked for while the server woke —
        # honour it now, through the clean ending, so
        # the pause is sealed like any other
        threading.Thread(target=server.shutdown,
                         daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass  # Ctrl-C is a clean ending, like the bound
    finally:
        server.server_close()
        if _prev_term is not None:
            try:
                _signal.signal(_signal.SIGTERM, _prev_term)
            except (ValueError, OSError):
                pass
    receipt("power",
            f"serve stopped on port {port} — "
            f"{state['count']} request(s) served")
    _flush_receipts()
    return state["count"]


# Stone #31: the frontend (v1.21). A compiled Ola program can
# live inside a web page: it declares the page's elements,
# binds their events, and reads and writes the DOM, with its
# vows enforced live in the page. The design, in full, is in
# FRONTEND-REPORT.md; the contract is:
#   * grant dom gates every dom_* verb (GATED in eri4.py).
#   * dom_declare(selector, kind) is the program's markup: the
#     ONLY elements a program may touch are the ones it
#     declares. The checker (eri4._dom_audit) faults any other
#     selector, any unknown event, any duplicate declaration
#     and any handler of the wrong arity BEFORE the run.
#   * dom_on(selector, event, handler) binds click / input /
#     submit / change. A handler takes exactly one argument,
#     the event record {type, selector, value, text}.
#   * a handler that FAULTS (a broken vow is the designed
#     case) does not take the page down and does not half-
#     apply: the bridge refuses the event, leaves the DOM
#     standing, writes the fault's words into the declared
#     #dom-error element when there is one, and seals a
#     'dom event ... refused' receipt. dom_fire returns
#     false for a refused event, true for an accepted one.
#   * THIS HOME HAS NO BROWSER. The interpreter carries a
#     DOM STUB — an in-memory registry with the bridge's
#     exact semantics (RUNTIME["dom"]) — so frontend logic
#     can be proven headlessly. It is a stub, named as one:
#     it renders nothing and proves no pixels. The JS
#     backend carries the real bridge (eric.py's
#     DOM_RUNTIME, emitted only for dom programs); in a
#     browser it drives the real document, under Node it
#     falls back to the same stub so proofs can drive it.
#   * dom_fire(selector, event) is the simulation verb: in
#     the stub it fires the bound handler; in a browser it
#     dispatches through the bridge directly (never a
#     synthetic DOM event, so a handler never runs twice).
#   * receipts seal every dom operation in both homes with
#     identical details, so a stub-driven run's chain head
#     matches interpreted vs compiled. A BROWSER run's
#     receipts are a different matter — see the trust limit
#     in FRONTEND-REPORT.md: they prove nothing to anyone
#     but the visitor whose machine sealed them.

DOM_KINDS = {"input", "button", "form", "output", "text", "div"}
DOM_EVENTS = {"click", "input", "submit", "change"}

def _dom_registry():
    reg = RUNTIME.get("dom")
    if reg is None:
        reg = RUNTIME["dom"] = {}
        RUNTIME["dom_handlers"] = {}
    return reg

def _dom_el(sel, who):
    reg = _dom_registry()
    if not isinstance(sel, str) or sel not in reg:
        raise OlaError(
            f"DOM FAULT: {who}() names {fmt(sel)}, which this "
            f"program never declared with dom_declare() — a "
            f"frontend program may only touch the elements it "
            f"declares")
    return reg[sel]

def _dom_sel_arg(args, who, n):
    if len(args) != n:
        raise OlaError(f"{who}() takes {n} argument(s), "
                       f"got {len(args)}")
    return args[0]

def _builtin_dom_declare(args):
    _need("dom", "dom_declare")
    sel, kind = _dom_sel_arg(args, "dom_declare", 2), args[1]
    if not isinstance(sel, str) or not sel.startswith("#") \
            or len(sel) < 2 or " " in sel:
        raise OlaError(
            f"dom_declare() needs an id selector like "
            f"\"#miles\", got {fmt(sel)}")
    if kind not in DOM_KINDS:
        raise OlaError(
            f"dom_declare() kind must be one of "
            f"{', '.join(sorted(DOM_KINDS))}, got {fmt(kind)}")
    reg = _dom_registry()
    if sel in reg:
        raise OlaError(
            f"DOM FAULT: {sel} is declared twice — an element "
            f"is declared once, by name")
    reg[sel] = {"selector": sel, "kind": kind, "text": "",
                "value": "", "classes": [], "visible": True}
    receipt("power", f"dom declare {sel} as {kind}")
    return sel

def _builtin_dom_on(args):
    _need("dom", "dom_on")
    sel = _dom_sel_arg(args, "dom_on", 3)
    event, handler = args[1], args[2]
    _dom_el(sel, "dom_on")
    if event not in DOM_EVENTS:
        raise OlaError(
            f"DOM FAULT: Ola has no '{fmt(event)}' DOM event — "
            f"the events are: {', '.join(sorted(DOM_EVENTS))}")
    if not isinstance(handler, Function):
        raise OlaError(
            f"dom_on() handler must be a function — "
            f"dom_on({sel}, \"{event}\", on_event), got "
            f"{fmt(handler)}")
    if len(handler.params) != 1:
        raise OlaError(
            f"dom_on() handler {handler.name}() takes "
            f"{len(handler.params)} argument(s), but a DOM "
            f"event arrives as exactly one record — write it "
            f"as {handler.name}(event)")
    RUNTIME.setdefault("dom_handlers", {})[(sel, event)] = handler
    receipt("power", f"dom on {sel} {event} -> {handler.name}")
    return True

def _dom_event_record(el, event):
    return {"type": event, "selector": el["selector"],
            "value": el["value"], "text": el["text"]}

def _dom_dispatch(sel, event):
    """One event through the stub bridge. Returns True when
    the handler accepted it; a faulting handler is a REFUSAL:
    the DOM stands, the fault's words land in #dom-error when
    declared, a receipt says so, and False comes back. The JS
    bridge (eric.py DOM_RUNTIME) mirrors this rule for rule."""
    el = _dom_el(sel, "dom_fire")
    handler = RUNTIME.get("dom_handlers", {}).get((sel, event))
    if handler is None:
        raise OlaError(
            f"DOM FAULT: no handler is bound to {event} on "
            f"{sel} — bind one with dom_on() first")
    try:
        call_function(handler, [_dom_event_record(el, event)])
    except OlaError as e:
        reg = _dom_registry()
        if "#dom-error" in reg:
            reg["#dom-error"]["text"] = str(e)
            reg["#dom-error"]["visible"] = True
        receipt("power", f"dom event {event} on {sel} refused: {e}")
        return False
    receipt("power", f"dom event {event} on {sel}")
    return True

def _builtin_dom_fire(args):
    _need("dom", "dom_fire")
    sel = _dom_sel_arg(args, "dom_fire", 2)
    if args[1] not in DOM_EVENTS:
        raise OlaError(
            f"DOM FAULT: Ola has no '{fmt(args[1])}' DOM "
            f"event — the events are: "
            f"{', '.join(sorted(DOM_EVENTS))}")
    return _dom_dispatch(sel, args[1])

def _builtin_dom_text(args):
    _need("dom", "dom_text")
    el = _dom_el(_dom_sel_arg(args, "dom_text", 1), "dom_text")
    receipt("power", f"dom text {el['selector']}", el["text"])
    return el["text"]

def _builtin_dom_set_text(args):
    _need("dom", "dom_set_text")
    sel = _dom_sel_arg(args, "dom_set_text", 2)
    el = _dom_el(sel, "dom_set_text")
    el["text"] = fmt(args[1])
    receipt("power", f"dom set text {sel} = {el['text']}")
    return el["text"]

def _builtin_dom_value(args):
    _need("dom", "dom_value")
    el = _dom_el(_dom_sel_arg(args, "dom_value", 1), "dom_value")
    receipt("power", f"dom value {el['selector']}", el["value"])
    return el["value"]

def _builtin_dom_set_value(args):
    _need("dom", "dom_set_value")
    sel = _dom_sel_arg(args, "dom_set_value", 2)
    el = _dom_el(sel, "dom_set_value")
    el["value"] = fmt(args[1])
    receipt("power", f"dom set value {sel} = {el['value']}")
    return el["value"]

def _builtin_dom_show(args):
    _need("dom", "dom_show")
    sel = _dom_sel_arg(args, "dom_show", 1)
    _dom_el(sel, "dom_show")["visible"] = True
    receipt("power", f"dom show {sel}")
    return True

def _builtin_dom_hide(args):
    _need("dom", "dom_hide")
    sel = _dom_sel_arg(args, "dom_hide", 1)
    _dom_el(sel, "dom_hide")["visible"] = False
    receipt("power", f"dom hide {sel}")
    return True

def _builtin_dom_add_class(args):
    _need("dom", "dom_add_class")
    sel = _dom_sel_arg(args, "dom_add_class", 2)
    el = _dom_el(sel, "dom_add_class")
    if str(args[1]) not in el["classes"]:
        el["classes"].append(str(args[1]))
    receipt("power", f"dom add class {sel} {fmt(args[1])}")
    return True

def _builtin_dom_remove_class(args):
    _need("dom", "dom_remove_class")
    sel = _dom_sel_arg(args, "dom_remove_class", 2)
    el = _dom_el(sel, "dom_remove_class")
    if str(args[1]) in el["classes"]:
        el["classes"].remove(str(args[1]))
    receipt("power", f"dom remove class {sel} {fmt(args[1])}")
    return True

def _builtin_dom_has_class(args):
    _need("dom", "dom_has_class")
    sel = _dom_sel_arg(args, "dom_has_class", 2)
    el = _dom_el(sel, "dom_has_class")
    receipt("power", f"dom has class {sel} {fmt(args[1])}")
    return str(args[1]) in el["classes"]

def _builtin_to_number(args):
    # a small core word the frontend needs (an input's value
    # is text; a quote is a number) — carried by the JS
    # backend in the same words; the native backend refuses
    # it by name with every other non-pure call.
    if len(args) != 1:
        raise OlaError(f"to_number() takes 1 argument, "
                       f"got {len(args)}")
    v = args[0]
    if _is_number(v):
        return v
    if isinstance(v, str):
        s = v.strip()
        try:
            return int(s)
        except ValueError:
            pass
        try:
            return float(s)
        except ValueError:
            pass
    raise OlaError(f"to_number({fmt(v)}) is not a number")

def _builtin_pay(args):
    _need("money", "pay")
    amount, to = args
    # Hardened (v1.24, stone #34): pay was the one money verb
    # that never judged its amount — transfer, issue and deal
    # all refuse non-positive amounts through _checked_amount,
    # but pay(-50) succeeded and, worse, ran the money budget
    # BACKWARDS (see _spend). The amount is judged in the same
    # words, before the check-mode inert return, so a check
    # faults a negative payment in an example too.
    amount = _checked_amount(amount, "PAY")
    if _checking():
        return amount
    _spend("money", amount)
    e = _replay_take("pay")
    if e is not None:
        # testified, not repeated: the charge is not made twice
        _replay_expect(e, f"pay {fmt(amount)} to {to}")
        RUNTIME["ledger"].append((amount, to))
        receipt("power", e["detail"])
        return amount
    RUNTIME["ledger"].append((amount, to))
    receipt("power", f"pay {fmt(amount)} to {to}")
    return amount

def _fragments_dir():
    d = os.environ.get(
        "OLA_FRAGMENTS",
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "fragments"))
    os.makedirs(d, exist_ok=True)
    return d

# ------------------------------------------------ money between programs
def _ledger_dir():
    d = os.environ.get(
        "OLA_LEDGER",
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "ledger"))
    os.makedirs(d, exist_ok=True)
    return d

_LEDGER_MEMO = {}

def _parsed_ledger():
    """Every parseable record dict in the ledger directory,
    parsed ONCE per directory state and shared by every
    family view (§24). The memo key is the directory's
    fingerprint — (name, size, mtime) per file — so a record
    sealed, copied in, or rewritten invalidates it exactly.
    Before §24 each family view re-listed and re-parsed the
    whole directory on every call, and a single derivation
    (status + balance, a succession book judging claims
    against stamped activity) paid that scan many times
    over; the parse is now paid once per state, and the
    signature mathematics is scoped and cached (§24)."""
    d = _ledger_dir()
    parts = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        names = []
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            st = os.stat(os.path.join(d, name))
            parts.append((name, st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    key = (d, tuple(parts))
    hit = _LEDGER_MEMO.get(key)
    if hit is not None:
        return hit
    out = []
    for name, _, _ in parts:
        try:
            with open(os.path.join(d, name)) as f:
                rec = json.load(f)
        except Exception:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    while len(_LEDGER_MEMO) >= 4:
        _LEDGER_MEMO.pop(next(iter(_LEDGER_MEMO)))
    _LEDGER_MEMO[key] = out
    return out

def _transfer_payload(rec):
    return (f"{rec['kind']}|{rec['from']}|{rec['to']}|"
            f"{rec['amount']}|{rec['seq']}|{rec['memo']}").encode()

# ------------------------------------------------ identity revocation (§23)
# An identity may revoke ITSELF: one signed record that ends its
# own voice. The record names the identity's next sequence
# position in each ledger family at sealing time (tseq/dseq/
# sseq — the seq its next act in that family would carry).
# Derivation honours it positionally: an act by the revoked
# identity sequenced AT OR AFTER its family's recorded position
# has no voice; acts sequenced BEFORE it stand — history is not
# rewritten. Only the identity itself can seal one (the record
# is signed by the key it kills; there is no argument naming a
# target, so no program can revoke another identity). The
# record rides the same ledger directory as every other record,
# so it distributes by the same copy/merge machinery as
# everything else — and a judge who never receives it is not
# protected by it. That limit is stated, not hidden (§23.4).

REVOCATION_KIND = "identity_revocation"

def _revocation_payload(rec):
    return (f"ola-revocation-v1|{rec['from']}|{rec['tseq']}|"
            f"{rec['dseq']}|{rec['sseq']}|{rec['at']}|"
            f"{rec.get('reason', '')}").encode()

def _verify_revocation_record(rec):
    try:
        if rec.get("kind") != REVOCATION_KIND:
            return False
        pk = bytes.fromhex(rec["pubkey"])
        sig = bytes.fromhex(rec["sig"])
        if len(pk) != 32 or rec["from"] != rec["pubkey"]:
            return False
        for k in ("tseq", "dseq", "sseq"):
            if not isinstance(rec[k], int) or rec[k] < 0:
                return False
        if not _is_number(rec.get("at")) or rec["at"] < 0:
            return False
        if not isinstance(rec.get("reason", ""), str):
            return False
        expect = hashlib.sha256(
            _revocation_payload(rec)).hexdigest()[:24]
        return rec.get("id") == expect and _checkvalid_cached(
            sig, _revocation_payload(rec), pk)
    except Exception:
        return False

def _verified_revocations():
    out, seen = [], set()
    for rec in _parsed_ledger():
        if rec.get("kind") != REVOCATION_KIND:
            continue
        if not _verify_revocation_record(rec):
            continue
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out

def _revocation_boundaries():
    """{pubkey hex: boundary} — for each revoked identity, the
    earliest position ANY of its valid revocations claims, per
    family (component-wise minima: two distress signals from
    one key are combined toward refusal, never toward licence),
    plus the earliest-stamped record as the boundary's face."""
    bounds = {}
    for rec in _verified_revocations():
        pk = rec["from"]
        cur = bounds.get(pk)
        if cur is None:
            bounds[pk] = {"tseq": rec["tseq"],
                          "dseq": rec["dseq"],
                          "sseq": rec["sseq"], "record": rec}
            continue
        for k in ("tseq", "dseq", "sseq"):
            if rec[k] < cur[k]:
                cur[k] = rec[k]
        face = cur["record"]
        if (rec["at"], rec["id"]) < (face["at"], face["id"]):
            cur["record"] = rec
    return bounds

def _silenced(pk_hex, family, seq, bounds):
    """True when a revocation boundary covers this act: the
    act's author is revoked and the act sits at or after the
    family's recorded position."""
    b = bounds.get(pk_hex)
    return b is not None and seq >= b[family]

def _revocation_status_dict(pk_hex):
    fp = eriid.fingerprint(bytes.fromhex(pk_hex))
    b = _revocation_boundaries().get(pk_hex)
    if b is None:
        return {"revoked": False, "from": fp}
    rec = b["record"]
    return {"revoked": True, "from": fp, "id": rec["id"],
            "tseq": b["tseq"], "dseq": b["dseq"],
            "sseq": b["sseq"], "at": rec["at"],
            "reason": rec.get("reason", "")}

def _refuse_if_revoked(verb):
    """Publish-time face of §23: an identity whose revocation
    stands in THIS book may not seal new acts from it. (A book
    that does not hold the record cannot refuse — derivation
    there is equally unprotected. The distribution limit,
    stated at the point of refusal.)"""
    _, pk = _identity()
    b = _revocation_boundaries().get(pk.hex())
    if b is not None:
        rec = b["record"]
        raise OlaError(
            f"IDENTITY REVOKED: {verb} refused — this identity "
            f"revoked itself (record {rec['id']}, stamped "
            f"{rec['at']}); its acts at or after the "
            f"revocation's positions carry no voice in any "
            f"judge holding that record, and this book holds it")

def _publish_revocation(reason):
    sk, pk = _identity()
    me = pk.hex()
    rec = {"kind": REVOCATION_KIND, "from": me,
           "tseq": sum(1 for r in _verified_transfers()
                       if r["from"] == me),
           "dseq": sum(1 for r in _verified_deal_records()
                       if r["from"] == me),
           "sseq": sum(1 for r in _verified_succ_records()
                       if r["from"] == me),
           "at": _now(), "reason": reason, "pubkey": me}
    rec["id"] = hashlib.sha256(
        _revocation_payload(rec)).hexdigest()[:24]
    rec["sig"] = eriid.sign(_revocation_payload(rec), sk, pk).hex()
    path = os.path.join(_ledger_dir(), rec["id"] + ".json")
    with open(path, "w") as f:
        json.dump(rec, f, indent=1)
    if RUNTIME["atomic_stack"]:
        RUNTIME["atomic_stack"][-1]["files"].setdefault(path, None)
    return rec

def _builtin_identity_revoke(args):
    _need("identity", "identity_revoke")
    reason = str(args[0]) if args else ""
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"identity_revoke by {me}"
    if _checking():
        return {"revoked": True, "from": me}
    e = _replay_take("identity_revoke")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "revocation status")
        receipt("power", detail, data)
        return json.loads(data)
    existing = _revocation_boundaries().get(pk.hex())
    if existing is not None:
        rec = existing["record"]
        raise OlaError(
            f"IDENTITY REVOCATION REFUSED: this identity "
            f"already stands revoked (record {rec['id']}, "
            f"stamped {rec['at']}) — an identity is revoked "
            f"once; the record stands and a second adds "
            f"nothing")
    _publish_revocation(reason)
    status = _revocation_status_dict(pk.hex())
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_identity_revoked(args):
    # free, like succession_status: anyone may ask whether a
    # revocation stands for a key in this book
    to_pk = _checked_key(args[0], "identity_revoked")
    if _checking():
        return {"revoked": False,
                "from": eriid.fingerprint(to_pk)}
    return _revocation_status_dict(to_pk.hex())

def _verified_transfers(only=None):
    """Every issuance/transfer in the ledger whose signature still
    verifies, deduped by id. A rewritten record has no voice here —
    it simply does not move any balance. With `only` (a pubkey
    hex), records touching neither side of that key are not
    verified at all: they cannot move its balance nor count
    toward its sequence, so the derivation's answer is identical
    whether they are verified or never looked at (§24) — and
    junk addressed to strangers costs a derivation nothing."""
    out, seen = [], set()
    bounds = _revocation_boundaries()
    for rec in _parsed_ledger():
        if rec.get("kind") not in ("transfer", "issue", "escrow",
                               "release", "refund"):
            continue
        if only is not None and rec.get("from") != only \
                and rec.get("to") != only:
            continue
        try:
            pk = bytes.fromhex(rec["pubkey"])
            sig = bytes.fromhex(rec["sig"])
        except Exception:
            continue
        if not _checkvalid_cached(sig, _transfer_payload(rec), pk):
            continue
        if _silenced(rec["from"], "tseq", rec["seq"], bounds):
            # §23: at or after its author's revocation position
            # the act has no voice; before it, it stands
            continue
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out

def _balance_of(pk_hex):
    bal = 0
    for rec in _verified_transfers(only=pk_hex):
        if rec["kind"] == "issue":
            if rec["to"] == pk_hex:
                bal += rec["amount"]
        else:
            if rec["to"] == pk_hex:
                bal += rec["amount"]
            if rec["from"] == pk_hex:
                bal -= rec["amount"]
    # escrow: money promised in a deal is not spendable money.
    # While a deal stands offered/accepted/delivered the amount is
    # held out of the offerer's balance; on release it lands with
    # the counterparty; on refund it was never gone. On EXPIRY
    # (v1.7) it was never gone either — the deadline passed with
    # no delivery in time, so derivation simply stops holding it:
    # no refund act exists and none is needed. A tampered
    # deal record evaporates from the book, so it can neither hold
    # nor move a single unit.
    for deal in _deal_book(only=pk_hex).values():
        offer = deal["offer"]
        if deal["state"] in ("refunded", "expired"):
            continue
        if offer["from"] == pk_hex:
            bal -= offer["amount"]
        if deal["state"] == "released" and offer["to"] == pk_hex:
            bal += offer["amount"]
    return bal

def _publish_transfer(kind, to_hex, amount, memo):
    sk, pk = _identity()
    seq = sum(1 for r in _verified_transfers(only=pk.hex())
              if r["from"] == pk.hex())
    rec = {"kind": kind, "from": pk.hex(), "to": to_hex,
           "amount": amount, "seq": seq, "memo": memo,
           "pubkey": pk.hex()}
    rec["id"] = hashlib.sha256(
        _transfer_payload(rec)).hexdigest()[:24]
    rec["sig"] = eriid.sign(_transfer_payload(rec), sk, pk).hex()
    path = os.path.join(_ledger_dir(), rec["id"] + ".json")
    with open(path, "w") as f:
        json.dump(rec, f, indent=1)
    return rec, path

def _checked_amount(amount, who):
    if not _is_number(amount) or amount <= 0:
        raise OlaError(
            f"{who} REFUSED: the amount must be positive, "
            f"got {fmt(amount)}")
    return int(amount) if float(amount).is_integer() else amount

def _checked_deadline(v):
    if not _is_number(v) or v <= 0 or int(v) != v:
        raise OlaError(
            "DEAL REFUSED: a deadline must be a whole number of "
            f"epoch seconds (see now()), got {fmt(v)}")
    return int(v)

def _checked_key(to_hex, who):
    try:
        to_pk = bytes.fromhex(str(to_hex))
    except ValueError:
        raise OlaError(f"{who} expects a public key (hex)")
    if len(to_pk) != 32:
        raise OlaError(f"{who} expects a public key (hex)")
    return to_pk

def _builtin_transfer(args):
    _need("money", "transfer")
    _need("identity", "transfer")
    to_pk = _checked_key(args[0], "transfer")
    amount = _checked_amount(args[1], "TRANSFER")
    memo = str(args[2]) if len(args) > 2 else ""
    if _checking():
        return {"id": "check-inert", "amount": amount}
    _, pk = _identity()
    bal = _balance_of(pk.hex())
    if amount > bal:
        raise OlaError(
            f"INSUFFICIENT FUNDS: {eriid.fingerprint(pk)} holds "
            f"{fmt(bal)} but tried to send {fmt(amount)} — a program "
            f"cannot pay what it does not provably have")
    _spend("money", amount)
    detail = f"transfer {fmt(amount)} to {eriid.fingerprint(to_pk)}"
    if memo:
        detail += f" — {memo}"
    e = _replay_take("transfer")
    if e is not None:
        # testified, not repeated: the money is not sent twice
        _replay_expect(e, detail)
        receipt("power", detail)
        return {"id": "replayed", "amount": amount}
    _refuse_if_revoked("transfer")
    rec, path = _publish_transfer("transfer", to_pk.hex(), amount,
                                  memo)
    if RUNTIME["atomic_stack"]:
        # an atomic rollback must un-send: register the file as
        # not-having-existed in the innermost frame
        RUNTIME["atomic_stack"][-1]["files"].setdefault(path, None)
    receipt("power", detail)
    return {"id": rec["id"], "from": eriid.fingerprint(pk),
            "to": eriid.fingerprint(to_pk), "amount": amount}

def _builtin_issue(args):
    _need("issue", "issue")
    _need("identity", "issue")
    amount = _checked_amount(args[0], "ISSUANCE")
    _, pk = _identity()
    to_pk = _checked_key(args[1], "issue") if len(args) > 1 else pk
    if _checking():
        return {"id": "check-inert", "amount": amount}
    detail = f"issue {fmt(amount)} to {eriid.fingerprint(to_pk)}"
    e = _replay_take("issue")
    if e is not None:
        _replay_expect(e, detail)
        receipt("power", detail)
        return {"id": "replayed", "amount": amount}
    _refuse_if_revoked("issue")
    rec, path = _publish_transfer("issue", to_pk.hex(), amount, "")
    if RUNTIME["atomic_stack"]:
        RUNTIME["atomic_stack"][-1]["files"].setdefault(path, None)
    receipt("power", detail)
    return {"id": rec["id"], "to": eriid.fingerprint(to_pk),
            "amount": amount}

# ------------------------------------------------ the deal between programs
# A contract as testimony. An offer escrows money the moment it is
# signed — the amount leaves the offerer's spendable balance until
# the deal settles. Only the counterparty can accept and deliver;
# only the offerer can release (after accept + deliver) or refund
# (only before accept). Every step is a signed record in the ledger;
# state is DERIVED from the verified record set, never stored, so a
# rewritten record simply loses its voice and the deal falls back
# to whatever the surviving testimony proves. Derivation is set-
# based: a refund that meets an accept on sync is void (acceptance
# binds), a deliver that arrives before its accept counts the
# moment the accept lands. No referee — the records themselves are
# the contract.
#
# The Clock (v1.7) adds the one thing v1.2 deliberately left out:
# time. An offer may carry a signed DEADLINE (epoch seconds,
# inside the offer's payload, so it cannot be stretched without
# the offer evaporating). Deal acts are stamped with their
# signing time, also inside their payloads. Expiry is then just
# one more derived state: past the deadline with no in-time
# delivery, a deal reads EXPIRED and its escrow is not held (see
# _balance_of) — no refund act, no seller cooperation, derivation
# alone frees it. An accept or delivery stamped after the
# deadline does not bind, and one with no stamp cannot prove it
# was in time. A deal delivered in time is never un-settled by
# the clock later. Offers with no deadline keep the old behaviour
# exactly: bound until settled.
DEAL_KINDS = ("deal_offer", "deal_accept", "deal_deliver",
              "deal_release", "deal_refund", "deal_dispute",
              "deal_resolve", "deal_expire")

def _now():
    """The stated evaluation time, in epoch seconds: OLA_NOW
    pins it when set (a test hook — proofs travel in time
    instead of sleeping), otherwise the machine's wall clock.
    Everything the clock touches — the stamps on new deal
    records, a deadline's passing — is a pure function of the
    verified records plus this one stated time, so two machines
    evaluating the same records at the same stated time derive
    the same world. The trust assumption, stated plainly: a
    machine can lie to ITSELF about its own clock, but it
    cannot rewrite a signed deadline or a signed stamp, and
    counterparties evaluating honestly reach the same state."""
    v = os.environ.get("OLA_NOW")
    if v:
        try:
            return int(float(v))
        except ValueError:
            pass
    return int(time.time())

def _builtin_now(args):
    # a free read, like balance: anyone may ask what time it is
    return _now()

TEMPLATE_NOTE = "genologos-template:"

def _parse_expect(expect):
    """'genologos:<fragments-name>:<source-sha256>' or None."""
    if not isinstance(expect, str):
        return None
    parts = expect.split(":")
    if len(parts) != 3 or parts[0] != "genologos":
        return None
    name, digest = parts[1], parts[2]
    if len(name) != 24 or len(digest) != 64:
        return None
    try:
        bytes.fromhex(name); bytes.fromhex(digest)
    except ValueError:
        return None
    return name, digest

def _parse_resolve(text):
    """The dispute rule an offer names (SPEC §21.2):
    'mutual' or 'arbiter:<pubkey-hex>' — anything else is no
    rule at all. Returns ('mutual', None), ('arbiter', hex),
    or None. A 'fact:' rule is named in the design and NOT
    built — it parses as no rule here, and deal_offer refuses
    it by name rather than sealing a rule nobody can derive."""
    if not isinstance(text, str):
        return None
    if text == "mutual":
        return ("mutual", None)
    if text.startswith("arbiter:"):
        key = text[len("arbiter:"):]
        try:
            raw = bytes.fromhex(key)
        except ValueError:
            return None
        if len(raw) == 32:
            return ("arbiter", raw.hex())
    return None

def _checked_resolve(v):
    text = str(v)
    parsed = _parse_resolve(text)
    if parsed is None:
        raise OlaError(
            "DEAL REFUSED: the resolve rule must read 'mutual' "
            "or 'arbiter:<pubkey-hex>' — the rule both parties "
            f"agree to before any dispute exists; got {text!r}. "
            "A 'fact:' rule is named in the design and not "
            "built: bridge testimony seals engine runs, and no "
            "fact-attestation family exists yet to judge by")
    kind, key = parsed
    return "mutual" if kind == "mutual" else f"arbiter:{key}"

def _template_delivery_settles(offer, deliveries):
    """The template sale, derived: a delivery whose note carries a
    template that assembles the offer's named fragments — authored
    by the seller — into exactly the program hash the buyer escrowed
    against settles the deal by itself. The template reaches the
    buyer in the same signed record that pays the seller, so neither
    side can take the goods or the money without the other moving."""
    parsed = _parse_expect(offer.get("expect", ""))
    if not parsed or not deliveries:
        return False
    name, digest = parsed
    path = os.path.join(_fragments_dir(), name + ".json")
    try:
        with open(path) as f:
            frags = json.load(f)
    except Exception:
        return False
    if frags.get("pubkey") != offer["to"]:
        return False
    try:
        if erigen.fragments_name(frags) != name:
            return False
    except Exception:
        return False
    for rec in deliveries:
        note = rec.get("note", "")
        if not note.startswith(TEMPLATE_NOTE):
            continue
        try:
            template = json.loads(note[len(TEMPLATE_NOTE):])
            source = erigen.assemble(frags, template)
        except Exception:
            continue
        if hashlib.sha256(source).hexdigest() == digest:
            return True
    return False

def _deal_payload(rec):
    if rec["kind"] == "deal_offer":
        if rec.get("resolve") is not None:
            # v4 (§21.2): the dispute rule is inside the signed
            # payload, with the deadline slot held open (empty
            # when the offer carries no clock) and the signing
            # stamp — rewrite the rule and the offer evaporates
            return (f"ola-deal-v4|offer|{rec['from']}|{rec['to']}|"
                    f"{rec['amount']}|{rec['seq']}|{rec['terms']}|"
                    f"{rec.get('expect', '')}|"
                    f"{rec.get('deadline', '')}|{rec['at']}|"
                    f"{rec['resolve']}").encode()
        if rec.get("deadline") is not None:
            # v3: the deadline AND the offer's own signing time
            # are inside the signed payload — stretch either and
            # the offer evaporates like any rewritten record
            return (f"ola-deal-v3|offer|{rec['from']}|{rec['to']}|"
                    f"{rec['amount']}|{rec['seq']}|{rec['terms']}|"
                    f"{rec.get('expect', '')}|{rec['deadline']}|"
                    f"{rec['at']}").encode()
        if rec.get("expect"):
            return (f"ola-deal-v2|offer|{rec['from']}|{rec['to']}|"
                    f"{rec['amount']}|{rec['seq']}|{rec['terms']}|"
                    f"{rec['expect']}").encode()
        return (f"ola-deal-v1|offer|{rec['from']}|{rec['to']}|"
                f"{rec['amount']}|{rec['seq']}|{rec['terms']}").encode()
    act = rec["kind"][len("deal_"):]
    if rec["kind"] == "deal_resolve":
        # §21.5: the outcome is inside the payload — rewrite
        # release into refund and the record evaporates
        return (f"ola-deal-v3|resolve|{rec['deal']}|{rec['from']}|"
                f"{rec['seq']}|{rec.get('note', '')}|"
                f"{rec['at']}|{rec['outcome']}").encode()
    if rec.get("at") is not None:
        # v2 act: the signing time is inside the payload, so a
        # delivery's in-time-ness is itself testimony
        return (f"ola-deal-v2|{act}|{rec['deal']}|{rec['from']}|"
                f"{rec['seq']}|{rec.get('note', '')}|"
                f"{rec['at']}").encode()
    return (f"ola-deal-v1|{act}|{rec['deal']}|{rec['from']}|"
            f"{rec['seq']}|{rec.get('note', '')}").encode()

def _verify_deal_record(rec):
    """A deal record stands only if it is well-formed AND its
    signature verifies AND its id is the hash of its own payload —
    so no field can be quietly rewritten after signing."""
    try:
        if rec.get("kind") not in DEAL_KINDS:
            return False
        pk = bytes.fromhex(rec["pubkey"])
        sig = bytes.fromhex(rec["sig"])
        if len(pk) != 32 or rec["from"] != rec["pubkey"]:
            return False
        if not isinstance(rec["seq"], int) or rec["seq"] < 0:
            return False
        if rec["kind"] == "deal_offer":
            if len(bytes.fromhex(rec["to"])) != 32:
                return False
            if rec["to"] == rec["from"]:
                return False
            if not _is_number(rec["amount"]) or rec["amount"] <= 0:
                return False
            if not isinstance(rec["terms"], str):
                return False
            if rec.get("expect") and \
                    _parse_expect(rec["expect"]) is None:
                return False
            if rec.get("deadline") is not None:
                # a clocked offer must carry a sane deadline and
                # the signing stamp its v3 payload signs over
                if not _is_number(rec["deadline"]) or \
                        rec["deadline"] <= 0:
                    return False
                if not _is_number(rec.get("at")) or rec["at"] < 0:
                    return False
            if rec.get("resolve") is not None:
                # a ruled offer (§21.2): the rule must parse —
                # a rule nobody can derive is no rule — and the
                # signing stamp its v4 payload signs over must
                # stand (the deadline slot may stand empty)
                if _parse_resolve(rec["resolve"]) is None:
                    return False
                if not _is_number(rec.get("at")) or rec["at"] < 0:
                    return False
        elif rec["kind"] == "deal_resolve":
            # §21.5: the outcome is signed; it must be one of
            # the two words, and the stamp must stand
            if rec.get("outcome") not in ("release", "refund"):
                return False
            if not isinstance(rec["deal"], str) or \
                    not isinstance(rec.get("note", ""), str):
                return False
            if not _is_number(rec.get("at")) or rec["at"] < 0:
                return False
        elif rec["kind"] in ("deal_dispute", "deal_expire"):
            # §21.3/§21.1: these acts speak about time — a
            # dispute with no stamp cannot prove it was timely,
            # a closing with no stamp seals nothing
            if not isinstance(rec["deal"], str) or \
                    not isinstance(rec.get("note", ""), str):
                return False
            if not _is_number(rec.get("at")) or rec["at"] < 0:
                return False
        else:
            if not isinstance(rec["deal"], str) or \
                    not isinstance(rec.get("note", ""), str):
                return False
            if rec.get("at") is not None and \
                    (not _is_number(rec["at"]) or rec["at"] < 0):
                return False
        expect = hashlib.sha256(
            _deal_payload(rec)).hexdigest()[:24]
        return rec.get("id") == expect and _checkvalid_cached(
            sig, _deal_payload(rec), pk)
    except Exception:
        return False

def _verified_deal_records(only=None):
    """With `only` (a pubkey hex), only the deals that key is
    a party to are verified — the offers touching it, and
    those deals' acts (§24). A balance derivation asks
    exactly that question (what escrow touches this key);
    deals between strangers are never verified for it."""
    parsed = [r for r in _parsed_ledger()
              if r.get("kind") in DEAL_KINDS]
    if only is not None:
        deal_ids = {r.get("id") for r in parsed
                    if r["kind"] == "deal_offer"
                    and (r.get("from") == only
                         or r.get("to") == only)}
        parsed = [r for r in parsed
                  if (r["kind"] == "deal_offer"
                      and (r.get("from") == only
                           or r.get("to") == only))
                  or (r["kind"] != "deal_offer"
                      and r.get("deal") in deal_ids)]
    out, seen = [], set()
    bounds = _revocation_boundaries()
    for rec in parsed:
        if not _verify_deal_record(rec):
            continue
        if _silenced(rec["from"], "dseq", rec["seq"], bounds):
            continue
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out

def _deal_book(now=None, only=None):
    """Every standing deal, state derived from verified testimony.
    Acts by the wrong party never count, whatever they claim.
    `now` is the stated evaluation time (default _now()): expiry
    is derived from the records plus that time, nothing else.
    `only` scopes verification to one key's deals (§24) — the
    derived book then holds exactly that key's deals, derived
    identically to their entries in the full book."""
    if now is None:
        now = _now()
    offers, acts = {}, {}
    for rec in _verified_deal_records(only=only):
        if rec["kind"] == "deal_offer":
            offers[rec["id"]] = rec
        else:
            acts.setdefault(rec["deal"], []).append(rec)
    book = {}
    for deal_id, offer in offers.items():
        mine = acts.get(deal_id, [])
        def _has(kind, who):
            return [r for r in mine if r["kind"] == kind
                    and r["from"] == who]
        deadline = offer.get("deadline")
        accept_acts = _has("deal_accept", offer["to"])
        deliver_acts = _has("deal_deliver", offer["to"])
        if deadline is None:
            accepted = bool(accept_acts)
            deliveries = deliver_acts if accepted else []
        else:
            # the clock judges acts by their own signed stamps:
            # an accept or delivery stamped after the deadline
            # does not bind, and one with no stamp cannot prove
            # it was in time
            def _in_time(r):
                return r.get("at") is not None \
                    and r["at"] <= deadline
            accepted = any(_in_time(r) for r in accept_acts)
            deliveries = [r for r in deliver_acts if _in_time(r)] \
                if accepted else []
        released = (bool(_has("deal_release", offer["from"]))
                    and bool(deliveries)) or \
            _template_delivery_settles(offer, deliveries)
        refunded = bool(_has("deal_refund", offer["from"])) \
            and not accepted
        # ---- the exit (§21): dispute, resolution, closing ----
        # Dispute records count only from the two parties, and
        # on a clocked deal only when stamped in time — the
        # same judgement deal_dispute passes at publish time,
        # re-derived here so a planted record derives to
        # nothing. A dispute can only open over a deal that
        # stands accepted or delivered; over a deal already
        # settled by the ordinary path it is inert.
        parties = (offer["from"], offer["to"])
        dispute_acts = [r for r in mine
                        if r["kind"] == "deal_dispute"
                        and r["from"] in parties]
        timely_disputes = [r for r in dispute_acts
                           if deadline is None
                           or (r.get("at") is not None
                               and r["at"] <= deadline)]
        settled_plain = released or refunded
        dispute_open = bool(timely_disputes) and not settled_plain \
            and (accepted or bool(deliveries))
        rule = _parse_resolve(offer.get("resolve")) \
            if offer.get("resolve") else ("mutual", None)
        resolved_outcome = None
        if dispute_open and rule is not None:
            resolve_acts = [r for r in mine
                            if r["kind"] == "deal_resolve"]
            if rule[0] == "arbiter":
                words = [r for r in resolve_acts
                         if r["from"] == rule[1]]
                if words:
                    resolved_outcome = max(
                        words, key=lambda r: r["seq"])["outcome"]
            else:
                standing = {}
                for who in parties:
                    words = [r for r in resolve_acts
                             if r["from"] == who]
                    if words:
                        standing[who] = max(
                            words, key=lambda r: r["seq"])["outcome"]
                if len(standing) == 2 and \
                        len(set(standing.values())) == 1:
                    resolved_outcome = standing[parties[0]]
        dispute_outcome = None
        if resolved_outcome == "refund":
            refunded = True
            dispute_outcome = "refund"
        elif resolved_outcome == "release" and deliveries:
            released = True
            dispute_outcome = "release"
        # the deal stands disputed exactly when a dispute is
        # open and no resolution has settled it (a release
        # outcome with no delivery behind it settles nothing,
        # so dispute_outcome stays None and the freeze holds)
        disputed = dispute_open and dispute_outcome is None
        expire_sealed = deadline is not None and any(
            r["kind"] == "deal_expire" and r["from"] in parties
            and r.get("at") is not None and r["at"] > deadline
            for r in mine)
        expired = deadline is not None and now > deadline \
            and not released and not refunded and not deliveries \
            and not disputed
        if released:
            state = "released"
        elif refunded:
            state = "refunded"
        elif disputed:
            state = "disputed"
        elif expired:
            state = "expired"
        elif deliveries:
            state = "delivered"
        elif accepted:
            state = "accepted"
        else:
            state = "offered"
        note = ""
        if deliveries:
            note = sorted(deliveries,
                          key=lambda r: r["id"])[0].get("note", "")
        book[deal_id] = {"offer": offer, "state": state,
                         "note": note,
                         "disputes": len(dispute_acts),
                         "dispute_outcome": dispute_outcome,
                         "expire_sealed": expire_sealed}
    return book

def _deal_status_dict(deal_id, deal):
    offer = deal["offer"]
    status = {"id": deal_id, "state": deal["state"],
              "amount": offer["amount"], "terms": offer["terms"],
              "from": eriid.fingerprint(bytes.fromhex(offer["from"])),
              "to": eriid.fingerprint(bytes.fromhex(offer["to"])),
              "expect": offer.get("expect", ""),
              "note": deal["note"]}
    if offer.get("deadline") is not None:
        status["deadline"] = offer["deadline"]
    if offer.get("resolve") is not None:
        status["resolve"] = offer["resolve"]
    if deal.get("disputes"):
        status["disputes"] = deal["disputes"]
    if deal.get("dispute_outcome"):
        status["dispute_outcome"] = deal["dispute_outcome"]
    if deal.get("expire_sealed"):
        status["expire_sealed"] = True
    return status

def _publish_deal_record(rec):
    sk, pk = _identity()
    if rec["kind"] != "deal_offer" or \
            rec.get("deadline") is not None or \
            rec.get("resolve") is not None:
        # acts are stamped with their signing time, and so is a
        # clocked or ruled offer — the stamp rides inside the
        # payload (see _deal_payload), so it is testimony, not
        # decoration. A plain offer needs no stamp: nothing
        # derives from it.
        rec["at"] = _now()
    rec["seq"] = sum(1 for r in _verified_deal_records()
                     if r["from"] == pk.hex())
    rec["pubkey"] = pk.hex()
    rec["id"] = hashlib.sha256(
        _deal_payload(rec)).hexdigest()[:24]
    rec["sig"] = eriid.sign(_deal_payload(rec), sk, pk).hex()
    path = os.path.join(_ledger_dir(), rec["id"] + ".json")
    with open(path, "w") as f:
        json.dump(rec, f, indent=1)
    if RUNTIME["atomic_stack"]:
        # an atomic rollback must un-sign: the record file is
        # registered as not-having-existed, exactly like a transfer
        RUNTIME["atomic_stack"][-1]["files"].setdefault(path, None)
    return rec

def _need_deal_grants(verb):
    _need("money", verb)
    _need("identity", verb)

def _builtin_deal_offer(args):
    _need_deal_grants("deal_offer")
    to_pk = _checked_key(args[0], "deal_offer")
    amount = _checked_amount(args[1], "DEAL")
    terms = str(args[2]) if len(args) > 2 else ""
    expect = str(args[3]) if len(args) > 3 else ""
    deadline = None
    if len(args) > 4:
        # the deadline slot takes a number, or "" — the
        # explicit "no clock" a ruled offer names when it
        # wants the sixth argument without the fifth (§21.2)
        if isinstance(args[4], str) and args[4] == "":
            deadline = None
        else:
            deadline = _checked_deadline(args[4])
    resolve = _checked_resolve(args[5]) if len(args) > 5 else None
    if expect and _parse_expect(expect) is None:
        raise OlaError(
            "DEAL REFUSED: expect must read "
            "'genologos:<fragments-name>:<source-sha256>' — the "
            "fragments name and program hash from the published "
            "fragments doc")
    _, pk = _identity()
    if to_pk == pk:
        raise OlaError("DEAL REFUSED: a program cannot make a deal "
                       "with itself — escrow needs a counterparty")
    detail = (f"deal_offer {fmt(amount)} to "
              f"{eriid.fingerprint(to_pk)} — {terms[:48]}")
    if deadline is not None:
        detail += f" — deadline {deadline}"
    if resolve is not None:
        detail += f" — resolve {resolve}"
    if _checking():
        shaped = {"id": "check-inert", "state": "offered",
                  "amount": amount, "terms": terms, "expect": expect,
                  "from": eriid.fingerprint(pk),
                  "to": eriid.fingerprint(to_pk), "note": ""}
        if deadline is not None:
            shaped["deadline"] = deadline
        if resolve is not None:
            shaped["resolve"] = resolve
        return shaped
    e = _replay_take("deal_offer")
    if e is not None:
        # testified, not repeated: the escrow is not locked twice,
        # and the recorded deal id rides home in the receipt data
        _replay_expect(e, detail)
        data = _replay_data(e, "deal status")
        receipt("power", detail, data)
        return json.loads(data)
    if deadline is not None and deadline <= _now():
        raise OlaError(
            f"DEAL REFUSED: the deadline {deadline} is already "
            f"past (it is now {_now()}) — an offer born expired "
            f"escrows nothing and binds no one; name a time "
            f"still to come")
    bal = _balance_of(pk.hex())
    if amount > bal:
        raise OlaError(
            f"DEAL REFUSED: {eriid.fingerprint(pk)} holds "
            f"{fmt(bal)} provably (escrowed funds are not "
            f"spendable) but tried to escrow {fmt(amount)} — a "
            f"program cannot promise what it does not provably have")
    _spend("money", amount)
    rec = {"kind": "deal_offer", "from": pk.hex(),
           "to": to_pk.hex(), "amount": amount, "terms": terms}
    if expect:
        rec["expect"] = expect
    if deadline is not None:
        rec["deadline"] = deadline
    if resolve is not None:
        rec["resolve"] = resolve
    _refuse_if_revoked("deal_offer")
    rec = _publish_deal_record(rec)
    status = _deal_status_dict(rec["id"], _deal_book()[rec["id"]])
    receipt("power", detail, json.dumps(status))
    return status

def _deal_act(verb, args):
    _need_deal_grants(verb)
    deal_id = str(args[0])
    note = str(args[1]) if len(args) > 1 else ""
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"{verb} {deal_id} by {me}"
    if verb == "deal_deliver" and note:
        detail += f" — {note[:48]}"
    if _checking():
        state = {"deal_accept": "accepted",
                 "deal_deliver": "delivered",
                 "deal_release": "released",
                 "deal_refund": "refunded"}[verb]
        return {"id": deal_id, "state": state, "amount": 0,
                "terms": "", "from": me, "to": me, "expect": "",
                "note": note}
    e = _replay_take(verb)
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "deal status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _deal_book()
    if deal_id not in book:
        raise OlaError(
            f"DEAL REFUSED: no standing deal with id {deal_id} — "
            f"the offer does not verify, or was never made")
    deal = book[deal_id]
    offer, state = deal["offer"], deal["state"]
    if state == "expired":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} expired at "
            f"{offer['deadline']} — the deadline passed with no "
            f"delivery in time, so the escrow returned to the "
            f"offerer by derivation; no act can settle it now")
    if state == "disputed":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} stands disputed — "
            f"the escrow is frozen until the offer's resolve "
            f"rule settles it (deal_resolve); no other act "
            f"moves a disputed deal")
    offerer = eriid.fingerprint(bytes.fromhex(offer["from"]))
    counterparty = eriid.fingerprint(bytes.fromhex(offer["to"]))
    if verb in ("deal_accept", "deal_deliver"):
        if pk.hex() != offer["to"]:
            raise OlaError(
                f"DEAL REFUSED: only the counterparty "
                f"({counterparty}) can {verb[5:]} deal {deal_id}; "
                f"you are {me}")
    else:
        if pk.hex() != offer["from"]:
            raise OlaError(
                f"DEAL REFUSED: only the offerer ({offerer}) can "
                f"{verb[5:]} deal {deal_id}; you are {me}")
    if verb == "deal_accept" and state != "offered":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state}, not "
            f"offered — only a standing offer can be accepted")
    if verb == "deal_deliver" and offer.get("expect"):
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} escrows against a "
            f"Genologos template — deliver it with "
            f"deal_deliver_template(id, fragments, template), so "
            f"the template and the payment move in one record")
    if verb == "deal_deliver" and state != "accepted":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state}, not "
            f"accepted — delivery follows acceptance")
    if verb == "deal_release" and state != "delivered":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state}, not "
            f"delivered — escrow releases only after the "
            f"counterparty has accepted AND delivered")
    if verb == "deal_refund" and state != "offered":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state}, not "
            f"offered — once accepted, the escrow is bound and "
            f"can only release on delivery")
    _refuse_if_revoked(verb)
    _publish_deal_record({"kind": verb, "deal": deal_id,
                          "from": pk.hex(), "note": note})
    status = _deal_status_dict(deal_id, _deal_book()[deal_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_deal_accept(args):
    return _deal_act("deal_accept", args)

def _builtin_deal_deliver(args):
    return _deal_act("deal_deliver", args)

def _builtin_deal_release(args):
    return _deal_act("deal_release", args)

def _builtin_deal_refund(args):
    return _deal_act("deal_refund", args)

def _builtin_deal_deliver_template(args):
    # The template sale: fragments are already public (they ride
    # the road as noise); the template is the asset. Delivering it
    # IS the settlement — derivation pays the seller the moment a
    # valid template lands in the signed delivery record, and the
    # buyer reads the template out of that same record's note.
    _need_deal_grants("deal_deliver_template")
    _need("files", "deal_deliver_template")
    deal_id = str(args[0])
    frag_path, tmpl_path = str(args[1]), str(args[2])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"deal_deliver_template {deal_id} by {me}"
    if _checking():
        return {"id": deal_id, "state": "released", "amount": 0,
                "terms": "", "from": me, "to": me, "expect": "",
                "note": ""}
    e = _replay_take("deal_deliver_template")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "deal status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _deal_book()
    if deal_id not in book:
        raise OlaError(
            f"DEAL REFUSED: no standing deal with id {deal_id} — "
            f"the offer does not verify, or was never made")
    deal = book[deal_id]
    offer, state = deal["offer"], deal["state"]
    if pk.hex() != offer["to"]:
        raise OlaError(
            f"DEAL REFUSED: only the counterparty can deliver the "
            f"template for deal {deal_id}; you are {me}")
    parsed = _parse_expect(offer.get("expect", ""))
    if not parsed:
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} escrows against no "
            f"template — deliver it with deal_deliver(id, note)")
    if state == "expired":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} expired at "
            f"{offer['deadline']} — a template delivered after "
            f"the deadline pays nothing; derivation has already "
            f"returned the escrow to the buyer")
    if state == "disputed":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} stands disputed — "
            f"the escrow is frozen until the offer's resolve "
            f"rule settles it (deal_resolve); no other act "
            f"moves a disputed deal")
    if state not in ("accepted", "delivered"):
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state} — a template "
            f"delivers only after acceptance, and a settled deal "
            f"needs no second delivery")
    name, digest = parsed
    try:
        with open(frag_path) as f:
            frags = json.load(f)
        with open(tmpl_path) as f:
            template = json.load(f)
    except OSError as ex:
        raise OlaError(f"cannot read a Genologos file: "
                       f"{ex.strerror or ex}")
    except ValueError:
        raise OlaError("a Genologos file is not valid JSON — it "
                       "was rewritten or never scattered")
    if frags.get("pubkey") != offer["to"] or \
            erigen.fragments_name(frags) != name:
        raise OlaError(
            "DEAL REFUSED: these fragments are not the ones the "
            "buyer escrowed against (name or author differs) — "
            "nothing was delivered, nothing moved")
    try:
        source = erigen.assemble(frags, template)
    except ValueError as ex:
        raise OlaError(f"DEAL REFUSED: {ex} — nothing was "
                       f"delivered, nothing moved")
    if hashlib.sha256(source).hexdigest() != digest:
        raise OlaError(
            "DEAL REFUSED: the template assembles a program, but "
            "not the one the buyer escrowed against — nothing was "
            "delivered, nothing moved")
    # the fragments half must be where derivation (and the buyer)
    # can find it: the fragments collection, like scatter leaves it
    home = os.path.join(_fragments_dir(), name + ".json")
    if not os.path.exists(home):
        _note_file_for_atomic(home)
        with open(home, "w") as f:
            json.dump(frags, f, indent=1)
    note = TEMPLATE_NOTE + json.dumps(template, sort_keys=True,
                                      separators=(",", ":"))
    _refuse_if_revoked("deal_deliver_template")
    _publish_deal_record({"kind": "deal_deliver", "deal": deal_id,
                          "from": pk.hex(), "note": note})
    status = _deal_status_dict(deal_id, _deal_book()[deal_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_deal_status(args):
    # free, like balance: anyone may inspect a contract's standing
    deal_id = str(args[0])
    if _checking():
        return {"id": deal_id, "state": "unknown", "amount": 0,
                "terms": "", "from": "", "to": "", "expect": "",
                "note": ""}
    book = _deal_book()
    if deal_id not in book:
        raise OlaError(f"no standing deal with id {deal_id}")
    return _deal_status_dict(deal_id, book[deal_id])

def _builtin_read_deals(args):
    # only deals whose testimony still verifies — a rewritten
    # offer has no voice here, and holds no money
    if _checking():
        return []
    book = _deal_book()
    return [_deal_status_dict(deal_id, book[deal_id])
            for deal_id in sorted(book)]

# ---------------------------------------------------------------
# The Deal's exit (SPEC §21, Road v2 step 3). The Clock gave a
# clocked deal expiry by derivation; these verbs give the deal
# its closing testimony (deal_expire), its contested path
# (deal_dispute), and its settlement under the rule the offer
# named before the fight (deal_resolve). Every rule they
# enforce at publish time is re-derived in _deal_book, so a
# record planted in the ledger derives to exactly what an
# honestly published one does.

def _exit_shaped(deal_id, state, me, note=""):
    return {"id": deal_id, "state": state, "amount": 0,
            "terms": "", "from": me, "to": me, "expect": "",
            "note": note}

def _exit_book_or_refuse(verb, deal_id):
    book = _deal_book()
    if deal_id not in book:
        raise OlaError(
            f"DEAL REFUSED: no standing deal with id {deal_id} — "
            f"the offer does not verify, or was never made")
    return book[deal_id]

def _builtin_deal_expire(args):
    _need_deal_grants("deal_expire")
    deal_id = str(args[0])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"deal_expire {deal_id} by {me}"
    if _checking():
        return _exit_shaped(deal_id, "expired", me)
    e = _replay_take("deal_expire")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "deal status")
        receipt("power", detail, data)
        return json.loads(data)
    deal = _exit_book_or_refuse("deal_expire", deal_id)
    offer, state = deal["offer"], deal["state"]
    if pk.hex() not in (offer["from"], offer["to"]):
        raise OlaError(
            f"DEAL REFUSED: only a party to deal {deal_id} can "
            f"seal its closing; you are {me}")
    if state != "expired":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state}, not "
            f"expired — there is no closing to seal; expiry is "
            f"derived from the deadline and the stated time, "
            f"and only an expired deal closes")
    if deal["expire_sealed"]:
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} already carries its "
            f"closing testimony — one closing per deal, and "
            f"the first stands")
    _refuse_if_revoked("deal_expire")
    _publish_deal_record({"kind": "deal_expire", "deal": deal_id,
                          "from": pk.hex(), "note": ""})
    status = _deal_status_dict(deal_id, _deal_book()[deal_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_deal_dispute(args):
    _need_deal_grants("deal_dispute")
    deal_id = str(args[0])
    note = str(args[1]) if len(args) > 1 else ""
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"deal_dispute {deal_id} by {me}"
    if note:
        detail += f" — {note[:48]}"
    if _checking():
        return _exit_shaped(deal_id, "disputed", me, note)
    e = _replay_take("deal_dispute")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "deal status")
        receipt("power", detail, data)
        return json.loads(data)
    deal = _exit_book_or_refuse("deal_dispute", deal_id)
    offer, state = deal["offer"], deal["state"]
    if pk.hex() not in (offer["from"], offer["to"]):
        raise OlaError(
            f"DEAL REFUSED: only a party to deal {deal_id} can "
            f"dispute it; you are {me}")
    if state == "disputed":
        # already open: this record is evidence in the open
        # dispute, sealed under the same verb (§21.3)
        pass
    elif state not in ("accepted", "delivered"):
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state} — a "
            f"dispute opens only over an accepted or delivered "
            f"deal; an unaccepted offer needs no dispute (the "
            f"offerer refunds, the counterparty walks away), "
            f"and a settled deal is settled")
    if offer.get("deadline") is not None and state != "disputed" \
            and _now() > offer["deadline"]:
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id}'s deadline "
            f"{offer['deadline']} has passed — a dispute "
            f"stamped now cannot prove it opened in time; the "
            f"deal stands as the book derives it")
    _refuse_if_revoked("deal_dispute")
    _publish_deal_record({"kind": "deal_dispute", "deal": deal_id,
                          "from": pk.hex(), "note": note})
    status = _deal_status_dict(deal_id, _deal_book()[deal_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_deal_resolve(args):
    _need_deal_grants("deal_resolve")
    deal_id = str(args[0])
    outcome = str(args[1]) if len(args) > 1 else ""
    note = str(args[2]) if len(args) > 2 else ""
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"deal_resolve {deal_id} by {me} — {outcome}"
    if _checking():
        return _exit_shaped(deal_id, "disputed", me, note)
    e = _replay_take("deal_resolve")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "deal status")
        receipt("power", detail, data)
        return json.loads(data)
    if outcome not in ("release", "refund"):
        raise OlaError(
            f"DEAL REFUSED: a resolution names 'release' or "
            f"'refund' — the escrow goes to the counterparty "
            f"or home to the offerer; got {outcome!r}")
    deal = _exit_book_or_refuse("deal_resolve", deal_id)
    offer, state = deal["offer"], deal["state"]
    if state != "disputed":
        raise OlaError(
            f"DEAL REFUSED: deal {deal_id} is {state}, not "
            f"disputed — there is no open dispute to resolve")
    rule = _parse_resolve(offer.get("resolve")) \
        if offer.get("resolve") else ("mutual", None)
    if rule[0] == "arbiter":
        if pk.hex() != rule[1]:
            arbiter = eriid.fingerprint(bytes.fromhex(rule[1]))
            raise OlaError(
                f"DEAL REFUSED: deal {deal_id} resolves under "
                f"an arbiter rule — only the named arbiter "
                f"({arbiter}) seals the outcome; a party's "
                f"remedy is evidence (deal_dispute), not "
                f"verdicts. You are {me}")
    else:
        if pk.hex() not in (offer["from"], offer["to"]):
            raise OlaError(
                f"DEAL REFUSED: deal {deal_id} resolves by "
                f"mutual agreement — only its two parties seal "
                f"the outcome; you are {me}")
    _refuse_if_revoked("deal_resolve")
    _publish_deal_record({"kind": "deal_resolve", "deal": deal_id,
                          "from": pk.hex(), "note": note,
                          "outcome": outcome})
    status = _deal_status_dict(deal_id, _deal_book()[deal_id])
    receipt("power", detail, json.dumps(status))
    return status

# ---------------------------------------------------------------
# Succession (SPEC §22, Road v2 step 3): attested continuity
# after key loss. A lost key is lost — nothing here signs as
# the grantor, ever. What a grant seals is standing: the
# successor's publicly judgable claim, derived from the
# grantor's pre-sealed grant and the grantor's stamped
# silence. The family writes no record any money or deal
# derivation reads (every book filters by kind), so it can
# never move a balance by standing in a ledger.

SUCC_KINDS = ("succession_grant", "succession_claim",
              "succession_revoke", "succession_contest",
              "succession_withdraw", "succession_reaffirm",
              "succession_recover")

def _succ_payload(rec):
    if rec["kind"] == "succession_grant":
        # A grant carrying H-1 policy fields (challenge,
        # witnesses, recovery — §22.9) seals under the v2
        # payload; a plain grant seals EXACTLY as it did
        # before §22.9 existed, so pre-H-1 books and judges
        # see no difference anywhere a policy was never
        # committed.
        if any(k in rec for k in
               ("challenge", "witnesses", "recovery")):
            ch = rec.get("challenge")
            wit = ",".join(rec.get("witnesses") or [])
            return (
                f"ola-succession-v2|grant|{rec['from']}|"
                f"{rec['seq']}|{rec['successor']}|"
                f"{rec['silence']}|{rec['scope']}|"
                f"{rec['at']}|"
                f"{'' if ch is None else ch}|{wit}|"
                f"{rec.get('recovery') or ''}").encode()
        return (f"ola-succession-v1|grant|{rec['from']}|"
                f"{rec['seq']}|{rec['successor']}|"
                f"{rec['silence']}|{rec['scope']}|"
                f"{rec['at']}").encode()
    if rec["kind"] == "succession_claim":
        return (f"ola-succession-v1|claim|{rec['grant']}|"
                f"{rec['from']}|{rec['seq']}|"
                f"{rec.get('note', '')}|{rec['at']}").encode()
    if rec["kind"] == "succession_contest":
        return (f"ola-succession-v1|contest|{rec['grant']}|"
                f"{rec['from']}|{rec['seq']}|"
                f"{rec['at']}").encode()
    if rec["kind"] == "succession_withdraw":
        return (f"ola-succession-v1|withdraw|{rec['contest']}|"
                f"{rec['from']}|{rec['seq']}|"
                f"{rec['at']}").encode()
    if rec["kind"] == "succession_reaffirm":
        return (f"ola-succession-v1|reaffirm|{rec['grant']}|"
                f"{rec['from']}|{rec['seq']}|"
                f"{rec['at']}").encode()
    if rec["kind"] == "succession_recover":
        return (f"ola-succession-v1|recover|{rec['grant']}|"
                f"{rec['from']}|{rec['seq']}|"
                f"{rec['at']}").encode()
    return (f"ola-succession-v1|revoke|{rec['grant']}|"
            f"{rec['from']}|{rec['seq']}|{rec['at']}").encode()

def _verify_succ_record(rec):
    try:
        if rec.get("kind") not in SUCC_KINDS:
            return False
        pk = bytes.fromhex(rec["pubkey"])
        sig = bytes.fromhex(rec["sig"])
        if len(pk) != 32 or rec["from"] != rec["pubkey"]:
            return False
        if not isinstance(rec["seq"], int) or rec["seq"] < 0:
            return False
        if not _is_number(rec.get("at")) or rec["at"] < 0:
            return False
        if rec["kind"] == "succession_grant":
            if len(bytes.fromhex(rec["successor"])) != 32:
                return False
            if rec["successor"] == rec["from"]:
                return False
            if not _is_number(rec["silence"]) or \
                    rec["silence"] <= 0 or \
                    int(rec["silence"]) != rec["silence"]:
                return False
            if not isinstance(rec["scope"], str):
                return False
            # §22.9 policy fields (v2 payload): a challenge
            # is a whole number of seconds >= 0; witnesses
            # are distinct keys, never the grantor; a
            # recovery commitment is a key FINGERPRINT (the
            # policy names a hash — the key stays offline
            # and unexposed until it acts) and may name
            # neither the grantor's nor the successor's key:
            # a recovery key that is either live key of the
            # line is no separation at all, and a grant
            # claiming otherwise evaporates.
            if "challenge" in rec and \
                    rec["challenge"] is not None:
                if not _is_number(rec["challenge"]) or \
                        rec["challenge"] < 0 or \
                        int(rec["challenge"]) != rec["challenge"]:
                    return False
            if "witnesses" in rec and \
                    rec["witnesses"] is not None:
                wit = rec["witnesses"]
                if not isinstance(wit, list):
                    return False
                seen_w = set()
                for wk in wit:
                    if len(bytes.fromhex(wk)) != 32:
                        return False
                    if wk == rec["from"] or wk in seen_w:
                        return False
                    seen_w.add(wk)
            if "recovery" in rec and rec["recovery"] is not None:
                rp = rec["recovery"]
                if not isinstance(rp, str) or \
                        not rp.startswith("ola:") or \
                        len(rp) != 20:
                    return False
                int(rp[4:], 16)
                if rp == eriid.fingerprint(pk):
                    return False
                if rp == eriid.fingerprint(
                        bytes.fromhex(rec["successor"])):
                    return False
        else:
            if rec["kind"] == "succession_withdraw":
                if not isinstance(rec["contest"], str):
                    return False
            elif not isinstance(rec["grant"], str):
                return False
            if rec["kind"] == "succession_claim" and \
                    not isinstance(rec.get("note", ""), str):
                return False
        expect = hashlib.sha256(
            _succ_payload(rec)).hexdigest()[:24]
        return rec.get("id") == expect and _checkvalid_cached(
            sig, _succ_payload(rec), pk)
    except Exception:
        return False

def _verified_succ_records(only=None):
    """With `only` (a pubkey hex), only that author's records
    are verified — exact for the two questions that ask it
    (an author's next sequence, an author's stamped
    activity); the succession BOOK always derives from the
    full view, since standing is a property of whole
    grantor lines (§24)."""
    out, seen = [], set()
    bounds = _revocation_boundaries()
    for rec in _parsed_ledger():
        if rec.get("kind") not in SUCC_KINDS:
            continue
        if only is not None and rec.get("from") != only:
            continue
        if not _verify_succ_record(rec):
            continue
        if _silenced(rec["from"], "sseq", rec["seq"], bounds):
            continue
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out

def _stamped_activity(pk_hex, upto=None):
    """The latest signing stamp an identity left in this
    ledger's stamped families — deal acts, clocked and ruled
    offers, succession records — at or before `upto` (all of
    them, when upto is None). Transfers carry no stamp and
    are not counted: succession's silence is judged only
    over testimony that can prove when it happened (§22.3)."""
    latest = None
    for rec in _verified_deal_records() + \
            _verified_succ_records(only=pk_hex):
        if rec["from"] != pk_hex:
            continue
        at = rec.get("at")
        if at is None:
            continue
        if upto is not None and at > upto:
            continue
        if latest is None or at > latest:
            latest = at
    return latest

def _succ_fork_groups(grants):
    """{(from, seq): [grant, ...]} for positions claimed by
    two or more DISTINCT grants — a fork in the grantor's
    own sequence (§22.8)."""
    by_pos = {}
    for g in grants:
        by_pos.setdefault((g["from"], g["seq"]), []).append(g)
    return {pos: gs for pos, gs in by_pos.items()
            if len({g["id"] for g in gs}) > 1}

# ------------------------------------------------------------
# §22.9 (H-1) — theft-hardening derivation. The design stone
# is H1-SUCCESSION-THEFT-DESIGN.md; the owner's ruling was
# Q1 = 1A (pre-committed challenge window), Q2 = 2A/2B
# (contest franchise: the predecessor's successor plus its
# named witnesses), Q3 = 3A (a contest marks the superseding
# grant CONTESTED), Q4 = 4A (a pre-committed recovery key).
# The spine, in the stone's own words: protection flows from
# pre-commitment only — a line that pre-committed nothing is
# protected by none of this, and derivation says so.

def _succ_position_grant(grantor, seq, grants, revokes):
    """The resolved grant at one sequence position: the
    unique grant there, or the sole unrevoked survivor of a
    fork (§22.8), or None — no grant, a live fork, or a dead
    position."""
    at = [g for g in grants if g["from"] == grantor
          and g["seq"] == seq]
    ids = {g["id"] for g in at}
    if len(ids) == 1:
        return at[0]
    if not ids:
        return None
    revoked = {r["grant"] for r in revokes
               if r["from"] == grantor}
    surv = [g for g in at if g["id"] not in revoked]
    if len({g["id"] for g in surv}) == 1:
        return surv[0]
    return None

def _succ_predecessor(grant, grants, revokes):
    """The resolved grant at the highest position below
    `grant`'s in the same line, or None — no position below,
    or that position is an unresolved fork (the descent
    stops at a fork: its branches are contested testimony,
    not a predecessor)."""
    below = {g["seq"] for g in grants
             if g["from"] == grant["from"]
             and g["seq"] < grant["seq"]}
    if not below:
        return None
    return _succ_position_grant(grant["from"], max(below),
                                grants, revokes)

def _succ_is_superseding(grant, grants, revokes):
    """A grant SUPERSEDES when it changes who the successor
    is: its successor differs from every grant at the
    position it replaces. A line's first grant and a
    same-successor renewal supersede nothing, and carry no
    friction in any option of the design."""
    below = [g for g in grants if g["from"] == grant["from"]
             and g["seq"] < grant["seq"]]
    if not below:
        return False
    top_below = max(g["seq"] for g in below)
    return all(g["successor"] != grant["successor"]
               for g in below if g["seq"] == top_below)

def _succ_window(grant, grants, revokes):
    """The challenge window (seconds) gating a superseding
    grant's claimability (Q1 = 1A): the `challenge` the
    PREDECESSOR grant pre-committed in its own payload. The
    grant a supersession replaces sets the price of
    replacing it — a thief sealing the superseding grant
    cannot shorten a window the original grantor sealed.
    No pre-commitment, no window (the stone's spine)."""
    if not _succ_is_superseding(grant, grants, revokes):
        return 0
    pred = _succ_predecessor(grant, grants, revokes)
    if pred is None:
        return 0
    ch = pred.get("challenge")
    return int(ch) if _is_number(ch) and ch > 0 else 0

def _succ_franchise(grant, grants, revokes):
    """The keys entitled to contest THIS grant's
    supersession (Q2 = 2A/2B): the predecessor grant's
    successor, plus the witnesses the predecessor named.
    The contest right is itself pre-committed testimony in
    the grant being replaced — never a public free-for-all
    (2C was rejected as a griefing surface)."""
    pred = _succ_predecessor(grant, grants, revokes)
    if pred is None:
        return set()
    keys = {pred["successor"]}
    keys.update(pred.get("witnesses") or [])
    return keys

def _succ_recovery_act_for(rec, grant):
    """Whether `rec` is a valid recovery act naming
    `grant`: the grant carries a recovery policy and the
    act's signer is the key the policy committed — judged
    by fingerprint, because the policy names a hash."""
    pol = grant.get("recovery")
    if not pol or rec.get("grant") != grant["id"]:
        return False
    return eriid.fingerprint(bytes.fromhex(rec["from"])) == pol

def _succ_recovery_target(grantor, grants, recovers):
    """The grant a valid recovery act restores (Q4 = 4A),
    or None. The latest-stamped valid act governs; an act
    naming another line's grant, or signed by any key but
    the committed one, is testimony derivation ignores."""
    by_id = {g["id"]: g for g in grants}
    best = None
    for r in recovers:
        g = by_id.get(r["grant"])
        if g is None or g["from"] != grantor:
            continue
        if not _succ_recovery_act_for(r, g):
            continue
        if best is None or r["at"] > best[0]:
            best = (r["at"], g["id"])
    return best[1] if best else None

def _succ_contests_on(grant, grants, contests, withdraws,
                      reaffirms, recovers, revokes, upto=None):
    """The contests derivation honours against `grant` at
    stamp `upto` (the whole book, when upto is None). A
    contest counts when it names a superseding grant and
    its author held the franchise the predecessor committed
    (Q2); it stops counting once ENDED at or after its own
    stamp (and at or before `upto`, for the bounded
    question) by the author's withdrawal, the grantor's
    reaffirmation, or a valid recovery act naming the
    grant — the recovery path rules (Q3 = 3A). A contest
    from a key with no standing under the franchise derives
    to nothing, here and everywhere."""
    if not _succ_is_superseding(grant, grants, revokes):
        return []
    franchise = _succ_franchise(grant, grants, revokes)
    out = []
    for c in contests:
        if c["grant"] != grant["id"] or \
                c["from"] not in franchise:
            continue
        if upto is not None and c["at"] > upto:
            continue
        ended = False
        for wd in withdraws:
            if wd["contest"] == c["id"] and \
                    wd["from"] == c["from"] and \
                    wd["at"] >= c["at"] and \
                    (upto is None or wd["at"] <= upto):
                ended = True
        for ra in reaffirms:
            if ra["grant"] == grant["id"] and \
                    ra["from"] == grant["from"] and \
                    ra["at"] >= c["at"] and \
                    (upto is None or ra["at"] <= upto):
                ended = True
        for rc in recovers:
            if _succ_recovery_act_for(rc, grant) and \
                    rc["at"] >= c["at"] and \
                    (upto is None or rc["at"] <= upto):
                ended = True
        if not ended:
            out.append(c)
    return out

def _succ_effective_grant(grantor, at, grants, revokes,
                          recovers):
    """The grant whose successor may stand at stamp `at`.
    Standing follows sequence (§22.2), walked back past
    superseding grants whose pre-committed challenge
    window has not run at `at` (§22.9): a supersession is
    public testimony the moment it seals, but it is not
    EFFECTIVE until its window runs, and the grant it
    replaces remains the line's effective grant meanwhile —
    continuity is not broken, only change is slowed. A
    grant sealed after `at` is never effective at `at`
    (its window has, at best, not begun). A recovery
    target is effective at every stamp once a valid act
    stands in the book — the recovery path rules the line.
    A forked top position (§22.8) leaves the line with no
    effective grant, at any stamp, until it resolves."""
    target = _succ_recovery_target(grantor, grants, recovers)
    mine = [g for g in grants if g["from"] == grantor]
    if target is not None:
        for g in mine:
            if g["id"] == target:
                return g
        return None
    if not mine:
        return None
    top_seq = max(g["seq"] for g in mine)
    g = _succ_position_grant(grantor, top_seq, grants,
                             revokes)
    if g is None:
        return None
    while g is not None:
        if at >= g["at"] + _succ_window(g, grants, revokes):
            return g
        g = _succ_predecessor(g, grants, revokes)
    return None

def _succ_standing_id(grantor, grants, revokes, recovers=()):
    """The grantor's standing grant id — or None when no
    grant stands. None arises when the grantor has no
    grants, or when the latest position is CONTESTED: two
    or more unrevoked grants claim the top seq and
    derivation crowns neither (§22.8). A fork at the top
    resolves only when the grantor has revoked all but one
    branch; the survivor then stands. Below the top, the
    sequence rule is untouched: standing follows the
    grantor's latest seq, fork or no fork (battery f-ii).
    A valid recovery act (§22.9) overrides the sequence
    outright: the grant it restores IS the standing grant,
    whatever was sealed after it."""
    target = _succ_recovery_target(grantor, grants, recovers)
    if target is not None:
        return target
    mine = [g for g in grants if g["from"] == grantor]
    if not mine:
        return None
    top_seq = max(g["seq"] for g in mine)
    top = [g for g in mine if g["seq"] == top_seq]
    if len({g["id"] for g in top}) == 1:
        return top[0]["id"]
    revoked_ids = {r["grant"] for r in revokes
                   if r["from"] == grantor}
    survivors = [g for g in top if g["id"] not in revoked_ids]
    if len(survivors) == 1:
        return survivors[0]["id"]
    return None

def _succ_claim_stands(grant, claim, grants, revokes,
                       contests, withdraws, reaffirms,
                       recovers, stood_lines):
    """The §22.3 judgement, extended by §22.9 — from the
    records alone, no stated time anywhere in it.
    `stood_lines` holds the grantors whose line already
    carries a standing claim from an earlier stamp: the
    book judges claims in stamp order, and a line's
    standing, once stood, is not claimed twice (§22.4's
    doctrine, applied to the line)."""
    if claim["from"] != grant["successor"]:
        return False
    if claim["grant"] != grant["id"]:
        return False
    if grant["from"] in stood_lines:
        return False
    # a valid recovery act restoring a DIFFERENT grant of
    # this line un-stands this claim, whenever it was
    # stamped — the claim remains in the book as overridden
    # testimony (§22.9, Q4 = 4A)
    target = _succ_recovery_target(grant["from"], grants,
                                   recovers)
    if target is not None and target != grant["id"]:
        return False
    # the grant must be the line's EFFECTIVE grant at the
    # claim's stamp — sequence, walked back past unripe
    # supersessions and unresolved forks (§§22.8–22.9)
    eff = _succ_effective_grant(grant["from"], claim["at"],
                                grants, revokes, recovers)
    if eff is None or eff["id"] != grant["id"]:
        return False
    for rv in revokes:
        if rv["grant"] == grant["id"] and \
                rv["from"] == grant["from"] and \
                rv["at"] <= claim["at"]:
            return False
    # an honoured contest on this grant, sealed at or
    # before the claim and not ended by then, bars the
    # claim while it stands (§22.9, Q3 = 3A)
    if _succ_contests_on(grant, grants, contests, withdraws,
                         reaffirms, recovers, revokes,
                         upto=claim["at"]):
        return False
    last = _stamped_activity(grant["from"], upto=claim["at"])
    if last is None:
        last = grant["at"]
    # the silence runs from the grantor's LAST stamped
    # activity (the grant itself is the floor): the claim
    # stands iff that activity is at least `silence` old at
    # the claim's stamp — any stamped act inside the window
    # pushes `last` into it and the claim fails on the same
    # arithmetic, so the two phrasings are one judgement
    return claim["at"] - last >= grant["silence"]

def _succ_book():
    recs = _verified_succ_records()
    grants = [r for r in recs if r["kind"] == "succession_grant"]
    claims = [r for r in recs if r["kind"] == "succession_claim"]
    revokes = [r for r in recs
               if r["kind"] == "succession_revoke"]
    contests = [r for r in recs
                if r["kind"] == "succession_contest"]
    withdraws = [r for r in recs
                 if r["kind"] == "succession_withdraw"]
    reaffirms = [r for r in recs
                 if r["kind"] == "succession_reaffirm"]
    recovers = [r for r in recs
                if r["kind"] == "succession_recover"]
    forks = _succ_fork_groups(grants)
    by_id = {g["id"]: g for g in grants}

    def judge_claims(recovery_records):
        """Standing claims, judged in stamp order: the
        earliest claim on a line that passes every test IS
        the line's claim, and no later claim on that line
        stands beside it (§22.9)."""
        stood, stood_lines = {}, set()
        for c in sorted(claims,
                        key=lambda c: (c["at"], c["seq"],
                                       c["id"])):
            g = by_id.get(c["grant"])
            if g is None:
                continue
            if _succ_claim_stands(
                    g, c, grants, revokes, contests,
                    withdraws, reaffirms, recovery_records,
                    stood_lines):
                stood[g["id"]] = c
                stood_lines.add(g["from"])
        return stood

    standing_claims = judge_claims(recovers)
    # the same book judged with recovery acts disregarded:
    # a claim that stands THERE but not here was un-stood
    # by the recovery path, and is reported as overridden
    # testimony — never erased, never silently dropped
    shadow_claims = judge_claims([])

    book = {}
    for g in grants:
        mine = [x for x in grants if x["from"] == g["from"]]
        top_seq = max(x["seq"] for x in mine)
        standing_id = _succ_standing_id(g["from"], grants,
                                        revokes, recovers)
        superseded = standing_id != g["id"]
        my_revokes = [r for r in revokes
                      if r["grant"] == g["id"]
                      and r["from"] == g["from"]]
        forked = forks.get((g["from"], g["seq"]), [])
        contested_with = sorted(x["id"] for x in forked
                                if x["id"] != g["id"])
        # a live contest: this grant sits at the standing
        # position, its position is forked, it is itself
        # unrevoked, and the fork is unresolved — derivation
        # names the position CONTESTED instead of crowning
        # one branch by record order (§22.8)
        contested = (g["seq"] == top_seq and bool(forked)
                     and not my_revokes and standing_id is None)
        standing_claim = standing_claims.get(g["id"])
        # an honoured succession contest (§22.9) on the
        # standing grant names the same state by the other
        # mechanism: the position is not forked, it is
        # ANSWERED — and derivation crowns nothing while
        # the contest stands
        active_contests = _succ_contests_on(
            g, grants, contests, withdraws, reaffirms,
            recovers, revokes)
        succ_contested = (standing_id == g["id"]
                          and bool(active_contests))
        overridden_claim = None
        if standing_claim is None and \
                _succ_recovery_target(g["from"], grants,
                                      recovers) not in \
                (None, g["id"]):
            overridden_claim = shadow_claims.get(g["id"])
        if standing_claim is not None:
            state = "claimed"
        elif my_revokes:
            state = "revoked"
        elif contested:
            state = "contested"
        elif succ_contested:
            state = "contested"
        elif superseded:
            state = "superseded"
        else:
            state = "granted"
        entry = {"grant": g, "state": state,
                 "claim": standing_claim}
        if contested_with:
            entry["contested_with"] = contested_with
        if _succ_is_superseding(g, grants, revokes):
            pred = _succ_predecessor(g, grants, revokes)
            entry["supersedes"] = pred["id"] if pred else None
            entry["challenge_window"] = _succ_window(
                g, grants, revokes)
            entry["claimable_at"] = \
                g["at"] + entry["challenge_window"]
        if active_contests:
            entry["contests"] = sorted(
                c["id"] for c in active_contests)
            entry["contested_by"] = sorted({
                eriid.fingerprint(bytes.fromhex(c["from"]))
                for c in active_contests})
        if overridden_claim is not None:
            entry["overridden_claim"] = overridden_claim
        if standing_id == g["id"] and \
                _succ_recovery_target(g["from"], grants,
                                      recovers) == g["id"]:
            entry["recovery_restored"] = True
        if standing_claim is not None:
            later = _stamped_activity(g["from"])
            if later is not None and later > standing_claim["at"]:
                entry["grantor_active_since"] = later
        book[g["id"]] = entry
    return book

def _succ_status_dict(grant_id, entry):
    g = entry["grant"]
    status = {"id": grant_id, "state": entry["state"],
              "from": eriid.fingerprint(bytes.fromhex(g["from"])),
              "successor": eriid.fingerprint(
                  bytes.fromhex(g["successor"])),
              "silence": g["silence"], "scope": g["scope"],
              "at": g["at"]}
    # the grant's own pre-committed policy (§22.9), read
    # straight from its sealed payload: the challenge it
    # sets on its OWN replacement, the witnesses it names
    # for that fight, and the recovery commitment — a
    # fingerprint, never the key
    if g.get("challenge") is not None:
        status["challenge"] = g["challenge"]
    if g.get("witnesses"):
        status["witnesses"] = [
            eriid.fingerprint(bytes.fromhex(wk))
            for wk in g["witnesses"]]
    if g.get("recovery"):
        status["recovery"] = g["recovery"]
    if entry["claim"] is not None:
        status["claim_at"] = entry["claim"]["at"]
        status["claim_note"] = entry["claim"].get("note", "")
    if entry.get("overridden_claim") is not None:
        oc = entry["overridden_claim"]
        status["claim_at"] = oc["at"]
        status["claim_note"] = oc.get("note", "")
        status["claim_overridden"] = True
    if entry.get("contested_with") is not None:
        status["contested_with"] = entry["contested_with"]
    if entry.get("supersedes") is not None or \
            "challenge_window" in entry:
        status["supersedes"] = entry.get("supersedes")
        status["challenge_window"] = entry["challenge_window"]
        status["claimable_at"] = entry["claimable_at"]
    if entry.get("contests") is not None:
        status["contests"] = entry["contests"]
        status["contested_by"] = entry["contested_by"]
    if entry.get("recovery_restored"):
        status["recovery_restored"] = True
    if entry.get("grantor_active_since") is not None:
        status["grantor_active_since"] = \
            entry["grantor_active_since"]
    return status

def _publish_succ_record(rec):
    sk, pk = _identity()
    rec["at"] = _now()
    rec["seq"] = sum(1 for r in _verified_succ_records(
        only=pk.hex()) if r["from"] == pk.hex())
    rec["pubkey"] = pk.hex()
    rec["id"] = hashlib.sha256(
        _succ_payload(rec)).hexdigest()[:24]
    rec["sig"] = eriid.sign(_succ_payload(rec), sk, pk).hex()
    path = os.path.join(_ledger_dir(), rec["id"] + ".json")
    with open(path, "w") as f:
        json.dump(rec, f, indent=1)
    if RUNTIME["atomic_stack"]:
        RUNTIME["atomic_stack"][-1]["files"].setdefault(path, None)
    return rec

def _succ_shaped(grant_id, state, me):
    return {"id": grant_id, "state": state, "from": me,
            "successor": me, "silence": 0, "scope": "", "at": 0}

def _builtin_succession_grant(args):
    _need("identity", "succession_grant")
    to_pk = _checked_key(args[0], "succession_grant")
    silence = args[1] if len(args) > 1 else None
    if not _is_number(silence) or silence <= 0 or \
            int(silence) != silence:
        raise OlaError(
            "SUCCESSION REFUSED: the silence must be a whole "
            f"number of seconds greater than zero, got "
            f"{fmt(silence) if _is_number(silence) else repr(silence)} "
            "— it is the quiet the successor must outwait "
            "before the claim can stand")
    silence = int(silence)
    scope = str(args[2]) if len(args) > 2 else ""
    # §22.9 policy slots (all optional, all pre-commitment):
    # a challenge window in whole seconds, a list of witness
    # keys, and a recovery KEY whose fingerprint the grant
    # commits. Absent (omitted, "" or nothing) means the
    # line pre-commits nothing on that axis, and derivation
    # protects it on that axis not at all.
    challenge = None
    if len(args) > 3 and args[3] is not None and args[3] != "":
        if not _is_number(args[3]) or args[3] < 0 or \
                int(args[3]) != args[3]:
            raise OlaError(
                "SUCCESSION REFUSED: the challenge window "
                "must be a whole number of seconds, zero or "
                f"more, got "
                f"{fmt(args[3]) if _is_number(args[3]) else repr(args[3])} "
                "— it is the notice period a supersession "
                "of THIS grant must outwait before it can "
                "be claimed")
        challenge = int(args[3])
    witnesses = []
    if len(args) > 4 and args[4] is not None and args[4] != "":
        if not isinstance(args[4], list):
            raise OlaError(
                "SUCCESSION REFUSED: the witnesses must be a "
                "list of public keys — the keys this grant "
                "arms to contest its own supersession")
        for wk in args[4]:
            wpk = _checked_key(wk, "succession_grant")
            if wpk.hex() in witnesses:
                raise OlaError(
                    "SUCCESSION REFUSED: witness "
                    f"{eriid.fingerprint(wpk)} is named "
                    "twice — a witness list is a set of "
                    "keys, not a weighting")
            witnesses.append(wpk.hex())
    recovery_fp = None
    if len(args) > 5 and args[5] is not None and args[5] != "":
        rpk = _checked_key(args[5], "succession_grant")
        recovery_fp = eriid.fingerprint(rpk)
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    if to_pk == pk:
        raise OlaError(
            "SUCCESSION REFUSED: an identity cannot name itself "
            "its own successor — succession is continuity in "
            "another's hands, or it is nothing")
    if pk.hex() in witnesses:
        raise OlaError(
            "SUCCESSION REFUSED: an identity cannot witness "
            "its own grant — a witness watches the grantor's "
            "line from outside it; the grantor's own word is "
            "the reaffirmation, not a witness")
    if recovery_fp is not None and recovery_fp == me:
        raise OlaError(
            "SUCCESSION REFUSED: the recovery key must be a "
            "SEPARATE key from the grantor's — a policy "
            "naming this very key gives a thief holding it "
            "the override too, and recovers nothing")
    if recovery_fp is not None and \
            recovery_fp == eriid.fingerprint(to_pk):
        raise OlaError(
            "SUCCESSION REFUSED: the recovery key must be "
            "separate from the successor's key — the "
            "recovery key is the grantor's cold key, held "
            "offline and used for nothing else; the "
            "successor is a live key of the line")
    detail = (f"succession_grant to "
              f"{eriid.fingerprint(to_pk)} — silence {silence} "
              f"— {scope[:48]}")
    if challenge is not None:
        detail += f" — challenge {challenge}"
    if witnesses:
        detail += f" — witnesses {len(witnesses)}"
    if recovery_fp is not None:
        detail += f" — recovery {recovery_fp}"
    if _checking():
        return _succ_shaped("check-inert", "granted", me)
    e = _replay_take("succession_grant")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    _refuse_if_revoked("succession_grant")
    rec = {"kind": "succession_grant", "from": pk.hex(),
           "successor": to_pk.hex(), "silence": silence,
           "scope": scope}
    if challenge is not None:
        rec["challenge"] = challenge
    if witnesses:
        rec["witnesses"] = witnesses
    if recovery_fp is not None:
        rec["recovery"] = recovery_fp
    rec = _publish_succ_record(rec)
    status = _succ_status_dict(rec["id"], _succ_book()[rec["id"]])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_succession_claim(args):
    _need("identity", "succession_claim")
    grant_id = str(args[0])
    note = str(args[1]) if len(args) > 1 else ""
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"succession_claim {grant_id} by {me}"
    if _checking():
        return _succ_shaped(grant_id, "granted", me)
    e = _replay_take("succession_claim")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _succ_book()
    if grant_id not in book:
        raise OlaError(
            f"SUCCESSION REFUSED: no standing grant with id "
            f"{grant_id} — the grant does not verify, or was "
            f"never sealed")
    entry = book[grant_id]
    grant = entry["grant"]
    if pk.hex() != grant["successor"]:
        successor = eriid.fingerprint(
            bytes.fromhex(grant["successor"]))
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} names "
            f"{successor} as successor; you are {me} — standing "
            f"cannot be claimed by a stranger")
    if entry["state"] == "claimed":
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} already "
            f"carries a standing claim — succession, once "
            f"stood, is not claimed twice")
    for other_id, other in book.items():
        if other_id != grant_id and \
                other["grant"]["from"] == grant["from"] and \
                other["state"] == "claimed":
            raise OlaError(
                f"SUCCESSION REFUSED: this line already "
                f"carries a standing claim, on grant "
                f"{other_id} — a line's standing, once "
                f"stood, is not claimed twice; the claim "
                f"that stands is the line's word until the "
                f"recovery path rules otherwise")
    if entry["state"] == "revoked":
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} was revoked "
            f"by its grantor while the grantor lived — the "
            f"grant is dead and no claim stands on it")
    if entry["state"] == "contested" and \
            entry.get("contests"):
        who = ", ".join(entry.get("contested_by", []))
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} is "
            f"CONTESTED — a succession contest stands "
            f"against its supersession (contested by "
            f"{who}); no claim stands on a contested "
            f"supersession while the contest stands. The "
            f"contest ends by the contestant's withdrawal, "
            f"the grantor's reaffirmation, or the line's "
            f"recovery path — never by a claim slipping "
            f"past it")
    if entry["state"] == "contested":
        others = ", ".join(entry.get("contested_with", []))
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} is "
            f"CONTESTED — two validly signed grants claim "
            f"sequence {grant['seq']} from "
            f"{eriid.fingerprint(bytes.fromhex(grant['from']))} "
            f"(this one and {others}); derivation crowns "
            f"neither, and no claim stands on a contested "
            f"position. The contest resolves only when the "
            f"grantor revokes all but one branch, or the "
            f"line is abandoned")
    # the §22.9 machinery the remaining refusals judge by
    _recs = _verified_succ_records()
    _grants = [r for r in _recs
               if r["kind"] == "succession_grant"]
    _revokes = [r for r in _recs
                if r["kind"] == "succession_revoke"]
    _recovers = [r for r in _recs
                 if r["kind"] == "succession_recover"]
    now = _now()
    if entry["state"] == "superseded":
        eff = _succ_effective_grant(grant["from"], now,
                                    _grants, _revokes,
                                    _recovers)
        if eff is None:
            raise OlaError(
                f"SUCCESSION REFUSED: grant {grant_id} "
                f"cannot be claimed — the line's standing "
                f"position is CONTESTED (a fork derivation "
                f"crowns neither branch), and no claim "
                f"stands on this line until the fork "
                f"resolves or the line is abandoned")
        if eff["id"] != grant_id:
            raise OlaError(
                f"SUCCESSION REFUSED: grant {grant_id} was "
                f"superseded by the grantor's later grant "
                f"— claim against the standing grant, not "
                f"its ancestor")
        # else: a superseding grant sits above this one by
        # sequence, but its pre-committed challenge window
        # has not run — THIS grant is still the line's
        # effective grant, and the claim is judged on it
        # (continuity is not broken; only change is slowed)
    if _succ_is_superseding(grant, _grants, _revokes):
        claimable_at = grant["at"] + _succ_window(
            grant, _grants, _revokes)
        if now < claimable_at:
            raise OlaError(
                f"SUCCESSION REFUSED: grant {grant_id} is "
                f"a superseding grant still inside the "
                f"challenge window its predecessor "
                f"pre-committed — it becomes claimable at "
                f"{claimable_at}; it is now {now}. The "
                f"window is public testimony, not a "
                f"formality: the line it replaces can "
                f"contest the supersession, or outwait it")
    last = _stamped_activity(grant["from"], upto=now)
    if last is None:
        last = grant["at"]
    if now - last < grant["silence"]:
        raise OlaError(
            f"SUCCESSION REFUSED: the grantor's stamped "
            f"silence has not run — last stamped testimony at "
            f"{last}, silence of {grant['silence']}s completes "
            f"at {last + grant['silence']}; it is now {now}")
    _refuse_if_revoked("succession_claim")
    rec = _publish_succ_record(
        {"kind": "succession_claim", "grant": grant_id,
         "from": pk.hex(), "note": note})
    status = _succ_status_dict(grant_id, _succ_book()[grant_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_succession_revoke(args):
    _need("identity", "succession_revoke")
    grant_id = str(args[0])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"succession_revoke {grant_id} by {me}"
    if _checking():
        return _succ_shaped(grant_id, "granted", me)
    e = _replay_take("succession_revoke")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _succ_book()
    if grant_id not in book:
        raise OlaError(
            f"SUCCESSION REFUSED: no standing grant with id "
            f"{grant_id} — the grant does not verify, or was "
            f"never sealed")
    entry = book[grant_id]
    grant = entry["grant"]
    if pk.hex() != grant["from"]:
        raise OlaError(
            f"SUCCESSION REFUSED: only the grantor can revoke "
            f"grant {grant_id}; you are {me}")
    if entry["state"] == "claimed":
        raise OlaError(
            f"SUCCESSION REFUSED: a claim already stands on "
            f"grant {grant_id} — history is not rewritten; "
            f"the grantor's return is a new fact, spoken with "
            f"the grantor's own key, not an erasure")
    if entry["state"] == "revoked":
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} is already "
            f"revoked — the record stands; a second revocation "
            f"adds nothing")
    _refuse_if_revoked("succession_revoke")
    _publish_succ_record(
        {"kind": "succession_revoke", "grant": grant_id,
         "from": pk.hex()})
    status = _succ_status_dict(grant_id, _succ_book()[grant_id])
    receipt("power", detail, json.dumps(status))
    return status

def _succ_family_lists():
    """The succession family's verified records, split by
    kind — the lists every §22.9 judgement and publish
    refusal derives from."""
    recs = _verified_succ_records()
    by_kind = {}
    for r in recs:
        by_kind.setdefault(r["kind"], []).append(r)
    return (by_kind.get("succession_grant", []),
            by_kind.get("succession_revoke", []),
            by_kind.get("succession_contest", []),
            by_kind.get("succession_withdraw", []),
            by_kind.get("succession_reaffirm", []),
            by_kind.get("succession_recover", []))

def _builtin_succession_contest(args):
    _need("identity", "succession_contest")
    grant_id = str(args[0])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"succession_contest {grant_id} by {me}"
    if _checking():
        return _succ_shaped(grant_id, "contested", me)
    e = _replay_take("succession_contest")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _succ_book()
    if grant_id not in book:
        raise OlaError(
            f"SUCCESSION REFUSED: no standing grant with id "
            f"{grant_id} — the grant does not verify, or was "
            f"never sealed")
    entry = book[grant_id]
    grant = entry["grant"]
    grants, revokes, contests, withdraws, reaffirms, \
        recovers = _succ_family_lists()
    if not _succ_is_superseding(grant, grants, revokes):
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} is not a "
            f"superseding grant — a contest answers a change "
            f"of successor; a line's first grant and a "
            f"same-successor renewal change nothing, and "
            f"there is nothing to contest")
    franchise = _succ_franchise(grant, grants, revokes)
    if pk.hex() not in franchise:
        pred = _succ_predecessor(grant, grants, revokes)
        holders = ", ".join(sorted(
            eriid.fingerprint(bytes.fromhex(k))
            for k in franchise)) or "no one"
        raise OlaError(
            f"SUCCESSION REFUSED: you hold no contest "
            f"franchise over grant {grant_id} — the "
            f"franchise was pre-committed by grant "
            f"{pred['id'] if pred else '—'} and is held by "
            f"{holders}; you are {me}. A contest from any "
            f"other key derives to nothing (Q2: the "
            f"franchise is testimony, not a free-for-all)")
    if entry["state"] == "claimed":
        raise OlaError(
            f"SUCCESSION REFUSED: a claim already stands "
            f"on grant {grant_id} — a contest cannot "
            f"unstand it; the instrument for a claim that "
            f"has stood is the line's recovery path (Q4), "
            f"not a contest")
    for c in _succ_contests_on(grant, grants, contests,
                               withdraws, reaffirms, recovers,
                               revokes):
        if c["from"] == pk.hex():
            raise OlaError(
                f"SUCCESSION REFUSED: your contest against "
                f"grant {grant_id} already stands (record "
                f"{c['id']}) — a second contest adds "
                f"nothing; withdraw it, or let it stand")
    _refuse_if_revoked("succession_contest")
    _publish_succ_record(
        {"kind": "succession_contest", "grant": grant_id,
         "from": pk.hex()})
    status = _succ_status_dict(grant_id, _succ_book()[grant_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_succession_withdraw(args):
    _need("identity", "succession_withdraw")
    contest_id = str(args[0])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"succession_withdraw {contest_id} by {me}"
    if _checking():
        return _succ_shaped(contest_id, "granted", me)
    e = _replay_take("succession_withdraw")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    grants, revokes, contests, withdraws, reaffirms, \
        recovers = _succ_family_lists()
    mine = [c for c in contests if c["id"] == contest_id]
    if not mine:
        raise OlaError(
            f"SUCCESSION REFUSED: no contest with id "
            f"{contest_id} — the record does not verify, "
            f"or was never sealed")
    contest = mine[0]
    if contest["from"] != pk.hex():
        raise OlaError(
            f"SUCCESSION REFUSED: only the contestant can "
            f"withdraw contest {contest_id}; it was sealed "
            f"by "
            f"{eriid.fingerprint(bytes.fromhex(contest['from']))}"
            f", and you are {me}")
    grant = next((g for g in grants
                  if g["id"] == contest["grant"]), None)
    if grant is None or contest not in _succ_contests_on(
            grant, grants, contests, withdraws, reaffirms,
            recovers, revokes):
        raise OlaError(
            f"SUCCESSION REFUSED: contest {contest_id} no "
            f"longer stands — it was withdrawn, reaffirmed "
            f"over, or ruled by the line's recovery path; "
            f"there is nothing left to withdraw")
    _refuse_if_revoked("succession_withdraw")
    _publish_succ_record(
        {"kind": "succession_withdraw", "contest": contest_id,
         "from": pk.hex()})
    status = _succ_status_dict(
        contest["grant"], _succ_book()[contest["grant"]])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_succession_reaffirm(args):
    _need("identity", "succession_reaffirm")
    grant_id = str(args[0])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"succession_reaffirm {grant_id} by {me}"
    if _checking():
        return _succ_shaped(grant_id, "granted", me)
    e = _replay_take("succession_reaffirm")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _succ_book()
    if grant_id not in book:
        raise OlaError(
            f"SUCCESSION REFUSED: no standing grant with id "
            f"{grant_id} — the grant does not verify, or was "
            f"never sealed")
    grant = book[grant_id]["grant"]
    if pk.hex() != grant["from"]:
        raise OlaError(
            f"SUCCESSION REFUSED: only the grantor can "
            f"reaffirm grant {grant_id}; you are {me} — a "
            f"reaffirmation is the grantor's later word, "
            f"spoken with the grantor's key, with the "
            f"contest on the record beside it")
    grants, revokes, contests, withdraws, reaffirms, \
        recovers = _succ_family_lists()
    if not _succ_contests_on(grant, grants, contests,
                             withdraws, reaffirms, recovers,
                             revokes):
        raise OlaError(
            f"SUCCESSION REFUSED: no contest stands "
            f"against grant {grant_id} — a reaffirmation "
            f"answers a contest, and there is nothing to "
            f"answer")
    _refuse_if_revoked("succession_reaffirm")
    _publish_succ_record(
        {"kind": "succession_reaffirm", "grant": grant_id,
         "from": pk.hex()})
    status = _succ_status_dict(grant_id, _succ_book()[grant_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_succession_recover(args):
    _need("identity", "succession_recover")
    grant_id = str(args[0])
    _, pk = _identity()
    me = eriid.fingerprint(pk)
    detail = f"succession_recover {grant_id} by {me}"
    if _checking():
        return _succ_shaped(grant_id, "granted", me)
    e = _replay_take("succession_recover")
    if e is not None:
        _replay_expect(e, detail)
        data = _replay_data(e, "succession status")
        receipt("power", detail, data)
        return json.loads(data)
    book = _succ_book()
    if grant_id not in book:
        raise OlaError(
            f"SUCCESSION REFUSED: no standing grant with id "
            f"{grant_id} — the grant does not verify, or was "
            f"never sealed")
    grant = book[grant_id]["grant"]
    if not grant.get("recovery"):
        raise OlaError(
            f"SUCCESSION REFUSED: grant {grant_id} carries "
            f"no recovery policy — recovery exists only "
            f"where the grantor pre-committed it, by a key "
            f"separate from every live key of the line "
            f"(Q4 = 4A). A line that pre-committed nothing "
            f"has no in-protocol recovery, and this book "
            f"says so rather than improvise one")
    if me != grant["recovery"]:
        raise OlaError(
            f"SUCCESSION REFUSED: the recovery act for "
            f"grant {grant_id} must be signed by the key "
            f"the policy committed ({grant['recovery']}); "
            f"you are {me}. The policy names a hash "
            f"precisely so that no other key — not the "
            f"grantor's, not the successor's, not a "
            f"thief's — can speak it")
    _refuse_if_revoked("succession_recover")
    _publish_succ_record(
        {"kind": "succession_recover", "grant": grant_id,
         "from": pk.hex()})
    status = _succ_status_dict(grant_id, _succ_book()[grant_id])
    receipt("power", detail, json.dumps(status))
    return status

def _builtin_succession_status(args):
    # free, like deal_status: anyone may inspect a grant's
    # standing — succession is only worth anything in public
    grant_id = str(args[0])
    if _checking():
        return _succ_shaped(grant_id, "unknown", "")
    book = _succ_book()
    if grant_id not in book:
        raise OlaError(f"no standing grant with id {grant_id}")
    return _succ_status_dict(grant_id, book[grant_id])

def _builtin_read_succession(args):
    if _checking():
        return []
    book = _succ_book()
    return [_succ_status_dict(gid, book[gid])
            for gid in sorted(book)]

def _record_name(kind, rec):
    pk = bytes.fromhex(rec["pubkey"])
    if kind == "claims":
        return hashlib.sha256(
            pk + rec["text"].encode()).hexdigest()[:24]
    if kind == "verdicts":
        payload = _verdict_payload(rec["kind"], rec["about"],
                                   rec.get("note", ""))
        return hashlib.sha256(
            pk + payload.encode()).hexdigest()[:24]
    if kind == "fragments":
        return erigen.fragments_name(rec)
    return rec["id"]

def _verify_record(kind, rec):
    try:
        pk = bytes.fromhex(rec["pubkey"])
        sig = bytes.fromhex(rec["sig"])
        if kind == "claims":
            return _checkvalid_cached(sig, rec["text"].encode(), pk)
        if kind == "verdicts":
            payload = _verdict_payload(rec["kind"], rec["about"],
                                       rec.get("note", ""))
            return _checkvalid_cached(sig, payload.encode(), pk)
        if kind == "transfers":
            expect = hashlib.sha256(
                _transfer_payload(rec)).hexdigest()[:24]
            return rec.get("id") == expect and _checkvalid_cached(
                sig, _transfer_payload(rec), pk)
        if kind == "deals":
            return _verify_deal_record(rec)
        if kind == "fragments":
            return erigen.verify_fragments_doc(rec)
        if kind == "listings":
            return _verify_listing_record(rec)
        if kind == "halts":
            return _verify_halt_record(rec)
    except Exception:
        return False
    return False

def _local_records():
    claims, verdicts, transfers, deals, fragments, listings, \
        halts = [], [], [], [], [], [], []
    d = _commons_dir()
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name)) as f:
                rec = json.load(f)
        except Exception:
            continue
        if rec.get("kind") == "listing":
            listings.append(rec)
        elif rec.get("kind") == "halt":
            halts.append(rec)
        elif "text" in rec:
            claims.append(rec)
        elif "about" in rec:
            verdicts.append(rec)
    ld = _ledger_dir()
    for name in sorted(os.listdir(ld)):
        if name.endswith(".json"):
            try:
                with open(os.path.join(ld, name)) as f:
                    rec = json.load(f)
            except Exception:
                continue
            if rec.get("kind") in DEAL_KINDS:
                deals.append(rec)
            elif rec.get("kind") in ("transfer", "issue"):
                transfers.append(rec)
    fd = _fragments_dir()
    for name in sorted(os.listdir(fd)):
        if name.endswith(".json"):
            try:
                with open(os.path.join(fd, name)) as f:
                    rec = json.load(f)
            except Exception:
                continue
            if rec.get("kind") == "ola-fragments":
                fragments.append(rec)
    return {"claims": claims, "verdicts": verdicts,
            "transfers": transfers, "deals": deals,
            "fragments": fragments, "listings": listings,
            "halts": halts}

def _http_post(url, rec):
    import urllib.request, urllib.error
    req = urllib.request.Request(
        url, data=json.dumps(rec).encode(),
        headers={"Content-Type": "application/json",
                 "User-Agent": "Ola/1.1"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError) as e:
        raise OlaError(f"sync failed — the road at {url} is "
                       f"unreachable: {e}")

def _http_get(url):
    import urllib.request, urllib.error
    req = urllib.request.Request(url, headers={"User-Agent": "Ola/1.1"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())["records"]
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise OlaError(f"sync failed — the road at {url} is "
                       f"unreachable: {e}")

def _builtin_sync(args):
    _need("net", "sync")
    _spend("net", 1)
    base = str(args[0]).rstrip("/")
    if _checking():
        return {"sent": 0, "received": 0, "rejected": 0}
    detail = f"sync {base}"
    e = _replay_take("sync")
    if e is not None:
        # the merge already happened in the recorded timeline;
        # the testimony carries the counts home
        _replay_expect(e, detail)
        data = _replay_data(e, "sync counts")
        receipt("power", detail, data)
        return json.loads(data)
    sent = received = rejected = 0
    local = _local_records()
    kinds = ("claims", "verdicts", "transfers", "deals", "fragments",
             "listings", "halts")
    for kind in kinds:
        for rec in local[kind]:
            if _http_post(f"{base}/{kind}", rec) in (200, 201):
                sent += 1
            else:
                rejected += 1
    for kind in kinds:
        for rec in _http_get(f"{base}/{kind}"):
            if not _verify_record(kind, rec):
                # never import what does not verify — the road
                # cannot smuggle a forgery into this machine
                rejected += 1
                continue
            dest_dir = _ledger_dir() if kind in ("transfers",
                                                 "deals") \
                else _fragments_dir() if kind == "fragments" \
                else _commons_dir()
            dest = os.path.join(dest_dir,
                                _record_name(kind, rec) + ".json")
            if os.path.exists(dest):
                continue
            with open(dest, "w") as f:
                json.dump(rec, f, indent=1)
            received += 1
    counts = {"sent": sent, "received": received,
              "rejected": rejected}
    receipt("power", detail, json.dumps(counts))
    return counts

# ------------------------------------------------ the Genologos stone
def _note_file_for_atomic(path):
    """Snapshot a file the Genologos builtins are about to write or
    destroy, so an atomic rollback can restore it (same contract as
    write_file's frame entries: text content, or None if absent)."""
    if RUNTIME["atomic_stack"]:
        frame = RUNTIME["atomic_stack"][-1]
        if path not in frame["files"]:
            if os.path.exists(path):
                with open(path) as f:
                    frame["files"][path] = f.read()
            else:
                frame["files"][path] = None


def _builtin_scatter(args):
    _need("files", "scatter")
    if _checking():
        return {"fragments": "", "template": "", "source_sha256": ""}
    _spend("files", 1)
    path = str(args[0])
    detail = f"scatter {path}"
    e = _replay_take("scatter")
    if e is not None:
        # testified, not repeated: fragments are never re-scattered
        # (a fresh scatter would roll new keys and prove nothing)
        _replay_expect(e, detail)
        data = _replay_data(e, "scatter result")
        receipt("power", detail, data)
        return json.loads(data)
    try:
        with open(path, "rb") as f:
            source = f.read()
    except OSError as ex:
        raise OlaError(f"cannot read '{path}': {ex.strerror or ex}")
    frags, template = erigen.scatter(source)
    base = path[:-4] if path.endswith(".ola") else path
    frag_path = base + ".fragments.json"
    tmpl_path = base + ".template.json"
    _note_file_for_atomic(frag_path)
    _note_file_for_atomic(tmpl_path)
    with open(frag_path, "w") as f:
        json.dump(frags, f, indent=1)
    with open(tmpl_path, "w") as f:
        json.dump(template, f, indent=1)
    # the fragments half is testimony: publish it to the fragments
    # collection, where sync can carry it down the road as noise.
    # The template half never leaves this machine.
    home = os.path.join(_fragments_dir(),
                        erigen.fragments_name(frags) + ".json")
    if not os.path.exists(home):
        with open(home, "w") as f:
            json.dump(frags, f, indent=1)
    result = {"fragments": frag_path, "template": tmpl_path,
              "source_sha256": frags["source_sha256"]}
    receipt("power", detail, json.dumps(result))
    return result


def _builtin_assemble(args):
    _need("files", "assemble")
    _need("identity", "assemble")
    if _checking():
        return ""
    _spend("files", 1)
    frag_path, tmpl_path = str(args[0]), str(args[1])
    e = _replay_take("assemble")
    if e is not None:
        # testified, not repeated: the recorded source comes home
        # from the receipt; no template is read, nothing re-verified
        data = json.loads(_replay_data(e, "assembled source"))
        _replay_expect(
            e, f"assemble {frag_path} via template "
               f"{data['author']}#{data['template']}")
        receipt("power", e["detail"],
                _replay_data(e, "assembled source"))
        return data["source"]
    try:
        with open(frag_path) as f:
            frags = json.load(f)
        with open(tmpl_path) as f:
            template = json.load(f)
    except OSError as ex:
        raise OlaError(f"cannot read a Genologos file: "
                       f"{ex.strerror or ex}")
    except ValueError:
        raise OlaError("a Genologos file is not valid JSON — it was "
                       "rewritten or never scattered")
    try:
        source = erigen.assemble(frags, template)
    except ValueError as ex:
        raise OlaError(str(ex))
    text = source.decode("utf-8")
    data = {"template": erigen.template_id(template),
            "author": template.get("author", "unknown"),
            "source": text}
    receipt("power",
            f"assemble {frag_path} via template "
            f"{data['author']}#{data['template']}",
            json.dumps(data))
    if template.get("one_use"):
        # the parent nucleus is destroyed once it has seeded the
        # rebuild — a norm the tool enforces on itself, stated in
        # erigen's docstring, not a physical law
        _note_file_for_atomic(tmpl_path)
        os.remove(tmpl_path)
    return text


def _builtin_type_of(args):
    # The one reflective word the standard library needed (v1.8):
    # JSON cannot be emitted, nor values sorted honestly, without
    # asking a value what it is. Small, total, and the same in every
    # implementation: number / text / bool / list / record / function
    # / nothing.
    # type_of is an observation (v1.10): asking what a lazy value
    # IS renders it — the answer names what it renders to, and a
    # lazy sequence's answer is "list", what it renders as.
    v = _force(args[0])
    if isinstance(v, LazySeq):
        return "list"
    if v is None:
        return "nothing"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "text"
    if isinstance(v, list):
        return "list"
    if isinstance(v, Tensor):
        return "tensor"
    if isinstance(v, Channel):
        return "channel"
    if isinstance(v, Session):
        return "session"
    if isinstance(v, dict):
        return "record"
    if isinstance(v, Function):
        return "function"
    return "unknown"

def _builtin_balance(args):
    _, pk = _identity()
    return _balance_of(pk.hex())

def _builtin_balance_of(args):
    return _balance_of(str(args[0]))

BUILTINS = {"len": _builtin_len, "push": _builtin_push, "keys": _builtin_keys,
            "range": _builtin_range, "get": _builtin_get,
            "fill": _builtin_fill, "sum": _builtin_sum,
            "upper": _builtin_upper,
            "sha256": _builtin_sha256, "ord": _builtin_ord,
            "chr": _builtin_chr, "list_dir": _builtin_list_dir,
            "program_args": _builtin_program_args,
            "program_name": _builtin_program_name,
            "tabulate": _builtin_tabulate,
            "tensor": _builtin_tensor, "zeros": _builtin_zeros,
            "ones": _builtin_ones, "eye": _builtin_eye,
            "tensor_range": _builtin_tensor_range,
            "dot": _builtin_dot, "matmul": _builtin_matmul,
            "matmul_fast": _builtin_matmul_fast,
            "conv1d": _builtin_conv1d, "conv2d": _builtin_conv2d,
            "fft": _builtin_fft, "ifft": _builtin_ifft,
            "rfft": _builtin_rfft,
            "tslice": _builtin_tslice, "tstack": _builtin_tstack,
            "trand": _builtin_trand,
            "tsolve": _builtin_tsolve, "tdet": _builtin_tdet,
            "tinv": _builtin_tinv,
            "relu": _builtin_relu, "sigmoid": _builtin_sigmoid,
            "tanh": _builtin_tanh, "softmax": _builtin_softmax,
            "matvec": _builtin_matvec,
            "tlog": _builtin_tlog,
            "cross_entropy": _builtin_cross_entropy,
            "tmse": _builtin_tmse, "gradients": _builtin_gradients,
            "sgd_step": _builtin_sgd_step,
            "adam_state": _builtin_adam_state,
            "adam_step": _builtin_adam_step,
            "tsave": _builtin_tsave, "tload": _builtin_tload,
            "transpose": _builtin_transpose,
            "reshape": _builtin_reshape, "tsum": _builtin_tsum,
            "tmean": _builtin_tmean, "tshape": _builtin_tshape,
            "tsize": _builtin_tsize, "tat": _builtin_tat,
            "tset": _builtin_tset, "tlist": _builtin_tlist,
            "lower": _builtin_lower, "split": _builtin_split,
            "join": _builtin_join, "contains": _builtin_contains,
            "read_file": _builtin_read_file, "write_file": _builtin_write_file,
            "host_call": _builtin_host_call,
            "hand_run": _builtin_hand_run, "hand_spawn": _builtin_hand_spawn,
            "session_open": _builtin_session_open,
            "session_send": _builtin_session_send,
            "session_close": _builtin_session_close,
            "bridge_run": _builtin_bridge_run,
            "type_of": _builtin_type_of,
            "fetch": _builtin_fetch, "pay": _builtin_pay,
            "probe": _builtin_probe,
            "http_fetch": _builtin_http_fetch,
            "ws_exchange": _builtin_ws_exchange,
            "ws_connect": _builtin_ws_connect,
            "ws_send": _builtin_ws_send,
            "ws_receive": _builtin_ws_receive,
            "ws_close": _builtin_ws_close,
            "stat_file": _builtin_stat_file,
            "strata_put": _builtin_strata_put,
            "strata_append": _builtin_strata_append,
            "strata_get": _builtin_strata_get,
            "strata_read": _builtin_strata_read,
            "strata_verify": _builtin_strata_verify,
            "strata_ask": _builtin_strata_ask,
            "strata_anchor_export": _builtin_strata_anchor_export,
            "strata_anchor_check": _builtin_strata_anchor_check,
            "strata_anchor_pubkey": _builtin_strata_anchor_pubkey,
            "strata_seal_query": _builtin_strata_seal_query,
            "strata_ask_sql": _builtin_strata_ask_sql,
            "strata_seal_sql": _builtin_strata_seal_sql,
            "strata_build_view": _builtin_strata_build_view,
            "strata_read_view": _builtin_strata_read_view,
            "alert": _builtin_alert, "serve": _builtin_serve,
            "dom_declare": _builtin_dom_declare,
            "dom_on": _builtin_dom_on,
            "dom_fire": _builtin_dom_fire,
            "dom_text": _builtin_dom_text,
            "dom_set_text": _builtin_dom_set_text,
            "dom_value": _builtin_dom_value,
            "dom_set_value": _builtin_dom_set_value,
            "dom_show": _builtin_dom_show,
            "dom_hide": _builtin_dom_hide,
            "dom_add_class": _builtin_dom_add_class,
            "dom_remove_class": _builtin_dom_remove_class,
            "dom_has_class": _builtin_dom_has_class,
            "to_number": _builtin_to_number,
            "my_key": _builtin_my_key,
            "fingerprint": _builtin_fingerprint,
            "sign": _builtin_sign, "verify_claim": _builtin_verify_claim,
            "claim": _builtin_claim, "read_claims": _builtin_read_claims,
            "endorse": _builtin_endorse, "dispute": _builtin_dispute,
            "read_verdicts": _builtin_read_verdicts,
            "trust": _builtin_trust,
            "transfer": _builtin_transfer, "issue": _builtin_issue,
            "balance": _builtin_balance,
            "balance_of": _builtin_balance_of,
            "deal_offer": _builtin_deal_offer,
            "deal_accept": _builtin_deal_accept,
            "deal_deliver": _builtin_deal_deliver,
            "deal_release": _builtin_deal_release,
            "deal_refund": _builtin_deal_refund,
            "deal_deliver_template": _builtin_deal_deliver_template,
            "deal_status": _builtin_deal_status,
            "read_deals": _builtin_read_deals,
            "deal_expire": _builtin_deal_expire,
            "deal_dispute": _builtin_deal_dispute,
            "deal_resolve": _builtin_deal_resolve,
            "succession_grant": _builtin_succession_grant,
            "succession_claim": _builtin_succession_claim,
            "succession_revoke": _builtin_succession_revoke,
            "succession_contest": _builtin_succession_contest,
            "succession_withdraw": _builtin_succession_withdraw,
            "succession_reaffirm": _builtin_succession_reaffirm,
            "succession_recover": _builtin_succession_recover,
            "succession_status": _builtin_succession_status,
            "read_succession": _builtin_read_succession,
            "identity_revoke": _builtin_identity_revoke,
            "identity_revoked": _builtin_identity_revoked,
            "now": _builtin_now,
            "scatter": _builtin_scatter,
            "assemble": _builtin_assemble,
            "list_service": _builtin_list_service,
            "unlist": _builtin_unlist,
            "discover": _builtin_discover,
            "directory": _builtin_directory,
            "halt": _builtin_halt,
            "sync": _builtin_sync}

# Safety stop: any single loop (while/for) may run at most MAX_LOOP
# iterations before the interpreter refuses ("loop ran too long").
# The cap exists to stop a runaway loop, not to ration legitimate
# work: Benchmark #1 (2026-12-19) showed the original 1,000,000 cap
# firing on an ordinary program — a sieve to 1M needs a 1,000,001-
# iteration fill loop — so the default is now 100,000,000. At the
# interpreter's measured speed (~0.4M simple iterations/sec) a truly
# runaway loop still hits the stop within a few minutes: a bounded
# hang, not an eternity, and no plausible legitimate interpreted
# program is blocked (hot work that size belongs on the compiled
# path anyway). The cap can be set per run, in either direction:
#   OLA_MAX_LOOP=10000000 python3 eri3.py prog.ola
# An unset, non-numeric, or non-positive OLA_MAX_LOOP leaves the
# default in force.
DEFAULT_MAX_LOOP = 100_000_000

def _max_loop_from_env():
    raw = os.environ.get("OLA_MAX_LOOP")
    if raw is None:
        return DEFAULT_MAX_LOOP
    try:
        n = int(raw)
    except ValueError:
        return DEFAULT_MAX_LOOP
    return n if n > 0 else DEFAULT_MAX_LOOP

MAX_LOOP = _max_loop_from_env()

# Call-depth bound (credibility program, 2026-12-24; review
# finding N-4): Eri function calls may nest at most
# CALL_DEPTH_LIMIT deep, in EVERY engine, and the next nested
# call faults STACK BROKEN in the same words everywhere. Before
# this bound, the interpreter's effective limit was the host
# Python recursion limit divided by the frames each Eri call
# happened to consume — a shape-dependent number (~163 for the
# lightest shape) that the JS and VM engines did not share, so
# the same program faulted interpreted and completed compiled.
# The interpreter raises its host limit far above anything the
# Eri counter admits, so the Eri counter — never the host — is
# what fires for call recursion; _host_fault's RecursionError
# path remains for expression nesting, which the counter does
# not govern. The counter lives in RUNTIME so the bytecode VM
# (erivm._call_vm_function) shares it exactly.
CALL_DEPTH_LIMIT = 160
STACK_DEPTH_MESSAGE = (
    "STACK BROKEN: the program exceeded Eri's call depth "
    "limit of 160 — a function calling itself without end, "
    "or calls nested beyond the language's bound. Every Eri "
    "engine faults it by name at the same depth")
if sys.getrecursionlimit() < 20000:
    sys.setrecursionlimit(20000)


# WRITABILITY-008 lever 1 — teaching refusals. When the language
# refuses an unknown member of a std module, or a call whose shape
# confuses two determinate pairings, the refusal message grows a
# fixed teaching suffix naming the nearest real member or the
# correct pairing. The tables are FIXED, written from the
# 005–007 writability census and the skill card's rosters — never
# fuzzy matching: a name not in the table earns no suffix, and
# acceptance never changes (the same program refuses under the
# same fault name; only the message text grows).
_MEMBER_TEACHING = {
    ("text", "is_digit"):
        " — there is no text.is_digit: a character is a digit "
        "when ord(c) >= ord(\"0\") and ord(c) <= ord(\"9\")",
    ("text", "is_letter"):
        " — there is no text.is_letter: a character is a letter "
        "when ord(c) is in 65..90 or 97..122",
    ("text", "to_number"):
        " — there is no text.to_number: text.parse_int(s) reads "
        "a whole number from a text",
    ("lists", "max"):
        " — there is no lists.max: math.max(a, b) takes the "
        "bigger of two numbers; lists.max_by(xs, key) takes the "
        "biggest element of a list by its key",
}

# Arity pairings keyed by the refused function's own name: the
# sort family's three shapes and text.split's module form.
_ARITY_TEACHING_BY_NAME = {
    "lists__sort":
        " — lists.sort takes only the list: a two-argument "
        "comparator goes to lists.sort_with(xs, cmp), a "
        "one-argument key to lists.sort_by(xs, key)",
    "lists__sort_by":
        " — lists.sort_by takes (xs, key): a one-argument key "
        "function — a two-argument comparator goes to "
        "lists.sort_with(xs, cmp)",
    "lists__sort_with":
        " — lists.sort_with takes (xs, cmp): a two-argument "
        "comparator — a one-argument key function goes to "
        "lists.sort_by(xs, key)",
    "text__split":
        " — text.split takes (s, sep), the text first and the "
        "separator second: the module form — there is no "
        "method form",
}

# Arity pairings keyed by the CALLING function's name: sort_by /
# sort_with invoke the handed function themselves, so the fault
# lands on that function while the frame that explains it is the
# caller's.
_ARITY_TEACHING_BY_CALLER = {
    "lists__sort_by":
        " — lists.sort_by calls its function with one argument "
        "(the element): it wants a key function — a two-argument "
        "comparator goes to lists.sort_with(xs, cmp)",
    "lists__sort_with":
        " — lists.sort_with calls its function with two "
        "arguments (a, b): it wants a comparator — a one-argument "
        "key function goes to lists.sort_by(xs, key)",
}


def _member_teaching(name):
    """The teaching suffix for an undefined name, or ''. Only a
    '<module>__<member>' name for a pair in the fixed table earns
    one; every other undefined name refuses in the original
    words."""
    if "__" not in name:
        return ""
    module, _, member = name.partition("__")
    return _MEMBER_TEACHING.get((module, member), "")


def _arity_teaching(fn, args):
    """The teaching suffix for an arity fault, or ''. Keyed
    first on the refused function's own name, then on the
    function whose body made the call (the top of the call
    stack) — both fixed tables, both determinate."""
    suffix = _ARITY_TEACHING_BY_NAME.get(fn.name)
    if suffix:
        return suffix
    stack = RUNTIME.get("fn_stack") or []
    if stack:
        return _ARITY_TEACHING_BY_CALLER.get(stack[-1], "")
    return ""


def _enter_call():
    d = RUNTIME.get("call_depth", 0) + 1
    if d > CALL_DEPTH_LIMIT:
        raise OlaError(STACK_DEPTH_MESSAGE)
    RUNTIME["call_depth"] = d


def _exit_call():
    RUNTIME["call_depth"] = RUNTIME.get("call_depth", 1) - 1


def call_function(fn, args):
    if len(args) != len(fn.params):
        raise OlaError(f"{fn.name}() takes {len(fn.params)} arguments, "
                       f"got {len(args)}" + _arity_teaching(fn, args))
    _enter_call()
    # WRITABILITY-008 lever 1: the call stack exists so an arity
    # fault can name the frame that explains it (the sort_by /
    # sort_with pairings). Bookkeeping only — pushes and pops are
    # balanced by the finally, and nothing else reads the stack.
    stack = RUNTIME.setdefault("fn_stack", [])
    stack.append(fn.name)
    try:
        return _call_function_body(fn, args)
    finally:
        stack.pop()
        _exit_call()


def _call_function_body(fn, args):
    local = Env(fn.env)
    for p, a in zip(fn.params, args):
        local.set_local(p, a)
    if fn.requires is not None:
        if not truthy(eval_expr(fn.requires, local)):
            given = ", ".join(f"{p}={fmt(a)}" for p, a in zip(fn.params, args))
            raise OlaError(f"VOW BROKEN in {fn.name}(): requires failed — "
                           f"({unparse(fn.requires)}) with {given}")
        receipt("vow", f"{fn.name} requires held")
    result = None
    try:
        _exec_nested(fn.body, local)
    except ReturnSignal as r:
        result = r.value
    if fn.ensures is not None:
        check_env = Env(fn.env)
        for p, a in zip(fn.params, args):
            check_env.set_local(p, a)
        check_env.set_local("result", result)
        if not truthy(eval_expr(fn.ensures, check_env)):
            raise OlaError(f"VOW BROKEN in {fn.name}(): ensures failed — "
                           f"({unparse(fn.ensures)}) with result={fmt(result)}")
        receipt("vow", f"{fn.name} ensures held")
    return result

def _eval_parallel(node, env):
    """Structured concurrency (SPEC §13). The semantics are
    declared-order: branches run one at a time in the order
    written (a future threaded engine must produce byte-identical
    testimony under the same buffering and merge discipline —
    the discipline, not the scheduling, is the semantics).

    Merge rule: each branch's receipts are buffered and sealed
    at the join in declared branch order, contiguous per branch;
    each branch's prints are buffered and emitted at the join
    in declared order; branch results are collected in declared
    order. Partition rule: every declared budget's REMAINING
    amount at block entry is split equally across the branches
    (floor division; the remainder is held by the block and
    returns unspent to the program — it never flows to a
    sibling), and the partition is sealed in the block's entry
    receipt. Fault rule: a branch fault merges the receipts and
    prints of every branch up to and including the faulting one
    (in declared order), names the branch, and halts the
    program — later branches never run, and the chain seals
    exactly as any faulted run's chain seals."""
    branches = node[1]
    if RUNTIME.get("branch_ctx") is not None:
        raise OlaError(
            "PARALLEL REFUSED: 'parallel' cannot run inside a "
            "branch of a parallel block — parallel blocks do "
            "not nest (the partition rule is defined one level "
            "deep)")
    n = len(branches)
    for i, b in enumerate(branches, 1):
        off = _parallel_branch_offence(b)
        if off is not None:
            name, reason = off
            if name == "grant":
                raise OlaError(
                    "GRANT BROKEN: 'grant' belongs at the top "
                    f"level of the program — a grant inside "
                    f"branch {i} of a parallel block grants "
                    f"nothing (the checker faults this before "
                    f"the run)")
            raise OlaError(
                f"PARALLEL REFUSED: '{name}' cannot run inside "
                f"branch {i} of a parallel block — {reason}")
    shares, parts = {}, []
    for cap, limit in RUNTIME["budgets"].items():
        if _is_number(limit):
            remaining = limit - RUNTIME["spent"].get(cap, 0)
            share = remaining // n
            shares[cap] = share
            parts.append(f"{cap} {fmt(share)} each of "
                         f"{fmt(remaining)} remaining")
    receipt("parallel",
            f"parallel block: {n} branches; budget partitions: "
            + (", ".join(parts) if parts else "no budgets declared"))
    results, all_prints = [], []

    def merge(ctx, buf, prints):
        for cap, v in ctx["spent"].items():
            RUNTIME["spent"][cap] = \
                RUNTIME["spent"].get(cap, 0) + v
        for k, d, data in buf:
            receipt(k, d, data)
        all_prints.extend(prints)

    for i, b in enumerate(branches, 1):
        ctx = {"index": i, "shares": shares, "spent": {}}
        RUNTIME["branch_ctx"] = ctx
        RUNTIME["branch_receipts"] = []
        RUNTIME["branch_prints"] = []
        value, fault = None, None
        try:
            _exec_nested(b, BranchEnv(env))
        except ReturnSignal as r:
            value = r.value
        except Exception as e:  # OlaError or a host fault
            fault = e
        buf = RUNTIME["branch_receipts"]
        prints = RUNTIME["branch_prints"]
        RUNTIME["branch_ctx"] = None
        RUNTIME["branch_receipts"] = None
        RUNTIME["branch_prints"] = None
        merge(ctx, buf, prints)
        if fault is not None:
            for line in all_prints:
                print(line)
                _note_output(line)
            # a host fault is named in the language's own words
            # first (the standing _host_fault translation), then
            # the branch is named — the same words a fault
            # outside a block would carry, plus the branch
            if not isinstance(fault, OlaError):
                fault = _host_fault(fault)
            msg = str(fault)
            if "parallel block" not in msg:
                msg = (f"{msg} in branch {i} of parallel "
                       f"block")
            raise OlaError(msg)
        results.append(value)
    for line in all_prints:
        print(line)
        _note_output(line)
    receipt("parallel",
            f"parallel join: {n} branch results collected in "
            f"declared order")
    return results

def _slice_value(obj, lo, hi):
    """TOKEN-DESIGN-PASS-002 F3: Python slice semantics on a
    list or a text — omitted bounds default to the ends,
    negative bounds count from the end, out-of-range bounds
    clamp, lo > hi is empty. The result is a new list / a
    substring, never a view."""
    if isinstance(obj, Tensor):
        raise OlaError("cannot slice a tensor — tensors keep "
                       "tslice for their slicing")
    if not isinstance(obj, (list, str)):
        raise OlaError(f"cannot slice {_type_name(obj)} — "
                       f"slicing works on lists and text")
    n = len(obj)
    def bound(v, default, which):
        if v is None:
            return default
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise OlaError(f"a slice's {which} bound must be a "
                           f"whole number, got {_type_name(v)}")
        if int(v) != v:
            raise OlaError(f"a slice's {which} bound must be a "
                           f"whole number, got {fmt(v)}")
        v = int(v)
        if v < 0:
            v += n
        return max(0, min(n, v))
    return obj[bound(lo, 0, "lower"):bound(hi, n, "upper")]

def _membership(item, container):
    """TOKEN-DESIGN-PASS-002 F8: the 'in' test — an element of
    a list (by ==), a key of a record, a substring of a text."""
    if isinstance(container, Tensor):
        raise OlaError("'in' needs a list, a record or text on "
                       "its right — got a tensor; test elements "
                       "with tat")
    if isinstance(container, list):
        return any(el == item for el in container)
    if isinstance(container, dict):
        try:
            return item in container
        except TypeError:
            raise OlaError(f"{fmt(item)} cannot be a record key, "
                           f"so it cannot be looked up with 'in'")
    if isinstance(container, str):
        if not isinstance(item, str):
            raise OlaError(f"'in' on text needs text on its "
                           f"left, got {_type_name(item)}")
        return item in container
    raise OlaError(f"'in' needs a list, a record or text on its "
                   f"right, got {_type_name(container)}")

def eval_expr(node, env):
    kind = node[0]
    if kind in ("num", "str", "bool"):
        return node[1]
    if kind == "parallel":
        return _eval_parallel(node, env)
    if kind == "lazy":
        if RUNTIME.get("branch_ctx") is not None:
            raise OlaError(
                "PARALLEL REFUSED: 'lazy' cannot run inside a "
                "branch — deferred observation fires at its "
                "observation point, which a branch cannot "
                "order against its siblings")
        # the promise itself is the value; nothing renders here
        return Lazy(node[1], env)
    if kind == "list":
        return [eval_expr(x, env) for x in node[1]]
    if kind == "record":
        return {k: eval_expr(v, env) for k, v in node[1]}
    if kind == "shape_make":
        data = {k: eval_expr(v, env) for k, v in node[2]}
        return _make_shape(node[1], data, env)
    if kind == "var":
        try:
            return env.get(node[1])
        except OlaError:
            # WRITABILITY-006 item 6: the spellable absence
            # literal. An unbound 'nothing' IS the absent value
            # (owner's ruling, 2026-12-28; 'null' stays refused —
            # it falls through to the fault). A bound 'nothing'
            # is an ordinary variable and wins, exactly as a
            # contextual keyword requires: the name resolves
            # first, the literal is what an unbound use means.
            # Equality already keeps the value distinct: None is
            # == only to itself, never to false, 0, "" or [].
            if node[1] == "nothing":
                return None
            raise
    if kind == "index":
        # indexing is an observation: a lazy container renders,
        # a lazy index renders, and a lazy sequence renders its
        # prefix through the index (its own protocol)
        obj = eval_expr(node[1], env)
        obj = obj.force() if isinstance(obj, Lazy) else obj
        idx = eval_expr(node[2], env)
        idx = idx.force() if isinstance(idx, Lazy) else idx
        if isinstance(idx, LazySeq):
            idx = idx.materialize()
        if isinstance(obj, Tensor):
            return _tensor_row(obj, idx)
        try:
            return obj[idx]
        except (KeyError, IndexError, TypeError):
            raise OlaError(f"cannot read index {fmt(idx)} here")
    if kind == "slice":
        # TOKEN-DESIGN-PASS-002 F3: slicing is an observation,
        # like indexing — lazy operands render on the way in.
        obj = eval_expr(node[1], env)
        obj = obj.force() if isinstance(obj, Lazy) else obj
        if isinstance(obj, LazySeq):
            obj = obj.materialize()
        lo = eval_expr(node[2], env) if node[2] is not None else None
        hi = eval_expr(node[3], env) if node[3] is not None else None
        lo = lo.force() if isinstance(lo, Lazy) else lo
        hi = hi.force() if isinstance(hi, Lazy) else hi
        return _slice_value(obj, lo, hi)
    if kind == "neg":
        v = eval_expr(node[1], env)
        v = v.force() if isinstance(v, Lazy) else v
        if isinstance(v, LazySeq):
            v = v.materialize()
        if isinstance(v, Tensor):
            return _tensor_neg(v)
        return -v
    if kind == "not":
        return not truthy(eval_expr(node[1], env))
    if kind == "ifexpr":
        # TOKEN-DESIGN-PASS-002 F5: exactly one branch evaluates.
        if truthy(eval_expr(node[1], env)):
            return eval_expr(node[2], env)
        return eval_expr(node[3], env)
    if kind == "lambda":
        # TOKEN-DESIGN-PASS-002 F10: a function value closing
        # over its defining environment; no vows (charter §3).
        return Function("<fn>", node[1], None, None, node[2], env)
    if kind == "binop":
        op = node[1]
        if op == "and":
            return truthy(eval_expr(node[2], env)) and truthy(eval_expr(node[3], env))
        if op == "or":
            return truthy(eval_expr(node[2], env)) or truthy(eval_expr(node[3], env))
        # comparison and arithmetic are observations: operands
        # render (a lazy sequence renders whole — comparing or
        # combining sequences looks at all of them)
        left, right = eval_expr(node[2], env), eval_expr(node[3], env)
        left = left.force() if isinstance(left, Lazy) else left
        right = right.force() if isinstance(right, Lazy) else right
        if isinstance(left, LazySeq):
            left = left.materialize()
        if isinstance(right, LazySeq):
            right = right.materialize()
        if op in ("in", "not in"):
            # TOKEN-DESIGN-PASS-002 F8: membership — element of
            # a list, key of a record, substring of a text.
            found = _membership(left, right)
            return found if op == "in" else not found
        if isinstance(left, Tensor) or isinstance(right, Tensor):
            # the tensor stone: whole-tensor operations, with
            # the shape vow judged here when the checker could
            # not judge it statically. Text concatenation still
            # wins for + with text, as it does for every value.
            if op == "+" and (isinstance(left, str)
                              or isinstance(right, str)):
                return fmt(left) + fmt(right)
            if op in ("+", "-", "*", "/"):
                return _tensor_binop(op, left, right)
            if op == "==":
                return left == right
            if op == "!=":
                return left != right
            if op == "%":
                raise OlaError(
                    "'%' is not a whole-tensor operation — "
                    "tensors support + - * / element-wise, "
                    "dot and matmul")
            raise OlaError(
                f"cannot compare {_type_name(left)} and "
                f"{_type_name(right)} — a tensor has no order; "
                f"reduce it (tsum, tmean) or compare elements "
                f"with tat")
        if op == "+":
            if isinstance(left, str) or isinstance(right, str):
                return fmt(left) + fmt(right)
            return left + right
        if op == "-": return left - right
        if op == "*": return left * right
        if op == "/": return left / right
        if op == "//":
            # 2.10.2 (TOKEN-DESIGN-PASS-003 G1, semantics as
            # measured there): floor division. Python's // on
            # the host values: exact for integers, floor
            # semantics throughout; a zero divisor raises
            # ZeroDivisionError, which the central wrapper names
            # as the ARITHMETIC FAULT, exactly as for / and %.
            if isinstance(left, Tensor) or isinstance(right, Tensor):
                raise OlaError(
                    "'//' is not a whole-tensor operation — "
                    "tensors support + - * / element-wise, "
                    "dot and matmul")
            if (isinstance(left, bool) or isinstance(right, bool)
                    or not isinstance(left, (int, float))
                    or not isinstance(right, (int, float))):
                raise OlaError(
                    f"'//' needs two numbers, got "
                    f"{_type_name(left)} and {_type_name(right)}")
            q = left // right
            if isinstance(left, int) and isinstance(right, int):
                return q
            return float(q)
        if op == "%": return left % right
        if op == "==": return left == right
        if op == "!=": return left != right
        if op == "<": return left < right
        if op == "<=": return left <= right
        if op == ">": return left > right
        if op == ">=": return left >= right
    if kind == "call":
        callee = node[1]
        if (callee[0] == "var"
                and callee[1] in PARALLEL_REFUSED_CALLS
                and RUNTIME.get("branch_ctx") is not None
                and callee[1] in BUILTINS
                and not env.has(callee[1])):
            # a refused verb reached through a function called
            # from a branch: the lexical pre-check cannot see
            # it, the runtime refuses it by name (SPEC §13)
            raise OlaError(
                f"PARALLEL REFUSED: '{callee[1]}' cannot run "
                f"inside a branch — "
                f"{PARALLEL_REFUSED_CALLS[callee[1]]}")
        if (callee[0] == "var" and callee[1] == "host_call"
                and not env.has("host_call")):
            # the declared host bridge judges by name (SPEC
            # §14): the checker refuses a computed host_call
            # name pre-run, and the runtime now enforces the
            # same rule at the call (credibility program
            # item 5, closing review finding F6) — a computed
            # name is never called, checker or no checker
            if len(node[2]) < 1 or node[2][0][0] != "str":
                raise OlaError(
                    "HOST REFUSED: host_call's first argument "
                    "must be a literal host function name — "
                    "the checker judges declarations by name, "
                    "so a computed name cannot be checked; "
                    "the runtime enforces the same rule, so "
                    "a computed name is never called")
        if (callee[0] == "var" and callee[1] in BUILTINS
                and not env.has(callee[1])):
            # builtins are strict: a scalar lazy argument renders
            # on its way in. A lazy sequence passes through and
            # is consumed by its own protocol (len is free,
            # iteration is incremental, push renders it whole).
            # A user function's arguments, below, are NOT
            # rendered — a promise may be passed as a promise.
            args = [_force(eval_expr(a, env)) for a in node[2]]
            return BUILTINS[callee[1]](args)
        fn = eval_expr(callee, env)
        args = [eval_expr(a, env) for a in node[2]]
        if isinstance(fn, Function):
            return call_function(fn, args)
        raise OlaError(f"{fmt(fn)} is not callable")
    raise OlaError(f"bad expression node {node!r}")

def exec_block(stmts, env):
    for s in stmts:
        exec_stmt(s, env)

def _exec_nested(stmts, env):
    """Execute a block that is NOT the program's top level —
    a function body, a branch, a loop body, an atomic block,
    an example. Grants are judged against this depth (v1.24):
    a grant only takes effect at depth 0."""
    RUNTIME["depth"] = RUNTIME.get("depth", 0) + 1
    try:
        exec_block(stmts, env)
    finally:
        RUNTIME["depth"] -= 1

def exec_stmt(node, env):
    kind = node[0]
    if kind == "let":
        env.set_local(node[1], eval_expr(node[2], env))
    elif kind == "letmulti":
        # TOKEN-DESIGN-PASS-002 F11: every right-hand side is
        # evaluated before any name is bound.
        values = [eval_expr(e, env) for e in node[2]]
        for name, v in zip(node[1], values):
            env.set_local(name, v)
    elif kind == "setmulti":
        values = [eval_expr(e, env) for e in node[2]]
        for name, v in zip(node[1], values):
            env.assign(name, v)
    elif kind == "settarget":
        target, value = node[1], eval_expr(node[2], env)
        if target[0] == "var":
            # assignment stores the value as it stands — a lazy
            # value is stored as a promise, unrendered
            env.assign(target[1], value)
        else:
            # writing through a container observes the container
            # and the index (the value written stays as it is)
            obj = _force(eval_expr(target[1], env))
            idx = _force(eval_expr(target[2], env))
            if isinstance(idx, LazySeq):
                idx = idx.materialize()
            if isinstance(obj, Tensor):
                _tensor_set_row(obj, idx, value)
            elif isinstance(obj, LazySeq):
                try:
                    obj[idx] = value
                except (TypeError, IndexError):
                    raise OlaError(f"cannot write index "
                                   f"{fmt(idx)} here")
            elif isinstance(obj, ShapedRecord):
                missing = object()
                old = obj.get(idx, missing)
                obj[idx] = value
                try:
                    _check_shape(obj.__shape__, obj, env)
                except OlaError:
                    if old is missing:
                        del obj[idx]
                    else:
                        obj[idx] = old
                    raise
            else:
                try:
                    obj[idx] = value
                except (TypeError, IndexError):
                    raise OlaError(f"cannot write index {fmt(idx)} here")
    elif kind == "shape":
        RUNTIME["shapes"][node[1]] = node[2]
        env.set_local(node[1], ("shape", node[1]))
    elif kind == "grant":
        # Hardened (v1.24, stone #34): a grant is a declaration
        # at the program's top level — the one line a reviewer
        # reads to know the blast radius. A grant buried in a
        # function, a branch, a loop or an example used to take
        # effect whenever that code happened to run, while the
        # checker counted it wherever it stood: the two
        # disagreed in both directions (a grant inside
        # 'if false' passed the check and died at run time; a
        # grant inside a function passed the check and silently
        # worked). Now both judge it the same way: top level
        # or it grants nothing, and the fault names it.
        if RUNTIME.get("depth", 0) > 0:
            raise OlaError(
                "GRANT BROKEN: 'grant' belongs at the top "
                "level of the program — a grant buried in a "
                "function, a block or an example grants "
                "nothing (the checker faults this before "
                "the run)")
        RUNTIME["grants"].update(node[1])
    elif kind == "hand":
        if RUNTIME.get("depth", 0) > 0:
            raise OlaError(
                "HAND REFUSED: a 'hand' policy declaration belongs at "
                "the top level of the program — a policy buried in a "
                "function, a block or an example declares nothing")
        if RUNTIME.get("branch_ctx") is not None:
            raise OlaError("PARALLEL REFUSED: 'hand' policy cannot be declared inside a branch")
        _hv = eval_expr(node[2], env)
        pol = RUNTIME.setdefault("hand_policy", {"root": None, "allow": [], "excerpt": 0, "timeout": 10})
        if node[1] == "root":
            if not isinstance(_hv, str) or not _hv:
                raise OlaError("HAND REFUSED: 'hand root' must be a non-empty path (text)")
            pol["root"] = _hv
        elif node[1] == "allow":
            if not isinstance(_hv, str) or not _hv or "/" in _hv:
                raise OlaError("HAND REFUSED: 'hand allow' must be a command name (text, no path)")
            if _hv not in pol["allow"]:
                pol["allow"].append(_hv)
        elif node[1] == "timeout":
            if not _is_number(_hv) or not float(_hv).is_integer() or _hv < 1 or _hv > 600:
                raise OlaError("HAND REFUSED: 'hand timeout' must be a whole number of seconds, 1 to 600")
            pol["timeout"] = int(_hv)
        else:
            if not _is_number(_hv) or not float(_hv).is_integer() or _hv < 0 or _hv > 200:
                raise OlaError("HAND REFUSED: 'hand excerpt' must be a whole number of characters, 0 to 200")
            pol["excerpt"] = int(_hv)
    elif kind == "session":
        if RUNTIME.get("depth", 0) > 0:
            raise OlaError(
                "SESSION REFUSED: a 'session' policy declaration belongs at "
                "the top level of the program — a policy buried in a "
                "function, a block or an example declares nothing")
        if RUNTIME.get("branch_ctx") is not None:
            raise OlaError("PARALLEL REFUSED: 'session' policy cannot be declared inside a branch")
        _sv = eval_expr(node[2], env)
        spol = RUNTIME.setdefault("session_policy", {"max": None, "lifetime": None, "idle": 200})
        if node[1] == "max":
            if not _is_number(_sv) or not float(_sv).is_integer() or _sv < 1:
                raise OlaError("SESSION REFUSED: 'session max' must be a whole number of interactions, 1 or more")
            spol["max"] = int(_sv)
        elif node[1] == "lifetime":
            if not _is_number(_sv) or not float(_sv).is_integer() or _sv < 1 or _sv > 86400:
                raise OlaError("SESSION REFUSED: 'session lifetime' must be a whole number of seconds, 1 to 86400")
            spol["lifetime"] = int(_sv)
        else:
            if not _is_number(_sv) or not float(_sv).is_integer() or _sv < 10 or _sv > 60000:
                raise OlaError("SESSION REFUSED: 'session idle' must be a whole number of milliseconds, 10 to 60000")
            spol["idle"] = int(_sv)
    elif kind == "bridge":
        if RUNTIME.get("depth", 0) > 0:
            raise OlaError(
                "BRIDGE REFUSED: a 'bridge' policy declaration belongs at "
                "the top level of the program — a policy buried in a "
                "function, a block or an example declares nothing")
        if RUNTIME.get("branch_ctx") is not None:
            raise OlaError("PARALLEL REFUSED: 'bridge' policy cannot be declared inside a branch")
        bpol = RUNTIME.setdefault("bridge_policy", {"root": None, "engines": {}, "excerpt": 0})
        if node[1] == "root":
            _bv2 = eval_expr(node[2], env)
            if not isinstance(_bv2, str) or not _bv2:
                raise OlaError("BRIDGE REFUSED: 'bridge root' must be a non-empty path (text)")
            bpol["root"] = _bv2
        elif node[1] == "engine":
            _bn = eval_expr(node[2], env)
            _bp = eval_expr(node[3], env)
            if not isinstance(_bn, str) or not _bn or "/" in _bn or "\\" in _bn:
                raise OlaError("BRIDGE REFUSED: 'bridge engine' name must be a name (text, no path)")
            if not isinstance(_bp, str) or not _bp:
                raise OlaError("BRIDGE REFUSED: 'bridge engine' path must be a non-empty path (text)")
            bpol["engines"][_bn] = _bp
        else:
            _bv2 = eval_expr(node[2], env)
            if not _is_number(_bv2) or not float(_bv2).is_integer() or _bv2 < 0 or _bv2 > 200:
                raise OlaError("BRIDGE REFUSED: 'bridge excerpt' must be a whole number of characters, 0 to 200")
            bpol["excerpt"] = int(_bv2)
    elif kind == "budget":
        if RUNTIME.get("branch_ctx") is not None:
            # reached via a function called from a branch — the
            # lexical pre-check cannot see it, the runtime can
            raise OlaError(
                "PARALLEL REFUSED: 'budget' cannot be declared "
                "inside a branch — budgets partition at the "
                "block, from the program's declarations")
        _bv = eval_expr(node[2], env)
        if not _is_number(_bv):
            raise OlaError(
                f"BUDGET BROKEN: 'budget {node[1]}' must be a "
                f"number, got {fmt(_bv)} — a budget is a "
                f"number or it is nothing")
        RUNTIME["budgets"][node[1]] = _bv
    elif kind == "retain":
        if RUNTIME.get("branch_ctx") is not None:
            raise OlaError(
                "PARALLEL REFUSED: 'retain' cannot be declared "
                "inside a branch — a retention rule rewrites "
                "the testimony discipline mid-run")
        _declare_retention(eval_expr(node[1], env),
                           eval_expr(node[2], env))
    elif kind == "atomic":
        if RUNTIME.get("branch_ctx") is not None:
            raise OlaError(
                "PARALLEL REFUSED: 'atomic' cannot run inside "
                "a branch — an atomic block rolls back shared "
                "state, and a rollback spanning branches has "
                "no declared order to roll back in")
        frame = {"ledger": len(RUNTIME["ledger"]),
                 "spent": dict(RUNTIME["spent"]), "files": {}}
        RUNTIME["atomic_stack"].append(frame)
        try:
            _exec_nested(node[1], env)
        except OlaError:
            RUNTIME["atomic_stack"].pop()
            del RUNTIME["ledger"][frame["ledger"]:]
            RUNTIME["spent"] = frame["spent"]
            for path, content in frame["files"].items():
                if content is None:
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    with open(path, "w") as f:
                        f.write(content)
            receipt("atomic", "rolled back — every effect in the "
                              "block was undone")
            raise
        RUNTIME["atomic_stack"].pop()
        receipt("atomic", "committed")
    elif kind == "print":
        _bp = RUNTIME.get("branch_prints")
        if _bp is not None:
            # a branch's prints are buffered and emitted at the
            # join in declared branch order (SPEC §13) — stdout
            # can never interleave by scheduling
            _bp.append(fmt(eval_expr(node[1], env)))
        else:
            _line = fmt(eval_expr(node[1], env))
            print(_line)
            _note_output(_line)
    elif kind == "check":
        if not truthy(eval_expr(node[1], env)):
            raise OlaError(f"CHECK FAILED: ({unparse(node[1])})")
        RUNTIME["checks"] += 1
    elif kind == "example":
        if RUNTIME["mode"] == "check":
            RUNTIME["examples"] += 1
            _exec_nested(node[2], env)
    elif kind == "expr":
        eval_expr(node[1], env)
    elif kind == "break":
        raise BreakSignal()
    elif kind == "continue":
        raise ContinueSignal()
    elif kind == "return":
        raise ReturnSignal(eval_expr(node[1], env) if node[1] is not None else None)
    elif kind == "if":
        if truthy(eval_expr(node[1], env)):
            _exec_nested(node[2], env)
        elif node[3] is not None:
            _exec_nested(node[3], env)
    elif kind == "while":
        n = 0
        while truthy(eval_expr(node[1], env)):
            try:
                _exec_nested(node[2], env)
            except ContinueSignal:
                pass
            except BreakSignal:
                break
            n += 1
            if n > MAX_LOOP:
                raise OlaError("loop ran too long (safety stop)")
    elif kind == "for":
        # iterating is an observation: a lazy iterable renders;
        # a lazy sequence iterates by its own protocol, one
        # element rendering as the loop reaches it
        iterable = _force(eval_expr(node[2], env))
        if isinstance(iterable, Tensor):
            raise OlaError(
                "for loop needs a list — tensors move whole "
                "(index a row with a[i], or reduce with "
                "tsum/tmean)")
        n = 0
        for item in iterable:
            env.set_local(node[1], item)
            try:
                _exec_nested(node[3], env)
            except ContinueSignal:
                pass
            except BreakSignal:
                break
            n += 1
            if n > MAX_LOOP:
                raise OlaError("loop ran too long (safety stop)")
    elif kind == "fn":
        env.set_local(node[1], Function(node[1], node[2], node[3], node[4],
                                         node[5], env))
    elif kind == "module":
        # ("module", alias, spec, defs, examples): definitions enter
        # the namespace, then the module proves itself — its own
        # examples run here, at the import point, in run mode and
        # check mode alike. A failure refuses the import before the
        # program goes any further.
        for d in node[3]:
            exec_stmt(d, env)
        if node[4]:
            # Import-time authority, named (credibility
            # program item 5, ruling on review finding F5):
            # a module's examples DO execute at import, under
            # the importing program's grants — that is the
            # §10 design, kept — and the chain now says so at
            # the import point, before the first example
            # power seals, so no import-time act stands in
            # the record unlabelled.
            receipt("module",
                    f"module '{node[2]}' imported: its "
                    f"{len(node[4])} example(s) execute at "
                    f"import under the importing program's "
                    f"grants")
        for e in node[4]:
            RUNTIME["examples"] += 1
            try:
                _exec_nested(e[2], env)
            except OlaError as ex:
                raise OlaError(
                    f"MODULE REFUSED: '{node[2]}' failed its own "
                    f"example \"{e[1]}\" — {ex}")
    else:
        raise OlaError(f"bad statement node {node!r}")

def run_source(src, mode="run", base_dir="."):
    RUNTIME.update({"mode": mode, "grants": set(), "checks": 0,
                    "examples": 0, "ledger": [], "receipts": [],
                    "out_hash": None, "out_bytes": 0, "out_lines": 0,
                    "chain": "GENESIS", "chain_len": 0, "fn_stack": [],
                    "retention": None, "seg": None,
                    "seg_blocked": None,
                    "serving": False, "budgets": {},
                    "spent": {"money": 0, "net": 0, "files": 0,
                              "tensor": 0, "serve": 0},
                    "atomic_stack": [], "shapes": {}, "alerts": 0,
                    "dom": {}, "dom_handlers": {},
                    "channels": {}, "chan_seq": 0,
                    "branch_ctx": None, "branch_receipts": None,
                    "branch_prints": None,
                    "hand_policy": {"root": None, "allow": [], "excerpt": 0, "timeout": 10},
                    "bridge_policy": {"root": None, "engines": {}, "excerpt": 0},
                    "session_policy": {"max": None, "lifetime": None, "idle": 200},
                    "sessions": {}, "sess_seq": 0,
                    "host_manifest": RUNTIME.get("host_manifest"),
                    "host_manifest_src":
                        RUNTIME.get("host_manifest_src"),
                    "host_table": RUNTIME.get("host_table") or {},
                    "base_dir": base_dir,
                    "digest": (RUNTIME.get("digest_override")
                               if mode == "replay" else None)
                              or _default_digest_version(),
                    "replay": RUNTIME.get("replay")
                              if mode == "replay" else None,
                    "depth": 0, "call_depth": 0})
    program = parse_program_source(src, base_dir)
    _seal_genesis(src, program)
    receipt("run", "program started")
    try:
        exec_block(program, Env())
    except OlaError:
        # a faulted run still ends its sessions (SPEC §20):
        # their close receipts seal as the run unwinds, before
        # the failure is reported — no ending is silent
        _close_all_sessions("fault")
        if mode in ("run", "replay"):
            _seal_output_commitment()
        raise
    except Exception as e:
        # a host exception is a program fault in Ola's words,
        # never a Python traceback (v1.24 — see _host_fault)
        _close_all_sessions("fault")
        if mode in ("run", "replay"):
            _seal_output_commitment()
        raise _host_fault(e)
    _close_all_sessions("program end")
    if mode in ("run", "replay"):
        # the output commitment seals last, after every session
        # close, so its position in the chain is the same in the
        # recorded run and in any replay of it (REPAIR-001)
        _seal_output_commitment()
    receipt("run", "program finished clean")
    if mode == "check":
        print(f"✓ {RUNTIME['checks']} checks passed "
              f"across {RUNTIME['examples']} examples")
    return RUNTIME["receipts"]

def cmd_replay(path, receipts_path, require_profile=None,
               require_declared=False):
    """Re-execute a program from its receipts alone. Powers answer
    from the recorded testimony — nothing touches the world twice —
    and the replay only proves if the new chain is byte-identical."""
    # TESTIFY 002 (F1): the signature stage below judges a
    # sidecar under the profile its signature was made under —
    # v1 (the 'receipt-chain-v1:' domain) or legacy (the bare
    # head) — and every verdict issued from that stage on
    # names the profile it judged under, as a suffix on the
    # verdict line; the rest of the line is Eri's standing
    # text, byte for byte. Verdicts that refuse a chain
    # before the signature stage name no profile: none has
    # been established.
    # TESTIFY 004: a declared sidecar is judged under its
    # DECLARED profile only (Shape B), and the suffix is the
    # freeze's declared naming; a historical sidecar is
    # judged by inference under the compatibility policy
    # and carries the compatibility naming instead. The
    # segmented form keeps its own naming.
    _profile = {"name": None, "suffix": None}

    def _emit(line):
        if _profile["suffix"] is not None:
            line = f"{line}{_profile['suffix']}"
        elif _profile["name"] is not None:
            line = f"{line} [profile: {_profile['name']}]"
        print(line)

    try:
        with open(receipts_path) as f:
            original = json.load(f)
    except OSError as e:
        print(f"ola: cannot read {receipts_path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    seg_sig_ok = False
    if isinstance(original, dict) \
            and original.get("format") == "ola-testimony-2":
        # a segmented chain (the Rollback stone, v1.23).
        # Replay is a property of LIVE testimony: the seals
        # verify forever, but a run whose entries have been
        # let go cannot be re-lived — the entries themselves
        # are what a replay replays. Stated, not discovered.
        try:
            seals, entries, fault = _load_segmented(
                receipts_path, original)
        except (KeyError, TypeError, ValueError, IndexError,
                AttributeError) as e:
            print(f"⟲ REPLAY REFUSED — the segmented "
                  f"testimony is malformed ({type(e).__name__}: "
                  f"{e}); testimony that cannot be read "
                  f"cannot be re-lived")
            return 1
        if fault:
            print(f"⟲ REPLAY REFUSED — {fault}")
            return 1
        if seals:
            s0 = seals[0]
            print(f"⟲ REPLAY IMPOSSIBLE — this run's "
                  f"testimony has expired under its retention "
                  f"rule: segment {s0['seal']} (entries "
                  f"{s0['from']}–{s0['to']}) and "
                  f"{len(seals) - 1} more survive only as "
                  f"their seals. The chain still verifies — "
                  f"run 'eri3.py verify' — but a replay "
                  f"needs the entries themselves, and they "
                  f"were let go on schedule, as declared")
            return 1
        # nothing has expired yet: the segmented form is
        # transparent — the live entries ARE the whole
        # chain, judged by the ordinary path below, with
        # the signature judged here (a segmented manifest
        # is signed over its digest, not the head — inside
        # the manifest itself since stone #40, in its
        # sidecar before that)
        sig_path0 = receipts_path.replace(
            ".receipts.json", ".receipts.sig.json")
        if original.get("signature") \
                or os.path.exists(sig_path0):
            _profile["name"] = "segmented"
            _pk, seg_sig_ok, _how = _family_author(
                receipts_path, original)
            if not seg_sig_ok:
                _emit("⟲ REPLAY REFUSED — the testimony's "
                      "signature does not hold; its authorship "
                      "is forged or the record was swapped")
                return 1
        original = entries
    if not isinstance(original, list):
        print("⟲ REPLAY REFUSED — the file is not a receipt "
              "chain (it does not hold a list of entries)")
        return 1
    prev = "GENESIS"
    for i, e in enumerate(original):
        if not isinstance(e, dict) or not all(
                k in e for k in ("i", "kind", "detail",
                                 "prev", "hash")):
            print(f"⟲ REPLAY REFUSED — entry {i} is not a "
                  f"complete receipt record; a rewritten "
                  f"record cannot be replayed")
            return 1
        h = _chain_hash(e["i"], e["kind"], e["detail"], e["prev"],
                        e.get("data"))
        if e["prev"] != prev or e["hash"] != h:
            print(f"⟲ REPLAY REFUSED — the receipt chain is broken "
                  f"at entry {i}; a rewritten record cannot be "
                  f"replayed")
            return 1
        prev = h
    sig_path = receipts_path.replace(".receipts.json",
                                     ".receipts.sig.json")
    if seg_sig_ok:
        # the segmented form's signature was judged above,
        # over its manifest digest — its own form, named
        _profile["name"] = "segmented"
    if os.path.exists(sig_path) and not seg_sig_ok:
        try:
            with open(sig_path) as f:
                side, side_dups = _parse_sidecar_text(f.read())
        except (OSError, ValueError):
            side, side_dups = {}, None
        try:
            pk = bytes.fromhex(side["pubkey"])
            sig = bytes.fromhex(side["signature"])
        except (ValueError, KeyError, TypeError):
            pk = sig = None
        if pk is None or side.get("head") != prev:
            print("⟲ REPLAY REFUSED — the testimony's signature "
                  "does not hold; its authorship is forged or the "
                  "record was swapped")
            return 1
        # Degenerate material is refused BY NAME before any
        # profile handling (the eri-strict-1 posture, as in
        # the standalone verifier): the plain equation
        # accepts such sidecars for messages nobody signed.
        # Profile handling (TESTIFY 004): a declared sidecar
        # is verified under its DECLARED profile only —
        # never by inference; a historical sidecar is
        # verified by inference under the compatibility
        # policy, and the verdict suffix names which act
        # judged it (FREEZE §3).
        _sj = _signature_judgment(
            side, prev, pk, sig,
            require_profile=require_profile,
            require_declared=require_declared,
            dup_field=side_dups)
        if _sj["outcome"] == "degenerate":
            print("⟲ REPLAY REFUSED — the testimony's signature "
                  f"is degenerate ({_sj['error']}); degenerate "
                  "signature material is refused by name under "
                  "the eri-strict-1 posture")
            return 1
        if _sj["outcome"] == "valid":
            _profile["name"] = _sj["profile"]
            _profile["suffix"] = _sj["suffix"]
        elif _sj["outcome"] == "mismatch":
            _profile["suffix"] = _sj["suffix"]
            _emit("⟲ REPLAY REFUSED — the testimony's signature "
                  "does not hold under its declared profile "
                  f"({_sj['error']}); its authorship is forged "
                  "or the record was swapped")
            return 1
        elif _sj["outcome"] in ("unknown", "malformed",
                                "policy", "pin"):
            _profile["suffix"] = _sj["suffix"]
            _emit(f"⟲ REPLAY REFUSED — {_sj['error']}; "
                  "nothing was re-executed")
            return 1
        else:
            _profile["suffix"] = _sj["suffix"]
            _emit("⟲ REPLAY REFUSED — the testimony's signature "
                  "does not hold; its authorship is forged or the "
                  "record was swapped")
            return 1
    elif not os.path.exists(sig_path):
        _profile["name"] = "none"
    try:
        with open(path) as f:
            src = f.read()
    except OSError as e:
        print(f"ola: cannot read {path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    # Tensor digest version (stone #26): a real run seals ONE
    # version throughout — read it from the recorded details
    # and re-execute under it, so a v1 chain replays exactly
    # under a runtime whose fresh runs seal v2. A chain
    # carrying both markers was not written by any one run.
    _dv1 = _dv2 = False
    for e in original:
        d = e["detail"]
        if re.search(r"sha256:[0-9a-f]{16}(?![0-9a-f])", d):
            _dv1 = True
        if re.search(r"digest2:xxh64:[0-9a-f]{16}(?![0-9a-f])", d):
            _dv2 = True
    if _dv1 and _dv2:
        _emit("⟲ REPLAY REFUSED — the chain mixes tensor digest "
              "versions (v1 'sha256:' and v2 'digest2:xxh64:' in "
              "one record); no single run wrote it")
        return 1
    RUNTIME["digest_override"] = 1 if _dv1 else None
    # REPAIR-001 binding pre-flight: a bound chain is checked
    # against the program in front of the replayer BEFORE
    # anything executes — a changed source, dependency or
    # argument set refuses by name here, never as a mid-run
    # surprise. A chain without bindings is LEGACY SCOPE: it
    # replays as it always did, and the label below states what
    # its proof covers. The output commitment can only be
    # judged after the replay runs; the entry comparison names
    # it there.
    _gen = None
    if original and original[0].get("kind") == "genesis":
        try:
            _gen = json.loads(original[0]["detail"])
        except (ValueError, TypeError):
            _gen = None
    _bindings = _gen.get("bindings") if isinstance(_gen, dict) \
        else None
    _bound_parts = []
    if _bindings is None:
        _emit("⟲ scope: LEGACY — this chain predates replay "
              "binding; its proof covers the recorded events "
              "only, not the source, its dependencies, the "
              "invocation arguments, or the printed output")
    else:
        _base_dir = os.path.dirname(os.path.abspath(path))
        _rec_src = _gen.get("source_sha256")
        if _rec_src is not None:
            if hashlib.sha256(src.encode()).hexdigest() != _rec_src:
                _emit("⟲ REPLAY REFUSED — SOURCE CHANGED: the "
                      "program file no longer matches the source "
                      "digest sealed in the genesis (recorded "
                      f"{_rec_src[:16]}…); a bound replay re-runs "
                      "the recorded program, not an edited one")
                return 1
            _bound_parts.append("source")
        _rec_deps = _bindings.get("deps")
        if isinstance(_rec_deps, list):
            _cur_deps = _dependency_digests(src, _base_dir)
            if _cur_deps != _rec_deps:
                _rec_map = {d.get("spec"): d.get("sha256")
                            for d in _rec_deps
                            if isinstance(d, dict)}
                _cur_map = {d["spec"]: d["sha256"]
                            for d in (_cur_deps or [])}
                _diff = next(
                    (s for s in sorted(set(_rec_map) |
                                       set(_cur_map))
                     if _rec_map.get(s) != _cur_map.get(s)),
                    "a dependency")
                _emit("⟲ REPLAY REFUSED — DEPENDENCY CHANGED: "
                      f"'{_diff}' no longer matches the digest "
                      "sealed in the genesis; a bound replay "
                      "re-runs the recorded program with the "
                      "recorded libraries, not edited ones")
                return 1
            _bound_parts.append("dependencies")
        _rec_args = _bindings.get("args")
        if isinstance(_rec_args, dict):
            if not _args_commitment_holds(
                    _rec_args, RUNTIME.get("program_args") or []):
                _emit("⟲ REPLAY REFUSED — ARGUMENTS CHANGED: "
                      "the arguments supplied to this replay do "
                      "not match the commitment sealed in the "
                      "genesis (the record commits to the "
                      "arguments without revealing them); "
                      "re-supply the original arguments after "
                      "'--'")
                return 1
            _bound_parts.append("arguments")
        if _bindings.get("output") == "sha256-v1" and any(
                e.get("kind") == "output" for e in original):
            _bound_parts.append("output")

    def _scope_line():
        if _bindings is None:
            return
        if all(p in _bound_parts for p in _BINDING_PARTS):
            print("   scope: BOUND — source, dependencies, "
                  "arguments and printed output all match the "
                  "record; this replay re-ran the recorded "
                  "program, not an edited one")
        else:
            _missing = [p for p in _BINDING_PARTS
                        if p not in _bound_parts]
            print(f"   scope: PARTIALLY BOUND — "
                  f"{', '.join(_bound_parts) or 'nothing'} "
                  f"matched the record; not committed: "
                  f"{', '.join(_missing)}")

    RUNTIME["replay"] = {
        "queue": [e for e in original if e["kind"] == "power"],
        "pos": 0,
        "recorded_genesis": (
            original[0]["detail"]
            if original and original[0].get("kind") == "genesis"
            else None)}
    failure = None
    try:
        run_source(src, "replay",
                   os.path.dirname(os.path.abspath(path)))
    except OlaError as ex:
        failure = ex
    if failure is not None and str(failure).startswith(
            ("REPLAY DIVERGED", "REPLAY IMPOSSIBLE")):
        _emit(f"⟲ {failure}")
        return 1
    new = RUNTIME["receipts"]
    rp = RUNTIME["replay"]

    def diverged(msg):
        _emit(f"⟲ REPLAY DIVERGED — {msg}")
        return 1

    if rp["pos"] < len(rp["queue"]):
        e = rp["queue"][rp["pos"]]
        return diverged(
            f"the program never repeated entry {e['i']} "
            f"('{e['detail']}') — the run changed shape")
    for i in range(min(len(new), len(original))):
        a, b = original[i], new[i]
        if (a["kind"], a["detail"], a["hash"]) != \
           (b["kind"], b["detail"], b["hash"]):
            if a["kind"] == "output" or b["kind"] == "output":
                _emit("⟲ REPLAY REFUSED — OUTPUT DIFFERS: the "
                      "replay's printed output does not match "
                      "the output commitment sealed by the "
                      f"recorded run (recorded '{a['detail']}' — "
                      f"replay produced '{b['detail']}')")
                return 1
            return diverged(
                f"entry {i}: recorded '{a['kind']} — {a['detail']}' "
                f"but the replay produced '{b['kind']} — "
                f"{b['detail']}'")
    if len(new) != len(original):
        return diverged(
            f"the original run has {len(original)} entries, the "
            f"replay produced {len(new)}")
    if failure is not None:
        _emit(f"⟲ REPLAY PROVEN — of a failed run: it fails again at "
              f"exactly the same entry, for the same reason "
              f"({failure})")
        print(f"   {len(new)} receipts reproduced exactly; chain "
              f"head {RUNTIME['chain'][:16]}… matches the original")
        _scope_line()
        return 0
    _emit(f"⟲ REPLAY PROVEN — {len(new)} receipts reproduced exactly "
          f"from testimony alone; no power touched the world twice")
    print(f"   chain head {RUNTIME['chain'][:16]}… — identical to "
          f"the original run")
    _scope_line()
    return 0

def _consumer_pin_flags(tokens):
    """TESTIFY 004: extract the consumer's explicit pin
    controls from a token list — --require-profile
    {v1,legacy} and --require-declared. Returns
    (require_profile, require_declared); require_profile is
    "BAD" when the flag is present without a registry
    value. Pinning is the consumer's explicit act, never a
    default."""
    rp, rd = None, False
    toks = list(tokens)
    if "--require-declared" in toks:
        rd = True
        toks = [t for t in toks if t != "--require-declared"]
    if "--require-profile" in toks:
        i = toks.index("--require-profile")
        if i + 1 >= len(toks) \
                or toks[i + 1] not in SIGNATURE_PROFILES:
            return "BAD", rd
        rp = toks[i + 1]
    return rp, rd


def main():
    args = sys.argv[1:]
    # Host bridge registration (SPEC §14): the manifest and the
    # implementations are the HOST's, supplied out-of-band —
    # --host-manifest PATH (default: the sidecar
    # '<program>.host.json'), --host-module PATH (a Python
    # module whose HOST dict / public callables implement the
    # declared functions), --host-answers PATH (a JSON answers
    # file for testing). Stripped here so every subcommand sees
    # the same registration.
    host_flags = {}
    for flag, key in (("--host-manifest", "manifest"),
                      ("--host-module", "module"),
                      ("--host-answers", "answers"),
                      ("--host-registration", "registration")):
        if flag in args:
            i = args.index(flag)
            if i + 1 >= len(args):
                print(f"usage: {flag} needs a path", file=sys.stderr)
                return 1
            host_flags[key] = args[i + 1]
            args = args[:i] + args[i + 2:]
    # `eri host register` is the operator's §4.4
    # registration act; it is dispatched before the
    # startup host load and never imports the module it
    # registers (REPAIR-HOST-REGISTRATION-001).
    if args and args[0] == "host":
        return _host_register_cli(args[1:], host_flags)
    if host_flags or os.environ.get("ERI_HOST_MODULE") \
            or os.environ.get("ERI_HOST_ANSWERS"):
        try:
            RUNTIME["host_table"] = _load_host_table(
                host_flags.get("module"), host_flags.get("answers"),
                host_flags.get("registration"))
        except OlaError as e:
            print(f"ola: {e}", file=sys.stderr)
            return 1
    _prog = next((a for a in args if a.endswith(".ola")), None)
    if _prog is not None:
        _mpath = host_manifest_for(_prog, host_flags.get("manifest"))
        if _mpath is not None:
            try:
                RUNTIME["host_manifest"] = \
                    load_host_manifest_file(_mpath)
                RUNTIME["host_manifest_src"] = _mpath
            except OlaError as e:
                print(f"ola: {e}", file=sys.stderr)
                return 1
    # Bytecode engine dispatch (SPEC §19): --vm anywhere on the
    # line (optionally after a leading 'run') asks for the VM;
    # a VM refusal BY NAME falls back to the tree-walker below.
    use_vm = "--vm" in args
    if use_vm:
        args = [a for a in args if a != "--vm"]
        if args and args[0] == "run":
            args = args[1:]
    if args and args[0] == "verify":
        if len(args) < 2:
            print("usage: eri3.py verify <receipts.json> "
                  "[--require-profile {v1,legacy}] "
                  "[--require-declared]")
            return 1
        _rp, _rd = _consumer_pin_flags(args[2:])
        if _rp == "BAD":
            print("usage: --require-profile takes one of "
                  f"{', '.join(SIGNATURE_PROFILES)}",
                  file=sys.stderr)
            return 1
        return verify_receipts(args[1], require_profile=_rp,
                               require_declared=_rd)
    if args and args[0] == "replay":
        if len(args) < 3:
            print("usage: eri3.py replay <program.ola> "
                  "<receipts.json> [--require-profile "
                  "{v1,legacy}] [--require-declared] "
                  "[-- <program args>]")
            return 1
        # a program that read program_args() (G8) replays only
        # under the same invocation: the args after -- are the
        # original run's, re-supplied by the replayer. The
        # consumer's pin flags (TESTIFY 004) ride BEFORE any
        # '--' separator, never inside the program's args.
        _rest = args[3:]
        if "--" in _rest:
            _sep = _rest.index("--")
            _flagpart, _progargs = _rest[:_sep], _rest[_sep + 1:]
        else:
            _flagpart, _progargs = _rest, []
        _rp, _rd = _consumer_pin_flags(_flagpart)
        if _rp == "BAD":
            print("usage: --require-profile takes one of "
                  f"{', '.join(SIGNATURE_PROFILES)}",
                  file=sys.stderr)
            return 1
        RUNTIME["program_name"] = args[1]
        RUNTIME["program_args"] = _progargs
        return cmd_replay(args[1], args[2],
                          require_profile=_rp,
                          require_declared=_rd)
    mode = "run"
    if args and args[0] == "check":
        mode = "check"
        args = args[1:]
    want_receipts = "--receipts" in args
    args = [a for a in args if a != "--receipts"]
    want_checked = "--checked" in args
    args = [a for a in args if a != "--checked"]
    want_capsule = "--capsule" in args
    args = [a for a in args if a != "--capsule"]
    # TESTIFY 004: the sealing run's declared signature
    # profile — the signer's choice, recorded inside the
    # signed message. Default legacy (this toolchain's
    # historical signing profile), selected when the flag
    # is absent.
    if "--signature-profile" in args:
        _spi = args.index("--signature-profile")
        if _spi + 1 >= len(args) \
                or args[_spi + 1] not in SIGNATURE_PROFILES:
            print("usage: --signature-profile takes one of "
                  f"{', '.join(SIGNATURE_PROFILES)}",
                  file=sys.stderr)
            return 1
        RUNTIME["signature_profile"] = args[_spi + 1]
        args = args[:_spi] + args[_spi + 2:]
    want_capsule_commit = "--capsule-commit" in args
    args = [a for a in args if a != "--capsule-commit"]
    if want_capsule_commit:
        # REPAIR-INVENTORY-004: the commitment ceremony is
        # an operator act of its own — materialize (if
        # needed), verify, commit or authenticate, report;
        # the program does not run
        want_capsule = True
    if want_capsule:
        # REPAIR-INVENTORY-003: capsule mode is a checked run,
        # rooted — the gate runs first, the capsule second,
        # and every epoch after that is served from it
        want_checked = True
    if not args:
        print("usage: eri3.py [check] <file.ola> [--receipts] "
              "[--checked] [--capsule] [--capsule-commit]")
        return 1
    path = args[0]
    RUNTIME["program_name"] = path
    RUNTIME["program_args"] = [a for a in args[1:] if a != "--"]
    try:
        with open(path) as f:
            src = f.read()
    except OSError as e:
        print(f"ola: cannot read {path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    gkind = erigen.detect(src)
    if gkind:
        print(f"ola: {erigen.wrong_tool_message(gkind, path)}",
              file=sys.stderr)
        return 1
    if want_checked:
        # P1-B (REPAIR-001): the checked run. The check gate —
        # the same one 'eri check' runs (examples, vows, grants,
        # shapes, proofs) — must PASS on this exact source
        # before the run starts, and the pass is sealed into
        # the run's genesis bindings, so the testimony states
        # what was checked and on what source + dependencies.
        # Plain 'run' is unchanged: it does not gate on
        # examples. The contract is stated where a reader meets
        # it (README / SPEC §2); --checked is the path that
        # binds the gate to the run.
        # 2.9.2 (deep-trial finding 1): a checked run is the
        # lock-enforcing mode. When a lockfile stands beside the
        # program, every locked package's installed tree is
        # verified against the per-file inventory recorded at
        # install BEFORE the gate runs — a changed tree refuses
        # here, by name, instead of executing under a pin the
        # working tree no longer matches. Plain 'run' does not
        # enforce the lock; replay binding is unchanged and
        # still catches a changed dependency after the fact.
        # REPAIR-INVENTORY-001 (2.9.3): the same verification
        # now also recomputes each package's inventory DIGEST
        # from the tree as it stands and refuses by name
        # (INVENTORY_DIGEST_DISAGREES) when it differs from
        # the lockfile's stored digest — the digest a checked
        # run seals is the recomputed one (identical to the
        # stored one whenever this gate passes), never a value
        # copied from the lockfile unexamined. Coverage and
        # the remaining fault names (INVENTORY_FILE_ADDED /
        # INVENTORY_FILE_REMOVED / INVENTORY_LINK_ESCAPES)
        # live in eripkg.verify_lockfile_trees.
        _lockdir = os.path.dirname(os.path.abspath(path))
        if os.path.exists(os.path.join(_lockdir, "eri.lock.json")):
            import eripkg
            _lock_problems = eripkg.verify_lockfile_trees(
                _lockdir)
            if _lock_problems:
                print("✗ CHECKED RUN REFUSED — a locked "
                      "package's installed tree does not match "
                      "the inventory recorded at install; the "
                      "program did not run")
                for _pkg in sorted(_lock_problems):
                    for _rel, _kind in _lock_problems[_pkg]:
                        print(f"  ✗ lockfile: package '{_pkg}': "
                              f"'{_rel}' {_kind}")
                print("  restore the pinned tree (remove the "
                      "changed tree and re-run 'eri pkg add'), "
                      "establish the inventory by re-adding, or "
                      "re-pin deliberately")
                return 1
        cap = None
        if want_capsule:
            # REPAIR-INVENTORY-003 (§4.1.1–2): with the gate
            # passed on the live trees, materialize the
            # execution capsule from them and verify it
            # before any use; from here on the checker, the
            # parser, the bindings and the call-time loads
            # are rooted in the capsule, never the live tree.
            if use_vm:
                print("✗ CAPSULE RUN REFUSED — "
                      "CAPSULE_VM_REFUSED: capsule mode does "
                      "not dispatch the bytecode VM (its loads "
                      "do not pass through the rooted loader); "
                      "run without --vm")
                return 1
            try:
                cap = _capsule_setup(
                    path, _lockdir, src,
                    host_flags.get("module")
                    or os.environ.get("ERI_HOST_MODULE"),
                    host_flags.get("answers")
                    or os.environ.get("ERI_HOST_ANSWERS"),
                    want_commit=want_capsule_commit)
            except OlaError as e:
                print(f"✗ CAPSULE RUN REFUSED — {e}")
                return 1
            RUNTIME["capsule"] = cap
            if want_capsule_commit:
                _com = cap.get("commitment") or {}
                if _com.get("form") == "consumer-pin":
                    print("✓ capsule verified — the "
                          "consumer-pin form makes no "
                          "commitment at commit time; the "
                          "manifest identity "
                          f"{cap.get('manifest_identity')} is "
                          "what a judge's pin must name "
                          "(REPAIR-INVENTORY-004)")
                else:
                    print("✓ capsule committed — manifest "
                          f"identity "
                          f"{cap.get('manifest_identity')} "
                          f"stands under a {_com.get('form')} "
                          f"commitment (key "
                          f"{_com.get('key_id') or _com.get('signer')}, "
                          f"custody {_com.get('custody')}, "
                          f"holder {_com.get('holder')}); "
                          f"the program did not run "
                          f"(REPAIR-INVENTORY-004)")
                return 0
            print(f"✓ capsule materialized + verified — "
                  f"{len(cap['packages'])} package(s) under "
                  f"{cap['root']}; every load of this run is "
                  f"served from the capsule")
        import subprocess
        _eri4 = os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "eri4.py")
        _check_path = path
        _check_env = None
        if cap is not None:
            # E2: the checker judges the capsule's entry, and
            # its own module loads resolve into the capsule
            # through the same loader (ERI_CAPSULE_MODE
            # carries the std/ posture into the subprocess)
            _check_path = cap["entry_path"]
            _check_env = dict(os.environ)
            _check_env["ERI_CAPSULE_MODE"] = "1"
        _proc = subprocess.run(
            [sys.executable, _eri4, "check", _check_path,
             "--json"],
            capture_output=True, text=True, env=_check_env)
        try:
            _verdict = json.loads(_proc.stdout)
        except ValueError:
            _verdict = None
        if _verdict is None:
            # 2.9.2 (deep-trial finding 2): an unreadable
            # verdict is a NAMED fault, never a bare refusal.
            # The historical cause was gate-output
            # contamination — program prints on the checker's
            # verdict channel — fixed at the checker in 2.9.2;
            # whatever the cause, it is named here, with the
            # first offending line as evidence.
            _first = next(
                (ln for ln in _proc.stdout.splitlines()
                 if ln.strip()), "")
            print("✗ CHECKED RUN REFUSED — the check gate's "
                  "verdict could not be read; the program did "
                  "not run")
            if _proc.stdout.strip():
                print("  ✗ gate-output contamination: 'eri "
                      "check --json' put non-JSON output on "
                      "its verdict channel (stdout); the first "
                      f"line was {_first!r}")
            else:
                print("  ✗ gate failure: the checker produced "
                      "no verdict at all (exit "
                      f"{_proc.returncode})")
            if _proc.stderr.strip():
                print(f"  {_proc.stderr.strip()}")
            return 1
        if not _verdict.get("ok"):
            print("✗ CHECKED RUN REFUSED — the check gate did "
                  "not pass on this source; the program did "
                  "not run")
            if _verdict.get("faults"):
                for _f in _verdict["faults"]:
                    print(f"  ✗ {_f.get('kind', 'fault')}: "
                          f"{_f.get('message', '')}")
            elif _proc.stderr.strip():
                print(f"  {_proc.stderr.strip()}")
            return 1
        RUNTIME["checked"] = {
            "examples": _verdict.get("examples"),
            "checks": _verdict.get("checks_passed")}
        print(f"✓ check gate passed — "
              f"{_verdict.get('checks_passed')} checks across "
              f"{_verdict.get('examples')} examples; the pass "
              "is sealed into this run's genesis")
    def write_receipts(receipt_list):
        if RUNTIME.get("capsule") is not None \
                and not _capsule_reverify(RUNTIME["capsule"]):
            # §4.1.6: the capsule is re-verified whole
            # before the seal; a capsule that no longer
            # recomputes to its identity seals nothing.
            # REPAIR-INVENTORY-004: when the re-verification
            # recorded its specific refusal (a commitment
            # disagreement, a non-regular swap-in), the seal
            # message names that class, not the generic one
            _refusal = RUNTIME["capsule"].get("seal_refusal")
            if _refusal:
                print(f"✗ CAPSULE SEAL REFUSED — {_refusal}")
            else:
                print("✗ CAPSULE SEAL REFUSED — "
                      "CAPSULE_DIGEST_DISAGREES: the capsule no "
                      "longer recomputes to the inventory digest "
                      "it was verified under; no capsule receipt "
                      "is sealed")
            RUNTIME["capsule_seal_refused"] = True
            return
        out = path + ".receipts.json"
        # testimony gets an author: the program's identity signs
        # the chain head, so the record can be attributed — and a
        # forged attribution fails verification
        _dump_receipts(out, receipt_list)
        # under retention (v1.23) the list in hand is only
        # the live window; the chain's own count is the
        # number the run sealed
        n = RUNTIME["chain_len"] if RUNTIME.get("seg") is not None \
            else len(receipt_list)
        print(f"⛓ {n} receipts written to {out} — "
              f"chain head {RUNTIME['chain'][:16]}…")
        sk, pk = eriid.load_identity()
        print(f"✍ testimony signed by {eriid.fingerprint(pk)}")
    if want_receipts:
        # a serving run (stone #29) flushes its chain as it
        # goes; the path rides in RUNTIME so serve can find it
        RUNTIME["receipts_file"] = path + ".receipts.json"
    try:
        if use_vm and mode == "run":
            import erivm
            try:
                receipts = erivm.run_source_vm(
                    src, mode,
                    os.path.dirname(os.path.abspath(path)))
            except erivm.VMRefusal as r:
                print(f"erivm: {r}; running the tree-walking "
                      f"interpreter instead", file=sys.stderr)
                receipts = run_source(
                    src, mode,
                    os.path.dirname(os.path.abspath(path)))
        else:
            receipts = run_source(src, mode,
                                  os.path.dirname(os.path.abspath(path)))
    except OlaError as e:
        print(f"ola: {e}", file=sys.stderr)
        if want_receipts:
            # a failed run's testimony matters most — seal it too
            write_receipts(RUNTIME["receipts"])
        return 1
    if mode == "run" and "alert" in RUNTIME["grants"] \
            and RUNTIME.get("alerts", 0) == 0:
        # the Watch's other half (v1.12): a completed clean look
        # lowers the flag a troubled run raised — the flag always
        # states the latest completed look, never a stale one
        flag = _alert_flag_path(
            os.path.dirname(os.path.abspath(path)))
        if os.path.exists(flag):
            os.remove(flag)
    if want_receipts:
        write_receipts(receipts)
    if RUNTIME.get("capsule_seal_refused"):
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
