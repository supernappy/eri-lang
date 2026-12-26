#!/usr/bin/env python3
"""erifront — Eri's frontend stone (v1.21): a compiled Eri
program living inside a web page.

A frontend program is an ordinary Ola program that uses the
dom_* verbs under `grant dom` (see eri3.py's frontend block
and FRONTEND-REPORT.md):

    grant dom
    dom_declare("#miles", "input")     the program's markup
    dom_on("#go", "click", on_go)      event bindings
    fn on_go(event) { ... }            handlers, vows and all

`erifront.py build <app.ola> [-o out.html]` produces ONE
self-contained HTML file:

  * the markup is generated from the program's own
    dom_declare() calls, in declaration order — inputs and
    buttons are placed inside the declared form when there
    is one (a submit button belongs to its form), outputs,
    text and divs stand outside it;
  * the script is the program compiled by eric.py, assembled
    the way eriui.py assembles a page: the browser carries
    its own SHA-256 (eriui.SHA_PRELUDE) because the receipt
    chain must hash identically anywhere, a process.argv
    stub, and an fs whose every call refuses out loud;
  * the DOM bridge (eric.py's DOM_RUNTIME) binds each
    declared element to its real node, wires the real
    events, and enforces the program's vows live: a faulting
    handler is refused, the page stands, and the refusal is
    written into #dom-error when the program declares one.

The checker runs first and a faulted program builds no page
— a binding to an undeclared element never reaches a browser.

Commands:
  erifront.py build <app.ola> [-o out.html]
"""
import sys, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eri3, eri4, eric, eriui
from eri3 import OlaError

PAGE_CSS = """
body { font-family: system-ui, sans-serif; max-width: 560px;
       margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; }
label { display: block; margin: 0.8rem 0 0.3rem; font-weight: 600; }
input { padding: 0.45rem 0.6rem; border: 1px solid #888;
        border-radius: 6px; font-size: 1rem; width: 12rem; }
button { padding: 0.45rem 1rem; border: 1px solid #888;
         border-radius: 6px; background: #f4f4f4; cursor: pointer;
         font-size: 1rem; margin-left: 0.5rem; }
button:hover { background: #e8e8e8; }
output { display: block; margin-top: 1rem; font-size: 1.05rem; }
#result.ok { color: #146c2e; font-weight: 700; }
#dom-error { color: #b00020; min-height: 1.2em; margin-top: 1rem;
             font-weight: 600; }
"""

def _declared_elements(program):
    """The program's markup: its literal dom_declare calls,
    in order. The checker has already judged them."""
    out = []
    def walk(node):
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 3 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] == "dom_declare" \
                    and len(node[2]) == 2 \
                    and node[2][0][0] == "str" \
                    and node[2][1][0] == "str":
                out.append((node[2][0][1], node[2][1][1]))
            for x in node:
                walk(x)
        elif isinstance(node, list):
            for x in node:
                walk(x)
    walk(program)
    return out

def _markup(elements, title):
    forms = [s for s, k in elements if k == "form"]
    form_id = forms[0][1:] if forms else None
    inner, outer = [], []
    for sel, kind in elements:
        eid = sel[1:]
        if kind == "form":
            continue
        if kind == "input":
            inner.append(
                f'<label for="{eid}">{eid}</label>'
                f'<input id="{eid}" type="text" '
                f'inputmode="numeric">')
        elif kind == "button":
            btype = "submit" if form_id else "button"
            inner.append(
                f'<button id="{eid}" type="{btype}">'
                f'{eid.replace("-", " ").replace("_", " ").capitalize()}'
                f'</button>')
        elif kind == "output":
            outer.append(f'<output id="{eid}"></output>')
        elif kind == "text":
            outer.append(f'<p id="{eid}"></p>')
        else:
            outer.append(f'<div id="{eid}"></div>')
    parts = [f"<h1>{title}</h1>"]
    if form_id:
        parts.append(f'<form id="{form_id}">')
        parts += inner
        parts.append("</form>")
    else:
        parts += inner
    parts += outer
    return "\n".join(parts)

def build_js(program):
    """Browser script: eriui's SHA prelude + the compiled
    runtime (crypto/fs swapped for the page's own) + the DOM
    bridge + the program body, assembled like eriui.build_js."""
    gen = eric.Gen(program)
    runtime = eric.RUNTIME
    if gen.sync:
        start = runtime.index("async function __fetchText")
        end = runtime.index("\n}\n", start) + 3
        runtime = runtime[:start] + runtime[end:]
    if gen.lazy_mode:
        runtime = runtime + eric.LAZY_RUNTIME
    if gen.tensor_mode:
        runtime = runtime + eric.TENSOR_RUNTIME
    if gen.dom_mode:
        runtime = runtime + eric.DOM_RUNTIME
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
    lines = [eriui.SHA_PRELUDE + runtime,
             "try {" if gen.sync else "(async () => {",
             '  __receipt("run", "program started");']
    if decl:
        lines.append(f"  {decl}")
    lines += body
    lines.append('  __receipt("run", "program finished clean");')
    if gen.sync:
        lines.append('} catch (e) { '
                     'document.querySelector("#dom-error") '
                     '&& (document.querySelector("#dom-error")'
                     '.textContent = "ola: " + e.message); '
                     'console.error(e); }')
    else:
        lines.append('})().catch(e => { console.error(e); });')
    return "\n".join(lines) + "\n"

def cmd_build(path, out_path):
    try:
        program = eri3.load_program(path)
    except OlaError as e:
        print(f"erifront: {e}", file=sys.stderr)
        return 1
    scan, faults = eri4.static_check(program)
    if faults:
        for _, m in faults:
            print(f"✗ {m}", file=sys.stderr)
        print("BUILD REFUSED — the checker found fault(s); "
              "no page was written.", file=sys.stderr)
        return 1
    elements = _declared_elements(program)
    if not elements:
        print("erifront: not a frontend program — it declares "
              "no elements with dom_declare()", file=sys.stderr)
        return 1
    js = build_js(program)
    title = os.path.splitext(os.path.basename(path))[0]
    title = title.replace("_", " ").replace("-", " ").title()
    html = ("<!DOCTYPE html>\n<html>\n<head>\n"
            "<meta charset=\"utf-8\">\n"
            f"<title>{title}</title>\n<style>{PAGE_CSS}</style>\n"
            "</head>\n<body>\n"
            + _markup(elements, title)
            + "\n<script>\n" + js
            + "</script>\n</body>\n</html>\n")
    out_path = out_path or (os.path.splitext(path)[0] + ".html")
    with open(out_path, "w") as f:
        f.write(html)
    print(f"built {path} → {out_path} (one self-contained "
          f"page, no external assets)")
    return 0

def main():
    args = sys.argv[1:]
    if args and args[0] == "build":
        rest = args[1:]
        out_path = None
        if "-o" in rest:
            i = rest.index("-o")
            out_path = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        if not rest:
            print("usage: erifront.py build <app.ola> "
                  "[-o out.html]")
            return 1
        return cmd_build(rest[0], out_path)
    print(__doc__)
    return 1

if __name__ == "__main__":
    sys.exit(main())
