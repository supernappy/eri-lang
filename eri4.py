#!/usr/bin/env python3
"""Eri v0.4 — adds the Checker on top of the v0.3 interpreter core.

`eri4.py check <file.ola>` performs, WITHOUT running the program:
  1. Grant audit   — every gated power used (pay / read_file / fetch)
                     must be covered by a `grant` at the top level.
  2. Name audit    — every name referenced must be defined somewhere
                     (with a "did you mean" suggestion for near-misses).
  3. Arity audit   — calls to the program's own functions must pass the
                     right number of arguments.
  4. Vow audit     — requires/ensures may only mention the function's
                     own parameters (plus `result` in ensures).
Then it executes ONLY the definitions and the examples (never the main
program — checking a program must never move real money), so a broken
vow inside an example is caught before the program ever runs for real.

Normal runs and receipt verification delegate to the v0.3 core (eri3).
"""
import sys, os, difflib, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eri3
from eri3 import OlaError, tokenize, Parser, unparse

GATED = {"pay": ("money",), "read_file": ("files",),
         "write_file": ("files",), "fetch": ("net",),
         "tsave": ("files",), "tload": ("files",),
         "probe": ("net",), "http_fetch": ("net",),
         "ws_exchange": ("net",),
         "ws_connect": ("net",), "ws_send": ("net",),
         "ws_receive": ("net",), "ws_close": ("net",),
         "stat_file": ("files",), "list_dir": ("files",),
         "alert": ("alert",),
         "strata_put": ("strata",), "strata_append": ("strata",),
         "strata_get": ("strata",), "strata_read": ("strata",),
         "strata_verify": ("strata",), "strata_ask": ("strata",),
         "strata_anchor_export": ("strata",),
         "strata_anchor_check": ("strata",),
         "strata_anchor_pubkey": ("strata",),
         "strata_seal_query": ("strata",),
         "strata_ask_sql": ("strata",), "strata_seal_sql": ("strata",),
         "strata_build_view": ("strata",),
         "strata_read_view": ("strata",),
         "serve": ("serve",),
         "host_call": ("host",),
         "hand_run": ("hand",), "hand_spawn": ("hand",),
         "session_open": ("hand",), "session_send": ("hand",),
         "session_close": ("hand",),
         "bridge_run": ("bridge",),
         "dom_declare": ("dom",), "dom_on": ("dom",),
         "dom_fire": ("dom",), "dom_text": ("dom",),
         "dom_set_text": ("dom",), "dom_value": ("dom",),
         "dom_set_value": ("dom",), "dom_show": ("dom",),
         "dom_hide": ("dom",), "dom_add_class": ("dom",),
         "dom_remove_class": ("dom",), "dom_has_class": ("dom",),
         "sign": ("identity",), "claim": ("identity",),
         "endorse": ("identity",), "dispute": ("identity",),
         "transfer": ("money", "identity"),
         "issue": ("issue", "identity"), "sync": ("net",),
         "deal_offer": ("money", "identity"),
         "deal_accept": ("money", "identity"),
         "deal_deliver": ("money", "identity"),
         "deal_release": ("money", "identity"),
         "deal_refund": ("money", "identity"),
         "deal_expire": ("money", "identity"),
         "deal_dispute": ("money", "identity"),
         "deal_resolve": ("money", "identity"),
         "deal_deliver_template": ("money", "identity", "files"),
         "succession_grant": ("identity",),
         "succession_claim": ("identity",),
         "succession_revoke": ("identity",),
         "succession_contest": ("identity",),
         "succession_withdraw": ("identity",),
         "succession_reaffirm": ("identity",),
         "succession_recover": ("identity",),
         "identity_revoke": ("identity",),
         "scatter": ("files",),
         "assemble": ("files", "identity"),
         "list_service": ("identity",),
         "unlist": ("identity",),
         "halt": ("identity",)}

# Resident handlers (v1.6): a program that stays awake declares
# functions named on_<event>. The event set is small and real —
# anything else named on_* is a handler for a world that does
# not exist, and the checker says so before the resident wakes.
RESIDENT_EVENTS = {"on_deal_offer": ("deal_offer", "deal"),
                   "on_claim": ("claim", "claim"),
                   "on_trust_change": ("trust_change", "change"),
                   "on_payment": ("payment", "payment")}
BUILTIN_NAMES = set(eri3.BUILTINS)

# ---------------------------------------------------------------- walker
def _scan_deadline(scan, args):
    """The clock's static word (v1.7), extended by the exit's
    (SPEC §21.2): a deal_offer deadline written as a literal
    can be judged before anything runs — wrong type, not a
    whole epoch second, already past — and so can the sixth
    argument, the resolve rule: a literal rule that parses
    as neither 'mutual' nor 'arbiter:<pubkey-hex>' is a
    static fault, as is a seventh argument the verb does not
    take. Computed values (now() + 3600, a variable) are the
    runtime's to judge."""
    if len(args) > 6:
        scan.static_faults.append(("deadline",
            f"deal_offer() takes at most 6 arguments (key, "
            f"amount, terms, expect, deadline, resolve), got "
            f"{len(args)} — the deadline is the fifth and "
            f"the resolve rule the sixth"))
        return
    if len(args) == 6:
        lit = args[5]
        if lit[0] == "str":
            v = lit[1]
            ok = v == "mutual"
            if not ok and v.startswith("arbiter:"):
                key = v[len("arbiter:"):]
                try:
                    ok = len(bytes.fromhex(key)) == 32
                except ValueError:
                    ok = False
            if not ok:
                scan.static_faults.append(("deadline",
                    f"deal_offer()'s resolve rule (the sixth "
                    f"argument, after the deadline) must read "
                    f"'mutual' or 'arbiter:<pubkey-hex>', got "
                    f"{v!r} — a rule nobody can derive is no "
                    f"rule; a 'fact:' rule is named in the "
                    f"design and not built"))
        elif lit[0] in ("num", "bool"):
            scan.static_faults.append(("deadline",
                "deal_offer()'s resolve rule (the sixth "
                "argument, after the deadline) must be text — "
                "'mutual' or 'arbiter:<pubkey-hex>' — not a "
                "number or true/false"))
    if len(args) < 5:
        return
    lit = args[4]
    if lit[0] == "str":
        if lit[1] != "":
            scan.static_faults.append(("deadline",
                "deal_offer()'s deadline must be a number of "
                "epoch seconds (see now()), not text — the "
                "one text the slot takes is \"\", the explicit "
                "no-clock a ruled offer names (§21.2)"))
    elif lit[0] == "bool":
        scan.static_faults.append(("deadline",
            "deal_offer()'s deadline must be a number of epoch "
            "seconds (see now()), not true/false"))
    elif lit[0] == "num":
        v = lit[1]
        if v <= 0 or int(v) != v:
            scan.static_faults.append(("deadline",
                f"deal_offer()'s deadline {v} is not a whole "
                f"number of epoch seconds"))
        elif v <= time.time():
            scan.static_faults.append(("deadline",
                f"deal_offer()'s deadline {int(v)} is already "
                f"past — the offer would be born expired; name "
                f"a time still to come (see now())"))

class Scan:
    def __init__(self):
        self.grants = set()
        self.defined = set(BUILTIN_NAMES)
        self.fns = {}          # name -> (params, requires, ensures)
        self.power_calls = []  # (builtin, cap)
        self.calls = []        # (name, argc)
        self.refs = []         # (name, in_ensures)
        self.faults = []
        self.shapes = {}       # name -> [field names]
        self.makes = []        # (shape name, [literal keys])
        self.static_faults = []  # faults judged during the walk
        self.budget_proofs = []  # v1.27: (cap, limit, counted max)
        self.deep_proofs = []    # v1.27: retain/serve bounds proved

def walk_expr(e, scan, in_ensures=False):
    kind = e[0]
    if kind == "var":
        scan.refs.append((e[1], in_ensures))
    elif kind == "list":
        for x in e[1]:
            walk_expr(x, scan, in_ensures)
    elif kind == "record":
        for _, v in e[1]:
            walk_expr(v, scan, in_ensures)
    elif kind == "shape_make":
        scan.makes.append((e[1], [k for k, _ in e[2]]))
        for _, v in e[2]:
            walk_expr(v, scan, in_ensures)
    elif kind == "index":
        walk_expr(e[1], scan, in_ensures)
        walk_expr(e[2], scan, in_ensures)
    elif kind in ("neg", "not"):
        walk_expr(e[1], scan, in_ensures)
    elif kind == "lazy":
        # a deferred expression is audited exactly like eager
        # code — names, grants and arities inside it are judged
        # now, statically. The audit itself renders NOTHING: it
        # walks the expression, it never evaluates it. (The
        # definitions + examples phase below may observe a lazy
        # value, but that is an example executing — the same
        # execution eager code gets — never the audit forcing a
        # render on its own.)
        walk_expr(e[1], scan, in_ensures)
    elif kind == "binop":
        walk_expr(e[2], scan, in_ensures)
        walk_expr(e[3], scan, in_ensures)
    elif kind == "parallel":
        # structured concurrency (SPEC §13): the branches are
        # audited like any block — names, grants and powers
        # inside them are judged here (a grant inside a branch
        # is walked with top=False, so the grant fault above
        # fires for it, as for any buried grant)
        for branch in e[1]:
            for x in branch:
                walk_stmt(x, scan)
    elif kind == "call":
        callee = e[1]
        if callee[0] == "var":
            name = callee[1]
            scan.calls.append((name, len(e[2])))
            if name in GATED and name not in scan.fns:
                for cap in GATED[name]:
                    scan.power_calls.append((name, cap))
            if name == "deal_offer" and name not in scan.fns:
                _scan_deadline(scan, e[2])
        walk_expr(callee, scan, in_ensures)
        for a in e[2]:
            walk_expr(a, scan, in_ensures)
    elif kind == "ifexpr":
        # TOKEN-DESIGN-PASS-002 F5: all three children audited
        walk_expr(e[1], scan, in_ensures)
        walk_expr(e[2], scan, in_ensures)
        walk_expr(e[3], scan, in_ensures)
    elif kind == "slice":
        # TOKEN-DESIGN-PASS-002 F3
        walk_expr(e[1], scan, in_ensures)
        if e[2] is not None:
            walk_expr(e[2], scan, in_ensures)
        if e[3] is not None:
            walk_expr(e[3], scan, in_ensures)
    elif kind == "lambda":
        # TOKEN-DESIGN-PASS-002 F10: a lambda body is audited
        # like a function body at the lambda's position —
        # parameters are definitions, and names, gated powers
        # and grants inside the body are all seen here, so no
        # audit can be bypassed by hiding code in a lambda.
        for p in e[1]:
            scan.defined.add(p)
        for x in e[2]:
            walk_stmt(x, scan)

def walk_stmt(s, scan, top=False):
    kind = s[0]
    if kind == "let":
        scan.defined.add(s[1])
        walk_expr(s[2], scan)
    elif kind == "shape":
        scan.defined.add(s[1])
        scan.shapes[s[1]] = [f for f, _, _ in s[2]]
        for fname, _, where in s[2]:
            # a where rule speaks about its own field — the field
            # name is in scope there
            scan.defined.add(fname)
            if where is not None:
                walk_expr(where, scan)
    elif kind == "grant":
        # Hardened (v1.24, stone #34): only a TOP-LEVEL grant
        # counts — a grant is the program's declaration, the
        # one line a reviewer reads. Before this the audit
        # collected grants wherever they stood (inside a
        # function, a dead branch, an example), so it passed
        # programs the runtime then denied, and programs
        # whose buried grant silently worked at run time.
        # The runtime now judges it identically: top level
        # or it grants nothing, faulted in the same words.
        if top:
            scan.grants.update(s[1])
        else:
            scan.static_faults.append(("grant",
                "'grant' belongs at the top level of the "
                "program — a grant buried in a function, a "
                "block or an example grants nothing"))
    elif kind == "hand":
        if not top:
            scan.static_faults.append(("hand",
                "HAND REFUSED: a 'hand' policy declaration belongs at "
                "the top level of the program — a policy buried in a "
                "function, a block or an example declares nothing"))
        walk_expr(s[2], scan)
    elif kind == "session":
        if not top:
            scan.static_faults.append(("hand",
                "SESSION REFUSED: a 'session' policy declaration belongs at "
                "the top level of the program — a policy buried in a "
                "function, a block or an example declares nothing"))
        walk_expr(s[2], scan)
    elif kind == "bridge":
        if not top:
            scan.static_faults.append(("bridge",
                "BRIDGE REFUSED: a 'bridge' policy declaration belongs at "
                "the top level of the program — a policy buried in a "
                "function, a block or an example declares nothing"))
        walk_expr(s[2], scan)
        if len(s) > 3:
            walk_expr(s[3], scan)
    elif kind == "budget":
        walk_expr(s[2], scan)
    elif kind == "retain":
        walk_expr(s[1], scan)
        walk_expr(s[2], scan)
    elif kind == "atomic":
        for x in s[1]:
            walk_stmt(x, scan)
    elif kind in ("print", "check", "expr"):
        walk_expr(s[1], scan)
    elif kind == "return":
        if s[1] is not None:
            walk_expr(s[1], scan)
    elif kind == "example":
        for x in s[2]:
            walk_stmt(x, scan)
    elif kind == "if":
        walk_expr(s[1], scan)
        for x in s[2]:
            walk_stmt(x, scan)
        if s[3]:
            for x in s[3]:
                walk_stmt(x, scan)
    elif kind == "while":
        walk_expr(s[1], scan)
        for x in s[2]:
            walk_stmt(x, scan)
    elif kind == "for":
        scan.defined.add(s[1])
        walk_expr(s[2], scan)
        for x in s[3]:
            walk_stmt(x, scan)
    elif kind == "settarget":
        walk_expr(s[1], scan)
        walk_expr(s[2], scan)
    elif kind == "letmulti":
        # TOKEN-DESIGN-PASS-002 F11
        for n in s[1]:
            scan.defined.add(n)
        for e in s[2]:
            walk_expr(e, scan)
    elif kind == "setmulti":
        for n in s[1]:
            walk_expr(("var", n), scan)
        for e in s[2]:
            walk_expr(e, scan)
    elif kind == "fn":
        name, params, req, ens, body = s[1], s[2], s[3], s[4], s[5]
        scan.defined.add(name)
        scan.fns[name] = (params, req, ens)
        for p in params:
            scan.defined.add(p)
        if req is not None:
            walk_expr(req, scan, in_ensures=False)
        if ens is not None:
            walk_expr(ens, scan, in_ensures=True)
        for x in body:
            walk_stmt(x, scan)
    elif kind == "module":
        # an imported module (v1.8): its definitions were renamed
        # into this program's namespace by the loader, so they are
        # audited like the program's own — including the grant audit
        # for any gated power a module function uses (the grant must
        # come from the importing program). Its examples are walked
        # too; they execute in the check phase below.
        for x in s[3]:
            walk_stmt(x, scan)
        for x in s[4]:
            walk_stmt(x, scan)

# ---------------------------------------------------------------- UI audit
# A UI program (v1.9) is recognised by its contract: it defines
# start() and view(state). When the contract is present, the checker
# also audits the wiring: every element that names an event (a record
# with an `event:` field holding a literal string — the shape view()
# builds) must have a handler on_<event>(state, event) defined, and
# the contract functions must have their contract arities. A button
# wired to a handler that does not exist is caught here, before the
# program ever runs — not by the first user who taps it. Event names
# computed at runtime cannot be audited this way; the runtime still
# refuses them, out loud (see eriui.py).

def _collect_event_refs(node, out):
    if isinstance(node, tuple):
        if node and node[0] in ("record", "shape_make"):
            for k, v in node[2] if node[0] == "shape_make" else node[1]:
                if k == "event" and isinstance(v, tuple) \
                        and v[0] == "str":
                    out.add(v[1])
        for x in node:
            _collect_event_refs(x, out)
    elif isinstance(node, list):
        for x in node:
            _collect_event_refs(x, out)

def _ui_audit(program, scan):
    if "start" not in scan.fns or "view" not in scan.fns:
        return []
    faults = []
    if len(scan.fns["start"][0]) != 0:
        faults.append(("ui",
            "a UI program's start() takes no arguments — it "
            "returns the screen's first state"))
    if len(scan.fns["view"][0]) != 1:
        faults.append(("ui",
            "a UI program's view() takes exactly one argument — "
            "the state it renders"))
    events = set()
    _collect_event_refs(program, events)
    for ev in sorted(events):
        handler = "on_" + ev
        if handler not in scan.fns:
            faults.append(("ui",
                f"a screen element is wired to event '{ev}', but "
                f"the program defines no handler {handler}() — the "
                f"control would do nothing"))
        elif len(scan.fns[handler][0]) != 2:
            faults.append(("ui",
                f"handler {handler}() takes "
                f"{len(scan.fns[handler][0])} argument(s), but an "
                f"event arrives as (state, event) — write it as "
                f"{handler}(state, event)"))
    return faults

# ---------------------------------------------------------------- DOM audit
# The frontend stone's static word (v1.21): a program's markup
# is what it declares with dom_declare(). When the selectors
# and event names are written as literals — the ordinary
# case — the checker judges the whole wiring before the run:
#   * every dom_* call names a declared selector (an event
#     binding to an element the program never declares is
#     the headline fault);
#   * a declaration is an id selector, of a known kind, once;
#   * an event is one Ola has (click / input / submit /
#     change);
#   * a dom_on handler is a defined function of exactly one
#     argument (the event record);
#   * every dom_* verb is called with its arity.
# Faults are kind "dom". A selector or event computed at run
# time cannot be audited this way; the runtime judges it in
# the same words instead (eri3's DOM FAULT), exactly as the
# UI audit treats computed event names.

DOM_ARITY = {"dom_declare": 2, "dom_on": 3, "dom_fire": 2,
             "dom_text": 1, "dom_set_text": 2, "dom_value": 1,
             "dom_set_value": 2, "dom_show": 1, "dom_hide": 1,
             "dom_add_class": 2, "dom_remove_class": 2,
             "dom_has_class": 2}

def _collect_calls(node, out):
    if isinstance(node, tuple):
        if node and node[0] == "call" and len(node) >= 3 \
                and isinstance(node[1], tuple) \
                and node[1][0] == "var":
            out.append((node[1][1], node[2]))
        for x in node:
            _collect_calls(x, out)
    elif isinstance(node, list):
        for x in node:
            _collect_calls(x, out)

def _lit_str(e):
    return e[1] if isinstance(e, tuple) and e and e[0] == "str" \
        else None

def _dom_audit(program, scan):
    calls = []
    _collect_calls(program, calls)
    declared = {}
    faults = []
    seen = set()
    def fault(msg):
        if msg not in seen:
            seen.add(msg)
            faults.append(("dom", msg))
    for name, args in calls:
        if name == "dom_declare" and name not in scan.fns \
                and len(args) == 2:
            sel, kind = _lit_str(args[0]), _lit_str(args[1])
            if sel is not None:
                if not sel.startswith("#") or len(sel) < 2 \
                        or " " in sel:
                    fault(f"dom_declare() needs an id selector "
                          f"like \"#miles\", got \"{sel}\" "
                          f"(caught before the run)")
                elif sel in declared:
                    fault(f"DOM FAULT: {sel} is declared "
                          f"twice — an element is declared "
                          f"once, by name (caught before the "
                          f"run)")
                else:
                    declared[sel] = kind
            if kind is not None \
                    and kind not in eri3.DOM_KINDS:
                fault(f"dom_declare() kind must be one of "
                      f"{', '.join(sorted(eri3.DOM_KINDS))}, "
                      f"got \"{kind}\" (caught before the run)")
    for name, args in calls:
        if name not in DOM_ARITY or name in scan.fns:
            continue
        want = DOM_ARITY[name]
        if len(args) != want:
            fault(f"{name}() takes {want} argument(s), got "
                  f"{len(args)} (caught before the run)")
            continue
        sel = _lit_str(args[0]) if args else None
        if sel is not None and name != "dom_declare" \
                and sel not in declared:
            fault(f"{name}() names '{sel}', but the program "
                  f"never declares it with dom_declare() — a "
                  f"frontend program may only touch the "
                  f"elements it declares (caught before the "
                  f"run)")
        if name in ("dom_on", "dom_fire"):
            event = _lit_str(args[1])
            if event is not None \
                    and event not in eri3.DOM_EVENTS:
                fault(f"DOM FAULT: Ola has no '{event}' DOM "
                      f"event — the events are: "
                      f"{', '.join(sorted(eri3.DOM_EVENTS))} "
                      f"(caught before the run)")
        if name == "dom_on":
            handler = args[2]
            if not (isinstance(handler, tuple)
                    and handler[0] == "var"):
                fault("dom_on() handler must be a function "
                      "name — dom_on(\"#id\", \"click\", "
                      "on_event) (caught before the run)")
            elif handler[1] in scan.fns:
                params = scan.fns[handler[1]][0]
                if len(params) != 1:
                    fault(f"dom_on() handler {handler[1]}() "
                          f"takes {len(params)} argument(s), "
                          f"but a DOM event arrives as exactly "
                          f"one record — write it as "
                          f"{handler[1]}(event) (caught "
                          f"before the run)")
    return faults

