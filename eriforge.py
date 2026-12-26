#!/usr/bin/env python3
"""eriforge — the driver that turns a spec into verified Eri software.

The loop, automated:
    spec → draft → check (JSON faults) → repair packet → repair → …
    → verified → ship (run + receipts + forge report)

The driver owns the loop: rounds, fault history, the repair packet, the
round cap, and the ship gate (nothing ships unverified). The MODEL SEAT
is pluggable: today it is filled by an AI working in this session; any
model that can read a packet and return a repaired program can sit in
the same seat — the packet is the interface.

Usage:
  eriforge.py new <name> --spec "<plain-English spec>"
  eriforge.py draft <name> <draft.ola>     place a draft in the seat
  eriforge.py check <name>                 run the checker, make a packet
  eriforge.py apply <name> <repaired.ola>  accept a repair, re-check
  eriforge.py ship <name>                  run + receipts + report
  eriforge.py status <name>
"""
import sys, os, json, subprocess, hashlib

ROOT = os.path.dirname(os.path.abspath(__file__))
FORGE = os.path.join(ROOT, "forge")
MAX_ROUNDS = 6
PY = sys.executable

sys.path.insert(0, ROOT)
import eri3

# ------------------------------------------------ the vow gate
# "Never weaken a vow" used to be an instruction in the repair
# packet — words a repair seat could ignore. It is now a
# mechanism (Phase 2, gap 3): before any program is seated —
# draft, repair, or ship — the driver mechanically compares its
# vow set against the program it replaces and against the
# project's original draft (baseline.ola). A candidate is seated
# only if every original vow is PROVEN at least as strong:
#
#   * no vow-bearing function may vanish, and its parameter list
#     may not change (vows are written in the parameters' names;
#     across a signature change they cannot be carried, so the
#     driver refuses rather than guesses);
#   * every conjunct of every original requires/ensures must be
#     ENTAILED by the candidate's vow for the same function.
#     Entailment is proven two ways: the conjunct survives
#     verbatim (canonical AST identity), or it follows by bound
#     reasoning — each comparison conjunct is read as bounds on
#     one linear form of its atoms (variables, field reads, calls
#     are opaque atoms), and the candidate's bounds on the same
#     form must imply the original's. Widening a bound
#     (miles <= 30 → miles <= 40), dropping a conjunct, or
#     loosening an equality (result == x → result <= x) all fail
#     entailment and are refused BY NAME. Strengthening — a
#     tighter bound, an added conjunct, a new vow where none was
#     — passes. Bounds are compared over the reals, which is
#     Ola's number domain (IEEE doubles);
#   * no example may be deleted (its body may be repaired; the
#     checker's own example runs remain the body's judge).
#
# What the gate cannot compare, it refuses rather than waves
# through: a conjunct built from `or`, `not`, or non-linear
# arithmetic is entailed only by surviving verbatim. Rewriting
# such a conjunct into a different-but-equivalent shape is a
# false refusal — the conservative direction, stated plainly:
# the driver would rather block a clever repair than seat a
# weaker vow. If either side does not parse at all, there is
# nothing to compare and the gate steps aside — an unparseable
# program can neither verify nor ship, so the ship gate still
# owns that verdict.

_CMP_OPS = ("<", "<=", ">", ">=", "==")


def _canon(node):
    """A hashable canonical form of an AST subtree. Numbers are
    normalized (3 and 3.0 are the same vow term); everything else
    keeps its full structure, so two different field reads or
    calls never collide."""
    if isinstance(node, tuple):
        if node and node[0] == "num":
            v = float(node[1])
            return ("num", int(v) if v == int(v) else v)
        return tuple(_canon(x) for x in node)
    if isinstance(node, list):
        return tuple(_canon(x) for x in node)
    return node


def _scale(form, k):
    coeffs, const = form
    return ({a: c * k for a, c in coeffs.items()}, const * k)


def _combine(f, g, sign):
    coeffs = dict(f[0])
    for a, c in g[0].items():
        coeffs[a] = coeffs.get(a, 0.0) + sign * c
        if coeffs[a] == 0.0:
            del coeffs[a]
    return (coeffs, f[1] + sign * g[1])


def _lin(node):
    """The linear form of an expression: (coeffs, const) meaning
    sum(coeff * atom) + const, or None if the expression is not
    linear in its atoms. Any non-arithmetic subtree — a variable,
    a field read, a call — is one opaque atom."""
    kind = node[0]
    if kind == "num":
        return ({}, float(node[1]))
    if kind == "neg":
        r = _lin(node[1])
        return None if r is None else _scale(r, -1.0)
    if kind == "binop" and node[1] in ("+", "-", "*", "/"):
        l, r = _lin(node[2]), _lin(node[3])
        if l is None or r is None:
            return None
        if node[1] == "+":
            return _combine(l, r, 1.0)
        if node[1] == "-":
            return _combine(l, r, -1.0)
        if node[1] == "*":
            if not l[0]:
                return _scale(r, l[1])
            if not r[0]:
                return _scale(l, r[1])
            return None
        if not r[0] and r[1] != 0:
            return _scale(l, 1.0 / r[1])
        return None
    return ({_canon(node): 1.0}, 0.0)


