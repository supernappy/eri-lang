#!/usr/bin/env python3
"""erigraph — the Alien Form, step one (Eri v1.29, stone #39).

A program as a sealed graph. Until this stone an Ola program existed
in exactly one form: text, written to be read by the AI that authored
it and the human who must believe it. The north star (ROAD-V2-PICTURE:
"alien, testimony-first, no links") asks what a program looks like
when it travels between minds that do not read each other's text —
and step one of the answer is this: the SAME program, as a canonical
graph, sealed by its author, runnable and checkable in that form
alone. The text form remains fully supported; nothing is deprecated.

THE GRAPH. Nodes are the program's own things — operations, vows,
grants, shapes, declarations, expressions — and edges are its
structure: each edge names the role its child plays in its parent
("requires", "body:3", "arg:0", "field:qty:where"). The encoding is
schema-driven, one case per AST kind the parser can produce; a kind
the schema does not know is REFUSED BY NAME, never approximated.
An unexpanded `import` node is likewise refused: the graph encodes
the expanded program (imports already resolved into `module` nodes
carrying their definitions), so a graph artifact is self-contained
and runs where the module files are not.

CANONICAL MEANS: the same program always yields the same graph
bytes. Node ids are assigned in one deterministic pre-order walk;
the canonical form is one JSON object (format / version / nodes /
edges / root) dumped with sorted keys, tight separators, ASCII only.
ERASED (cosmetic, never reaches the AST, so never reaches the
graph): comments, whitespace and blank lines, statement separators,
parenthesization, and the spelling of a field access (`o.item` and
`o["item"]` are the same AST). PRESERVED (semantic, changes the
graph): every name, literal (ints and floats are distinct kinds;
a float is stored as its exact hex form), operator, statement
order, vow, grant, shape rule and example. Source positions are
NOT carried — the graph has no line numbers; that is an honest
loss, named in GRAPH-REPORT.md.

THE SEAL. Over the canonical bytes: a SHA-256 digest, and an
Ed25519 signature by the AUTHOR's installation identity (the
stone-9 machinery, eriid) over "ola-graph-v1|<digest>". The seal
carries authorship: who sealed this program. It does NOT carry
execution: a run from the graph seals its receipt chain under the
RUNNER's identity, exactly as a text run does — the receipts'
signature is the runner's, the graph's seal is the author's, and
the two are never conflated. Any tampered node or edge breaks the
digest, and seal verification runs BEFORE any checking or running:
a broken seal is its own verdict (GRAPH SEAL BROKEN), never a
checker fault and never a run.

RENDERING. A graph renders back to real Ola text — runnable,
checkable source, not a dump. The rendering is canonical in
spirit, not in cosmetics: comments and original formatting are
gone (stated, not hidden), expressions are parenthesized for
safety, and a `module` node renders as the `import` it came from
(so re-graphing a rendering resolves the same modules and yields
the identical graph — proven, in the project, by
proofs/prove_graph.py).

Usage:
  erigraph.py to-graph <prog.ola> [-o out.erigraph.json]
  erigraph.py verify   <graph.erigraph.json>
  erigraph.py check    <graph.erigraph.json> [--json]
  erigraph.py run      <graph.erigraph.json> [--receipts]
  erigraph.py render   <graph.erigraph.json> [-o out.ola]
"""
import hashlib, json, os, sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eriid   # noqa: E402
import eri3    # noqa: E402
from eri3 import OlaError  # noqa: E402

GRAPH_FORMAT = "ola-graph"
GRAPH_VERSION = 1
_SEAL_MSG = b"ola-graph-v1|"


class GraphRefusal(OlaError):
    """A construct the graph cannot represent in step one, refused
    by name — never silently approximated."""


class SealBroken(OlaError):
    """The artifact's seal does not hold. A verdict of its own,
    judged before any checker or runtime verdict exists."""


# ------------------------------------------------------------ encode
# Schema-driven: one case per statement / expression kind the
# parser produces (eri3.Parser + the module expander). Anything
# else is refused by name.

_STMT_KINDS = {"let", "grant", "shape", "atomic", "budget", "retain",
               "print", "check", "example", "return", "if", "while",
               "for", "fn", "settarget", "expr", "module"}
_EXPR_KINDS = {"num", "str", "bool", "var", "neg", "not", "lazy",
               "binop", "call", "index", "list", "record",
               "shape_make"}