# ---------------------------------------------------------------- net audit
# The networking stone's static word (v1.22): http_fetch's
# misuse that is written down can be judged before the run.
# A literal method outside GET/POST/PUT/DELETE/HEAD/PATCH, a
# non-text literal URL, a wrong arity, and a literal options
# record carrying an unknown option, a non-positive
# timeout_ms, a non-bool follow, a non-text body or a
# non-text header value all fault here, kind "net". Values
# computed at run time are the runtime's to judge, in the
# same words (eri3's http_fetch faults).

def _net_audit(program, scan):
    calls = []
    _collect_calls(program, calls)
    faults, seen = [], set()

    def fault(msg):
        if msg not in seen:
            seen.add(msg)
            faults.append(("net", msg))

    for name, args in calls:
        if name in scan.fns:
            continue
        if name == "ws_connect":
            if len(args) not in (1, 2):
                fault(f"ws_connect() takes 1 or 2 "
                      f"argument(s) (url[, options]), got "
                      f"{len(args)} (caught before the run)")
            elif args[0][0] in ("num", "bool"):
                fault("ws_connect() URL must be text "
                      "(caught before the run)")
            continue
        if name == "ws_send":
            if len(args) != 2:
                fault(f"ws_send() takes 2 argument(s) "
                      f"(channel, text), got {len(args)} "
                      f"(caught before the run)")
            elif len(args) == 2 and args[1][0] in ("num",
                                                   "bool",
                                                   "list"):
                fault("ws_send() message must be text "
                      "(caught before the run)")
            continue
        if name in ("ws_receive", "ws_close"):
            if len(args) != 1:
                fault(f"{name}() takes 1 argument(s) "
                      f"(channel), got {len(args)} (caught "
                      f"before the run)")
            continue
        if name == "ws_exchange":
            if len(args) not in (2, 3):
                fault(f"ws_exchange() takes 2 or 3 "
                      f"argument(s) (url, text[, options]), "
                      f"got {len(args)} (caught before the "
                      f"run)")
            elif args[0][0] in ("num", "bool"):
                fault("ws_exchange() URL must be text "
                      "(caught before the run)")
            elif args[1][0] in ("num", "bool", "list"):
                fault("ws_exchange() message must be text "
                      "(caught before the run)")
            continue
        if name != "http_fetch":
            continue
        if len(args) not in (2, 3):
            fault(f"http_fetch() takes 2 or 3 argument(s) "
                  f"(method, url[, options]), got {len(args)} "
                  f"(caught before the run)")
            continue
        m = _lit_str(args[0])
        if m is not None and m.upper() not in eri3._HTTP_METHODS:
            fault(f"http_fetch() method must be one of "
                  f"{', '.join(eri3._HTTP_METHODS)}, got "
                  f"\"{m}\" (caught before the run)")
        elif args[0][0] in ("num", "bool"):
            fault("http_fetch() method must be text — "
                  "http_fetch(\"GET\", url) (caught before "
                  "the run)")
        if args[1][0] in ("num", "bool"):
            fault("http_fetch() URL must be text (caught "
                  "before the run)")
        if len(args) == 3 and args[2][0] == "record":
            for k, v in args[2][1]:
                if k not in eri3._HTTP_OPTIONS:
                    fault(f"http_fetch() has no option called "
                          f"'{k}' — the options are: "
                          f"{', '.join(eri3._HTTP_OPTIONS)} "
                          f"(caught before the run)")
                elif k == "timeout_ms":
                    n = _lit_num(v)
                    if n is not None and n <= 0:
                        fault("http_fetch() timeout_ms must "
                              "be a positive number of "
                              "milliseconds (caught before "
                              "the run)")
                    elif v[0] in ("str", "bool"):
                        fault("http_fetch() timeout_ms must "
                              "be a number of milliseconds, "
                              "not text/true-false (caught "
                              "before the run)")
                elif k == "tls_trust":
                    sv = _lit_str(v)
                    if sv is not None and sv not in (
                            "system", "insecure_UNSAFE"):
                        fault("http_fetch() tls_trust must be "
                              "\"system\" or "
                              "\"insecure_UNSAFE\" (caught "
                              "before the run)")
                    elif v[0] in ("num", "bool", "list"):
                        fault("http_fetch() tls_trust must be "
                              "text — \"system\" or "
                              "\"insecure_UNSAFE\" (caught "
                              "before the run)")
                elif k == "follow" and v[0] not in ("bool",):
                    if v[0] in ("str", "num"):
                        fault("http_fetch() follow must be "
                              "true or false (caught before "
                              "the run)")
                elif k == "body" and v[0] in ("num", "bool",
                                              "list"):
                    fault("http_fetch() body must be text — "
                          "a value belongs in the json "
                          "option (caught before the run)")
                elif k == "headers" and v[0] == "record":
                    for hk, hv in v[1]:
                        if hv[0] in ("num", "bool", "list",
                                     "record"):
                            fault(f"http_fetch() header "
                                  f"'{hk}' must be text "
                                  f"(caught before the run)")
    return faults

# ---------------------------------------------------------------- tensor audit
# The tensor stone's shape vow (v1.13): a tensor's shape is part
# of its value, so when both shapes of an operation are
# statically known — built from literals, zeros/ones/eye/
# tensor_range with literal shapes, transpose/reshape of a known
# shape, a variable bound to any of those — a dimension mismatch
# is faulted HERE, before anything runs, with both shapes named
# in a structured fault (kind "tensor-shape") an AI author can
# repair from in one pass. A shape that only exists at run time
# (a function parameter, a computed dimension) is the runtime's
# to judge, at the operation, in the same words. The audit is
# flow-sensitive and conservative: branches merge (a shape
# survives an if only if both arms agree), loop bodies are
# judged from the shape entering the loop, and inside a function
# only locals built from literals are known — parameters and
# globals are run-time shapes there. Unknown never faults;
# known-and-wrong always does.

TENSOR_ARITY = {"tensor": (1, 2), "zeros": (1, 1), "ones": (1, 1),
                "eye": (1, 1), "tensor_range": (1, 1),
                "dot": (2, 2), "matmul": (2, 2),
                "matmul_fast": (2, 2),
                "conv1d": (2, 2), "conv2d": (2, 2),
                "fft": (1, 1), "ifft": (1, 1), "rfft": (1, 1),
                "tslice": (4, 4), "tstack": (3, 3),
                "trand": (2, 2), "tsolve": (2, 2), "tdet": (1, 1),
                "tinv": (1, 1), "tsave": (2, 2), "tload": (1, 1),
                "relu": (1, 1), "sigmoid": (1, 1), "tanh": (1, 1),
                "softmax": (1, 2), "matvec": (2, 2),
                "tlog": (1, 1), "cross_entropy": (2, 2),
                "tmse": (2, 2), "gradients": (2, 2),
                "sgd_step": (3, 3), "adam_state": (1, 1),
                "adam_step": (4, 4),
                "transpose": (1, 1), "reshape": (2, 2),
                "tsum": (1, 1), "tmean": (1, 1), "tshape": (1, 1),
                "tsize": (1, 1), "tat": (2, 2), "tset": (3, 3),
                "tlist": (1, 1)}

def _shape_str(shape):
    return "[" + ", ".join(str(d) for d in shape) + "]"

def _lit_num(e):
    if e[0] == "num":
        return e[1]
    if e[0] == "neg" and e[1][0] == "num":
        return -e[1][1]
    return None

def _lit_dims(e):
    """Literal shape argument -> tuple of dims, or None if the
    argument is not written as literal whole numbers."""
    n = _lit_num(e)
    if n is not None:
        return (n,) if float(n).is_integer() else None
    if e[0] == "list":
        dims = []
        for x in e[1]:
            v = _lit_num(x)
            if v is None or not float(v).is_integer():
                return None
            dims.append(int(v))
        return tuple(dims)
    return None

def _lit_data_shape(e):
    """Shape of a literal nested list of numbers, or None when
    the data is not literal. Ragged/non-number literal data is
    reported by the caller through the sentinel strings."""
    if e[0] != "list":
        return None
    if not e[1]:
        return (0,)
    subs = []
    for x in e[1]:
        if _lit_num(x) is not None:
            subs.append(())
        elif x[0] == "list":
            s = _lit_data_shape(x)
            if s is None or isinstance(s, str):
                return s
            subs.append(s)
        elif x[0] in ("str", "bool", "record"):
            return "non-number"
        else:
            return None
    if any(s != subs[0] for s in subs):
        return "ragged"
    return (len(e[1]),) + subs[0]

def _lit_truthy(e):
    """Truthiness of a literal condition, or None when the
    condition is not written as a literal (v1.27)."""
    if e[0] == "bool":
        return bool(e[1])
    if e[0] == "num":
        return e[1] != 0
    if e[0] == "str":
        return len(e[1]) > 0
    if e[0] == "not":
        t = _lit_truthy(e[1])
        return None if t is None else not t
    # a condition folded entirely from literals (1 < 2,
    # 2 + 3 == 5) is a literal for this audit's purposes
    v = _fold(e, {})
    if v is not _UNK and isinstance(v, (bool, int, float, str)):
        return bool(v)
    return None


def _collect_fn_bodies(stmts, out):
    """Every fn definition in a statement list, however
    nested (modules carry theirs in their defs list), by
    name. Later definitions win, as they do at run time."""
    for s in stmts:
        if not isinstance(s, tuple) or not s:
            continue
        kind = s[0]
        if kind == "fn":
            out[s[1]] = s
        elif kind == "module":
            _collect_fn_bodies(s[3], out)
        elif kind == "atomic":
            _collect_fn_bodies(s[1], out)
        elif kind == "if":
            _collect_fn_bodies(s[2], out)
            if s[3]:
                _collect_fn_bodies(s[3], out)
        elif kind in ("while", "for"):
            _collect_fn_bodies(s[-1], out)
        elif kind == "example":
            _collect_fn_bodies(s[2], out)


