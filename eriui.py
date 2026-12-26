#!/usr/bin/env python3
"""eriui — Eri's UI stone (v1.9): screens declared as data.

A UI program is an ordinary Ola program with a contract:

    shape Board { ... }            the state is a shaped record
    fn start()                     returns the first state
    fn view(state)                 returns the screen, as data
    fn on_<event>(state, event)    a handler: returns the new state,
                                   or falls off its end (returns
                                   nothing) to REFUSE the event

Elements are records: {kind: "heading", text: ...},
{kind: "text", text: ...}, {kind: "button", label: ..., event:
"accept", arg: ...}, {kind: "input", field: ..., event: ...,
value: ...}, {kind: "image", src: ...}, {kind: "spacer"}, and the
layouts {kind: "column", children: [...]}, {kind: "row", children:
[...]} and {kind: "list", items: [...]}.

What "better" means here, and all it means in v1:
  * The screen is checkable data. The checker (eri4) audits the
    wiring statically: a button naming an event with no handler is
    a "ui" fault before the program runs. (Event names computed at
    runtime cannot be audited; the runtime still refuses them,
    out loud.)
  * Impossible states are unrepresentable: the state is born from
    its shape, mutations re-validate, and EVERY handler result is
    re-validated against the shape before it becomes the state.
  * Refusals are visible, never silent: a declined event, a missing
    handler, and a handler whose result breaks the shape all leave
    the state standing and say so.
Styling is minimal-but-clean by design in v1; nobody claims visual
superiority over anything.

Commands:
  eriui.py build <app.ola> [-o out.html]   one self-contained HTML
                                           file (inline JS, no
                                           external assets) that
                                           runs standalone
  eriui.py headless <app.ola> <events.json>
                                           step events through the
                                           interpreter's state
                                           machine; prints one JSON
                                           line per step:
                                           {"state": ..., "refused": bool}

The compiled page and the headless machine are the same machine:
the page's JS driver mirrors dispatch() below rule for rule, and
proofs/prove_ui.py drives both with the same event script and
compares the state sequences.
"""
import sys, os, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eri3, eri4, eric
from eri3 import OlaError

ELEMENT_KINDS = {"heading", "text", "button", "input", "image",
                 "spacer", "column", "row", "list"}

# ------------------------------------------------- interpreter machine
class UIApp:
    """The UI state machine, run on the interpreter. The compiled
    page's JS driver (DRIVER_JS below) mirrors this rule for rule."""

    def __init__(self, path):
        self.program = eri3.load_program(path)
        scan, faults = eri4.static_check(self.program)
        if faults:
            raise OlaError("the checker refuses this UI program:\n"
                           + "\n".join(f"  ✗ {m}" for _, m in faults))
        self.scan = scan
        eri3.RUNTIME.update(
            {"mode": "run", "grants": set(), "checks": 0,
             "examples": 0, "ledger": [], "receipts": [],
             "chain": "GENESIS", "budgets": {},
             "spent": {"money": 0, "net": 0, "files": 0},
             "atomic_stack": [], "shapes": {}, "replay": None})
        self.env = eri3.Env()
        eri3.receipt("run", "program started")
        for s in self.program:
            eri3.exec_stmt(s, self.env)
        eri3.receipt("run", "program finished clean")
        if not (self.env.has("start") and self.env.has("view")):
            raise OlaError("not a UI program: it must define "
                           "start() and view(state)")
        self.state = eri3.call_function(self.env.get("start"), [])
        if not isinstance(self.state, eri3.ShapedRecord):
            raise OlaError("start() must return a record born from "
                           "a shape — the state is a shaped record "
                           "or it is not a UI state")
        self.shape_name = self.state.__shape__
        self.render()  # the first screen must build, like the page's

    def render(self):
        tree = eri3.call_function(self.env.get("view"), [self.state])
        _validate_element(tree)
        return tree

    def dispatch(self, name, arg=None, value=None):
        """One event through the machine. Returns (accepted, why):
        accepted events replace the state with the handler's
        validated result; refused ones leave it standing, with the
        reason in `why`."""
        handler_name = "on_" + name
        if not self.env.has(handler_name):
            return False, (f"no handler {handler_name}() is defined "
                           f"for event '{name}'")
        event = {"name": name, "arg": arg, "value": value}
        try:
            nxt = eri3.call_function(self.env.get(handler_name),
                                     [self.state, event])
        except OlaError as e:
            return False, str(e)
        if nxt is None:
            return False, (f"handler {handler_name}() declined the "
                           f"'{name}' event — the state was left "
                           f"unchanged")
        try:
            eri3._check_shape(self.shape_name, nxt, self.env)
        except OlaError as e:
            return False, str(e)
        self.state = nxt
        self.render()
        return True, ""