class _Encoder:
    def __init__(self):
        self.nodes = []
        self.edges = []

    def _node(self, kind, **attrs):
        nid = f"n{len(self.nodes)}"
        node = {"id": nid, "kind": kind}
        node.update(attrs)
        self.nodes.append(node)
        return nid

    def _edge(self, frm, to, role):
        self.edges.append({"from": frm, "to": to, "role": role})

    # -- statements -------------------------------------------------
    def stmt(self, node):
        if not isinstance(node, tuple) or not node \
                or not isinstance(node[0], str):
            raise GraphRefusal(
                f"GRAPH REFUSED: a statement node of type "
                f"{type(node).__name__} cannot be represented in "
                f"the graph in step one")
        kind = node[0]
        if kind == "import":
            raise GraphRefusal(
                "GRAPH REFUSED: 'import' cannot be represented "
                "unexpanded — the graph encodes the expanded "
                "program; parse through eri3.parse_program_source "
                "so imports arrive as 'module' nodes")
        if kind not in _STMT_KINDS:
            raise GraphRefusal(
                f"GRAPH REFUSED: statement construct '{kind}' "
                f"cannot be represented in the graph in step one")
        if kind == "let":
            nid = self._node("let", name=node[1])
            self._edge(nid, self.expr(node[2]), "value")
        elif kind == "grant":
            nid = self._node("grant", names=list(node[1]))
        elif kind == "shape":
            nid = self._node("shape", name=node[1])
            for fname, rule, where in node[2]:
                fid = self._node("shape_field", name=fname, rule=rule)
                self._edge(nid, fid, f"field:{fname}")
                if where is not None:
                    self._edge(fid, self.expr(where), "where")
        elif kind == "atomic":
            nid = self._node("atomic")
            self._edge(nid, self.block(node[1]), "body")
        elif kind == "budget":
            nid = self._node("budget", cap=node[1])
            self._edge(nid, self.expr(node[2]), "limit")
        elif kind == "retain":
            nid = self._node("retain")
            self._edge(nid, self.expr(node[1]), "segment")
            self._edge(nid, self.expr(node[2]), "window")
        elif kind in ("print", "check", "expr"):
            nid = self._node(kind)
            self._edge(nid, self.expr(node[1]), "value")
        elif kind == "example":
            nid = self._node("example", name=node[1])
            self._edge(nid, self.block(node[2]), "body")
        elif kind == "return":
            nid = self._node("return")
            if node[1] is not None:
                self._edge(nid, self.expr(node[1]), "value")
        elif kind == "if":
            nid = self._node("if")
            self._edge(nid, self.expr(node[1]), "cond")
            self._edge(nid, self.block(node[2]), "then")
            if node[3] is not None:
                self._edge(nid, self.block(node[3]), "else")
        elif kind == "while":
            nid = self._node("while")
            self._edge(nid, self.expr(node[1]), "cond")
            self._edge(nid, self.block(node[2]), "body")
        elif kind == "for":
            nid = self._node("for", var=node[1])
            self._edge(nid, self.expr(node[2]), "iterable")
            self._edge(nid, self.block(node[3]), "body")
        elif kind == "fn":
            nid = self._node("fn", name=node[1],
                             params=list(node[2]))
            if node[3] is not None:
                self._edge(nid, self.expr(node[3]), "requires")
            if node[4] is not None:
                self._edge(nid, self.expr(node[4]), "ensures")
            self._edge(nid, self.block(node[5]), "body")
        elif kind == "settarget":
            nid = self._node("settarget")
            self._edge(nid, self.expr(node[1]), "target")
            self._edge(nid, self.expr(node[2]), "value")
        elif kind == "module":
            nid = self._node("module", alias=node[1], spec=node[2])
            self._edge(nid, self.block(node[3]), "defs")
            self._edge(nid, self.block(node[4]), "examples")
        return nid

    def block(self, stmts):
        nid = self._node("block")
        for i, s in enumerate(stmts):
            self._edge(nid, self.stmt(s), f"stmt:{i}")
        return nid

    # -- expressions ------------------------------------------------
    def expr(self, node):
        if not isinstance(node, tuple) or not node \
                or not isinstance(node[0], str):
            raise GraphRefusal(
                f"GRAPH REFUSED: an expression node of type "
                f"{type(node).__name__} cannot be represented in "
                f"the graph in step one")
        kind = node[0]
        if kind not in _EXPR_KINDS:
            raise GraphRefusal(
                f"GRAPH REFUSED: expression construct '{kind}' "
                f"cannot be represented in the graph in step one")
        if kind == "num":
            v = node[1]
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise GraphRefusal(
                    f"GRAPH REFUSED: a 'num' literal of type "
                    f"{type(v).__name__} cannot be represented "
                    f"in the graph in step one")
            if isinstance(v, int):
                return self._node("num", value=["int", str(v)])
            return self._node("num", value=["float", v.hex()])
        if kind == "str":
            return self._node("str", value=node[1])
        if kind == "bool":
            return self._node("bool", value=bool(node[1]))
        if kind == "var":
            return self._node("var", name=node[1])
        if kind in ("neg", "not", "lazy"):
            nid = self._node(kind)
            self._edge(nid, self.expr(node[1]), "operand")
            return nid
        if kind == "binop":
            nid = self._node("binop", op=node[1])
            self._edge(nid, self.expr(node[2]), "left")
            self._edge(nid, self.expr(node[3]), "right")
            return nid
        if kind == "call":
            if isinstance(node[1], tuple) and node[1][0] == "var" \
                    and node[1][1] in ("hand_run", "hand_spawn"):
                # The testified hand (SPEC §15): the graph
                # carries the program, not the hand policy
                # that bounds the verb, so it is refused by
                # name rather than encoded without it.
                raise GraphRefusal(
                    f"GRAPH REFUSED: '{node[1][1]}' (the testified "
                    "hand, SPEC §15) cannot be represented in "
                    "the graph — the graph does not carry the "
                    "hand policy that bounds it")
            if isinstance(node[1], tuple) and node[1][0] == "var" \
                    and node[1][1] in ("session_open", "session_send",
                                       "session_close"):
                # Testified sessions (SPEC §20): the graph
                # carries the program, not the hand policy
                # that bounds the session, so the verbs are
                # refused by name rather than encoded without
                # it (§15's position, extended).
                raise GraphRefusal(
                    f"GRAPH REFUSED: '{node[1][1]}' (testified "
                    "sessions, SPEC §20) cannot be represented "
                    "in the graph — the graph does not carry "
                    "the hand policy that bounds it")
            if isinstance(node[1], tuple) and node[1][0] == "var" \
                    and node[1][1] == "host_call":
                # The declared host bridge (SPEC §14): the
                # graph carries the program, not its host
                # manifest — a host call's meaning lives in a
                # declaration the graph does not hold, so it
                # is refused by name rather than encoded
                # without its declaration.
                raise GraphRefusal(
                    "GRAPH REFUSED: 'host_call' (the declared "
                    "host bridge, SPEC §14) cannot be "
                    "represented in the graph — the graph does "
                    "not carry the host manifest that declares "
                    "the function")
            nid = self._node("call")
            self._edge(nid, self.expr(node[1]), "callee")
            for i, a in enumerate(node[2]):
                self._edge(nid, self.expr(a), f"arg:{i}")
            return nid
        if kind == "index":
            nid = self._node("index")
            self._edge(nid, self.expr(node[1]), "base")
            self._edge(nid, self.expr(node[2]), "index")
            return nid
        if kind == "list":
            nid = self._node("list")
            for i, a in enumerate(node[1]):
                self._edge(nid, self.expr(a), f"item:{i}")
            return nid
        if kind in ("record", "shape_make"):
            if kind == "record":
                nid = self._node("record")
                pairs = node[1]
            else:
                nid = self._node("shape_make", name=node[1])
                pairs = node[2]
            for key, val in pairs:
                pid = self._node("pair", key=key)
                self._edge(nid, pid, f"pair:{key}")
                self._edge(pid, self.expr(val), "value")
            return nid
        raise GraphRefusal(  # pragma: no cover — guarded above
            f"GRAPH REFUSED: expression construct '{kind}'")