class _TensorAudit:
    def __init__(self, user_fns):
        self.user_fns = user_fns
        self.faults = []
        self._seen = set()
        # v1.27 (stone #37): function composition — fn bodies
        # by name, judged at call sites whose argument shapes
        # are known; a specialization stack (recursion is the
        # runtime's to judge) and a return-shape collector.
        self.fn_bodies = {}
        self._spec_stack = set()
        self._spec_count = 0
        self._ret_stack = []
        self._call_ctx = None
        self._assign_stack = []

    def fault(self, message, kind="tensor-shape"):
        if self._call_ctx and not message.startswith("at the call"):
            message = f"at the call to {self._call_ctx}(): " \
                      + message
        if message not in self._seen:
            self._seen.add(message)
            self.faults.append((kind, message))

    def _tracked(self, stmts, env):
        """Walk a block, returning the names it assigns."""
        assigned = set()
        self._assign_stack.append(assigned)
        try:
            self.walk_block(stmts, env)
        finally:
            self._assign_stack.pop()
        return assigned

    def _note_assign(self, name):
        for st in self._assign_stack:
            st.add(name)

    def _specialize(self, name, arg_shapes):
        """Judge a user function's body with its parameters
        bound to the caller's known argument shapes (v1.27).
        Returns the body's provable return shape, or None.
        Silent wherever a shape is not provable: recursion,
        a return path whose shape is unknown, or the
        specialization budget (64 sites, depth 8) spent."""
        if name in self._spec_stack or len(self._spec_stack) >= 8 \
                or self._spec_count >= 64:
            return None
        fn = self.fn_bodies.get(name)
        if fn is None:
            return None
        _, _, params, req, ens, body = fn
        if len(params) != len(arg_shapes):
            return None
        self._spec_count += 1
        self._spec_stack.add(name)
        prev_ctx = self._call_ctx
        self._call_ctx = name
        try:
            env = dict(zip(params, arg_shapes))
            if req is not None:
                self.infer(req, env)
            rets = []
            self._ret_stack.append(rets)
            try:
                self.walk_block(body, env)
            finally:
                self._ret_stack.pop()
            if ens is not None:
                eenv = dict(env)
                eenv["result"] = rets[0] if len(rets) == 1 \
                    else None
                self.infer(ens, eenv)
        finally:
            self._spec_stack.discard(name)
            self._call_ctx = prev_ctx
        known = {r for r in rets if r is not None}
        if len(known) > 1:
            shapes = " and ".join(
                _shape_str(s) for s in sorted(known))
            self.fault(
                f"TENSOR SHAPE MISMATCH: {name}() returns "
                f"{shapes} on different paths — a call's result "
                f"must hold one shape on every path (caught "
                f"before the run; the checker assumed every "
                f"return path can be taken, because no path's "
                f"condition is a literal it can settle)")
            return None
        if known and len(known) == len(rets):
            return next(iter(known))
        return None

    def _check_dims(self, who, dims, allow_infer=False):
        """Validate literal dims; return them or None (faulted)."""
        if not dims:
            self.fault(f"{who} needs at least one dimension — "
                       f"a shape like [3] or [2, 3], got [] "
                       f"(caught before the run)")
            return None
        if len(dims) > eri3.TENSOR_MAX_DIMS:
            self.fault(f"{who} shape {_shape_str(dims)} has "
                       f"{len(dims)} dimensions — the limit is "
                       f"{eri3.TENSOR_MAX_DIMS} (caught before "
                       f"the run)")
            return None
        for d in dims:
            if d < 0 and not (allow_infer and d == -1):
                self.fault(f"{who} shape dimensions cannot be "
                           f"negative, got {d} in "
                           f"{_shape_str(dims)} (caught before "
                           f"the run)")
                return None
        if allow_infer and dims.count(-1) > 1:
            self.fault(f"{who} can infer at most one dimension "
                       f"(-1), got {_shape_str(dims)} (caught "
                       f"before the run)")
            return None
        size = 1
        for d in dims:
            if d != -1:
                size *= d
        if size > eri3.TENSOR_MAX_ELEMENTS:
            self.fault(f"TENSOR TOO LARGE: {_shape_str(dims)} "
                       f"is {size} elements — the limit is "
                       f"{eri3.TENSOR_MAX_ELEMENTS} elements in "
                       f"one tensor (caught before the run)")
            return None
        return dims

    def infer(self, e, env):
        """The statically known shape of expression e, or None.
        Records a fault for every known-and-wrong operation
        inside e, whether or not e's own shape is known."""
        kind = e[0]
        if kind == "var":
            if e[1] == "nothing" and e[1] not in env:
                # WRITABILITY-006 item 6: an unbound 'nothing'
                # is the absence literal, whose shape is the
                # 'nothing' shape (eri3._shape_of agrees); a
                # bound 'nothing' keeps its variable's shape.
                return "nothing"
            return env.get(e[1])
        if kind in ("num", "str", "bool"):
            return None
        if kind == "list":
            for x in e[1]:
                self.infer(x, env)
            return None
        if kind == "record":
            for _, v in e[1]:
                self.infer(v, env)
            return None
        if kind == "shape_make":
            for _, v in e[2]:
                self.infer(v, env)
            return None
        if kind == "index":
            obj = self.infer(e[1], env)
            self.infer(e[2], env)
            if obj is not None and len(obj) > 1:
                return obj[1:]
            return None
        if kind == "neg":
            return self.infer(e[1], env)
        if kind == "not":
            self.infer(e[1], env)
            return None
        if kind == "lazy":
            # audited inside, like eager code; the shape of a
            # promise is a run-time fact
            self.infer(e[1], env)
            return None
        if kind == "parallel":
            # structured concurrency (SPEC §13): branch bodies
            # are audited on copies of the environment (their
            # lets are branch-local); the block's value is a
            # list of branch results — no statically known
            # tensor shape
            for branch in e[1]:
                self.walk_block(branch, dict(env))
            return None
        if kind == "binop":
            op = e[1]
            left = self.infer(e[2], env)
            right = self.infer(e[3], env)
            if op in ("+", "-", "*", "/"):
                if left is not None and right is not None:
                    if left == right:
                        return left
                    # stone #25: the stated broadcast rule,
                    # judged statically in the runtime's words
                    verb = {"+": "add", "-": "sub", "*": "mul",
                            "/": "div"}[op]
                    try:
                        return eri3._broadcast_shape(
                            left, right, verb)
                    except OlaError as ex:
                        self.fault(f"{ex} (caught before "
                                   f"the run)")
                        return None
                # one side known: a numeric literal on the
                # other side is a scalar, so the known shape
                # IS the result shape; anything else is a
                # run-time shape and stays unjudged
                if left is not None \
                        and _lit_num(e[3]) is not None:
                    return left
                if right is not None \
                        and _lit_num(e[2]) is not None:
                    return right
                return left if left is not None else right
            if op == "%" and (left is not None
                              or right is not None):
                self.fault("'%' is not a whole-tensor "
                           "operation — tensors support + - * / "
                           "element-wise, dot and matmul (caught "
                           "before the run)")
            if op in ("<", "<=", ">", ">=") and (
                    left is not None or right is not None):
                known = left if left is not None else right
                self.fault(
                    f"cannot compare tensor "
                    f"{_shape_str(known)} — a tensor has no "
                    f"order; reduce it (tsum, tmean) or compare "
                    f"elements with tat (caught before the run)")
            return None
        if kind == "call":
            return self._infer_call(e, env)
        return None

    def _infer_call(self, e, env):
        callee, args = e[1], e[2]
        if callee[0] == "var" and callee[1] in self.user_fns:
            # v1.27: function composition — the body is judged
            # at this call site when every argument's shape is
            # known here; with any shape unknown the call is
            # the runtime's to judge, as it always was.
            arg_shapes = [self.infer(a, env) for a in args]
            # a scalar argument has no tensor shape (None is
            # its honest entry); specialization runs when at
            # least one argument's shape is known — the
            # body is then judged with what is known and
            # stays silent on the rest
            if not arg_shapes or any(s is not None
                                     for s in arg_shapes):
                return self._specialize(callee[1], arg_shapes)
            return None
        if callee[0] != "var" or callee[1] not in TENSOR_ARITY:
            if callee[0] != "var":
                self.infer(callee, env)
            for a in args:
                self.infer(a, env)
            return None
        name = callee[1]
        lo, hi = TENSOR_ARITY[name]
        if not lo <= len(args) <= hi:
            want = (f"{lo}" if lo == hi else f"{lo} or {hi}")
            self.fault(f"{name}() takes {want} argument(s), "
                       f"got {len(args)} (caught before the run)")
            for a in args:
                self.infer(a, env)
            return None
        if name == "tensor":
            if len(args) == 2:
                self.infer(args[0], env)
                dims = _lit_dims(args[1])
                if dims is None:
                    self.infer(args[1], env)
                    return None
                dims = self._check_dims("tensor", dims)
                data = _lit_data_shape(args[0])
                if dims is not None and isinstance(data, tuple):
                    size = 1
                    for d in dims:
                        size *= d
                    have = 1
                    for d in data:
                        have *= d
                    if have != size:
                        self.fault(
                            f"TENSOR SHAPE MISMATCH: tensor "
                            f"data has {have} element(s) but "
                            f"shape {_shape_str(dims)} needs "
                            f"{size} (caught before the run)")
                        return None
                return dims
            data = _lit_data_shape(args[0])
            if data == "ragged":
                self.fault("tensor data is ragged — every "
                           "sub-list at the same depth must "
                           "have the same length (caught before "
                           "the run)")
                return None
            if data == "non-number":
                self.fault("tensor elements must be numbers "
                           "(caught before the run)")
                return None
            if isinstance(data, tuple):
                return self._check_dims("tensor", data)
            return self.infer(args[0], env)
        if name in ("zeros", "ones"):
            dims = _lit_dims(args[0])
            if dims is None:
                self.infer(args[0], env)
                return None
            return self._check_dims(name, dims)
        if name in ("eye", "tensor_range"):
            n = _lit_num(args[0])
            if n is None:
                self.infer(args[0], env)
                return None
            if not float(n).is_integer() or n < 0:
                self.fault(f"{name} takes a whole size, got "
                           f"{n} (caught before the run)")
                return None
            dims = (int(n), int(n)) if name == "eye" \
                else (int(n),)
            return self._check_dims(name, dims)
        if name == "dot":
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            if a is not None and b is not None:
                if len(a) != 1 or len(b) != 1:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot dot "
                        f"{_shape_str(a)} with {_shape_str(b)} "
                        f"— dot needs two 1-D tensors (use "
                        f"matmul for matrices) (caught before "
                        f"the run)")
                elif a != b:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot dot "
                        f"{_shape_str(a)} with {_shape_str(b)} "
                        f"— dot needs two vectors of the same "
                        f"length (caught before the run)")
            return None
        if name == "matmul_fast":
            # stone #30 (v1.20): matmul's shape rule under its
            # own name — the fast path is a separate verb with
            # the same contract, and its faults name it.
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            for known in (a, b):
                if known is not None and len(known) != 2:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"matmul_fast "
                        f"{_shape_str(a) if a else 'a run-time shape'} "
                        f"by {_shape_str(b) if b else 'a run-time shape'} "
                        f"— matmul_fast needs two 2-D tensors "
                        f"(use dot for vectors, reshape to make "
                        f"a matrix) (caught before the run)")
                    return None
            if a is not None and b is not None:
                if a[1] != b[0]:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"matmul_fast {_shape_str(a)} by "
                        f"{_shape_str(b)} — the inner "
                        f"dimensions must agree ({a[1]} "
                        f"against {b[0]}) (caught before "
                        f"the run)")
                    return None
                return (a[0], b[1])
            return None
        if name == "matmul":
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            for known in (a, b):
                if known is not None and len(known) != 2:
                    other = b if known is a else a
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot matmul "
                        f"{_shape_str(a) if a else 'a run-time shape'} "
                        f"by {_shape_str(b) if b else 'a run-time shape'} "
                        f"— matmul needs two 2-D tensors (use "
                        f"dot for vectors, reshape to make a "
                        f"matrix) (caught before the run)")
                    return None
            if a is not None and b is not None:
                if a[1] != b[0]:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot matmul "
                        f"{_shape_str(a)} by {_shape_str(b)} — "
                        f"the inner dimensions must agree "
                        f"({a[1]} against {b[0]}) (caught "
                        f"before the run)")
                    return None
                return (a[0], b[1])
            return None
        if name in ("conv1d", "conv2d"):
            # stone #24 (v1.14): full true convolution. The
            # rank and the non-emptiness are the contract; the
            # result shape is the sum of the extents less one
            # per axis, known whenever both inputs are.
            rank = 1 if name == "conv1d" else 2
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            pair = ("a signal and a kernel" if rank == 1
                    else "an image and a kernel")
            for known in (a, b):
                if known is not None and len(known) != rank:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"{name} "
                        f"{_shape_str(a) if a else 'a run-time shape'} "
                        f"with "
                        f"{_shape_str(b) if b else 'a run-time shape'} "
                        f"— {name} needs two {rank}-D tensors "
                        f"({pair}) (caught before the run)")
                    return None
            for known in (a, b):
                if known is not None and 0 in known:
                    empty = ("the signal and kernel must both "
                             "be non-empty" if rank == 1 else
                             "the image and kernel must be "
                             "non-empty in every dimension")
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"{name} "
                        f"{_shape_str(a) if a else 'a run-time shape'} "
                        f"with "
                        f"{_shape_str(b) if b else 'a run-time shape'} "
                        f"— {empty} (caught before the run)")
                    return None
            if a is not None and b is not None:
                return tuple(a[i] + b[i] - 1 for i in range(rank))
            return None
        if name in ("fft", "ifft"):
            # stone #24 (v1.14): radix-2 lengths only, complex
            # values interleaved in an [n, 2] tensor. A known
            # shape is judged whole: rank, the [n, 2] form and
            # the power of two are all static facts when the
            # shape is.
            a = self.infer(args[0], env)
            if a is None:
                return None
            if name == "ifft":
                if len(a) != 2 or a[1] != 2:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: ifft needs a "
                        f"complex [n, 2] tensor, got "
                        f"{_shape_str(a)} (caught before the "
                        f"run)")
                    return None
                n = a[0]
            else:
                if len(a) == 1:
                    n = a[0]
                elif len(a) == 2 and a[1] == 2:
                    n = a[0]
                else:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: fft needs a "
                        f"real [n] or complex [n, 2] tensor, "
                        f"got {_shape_str(a)} (caught before "
                        f"the run)")
                    return None
            if n < 1 or (n & (n - 1)) != 0:
                pad = (f" — {name} is radix-2 and pads "
                       f"nothing; pad the signal yourself to "
                       f"the next power of two" if name == "fft"
                       else f" — {name} is radix-2 and pads "
                       f"nothing")
                self.fault(
                    f"TENSOR SHAPE MISMATCH: {name} needs a "
                    f"power-of-two length, got {n} in "
                    f"{_shape_str(a)}{pad} (caught before the "
                    f"run)")
                return None
            return (n, 2)
        if name == "transpose":
            a = self.infer(args[0], env)
            return tuple(reversed(a)) if a is not None else None
        if name == "reshape":
            a = self.infer(args[0], env)
            dims = _lit_dims(args[1])
            if dims is None:
                self.infer(args[1], env)
                return None
            dims = self._check_dims("reshape", dims,
                                    allow_infer=True)
            if dims is None:
                return None
            if a is None:
                return dims if -1 not in dims else None
            size = 1
            for d in a:
                size *= d
            if -1 in dims:
                known = 1
                for d in dims:
                    if d != -1:
                        known *= d
                if known == 0 or size % known != 0:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"reshape {_shape_str(a)} ({size} "
                        f"elements) to {_shape_str(dims)} — "
                        f"{size} does not divide by {known} "
                        f"(caught before the run)")
                    return None
                return tuple(size // known if d == -1 else d
                             for d in dims)
            want = 1
            for d in dims:
                want *= d
            if want != size:
                self.fault(
                    f"TENSOR SHAPE MISMATCH: cannot reshape "
                    f"{_shape_str(a)} ({size} elements) to "
                    f"{_shape_str(dims)} ({want} elements) — "
                    f"reshape keeps every element (caught "
                    f"before the run)")
                return None
            return dims
        if name == "rfft":
            # stone #25 (v1.15): the real-input half spectrum.
            # A real [n] only, radix-2 lengths only, result
            # [n / 2 + 1, 2] — all static facts when the
            # shape is.
            a = self.infer(args[0], env)
            if a is None:
                return None
            if len(a) != 1:
                self.fault(
                    f"TENSOR SHAPE MISMATCH: rfft needs a "
                    f"real [n] tensor, got {_shape_str(a)} "
                    f"(caught before the run)")
                return None
            n = a[0]
            if n < 1 or (n & (n - 1)) != 0:
                self.fault(
                    f"TENSOR SHAPE MISMATCH: rfft needs a "
                    f"power-of-two length, got {n} in "
                    f"{_shape_str(a)} — rfft is radix-2 and "
                    f"pads nothing; pad the signal yourself "
                    f"to the next power of two (caught "
                    f"before the run)")
                return None
            return (n // 2 + 1, 2)
        if name == "trand":
            # stone #25: construction from a literal shape,
            # like zeros; a literal seed is judged whole —
            # whole-number and non-zero-state are static
            # facts when the seed is written down
            dims = _lit_dims(args[0])
            if dims is None:
                self.infer(args[0], env)
                dims = None
            else:
                dims = self._check_dims(name, dims)
            seed = _lit_num(args[1])
            if seed is None:
                self.infer(args[1], env)
            elif not float(seed).is_integer():
                self.fault(
                    f"trand seed must be a whole number, "
                    f"got {seed} (caught before the run)")
            elif int(seed) % 4294967296 == 0:
                self.fault(
                    f"TENSOR VALUE: trand seed {int(seed)} "
                    f"gives the xorshift32 state 0, which "
                    f"never changes — pick any other seed "
                    f"(caught before the run)")
            return dims
        if name == "tslice":
            a = self.infer(args[0], env)
            vals = []
            for i, what in ((1, "tslice axis"),
                            (2, "tslice start"),
                            (3, "tslice stop")):
                v = _lit_num(args[i])
                if v is not None and not float(v).is_integer():
                    self.fault(
                        f"{what} must be a whole number, "
                        f"got {v} (caught before the run)")
                    v = None
                if v is None:
                    self.infer(args[i], env)
                vals.append(v)
            if a is None:
                return None
            axis, start, stop = vals
            if axis is None:
                return None
            ax = int(axis) + len(a) if axis < 0 else int(axis)
            if ax < 0 or ax >= len(a):
                self.fault(
                    f"TENSOR INDEX: tslice axis {int(axis)} "
                    f"does not exist in shape "
                    f"{_shape_str(a)} (caught before the "
                    f"run)")
                return None
            if start is None or stop is None:
                return None
            dim = a[ax]
            lo = int(start) + dim if start < 0 else int(start)
            hi = int(stop) + dim if stop < 0 else int(stop)
            if lo < 0 or hi < lo or hi > dim:
                self.fault(
                    f"TENSOR INDEX: tslice range [{lo}, "
                    f"{hi}) is outside axis {ax} of length "
                    f"{dim} in shape {_shape_str(a)} "
                    f"(caught before the run)")
                return None
            return a[:ax] + (hi - lo,) + a[ax + 1:]
        if name == "tstack":
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            axis = _lit_num(args[2])
            if axis is not None \
                    and not float(axis).is_integer():
                self.fault(
                    f"tstack axis must be a whole number, "
                    f"got {axis} (caught before the run)")
                axis = None
            if axis is None:
                self.infer(args[2], env)
            if a is not None and b is not None \
                    and len(a) != len(b):
                self.fault(
                    f"TENSOR SHAPE MISMATCH: tstack needs "
                    f"two tensors with the same number of "
                    f"dimensions, got {_shape_str(a)} and "
                    f"{_shape_str(b)} (caught before the "
                    f"run)")
                return None
            if a is None or axis is None:
                return None
            ax = int(axis) + len(a) if axis < 0 else int(axis)
            if ax < 0 or ax >= len(a):
                self.fault(
                    f"TENSOR INDEX: tstack axis {int(axis)} "
                    f"does not exist for shape "
                    f"{_shape_str(a)} (caught before the "
                    f"run)")
                return None
            if b is None:
                return None
            for i in range(len(a)):
                if i != ax and a[i] != b[i]:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"stack {_shape_str(a)} and "
                        f"{_shape_str(b)} along axis {ax} "
                        f"— every dimension but the "
                        f"stacking axis must agree "
                        f"(dimension {i}: {a[i]} against "
                        f"{b[i]}) (caught before the run)")
                    return None
            return a[:ax] + (a[ax] + b[ax],) + a[ax + 1:]
        if name == "tsolve":
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            if a is not None \
                    and (len(a) != 2 or a[0] != a[1]):
                self.fault(
                    f"TENSOR SHAPE MISMATCH: tsolve needs "
                    f"a square [n, n] matrix, got "
                    f"{_shape_str(a)} (caught before the "
                    f"run)")
                return None
            if a is not None and b is not None:
                n = a[0]
                if not ((len(b) == 1 and b[0] == n)
                        or (len(b) == 2 and b[0] == n)):
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: tsolve "
                        f"needs the right side to be [n] or "
                        f"[n, k] with the same n as the "
                        f"matrix {_shape_str(a)}, got "
                        f"{_shape_str(b)} (caught before "
                        f"the run)")
                    return None
                return b
            return b
        if name in ("tdet", "tinv"):
            a = self.infer(args[0], env)
            if a is not None \
                    and (len(a) != 2 or a[0] != a[1]):
                self.fault(
                    f"TENSOR SHAPE MISMATCH: {name} needs "
                    f"a square [n, n] matrix, got "
                    f"{_shape_str(a)} (caught before the "
                    f"run)")
                return None
            return a if name == "tinv" else None
        if name in ("relu", "sigmoid", "tanh"):
            # stone #27 (v1.17): the activations preserve
            # shape — what goes in comes out — so a known
            # shape stays known through a layer.
            return self.infer(args[0], env)
        if name == "softmax":
            # stone #27: shape-preserving too, but the axis
            # is part of the contract: a literal axis must be
            # a whole number, and must exist in a known
            # shape, judged here before the run. A run-time
            # axis is judged by the run in the same words.
            a = self.infer(args[0], env)
            if len(args) == 2:
                axis = _lit_num(args[1])
                if axis is not None \
                        and not float(axis).is_integer():
                    self.fault(
                        f"softmax axis must be a whole "
                        f"number, got {axis} (caught "
                        f"before the run)")
                    axis = None
                if axis is None:
                    self.infer(args[1], env)
                elif a is not None:
                    ax = int(axis) + len(a) if axis < 0 \
                        else int(axis)
                    if ax < 0 or ax >= len(a):
                        self.fault(
                            f"TENSOR INDEX: softmax axis "
                            f"{int(axis)} does not exist "
                            f"in shape {_shape_str(a)} "
                            f"(caught before the run)")
                        return None
            return a
        if name == "matvec":
            # stone #27: matmul's inner-dimension rule with
            # a vector on the right — [m, n] by [n] is [m].
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            if (a is not None and len(a) != 2) \
                    or (b is not None and len(b) != 1):
                self.fault(
                    f"TENSOR SHAPE MISMATCH: cannot matvec "
                    f"{_shape_str(a) if a else 'a run-time shape'} "
                    f"by {_shape_str(b) if b else 'a run-time shape'} "
                    f"— matvec needs a 2-D tensor and a 1-D "
                    f"tensor (a matrix and a vector; use "
                    f"matmul for two matrices, dot for two "
                    f"vectors) (caught before the run)")
                return None
            if a is not None and b is not None:
                if a[1] != b[0]:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot "
                        f"matvec {_shape_str(a)} by "
                        f"{_shape_str(b)} — the inner "
                        f"dimensions must agree ({a[1]} "
                        f"against {b[0]}) (caught before "
                        f"the run)")
                    return None
                return (a[0],)
            return None
        if name == "tlog":
            # stone #28 (v1.18): shape-preserving, like the
            # activations — a known shape stays known.
            return self.infer(args[0], env)
        if name == "cross_entropy":
            # stone #28: logits and targets, the same 2-D
            # [batch, classes] shape; the loss is one element.
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            if a is not None and b is not None:
                if len(a) != 2 or a != b:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: "
                        f"cross_entropy needs logits and "
                        f"targets of the same 2-D shape "
                        f"[batch, classes], got "
                        f"{_shape_str(a)} and {_shape_str(b)} "
                        f"(caught before the run)")
                    return None
                return (1,)
            if a is not None and len(a) != 2:
                self.fault(
                    f"TENSOR SHAPE MISMATCH: cross_entropy "
                    f"needs logits and targets of the same "
                    f"2-D shape [batch, classes], got "
                    f"{_shape_str(a)} (caught before the run)")
                return None
            return None
        if name == "tmse":
            # stone #28: a prediction and a target of the same
            # shape; the loss is one element.
            a = self.infer(args[0], env)
            b = self.infer(args[1], env)
            if a is not None and b is not None:
                if a != b:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: tmse needs a "
                        f"prediction and a target of the same "
                        f"shape, got {_shape_str(a)} and "
                        f"{_shape_str(b)} (caught before the "
                        f"run)")
                    return None
                return (1,)
            return None
        if name in ("tsum", "tmean", "tshape", "tsize", "tlist"):
            a = self.infer(args[0], env)
            if name == "tmean" and a is not None:
                size = 1
                for d in a:
                    size *= d
                if size == 0:
                    self.fault(
                        f"tmean of an empty tensor "
                        f"{_shape_str(a)} — there is nothing "
                        f"to average (caught before the run)")
            return None
        if name in ("tat", "tset"):
            a = self.infer(args[0], env)
            idx = _lit_dims(args[1])
            if idx is None:
                self.infer(args[1], env)
            elif a is not None:
                if len(idx) != len(a):
                    self.fault(
                        f"{name} needs {len(a)} index(es) for "
                        f"shape {_shape_str(a)}, got {len(idx)} "
                        f"(caught before the run)")
                else:
                    for i, d in zip(idx, a):
                        j = i + d if i < 0 else i
                        if j < 0 or j >= d:
                            self.fault(
                                f"{name} index "
                                f"{_shape_str(idx)} is outside "
                                f"shape {_shape_str(a)} "
                                f"(caught before the run)")
                            break
            if name == "tset":
                self.infer(args[2], env)
                return a
            return None
        for a in args:
            self.infer(a, env)
        return None

    def _merge(self, env, *branches):
        names = set(env)
        for b in branches:
            names |= set(b)
        merged = {}
        for n in names:
            shapes = [b.get(n) for b in branches]
            if all(s == shapes[0] for s in shapes) \
                    and shapes[0] is not None:
                merged[n] = shapes[0]
        env.clear()
        env.update(merged)

    def walk_block(self, stmts, env):
        for s in stmts:
            self.walk_stmt(s, env)

    def walk_stmt(self, s, env):
        kind = s[0]
        if kind == "let":
            self._note_assign(s[1])
            env[s[1]] = self.infer(s[2], env)
        elif kind == "settarget":
            target, value = s[1], s[2]
            if target[0] == "var":
                self._note_assign(target[1])
            vshape = self.infer(value, env)
            if target[0] == "var":
                env[target[1]] = vshape
            else:
                obj = self.infer(target[1], env)
                self.infer(target[2], env)
                if obj is not None and vshape is not None \
                        and len(obj) > 1 and vshape != obj[1:]:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: cannot write "
                        f"{_shape_str(vshape)} into a row of "
                        f"{_shape_str(obj)} — the row shape is "
                        f"{_shape_str(obj[1:])} (caught before "
                        f"the run)")
        elif kind in ("print", "check", "expr"):
            self.infer(s[1], env)
        elif kind == "return":
            if s[1] is not None:
                rshape = self.infer(s[1], env)
                if self._ret_stack:
                    self._ret_stack[-1].append(rshape)
            elif self._ret_stack:
                self._ret_stack[-1].append(None)
        elif kind == "budget":
            self.infer(s[2], env)
        elif kind == "retain":
            self.infer(s[1], env)
            self.infer(s[2], env)
            # a literal rule is judged here, before the run,
            # in the runtime's own words (eri3._retain_rule);
            # a computed rule is the runtime's to judge in
            # the same words
            if s[1][0] == "num" and s[2][0] == "num":
                try:
                    eri3._retain_rule(s[1][1], s[2][1])
                except eri3.OlaError as ex:
                    self.fault(str(ex) + " (caught before "
                               "the run)", kind="retain")
        elif kind == "shape":
            for fname, _, where in s[2]:
                if where is not None:
                    sub = dict(env)
                    sub[fname] = None
                    self.infer(where, sub)
        elif kind == "atomic":
            self.walk_block(s[1], env)
        elif kind == "example":
            self.walk_block(s[2], dict(env))
        elif kind == "if":
            self.infer(s[1], env)
            then_env = dict(env)
            assigned_t = self._tracked(s[2], then_env)
            else_env = dict(env)
            assigned_e = set()
            if s[3]:
                assigned_e = self._tracked(s[3], else_env)
            # v1.27: the join is judged, not just merged — a
            # name both paths can leave holding known shapes
            # must hold ONE shape, or the join faults here.
            # A literal condition settles which path runs, so
            # only that path's shapes flow past the join.
            live = _lit_truthy(s[1])
            if live is None:
                for name in sorted(set(then_env) | set(else_env)):
                    if name not in env and not (
                            name in assigned_t
                            and name in assigned_e):
                        continue
                    a, b = then_env.get(name), else_env.get(name)
                    if a is not None and b is not None and a != b:
                        self.fault(
                            f"TENSOR SHAPE MISMATCH: '{name}' "
                            f"is {_shape_str(a)} on one side of "
                            f"an if and {_shape_str(b)} on the "
                            f"other — a name flowing past a "
                            f"join must hold one shape on every "
                            f"path (caught before the run; the "
                            f"checker assumed the condition can "
                            f"go either way, because it is not "
                            f"a literal)")
                self._merge(env, then_env, else_env)
            elif live:
                env.clear()
                env.update(then_env)
            else:
                env.clear()
                env.update(else_env)
        elif kind == "while":
            self.infer(s[1], env)
            body_env = dict(env)
            assigned = self._tracked(s[2], body_env)
            # v1.27: a loop-carried tensor must be invariant —
            # if the body leaves a carried name holding a
            # different known shape than it entered with, the
            # next pass starts from a shape the body's own
            # operations were not judged against.
            for name in sorted(assigned):
                a, b = env.get(name), body_env.get(name)
                if a is not None and b is not None and a != b:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: '{name}' "
                        f"enters this loop as {_shape_str(a)} "
                        f"but the loop body leaves it as "
                        f"{_shape_str(b)} — a loop-carried "
                        f"tensor must keep one shape on every "
                        f"pass (caught before the run; the "
                        f"checker assumed the body can run "
                        f"more than once, as a loop's body can)")
            self._merge(env, dict(env), body_env)
        elif kind == "for":
            self.infer(s[2], env)
            body_env = dict(env)
            body_env[s[1]] = None
            assigned = self._tracked(s[3], body_env)
            for name in sorted(assigned):
                if name == s[1]:
                    continue
                a, b = env.get(name), body_env.get(name)
                if a is not None and b is not None and a != b:
                    self.fault(
                        f"TENSOR SHAPE MISMATCH: '{name}' "
                        f"enters this loop as {_shape_str(a)} "
                        f"but the loop body leaves it as "
                        f"{_shape_str(b)} — a loop-carried "
                        f"tensor must keep one shape on every "
                        f"pass (caught before the run; the "
                        f"checker assumed the body can run "
                        f"more than once, as a loop's body can)")
            self._merge(env, dict(env), body_env)
        elif kind == "fn":
            # parameters and globals are run-time shapes inside
            # a function; only locals built from literals are
            # known there
            sub = {p: None for p in s[2]}
            if s[3] is not None:
                self.infer(s[3], sub)
            if s[4] is not None:
                ens = dict(sub)
                ens["result"] = None
                self.infer(s[4], ens)
            self.walk_block(s[5], sub)
        elif kind == "module":
            self.walk_block(s[3], env)
            for e in s[4]:
                self.walk_block(e[2], dict(env))

