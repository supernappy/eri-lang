#!/usr/bin/env python3
"""erivm — the Eri bytecode engine (SPEC §19, Speed Program W2).

The tree-walking interpreter (eri3.py) remains NORMATIVE. This
module compiles a declared core subset of Eri to bytecode and
executes it on a stack VM, admitted only on identical sealed
chains: identical stdout, identical fault name, identical
receipt-chain head.

Design rules (SPEC §19):
  * Receipts seal ONLY through eri3's own machinery — this
    module initialises eri3.RUNTIME exactly as eri3.run_source
    does and seals through eri3.receipt. No digest/sealing code
    is reimplemented here.
  * Pure builtins are eri3's own builtin functions, called,
    never reimplemented. Formatting, truthiness, shape
    judgement, vow judgement and host-fault translation are
    likewise eri3's (fmt, truthy, _check_shape/_make_shape,
    eval_expr for vow/where expressions, _host_fault).
  * Everything outside the carried subset is REFUSED BY NAME
    at compile time (VMRefusal, naming the first refused
    construct in document order); the CLI hook in eri3.py then
    runs the tree-walker instead. No VM instruction executes
    for a refused program and no receipt seals.
  * Widening (Polish Stones, 2026-12-23): the carried subset
    grew by the grant class and the tensor family, under the
    same admission law. `grant` is carried at the program's
    top level (a buried grant stays the tree-walker's to
    judge), `budget` / `retain` / `atomic` are carried as
    statements whose semantics are eri3's own runtime
    operations, and the world powers whose whole semantics
    live in an eri3 builtin function plus runtime state
    (money, deals, identity, commons, discovery, genologos,
    files, halt, the tensor family) dispatch through
    eri3.BUILTINS exactly as eval_expr dispatches them.
    Whole-tensor operators route through eri3._tensor_binop,
    as eval_expr routes them. The refusal set is re-named in
    SPEC §19 as amended.
  * Bytecode artifacts carry magic ERIVM1, a hash of the
    source, and a hash of the code payload; a tampered or
    mismatched artifact is refused, never executed on trust.
"""
import hashlib
import json
import os
import platform
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Module-identity rule: when eri3.py runs as a script it is
# __main__, and a plain `import eri3` would load a SECOND copy
# of the interpreter with its own RUNTIME — receipts sealed
# through one copy would be invisible to the other. When
# __main__ IS the interpreter, adopt that very module object so
# the VM seals through the running interpreter's own machinery.
_main = sys.modules.get("__main__")
if _main is not None and hasattr(_main, "RUNTIME") \
        and hasattr(_main, "parse_program_source"):
    eri3 = _main
else:
    import eri3
OlaError = eri3.OlaError

MAGIC = "ERIVM1"

# The pure builtins the VM carries — each executed by eri3's own
# function object (eri3.BUILTINS[name]), never reimplemented.
PURE_BUILTINS = {
    "len", "push", "keys", "range", "upper", "lower", "split",
    "join", "contains", "type_of", "sha256", "ord", "chr",
    "to_number", "program_args", "program_name",
}

# The world powers the widening carries (SPEC §19, Polish
# Stones tranche, 2026-12-23): builtins whose ENTIRE semantics
# live in eri3's own function object plus the interpreter's
# runtime state — grants judged by eri3's _need, budgets
# charged by eri3's _spend, receipts sealed by eri3.receipt,
# stores read through the same env-pinned paths. eval_expr
# dispatches a builtin call as BUILTINS[name](forced args);
# the VM's CALL_NAME does exactly that, so a carried power's
# testimony is the interpreter's by construction. What stays
# refused is everything whose semantics need more than that:
# the wall clock (`now` — no two runs share its value), the
# network and the server (`fetch`, `http_fetch`, `probe`,
# `sync`, `ws_*`, `serve` — wall-clock-sealing or blocking
# verbs), the hand / bridge / session / host bridges (their
# policy machinery is the interpreter's own), strata verbs,
# DOM verbs, `alert`, and `tabulate` (a lazy consumer — lazy
# is refused as a form).
WORLD_BUILTINS = {
    # money and the deal (the ledger is eri3's runtime state)
    "pay", "transfer", "issue", "balance", "balance_of",
    "deal_offer", "deal_accept", "deal_deliver", "deal_release",
    "deal_refund", "deal_deliver_template", "deal_status",
    "read_deals",
    # the Deal's exit (§21): carried — the VM dispatches world
    # powers through eri3's own machinery, so the book it seals
    # against is the interpreter's own
    "deal_expire", "deal_dispute", "deal_resolve",
    # identity and the commons (incl. the halt stop-word)
    "my_key", "fingerprint", "sign", "verify_claim",
    "claim", "read_claims", "endorse", "dispute",
    "read_verdicts", "trust", "halt",
    # discovery and genologos
    "list_service", "unlist", "discover", "directory",
    "scatter", "assemble",
    # files
    "read_file", "write_file", "stat_file", "list_dir",
    # the tensor / ML / autograd family — whole-tensor values
    # whose verbs are eri3's own functions; whole-tensor
    # OPERATORS route through eri3._tensor_binop in BINARY,
    # exactly as eval_expr routes them
    "tensor", "zeros", "ones", "eye", "tensor_range",
    "dot", "matmul", "matmul_fast", "conv1d", "conv2d",
    "fft", "ifft", "rfft", "tslice", "tstack", "trand",
    "tsolve", "tdet", "tinv", "relu", "sigmoid", "tanh",
    "softmax", "matvec", "tlog", "cross_entropy", "tmse",
    "gradients", "sgd_step", "adam_state", "adam_step",
    "tsave", "tload", "transpose", "reshape", "tsum",
    "tmean", "tshape", "tsize", "tat", "tset", "tlist",
}
CARRIED_BUILTINS = PURE_BUILTINS | WORLD_BUILTINS