def _bound(conj):
    """A comparison conjunct read as bounds on one linear form:
    (formkey, lo, lo_strict, hi, hi_strict) — the form's value S
    satisfies lo </<= S </<= hi, None meaning open on that side.
    None if the conjunct is not a linear comparison."""
    if conj[0] != "binop" or conj[1] not in _CMP_OPS:
        return None
    l, r = _lin(conj[2]), _lin(conj[3])
    if l is None or r is None:
        return None
    coeffs, const = _combine(l, r, -1.0)   # S + const  OP  0
    lo = hi = None
    lo_s = hi_s = False
    if conj[1] in ("<", "<="):
        hi, hi_s = -const, conj[1] == "<"
    elif conj[1] in (">", ">="):
        lo, lo_s = -const, conj[1] == ">"
    else:  # ==
        lo = hi = -const
    items = sorted(coeffs.items())
    if items and items[0][1] < 0:
        # canonical orientation — the leading atom's coefficient
        # positive — so `amount <= balance` and `balance >= amount`
        # key as the same form: they are the same vow
        coeffs = {a: -c for a, c in coeffs.items()}
        lo, hi = (None if hi is None else -hi), \
                 (None if lo is None else -lo)
        lo_s, hi_s = hi_s, lo_s
        items = sorted(coeffs.items())
    return (tuple(items), lo, lo_s, hi, hi_s)


def _conjuncts(expr):
    if expr is None:
        return []
    if expr[0] == "binop" and expr[1] == "and":
        return _conjuncts(expr[2]) + _conjuncts(expr[3])
    return [expr]


def _entailed(orig_conj, rep_conjs, rep_bounds):
    """True if the candidate's conjuncts prove orig_conj."""
    if orig_conj == ("bool", True):
        return True                     # constrains nothing
    oc = _canon(orig_conj)
    if any(_canon(c) == oc for c in rep_conjs):
        return True                     # survives verbatim
    ob = _bound(orig_conj)
    if ob is None:
        return False                    # opaque: verbatim or nothing
    key, lo, lo_s, hi, hi_s = ob
    if not key:
        # a constant comparison (3 < 5): if it is true it
        # constrains nothing; if false, only a verbatim twin
        # (already ruled out above) could carry it
        val = _lin(orig_conj[2])[1] - _lin(orig_conj[3])[1]
        return {"<": val < 0, "<=": val <= 0, ">": val > 0,
                ">=": val >= 0, "==": val == 0}[orig_conj[1]]
    rlo = rhi = None
    rlo_s = rhi_s = False
    for k, l2, ls2, h2, hs2 in rep_bounds:
        if k != key:
            continue
        if l2 is not None:
            if rlo is None or l2 > rlo:
                rlo, rlo_s = l2, ls2
            elif l2 == rlo and ls2:
                rlo_s = True        # on a tie the strict bound wins
        if h2 is not None:
            if rhi is None or h2 < rhi:
                rhi, rhi_s = h2, hs2
            elif h2 == rhi and hs2:
                rhi_s = True
    if hi is not None:
        if rhi is None or rhi > hi:
            return False
        if rhi == hi and hi_s and not rhi_s:
            return False
    if lo is not None:
        if rlo is None or rlo < lo:
            return False
        if rlo == lo and lo_s and not rlo_s:
            return False
    return True


def _vow_problems_one(orig_expr, rep_expr, fn_name, label):
    if orig_expr is None:
        return []
    if rep_expr == ("bool", False):
        return []   # refuses everything / promises the impossible:
                    # the strongest a vow can be
    rep_conjs = _conjuncts(rep_expr)
    rep_bounds = [b for b in (_bound(c) for c in rep_conjs) if b]
    return [
        f"fn {fn_name} {label}: '{eri3.unparse(c)}' is not implied "
        f"by the repaired {label} "
        f"({eri3.unparse(rep_expr) if rep_expr is not None else 'vow removed'})"
        for c in _conjuncts(orig_expr)
        if not _entailed(c, rep_conjs, rep_bounds)]