def _tensor_audit(program, scan):
    audit = _TensorAudit(set(scan.fns))
    _collect_fn_bodies(program, audit.fn_bodies)
    audit.walk_block(program, {})
    return audit.faults

# ---------------------------------------------------------------- budget audit
# Stone #37 (v1.27): budget proofs. The runtime charges powers
# as they fire (_spend for money/net/files, _tensor_charge for
# tensor elements); a charge written down in the program —
# a literal amount, a tensor whose shape is statically known,
# a loop whose bound is a literal or the counted-counter
# pattern — can be counted HERE, before anything runs. The
# audit counts two numbers per capability:
#   * a PROVABLE MINIMUM: straight-line charges, the cheaper
#     side of a conditional whose condition is not a literal,
#     literal-bound loops at their exact count, function
#     bodies at their call sites. Charges inside `atomic`
#     are NOT counted (the block is the runtime's rollback
#     domain, and this audit does not price it), handler
#     bodies are not counted (a handler runs per request,
#     a number no static count knows), and examples are not
#     counted (the check phase runs them under their own
#     declarations, as it always has).
#   * a PROVABLE MAXIMUM, when every construct that could
#     charge a capability was countable; any uncountable
#     charge (a data-dependent amount, an unknown loop, a
#     lazy render, charges inside atomic) makes the maximum
#     unknown for that capability, never guessed.
# A program faults when its provable MINIMUM passes a budget
# in force at that point — it would fault at run time on
# every path through the counted parts, in _spend's own
# words. When the maximum is known and within the declared
# budget, the pass is a proof, recorded on the scan
# (scan.budget_proofs) and reported by `check`. Between the
# two numbers the checker stays silent: the runtime's job.

_UNK = object()

def _fold(e, lit):
    """Fold an expression written from literals (and names
    bound to literals) to a Python value, or _UNK."""
    kind = e[0]
    if kind in ("num", "str", "bool"):
        return e[1]
    if kind == "var":
        return lit.get(e[1], _UNK)
    if kind == "neg":
        v = _fold(e[1], lit)
        return -v if isinstance(v, (int, float)) \
            and not isinstance(v, bool) else _UNK
    if kind == "not":
        v = _fold(e[1], lit)
        return (not v) if v is not _UNK else _UNK
    if kind == "list":
        vals = [_fold(x, lit) for x in e[1]]
        return _UNK if any(v is _UNK for v in vals) else vals
    if kind == "binop":
        a, b = _fold(e[2], lit), _fold(e[3], lit)
        if a is _UNK or b is _UNK:
            return _UNK
        try:
            return {"+": lambda: a + b, "-": lambda: a - b,
                    "*": lambda: a * b, "/": lambda: a / b,
                    "%": lambda: a % b, "<": lambda: a < b,
                    "<=": lambda: a <= b, ">": lambda: a > b,
                    ">=": lambda: a >= b, "==": lambda: a == b,
                    "!=": lambda: a != b,
                    "and": lambda: bool(a and b),
                    "or": lambda: bool(a or b)}[e[1]]()
        except Exception:
            return _UNK
    if kind == "index":
        obj, idx = _fold(e[1], lit), _fold(e[2], lit)
        if isinstance(obj, list) and isinstance(idx, (int, float)) \
                and not isinstance(idx, bool):
            try:
                return obj[int(idx)]
            except Exception:
                return _UNK
        return _UNK
    return _UNK


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _maxval(d, cap):
    """A maximum dict's value for cap: None when unknown,
    0 when the capability was never charged."""
    if cap in d:
        return d[cap]
    return 0


def _add_min(dst, src, scale=1):
    for cap, v in src.items():
        dst[cap] = dst.get(cap, 0) + v * scale


def _add_max(dst, src, scale=1):
    for cap, v in src.items():
        if v is None or dst.get(cap) is None and cap in dst:
            dst[cap] = None
        else:
            dst[cap] = dst.get(cap, 0) + v * scale


def _count_assigns(stmts, name):
    n = 0
    for s in stmts:
        if not isinstance(s, tuple) or not s:
            continue
        kind = s[0]
        if kind == "let" and s[1] == name:
            n += 1
        elif kind == "letmulti" and name in s[1]:
            # TOKEN-DESIGN-PASS-002 F11: a parallel binding of
            # the name counts, as a let of it does
            n += 1
        elif kind == "setmulti" and name in s[1]:
            n += 1
        elif kind == "settarget" and s[1][0] == "var" \
                and s[1][1] == name:
            n += 1
        elif kind == "atomic":
            n += _count_assigns(s[1], name)
        elif kind == "if":
            n += _count_assigns(s[2], name)
            if s[3]:
                n += _count_assigns(s[3], name)
        elif kind in ("while", "for"):
            n += _count_assigns(s[-1], name)
    return n


_TENSOR_CHARGE_RESULT = {
    "tensor", "zeros", "ones", "eye", "tensor_range", "matmul",
    "matmul_fast", "transpose", "reshape", "conv1d", "conv2d",
    "fft", "ifft", "rfft", "tslice", "tstack", "trand",
    "tsolve", "tinv", "relu", "sigmoid", "tanh", "softmax",
    "matvec", "tlog", "cross_entropy", "tmse"}
_MONEY_AMOUNT_ARG = {"pay": 0, "transfer": 1, "deal_offer": 1}
_COUNTED_CAPS = ("tensor", "net", "money", "files")