def program_to_graph(program):
    """Encode an expanded AST (eri3.parse_program_source output)
    as the canonical graph body — the dict the seal covers."""
    enc = _Encoder()
    root = enc.block(list(program))
    # the root block IS the program node; rename its kind so the
    # artifact's root reads as what it is
    for n in enc.nodes:
        if n["id"] == root:
            n["kind"] = "program"
    return {"format": GRAPH_FORMAT, "version": GRAPH_VERSION,
            "nodes": enc.nodes, "edges": enc.edges, "root": root}


def canonical_bytes(body):
    """The one byte string a given program's graph always yields."""
    return json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def seal_graph(body):
    """Seal a graph body under THIS installation's identity — the
    author's signature. Returns the full artifact dict."""
    digest = hashlib.sha256(canonical_bytes(body)).hexdigest()
    sk, pk = eriid.load_identity()
    sig = eriid.sign(_SEAL_MSG + digest.encode(), sk, pk)
    art = dict(body)
    art["seal"] = {"digest": digest,
                   "author": eriid.fingerprint(pk),
                   "pubkey": pk.hex(),
                   "signature": sig.hex()}
    return art


def verify_seal(art):
    """Verify an artifact's seal. Returns the author's fingerprint
    on success; raises SealBroken (naming the failure) otherwise.
    Judged before any checking or running, always."""
    if not isinstance(art, dict) or art.get("format") != GRAPH_FORMAT:
        raise SealBroken(
            "GRAPH SEAL BROKEN: this is not an ola-graph artifact")
    if art.get("version") != GRAPH_VERSION:
        raise SealBroken(
            f"GRAPH SEAL BROKEN: graph version "
            f"{art.get('version')!r} is not version {GRAPH_VERSION}")
    seal = art.get("seal")
    if not isinstance(seal, dict):
        raise SealBroken("GRAPH SEAL BROKEN: the artifact carries "
                         "no seal — authorship is unproven")
    body = {k: art.get(k) for k in ("format", "version", "nodes",
                                     "edges", "root")}
    digest = hashlib.sha256(canonical_bytes(body)).hexdigest()
    if seal.get("digest") != digest:
        raise SealBroken(
            "GRAPH SEAL BROKEN: the graph's digest does not match "
            "its contents — a node or an edge was rewritten after "
            "sealing")
    try:
        pk = bytes.fromhex(seal["pubkey"])
        sig = bytes.fromhex(seal["signature"])
    except (KeyError, TypeError, ValueError):
        raise SealBroken("GRAPH SEAL BROKEN: the seal's key or "
                         "signature is malformed")
    if seal.get("author") != eriid.fingerprint(pk):
        raise SealBroken("GRAPH SEAL BROKEN: the seal's author "
                         "name does not match its key")
    if not eriid.checkvalid(sig, _SEAL_MSG + digest.encode(), pk):
        raise SealBroken(
            "GRAPH SEAL BROKEN: the author's signature does not "
            "hold over this graph — it was not sealed by the "
            "named author, or it was rewritten after sealing")
    return seal["author"]