# Statement kinds refused by name, with the name to print.
REFUSED_STMTS = {
    "hand": "'hand'",
    "session": "'session'",
    "bridge": "'bridge'",
    "import": "'import'",
    "module": "'import'",
}
REFUSED_EXPRS = {
    "lazy": "'lazy'",
    "parallel": "'parallel'",
}
CARRIED_STMTS = {
    "let", "settarget", "print", "check", "example", "return",
    "if", "while", "for", "fn", "expr", "shape",
    "grant", "budget", "retain", "atomic",
    # WRITABILITY-006 item 1: loop control, compiled to jumps
    # patched to the loop's own tick/exit points below.
    "break", "continue",
}
CARRIED_EXPRS = {
    "num", "str", "bool", "list", "record", "shape_make", "var",
    "index", "neg", "not", "binop", "call",
}


class VMRefusal(Exception):
    """A compile-time refusal BY NAME. `feature` is the named
    construct (e.g. \"'pay'\"); the run falls back to the
    tree-walking interpreter, whose run is the run of record."""

    def __init__(self, feature, reason=""):
        self.feature = feature
        self.reason = reason
        msg = f"VM REFUSED: {feature}"
        if reason:
            msg += f" — {reason}"
        super().__init__(msg)


# ---------------------------------------------------------------- scan
def _collect_fn_names(node, out):
    if isinstance(node, (list, tuple)):
        if isinstance(node, tuple) and node and node[0] == "fn":
            out.add(node[1])
        for x in node:
            _collect_fn_names(x, out)


def _scan_expr(node, fn_names, vow=False):
    kind = node[0]
    if kind in REFUSED_EXPRS:
        raise VMRefusal(REFUSED_EXPRS[kind],
                        "outside the VM's carried subset (SPEC §19)")
    if kind not in CARRIED_EXPRS:
        raise VMRefusal(f"'{kind}'",
                        "expression form outside the VM's carried "
                        "subset (SPEC §19)")
    if kind == "call":
        callee = node[1]
        if callee[0] != "var":
            raise VMRefusal(
                "call through a computed (non-name) callee",
                "the VM carries direct named calls only (SPEC §19)")
        name = callee[1]
        if vow and name in fn_names:
            raise VMRefusal(
                f"'{name}' called from a vow or 'where' rule",
                "vow and where expressions are judged by the "
                "interpreter's evaluator, which cannot call a "
                "bytecode-bodied function (SPEC §19)")
        if name in eri3.BUILTINS and name not in CARRIED_BUILTINS \
                and name not in fn_names:
            raise VMRefusal(
                f"'{name}'",
                "builtin outside the VM's carried set "
                "(SPEC §19) — its receipt semantics are the "
                "tree-walker's alone")
        for a in node[2]:
            _scan_expr(a, fn_names, vow)
        return
    if kind in ("num", "str", "bool", "var"):
        return
    if kind == "list":
        for x in node[1]:
            _scan_expr(x, fn_names, vow)
        return
    if kind == "record":
        for _k, v in node[1]:
            _scan_expr(v, fn_names, vow)
        return
    if kind == "shape_make":
        for _k, v in node[2]:
            _scan_expr(v, fn_names, vow)
        return
    if kind == "index":
        _scan_expr(node[1], fn_names, vow)
        _scan_expr(node[2], fn_names, vow)
        return
    if kind in ("neg", "not"):
        _scan_expr(node[1], fn_names, vow)
        return
    if kind == "binop":
        _scan_expr(node[2], fn_names, vow)
        _scan_expr(node[3], fn_names, vow)
        return


def _scan_block(stmts, fn_names, root=False):
    for s in stmts:
        _scan_stmt(s, fn_names, root)


def _scan_stmt(node, fn_names, root=False):
    kind = node[0]
    if kind in REFUSED_STMTS:
        raise VMRefusal(REFUSED_STMTS[kind],
                        "outside the VM's carried subset (SPEC §19)")
    if kind not in CARRIED_STMTS:
        raise VMRefusal(f"'{kind}'",
                        "statement form outside the VM's carried "
                        "subset (SPEC §19)")
    if kind == "grant":
        # Carried at the program's top level only. eri3 judges
        # a grant by runtime depth — a grant inside any nested
        # block, loop body or function body faults GRANT BROKEN
        # when it executes — and the VM's flat frames keep no
        # such depth, so a buried grant is refused by name here
        # and the tree-walker's run names it, identically.
        if not root:
            raise VMRefusal(
                "'grant'",
                "the VM carries 'grant' at the program's top "
                "level only — a grant buried in a block, a loop "
                "or a function is judged by the tree-walker "
                "(SPEC §19)")
        return
    if kind == "atomic":
        _scan_block(node[1], fn_names)
        return
    if kind == "example":
        # Run mode: an example block is a no-op in the normative
        # interpreter too, and the VM is a run-mode engine. Its
        # body is neither scanned nor compiled — exactly the
        # interpreter's run-mode treatment.
        return
    if kind == "fn":
        if node[3] is not None:
            _scan_expr(node[3], fn_names, vow=True)
        if node[4] is not None:
            _scan_expr(node[4], fn_names, vow=True)
        _scan_block(node[5], fn_names)
        return
    if kind == "shape":
        for _fname, _rule, where in node[2]:
            if where is not None:
                _scan_expr(where, fn_names, vow=True)
        return
    if kind in ("if",):
        _scan_expr(node[1], fn_names)
        _scan_block(node[2], fn_names)
        if node[3] is not None:
            _scan_block(node[3], fn_names)
        return
    if kind == "while":
        _scan_expr(node[1], fn_names)
        _scan_block(node[2], fn_names)
        return
    if kind == "for":
        _scan_expr(node[2], fn_names)
        _scan_block(node[3], fn_names)
        return
    # let / settarget / print / check / return / expr: expressions
    for x in node[1:]:
        if isinstance(x, tuple):
            _scan_expr(x, fn_names)


# ---------------------------------------------------------------- AST <-> JSON
def _ast_to_json(node):
    if isinstance(node, tuple):
        return {"$t": [_ast_to_json(x) for x in node]}
    if isinstance(node, list):
        return {"$l": [_ast_to_json(x) for x in node]}
    return node