def _validate_element(node):
    if isinstance(node, list):
        for x in node:
            _validate_element(x)
        return
    if not isinstance(node, dict) or "kind" not in node:
        raise OlaError(f"view() produced an element with no kind: "
                       f"{eri3.fmt(node)}")
    kind = node["kind"]
    if kind not in ELEMENT_KINDS:
        raise OlaError(f"view() produced an element of unknown "
                       f"kind '{kind}' — the kinds are: "
                       f"{', '.join(sorted(ELEMENT_KINDS))}")
    for key in ("children", "items"):
        if key in node:
            _validate_element(node[key])

def _canon(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, list):
        return [_canon(x) for x in v]
    if isinstance(v, dict):
        return {k: _canon(x) for k, x in v.items()}
    return v

def cmd_headless(path, events_path):
    with open(events_path) as f:
        events = json.load(f)
    try:
        app = UIApp(path)
    except OlaError as e:
        print(f"eriui: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"state": _canon(app.state), "refused": False}))
    for ev in events:
        ok, _why = app.dispatch(ev["event"], ev.get("arg"),
                                 ev.get("value"))
        print(json.dumps({"state": _canon(app.state),
                          "refused": not ok}))
    print(f"chain: {eri3.RUNTIME['chain']}", file=sys.stderr)
    return 0

# ------------------------------------------------- browser build
# The compiled runtime asks Node for crypto and fs. A browser has
# neither, so the page carries its own: a SHA-256 written from the
# spec (the receipt chain must hash identically in a browser as in
# Node — proofs/prove_ui.py holds the page's chain against the
# interpreter's), a process.argv stub (check mode is a CLI idea),
# and an fs whose every call refuses out loud.
SHA_PRELUDE = r'''
const process = { argv: [] };
function __sha256Hex(bytes) {
  const K = [0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
    0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98,
    0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
    0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6,
    0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3,
    0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138,
    0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e,
    0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
    0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
    0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814,
    0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372,
      h3 = 0xa54ff53a, h4 = 0x510e527f, h5 = 0x9b05688c,
      h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const bitLenLo = (bytes.length << 3) >>> 0;
  const bitLenHi = Math.floor(bytes.length / 0x20000000) >>> 0;
  const withOne = bytes.length + 1;
  const padZeros = (56 - (withOne % 64) + 64) % 64;
  const total = withOne + padZeros + 8;
  const msg = new Uint8Array(total);
  msg.set(bytes);
  msg[bytes.length] = 0x80;
  const dv = new DataView(msg.buffer);
  dv.setUint32(total - 4, bitLenLo);
  dv.setUint32(total - 8, bitLenHi);
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));
  for (let off = 0; off < total; off += 64) {
    for (let t = 0; t < 16; t++) w[t] = dv.getUint32(off + t * 4);
    for (let t = 16; t < 64; t++) {
      const s0 = rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18)
               ^ (w[t - 15] >>> 3);
      const s1 = rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19)
               ^ (w[t - 2] >>> 10);
      w[t] = (w[t - 16] + s0 + w[t - 7] + s1) | 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let t = 0; t < 64; t++) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + K[t] + w[t]) | 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) | 0;
      h = g; g = f; f = e; e = (d + temp1) | 0;
      d = c; c = b; b = a; a = (temp1 + temp2) | 0;
    }
    h0 = (h0 + a) | 0; h1 = (h1 + b) | 0; h2 = (h2 + c) | 0;
    h3 = (h3 + d) | 0; h4 = (h4 + e) | 0; h5 = (h5 + f) | 0;
    h6 = (h6 + g) | 0; h7 = (h7 + h) | 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map(x => (x >>> 0).toString(16).padStart(8, "0")).join("");
}
const __eriCrypto = {
  createHash(alg) {
    const chunks = [];
    const api = {
      update(data) {
        chunks.push(new TextEncoder().encode(String(data)));
        return api;
      },
      digest(enc) {
        let len = 0;
        for (const c of chunks) len += c.length;
        const all = new Uint8Array(len);
        let o = 0;
        for (const c of chunks) { all.set(c, o); o += c.length; }
        return __sha256Hex(all);
      }
    };
    return api;
  }
};
const __eriFs = {
  readFileSync() {
    throw new Error("files are not available in a browser build");
  },
  writeFileSync() {
    throw new Error("files are not available in a browser build");
  }
};
'''

DRIVER_JS = r'''
  const __handlers = { __HANDLERS__ };
  let __state = start();
  const __shapeName = __SHAPED.get(__state);
  const __root = document.createElement("div");
  document.body.appendChild(__root);
  const __log = document.createElement("div");
  __log.setAttribute("id", "eriui-log");
  document.body.appendChild(__log);
  function __refuse(msg) {
    __log.textContent = "REFUSED: " + msg;
    if (typeof console !== "undefined")
      console.error("eriui: REFUSED: " + msg);
  }
  function __text(v) {
    return (v === null || v === undefined) ? "" : v;
  }
  function __el(node) {
    if (Array.isArray(node)) {
      const wrap = document.createElement("div");
      for (const child of node) wrap.appendChild(__el(child));
      return wrap;
    }
    const kind = node && node.kind;
    let el;
    switch (kind) {
      case "heading":
        el = document.createElement("h2");
        el.textContent = __text(node.text);
        return el;
      case "text":
        el = document.createElement("p");
        el.textContent = __text(node.text);
        return el;
      case "button":
        el = document.createElement("button");
        el.textContent = __text(node.label);
        el.addEventListener("click", () => {
          __dispatch(node.event, node.arg, undefined);
        });
        return el;
      case "input":
        el = document.createElement("input");
        el.value = __text(node.value);
        if (node.field) el.setAttribute("data-field", node.field);
        el.addEventListener("change", () => {
          __dispatch(node.event, node.arg, el.value);
        });
        return el;
      case "image":
        el = document.createElement("img");
        el.setAttribute("src", __text(node.src));
        return el;
      case "spacer":
        el = document.createElement("div");
        el.setAttribute("style", "height:12px");
        return el;
      case "column":
        el = document.createElement("div");
        for (const c of node.children || [])
          el.appendChild(__el(c));
        return el;
      case "row":
        el = document.createElement("div");
        el.setAttribute("style",
          "display:flex;gap:8px;align-items:center");
        for (const c of node.children || [])
          el.appendChild(__el(c));
        return el;
      case "list":
        el = document.createElement("div");
        for (const c of node.items || [])
          el.appendChild(__el(c));
        return el;
      default:
        el = document.createElement("div");
        el.textContent = "unknown element kind: " + String(kind);
        return el;
    }
  }
  function __render() {
    __root.innerHTML = "";
    __root.appendChild(__el(view(__state)));
  }
  async function __dispatch(name, arg, value) {
    const fn = __handlers["on_" + name];
    if (!fn) {
      __refuse("no handler on_" + name + "() is defined for event '"
               + name + "'");
      return false;
    }
    let next;
    try {
      next = await fn(__state, {
        name: name,
        arg: (arg === undefined ? null : arg),
        value: (value === undefined ? null : value)
      });
    } catch (e) {
      __refuse(e.message);
      return false;
    }
    if (next === null || next === undefined) {
      __refuse("handler on_" + name + "() declined the '" + name
               + "' event — the state was left unchanged");
      return false;
    }
    try {
      __checkShape(__shapeName, next);
    } catch (e) {
      __refuse(e.message);
      return false;
    }
    __state = next;
    __log.textContent = "";
    __render();
    return true;
  }
  globalThis.__eriui = {
    dispatch: __dispatch,
    state: () => __state,
    shape: () => __shapeName,
    receipts: () => __receipts
  };
  __render();
'''

PAGE_CSS = """
body { font-family: system-ui, sans-serif; max-width: 640px;
       margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; }
button { padding: 0.35rem 0.9rem; border: 1px solid #888;
         border-radius: 6px; background: #f4f4f4; cursor: pointer; }
button:hover { background: #e8e8e8; }
input { padding: 0.35rem 0.5rem; border: 1px solid #888;
        border-radius: 6px; }
#eriui-log { color: #b00020; min-height: 1.2em; margin-top: 1rem; }
"""

def build_js(program):
    """Assemble the page's script: browser runtime + the compiled
    program + the UI driver, in one scope — mirroring eric.compile's
    assembly (same opener/closer, same receipt lines) with the
    driver where the CLI footer would be."""
    gen = eric.Gen(program)
    handlers = sorted(n for n in gen.user_fns
                      if n.startswith("on_"))
    runtime = eric.RUNTIME
    if gen.sync:
        start = runtime.index("async function __fetchText")
        end = runtime.index("\n}\n", start) + 3
        runtime = runtime[:start] + runtime[end:]
    runtime = runtime.replace(
        'const crypto = require("crypto");',
        'const crypto = __eriCrypto;').replace(
        'const fs = require("fs");',
        'const fs = __eriFs;')
    scope = gen._push_scope()
    body = []
    for s in program:
        body += gen.stmt(s, 1, None)
    gen._pop_scope()
    decl = gen._temp_decl(scope)
    driver = DRIVER_JS.replace(
        "__HANDLERS__",
        ", ".join(f"{json.dumps(n)}: {n}" for n in handlers))
    lines = [SHA_PRELUDE + runtime,
             "try {" if gen.sync else "(async () => {",
             '  __receipt("run", "program started");']
    if decl:
        lines.append(f"  {decl}")
    lines += body
    lines.append('  __receipt("run", "program finished clean");')
    lines.append(driver)
    if gen.sync:
        lines.append('} catch (e) { document.body.textContent = '
                     '"ola: " + e.message; }')
    else:
        lines.append('})().catch(e => { document.body.textContent '
                     '= "ola: " + e.message; });')
    return "\n".join(lines) + "\n"

def cmd_build(path, out_path):
    try:
        program = eri3.load_program(path)
    except OlaError as e:
        print(f"eriui: {e}", file=sys.stderr)
        return 1
    scan, faults = eri4.static_check(program)
    if faults:
        for _, m in faults:
            print(f"✗ {m}", file=sys.stderr)
        print("BUILD REFUSED — the checker found fault(s); no page "
              "was written.", file=sys.stderr)
        return 1
    if "start" not in scan.fns or "view" not in scan.fns:
        print("eriui: not a UI program — it must define start() "
              "and view(state)", file=sys.stderr)
        return 1
    js = build_js(program)
    title = os.path.splitext(os.path.basename(path))[0]
    html = ("<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n"
            f"<title>{title}</title>\n<style>{PAGE_CSS}</style>\n"
            "</head>\n<body>\n<script>\n" + js
            + "</script>\n</body>\n</html>\n")
    out_path = out_path or (os.path.splitext(path)[0] + ".html")
    with open(out_path, "w") as f:
        f.write(html)
    print(f"built {path} → {out_path} (one self-contained page, "
          f"no external assets)")
    return 0

def main():
    args = sys.argv[1:]
    if args and args[0] == "headless":
        if len(args) < 3:
            print("usage: eriui.py headless <app.ola> <events.json>")
            return 1
        return cmd_headless(args[1], args[2])
    if args and args[0] == "build":
        rest = args[1:]
        out_path = None
        if "-o" in rest:
            i = rest.index("-o")
            out_path = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        if not rest:
            print("usage: eriui.py build <app.ola> [-o out.html]")
            return 1
        return cmd_build(rest[0], out_path)
    print(__doc__)
    return 1

if __name__ == "__main__":
    sys.exit(main())