def text_to_graph(src, base_dir="."):
    program = eri3.parse_program_source(src, base_dir)
    return seal_graph(program_to_graph(program))


# ------------------------------------------------------------ decode
class _Decoder:
    def __init__(self, art):
        self.nodes = {n["id"]: n for n in art["nodes"]}
        self.kids = {}
        for e in art["edges"]:
            self.kids.setdefault(e["from"], []).append(e)

    def _kid(self, nid, role):
        for e in self.kids.get(nid, []):
            if e["role"] == role:
                return e["to"]
        return None

    def _kids(self, nid, prefix):
        out = []
        for e in self.kids.get(nid, []):
            if e["role"].startswith(prefix):
                out.append((int(e["role"][len(prefix):]), e["to"]))
        return [to for _, to in sorted(out)]

    def block(self, nid):
        return [self.stmt(to) for to in self._kids(nid, "stmt:")]

    def stmt(self, nid):
        n = self.nodes[nid]
        kind = n["kind"]
        def E(role):
            return self.expr(self._kid(nid, role))
        def B(role):
            return self.block(self._kid(nid, role))
        if kind == "program":
            return self.block(nid)
        if kind == "let":
            return ("let", n["name"], E("value"))
        if kind == "grant":
            return ("grant", list(n["names"]))
        if kind == "shape":
            fields = []
            for e in self.kids.get(nid, []):
                f = self.nodes[e["to"]]
                where = None
                w = self._kid(e["to"], "where")
                if w is not None:
                    where = self.expr(w)
                fields.append((f["name"], f["rule"], where))
            return ("shape", n["name"], fields)
        if kind == "atomic":
            return ("atomic", B("body"))
        if kind == "budget":
            return ("budget", n["cap"], E("limit"))
        if kind == "retain":
            return ("retain", E("segment"), E("window"))
        if kind in ("print", "check", "expr"):
            return (kind, E("value"))
        if kind == "example":
            return ("example", n["name"], B("body"))
        if kind == "return":
            v = self._kid(nid, "value")
            return ("return", self.expr(v) if v is not None else None)
        if kind == "if":
            els = self._kid(nid, "else")
            return ("if", E("cond"), B("then"),
                    self.block(els) if els is not None else None)
        if kind == "while":
            return ("while", E("cond"), B("body"))
        if kind == "for":
            return ("for", n["var"], E("iterable"), B("body"))
        if kind == "fn":
            req = self._kid(nid, "requires")
            ens = self._kid(nid, "ensures")
            return ("fn", n["name"], list(n["params"]),
                    self.expr(req) if req is not None else None,
                    self.expr(ens) if ens is not None else None,
                    B("body"))
        if kind == "settarget":
            return ("settarget", E("target"), E("value"))
        if kind == "module":
            return ("module", n["alias"], n["spec"],
                    B("defs"), B("examples"))
        raise GraphRefusal(
            f"GRAPH REFUSED: statement construct '{kind}' in the "
            f"artifact cannot be decoded in step one")

    def expr(self, nid):
        n = self.nodes[nid]
        kind = n["kind"]
        def E(role):
            return self.expr(self._kid(nid, role))
        if kind == "num":
            tag, text = n["value"]
            return ("num", int(text) if tag == "int"
                    else float.fromhex(text))
        if kind == "str":
            return ("str", n["value"])
        if kind == "bool":
            return ("bool", bool(n["value"]))
        if kind == "var":
            return ("var", n["name"])
        if kind in ("neg", "not", "lazy"):
            return (kind, E("operand"))
        if kind == "binop":
            return ("binop", n["op"], E("left"), E("right"))
        if kind == "call":
            return ("call", E("callee"),
                    [self.expr(t) for t in self._kids(nid, "arg:")])
        if kind == "index":
            return ("index", E("base"), E("index"))
        if kind == "list":
            return ("list",
                    [self.expr(t) for t in self._kids(nid, "item:")])
        if kind in ("record", "shape_make"):
            pairs = []
            for e in self.kids.get(nid, []):
                p = self.nodes[e["to"]]
                pairs.append((p["key"],
                              self.expr(self._kid(e["to"], "value"))))
            if kind == "record":
                return ("record", pairs)
            return ("shape_make", n["name"], pairs)
        raise GraphRefusal(
            f"GRAPH REFUSED: expression construct '{kind}' in "
            f"the artifact cannot be decoded in step one")