class _BudgetAudit:
    def __init__(self, program, scan):
        self.program = program
        self.scan = scan
        self.user_fns = set(scan.fns)
        self.fn_bodies = {}
        _collect_fn_bodies(program, self.fn_bodies)
        self.helper = _TensorAudit(self.user_fns)
        self.helper.fn_bodies = self.fn_bodies
        self._active = set()
        self.faults = []
        self._seen = set()

    def _fault(self, message):
        if message not in self._seen:
            self._seen.add(message)
            self.faults.append(("budget", message))

    # ------------------------------------------------ charges
    def charge_expr(self, e, env, lit):
        """(minimum, maximum) charges of one expression."""
        mind, maxd = {}, {}
        kind = e[0]
        if kind in ("num", "str", "bool", "var"):
            return mind, maxd
        if kind == "lazy":
            # a render may never be observed: minimum 0, and
            # any charge inside makes the maximum unknown
            _, inner_max = self.charge_expr(e[1], env, lit)
            for cap in inner_max:
                maxd[cap] = None
            return mind, maxd
        if kind == "parallel":
            # structured concurrency (SPEC §13): EVERY branch
            # runs, so the block's charges are the sum of the
            # branches' charges (each branch is also judged
            # against its own partition by the parallel audit)
            for branch in e[1]:
                a, b, _, _ = self.charges_block(branch, env, lit)
                _add_min(mind, a)
                _add_max(maxd, b)
            return mind, maxd
        if kind == "list":
            for x in e[1]:
                a, b = self.charge_expr(x, env, lit)
                _add_min(mind, a); _add_max(maxd, b)
            return mind, maxd
        if kind == "record":
            for _, v in e[1]:
                a, b = self.charge_expr(v, env, lit)
                _add_min(mind, a); _add_max(maxd, b)
            return mind, maxd
        if kind == "shape_make":
            for _, v in e[2]:
                a, b = self.charge_expr(v, env, lit)
                _add_min(mind, a); _add_max(maxd, b)
            return mind, maxd
        if kind == "index":
            a, b = self.charge_expr(e[1], env, lit)
            _add_min(mind, a); _add_max(maxd, b)
            a, b = self.charge_expr(e[2], env, lit)
            _add_min(mind, a); _add_max(maxd, b)
            obj = self.helper.infer(e[1], env)
            res = self.helper.infer(e, env)
            if obj is not None and res is not None \
                    and len(obj) > 1:
                size = 1
                for d in res:
                    size *= d
                _add_min(mind, {"tensor": size})
                _add_max(maxd, {"tensor": size})
            return mind, maxd
        if kind in ("neg", "not"):
            a, b = self.charge_expr(e[1], env, lit)
            _add_min(mind, a); _add_max(maxd, b)
            if kind == "neg":
                shape = self.helper.infer(e[1], env)
                if shape is not None:
                    size = 1
                    for d in shape:
                        size *= d
                    _add_min(mind, {"tensor": size})
                    _add_max(maxd, {"tensor": size})
            return mind, maxd
        if kind == "binop":
            for x in (e[2], e[3]):
                a, b = self.charge_expr(x, env, lit)
                _add_min(mind, a); _add_max(maxd, b)
            if e[1] in ("+", "-", "*", "/"):
                res = self.helper.infer(e, env)
                sides = (self.helper.infer(e[2], env),
                         self.helper.infer(e[3], env))
                if res is not None and any(
                        s is not None for s in sides):
                    size = 1
                    for d in res:
                        size *= d
                    _add_min(mind, {"tensor": size})
                    _add_max(maxd, {"tensor": size})
            return mind, maxd
        if kind == "call":
            for x in e[2]:
                a, b = self.charge_expr(x, env, lit)
                _add_min(mind, a); _add_max(maxd, b)
            callee = e[1]
            if callee[0] != "var":
                a, b = self.charge_expr(callee, env, lit)
                _add_min(mind, a); _add_max(maxd, b)
                return mind, maxd
            name = callee[1]
            if name in self.user_fns:
                if name in self._active or len(self._active) >= 8 \
                        or name not in self.fn_bodies:
                    for cap in _COUNTED_CAPS:
                        maxd[cap] = None
                    return mind, maxd
                fn = self.fn_bodies[name]
                penv = {}
                plit = {}
                for p, arg in zip(fn[2], e[2]):
                    penv[p] = self.helper.infer(arg, env)
                    v = _fold(arg, lit)
                    if v is not _UNK:
                        plit[p] = v
                self._active.add(name)
                try:
                    a, b, _, _ = self.charges_block(
                        fn[5], penv, plit)
                finally:
                    self._active.discard(name)
                _add_min(mind, a); _add_max(maxd, b)
                return mind, maxd
            if name in _TENSOR_CHARGE_RESULT:
                res = self.helper.infer(e, env)
                if res is not None:
                    size = 1
                    for d in res:
                        size *= d
                    _add_min(mind, {"tensor": size})
                    _add_max(maxd, {"tensor": size})
                else:
                    maxd["tensor"] = None
            if name in GATED:
                for cap in GATED[name]:
                    if cap in ("net", "files"):
                        _add_min(mind, {cap: 1})
                        _add_max(maxd, {cap: 1})
                    elif cap == "money" \
                            and name in _MONEY_AMOUNT_ARG:
                        arg = e[2][_MONEY_AMOUNT_ARG[name]] \
                            if len(e[2]) > _MONEY_AMOUNT_ARG[name] \
                            else None
                        v = _fold(arg, lit) if arg is not None \
                            else _UNK
                        if _is_num(v):
                            if v >= 0:
                                _add_min(mind, {"money": v})
                                _add_max(maxd, {"money": v})
                        else:
                            maxd["money"] = None
            return mind, maxd
        return mind, maxd

    # ------------------------------------------------ blocks
    def charges_block(self, stmts, env, lit):
        """(minimum, maximum, env, lit) for a block, on
        copies — the caller decides what to commit."""
        env, lit = dict(env), dict(lit)
        mind, maxd = {}, {}

        def absorb(a, b):
            _add_min(mind, a)
            _add_max(maxd, b)

        for s in stmts:
            kind = s[0]
            if kind == "let":
                a, b = self.charge_expr(s[2], env, lit)
                absorb(a, b)
                env[s[1]] = self.helper.infer(s[2], env)
                v = _fold(s[2], lit)
                if v is _UNK:
                    lit.pop(s[1], None)
                else:
                    lit[s[1]] = v
            elif kind == "settarget":
                a, b = self.charge_expr(s[2], env, lit)
                absorb(a, b)
                if s[1][0] == "index":
                    a, b = self.charge_expr(s[1][2], env, lit)
                    absorb(a, b)
                if s[1][0] == "var":
                    env[s[1][1]] = self.helper.infer(s[2], env)
                    v = _fold(s[2], lit)
                    if v is _UNK:
                        lit.pop(s[1][1], None)
                    else:
                        lit[s[1][1]] = v
            elif kind in ("print", "check", "expr"):
                a, b = self.charge_expr(s[1], env, lit)
                absorb(a, b)
            elif kind == "return":
                if s[1] is not None:
                    a, b = self.charge_expr(s[1], env, lit)
                    absorb(a, b)
                break
            elif kind == "atomic":
                # not priced (see the audit's head note): the
                # block's shapes still flow, and any capability
                # it could charge loses its provable maximum
                a, b, env, lit = self.charges_block(
                    s[1], env, lit)
                for cap in set(a) | set(b):
                    maxd[cap] = None
            elif kind == "if":
                a, b = self.charge_expr(s[1], env, lit)
                absorb(a, b)
                live = _lit_truthy(s[1])
                if live is not None:
                    a, b, env, lit = self.charges_block(
                        s[2] if live else (s[3] or []), env, lit)
                    absorb(a, b)
                else:
                    ta, tb, tenv, tlit = self.charges_block(
                        s[2], env, lit)
                    ea, eb, eenv, elit = self.charges_block(
                        s[3] or [], env, lit)
                    for cap in set(ta) | set(ea):
                        mind[cap] = mind.get(cap, 0) + min(
                            ta.get(cap, 0), ea.get(cap, 0))
                    for cap in set(tb) | set(eb):
                        tv, ev = _maxval(tb, cap), _maxval(eb, cap)
                        maxd[cap] = None if tv is None \
                            or ev is None else max(tv, ev)
                    merged = {}
                    for n in set(tenv) | set(eenv):
                        if tenv.get(n) is not None \
                                and tenv.get(n) == eenv.get(n):
                            merged[n] = tenv[n]
                    env = merged
                    lit = {n: v for n, v in tlit.items()
                           if elit.get(n, _UNK) == v}
            elif kind == "while":
                n, a, b, benv, blit = self._while_charges(
                    s, env, lit)
                absorb(a, b)
                if n is not None and n > 0:
                    merged = {}
                    for nm in set(env) | set(benv):
                        if env.get(nm) is not None \
                                and env.get(nm) == benv.get(nm):
                            merged[nm] = env[nm]
                    env = merged
                    lit = blit
                elif n is None:
                    merged = {}
                    for nm in set(env) | set(benv):
                        if env.get(nm) is not None \
                                and env.get(nm) == benv.get(nm):
                            merged[nm] = env[nm]
                    env = merged
            elif kind == "for":
                a, b = self.charge_expr(s[2], env, lit)
                absorb(a, b)
                count = self._for_count(s[2], lit)
                benv = dict(env)
                benv[s[1]] = None
                blit = dict(lit)
                blit.pop(s[1], None)
                a, b, benv, _ = self.charges_block(
                    s[3], benv, blit)
                if count is not None:
                    _add_min(mind, a, count)
                    _add_max(maxd, b, count)
                    if count > 0:
                        merged = {}
                        for nm in set(env) | set(benv):
                            if env.get(nm) is not None \
                                    and env.get(nm) == benv.get(nm):
                                merged[nm] = env[nm]
                        env = merged
                else:
                    for cap in set(a) | set(b):
                        maxd[cap] = None
                    merged = {}
                    for nm in set(env) | set(benv):
                        if env.get(nm) is not None \
                                and env.get(nm) == benv.get(nm):
                            merged[nm] = env[nm]
                    env = merged
            elif kind == "module":
                a, b, env, lit = self.charges_block(
                    s[3], env, lit)
                absorb(a, b)
            # fn / example / shape / grant / budget / retain:
            # no main-run charges counted here (see head note)
        return mind, maxd, env, lit

    def _for_count(self, e, lit):
        v = _fold(e, lit)
        if isinstance(v, list):
            return len(v)
        if isinstance(v, str):
            return len(v)
        if e[0] == "call" and e[1][0] == "var":
            name = e[1][1]
            if name == "range" and name not in self.user_fns:
                vals = [_fold(a, lit) for a in e[2]]
                if all(_is_num(x) and float(x).is_integer()
                       for x in vals) and 1 <= len(vals) <= 3:
                    try:
                        return len(range(*[int(x) for x in vals]))
                    except Exception:
                        return None
            if name == "tabulate" and name not in self.user_fns \
                    and e[2]:
                v = _fold(e[2][0], lit)
                if _is_num(v) and float(v).is_integer() and v >= 0:
                    return int(v)
        return None

    def _while_charges(self, s, env, lit):
        """(iterations or None, min, max, body env, body lit).
        The counted-counter pattern: a name bound to a whole
        literal, compared against a whole literal, advanced
        by exactly one whole literal step at the body's top
        level and assigned nowhere else in the body."""
        cond, body = s[1], s[2]
        ca, cb = self.charge_expr(cond, env, lit)
        ba, bb, benv, blit = self.charges_block(body, env, lit)
        n = None
        var, bound, inc = None, None, None
        if cond[0] == "binop" and cond[1] in ("<", "<=", ">", ">="):
            op = cond[1]
            for var_e, bound_e, flip in (
                    (cond[2], cond[3], False),
                    (cond[3], cond[2], True)):
                if var_e[0] == "var":
                    var = var_e[1]
                    bound = _fold(bound_e, lit)
                    if flip:
                        op = {"<": ">", "<=": ">=", ">": "<",
                              ">=": "<="}[op]
                    break
        init = lit.get(var, _UNK) if var else _UNK
        if var and _is_num(init) and _is_num(bound) \
                and float(init).is_integer() \
                and float(bound).is_integer() \
                and _count_assigns(body, var) == 1:
            for st in body:
                if st[0] == "settarget" and st[1][0] == "var" \
                        and st[1][1] == var and st[2][0] == "binop" \
                        and st[2][1] in ("+", "-"):
                    v = st[2]
                    step = None
                    if v[2][0] == "var" and v[2][1] == var:
                        step = _fold(v[3], lit)
                    elif v[3][0] == "var" and v[3][1] == var \
                            and v[1] == "+":
                        step = _fold(v[2], lit)
                    if _is_num(step) and float(step).is_integer() \
                            and step != 0:
                        inc = int(step) if v[1] == "+" else -int(step)
                    break
        if inc:
            i0, k = int(init), int(bound)
            if op in ("<", "<=") and inc > 0:
                if op == "<":
                    n = max(0, -(-(k - i0) // inc)) if k > i0 else 0
                else:
                    n = (k - i0) // inc + 1 if i0 <= k else 0
            elif op in (">", ">=") and inc < 0:
                d = -inc
                if op == ">":
                    n = max(0, -(-(i0 - k) // d)) if i0 > k else 0
                else:
                    n = (i0 - k) // d + 1 if i0 >= k else 0
        mind, maxd = {}, {}
        if n is not None:
            _add_min(mind, ca)
            _add_min(mind, ba, n)
            _add_max(maxd, ca, n + 1)
            _add_max(maxd, bb, n)
            _add_min(mind, ca, n)  # condition: n more evaluations
            if var:
                blit[var] = int(init) + n * inc
            return n, mind, maxd, benv, blit
        # unknown count: the body may never run (minimum 0);
        # the condition is judged at least once; anything the
        # body or condition could charge loses its maximum
        _add_min(mind, ca)
        maxd = {}
        for cap in set(ca) | set(cb) | set(ba) | set(bb):
            maxd[cap] = None
        return None, mind, maxd, benv, blit

    # ------------------------------------------------ the run
    def run(self):
        env, lit = {}, {}
        cum_min, cum_max = {}, {}
        active = {}
        faulted = set()
        for s in self.program:
            kind = s[0]
            if kind == "budget":
                v = _fold(s[2], lit)
                if _is_num(v):
                    active[s[1]] = v
                continue
            if kind in ("fn", "shape", "grant", "example",
                        "retain"):
                continue
            mind, maxd, env, lit = self.charges_block(
                [s], env, lit)
            _add_min(cum_min, mind)
            _add_max(cum_max, maxd)
            for cap, limit in active.items():
                if cap in faulted:
                    continue
                if cum_min.get(cap, 0) > limit:
                    faulted.add(cap)
                    total = cum_min[cap]
                    self._fault(
                        f"BUDGET EXCEEDED: the program declared "
                        f"'budget {cap} {eri3.fmt(limit)}' but "
                        f"tried to reach {eri3.fmt(total)} "
                        f"(caught before the run; the checker "
                        f"counted only the charges it can prove "
                        f"— straight-line charges and "
                        f"literal-bound loops outside atomic "
                        f"blocks, at least {eri3.fmt(total)} in "
                        f"all — so the counted charges alone "
                        f"pass the declared budget on every "
                        f"path the checker could not count)")
        proofs = []
        for cap, limit in active.items():
            mx = _maxval(cum_max, cap)
            if mx is not None and mx <= limit:
                proofs.append((cap, limit, mx))
        return self.faults, proofs


# ---------------------------------------------------------------- retain audit
# Stone #37 (v1.27): retain rules in combination (#33's rule,
# judged deeper). Three combinations are static facts:
#   * two DIFFERENT literal rules declared in one program —
#     testimony can segment under only one; the runtime
#     faults a change once segmentation has begun, and two
#     written declarations are the checker's to judge now;
#   * a rule in a program that never calls serve() —
#     retention engages only where a declared rule AND
#     receipts kept AND serve actually binding meet, so the
#     rule can never take effect;
#   * a rule whose serve is bounded at 0 requests (a literal
#     `budget serve 0`, or every serve() call carrying a
#     literal limit of 0) — the server can serve nothing, so
#     retention can never engage.
# Identical re-declarations are not a conflict (the runtime
# accepts them before segmentation, and so does this audit).
# A rule the audit cannot fold, in a program that serves, is
# the runtime's to judge in #33's words, as before.

def _walk_all_stmts(stmts):
    for s in stmts:
        if not isinstance(s, tuple) or not s:
            continue
        yield s
        kind = s[0]
        if kind == "atomic":
            yield from _walk_all_stmts(s[1])
        elif kind == "if":
            yield from _walk_all_stmts(s[2])
            if s[3]:
                yield from _walk_all_stmts(s[3])
        elif kind in ("while", "for"):
            yield from _walk_all_stmts(s[-1])
        elif kind == "example":
            yield from _walk_all_stmts(s[2])
        elif kind == "fn":
            yield from _walk_all_stmts(s[5])
        elif kind == "module":
            yield from _walk_all_stmts(s[3])
            for e in s[4]:
                yield from _walk_all_stmts(e[2])


def _walk_all_exprs(node):
    if isinstance(node, tuple):
        yield node
        for x in node:
            yield from _walk_all_exprs(x)
    elif isinstance(node, list):
        for x in node:
            yield from _walk_all_exprs(x)


def _retain_audit(program, scan):
    faults, proofs = [], []
    seen = set()

    def fault(msg):
        if msg not in seen:
            seen.add(msg)
            faults.append(("retain", msg))

    lit = {}
    for s in program:
        if s[0] == "let":
            v = _fold(s[2], lit)
            if v is _UNK:
                lit.pop(s[1], None)
            else:
                lit[s[1]] = v
    retains = []
    serve_calls = []
    serve_budget = _UNK
    for s in _walk_all_stmts(program):
        if s[0] == "retain":
            retains.append((_fold(s[1], lit), _fold(s[2], lit), s))
        elif s[0] == "budget" and s[1] == "serve":
            serve_budget = _fold(s[2], lit)
    for node in _walk_all_exprs(program):
        if node and node[0] == "call" and node[1][0] == "var" \
                and node[1][1] == "serve" \
                and "serve" not in scan.fns:
            serve_calls.append(node)
    if not retains:
        return faults, proofs
    known = {(a, b) for a, b, _ in retains
             if _is_num(a) and _is_num(b)}
    if len(known) > 1:
        rules = sorted(known)
        (s1, w1), (s2, w2) = rules[0], rules[-1]
        fault(f"RETAIN BROKEN: the program declares two "
              f"retention rules — 'retain segment "
              f"{eri3.fmt(s1)} window {eri3.fmt(w1)}' and "
              f"'retain segment {eri3.fmt(s2)} window "
              f"{eri3.fmt(w2)}' — testimony can segment under "
              f"only one rule, and the retention rule cannot "
              f"change mid-run (caught before the run; the "
              f"checker assumed both declarations can "
              f"execute, because both are written in the "
              f"program)")
        return faults, proofs
    rule_txt = None
    if known:
        (sv, wv), = [tuple(known)[0]] if len(known) == 1 \
            else [(None, None)]
        rule_txt = (f"retain segment {eri3.fmt(sv)} window "
                    f"{eri3.fmt(wv)}")
    if not serve_calls:
        where = f"'{rule_txt}'" if rule_txt else "a retain rule"
        fault(f"RETAIN BROKEN: {where} is declared, but the "
              f"program never calls serve() — retention "
              f"engages only in a serving run (a declared "
              f"rule, receipts kept, and serve actually "
              f"binding), so this rule can never take effect "
              f"(caught before the run)")
        return faults, proofs
    # the serve bound, where one is written down
    caps = []
    if _is_num(serve_budget):
        caps.append(serve_budget)
    limits = []
    for c in serve_calls:
        if len(c[2]) == 3:
            v = _fold(c[2][2], lit)
            if _is_num(v):
                limits.append(v)
    if limits and len(limits) == len(
            [c for c in serve_calls if len(c[2]) == 3]):
        caps.append(min(limits))
    cap = min(caps) if caps else None
    if cap is not None and cap <= 0:
        fault(f"RETAIN BROKEN: '{rule_txt}' is declared, but "
              f"the program's serve is bounded at "
              f"{eri3.fmt(cap)} request(s) — a server that "
              f"can serve nothing seals no testimony for "
              f"retention to hold (caught before the run; "
              f"the checker counted only serve's own written "
              f"bound)" if rule_txt else
              f"RETAIN BROKEN: a retain rule is declared, but "
              f"the program's serve is bounded at "
              f"{eri3.fmt(cap)} request(s) — a server that "
              f"can serve nothing seals no testimony for "
              f"retention to hold (caught before the run)")
        return faults, proofs
    if known and cap is not None:
        (sv, wv), = [tuple(known)[0]]
        proofs.append(
            f"serve is bounded at {eri3.fmt(cap)} request(s); "
            f"serve's own testimony is at least "
            f"{eri3.fmt(cap + 2)} entries (listening, one per "
            f"request, stopped) against '{rule_txt}' — the "
            f"handler's own receipts are the runtime's to "
            f"count")
    return faults, proofs


# ---------------------------------------------------------------- checks
def _grant_order_faults(program, scan):
    """The grant-order audit (v1.24, stone #34). Grants take
    effect IN ORDER at the top level — stone #20's rule: a
    power is judged under the grants in force when it RUNS,
    and a lazy value under those in force when it RENDERS.
    The old audit collected grants from anywhere in any
    order, so it passed a program whose eager top-level
    pay() stood above its 'grant money' — and the runtime
    then denied it: a checker/runtime disagreement on a
    statically-checkable fact. This audit walks the top
    level in order and faults an EAGER gated call that
    precedes its grant. Calls inside function bodies and
    inside lazy expressions are deferred — they are judged
    against every top-level grant, as they always were,
    because when they run is the program's own business."""
    faults = []
    seen = set()

    def expr(e):
        if not isinstance(e, tuple) or not e:
            return
        if e[0] == "lazy":
            return  # deferred: judged at render time
        if e[0] == "call" and e[1][0] == "var":
            name = e[1][1]
            if name in GATED and name not in scan.fns:
                for cap in GATED[name]:
                    if cap not in seen and cap in scan.grants:
                        faults.append(("grant",
                            f"{name}() uses the '{cap}' "
                            f"power before the program "
                            f"grants it — grants take "
                            f"effect in order at the top "
                            f"level; move 'grant {cap}' "
                            f"above this line"))
        for x in e[1:]:
            if isinstance(x, tuple):
                expr(x)
            elif isinstance(x, list):
                for y in x:
                    if isinstance(y, tuple):
                        expr(y)
                    elif isinstance(y, list):
                        for z in y:
                            if isinstance(z, tuple):
                                expr(z)

    def stmt(s):
        kind = s[0]
        if kind == "grant":
            seen.update(s[1])
        elif kind == "fn" or kind == "example":
            return  # deferred bodies: judged when they run
        elif kind == "module":
            for x in s[3]:
                stmt(x)
        elif kind == "atomic":
            for x in s[1]:
                stmt(x)
        elif kind == "if":
            expr(s[1])
            for x in s[2]:
                stmt(x)
            if s[3]:
                for x in s[3]:
                    stmt(x)
        elif kind == "while":
            expr(s[1])
            for x in s[2]:
                stmt(x)
        elif kind == "for":
            expr(s[2])
            for x in s[3]:
                stmt(x)
        elif kind in ("let", "print", "check", "expr"):
            expr(s[2] if kind == "let" else s[1])
        elif kind == "settarget":
            expr(s[1])
            expr(s[2])
        elif kind == "return":
            if s[1] is not None:
                expr(s[1])
        elif kind in ("budget", "retain"):
            expr(s[2] if kind == "budget" else s[1])
            if kind == "retain":
                expr(s[2])

    for s in program:
        stmt(s)
    return faults


# ---------------------------------------------------------------- parallel audit
# Structured concurrency (SPEC §13), judged pre-run:
#   * every construct refused in a branch BY NAME — the live
#     verbs (serve, the ws_* channels, http_fetch/fetch/probe/
#     sync, now, halt, alert), deferred observation (lazy,
#     tabulate), and the declarations that would rewrite the
#     block's own rules (atomic, retain, budget, a nested
#     parallel) — faults here, kind 'parallel', in the
#     runtime's own words (eri3._parallel_branch_offence is
#     the shared walk; a grant in a branch is the grant
#     audit's fault, kind 'grant', as for any buried grant);
#   * the budget partition, where it is literal: a branch
#     whose PROVABLE MINIMUM charges (the budget audit's
#     counting) exceed its equal share of a literally declared
#     budget faults BUDGET EXCEEDED here, naming the branch.
#     The static share is computed against the full declared
#     limit — the runtime partitions what REMAINS at block
#     entry, which is never more, so a branch that provably
#     exceeds the full-limit share exceeds every partition.
# The audit walks function bodies defined anywhere in the
# program for the by-name refusals (a refused verb written in
# a branch is refused however the branch is reached); the
# partition proof judges only parallel blocks in the
# program's top-level flow, where the literal budgets in
# force are known in order — a parallel block inside a
# function is the runtime partition's to judge.

def _parallel_nodes(node, out, in_fn=False):
    """Collect (parallel node, in_fn) pairs under node."""
    if isinstance(node, list):
        for x in node:
            _parallel_nodes(x, out, in_fn)
        return
    if not isinstance(node, tuple) or not node:
        return
    if node[0] == "fn":
        for x in node[5]:
            _parallel_nodes(x, out, True)
        for x in node[1:5]:
            _parallel_nodes(x, out, in_fn)
        return
    if node[0] == "parallel":
        out.append((node, in_fn))
    for x in node:
        _parallel_nodes(x, out, in_fn)


def _parallel_audit(program, scan):
    faults = []
    seen = set()

    def fault(kind, msg):
        if msg not in seen:
            seen.add(msg)
            faults.append((kind, msg))

    nodes = []
    _parallel_nodes(program, nodes)
    for node, _in_fn in nodes:
        for i, branch in enumerate(node[1], 1):
            off = eri3._parallel_branch_offence(branch)
            if off is not None:
                name, reason = off
                if name != "grant":
                    # a grant in a branch is the grant audit's
                    # fault (kind 'grant'), as for any buried grant
                    fault("parallel",
                          f"PARALLEL REFUSED: '{name}' cannot "
                          f"run inside branch {i} of a parallel "
                          f"block — {reason} (caught before "
                          f"the run)")
    # the literal partition proof, top-level flow only
    lit, budgets = {}, {}
    audit = _BudgetAudit(program, scan)
    for s in program:
        kind = s[0]
        if kind == "budget":
            v = _fold(s[2], lit)
            if _is_num(v):
                budgets[s[1]] = v
            continue
        if kind == "let":
            v = _fold(s[2], lit)
            if v is _UNK:
                lit.pop(s[1], None)
            else:
                lit[s[1]] = v
        if kind == "fn":
            continue
        found = []
        _parallel_nodes([s], found)
        for node, in_fn in found:
            if in_fn:
                continue
            n = len(node[1])
            for cap, limit in budgets.items():
                share = limit // n
                for i, branch in enumerate(node[1], 1):
                    mind, _, _, _ = audit.charges_block(
                        branch, {}, {})
                    if mind.get(cap, 0) > share:
                        fault("budget",
                              f"BUDGET EXCEEDED: branch {i} of "
                              f"a parallel block would try to "
                              f"reach at least "
                              f"{eri3.fmt(mind[cap])} against "
                              f"'budget {cap} "
                              f"{eri3.fmt(limit)}' — its "
                              f"partition of the budget is "
                              f"{eri3.fmt(share)}, and an "
                              f"unspent partition does not "
                              f"flow to sibling branches "
                              f"(caught before the run; the "
                              f"runtime partitions what "
                              f"remains at block entry, never "
                              f"more than the declared limit)")
    return faults


# ------------------------------------------------------- host audit
# The declared host bridge (SPEC §14), judged pre-run, kind
# 'host' (a NEW fault kind, additive: no existing program's
# verdict changes, since no existing program calls host_call).
# Every host_call in the program is validated against the host
# manifest the checker was given (the sidecar
# '<program>.host.json', or --host-manifest): a program that
# calls the host with NO manifest is refused by name; an
# undeclared function is refused by name; the argument count
# is judged always, and argument shapes are judged where the
# argument is a literal (mirroring how shape/tensor faults are
# judged — a computed argument is the runtime's to judge).
# A user function named host_call shadows the bridge, exactly
# as it shadows any builtin.

_HOST_LIT_SHAPES = {"num": "number", "str": "text",
                     "bool": "bool", "list": "list",
                     "record": "record", "shape_make": "record"}


def _host_audit(program, scan, manifest, manifest_src,
                manifest_error):
    faults = []
    seen = set()

    def fault(msg):
        if msg not in seen:
            seen.add(msg)
            faults.append(("host", msg))

    if "host_call" in scan.fns:
        return faults
    calls = []
    for e in _walk_all_exprs(program):
        if e[0] == "call" and len(e) >= 3 \
                and isinstance(e[1], tuple) \
                and e[1][0] == "var" and e[1][1] == "host_call":
            calls.append(e)
    if not calls:
        return faults
    if manifest_error is not None:
        fault(manifest_error)
        return faults
    if manifest is None:
        names = sorted({e[2][0][1] for e in calls
                        if e[2] and e[2][0][0] == "str"})
        named = (f" ('{names[0]}')" if names else "")
        fault(f"HOST REFUSED: host_call{named} but the program "
              f"has no host manifest — declare every host "
              f"function in a sidecar '<program>.host.json' (or "
              f"pass --host-manifest PATH); an undeclared host "
              f"function is never called (caught before the run)")
        return faults
    src = manifest_src or "the host manifest"
    for e in calls:
        args = e[2]
        if not args or args[0][0] != "str":
            fault("HOST REFUSED: host_call's first argument "
                  "must be a literal host function name — the "
                  "checker judges declarations by name, so a "
                  "computed name cannot be checked (caught "
                  "before the run)")
            continue
        name = args[0][1]
        decl = manifest.get(name)
        if decl is None:
            fault(f"HOST REFUSED: host function '{name}' is "
                  f"not declared in the host manifest ({src}) "
                  f"— declared: "
                  f"{', '.join(sorted(manifest)) or '(none)'} "
                  f"(caught before the run)")
            continue
        rest = args[1:]
        if len(rest) != len(decl["args"]):
            fault(f"HOST REFUSED: host function '{name}' "
                  f"takes {len(decl['args'])} argument(s) per "
                  f"the manifest ({src}), got {len(rest)} "
                  f"(caught before the run)")
            continue
        for i, (a, shape) in enumerate(zip(rest, decl["args"]), 1):
            lit = _HOST_LIT_SHAPES.get(a[0])
            if lit is not None and shape != "anything" \
                    and lit != shape:
                fault(f"HOST REFUSED: host function '{name}' "
                      f"argument {i} must be {shape} per the "
                      f"manifest ({src}), got the literal "
                      f"{lit} (caught before the run)")
    return faults


# ------------------------------------------------------- hand audit
# The testified hand (SPEC 15), judged pre-run, kind 'hand' (a NEW
# fault kind, additive). Policy declarations are collected from the
# top level; literal hand_run argv is judged against them.
#
# STATIC-JUDGEMENT BOUNDARY: the checker touches no filesystem, so
# containment here is TEXTUAL, not eri3's runtime judgement. eri3
# realpaths its subject (resolving ".." AND symlinks, against the
# live filesystem) before applying _hand_prefix; a static audit can
# honestly do only the textual half of that: literal paths are
# canonicalized with normpath (which resolves "." / ".." / duplicate
# separators in the spelling) and the SAME _hand_prefix rule is
# applied to the result. Two consequences, both deliberate:
#   * a judgement is only made when root and candidate share an
#     anchor — both absolute, or both relative (a relative token
#     resolved against the literal/default cwd under a relative
#     root shares the root's unknown runtime anchor, so the anchor
#     cancels). An absolute token under a relative root (or the
#     reverse) cannot be judged statically: the audit stays silent
#     rather than fault spuriously, and a non-literal cwd likewise
#     leaves relative tokens unjudged (absolute tokens are still
#     judged — the cwd does not move them).
#   * symlinks are invisible to the checker: a textually-inside
#     path may still resolve outside at runtime, and eri3's
#     realpath judgement — the runtime's, by name, pre-execution —
#     remains the final authority. The audit faults only what the
#     literal spelling PROVES outside under normpath.
def _hand_prefix(root):
    """The prefix every path strictly inside `root` carries —
    eri3's corrected rule, mirrored exactly (G2): stripping
    trailing separators first makes "/" yield "/" itself, so a
    whole-filesystem root contains every canonical absolute path,
    while "/a/b" still yields "/a/b/", so "/a/bc" is NOT inside
    "/a/b". Applied here to normpath-canonicalized literals."""
    return root.rstrip(os.sep) + os.sep


def _hand_static_inside(path, root):
    """Tri-state textual containment of normpath'd literals:
    True/False when the judgement can be made statically, None
    when root and path are anchored differently (one absolute,
    one relative) and no honest static judgement exists."""
    if os.path.isabs(path) != os.path.isabs(root):
        return None
    if path == root:
        return True
    if root == ".":
        # the anchor itself: everything anchored here is inside
        # except a path whose spelling climbs above it
        return not (path == ".." or path.startswith(".." + os.sep))
    return path.startswith(_hand_prefix(root))


def _hand_audit(program, scan):
    faults = []
    seen = set()
    def fault(msg):
        if msg not in seen:
            seen.add(msg); faults.append(("hand", msg))
    roots = []; allows = []
    for st in program:
        if isinstance(st, tuple) and st and st[0] == "hand":
            if st[1] == "root" and st[2][0] == "str": roots.append(st[2][1])
            if st[1] == "allow" and st[2][0] == "str": allows.append(st[2][1])
            if st[1] == "timeout" and st[2][0] == "num":
                tv = st[2][1]
                if not float(tv).is_integer() or tv < 1 or tv > 600:
                    fault("HAND REFUSED: 'hand timeout' must be a whole number of seconds, 1 to 600 (refused by program policy, caught before the run)")
    calls = []
    for e in _walk_all_exprs(program):
        if e[0] == "call" and len(e) >= 3 and isinstance(e[1], tuple) and e[1][0] == "var" and e[1][1] in ("hand_run", "hand_spawn"):
            calls.append(e)
    if not calls: return faults
    for e in calls:
        if e[1][1] == "hand_spawn":
            fault("HAND REFUSED: hand_spawn is excluded by name (SPEC section 15) - detached/async spawn has no completion testimony; only synchronous hand_run is offered (caught before the run)")
    runs = [e for e in calls if e[1][1] == "hand_run"]
    if runs and "hand_run" not in scan.fns:
        if not roots:
            fault('HAND REFUSED: hand_run but the program declares no hand root - the hand has no root to be bounded by (refused by program policy, caught before the run)')
        if not allows:
            fault('HAND REFUSED: hand_run but the program declares no hand allow - no command is allowed (refused by program policy, caught before the run)')
        for e in runs:
            if not e[2] or e[2][0][0] != "list": continue
            items = e[2][0][1]
            if not items or items[0][0] != "str": continue
            cmd = items[0][1]
            if allows and cmd not in allows:
                fault(f"HAND REFUSED: hand_run '{cmd}' is not allowed - the program policy allows: {', '.join(allows)} (refused by program policy, caught before the run; nothing executed)")
            if roots:
                # textual canonicalization only — no realpath, no
                # filesystem (see the boundary note above)
                root = os.path.normpath(roots[0])
                cwd = root
                cwd_known = True
                if len(e[2]) >= 2:
                    if e[2][1][0] == "str":
                        cand = e[2][1][1]
                        cwd = os.path.normpath(cand if os.path.isabs(cand) else os.path.join(root, cand))
                    else:
                        cwd_known = False
                toks = list(items[1:])
                if len(e[2]) >= 3 and e[2][2][0] == "str":
                    toks.append(e[2][2])
                for tok_e in toks:
                    if tok_e[0] != "str": continue
                    tok = tok_e[1]
                    if "/" in tok or tok in (".", ".."):
                        if os.path.isabs(tok):
                            cand = os.path.normpath(tok)
                        elif cwd_known:
                            cand = os.path.normpath(os.path.join(cwd, tok))
                        else:
                            continue
                        if _hand_static_inside(cand, root) is False:
                            fault(f"HAND REFUSED: hand argument '{tok}' resolves outside the hand root {root} (refused by program policy, caught before the run; nothing executed)")
    return faults

# --------------------------------------------------- session audit
# Testified sessions (SPEC 20), judged pre-run under the hand's
# kind 'hand' (sessions ride grant hand; the fault name is
# SESSION REFUSED). The session's policy IS the hand's policy,
# so session_open's literal argv is judged exactly as
# hand_run's is — same declarations, same textual-containment
# boundary as the hand audit above — and the `session`
# declarations' literal values are judged against their ranges.

def _session_audit(program, scan):
    faults = []
    seen = set()
    def fault(msg):
        if msg not in seen:
            seen.add(msg); faults.append(("hand", msg))
    for st in program:
        if isinstance(st, tuple) and st and st[0] == "session" \
                and st[2][0] == "num":
            v = st[2][1]
            if st[1] == "max" and (not float(v).is_integer() or v < 1):
                fault("SESSION REFUSED: 'session max' must be a whole number of interactions, 1 or more (refused by program policy, caught before the run)")
            if st[1] == "lifetime" and (not float(v).is_integer() or v < 1 or v > 86400):
                fault("SESSION REFUSED: 'session lifetime' must be a whole number of seconds, 1 to 86400 (refused by program policy, caught before the run)")
            if st[1] == "idle" and (not float(v).is_integer() or v < 10 or v > 60000):
                fault("SESSION REFUSED: 'session idle' must be a whole number of milliseconds, 10 to 60000 (refused by program policy, caught before the run)")
    opens = []
    for e in _walk_all_exprs(program):
        if e[0] == "call" and len(e) >= 3 and isinstance(e[1], tuple) and e[1][0] == "var" and e[1][1] == "session_open":
            opens.append(e)
    if not opens or "session_open" in scan.fns: return faults
    roots = []; allows = []
    for st in program:
        if isinstance(st, tuple) and st and st[0] == "hand":
            if st[1] == "root" and st[2][0] == "str": roots.append(st[2][1])
            if st[1] == "allow" and st[2][0] == "str": allows.append(st[2][1])
    if not roots:
        fault('SESSION REFUSED: session_open but the program declares no hand root - the hand has no root to be bounded by (refused by program policy, caught before the run)')
    if not allows:
        fault('SESSION REFUSED: session_open but the program declares no hand allow - no command is allowed (refused by program policy, caught before the run)')
    for e in opens:
        if not e[2] or e[2][0][0] != "list": continue
        items = e[2][0][1]
        if not items or items[0][0] != "str": continue
        cmd = items[0][1]
        if allows and cmd not in allows:
            fault(f"SESSION REFUSED: session_open '{cmd}' is not allowed - the program policy allows: {', '.join(allows)} (refused by program policy, caught before the run; nothing executed)")
        if roots:
            root = os.path.normpath(roots[0])
            cwd = root
            cwd_known = True
            if len(e[2]) >= 2:
                if e[2][1][0] == "str":
                    cand = e[2][1][1]
                    cwd = os.path.normpath(cand if os.path.isabs(cand) else os.path.join(root, cand))
                else:
                    cwd_known = False
            for tok_e in items[1:]:
                if tok_e[0] != "str": continue
                tok = tok_e[1]
                if "/" in tok or tok in (".", ".."):
                    if os.path.isabs(tok):
                        cand = os.path.normpath(tok)
                    elif cwd_known:
                        cand = os.path.normpath(os.path.join(cwd, tok))
                    else:
                        continue
                    if _hand_static_inside(cand, root) is False:
                        fault(f"SESSION REFUSED: session argument '{tok}' resolves outside the hand root {root} (refused by program policy, caught before the run; nothing executed)")
    return faults

# ------------------------------------------------------- bridge audit
# The testified engine bridge (SPEC 16), judged pre-run, kind
# 'bridge' (a NEW fault kind, additive). Policy declarations are
# collected from the top level; literal bridge_run engine names are
# judged against them. The checker touches no filesystem and hashes
# nothing: engine identity, input/output hashes and containment on
# canonical paths are the runtime's judgements, by name,
# pre-execution (the §15 static-judgement boundary, mirrored).

def _bridge_audit(program, scan):
    faults = []
    seen = set()
    def fault(msg):
        if msg not in seen:
            seen.add(msg); faults.append(("bridge", msg))
    roots = []; engines = {}
    for st in program:
        if isinstance(st, tuple) and st and st[0] == "bridge":
            if st[1] == "root" and st[2][0] == "str": roots.append(st[2][1])
            if st[1] == "engine" and st[2][0] == "str" and st[3][0] == "str":
                engines[st[2][1]] = st[3][1]
            if st[1] == "excerpt":
                if st[2][0] == "num":
                    v = st[2][1]
                    if not float(v).is_integer() or v < 0 or v > 200:
                        fault("BRIDGE REFUSED: 'bridge excerpt' must be a whole number of characters, 0 to 200 (caught before the run)")
                elif st[2][0] != "str":
                    pass
    if engines and not roots:
        fault("BRIDGE REFUSED: bridge engines are declared but the program declares no bridge root - the bridge has no root to be bounded by (refused by program policy, caught before the run)")
    calls = []
    for e in _walk_all_exprs(program):
        if e[0] == "call" and len(e) >= 3 and isinstance(e[1], tuple) and e[1][0] == "var" and e[1][1] == "bridge_run":
            calls.append(e)
    if not calls: return faults
    if "bridge_run" in scan.fns: return faults
    if not roots:
        fault("BRIDGE REFUSED: bridge_run but the program declares no bridge root - the bridge has no root to be bounded by (refused by program policy, caught before the run)")
    if not engines:
        fault("BRIDGE REFUSED: bridge_run but the program declares no bridge engine - no engine is declared (refused by program policy, caught before the run)")
    for e in calls:
        if not e[2]: continue
        name_e = e[2][0]
        if name_e[0] != "str":
            fault("BRIDGE REFUSED: bridge_run's engine name must be a literal - the checker judges declarations by name (caught before the run)")
            continue
        if engines and name_e[1] not in engines:
            fault(f"BRIDGE REFUSED: bridge_run engine '{name_e[1]}' is not declared - the program policy declares: {', '.join(sorted(engines))} (refused by program policy, caught before the run; nothing executed)")
    return faults

def static_check(program, host_manifest=None, host_src=None,
                 host_error=None):
    scan = Scan()
    for s in program:
        walk_stmt(s, scan, top=True)
    faults = []
    faults.extend(_grant_order_faults(program, scan))

    for builtin, cap in scan.power_calls:
        if cap not in scan.grants:
            faults.append(("grant",
                f"{builtin}() uses the '{cap}' power, but the program "
                f"never grants it — add 'grant {cap}' at the top"))
    for name, argc in scan.calls:
        if name in scan.fns:
            want = len(scan.fns[name][0])
            if argc != want:
                faults.append(("arity",
                    f"{name}() is called with {argc} argument(s), "
                    f"but it takes {want}"))
    seen = set()
    for name, in_ensures in scan.refs:
        if name in scan.defined:
            continue
        if name == "nothing":
            # WRITABILITY-006 item 6: the absence literal. A
            # reference to 'nothing' is always satisfied — the
            # variable when one is bound (then it is in
            # scan.defined anyway), the literal when none is.
            # The runtime resolves it the same way (eri3's
            # eval_expr), so check and run agree.
            continue
        if name == "result" and in_ensures:
            continue
        if name in seen:
            continue
        seen.add(name)
        close = difflib.get_close_matches(name, scan.defined, n=1)
        hint = f" (did you mean '{close[0]}'?)" if close else ""
        faults.append(("name", f"undefined name '{name}'{hint}"))
    for shape_name, keys in scan.makes:
        if shape_name not in scan.shapes:
            faults.append(("shape",
                f"'{shape_name}' is not a declared shape"))
            continue
        declared = scan.shapes[shape_name]
        for f in declared:
            if f not in keys:
                faults.append(("shape",
                    f"{shape_name} is missing its '{f}' field — "
                    f"shapes are complete or they don't exist"))
        for k in keys:
            if k not in declared:
                faults.append(("shape",
                    f"{shape_name} has no field called '{k}'"))
    # A UI program (v1.9: it defines the start/view contract) speaks
    # UI in its on_<event> names — those are screen handlers, not
    # resident handlers, and the resident audit leaves them to the
    # UI audit. A program is a resident or a screen in v1, not both.
    is_ui = "start" in scan.fns and "view" in scan.fns
    for name, (params, req, ens) in scan.fns.items():
        if name.startswith("on_") and not is_ui:
            if name not in RESIDENT_EVENTS:
                known = ", ".join(
                    f"{h}({p})" for h, (_, p) in
                    sorted(RESIDENT_EVENTS.items()))
                faults.append(("resident",
                    f"'{name}' looks like a resident handler, but "
                    f"Ola has no '{name[3:]}' event — the events "
                    f"are: {known}"))
            elif len(params) != 1:
                faults.append(("resident",
                    f"resident handler {name}() takes "
                    f"{len(params)} argument(s), but an event "
                    f"arrives as exactly one record — write it "
                    f"as {name}({RESIDENT_EVENTS[name][1]})"))
    for name, (params, req, ens) in scan.fns.items():
        for label, vow in (("requires", req), ("ensures", ens)):
            if vow is None:
                continue
            sub = Scan()
            walk_expr(vow, sub, in_ensures=(label == "ensures"))
            for ref, in_ens in sub.refs:
                allowed = (set(params) | set(scan.fns)
                           | ({"result"} if label == "ensures" else set()))
                if ref not in allowed and ref not in BUILTIN_NAMES:
                    faults.append(("vow",
                        f"{name}'s {label} mentions '{ref}', which is "
                        f"not one of its parameters"))
    faults.extend(scan.static_faults)
    faults.extend(_ui_audit(program, scan))
    faults.extend(_dom_audit(program, scan))
    faults.extend(_net_audit(program, scan))
    faults.extend(_tensor_audit(program, scan))
    # v1.27 (stone #37): budget proofs and retain-rule
    # interactions, judged from the same walk's facts
    budget_audit = _BudgetAudit(program, scan)
    bfaults, scan.budget_proofs = budget_audit.run()
    faults.extend(bfaults)
    rfaults, scan.deep_proofs = _retain_audit(program, scan)
    faults.extend(rfaults)
    faults.extend(_parallel_audit(program, scan))
    faults.extend(_host_audit(program, scan, host_manifest,
                              host_src, host_error))
    faults.extend(_hand_audit(program, scan))
    faults.extend(_session_audit(program, scan))
    faults.extend(_bridge_audit(program, scan))
    return scan, faults

# ------------------------------------------------------- solver proofs
# G5 (SPEC §10.1): a solver-backed proof fragment for vows —
# linear integer arithmetic, judged by Eri's own decision
# procedure (exact rational Fourier–Motzkin elimination plus
# integer branching; stdlib fractions only, no new dependency).
# The pass is ADDITIVE: it never adds or removes a fault, never
# changes the `ok` verdict, and never discharges a runtime vow —
# a PROVEN vow is still judged on every call by eri3.
from fractions import Fraction
from math import gcd as _gcd

FRAGMENT_NAME = "linear-integer-arithmetic-v1"
MOD_FRAGMENT_NAME = "presburger-modulo-v1"
_SOLVER_NODE_BUDGET = 4000


def _count_mod(node):
    """Count `%` binop occurrences in an AST (sub)tree — the
    §10.2 fragment needs two auxiliary variables per term."""
    if isinstance(node, (tuple, list)):
        total = 0
        if (isinstance(node, tuple) and len(node) == 4
                and node[0] == "binop" and node[1] == "%"):
            total += 1
        for part in node:
            total += _count_mod(part)
        return total
    return 0


class _SolverCtx:
    """§10.2 auxiliary-variable state for one proof attempt:
    total dimension, next free index, and the defining
    constraints of every modulo term converted so far."""

    def __init__(self, total, start):
        self.total = total
        self.next = start
        self.aux_cons = []
        self.residues = []       # (remainder index, divisor)

    def residue_systems(self, base):
        """One constraint system per residue assignment: each
        remainder variable pinned to each of its possible
        values in turn (the §10.2 case split — a quotient
        variable appears in exactly one defining equality, so
        with remainders pinned the remaining system is the
        §10.1 class). The assignment count is capped; past
        the cap the caller reports the solver bound."""
        import itertools
        total = 1
        for _, k in self.residues:
            total *= k
        if total > 1024:
            raise _SolverBound()
        systems = []
        for combo in itertools.product(
                *[range(k) for _, k in self.residues]):
            pins = []
            for (m_idx, _), r in zip(self.residues, combo):
                coeffs = [Fraction(0)] * self.total
                coeffs[m_idx] = Fraction(1)
                pins.append((tuple(coeffs), Fraction(-r), "=="))
            systems.append(list(base) + self.aux_cons + pins)
        return systems


class _OutOfFragment(Exception):
    """The vow (or body) uses a named exclusion of §10.1."""


class _SolverBound(Exception):
    """The integer search exceeded its node budget."""


def _lin_const(n, k):
    return ((Fraction(0),) * n, Fraction(k))


def _lin_var(n, i):
    c = [Fraction(0)] * n
    c[i] = Fraction(1)
    return (tuple(c), Fraction(0))


def _lin_is_const(a):
    return all(c == 0 for c in a[0])


def _lin_add(a, b, sign=1):
    return (tuple(x + sign * y for x, y in zip(a[0], b[0])),
            a[1] + sign * b[1])


def _lin_scale(a, k):
    k = Fraction(k)
    return (tuple(c * k for c in a[0]), a[1] * k)


def _lin_sub(a, b):
    return _lin_add(a, b, -1)


def _to_lin(e, env, n, ctx=None):
    """An AST expression as a linear form over n variables, or
    _OutOfFragment naming the exclusion that caught it. With a
    _SolverCtx, `%` terms are converted per SPEC §10.2."""
    kind = e[0]
    if kind == "num":
        v = e[1]
        if isinstance(v, float):
            raise _OutOfFragment(
                f"float literal {v} — the fragment is integer-only")
        return _lin_const(n, int(v))
    if kind == "var":
        if e[1] in env:
            return env[e[1]]
        raise _OutOfFragment(
            f"name '{e[1]}' is not one of the function's integer "
            f"parameters (or a straight-line local)")
    if kind == "neg":
        return _lin_scale(_to_lin(e[1], env, n, ctx), -1)
    if kind == "binop":
        op = e[1]
        if op in ("+", "-"):
            a = _to_lin(e[2], env, n, ctx)
            b = _to_lin(e[3], env, n, ctx)
            return _lin_add(a, b) if op == "+" else _lin_sub(a, b)
        if op == "*":
            a = _to_lin(e[2], env, n, ctx)
            b = _to_lin(e[3], env, n, ctx)
            if _lin_is_const(a):
                return _lin_scale(b, a[1])
            if _lin_is_const(b):
                return _lin_scale(a, b[1])
            raise _OutOfFragment(
                "non-linear term — a product of two non-constant "
                "expressions is outside the fragment")
        if op == "%":
            if ctx is None:
                raise _OutOfFragment(
                    "'%' is excluded — division and modulo are "
                    "outside the fragment in every form")
            div = e[3]
            if div[0] != "num" or isinstance(div[1], float):
                raise _OutOfFragment(
                    "modulo divisor is not an integer literal — "
                    "the presburger-modulo fragment requires a "
                    "positive integer literal divisor")
            k = int(div[1])
            if k < 1:
                raise _OutOfFragment(
                    f"modulo divisor {k} is not positive — the "
                    f"presburger-modulo fragment requires a "
                    f"positive integer literal divisor")
            lin = _to_lin(e[2], env, n, ctx)
            q_idx, m_idx = ctx.next, ctx.next + 1
            ctx.next += 2
            # L = k*q + m, 0 <= m <= k-1 (SPEC §10.2)
            coeffs = list(lin[0])
            coeffs[q_idx] = coeffs[q_idx] - k
            coeffs[m_idx] = coeffs[m_idx] - 1
            ctx.aux_cons.append((tuple(coeffs), lin[1], "=="))
            lo = [Fraction(0)] * ctx.total
            lo[m_idx] = Fraction(1)
            ctx.aux_cons.append((tuple(lo), Fraction(0), ">="))
            hi = [Fraction(0)] * ctx.total
            hi[m_idx] = Fraction(-1)
            ctx.aux_cons.append(
                (tuple(hi), Fraction(k - 1), ">="))
            ctx.residues.append((m_idx, k))
            return _lin_var(n, m_idx)
        if op == "/":
            raise _OutOfFragment(
                "'/' is excluded — division is outside the "
                "fragment in every form")
        raise _OutOfFragment(
            f"operator '{op}' is not linear arithmetic")
    if kind == "call":
        raise _OutOfFragment(
            "a function call — calls are outside the fragment")
    if kind == "index":
        raise _OutOfFragment(
            "indexing / field access — outside the fragment")
    if kind in ("str", "bool", "list", "record", "shape_make"):
        raise _OutOfFragment(
            f"a {kind} value used as arithmetic — the fragment "
            f"speaks only of integers")
    raise _OutOfFragment(
        f"expression form '{kind}' is outside the fragment")


_CMP_OPS = ("==", "!=", "<", "<=", ">", ">=")
_NEG_CMP = {"==": "!=", "!=": "==", "<": ">=", "<=": ">",
            ">": "<=", ">=": "<"}


def _cmp_atom(op, lin):
    """One comparison `lin OP 0` as a constraint (coeffs, const,
    op) with op in >=, >, ==, !=."""
    if op == "==":
        return (lin[0], lin[1], "==")
    if op == "!=":
        return (lin[0], lin[1], "!=")
    if op == ">=":
        return (lin[0], lin[1], ">=")
    if op == ">":
        return (lin[0], lin[1], ">")
    if op == "<=":
        return _cmp_atom(">=", _lin_scale(lin, -1))
    if op == "<":
        return _cmp_atom(">", _lin_scale(lin, -1))
    raise _OutOfFragment(f"operator '{op}' is not a comparison")


def _dnf(e, env, n, neg=False, ctx=None):
    """A vow formula as a DNF: a list of conjunctions, each a
    list of constraints. `neg=True` yields the DNF of the
    formula's negation (De Morgan, comparisons flipped)."""
    kind = e[0]
    if kind == "bool":
        val = e[1] != neg
        return [[]] if val else []
    if kind == "not":
        return _dnf(e[1], env, n, neg=not neg, ctx=ctx)
    if kind == "binop" and e[1] in ("and", "or"):
        is_and = (e[1] == "and") != neg
        left = _dnf(e[2], env, n, neg, ctx)
        right = _dnf(e[3], env, n, neg, ctx)
        if is_and:
            return [a + b for a in left for b in right]
        return left + right
    if kind == "binop" and e[1] in _CMP_OPS:
        op = _NEG_CMP[e[1]] if neg else e[1]
        lin = _lin_sub(_to_lin(e[2], env, n, ctx),
                       _to_lin(e[3], env, n, ctx))
        return [[_cmp_atom(op, lin)]]
    raise _OutOfFragment(
        "the vow is not a formula of comparisons joined by "
        "and/or/not — outside the fragment")


def _fm_solve(cons, n):
    """Exact rational feasibility + witness by Fourier–Motzkin
    elimination. cons: (coeffs, const, op), op in >=, >, ==,
    meaning coeffs·x + const OP 0. Returns [Fraction] or None."""
    cur = []
    for coeffs, const, op in cons:
        if op == "==":
            cur.append((coeffs, const, ">="))
            cur.append((tuple(-c for c in coeffs), -const, ">="))
        else:
            cur.append((coeffs, const, op))
    stages = []
    for i in range(n):
        stages.append(cur)
        pos = [c for c in cur if c[0][i] > 0]
        neg_ = [c for c in cur if c[0][i] < 0]
        nxt = [c for c in cur if c[0][i] == 0]
        for p in pos:
            for q in neg_:
                cp, cq = p[0][i], q[0][i]
                coeffs = tuple(q[0][j] * cp + p[0][j] * (-cq)
                               for j in range(n))
                const = q[1] * cp + p[1] * (-cq)
                strict = p[2] == ">" or q[2] == ">"
                nxt.append((coeffs, const, ">" if strict else ">="))
        cur = list(dict.fromkeys(nxt))
    for _, const, op in cur:
        if op == ">=" and const < 0:
            return None
        if op == ">" and const <= 0:
            return None
    vals = [Fraction(0)] * n
    for i in range(n - 1, -1, -1):
        lo = hi = None
        lo_strict = hi_strict = False
        for coeffs, const, op in stages[i]:
            cf = coeffs[i]
            if cf == 0:
                continue
            rest = const + sum(coeffs[j] * vals[j]
                               for j in range(i + 1, n))
            bound = -rest / cf
            if cf > 0:
                if lo is None or bound > lo:
                    lo, lo_strict = bound, op == ">"
                elif bound == lo and op == ">":
                    lo_strict = True
            else:
                if hi is None or bound < hi:
                    hi, hi_strict = bound, op == ">"
                elif bound == hi and op == ">":
                    hi_strict = True
        if lo is not None and hi is not None and lo > hi:
            return None
        vals[i] = _fm_pick(lo, lo_strict, hi, hi_strict)
    return vals


def _fm_pick(lo, lo_strict, hi, hi_strict):
    """Choose a value inside the bounds, preferring an integer
    whenever one fits — an integral witness is what the integer
    search wants, and preferring one keeps its branching rare."""
    from math import ceil, floor
    lo_int = hi_int = None
    if lo is not None:
        lo_int = floor(lo) + 1 if lo_strict else ceil(lo)
    if hi is not None:
        hi_int = ceil(hi) - 1 if hi_strict else floor(hi)
    if lo is not None and hi is not None:
        if lo_int <= hi_int:
            return Fraction(lo_int)
        return (lo + hi) / 2 if lo < hi else lo
    if lo is not None:
        return Fraction(lo_int)
    if hi is not None:
        return Fraction(hi_int)
    return Fraction(0)


def _int_solve(cons, n):
    """Exact integer feasibility + witness: the rational FM
    relaxation, then integer branching on fractional witnesses
    and disequality splits. Returns [int] or None; raises
    _SolverBound past the node budget (never a guess)."""
    scaled = []
    for coeffs, const, op in cons:
        lcm = 1
        for d in [c.denominator for c in coeffs] + [const.denominator]:
            lcm = lcm * d // _gcd(lcm, d)
        ic = tuple(int(c * lcm) for c in coeffs)
        k = int(const * lcm)
        if op == ">":            # sum + k > 0  <=>  sum + k-1 >= 0
            scaled.append((ic, k - 1, ">="))
        else:
            scaled.append((ic, k, op))
    # Equalities first, exactly, by gcd descent (the Omega
    # test's equality elimination): a ±1 coefficient substitutes
    # its variable out; otherwise a splinter variable rewrites
    # the equality with strictly smaller coefficients. Parity
    # facts (2a = 3b + 3c) are settled here, where they belong —
    # branch-and-bound over inequalities alone cannot see them.
    cons = [[list(ic), k, op] for ic, k, op in scaled]
    eliminated = _elim_equalities(cons, n)
    if eliminated is None:
        return None
    cons, subs, big_n = eliminated
    # Gcd tightening (the Omega test's inequality tightening,
    # needed for §10.2: modulo equalities link variables in
    # exactly the way plain branching descends on forever —
    # x − q = 1/2 has an infinite branch path). Over the
    # integers S = sum(a_i·x_i) is a multiple of
    # g = gcd(a_i), so S + k >= 0 is equivalent to the
    # tightened, g-divided row, and S + k != 0 with
    # k % g != 0 is true for every integer point (drop it).
    tightened = []
    for coeffs, k, op in cons:
        g = 0
        for cj in coeffs:
            g = _gcd(g, abs(cj))
        if g > 1 and op == ">=":
            k = k - (k % g)
            coeffs = [cj // g for cj in coeffs]
            k //= g
        elif g > 1 and op == "!=":
            if k % g != 0:
                continue
            coeffs = [cj // g for cj in coeffs]
            k //= g
        tightened.append([coeffs, k, op])
    cons = tightened
    # iterative branch-and-bound over the remaining inequalities
    # (an explicit stack, so a deep search hits the node budget,
    # never the host recursion limit)
    nodes = 0
    stack = [[(tuple(ic), k, op) for ic, k, op in cons]]
    while stack:
        cs = stack.pop()
        nodes += 1
        if nodes > _SOLVER_NODE_BUDGET:
            raise _SolverBound()
        plain = [c for c in cs if c[2] != "!="]
        diseqs = [c for c in cs if c[2] == "!="]
        w = _fm_solve([(tuple(Fraction(x) for x in ic), Fraction(k), op)
                       for ic, k, op in plain], big_n)
        if w is None:
            continue
        frac = next((i for i in range(big_n)
                     if w[i].denominator != 1), None)
        if frac is not None:
            fl = w[frac].numerator // w[frac].denominator
            lo_c = [0] * big_n
            lo_c[frac] = -1
            hi_c = [0] * big_n
            hi_c[frac] = 1
            stack.append(cs + [(tuple(hi_c), -(fl + 1), ">=")])
            stack.append(cs + [(tuple(lo_c), fl, ">=")])
            continue
        point = [int(v) for v in w]
        bad = next(((ic, k) for ic, k, _ in diseqs
                    if sum(ic[j] * point[j]
                           for j in range(big_n)) + k == 0), None)
        if bad is not None:
            ic, k = bad
            # split the disequality: expr <= -1 or expr >= 1
            stack.append(cs + [(ic, k - 1, ">=")])
            stack.append(cs + [(tuple(-x for x in ic), -k - 1, ">=")])
            continue
        # reconstruct the eliminated variables from the
        # substitution record (expressions over the free vars)
        full = list(point)
        for var, (ec, ek) in subs.items():
            full[var] = sum(ec[j] * point[j]
                            for j in range(big_n)) + ek
        return full[:n]
    return None


def _subst_var(cons, subs, var, expr):
    """Replace `var` by expr = (coeffs, const) in every
    constraint and every recorded substitution."""
    ec, ek = expr
    for c in cons:
        f = c[0][var]
        if f:
            c[0] = [c[0][j] + f * ec[j] for j in range(len(ec))]
            c[0][var] = f * ec[var]     # the variable is gone
            c[1] += f * ek
    for v, (sc, sk) in list(subs.items()):
        f = sc[var]
        if f:
            new = [sc[j] + f * ec[j] for j in range(len(ec))]
            new[var] = f * ec[var]
            subs[v] = (new, sk + f * ek)


def _elim_equalities(cons, n):
    """Eliminate every == constraint of the integer system
    cons (mutated: [coeffs list, const, op] rows), exactly.
    Returns (cons, subs, big_n) — subs maps each eliminated
    variable to its expression over the surviving variables —
    or None when an equality is unsatisfiable over the
    integers (a gcd the constant cannot meet). Splinter
    variables may extend the variable count past n."""
    big_n = n
    subs = {}
    steps = 0
    while True:
        steps += 1
        if steps > 10000:
            raise _SolverBound()
        eq_at = next((idx for idx, c in enumerate(cons)
                      if c[2] == "==" and any(c[0])), None)
        if eq_at is None:
            return cons, subs, big_n
        coeffs, k, _ = cons[eq_at]
        nz = [(j, coeffs[j]) for j in range(big_n) if coeffs[j]]
        g = 0
        for _, cj in nz:
            g = _gcd(g, abs(cj))
        if k % g != 0:
            return None
        if len(nz) == 1:
            j, cj = nz[0]
            if k % cj != 0:
                return None
            expr = ([0] * big_n, -k // cj)
            cons.pop(eq_at)
            _subst_var(cons, subs, j, expr)
            subs[j] = expr
            continue
        i, ci = min(nz, key=lambda t: abs(t[1]))
        if abs(ci) == 1:
            ec = [0] * big_n
            for j, cj in nz:
                if j != i:
                    ec[j] = -cj * ci      # divide by ±1 exactly
            expr = (ec, -k * ci)
            cons.pop(eq_at)
            _subst_var(cons, subs, i, expr)
            subs[i] = expr
            continue
        # splinter: with m = |ci| (sign normalized so ci = m),
        # write cj = m*qj + rj, 0 <= rj < m, and introduce
        # y = xi + sum(qj*xj) + qk; the equality becomes
        # m*y + sum(rj*xj) + rk = 0 — smaller coefficients.
        if ci < 0:
            coeffs = [-c for c in coeffs]
            k = -k
            cons[eq_at] = [coeffs, k, "=="]
            ci = -ci
        m = ci
        q = [coeffs[j] // m for j in range(big_n)]
        r = [coeffs[j] - m * q[j] for j in range(big_n)]
        qk, rk = k // m, k - m * (k // m)
        y = big_n
        big_n += 1
        for c in cons:
            c[0].append(0)
        for v, (sc, sk) in list(subs.items()):
            subs[v] = (sc + [0], sk)
        ec = [0] * big_n
        ec[y] = 1
        for j in range(big_n - 1):
            if j != i:
                ec[j] = -q[j]
        expr = (ec, -qk)
        rest = [c for idx2, c in enumerate(cons) if idx2 != eq_at]
        _subst_var(rest, subs, i, expr)
        subs[i] = expr
        new_eq = [0] * big_n
        new_eq[y] = m
        for j in range(big_n - 1):
            if j != i:
                new_eq[j] = r[j]
        cons[eq_at] = [new_eq, rk, "=="]
        cons[:] = [cons[eq_at]] + rest


def _body_result_lin(params, body, n, ctx=None):
    """The body's `result` as a linear form in the parameters,
    for a straight-line body; _OutOfFragment otherwise."""
    env = {p: _lin_var(n, i) for i, p in enumerate(params)}
    for idx, s in enumerate(body):
        if s[0] == "let":
            env[s[1]] = _to_lin(s[2], env, n, ctx)
        elif s[0] == "settarget" and s[1][0] == "var":
            env[s[1][1]] = _to_lin(s[2], env, n, ctx)
        elif s[0] == "return":
            if idx != len(body) - 1:
                raise _OutOfFragment(
                    "the body has an early/multiple return — only "
                    "a single final return is in the fragment")
            if s[1] is None:
                raise _OutOfFragment(
                    "the body returns nothing — no integer result")
            return _to_lin(s[1], env, n, ctx)
        elif s[0] in ("if", "while", "for"):
            raise _OutOfFragment(
                f"the body has a '{s[0]}' — branches and loops "
                f"are outside the straight-line fragment")
        else:
            raise _OutOfFragment(
                f"a '{s[0]}' statement in the body is outside "
                f"the straight-line fragment")
    raise _OutOfFragment("the body has no return statement")


def _proof_entry(name, label, verdict, fragment=FRAGMENT_NAME,
                 **kw):
    entry = {"function": name, "vow": label, "verdict": verdict,
             "fragment": fragment}
    entry.update(kw)
    return entry


def _prove_requires(name, params, req):
    n = len(params)
    frag = (MOD_FRAGMENT_NAME if _count_mod(req)
            else FRAGMENT_NAME)
    total = n + 2 * _count_mod(req)
    ctx = _SolverCtx(total, n)
    env = {p: _lin_var(total, i) for i, p in enumerate(params)}
    try:
        negated = _dnf(req, env, total, neg=True, ctx=ctx)
    except _OutOfFragment as e:
        return _proof_entry(name, "requires", "NOT_JUDGED",
                            fragment=frag, reason=str(e))
    try:
        for conj in negated:
            for system in ctx.residue_systems(conj):
                w = _int_solve(system, total)
                if w is not None:
                    return _proof_entry(
                        name, "requires", "REFUTED", fragment=frag,
                        counterexample={p: w[i] for i, p
                                        in enumerate(params)})
    except _SolverBound:
        return _proof_entry(name, "requires", "NOT_JUDGED",
                            fragment=frag,
                            reason="solver bound exceeded")
    return _proof_entry(name, "requires", "PROVEN", fragment=frag)


def _prove_ensures(name, params, req, ens, body):
    np_ = len(params)
    label = "ensures"
    mod_count = (_count_mod(req) if req is not None else 0) \
        + _count_mod(ens) + _count_mod(body)
    frag = MOD_FRAGMENT_NAME if mod_count else FRAGMENT_NAME
    n = np_ + 1 + 2 * mod_count      # params + `result` + aux
    ctx = _SolverCtx(n, np_ + 1)
    penv = {p: _lin_var(n, i) for i, p in enumerate(params)}
    req_disjuncts = [[]]
    if req is not None:
        try:
            req_disjuncts = _dnf(req, penv, n, ctx=ctx)
        except _OutOfFragment as e:
            return _proof_entry(
                name, label, "NOT_JUDGED", fragment=frag,
                reason=f"the requires hypothesis is outside the "
                       f"fragment: {e}")
    try:
        result_lin = _body_result_lin(params, body, n, ctx)
    except _OutOfFragment as e:
        return _proof_entry(name, label, "NOT_JUDGED",
                            fragment=frag, reason=str(e))
    env = {p: _lin_var(n, i) for i, p in enumerate(params)}
    env["result"] = _lin_var(n, np_)
    try:
        negated = _dnf(ens, env, n, neg=True, ctx=ctx)
    except _OutOfFragment as e:
        return _proof_entry(name, label, "NOT_JUDGED",
                            fragment=frag, reason=str(e))
    # result == the body's linear expression in the parameters
    eq_coeffs = [-c for c in result_lin[0]]
    eq_coeffs[np_] += 1
    eq = [(tuple(eq_coeffs), -result_lin[1], "==")]
    try:
        for rd in req_disjuncts:
            for nd in negated:
                for system in ctx.residue_systems(rd + nd + eq):
                    w = _int_solve(system, n)
                    if w is not None:
                        cx = {p: w[i]
                              for i, p in enumerate(params)}
                        cx["result"] = w[np_]
                        return _proof_entry(name, label, "REFUTED",
                                            fragment=frag,
                                            counterexample=cx)
    except _SolverBound:
        return _proof_entry(name, label, "NOT_JUDGED",
                            fragment=frag,
                            reason="solver bound exceeded")
    return _proof_entry(name, label, "PROVEN", fragment=frag)


def vow_proofs(program):
    """The G5 proof pass: one entry per vow of every function in
    the program. Purely additive — faults and `ok` never change."""
    proofs = []
    for s in program:
        if s[0] != "fn":
            continue
        _, name, params, req, ens, body = s
        for label, thunk in (
                ("requires", lambda: _prove_requires(name, params, req)),
                ("ensures", lambda: _prove_ensures(name, params, req,
                                                   ens, body))):
            if (req if label == "requires" else ens) is None:
                continue
            try:
                proofs.append(thunk())
            except RecursionError:
                # a pathological search is a bound, never a
                # host traceback (v1.24 discipline)
                proofs.append(_proof_entry(
                    name, label, "NOT_JUDGED",
                    reason="solver bound exceeded"))
    return proofs


def _proof_line(p):
    base = (f"proof: {p['function']}'s {p['vow']} — {p['verdict']}"
            f" in {p['fragment']}")
    if p["verdict"] == "REFUTED":
        cx = ", ".join(f"{k}={v}"
                       for k, v in p["counterexample"].items())
        return (f"{base}; counterexample: {cx} (the runtime vow "
                f"still judges every call)")
    if p["verdict"] == "NOT_JUDGED":
        return f"{base}; {p['reason']}"
    return f"{base} (the runtime vow still judges every call)"


# ------------------------------------------------------- skipped flow (G9)
# The checker's execution phase runs definitions + examples only;
# the main flow (if/while/for/print/assignments/…) is SKIPPED, by
# design — checking must never run the program. Before the G9 fix,
# a top-level `let` AFTER flow was still executed, against the
# PRE-flow environment: when the flow reassigns (or builds) one of
# the let's inputs, the checker judged a value no real run ever
# holds, and could fault a program the interpreter runs clean
# (reproduced exactly: `let ports = join(facts.exposed_ports, ", ")`
# over facts the flow built — "cannot read index exposed_ports").
# The interpreter is normative, so the checker now treats a
# flow-dependent top-level `let` as what it semantically is — part
# of the main flow — and does NOT judge it: the binding is deferred
# (a FLOW_DEFERRED placeholder), the name joins the flow-tainted
# set, and the deferral is NAMED in the check output (and in the
# JSON verdict), never silent. A let whose inputs no skipped
# statement writes is judged exactly as before, fault and all.
# An example that faults while depending on a deferred name is
# likewise not judged (its counters are rolled back) and named;
# an example independent of deferred names faults as before.


class _FlowDeferred:
    """The placeholder bound to a flow-dependent top-level let in
    check mode. It is never a real run's value: it exists only so
    later definitions can resolve the name while the checker
    withholds judgment on the value."""

    def __repr__(self):
        return "<flow-deferred: judged by the runtime, not the checker>"


FLOW_DEFERRED = _FlowDeferred()

_CHECK_DEF_KINDS = ("grant", "let", "fn", "example", "shape",
                    "hand", "bridge", "module")


def _ast_walk(node, visit):
    if isinstance(node, tuple):
        visit(node)
        for x in node:
            _ast_walk(x, visit)
    elif isinstance(node, list):
        for x in node:
            _ast_walk(x, visit)


def _root_var(node):
    while isinstance(node, tuple) and node and node[0] == "index":
        node = node[1]
    if isinstance(node, tuple) and node and node[0] == "var":
        return node[1]
    return None


def _flow_writes(node, out):
    """Names a SKIPPED statement may write: assignment targets,
    index-assignment roots, loop variables, lets inside the flow,
    and containers mutated through push()."""

    def visit(n):
        if n[0] == "settarget" and len(n) >= 2:
            r = _root_var(n[1])
            if r:
                out.add(r)
        elif n[0] == "for" and len(n) >= 2 and isinstance(n[1], str):
            out.add(n[1])
        elif n[0] == "let" and len(n) >= 2 and isinstance(n[1], str):
            out.add(n[1])
        elif n[0] == "call" and len(n) >= 3 \
                and isinstance(n[1], tuple) and n[1][:2] == ("var", "push") \
                and isinstance(n[2], list) and n[2]:
            r = _root_var(n[2][0])
            if r:
                out.add(r)

    _ast_walk(node, visit)


def _local_bindings(node, out):
    def visit(n):
        if n[0] in ("let", "for") and len(n) >= 2 \
                and isinstance(n[1], str):
            out.add(n[1])

    _ast_walk(node, visit)


def _fn_global_access(program):
    """For each top-level fn: the global names it reads and writes
    (transitively, through calls to sibling fns). A call in a let
    makes the let depend on everything the callee touches."""
    fns = {s[1]: s for s in program
           if isinstance(s, tuple) and s and s[0] == "fn"}
    reads, writes, calls = {}, {}, {}
    for name, s in fns.items():
        locals_ = set(s[2])
        _local_bindings(s[5], locals_)
        r, w, c = set(), set(), set()

        def visit(n, r=r, w=w, c=c, locals_=locals_):
            if n[0] == "var" and len(n) >= 2:
                if n[1] in fns and n[1] != name:
                    c.add(n[1])
                elif n[1] not in locals_:
                    r.add(n[1])
            elif n[0] == "settarget" and len(n) >= 2:
                root = _root_var(n[1])
                if root and root not in locals_:
                    w.add(root)
            elif n[0] == "call" and len(n) >= 3 \
                    and isinstance(n[1], tuple) \
                    and n[1][:2] == ("var", "push") \
                    and isinstance(n[2], list) and n[2]:
                root = _root_var(n[2][0])
                if root and root not in locals_:
                    w.add(root)

        _ast_walk(s[5], visit)
        _ast_walk(s[3], visit)   # requires
        _ast_walk(s[4], visit)   # ensures
        reads[name], writes[name], calls[name] = r, w, c
    changed = True
    while changed:
        changed = False
        for name in fns:
            for callee in calls[name]:
                for src, dst in ((reads, reads), (writes, writes),
                                 (reads, writes)):
                    new = src[callee] - dst[name]
                    if new:
                        dst[name] |= new
                        changed = True
    return fns, reads, writes


def _deps(node, fns, fn_reads, fn_writes):
    """The global names an expression's value may depend on: its
    own free vars, plus — for every call to a program fn — that
    fn's transitive global reads AND writes (a write through a
    callee can equally make the result flow-dependent)."""
    out = set()

    def visit(n):
        if n[0] == "var" and len(n) >= 2:
            out.add(n[1])
        elif n[0] == "call" and len(n) >= 2 \
                and isinstance(n[1], tuple) and n[1][0] == "var" \
                and n[1][1] in fns:
            out.update(fn_reads[n[1][1]] | fn_writes[n[1][1]])

    _ast_walk(node, visit)
    return out


def exec_check_definitions(program, env):
    """eri4's execution phase, shared with erigraph.check_program:
    execute definitions + examples in order, skipping the main
    flow, with the G9 deferral above. Returns
    (deferred_lets, deferred_examples) — lists of names, in
    program order. A genuine fault raises, exactly as before."""
    fns, fn_reads, fn_writes = _fn_global_access(program)
    tainted = set()
    deferred_lets, deferred_examples = [], []
    for s in program:
        kind = s[0]
        if kind not in _CHECK_DEF_KINDS:
            _flow_writes(s, tainted)
            continue
        if kind == "let":
            if _deps(s[2], fns, fn_reads, fn_writes) & tainted:
                env.set_local(s[1], FLOW_DEFERRED)
                tainted.add(s[1])
                deferred_lets.append(s[1])
                continue
            eri3.exec_stmt(s, env)
            continue
        if kind == "example":
            deps = _deps(s[2], fns, fn_reads, fn_writes)
            if deps & tainted:
                saved = (eri3.RUNTIME.get("checks", 0),
                         eri3.RUNTIME.get("examples", 0))
                try:
                    eri3.exec_stmt(s, env)
                except Exception:
                    eri3.RUNTIME["checks"], eri3.RUNTIME["examples"] = saved
                    deferred_examples.append(s[1])
                continue
            eri3.exec_stmt(s, env)
            continue
        eri3.exec_stmt(s, env)
    return deferred_lets, deferred_examples


def _import_time_examples(program, scan):
    """Import-time authority, reported (credibility program
    item 5, ruling on review finding F5): a module's examples
    execute at import under the importing program's grants —
    the §10 design, kept — so a check verdict must not read
    as if importing were inert. For every imported module
    that carries examples, report the module, the example
    count, and the gated powers its examples call (the same
    GATED table and shadowing rule as the grant audit)."""
    out = []

    def collect(node, caps):
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) > 2 \
                    and isinstance(node[1], tuple) and node[1] \
                    and node[1][0] == "var":
                name = node[1][1]
                if name in GATED and name not in scan.fns:
                    caps.update(GATED[name])
            for x in node:
                collect(x, caps)
        elif isinstance(node, list):
            for x in node:
                collect(x, caps)

    def walk(stmts):
        for st in stmts or []:
            if isinstance(st, tuple) and st and st[0] == "module" \
                    and len(st) > 4 and st[4]:
                caps = set()
                for e in st[4]:
                    collect(e[2], caps)
                out.append({"module": st[2],
                            "examples": len(st[4]),
                            "powers": sorted(caps)})

    walk(program)
    return out


def _deferred_note(deferred_lets, deferred_examples):
    parts = []
    if deferred_lets:
        parts.append(
            f"{len(deferred_lets)} top-level let(s) "
            f"({', '.join(deferred_lets)}) depend on the main flow")
    if deferred_examples:
        parts.append(
            f"{len(deferred_examples)} example(s) "
            f"({', '.join(deferred_examples)}) depend on the main flow")
    if not parts:
        return None
    return ("note: " + " and ".join(parts) +
            " — not judged by the checker (the flow is skipped in "
            "check mode); the runtime judges them when the "
            "program runs")


# ------------------------------------------------------- source positions
# Buildable Item 4 (SPEC §17): HUMAN diagnostics carry line/col,
# derived HERE, in the checker, from the source text alone. The
# AST the parser builds carries no positions and is not changed;
# nothing in this section touches eri3, the sealed graph
# (erigraph — §11: "Source positions are NOT carried (honest
# loss)"), receipts, or any backend. Positions are a presentational
# side channel for the person reading a fault: the fault kind and
# message are byte-identical with positions on or off, and
# `--no-positions` restores the pre-Item-4 output exactly.
#
# The position lexer below mirrors eri3.tokenize rule for rule
# (same strings/escapes, same number/ident scans, comments to
# end-of-line, line counting identical — including its stance that
# a literal newline inside a string does not advance the line) and
# adds the 1-based column of each token's first character.
# proofs/prove_positions.py proves the mirror's (kind, value,
# line) stream equals eri3.tokenize's over the whole corpus, so a
# position can never point at a token the real lexer did not make.

def _pos_tokenize(src):
    """eri3.tokenize with columns: [(kind, value, line, col)]."""
    toks, i, line = [], 0, 1
    line_start = 0
    n = len(src)
    while i < n:
        c = src[i]
        col = i - line_start + 1
        if c == "\n":
            toks.append(("NEWLINE", "\n", line, col))
            line += 1
            i += 1
            line_start = i
        elif c in " \t\r":
            i += 1
        elif c == "#":
            while i < n and src[i] != "\n":
                i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n and src[j] != '"':
                if src[j] == "\\" and j + 1 < n:
                    esc = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
                    buf.append(esc.get(src[j + 1], src[j + 1]))
                    j += 2
                else:
                    buf.append(src[j])
                    j += 1
            if j >= n:
                raise OlaError(f"line {line}: unterminated string")
            toks.append(("STRING", "".join(buf), line, col))
            i = j + 1
        elif c.isdigit():
            j = i
            while j < n and (src[j].isdigit() or src[j] == "."):
                j += 1
            text = src[i:j]
            toks.append(("NUMBER",
                         float(text) if "." in text else int(text),
                         line, col))
            i = j
        elif c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            toks.append(("KW" if word in eri3.KEYWORDS else "IDENT",
                         word, line, col))
            i = j
        elif src[i:i + 2] in ("==", "!=", "<=", ">="):
            toks.append(("OP", src[i:i + 2], line, col))
            i += 2
        elif c in "+-*/%(){}<>=,;[]:.":
            toks.append(("OP", c, line, col))
            i += 1
        else:
            raise OlaError(f"line {line}: unexpected character {c!r}")
    toks.append(("EOF", None, line, n - line_start + 1))
    return toks


class _PosIndex:
    """Name/call/make/def positions over one source's token stream."""

    def __init__(self, toks):
        self.toks = toks
        self.occur = {}        # ident -> [(tok_idx, line, col)]
        self.def_sites = set()  # tok_idx of binding occurrences
        self.by_line = {}      # line -> [(line, col)] first token
        sig = [t for t in toks if t[0] != "NEWLINE"]
        self.sig = sig
        for idx, (kind, value, line, col) in enumerate(sig):
            self.by_line.setdefault(line, (line, col))
            if kind != "IDENT":
                continue
            self.occur.setdefault(value, []).append((idx, line, col))
            prev = sig[idx - 1] if idx else None
            if prev and prev[0] == "KW" and prev[1] in (
                    "let", "fn", "shape", "for"):
                self.def_sites.add(idx)
        # fn parameter lists: idents between the '(' after a fn
        # name and its matching ')' are bindings, not uses
        idx = 0
        while idx < len(sig):
            if (sig[idx][0] == "KW" and sig[idx][1] == "fn"
                    and idx + 2 < len(sig)
                    and sig[idx + 1][0] == "IDENT"
                    and sig[idx + 2][0] == "OP"
                    and sig[idx + 2][1] == "("):
                depth, j = 0, idx + 2
                while j < len(sig):
                    if sig[j][0] == "OP" and sig[j][1] == "(":
                        depth += 1
                    elif sig[j][0] == "OP" and sig[j][1] == ")":
                        depth -= 1
                        if depth == 0:
                            break
                    elif sig[j][0] == "IDENT" and depth == 1:
                        self.def_sites.add(j)
                    j += 1
                idx = j
            idx += 1

    def _next_sig(self, idx):
        return self.sig[idx + 1] if idx + 1 < len(self.sig) else None

    def first_use(self, name):
        """First occurrence of `name` that is not a binding site."""
        for idx, line, col in self.occur.get(name, []):
            if idx not in self.def_sites:
                return (line, col)
        occ = self.occur.get(name)
        return (occ[0][1], occ[0][2]) if occ else None

    def call_site(self, name):
        """First `name(` occurrence that is a call (a `fn name(`
        definition is a binding site, not a call), else first use."""
        for idx, line, col in self.occur.get(name, []):
            if idx in self.def_sites:
                continue
            nxt = self._next_sig(idx)
            if nxt and nxt[0] == "OP" and nxt[1] == "(":
                return (line, col)
        return self.first_use(name)

    def make_site(self, name):
        """First `Name{` occurrence that is a construction (a
        `shape Name{` declaration is a binding site, not a make)."""
        for idx, line, col in self.occur.get(name, []):
            if idx in self.def_sites:
                continue
            nxt = self._next_sig(idx)
            if nxt and nxt[0] == "OP" and nxt[1] == "{":
                return (line, col)
        return self.first_use(name)

    def after(self, name, anchor_idx_name):
        """First occurrence of `name` after the def of another."""
        anchor = self.occur.get(anchor_idx_name, [])
        start = anchor[0][0] if anchor else -1
        for idx, line, col in self.occur.get(name, []):
            if idx > start and idx not in self.def_sites:
                return (line, col)
        return self.first_use(name)

    def after_make(self, name, shape):
        """First occurrence of `name` at/after shape's make site."""
        start = None
        for idx, line, col in self.occur.get(shape, []):
            if idx in self.def_sites:
                continue
            nxt = self._next_sig(idx)
            if nxt and nxt[0] == "OP" and nxt[1] == "{":
                start = idx
                break
        if start is None:
            return None
        for idx, line, col in self.occur.get(name, []):
            if idx >= start:
                return (line, col)
        return None

    def on_line(self, line, value=None):
        """A token on `line` (optionally with this value)."""
        for kind, v, ln, col in self.sig:
            if ln == line and (value is None or str(v) == value):
                return (ln, col)
        return self.by_line.get(line)


def _fault_position(kind, message, index):
    """Resolve one static fault to (line, col), or None.

    Strategies are per fault kind, over names the message itself
    quotes; the generic fallback takes the first quoted identifier
    that occurs in the source. A fault whose subject cannot be
    located honestly gets NO position — never a guessed one.
    """
    if index is None:
        return None
    import re as _re
    if kind == "name":
        m = _re.search(r"undefined name '([^']+)'", message)
        return index.first_use(m.group(1)) if m else None
    if kind == "arity":
        m = _re.search(r"(\w+)\(\) is called with", message)
        return index.call_site(m.group(1)) if m else None
    if kind == "grant":
        m = _re.search(r"(\w+)\(\) uses the", message)
        if m:
            return index.call_site(m.group(1))
    if kind == "shape":
        m = _re.search(r"'?(\w+)'? is not a declared shape", message)
        if m:
            return index.make_site(m.group(1))
        m = _re.search(r"(\w+) is missing its '([^']+)' field", message)
        if m:
            # the make is what is incomplete — point at it
            return index.make_site(m.group(1))
        m = _re.search(r"(\w+) has no field called '([^']+)'", message)
        if m:
            # the offending key sits inside the make — point at
            # the key when it occurs there, else at the make
            return (index.after_make(m.group(2), m.group(1))
                    or index.make_site(m.group(1)))
    if kind == "vow":
        m = _re.search(r"(\w+)'s (?:requires|ensures) mentions "
                       r"'([^']+)'", message)
        if m:
            return index.after(m.group(2), m.group(1))
    if kind == "resident":
        m = _re.search(r"'(\w+)' looks like a resident handler",
                       message)
        if m:
            return index.first_use(m.group(1))
        m = _re.search(r"resident handler (\w+)\(\)", message)
        if m:
            return index.first_use(m.group(1))
    if kind in ("budget", "retain"):
        # these faults judge a declaration — anchor on the
        # declaration keyword itself (`budget <cap> …` /
        # `retain segment …`), the line a person edits
        for idx, (k2, v2, ln, cl) in enumerate(index.sig):
            if k2 == "KW" and v2 == kind:
                return (ln, cl)
        return None
    if kind.startswith("tensor"):
        # anchor on the named operation's call site when the
        # message names a builtin the source calls (matmul, …)
        for name in _re.findall(r"\b(matmul|dot|reshape|transpose|"
                                r"tensor)\b", message):
            pos = index.call_site(name)
            if pos:
                return pos
        return None
    # generic fallback: a `name()` call subject, else the first
    # quoted identifier that occurs in the source
    m = _re.search(r"(\w+)\(\)", message)
    if m and m.group(1) in index.occur:
        return index.call_site(m.group(1))
    for cand in _re.findall(r"'([^']+)'", message):
        cand = cand.rstrip("()")
        if cand in index.occur:
            return index.first_use(cand)
    return None


def _syntax_position(message, index):
    """Position for a parse fault: its message already names the
    line ('line N: …'); the column is the offending token's, when
    the message quotes it ('got X'), else the line's first token."""
    if index is None:
        return None
    import re as _re
    m = _re.search(r"line (\d+):", message)
    if not m:
        return None
    line = int(m.group(1))
    g = _re.search(r"got (?:'([^']*)'|(\S+))", message)
    if g:
        pos = index.on_line(line, g.group(1) or g.group(2))
        if pos:
            return pos
    return index.on_line(line)


# ---------------------------------------------------------------- driver
def cmd_check(path, as_json=False, host_manifest_path=None,
              positions=True):
    import contextlib
    import json as _json
    import erigen
    try:
        with open(path) as f:
            src = f.read()
    except OSError as e:
        msg = f"ola: cannot read {path}: {e.strerror or e}"
        if as_json:
            print(_json.dumps({"ok": False, "faults": [
                {"kind": "io", "message": msg}]}, indent=1))
        else:
            print(msg, file=sys.stderr)
        return 1
    # Item 4: the position index is built from the source text
    # only; a source the mirror lexer cannot tokenize gets no
    # index (the real parser will fault it, unpositioned).
    pos_index = None
    if positions:
        try:
            pos_index = _PosIndex(_pos_tokenize(src))
        except Exception:
            pos_index = None

    def fault_dict(k, m, pos=None):
        d = {"kind": k, "message": m}
        if positions and pos:
            d["line"], d["col"] = pos
        return d

    def fault_text(m, pos=None):
        if positions and pos:
            return f"{m} (line {pos[0]}, col {pos[1]})"
        return m

    gkind = erigen.detect(src)
    if gkind:
        msg = erigen.wrong_tool_message(gkind, path)
        if as_json:
            print(_json.dumps({"ok": False, "faults": [
                {"kind": "wrong-tool", "message": msg}]}, indent=1))
        else:
            print(f"✗ {msg}")
        return 1
    try:
        program = eri3.parse_program_source(
            src, os.path.dirname(os.path.abspath(path)))
    except OlaError as e:
        msg = str(e)
        kind = ("module" if msg.startswith("MODULE REFUSED")
                else "import" if msg.startswith("IMPORT FAILED")
                else "syntax")
        pos = _syntax_position(msg, pos_index)
        if as_json:
            print(_json.dumps({"ok": False, "faults": [
                fault_dict(kind, msg, pos)]}, indent=1))
        else:
            print(f"✗ {fault_text(msg, pos)}")
        return 1
    # the host manifest (SPEC §14): the sidecar beside the
    # program, or the path named by --host-manifest /
    # ERI_HOST_MANIFEST. A manifest that exists but cannot be
    # read is itself the fault the audit reports, by name.
    host_manifest, host_src, host_error = None, None, None
    _mpath = eri3.host_manifest_for(path, host_manifest_path)
    if _mpath is not None:
        host_src = _mpath
        try:
            host_manifest = eri3.load_host_manifest_file(_mpath)
        except OlaError as e:
            host_error = str(e)
    try:
        scan, faults = static_check(program, host_manifest,
                                    host_src, host_error)
    except RecursionError:
        # a program nested beyond the host's stack faults in
        # Ola's words, not the host's (v1.24)
        msg = str(eri3._host_fault(RecursionError()))
        if as_json:
            print(_json.dumps({"ok": False, "faults": [
                fault_dict("syntax", msg,
                           _syntax_position(msg, pos_index))]}, indent=1))
        else:
            print(f"✗ {fault_text(msg, _syntax_position(msg, pos_index))}")
        return 1
    proofs = vow_proofs(program)
    if faults:
        if as_json:
            out = {"ok": False, "faults": [
                fault_dict(k, m, _fault_position(k, m, pos_index))
                for k, m in faults]}
            if proofs:
                out["proofs"] = proofs
            print(_json.dumps(out, indent=1))
        else:
            for k, m in faults:
                print(f"✗ {fault_text(m, _fault_position(k, m, pos_index))}")
            for p in proofs:
                print(_proof_line(p))
            print(f"CHECK FAILED — {len(faults)} fault(s) found before "
                  f"anything ran. The program was not executed.")
        return 1
    caps = sorted({cap for _, cap in scan.power_calls})
    import_time = _import_time_examples(program, scan)
    # execute definitions + examples only — never the main program
    eri3.RUNTIME.update({"mode": "check", "grants": set(), "checks": 0,
                         "examples": 0, "ledger": [], "receipts": [],
                         "chain": "GENESIS", "depth": 0,
                         "host_manifest": host_manifest,
                         "host_manifest_src": host_src,
                         "host_table": {}})
    env = eri3.Env()
    deferred_lets, deferred_examples = [], []
    try:
        if as_json:
            # 2.9.2 (deep-trial finding 2): the JSON verdict is
            # the ONLY thing this command may put on stdout.
            # Check executes definitions and examples, and a
            # program that prints while being checked used to
            # land its output on stdout ahead of the verdict
            # object, so a machine reader (the --checked gate)
            # could not parse the verdict at all. Program output
            # during a JSON check is routed to stderr — the
            # diagnostic channel — and stdout carries exactly
            # one JSON object.
            with contextlib.redirect_stdout(sys.stderr):
                deferred_lets, deferred_examples = \
                    exec_check_definitions(program, env)
        else:
            deferred_lets, deferred_examples = \
                exec_check_definitions(program, env)
    except Exception as e:
        # a host exception inside an example is an example
        # fault in Ola's words, never a traceback (v1.24)
        e = OlaError(str(e)) if isinstance(e, OlaError) \
            else eri3._host_fault(e)
        kind = ("module" if str(e).startswith("MODULE REFUSED")
                else "example")
        # runtime example faults carry no source position in the
        # runtime's words; only a message that itself names a line
        # is positioned (Item 4 residue, SPEC §17)
        pos = _syntax_position(str(e), pos_index)
        if as_json:
            print(_json.dumps({"ok": False, "faults": [
                fault_dict(kind, str(e), pos)]}, indent=1))
        else:
            print(f"✗ an example caught it first: "
                  f"{fault_text(str(e), pos)}")
            print("CHECK FAILED — caught before the program ever ran "
                  "for real.")
        return 1
    if as_json:
        out = {"ok": True, "powers": caps,
               "checks_passed": eri3.RUNTIME["checks"],
               "examples": eri3.RUNTIME["examples"]}
        if import_time:
            out["import_time_examples"] = import_time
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
        print(_json.dumps(out, indent=1))
        return 0
    print(f"✓ grants cover every power used"
          + (f" ({', '.join(caps)})" if caps else " (no powers used)"))
    for cap, limit, mx in scan.budget_proofs:
        print(f"✓ budget {cap} {eri3.fmt(limit)}: the checker "
              f"counted at most {eri3.fmt(mx)} — the program "
              f"cannot exceed it")
    for p in proofs:
        print(_proof_line(p))
    print(f"✓ every name resolves, every call matches its function")
    print(f"✓ all vows mention only their own parameters")
    print(f"✓ examples: {eri3.RUNTIME['checks']} checks passed "
          f"across {eri3.RUNTIME['examples']} example(s)")
    for it in import_time:
        print(f"! import-time execution: module '{it['module']}' "
              f"— its {it['examples']} example(s) execute at "
              f"import under this program's grants"
              + (f" (powers used: {', '.join(it['powers'])})"
                 if it["powers"] else " (no powers used)"))
    note = _deferred_note(deferred_lets, deferred_examples)
    if note:
        print(note)
    print("CHECK PASSED")
    return 0

def main():
    args = sys.argv[1:]
    if args and args[0] == "verify":
        if len(args) < 2:
            print("usage: eri4.py verify <receipts.json>")
            return 1
        return eri3.verify_receipts(args[1])
    if args and args[0] == "check":
        rest = args[1:]
        host_manifest_path = None
        if "--host-manifest" in rest:
            i = rest.index("--host-manifest")
            if i + 1 >= len(rest):
                print("usage: --host-manifest needs a path")
                return 1
            host_manifest_path = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        if not rest:
            print("usage: eri4.py check <file.ola> [--json] "
                  "[--host-manifest PATH] [--no-positions]")
            return 1
        return cmd_check(rest[0], as_json="--json" in rest,
                         host_manifest_path=host_manifest_path,
                         positions="--no-positions" not in rest)
    # plain run: delegate to the v0.3 core
    sys.argv = ["eri3.py"] + args
    return eri3.main()

if __name__ == "__main__":
    sys.exit(main())