def _structure(source):
    """({fn: (params, requires, ensures)}, {example names}) for a
    program's source, or None if it does not parse — the checker
    owns that verdict; the gate has nothing to compare."""
    try:
        program = eri3.Parser(eri3.tokenize(source)).parse_program()
    except Exception:
        try:
            program = eri3.parse_program_source(source, ROOT)
        except Exception:
            return None
    fns, examples = {}, set()
    for st in program:
        if st[0] == "fn":
            fns[st[1]] = (list(st[2]), st[3], st[4])
        elif st[0] == "example":
            examples.add(st[1])
    return fns, examples


def vow_problems(original_source, repaired_source):
    """Every way repaired_source's vow set is weaker than
    original_source's, in words. An empty list means: proven at
    least as strong. This is the driver's mechanical form of
    'never weaken a vow' — the packet's instruction, enforced."""
    orig, rep = _structure(original_source), _structure(repaired_source)
    if orig is None or rep is None:
        return []
    ofns, oex = orig
    rfns, rex = rep
    problems = []
    for name, (oparams, oreq, oens) in ofns.items():
        if oreq is None and oens is None:
            continue
        if name not in rfns:
            problems.append(
                f"fn {name} is gone — its vows "
                f"(requires {eri3.unparse(oreq) if oreq else '—'}; "
                f"ensures {eri3.unparse(oens) if oens else '—'}) "
                f"were removed with it")
            continue
        rparams, rreq, rens = rfns[name]
        if oparams != rparams:
            problems.append(
                f"fn {name}: parameters changed "
                f"({', '.join(oparams)}) → ({', '.join(rparams)}) — "
                f"vows are written in the parameters' names and "
                f"cannot be carried across a signature change")
            continue
        problems += _vow_problems_one(oreq, rreq, name, "requires")
        problems += _vow_problems_one(oens, rens, name, "ensures")
    for ex in sorted(oex - rex):
        problems.append(f"example '{ex}' was deleted")
    return problems

def proj_dir(name):
    return os.path.join(FORGE, name)

def load_state(name):
    with open(os.path.join(proj_dir(name), "state.json")) as f:
        return json.load(f)

def save_state(name, state):
    with open(os.path.join(proj_dir(name), "state.json"), "w") as f:
        json.dump(state, f, indent=1)

def run_checker(program_path, cwd):
    r = subprocess.run([PY, os.path.join(ROOT, "eri4.py"), "check",
                        program_path, "--json"],
                       capture_output=True, text=True, cwd=cwd)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "faults": [
            {"kind": "driver", "message": r.stdout + r.stderr}]}

def write_packet(name, state, result):
    d = proj_dir(name)
    with open(os.path.join(d, "program.ola")) as f:
        code = f.read()
    packet = f"""# REPAIR PACKET — {name}, round {state['round']}

## Spec (the intent — do not change it)
{state['spec']}

## Faults (from the Ola checker — repair exactly these)
```json
{json.dumps(result, indent=1)}
```

## Current program
```ola
{code}```

## Instructions for the model in the seat
Return the COMPLETE repaired program. Fix only what the faults name.
Keep the vows and examples intact unless a fault names them — they are
the spec in machine-checkable form. Do not weaken a vow or delete an
example to make a fault go away; that is cheating the spec — and it
no longer works: the driver's vow gate mechanically compares every
repair against the seated program and the original draft, and REFUSES
one that removes a vow, relaxes a vow's terms, or deletes an example.
"""
    with open(os.path.join(d, "packet.md"), "w") as f:
        f.write(packet)
    return os.path.join(d, "packet.md")

def do_check(name):
    state = load_state(name)
    program = os.path.join(proj_dir(name), "program.ola")
    result = run_checker(program, proj_dir(name))
    if result.get("ok"):
        state["status"] = "verified"
        state["history"].append(
            {"round": state["round"], "faults": []})
        save_state(name, state)
        print(f"✓ VERIFIED — round {state['round']}: "
              f"{result.get('checks_passed')} checks passed, "
              f"powers {result.get('powers')}")
        return 0
    faults = result.get("faults", [])
    state["history"].append(
        {"round": state["round"],
         "faults": [f["kind"] for f in faults]})
    if state["round"] >= MAX_ROUNDS:
        state["status"] = "stuck"
        save_state(name, state)
        print(f"✗ STUCK at round {state['round']} — unresolved faults:")
        for f in faults:
            print(f"  [{f['kind']}] {f['message']}")
        return 1
    state["status"] = "needs_repair"
    save_state(name, state)
    packet = write_packet(name, state, result)
    print(f"round {state['round']}: {len(faults)} fault(s) — "
          f"repair packet written to {packet}")
    for f in faults:
        print(f"  [{f['kind']}] {f['message']}")
    return 1

def cmd_new(name, spec):
    d = proj_dir(name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "spec.md"), "w") as f:
        f.write(spec + "\n")
    save_state(name, {"name": name, "spec": spec, "round": 0,
                      "status": "awaiting_draft", "history": []})
    print(f"forge project '{name}' created — spec recorded. "
          f"The seat is open: place a draft.")