def graph_to_program(art):
    """Decode a seal-verified artifact back to the expanded AST.
    Callers verify the seal first (load_graph does)."""
    dec = _Decoder(art)
    return dec.stmt(art["root"])


def load_graph(path):
    """Read an artifact and verify its seal. Returns (artifact,
    author_fingerprint). Seal failure raises SealBroken."""
    try:
        with open(path) as f:
            art = json.load(f)
    except OSError as e:
        raise OlaError(f"cannot read {path}: {e.strerror or e}")
    except json.JSONDecodeError as e:
        raise SealBroken(f"GRAPH SEAL BROKEN: {path} is not "
                         f"readable graph JSON ({e})")
    author = verify_seal(art)
    return art, author


# ------------------------------------------------------------ render
def _eri_str(s):
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _num_text(v):
    if isinstance(v, int):
        return str(v)
    r = repr(v)
    if "e" in r or "E" in r:
        # the lexer reads digits and dots only — spell the same
        # value out in plain decimal (Decimal of the repr is the
        # shortest form, and it parses back to the same double)
        return format(Decimal(r), "f")
    return r


def render_expr(node):
    kind = node[0]
    if kind == "num":
        return _num_text(node[1])
    if kind == "str":
        return _eri_str(node[1])
    if kind == "bool":
        return "true" if node[1] else "false"
    if kind == "var":
        return node[1]
    if kind == "neg":
        return "-(" + render_expr(node[1]) + ")"
    if kind == "not":
        return "not (" + render_expr(node[1]) + ")"
    if kind == "lazy":
        return "lazy (" + render_expr(node[1]) + ")"
    if kind == "binop":
        return ("(" + render_expr(node[2]) + " " + node[1] + " "
                + render_expr(node[3]) + ")")
    if kind == "call":
        return (render_expr(node[1]) + "("
                + ", ".join(render_expr(a) for a in node[2]) + ")")
    if kind == "index":
        base, idx = node[1], node[2]
        if idx[0] == "str" and idx[1].isidentifier():
            return render_expr(base) + "." + idx[1]
        return render_expr(base) + "[" + render_expr(idx) + "]"
    if kind == "list":
        return "[" + ", ".join(render_expr(a) for a in node[1]) + "]"
    if kind == "record":
        return "{" + ", ".join(
            f"{k}: {render_expr(v)}" for k, v in node[1]) + "}"
    if kind == "shape_make":
        return node[1] + "{" + ", ".join(
            f"{k}: {render_expr(v)}" for k, v in node[2]) + "}"
    raise GraphRefusal(
        f"GRAPH REFUSED: expression construct '{kind}' cannot "
        f"be rendered in step one")