def _ast_from_json(node):
    if isinstance(node, dict):
        if "$t" in node:
            return tuple(_ast_from_json(x) for x in node["$t"])
        if "$l" in node:
            return [_ast_from_json(x) for x in node["$l"]]
        return {k: _ast_from_json(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_ast_from_json(x) for x in node]
    return node


# ---------------------------------------------------------------- compiler
class _Code:
    def __init__(self, name, params):
        self.name = name
        self.params = params
        self.requires = None
        self.ensures = None
        self.instrs = []          # list of [op, arg]

    def emit(self, op, arg=None):
        self.instrs.append([op, arg])
        return len(self.instrs) - 1

    def patch(self, at, arg):
        self.instrs[at][1] = arg


class _Compiler:
    def __init__(self):
        self.functions = []       # list of _Code (fn bodies)
        self.loop_seq = 0
        # WRITABILITY-006 item 1: the stack of loops whose bodies
        # are being compiled in the CURRENT _Code, innermost
        # last; each entry collects the JUMP sites a break /
        # continue in that body emitted, patched when the loop's
        # exit / tick points are known. Saved and reset at every
        # fn boundary — loop control belongs to its own function.
        self.loop_stack = []

    def compile_program(self, program):
        main = _Code("<main>", [])
        self._block(main, program)
        main.emit("HALT")
        return main

    def _block(self, code, stmts):
        for s in stmts:
            self._stmt(code, s)

    def _loop_id(self):
        self.loop_seq += 1
        return self.loop_seq

    def _stmt(self, code, node):
        kind = node[0]
        if kind == "let":
            self._expr(code, node[2])
            code.emit("STORE_LOCAL", node[1])
        elif kind == "settarget":
            target = node[1]
            # the normative order: the VALUE is evaluated first,
            # then the target's object and index
            self._expr(code, node[2])
            if target[0] == "var":
                code.emit("ASSIGN_NAME", target[1])
            else:
                self._expr(code, target[1])
                self._expr(code, target[2])
                code.emit("SET_INDEX")
        elif kind == "print":
            self._expr(code, node[1])
            code.emit("PRINT")
        elif kind == "check":
            self._expr(code, node[1])
            code.emit("CHECK", eri3.unparse(node[1]))
        elif kind == "example":
            pass  # run-mode no-op, as in the interpreter
        elif kind == "expr":
            self._expr(code, node[1])
            code.emit("POP")
        elif kind == "return":
            if node[1] is not None:
                self._expr(code, node[1])
            else:
                code.emit("LOAD_CONST", None)
            code.emit("RETURN")
        elif kind == "if":
            self._expr(code, node[1])
            jf = code.emit("JUMP_IF_FALSE", None)
            self._block(code, node[2])
            if node[3] is not None:
                j = code.emit("JUMP", None)
                code.patch(jf, len(code.instrs))
                self._block(code, node[3])
                code.patch(j, len(code.instrs))
            else:
                code.patch(jf, len(code.instrs))
        elif kind == "while":
            lid = self._loop_id()
            code.emit("LOOP_RESET", lid)
            top = len(code.instrs)
            self._expr(code, node[1])
            jf = code.emit("JUMP_IF_FALSE", None)
            ctx = {"breaks": [], "continues": []}
            self.loop_stack.append(ctx)
            self._block(code, node[2])
            self.loop_stack.pop()
            # continue lands on the tick, so a continued turn
            # counts toward the loop's safety budget exactly as
            # a completed one does (the interpreter counts both)
            tick = len(code.instrs)
            for at in ctx["continues"]:
                code.patch(at, tick)
            code.emit("LOOP_TICK", lid)
            code.emit("JUMP", top)
            end = len(code.instrs)
            code.patch(jf, end)
            for at in ctx["breaks"]:
                code.patch(at, end)
        elif kind == "for":
            lid = self._loop_id()
            self._expr(code, node[2])
            code.emit("FOR_PREP", lid)
            top = len(code.instrs)
            nxt = code.emit("FOR_NEXT", [lid, None])
            code.emit("STORE_LOCAL", node[1])
            ctx = {"breaks": [], "continues": []}
            self.loop_stack.append(ctx)
            self._block(code, node[3])
            self.loop_stack.pop()
            tick = len(code.instrs)
            for at in ctx["continues"]:
                code.patch(at, tick)
            code.emit("LOOP_TICK", lid)
            code.emit("JUMP", top)
            end = len(code.instrs)
            code.instrs[nxt][1][1] = end
            for at in ctx["breaks"]:
                code.patch(at, end)
        elif kind == "break":
            if not self.loop_stack:
                raise VMRefusal("'break'",
                                "loop control outside a loop in "
                                "its own function — the parser "
                                "never emits this; refused by name "
                                "rather than compiled (SPEC §19)")
            at = code.emit("JUMP", None)
            self.loop_stack[-1]["breaks"].append(at)
        elif kind == "continue":
            if not self.loop_stack:
                raise VMRefusal("'continue'",
                                "loop control outside a loop in "
                                "its own function — the parser "
                                "never emits this; refused by name "
                                "rather than compiled (SPEC §19)")
            at = code.emit("JUMP", None)
            self.loop_stack[-1]["continues"].append(at)
        elif kind == "fn":
            sub = _Code(node[1], list(node[2]))
            sub.requires = node[3]
            sub.ensures = node[4]
            self.functions.append(sub)
            save_stack = self.loop_stack
            self.loop_stack = []
            self._block(sub, node[5])
            self.loop_stack = save_stack
            sub.emit("LOAD_CONST", None)
            sub.emit("RETURN")
            code.emit("MAKE_FUNCTION", len(self.functions) - 1)
            code.emit("STORE_LOCAL", node[1])
        elif kind == "shape":
            fields = [[f, r, w] for (f, r, w) in node[2]]
            code.emit("SHAPE_DECL", [node[1], fields])
        elif kind == "grant":
            code.emit("GRANT", list(node[1]))
        elif kind == "budget":
            self._expr(code, node[2])
            code.emit("BUDGET", node[1])
        elif kind == "retain":
            self._expr(code, node[1])
            self._expr(code, node[2])
            code.emit("RETAIN")
        elif kind == "atomic":
            code.emit("ATOMIC_BEGIN")
            self._block(code, node[1])
            code.emit("ATOMIC_COMMIT")
        else:  # pragma: no cover — the scan refuses first
            raise VMRefusal(f"'{kind}'", "uncompiled statement form")

    def _expr(self, code, node):
        kind = node[0]
        if kind in ("num", "str", "bool"):
            code.emit("LOAD_CONST", node[1])
        elif kind == "var":
            code.emit("LOAD_NAME", node[1])
        elif kind == "list":
            for x in node[1]:
                self._expr(code, x)
            code.emit("BUILD_LIST", len(node[1]))
        elif kind == "record":
            for _k, v in node[1]:
                self._expr(code, v)
            code.emit("BUILD_RECORD", [k for k, _v in node[1]])
        elif kind == "shape_make":
            for _k, v in node[2]:
                self._expr(code, v)
            code.emit("SHAPE_MAKE", [node[1], [k for k, _v in node[2]]])
        elif kind == "index":
            self._expr(code, node[1])
            self._expr(code, node[2])
            code.emit("INDEX")
        elif kind == "neg":
            self._expr(code, node[1])
            code.emit("NEG")
        elif kind == "not":
            self._expr(code, node[1])
            code.emit("NOT")
        elif kind == "binop":
            op = node[1]
            if op == "and":
                # truthy(left) and truthy(right), short-circuit:
                # a false left IS the result and stays on the stack
                self._expr(code, node[2])
                code.emit("TO_BOOL")
                end = code.emit("JUMP_IF_FALSE_PEEK", None)
                code.emit("POP")
                self._expr(code, node[3])
                code.emit("TO_BOOL")
                code.patch(end, len(code.instrs))
            elif op == "or":
                self._expr(code, node[2])
                code.emit("TO_BOOL")
                end = code.emit("JUMP_IF_TRUE_PEEK", None)
                code.emit("POP")
                self._expr(code, node[3])
                code.emit("TO_BOOL")
                code.patch(end, len(code.instrs))
            else:
                self._expr(code, node[2])
                self._expr(code, node[3])
                code.emit("BINARY", op)
        elif kind == "call":
            name = node[1][1]  # scan guaranteed a ("var", name) callee
            for a in node[2]:
                self._expr(code, a)
            code.emit("CALL_NAME", [name, len(node[2])])
        else:  # pragma: no cover — the scan refuses first
            raise VMRefusal(f"'{kind}'", "uncompiled expression form")


def compile_program_ast(program):
    """Scan + compile an expanded AST. Raises VMRefusal by name."""
    fn_names = set()
    _collect_fn_names(program, fn_names)
    _scan_block(program, fn_names, root=True)
    comp = _Compiler()
    main = comp.compile_program(program)
    return main, comp.functions


def compile_source(src, base_dir="."):
    """Parse (eri3's parser, import expansion included) and
    compile. OlaError propagates (a syntax fault is the
    interpreter's pre-run fault too); VMRefusal names the first
    refused construct."""
    program = eri3.parse_program_source(src, base_dir)
    main, functions = compile_program_ast(program)
    return main, functions


# ---------------------------------------------------------------- artifact
def _code_to_json(code):
    return {
        "name": code.name,
        "params": list(code.params),
        "requires": _ast_to_json(code.requires)
        if code.requires is not None else None,
        "ensures": _ast_to_json(code.ensures)
        if code.ensures is not None else None,
        "instrs": [[op, _ast_to_json(arg)] for op, arg in code.instrs],
    }


def _code_from_json(data):
    code = _Code(data["name"], list(data["params"]))
    code.requires = _ast_from_json(data["requires"]) \
        if data["requires"] is not None else None
    code.ensures = _ast_from_json(data["ensures"]) \
        if data["ensures"] is not None else None
    code.instrs = [[op, _ast_from_json(arg)] for op, arg in data["instrs"]]
    return code


def build_artifact(src, base_dir="."):
    main, functions = compile_source(src, base_dir)
    payload = {"main": _code_to_json(main),
               "functions": [_code_to_json(f) for f in functions]}
    canon = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return {
        "magic": MAGIC,
        "format": 1,
        "source_sha256": hashlib.sha256(src.encode()).hexdigest(),
        "payload": payload,
        "payload_sha256": hashlib.sha256(canon.encode()).hexdigest(),
    }


def save_artifact(artifact, path):
    with open(path, "w") as f:
        json.dump(artifact, f, indent=1)


def load_artifact(path, src=None):
    """Load and VERIFY an artifact. Any mismatch is a refusal by
    name — a tampered artifact is never executed on trust."""
    try:
        with open(path) as f:
            art = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise VMRefusal("bytecode artifact",
                        f"cannot be read as an ERIVM1 artifact ({e})")
    if not isinstance(art, dict) or art.get("magic") != MAGIC:
        raise VMRefusal("bytecode artifact",
                        "format magic is not ERIVM1 — refused, "
                        "not executed on trust")
    payload = art.get("payload")
    canon = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(canon.encode()).hexdigest() != art.get("payload_sha256"):
        raise VMRefusal("bytecode artifact",
                        "payload hash mismatch — the artifact was "
                        "altered after compilation; refused, not "
                        "executed on trust")
    if src is not None and hashlib.sha256(src.encode()).hexdigest() \
            != art.get("source_sha256"):
        raise VMRefusal("bytecode artifact",
                        "source hash mismatch — the artifact was "
                        "not compiled from this source; refused, "
                        "not executed on trust")
    main = _code_from_json(payload["main"])
    functions = [_code_from_json(f) for f in payload["functions"]]
    return main, functions


# ---------------------------------------------------------------- VM
class VMFunction(eri3.Function):
    """A user function whose body is bytecode. Subclasses
    eri3.Function so every interpreter type test (type_of,
    tabulate's guard, fmt) sees a function exactly as before."""

    def __init__(self, code, functions, env):
        super().__init__(code.name, code.params, code.requires,
                         code.ensures, code.instrs, env)
        self.code = code
        self.functions = functions


class _Frame:
    __slots__ = ("code", "functions", "env", "stack", "ip",
                 "loop_counts", "iterators", "atomics")

    def __init__(self, code, functions, env):
        self.code = code
        self.functions = functions
        self.env = env
        self.stack = []
        self.ip = 0
        self.loop_counts = {}
        self.iterators = {}
        self.atomics = []


def _call_vm_function(fn, args):
    """eri3.call_function's protocol, word for word, with the
    body executed as bytecode: arity fault, requires vow
    (judged by eri3.eval_expr, sealed by eri3.receipt), body,
    ensures vow."""
    if len(args) != len(fn.params):
        raise OlaError(f"{fn.name}() takes {len(fn.params)} arguments, "
                       f"got {len(args)}"
                       + eri3._arity_teaching(fn, args))
    eri3._enter_call()
    stack = eri3.RUNTIME.setdefault("fn_stack", [])
    stack.append(fn.name)
    try:
        return _call_vm_function_body(fn, args)
    finally:
        stack.pop()
        eri3._exit_call()


def _call_vm_function_body(fn, args):
    local = eri3.Env(fn.env)
    for p, a in zip(fn.params, args):
        local.set_local(p, a)
    if fn.requires is not None:
        if not eri3.truthy(eri3.eval_expr(fn.requires, local)):
            given = ", ".join(f"{p}={eri3.fmt(a)}"
                              for p, a in zip(fn.params, args))
            raise OlaError(
                f"VOW BROKEN in {fn.name}(): requires failed — "
                f"({eri3.unparse(fn.requires)}) with {given}")
        eri3.receipt("vow", f"{fn.name} requires held")
    result = _run_frame(_Frame(fn.code, fn.functions, local))
    if result is _NO_RETURN:
        result = None
    if fn.ensures is not None:
        check_env = eri3.Env(fn.env)
        for p, a in zip(fn.params, args):
            check_env.set_local(p, a)
        check_env.set_local("result", result)
        if not eri3.truthy(eri3.eval_expr(fn.ensures, check_env)):
            raise OlaError(
                f"VOW BROKEN in {fn.name}(): ensures failed — "
                f"({eri3.unparse(fn.ensures)}) with "
                f"result={eri3.fmt(result)}")
        eri3.receipt("vow", f"{fn.name} ensures held")
    return result


def _atomic_rollback(fr):
    """eri3's atomic rollback, word for word (exec_stmt's
    'atomic' branch): the ledger truncates to its pre-block
    length, the budget charges restore, and files written in
    the block return to their pre-block content (or vanish,
    if the block created them). Receipts are never rolled
    back — the rollback itself seals, in the caller."""
    RUNTIME = eri3.RUNTIME
    del RUNTIME["ledger"][fr["ledger"]:]
    RUNTIME["spent"] = fr["spent"]
    for path, content in fr["files"].items():
        if content is None:
            if os.path.exists(path):
                os.remove(path)
        else:
            with open(path, "w") as f:
                f.write(content)


def _run_frame(frame):
    # The frame wrapper: an OlaError escaping the loop unwinds
    # this frame's open atomic blocks, innermost first, each
    # rolling back and sealing its rollback — eri3's atomic
    # catches OlaError and only OlaError. A host fault (a raw
    # Python exception) leaves the atomic frames standing,
    # exactly as the interpreter leaves them, and a RETURN
    # leaves them too (the interpreter's atomic seals no
    # commit for a block a return walks out of).
    try:
        return _exec_loop(frame)
    except OlaError:
        while frame.atomics:
            fr = frame.atomics.pop()
            eri3.RUNTIME["atomic_stack"].pop()
            _atomic_rollback(fr)
            eri3.receipt("atomic", "rolled back — every effect "
                                   "in the block was undone")
        raise


def _exec_loop(frame):
    # Hot loop. Locals are bound once; name resolution tries the
    # frame's own dict before walking the Env chain (the common
    # case for locals and globals alike); arithmetic takes a
    # fast path for plain number operands and falls back to the
    # full interpreter-semantics path otherwise. Every fallback
    # is eri3's own code or eri3's own exception translation, so
    # the semantics — and therefore the chain — do not move.
    instrs = frame.code.instrs
    stack = frame.stack
    push = stack.append
    pop = stack.pop
    env = frame.env
    env_vars = env.vars
    RUNTIME = eri3.RUNTIME
    truthy = eri3.truthy
    fmt = eri3.fmt
    OlaError_ = eri3.OlaError
    ip = 0
    n_instrs = len(instrs)
    while ip < n_instrs:
        op, arg = instrs[ip]
        ip += 1
        if op == "LOAD_CONST":
            push(arg)
        elif op == "LOAD_NAME":
            try:
                push(env_vars[arg])
            except KeyError:
                try:
                    push(env.get(arg))
                except eri3.OlaError:
                    # WRITABILITY-006 item 6: the absence
                    # literal, resolved exactly as the
                    # interpreter resolves it (eri3.eval_expr):
                    # an unbound 'nothing' is the absent value;
                    # any other unbound name keeps its fault.
                    if arg == "nothing":
                        push(None)
                    else:
                        raise
        elif op == "STORE_LOCAL":
            env_vars[arg] = pop()
        elif op == "ASSIGN_NAME":
            v = pop()
            e = env
            while True:
                if arg in e.vars:
                    e.vars[arg] = v
                    break
                e = e.parent
                if e is None:
                    raise OlaError_(
                        f"cannot assign to undefined name {arg!r}")
        elif op == "POP":
            pop()
        elif op == "DUP":
            push(stack[-1])
        elif op == "BUILD_LIST":
            if arg:
                items = stack[len(stack) - arg:]
                del stack[len(stack) - arg:]
                push(list(items))
            else:
                push([])
        elif op == "BUILD_RECORD":
            n = len(arg)
            if n:
                vals = stack[len(stack) - n:]
                del stack[len(stack) - n:]
                push(dict(zip(arg, vals)))
            else:
                push({})
        elif op == "INDEX":
            idx = pop()
            obj = pop()
            if type(obj) is list and type(idx) is int:
                try:
                    push(obj[idx])
                except IndexError:
                    raise OlaError_(
                        f"cannot read index {fmt(idx)} here")
            else:
                obj = obj.force() if isinstance(obj, eri3.Lazy) else obj
                idx = idx.force() if isinstance(idx, eri3.Lazy) else idx
                if isinstance(idx, eri3.LazySeq):
                    idx = idx.materialize()
                if isinstance(obj, eri3.Tensor):
                    push(eri3._tensor_row(obj, idx))
                else:
                    try:
                        push(obj[idx])
                    except (KeyError, IndexError, TypeError):
                        raise OlaError_(
                            f"cannot read index {fmt(idx)} here")
        elif op == "SET_INDEX":
            idx = pop()
            obj = pop()
            value = pop()
            if type(obj) is list and type(idx) is int:
                try:
                    obj[idx] = value
                except IndexError:
                    raise OlaError_(
                        f"cannot write index {fmt(idx)} here")
            else:
                obj = eri3._force(obj)
                idx = eri3._force(idx)
                if isinstance(idx, eri3.LazySeq):
                    idx = idx.materialize()
                if isinstance(obj, eri3.Tensor):
                    eri3._tensor_set_row(obj, idx, value)
                elif isinstance(obj, eri3.LazySeq):
                    try:
                        obj[idx] = value
                    except (TypeError, IndexError):
                        raise OlaError_(
                            f"cannot write index {fmt(idx)} here")
                elif isinstance(obj, eri3.ShapedRecord):
                    missing = object()
                    old = obj.get(idx, missing)
                    obj[idx] = value
                    try:
                        eri3._check_shape(obj.__shape__, obj, env)
                    except OlaError_:
                        if old is missing:
                            del obj[idx]
                        else:
                            obj[idx] = old
                        raise
                else:
                    try:
                        obj[idx] = value
                    except (TypeError, IndexError):
                        raise OlaError_(
                            f"cannot write index {fmt(idx)} here")
        elif op == "NEG":
            v = pop()
            if type(v) in (int, float):
                push(-v)
            else:
                v = v.force() if isinstance(v, eri3.Lazy) else v
                if isinstance(v, eri3.LazySeq):
                    v = v.materialize()
                if isinstance(v, eri3.Tensor):
                    push(eri3._tensor_neg(v))
                else:
                    push(-v)
        elif op == "NOT":
            push(not truthy(pop()))
        elif op == "TO_BOOL":
            push(truthy(pop()))
        elif op == "BINARY":
            right = pop()
            left = pop()
            tl = type(left)
            tr = type(right)
            if (tl is int or tl is float) and (tr is int or tr is float):
                if arg == "+":
                    push(left + right)
                elif arg == "-":
                    push(left - right)
                elif arg == "*":
                    push(left * right)
                elif arg == "/":
                    push(left / right)
                elif arg == "%":
                    push(left % right)
                elif arg == "//":
                    # 2.10.2: floor division, the interpreter's
                    # own operation on the same host values (exact
                    # for integers, floor throughout; a zero
                    # divisor's ZeroDivisionError is named the
                    # ARITHMETIC FAULT by the run wrapper, exactly
                    # as for / and %)
                    push(left // right)
                elif arg == "==":
                    push(left == right)
                elif arg == "!=":
                    push(left != right)
                elif arg == "<":
                    push(left < right)
                elif arg == "<=":
                    push(left <= right)
                elif arg == ">":
                    push(left > right)
                elif arg == ">=":
                    push(left >= right)
                else:
                    # an operator with no case here faults by
                    # name, never falls through into another
                    # operation (the fall-through is what
                    # miscompiled '//' in TOKEN-DESIGN-PASS-003's
                    # first candidate, before its Amendment A)
                    raise OlaError_(
                        f"VM BINARY: unsupported operator {arg!r}")
            elif tl is str and tr is str and arg == "+":
                push(left + right)
            else:
                left = left.force() if isinstance(left, eri3.Lazy) else left
                right = right.force() if isinstance(right, eri3.Lazy) else right
                if isinstance(left, eri3.LazySeq):
                    left = left.materialize()
                if isinstance(right, eri3.LazySeq):
                    right = right.materialize()
                if isinstance(left, eri3.Tensor) \
                        or isinstance(right, eri3.Tensor):
                    # whole-tensor operations, routed exactly
                    # as eval_expr routes them (SPEC §19): the
                    # arithmetic is eri3._tensor_binop's, the
                    # two faults are eri3's words
                    if arg == "+" and (isinstance(left, str)
                                       or isinstance(right, str)):
                        push(fmt(left) + fmt(right))
                    elif arg in ("+", "-", "*", "/"):
                        push(eri3._tensor_binop(arg, left, right))
                    elif arg == "==":
                        push(left == right)
                    elif arg == "!=":
                        push(left != right)
                    elif arg == "%":
                        raise OlaError_(
                            "'%' is not a whole-tensor "
                            "operation — tensors support "
                            "+ - * / element-wise, dot and "
                            "matmul")
                    else:
                        raise OlaError_(
                            f"cannot compare "
                            f"{eri3._type_name(left)} and "
                            f"{eri3._type_name(right)} — a "
                            f"tensor has no order; reduce it "
                            f"(tsum, tmean) or compare "
                            f"elements with tat")
                elif arg == "+":
                    if isinstance(left, str) or isinstance(right, str):
                        push(fmt(left) + fmt(right))
                    else:
                        push(left + right)
                elif arg == "-":
                    push(left - right)
                elif arg == "*":
                    push(left * right)
                elif arg == "/":
                    push(left / right)
                elif arg == "%":
                    push(left % right)
                elif arg == "//":
                    # 2.10.2: floor division on forced operands —
                    # the interpreter's checks and words, in its
                    # order (a tensor operand never reaches here:
                    # the tensor branch above judges it first,
                    # with the same words the interpreter uses)
                    if (isinstance(left, bool)
                            or isinstance(right, bool)
                            or not isinstance(left, (int, float))
                            or not isinstance(right, (int, float))):
                        raise OlaError_(
                            f"'//' needs two numbers, got "
                            f"{eri3._type_name(left)} and "
                            f"{eri3._type_name(right)}")
                    q = left // right
                    push(q if (type(left) is int
                               and type(right) is int)
                         else float(q))
                elif arg == "==":
                    push(left == right)
                elif arg == "!=":
                    push(left != right)
                elif arg == "<":
                    push(left < right)
                elif arg == "<=":
                    push(left <= right)
                elif arg == ">":
                    push(left > right)
                elif arg == ">=":
                    push(left >= right)
                else:
                    # as in the fast path above: an operator with
                    # no case here faults by name, never falls
                    # through silently (TOKEN-DESIGN-PASS-003
                    # Amendment A's rule, carried into the port)
                    raise OlaError_(
                        f"VM BINARY: unsupported operator {arg!r}")
        elif op == "JUMP":
            ip = arg
        elif op == "JUMP_IF_FALSE":
            v = pop()
            if v is not True and not (v if type(v) is bool else truthy(v)):
                ip = arg
        elif op == "JUMP_IF_TRUE_PEEK":
            v = stack[-1]
            if v if type(v) is bool else truthy(v):
                ip = arg
        elif op == "JUMP_IF_FALSE_PEEK":
            v = stack[-1]
            if not (v if type(v) is bool else truthy(v)):
                ip = arg
        elif op == "PRINT":
            _line = fmt(pop())
            print(_line)
            eri3._note_output(_line)
        elif op == "CHECK":
            if not truthy(pop()):
                raise OlaError_(f"CHECK FAILED: ({arg})")
            RUNTIME["checks"] += 1
        elif op == "LOOP_RESET":
            frame.loop_counts[arg] = 0
        elif op == "LOOP_TICK":
            n = frame.loop_counts.get(arg, 0) + 1
            frame.loop_counts[arg] = n
            if n > eri3.MAX_LOOP:
                raise OlaError_("loop ran too long (safety stop)")
        elif op == "FOR_PREP":
            iterable = eri3._force(pop())
            if isinstance(iterable, eri3.Tensor):
                raise OlaError_(
                    "for loop needs a list — tensors move whole "
                    "(index a row with a[i], or reduce with "
                    "tsum/tmean)")
            frame.iterators[arg] = iter(iterable)
        elif op == "FOR_NEXT":
            lid, end = arg
            try:
                push(next(frame.iterators[lid]))
            except StopIteration:
                ip = end
        elif op == "MAKE_FUNCTION":
            sub = frame.functions[arg]
            push(VMFunction(sub, frame.functions, env))
        elif op == "SHAPE_DECL":
            name, fields = arg
            fields = [(f, r, w) for (f, r, w) in fields]
            RUNTIME["shapes"][name] = fields
            env_vars[name] = ("shape", name)
        elif op == "SHAPE_MAKE":
            name, keys = arg
            n = len(keys)
            if n:
                vals = stack[len(stack) - n:]
                del stack[len(stack) - n:]
                data = dict(zip(keys, vals))
            else:
                data = {}
            push(eri3._make_shape(name, data, env))
        elif op == "GRANT":
            # eri3's judgement, word for word: the scanner
            # admits grant only at the program's top level, so
            # the depth is 0 here by construction — the check
            # stands so the opcode IS the interpreter's rule,
            # not an approximation of it
            if eri3.RUNTIME.get("depth", 0) > 0:
                raise OlaError_(
                    "GRANT BROKEN: 'grant' belongs at the top "
                    "level of the program — a grant buried in a "
                    "function, a block or an example grants "
                    "nothing (the checker faults this before "
                    "the run)")
            eri3.RUNTIME["grants"].update(arg)
        elif op == "BUDGET":
            v = pop()
            if eri3.RUNTIME.get("branch_ctx") is not None:
                raise OlaError_(
                    "PARALLEL REFUSED: 'budget' cannot be "
                    "declared inside a branch — budgets "
                    "partition at the block, from the "
                    "program's declarations")
            if not eri3._is_number(v):
                raise OlaError_(
                    f"BUDGET BROKEN: 'budget {arg}' must be a "
                    f"number, got {fmt(v)} — a budget is a "
                    f"number or it is nothing")
            eri3.RUNTIME["budgets"][arg] = v
        elif op == "RETAIN":
            win = pop()
            seg = pop()
            if eri3.RUNTIME.get("branch_ctx") is not None:
                raise OlaError_(
                    "PARALLEL REFUSED: 'retain' cannot be "
                    "declared inside a branch — a retention "
                    "rule rewrites the testimony discipline "
                    "mid-run")
            eri3._declare_retention(seg, win)
        elif op == "ATOMIC_BEGIN":
            fr = {"ledger": len(eri3.RUNTIME["ledger"]),
                  "spent": dict(eri3.RUNTIME["spent"]),
                  "files": {}}
            eri3.RUNTIME["atomic_stack"].append(fr)
            frame.atomics.append(fr)
        elif op == "ATOMIC_COMMIT":
            eri3.RUNTIME["atomic_stack"].pop()
            frame.atomics.pop()
            eri3.receipt("atomic", "committed")
        elif op == "CALL_NAME":
            name, argc = arg
            if argc:
                args = stack[len(stack) - argc:]
                del stack[len(stack) - argc:]
                args = list(args)
            else:
                args = []
            fn = env_vars.get(name, _MISSING)
            if fn is _MISSING and env.parent is not None:
                try:
                    fn = env.get(name)
                except OlaError_:
                    fn = _MISSING
            if fn is not _MISSING:
                if isinstance(fn, VMFunction):
                    push(_call_vm_function(fn, args))
                elif isinstance(fn, eri3.Function):
                    push(eri3.call_function(fn, args))
                else:
                    raise OlaError_(f"{fmt(fn)} is not callable")
            elif name in eri3.BUILTINS:
                if name not in CARRIED_BUILTINS:
                    raise VMRefusal(
                        f"'{name}'",
                        "builtin outside the VM's carried set")
                if any(isinstance(a, eri3.Lazy) for a in args):
                    args = [eri3._force(a) for a in args]
                push(eri3.BUILTINS[name](args))
            else:
                push(env.get(name))  # eri3's undefined-name fault
        elif op == "RETURN":
            return pop() if stack else None
        elif op == "HALT":
            return _NO_RETURN
        else:  # pragma: no cover
            raise VMRefusal(f"opcode '{op}'",
                            "unknown opcode — artifact not from "
                            "this compiler; refused")


_MISSING = object()
_NO_RETURN = object()


def execute_compiled(main, functions):
    result = _run_frame(_Frame(main, functions, eri3.Env()))
    if result is not _NO_RETURN:
        # a top-level return: the tree-walker lets ReturnSignal
        # escape into run_source's host-fault translation, and
        # the VM reproduces exactly that path
        raise eri3.ReturnSignal(result)


# ---------------------------------------------------------------- entry
def run_source_vm(src, mode="run", base_dir="."):
    """Mirror of eri3.run_source for the carried subset: same
    RUNTIME initialisation, same start/finish receipts (sealed
    by eri3.receipt), same host-fault translation. Raises
    VMRefusal (compile time, before any receipt seals) for
    anything outside the subset."""
    if mode != "run":
        raise VMRefusal(f"'{mode} mode'",
                        "the VM is a run-mode engine; check mode "
                        "is the tree-walker's and checker's alone")
    # Compile BEFORE touching runtime state: a refusal leaves
    # the interpreter's state exactly as a fresh run finds it,
    # so the eri3.py fallback starts clean.
    main, functions = compile_source(src, base_dir)
    eri3.RUNTIME.update({
        "mode": mode, "grants": set(), "checks": 0,
        "examples": 0, "ledger": [], "receipts": [],
        "chain": "GENESIS", "chain_len": 0, "fn_stack": [],
        "retention": None, "seg": None, "seg_blocked": None,
        "serving": False, "budgets": {},
        "spent": {"money": 0, "net": 0, "files": 0,
                  "tensor": 0, "serve": 0},
        "atomic_stack": [], "shapes": {}, "alerts": 0,
        "dom": {}, "dom_handlers": {},
        "channels": {}, "chan_seq": 0,
        "branch_ctx": None, "branch_receipts": None,
        "branch_prints": None,
        "hand_policy": {"root": None, "allow": [],
                        "excerpt": 0, "timeout": 10},
        "bridge_policy": {"root": None, "engines": {},
                          "excerpt": 0},
        "session_policy": {"max": None, "lifetime": None,
                           "idle": 200},
        "sessions": {}, "sess_seq": 0,
        "out_hash": None, "out_bytes": 0, "out_lines": 0,
        # the bindings' backend identity is the INTERPRETER's:
        # the VM is a run-mode engine of this backend, and its
        # chains are the interpreter's chains (the conformance
        # law prove_vm judges). Labeling them "vm" would make
        # every VM head differ from the tree-walker's for the
        # same run — a provenance distinction that repeals the
        # property the VM exists to keep. engine_name /
        # engine_runtime are therefore left unset here, and
        # authority_leg_detail's defaults (interpreter /
        # python-<version>) apply, exactly as a tree-walked
        # run seals them.
        "engine_runtime": "python-" + platform.python_version(),
        "host_manifest": eri3.RUNTIME.get("host_manifest"),
        "host_manifest_src": eri3.RUNTIME.get("host_manifest_src"),
        "host_table": eri3.RUNTIME.get("host_table") or {},
        "base_dir": base_dir,
        "digest": (eri3.RUNTIME.get("digest_override")
                   if mode == "replay" else None)
                  or eri3._default_digest_version(),
        "replay": eri3.RUNTIME.get("replay")
                  if mode == "replay" else None,
        "depth": 0, "call_depth": 0})
    eri3._seal_genesis(src, eri3.parse_program_source(src, base_dir))
    eri3.receipt("run", "program started")
    try:
        execute_compiled(main, functions)
    except OlaError:
        # run_source's run-end discipline, mirrored: the
        # session broom is eri3's own and a no-op here (the
        # VM refuses session verbs by name, so no session can
        # be open) — the calls stand so the two entry points
        # differ in nothing the testimony can see
        eri3._close_all_sessions("fault")
        if mode in ("run", "replay"):
            eri3._seal_output_commitment()
        raise
    except Exception as e:
        eri3._close_all_sessions("fault")
        if mode in ("run", "replay"):
            eri3._seal_output_commitment()
        raise eri3._host_fault(e)
    eri3._close_all_sessions("program end")
    if mode in ("run", "replay"):
        eri3._seal_output_commitment()
    eri3.receipt("run", "program finished clean")
    return eri3.RUNTIME["receipts"]


def main(argv):
    """erivm compile <file.ola> -o <file.erivmc> | erivm run <file.erivmc>"""
    if len(argv) >= 2 and argv[0] == "compile":
        src_path = argv[1]
        out = None
        if "-o" in argv:
            out = argv[argv.index("-o") + 1]
        with open(src_path) as f:
            src = f.read()
        try:
            art = build_artifact(
                src, os.path.dirname(os.path.abspath(src_path)))
        except VMRefusal as r:
            print(f"erivm: {r}", file=sys.stderr)
            return 1
        save_artifact(art, out or (src_path + ".erivmc"))
        print(f"erivm: compiled {src_path} -> {out or (src_path + '.erivmc')}")
        return 0
    print("usage: erivm.py compile <file.ola> [-o out.erivmc]",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