def cmd_place(name, draft_path, is_repair):
    state = load_state(name)
    with open(draft_path) as f:
        code = f.read()
    d = proj_dir(name)
    program_path = os.path.join(d, "program.ola")
    baseline_path = os.path.join(d, "baseline.ola")
    # THE VOW GATE: the seat can never move to a program whose
    # vows are weaker than the ones already seated, nor weaker
    # than the project's original draft. A refusal seats nothing,
    # consumes no round, and is recorded in the round history.
    anchors = []
    if os.path.exists(program_path):
        with open(program_path) as f:
            anchors.append(f.read())
    if os.path.exists(baseline_path):
        with open(baseline_path) as f:
            anchors.append(f.read())
    problems, seen = [], set()
    for anchor in anchors:
        for p in vow_problems(anchor, code):
            if p not in seen:
                seen.add(p)
                problems.append(p)
    if problems:
        state["history"].append(
            {"round": state["round"], "vow_refusal": problems})
        save_state(name, state)
        label = "REPAIR" if is_repair else "DRAFT"
        print(f"✗ {label} REFUSED — it weakens a vow:")
        for p in problems:
            print(f"  [vow] {p}")
        print("The program in the seat is unchanged. A repair may "
              "strengthen a vow or leave it intact — never relax one.")
        return 1
    with open(program_path, "w") as f:
        f.write(code)
    if not os.path.exists(baseline_path) \
            and _structure(code) is not None:
        with open(baseline_path, "w") as f:
            f.write(code)   # the original draft: the ship anchor
    state["round"] += 1
    state["status"] = "drafted"
    save_state(name, state)
    label = "repair" if is_repair else "draft"
    print(f"{label} placed — round {state['round']}. Checking…")
    return do_check(name)

def cmd_ship(name):
    state = load_state(name)
    if state["status"] != "verified":
        print(f"✗ cannot ship: status is '{state['status']}', "
              f"not 'verified'. The forge ships only verified programs.")
        return 1
    d = proj_dir(name)
    program = os.path.join(d, "program.ola")
    baseline_path = os.path.join(d, "baseline.ola")
    if os.path.exists(baseline_path):
        # the gate again at the door: even a hand-edited
        # program.ola cannot ship weaker than the original draft
        with open(baseline_path) as f:
            base = f.read()
        with open(program) as f:
            current = f.read()
        problems = vow_problems(base, current)
        if problems:
            print("✗ cannot ship: the program in the seat is "
                  "weaker than the original draft's vows:")
            for p in problems:
                print(f"  [vow] {p}")
            return 1
    r = subprocess.run([PY, os.path.join(ROOT, "eri3.py"), "program.ola",
                        "--receipts"], capture_output=True, text=True,
                       cwd=d)
    if r.returncode != 0:
        print("✗ the verified program failed at runtime:")
        print(r.stdout + r.stderr)
        return 1
    v = subprocess.run([PY, os.path.join(ROOT, "eri3.py"), "verify",
                        program + ".receipts.json"],
                       capture_output=True, text=True)
    with open(program) as f:
        code = f.read()
    code_hash = hashlib.sha256(code.encode()).hexdigest()[:16]
    rounds = "\n".join(
        f"- round {h['round']}: "
        + (", ".join(h["faults"]) if h["faults"] else "clean")
        for h in state["history"])
    report = f"""# FORGE REPORT — {name}

## Spec
{state['spec']}

## The loop
{rounds}
Verified at round {state['round']}.

## Runtime output
```
{r.stdout.strip()}
```

## Receipt verification
{v.stdout.strip()}

## Final program (sha {code_hash}…)
```ola
{code}```
"""
    with open(os.path.join(d, "FORGE-REPORT.md"), "w") as f:
        f.write(report)
    state["status"] = "shipped"
    save_state(name, state)
    print(f"✓ SHIPPED — report at {os.path.join(d, 'FORGE-REPORT.md')}")
    print(r.stdout.strip())
    print(v.stdout.strip())
    return 0

def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    cmd = args[0]
    if cmd == "new":
        name = args[1]
        spec = args[args.index("--spec") + 1]
        cmd_new(name, spec)
        return 0
    if cmd == "draft":
        return cmd_place(args[1], args[2], is_repair=False)
    if cmd == "apply":
        return cmd_place(args[1], args[2], is_repair=True)
    if cmd == "check":
        return do_check(args[1])
    if cmd == "ship":
        return cmd_ship(args[1])
    if cmd == "status":
        print(json.dumps(load_state(args[1]), indent=1))
        return 0
    print(f"unknown command {cmd!r}")
    return 1

if __name__ == "__main__":
    sys.exit(main())