def render_stmt(node, indent=0):
    pad = "  " * indent
    kind = node[0]
    def block(stmts, ind):
        out = []
        for s in stmts:
            out.extend(render_stmt(s, ind))
        return out
    if kind == "module":
        # a module node renders as the import it came from; the
        # graph itself carries the definitions, the text form
        # re-resolves them — stated in GRAPH-REPORT.md
        return [pad + "import " + _eri_str(node[2])]
    if kind == "let":
        return [f"{pad}let {node[1]} = {render_expr(node[2])}"]
    if kind == "grant":
        return [pad + "grant " + ", ".join(node[1])]
    if kind == "shape":
        lines = [f"{pad}shape {node[1]} {{"]
        for fname, rule, where in node[2]:
            line = f"{pad}  {fname}: {rule}"
            if where is not None:
                line += " where " + render_expr(where)
            lines.append(line)
        lines.append(pad + "}")
        return lines
    if kind == "atomic":
        return ([pad + "atomic {"]
                + block(node[1], indent + 1) + [pad + "}"])
    if kind == "budget":
        return [f"{pad}budget {node[1]} {render_expr(node[2])}"]
    if kind == "retain":
        return [f"{pad}retain segment {render_expr(node[1])} "
                f"window {render_expr(node[2])}"]
    if kind == "print":
        return [pad + "print " + render_expr(node[1])]
    if kind == "check":
        return [pad + "check " + render_expr(node[1])]
    if kind == "example":
        return ([f"{pad}example {_eri_str(str(node[1]))} {{"]
                + block(node[2], indent + 1) + [pad + "}"])
    if kind == "return":
        return [pad + "return"
                + ("" if node[1] is None
                   else " " + render_expr(node[1]))]
    if kind == "if":
        lines = [f"{pad}if {render_expr(node[1])} {{"]
        lines += block(node[2], indent + 1)
        if node[3] is not None:
            lines.append(pad + "} else {")
            lines += block(node[3], indent + 1)
        lines.append(pad + "}")
        return lines
    if kind == "while":
        return ([f"{pad}while {render_expr(node[1])} {{"]
                + block(node[2], indent + 1) + [pad + "}"])
    if kind == "for":
        return ([f"{pad}for {node[1]} in {render_expr(node[2])} {{"]
                + block(node[3], indent + 1) + [pad + "}"])
    if kind == "fn":
        lines = [f"{pad}fn {node[1]}({', '.join(node[2])})"]
        if node[3] is not None:
            lines.append(f"{pad}  requires {render_expr(node[3])}")
        if node[4] is not None:
            lines.append(f"{pad}  ensures {render_expr(node[4])}")
        lines.append(pad + "{")
        lines += block(node[5], indent + 1)
        lines.append(pad + "}")
        return lines
    if kind == "settarget":
        return [f"{pad}{render_expr(node[1])} = "
                f"{render_expr(node[2])}"]
    if kind == "expr":
        return [pad + render_expr(node[1])]
    raise GraphRefusal(
        f"GRAPH REFUSED: statement construct '{kind}' cannot be "
        f"rendered in step one")


def render_program(program):
    """Render an expanded AST back to Ola text. A real, runnable
    program — canonical in spirit, not in cosmetics: comments and
    original formatting are gone, by design and in the open."""
    lines = []
    for s in program:
        lines.extend(render_stmt(s))
    return "\n".join(lines) + "\n"


def graph_to_text(art):
    return render_program(graph_to_program(art))


# ------------------------------------------------------------ run / check
def run_program(program, mode="run", base_dir="."):
    """Execute an already-parsed (or graph-decoded) program with
    eri3.run_source's exact runtime setup, minus the parsing —
    so a graph run seals the identical receipt chain a text run
    of the same program seals."""
    eri3.RUNTIME.update({
        "mode": mode, "grants": set(), "checks": 0, "examples": 0,
        "ledger": [], "receipts": [], "chain": "GENESIS",
        "chain_len": 0, "retention": None, "seg": None,
        "serving": False, "budgets": {},
        "spent": {"money": 0, "net": 0, "files": 0, "tensor": 0,
                  "serve": 0},
        "atomic_stack": [], "shapes": {}, "alerts": 0,
        "dom": {}, "dom_handlers": {}, "channels": {}, "chan_seq": 0,
        "base_dir": base_dir,
        "digest": eri3._default_digest_version(),
        "replay": None, "depth": 0})
    eri3.receipt("run", "program started")
    try:
        eri3.exec_block(program, eri3.Env())
    except OlaError:
        raise
    except Exception as e:
        raise eri3._host_fault(e)
    eri3.receipt("run", "program finished clean")
    if mode == "check":
        print(f"✓ {eri3.RUNTIME['checks']} checks passed "
              f"across {eri3.RUNTIME['examples']} examples")
    return eri3.RUNTIME["receipts"]


def check_program(program, as_json=False):
    """The checker, judging the graph form: eri4's static audits
    over the decoded AST, then definitions + examples only —
    the same two phases, the same words, as `eri4.py check` on
    the text. Returns a process-style exit code."""
    import eri4
    try:
        scan, faults = eri4.static_check(program)
    except RecursionError:
        msg = str(eri3._host_fault(RecursionError()))
        if as_json:
            print(json.dumps({"ok": False, "faults": [
                {"kind": "syntax", "message": msg}]}, indent=1))
        else:
            print(f"✗ {msg}")
        return 1
    # The solver proof pass (eri4.cmd_check's, SPEC §10.1): the
    # graph checker must judge in the text checker's own words —
    # omitting these lines was the prove_graph section (d) defect
    # (BUILDABLE item 1b: the TOOL was wrong, not the corpus; the
    # text checker is normative for check output).
    proofs = eri4.vow_proofs(program)
    if faults:
        if as_json:
            out = {"ok": False, "faults": [
                {"kind": k, "message": m} for k, m in faults]}
            if proofs:
                out["proofs"] = proofs
            print(json.dumps(out, indent=1))
        else:
            for _, m in faults:
                print(f"✗ {m}")
            for p in proofs:
                print(eri4._proof_line(p))
            print(f"CHECK FAILED — {len(faults)} fault(s) found "
                  f"before anything ran. The program was not "
                  f"executed.")
        return 1
    caps = sorted({cap for _, cap in scan.power_calls})
    eri3.RUNTIME.update({"mode": "check", "grants": set(),
                         "checks": 0, "examples": 0, "ledger": [],
                         "receipts": [], "chain": "GENESIS",
                         "depth": 0})
    env = eri3.Env()
    deferred_lets, deferred_examples = [], []
    try:
        deferred_lets, deferred_examples = \
            eri4.exec_check_definitions(program, env)
    except Exception as e:
        e = e if isinstance(e, OlaError) else eri3._host_fault(e)
        kind = ("module" if str(e).startswith("MODULE REFUSED")
                else "example")
        if as_json:
            print(json.dumps({"ok": False, "faults": [
                {"kind": kind, "message": str(e)}]}, indent=1))
        else:
            print(f"✗ an example caught it first: {e}")
            print("CHECK FAILED — caught before the program ever "
                  "ran for real.")
        return 1
    if as_json:
        out = {"ok": True, "powers": caps,
               "checks_passed": eri3.RUNTIME["checks"],
               "examples": eri3.RUNTIME["examples"]}
        if proofs:
            out["proofs"] = proofs
        if deferred_lets or deferred_examples:
            out["deferred"] = {
                "lets": deferred_lets,
                "examples": deferred_examples,
                "reason": "depends on the main flow, which check "
                          "mode skips; judged by the runtime (G9)"}
        if scan.budget_proofs:
            out["budget_proofs"] = [
                {"cap": c, "limit": l, "counted_max": m}
                for c, l, m in scan.budget_proofs]
        print(json.dumps(out, indent=1))
        return 0
    print("✓ grants cover every power used"
          + (f" ({', '.join(caps)})" if caps else " (no powers used)"))
    for cap, limit, mx in scan.budget_proofs:
        print(f"✓ budget {cap} {eri3.fmt(limit)}: the checker "
              f"counted at most {eri3.fmt(mx)} — the program "
              f"cannot exceed it")
    for p in proofs:
        print(eri4._proof_line(p))
    print("✓ every name resolves, every call matches its function")
    print("✓ all vows mention only their own parameters")
    print(f"✓ examples: {eri3.RUNTIME['checks']} checks passed "
          f"across {eri3.RUNTIME['examples']} example(s)")
    note = eri4._deferred_note(deferred_lets, deferred_examples)
    if note:
        print(note)
    print("CHECK PASSED")
    return 0


# ------------------------------------------------------------ cli
def _write_receipts(path, receipt_list):
    out = path + ".receipts.json"
    eri3._dump_receipts(out, receipt_list)
    n = eri3.RUNTIME["chain_len"] if eri3.RUNTIME.get("seg") \
        is not None else len(receipt_list)
    print(f"⛓ {n} receipts written to {out} — "
          f"chain head {eri3.RUNTIME['chain'][:16]}…")
    _, pk = eriid.load_identity()
    print(f"✍ testimony signed by {eriid.fingerprint(pk)}")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        print(__doc__)
        return 1
    cmd, path = args[0], args[1]
    rest = args[2:]
    try:
        if cmd == "to-graph":
            with open(path) as f:
                src = f.read()
            gkind = eri3.erigen.detect(src)
            if gkind:
                print(f"ola: {eri3.erigen.wrong_tool_message(gkind, path)}",
                      file=sys.stderr)
                return 1
            art = text_to_graph(
                src, os.path.dirname(os.path.abspath(path)))
            out = (rest[rest.index("-o") + 1] if "-o" in rest
                   else path + ".erigraph.json")
            with open(out, "w") as f:
                json.dump(art, f, indent=1)
            print(f"graph -> {out} "
                  f"({len(art['nodes'])} nodes, "
                  f"{len(art['edges'])} edges)")
            print(f"sealed by {art['seal']['author']} — "
                  f"digest {art['seal']['digest'][:16]}…")
            return 0
        if cmd == "verify":
            _, author = load_graph(path)
            print(f"GRAPH SEAL HOLDS — sealed by {author}; the "
                  f"graph is the program its author sealed")
            return 0
        if cmd == "check":
            art, author = load_graph(path)
            print(f"(graph seal holds — sealed by {author})",
                  file=sys.stderr)
            return check_program(graph_to_program(art),
                                 as_json="--json" in rest)
        if cmd == "run":
            art, author = load_graph(path)
            want = "--receipts" in rest
            if want:
                eri3.RUNTIME["receipts_file"] = \
                    path + ".receipts.json"
            try:
                receipts = run_program(
                    graph_to_program(art), "run",
                    os.path.dirname(os.path.abspath(path)))
            except OlaError as e:
                print(f"ola: {e}", file=sys.stderr)
                if want:
                    _write_receipts(path, eri3.RUNTIME["receipts"])
                return 1
            if want:
                _write_receipts(path, receipts)
            return 0
        if cmd == "render":
            art, _ = load_graph(path)
            text = graph_to_text(art)
            if "-o" in rest:
                out = rest[rest.index("-o") + 1]
                with open(out, "w") as f:
                    f.write(text)
                print(f"rendered -> {out}")
            else:
                sys.stdout.write(text)
            return 0
    except SealBroken as e:
        print(f"ola: {e}", file=sys.stderr)
        return 1
    except GraphRefusal as e:
        print(f"ola: {e}", file=sys.stderr)
        return 1
    except OlaError as e:
        print(f"ola: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"ola: cannot read {path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
