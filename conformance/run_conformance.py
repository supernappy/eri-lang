#!/usr/bin/env python3
"""Ola conformance runner: every case in cases/*.ola run under BOTH
backends (eri3.py interpreter; eric.py -> node) in an isolated temp
dir with a FIXED test identity and pinned stores. Expected outcomes
(expected.json) are the interpreter's recorded behaviour (the spec
takes the interpreter's side except where SPEC.md rules otherwise);
a case PASSES a backend when exit code, program stdout, fault name
and receipt chain head all match the expected record. JS divergences
are reported by name, never silently normalised.
Usage: run_conformance.py [--record] [--backend interp|js|both]
  --record  (re)write expected.json from the interpreter runs.
  --backend native  run ONLY the native backend (erin.py -> C
    binary) through every case and write native-results.json
    (sibling artifact; results.json and expected.json untouched).
    Each case is classified AGREES / REFUSES-BY-NAME / DIVERGES
    per SPEC SS12's native position (erin refuses the shed and
    all powers by name; a refusal counts only when it names the
    feature). A separate runner mode — rather than a third lane
    in the default run — because a native case costs a full C
    build (~seconds each) and the standing interp/JS verdict in
    results.json must stay byte-stable between native runs.
"""
import sys, os, json, subprocess, tempfile, shutil, glob, re
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
FAULT_RE = re.compile(r"([A-Z][A-Z ]{2,}?(?:BROKEN|EXCEEDED|DENIED|REFUSED|FAULT|DIVERGED|LOOP|TOO LARGE)|RECEIPT CHAIN BROKEN|TESTIMONY BROKEN|MODULE REFUSED|CAPABILITY DENIED|VOW BROKEN|SHAPE BROKEN|BUDGET EXCEEDED|BUDGET BROKEN|PAY REFUSED|TRANSFER REFUSED|DEAL REFUSED|LISTING REFUSED|CHANNEL REFUSED|GRADIENT REFUSED|ARITHMETIC FAULT|RETAIN BROKEN|LAZY LOOP|STACK BROKEN|TENSOR TOO LARGE|GRAPH SEAL BROKEN)")
def fault_name(text):
    m = FAULT_RE.search(text or "")
    return m.group(1).strip() if m else None
def run(cmd, cwd, env, timeout=25):
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -99, "", "<timeout>"
def head_of(path):
    # plain chain: last entry hash. segmented family: manifest head.
    try:
        with open(path) as f: data = json.load(f)
        if isinstance(data, list) and data: return data[-1]["hash"]
    except Exception: pass
    man = os.path.join(os.path.dirname(path), os.path.basename(path).replace(".receipts.json","") + ".manifest.json")
    # segmented files sit beside the receipts path with known suffixes
    for cand in glob.glob(os.path.join(os.path.dirname(path), "*.manifest.json")):
        try:
            with open(cand) as f: m = json.load(f)
            if "head" in m: return "SEG:" + m["head"]
        except Exception: pass
    return None
def one(path, backend, identity_src):
    name = os.path.basename(path)
    tmp = tempfile.mkdtemp(prefix="ola-conf-")
    env = dict(os.environ)
    for k, sub in (("OLA_COMMONS","commons"),("OLA_LEDGER","ledger"),("OLA_FRAGMENTS","fragments")):
        env[k] = os.path.join(tmp, sub)
    env["OLA_IDENTITY"] = os.path.join(tmp, "identity.json")
    if identity_src: shutil.copy(identity_src, env["OLA_IDENTITY"])
    local = os.path.join(tmp, name); shutil.copy(path, local)
    shutil.copytree(os.path.join(ROOT,"std"), os.path.join(tmp,"std"))
    out = {"case": name[:-4]}
    crc, cout, cerr = run([PY, os.path.join(ROOT,"eri4.py"),"check","--json",local], tmp, env)
    try:
        cj = json.loads(cout); out["check_ok"] = cj.get("ok"); out["check_faults"] = sorted({f.get("kind","?") for f in cj.get("faults",[])})
    except Exception:
        out["check_ok"] = None; out["check_faults"] = ["<unparsed>"]
    if backend == "interp":
        rc, so, se = run([PY, os.path.join(ROOT,"eri3.py"), local, "--receipts"], tmp, env)
        rp = local + ".receipts.json"
    elif backend == "native":
        binp = os.path.join(tmp, "prog")
        crc2, co, ce = run([PY, os.path.join(ROOT,"erin.py"), local, "-o", binp], tmp, env, timeout=180)
        if crc2 != 0:
            out.update(rc=-98, stdout="", fault=fault_name(ce+co) or "COMPILE REFUSED", head=None, compile_error=(ce+co).strip()[:600])
            shutil.rmtree(tmp, ignore_errors=True); return out
        rc, so, se = run([binp, "--receipts"], tmp, env)
        rp = binp + ".receipts.json"
    else:
        js = os.path.join(tmp, "out.js")
        crc2, co, ce = run([PY, os.path.join(ROOT,"eric.py"), local, "-o", js], tmp, env)
        if crc2 != 0:
            out.update(rc=-98, stdout="", fault=fault_name(ce+co) or "COMPILE REFUSED", head=None, compile_error=(ce+co).strip()[:300])
            shutil.rmtree(tmp, ignore_errors=True); return out
        rc, so, se = run(["node", js, "--receipts"], tmp, env)
        rp = js + ".receipts.json"
    # program stdout = stdout minus the receipts banner lines
    prog = "\n".join(l for l in so.splitlines() if not l.startswith(("⛓","✍")))
    out.update(rc=rc, stdout=prog, fault=fault_name(se) or fault_name(so), head=head_of(rp))
    shutil.rmtree(tmp, ignore_errors=True); return out
# Native (erin.py) standing named-refusal set, from erin.py's own
# header + codegen and SPEC SS12: every power / shed builtin, serve,
# the ws_* channels, http_fetch, atomic, import, lazy/tabulate,
# retain, and budgets on powers (only 'budget tensor' is carried).
# A case belongs here only when its FIRST refused feature is one of
# these; the refusal counts (class b) only if the compile error
# names at least one listed token.
NATIVE_REFUSALS = {
 "09-grant-missing": ["'pay'"],
 "10-pay-ok": ["budget money", "'pay'"],
 "11-budget-exceeded": ["budget money", "'pay'"],
 "12-pay-negative": ["budget money", "'pay'"],
 "13-atomic-rollback": ["budget money", "'atomic'", "'pay'"],
 "24-lazy": ["'lazy'", "'pay'"],
 "25-lazy-loop": ["'lazy'"],
 "26-retain": ["'retain'", "'pay'"],
 "27-retain-broken": ["'retain'"],
 "28-identity": ["'my_key'", "'fingerprint'", "'sign'", "'verify_claim'"],
 "29-commons": ["'claim'", "'read_claims'"],
 "30-money-ledger": ["'issue'", "'transfer'", "'balance'", "'my_key'"],
 "31-transfer-negative": ["'issue'", "'transfer'"],
 "32-deal-self-refusal": ["'issue'", "'deal_offer'"],
 "33-discovery": ["'list_service'", "'discover'", "'directory'"],
 "34-genologos": ["'write_file'", "'scatter'", "'assemble'"],
 "35-stdlib-import": ["'import'"],
 "37-serve-compile": ["'serve'"],
 "38-channel-compile": ["'ws_connect'"],
 "40-halt": ["'halt'"],
 "42-files": ["'write_file'", "'read_file'"],
 "43-httpfetch-nogrant": ["'http_fetch'"],
 "46-float-receipt-detail": ["'pay'"],
 # structured concurrency (SPEC §13): erin refuses 'parallel'
 # by name at compile time; the interpreter and JS carry it
 "47-parallel-sums": ["'parallel'"],
 "48-parallel-budget-partition": ["'parallel'"],
 "49-parallel-branch-fault": ["'parallel'"],
 "50-parallel-nondet-refusal": ["'parallel'"],
}
# erin also refuses an undefined name by name at compile time (its
# codegen position; eri4 likewise refuses it pre-run). Class (b)
# with the token that must be named.
NATIVE_NAMED_CODEGEN_REFUSALS = {"18-checker-undefined": ["undefined name"]}
def classify_native(r, e):
    """Exactly one of agrees / refuses_by_name / diverges."""
    if e and r["rc"]==e["rc"] and r["stdout"]==e["stdout"] and r["fault"]==e["fault"] and r["head"]==e["head"]:
        return "agrees", "rc/stdout/fault/head all match expected"
    ce = r.get("compile_error") or ""
    if r["case"] == "41-syntax-error" and r["rc"] == -98:
        return "agrees", "conforming pre-run refusal (D-syntax: both backends refuse pre-run; wording is host-shaped)"
    for table, label in ((NATIVE_REFUSALS, "standing named-refusal set (SPEC SS12 / erin header)"),
                         (NATIVE_NAMED_CODEGEN_REFUSALS, "erin codegen refuses by name; checker refuses pre-run too")):
        toks = table.get(r["case"])
        if toks and r["rc"] == -98 and any(t in ce for t in toks):
            hit = next(t for t in toks if t in ce)
            return "refuses_by_name", f"compile refusal names {hit} — {label}"
    diffs = []
    if e:
        if r["rc"] != e["rc"]: diffs.append(f"rc {r['rc']} != {e['rc']}")
        if r["stdout"] != e["stdout"]: diffs.append("stdout differs")
        if r["fault"] != e["fault"]: diffs.append(f"fault {r['fault']!r} != {e['fault']!r}")
        if r["head"] != e["head"]: diffs.append("head differs")
    return "diverges", "; ".join(diffs) or "no expected record"
def main():
    args = sys.argv[1:]
    record = "--record" in args
    # fixed test identity: generate once, keep in conformance/
    ident = os.path.join(CONF, "test-identity.json")
    if not os.path.exists(ident):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp,"k.ola"); open(p,"w").write('grant identity\nprint my_key()\n')
        env = dict(os.environ); env["OLA_IDENTITY"] = ident
        run([PY, os.path.join(ROOT,"eri3.py"), p], tmp, env)
        shutil.rmtree(tmp, ignore_errors=True)
    cases = sorted(glob.glob(os.path.join(CONF,"cases","*.eri")))
    exp_path = os.path.join(CONF,"expected.json")
    expected = {}
    if os.path.exists(exp_path):
        expected = {e["case"]: e for e in json.load(open(exp_path))}
    if "--backend" in args and args[args.index("--backend") + 1] == "native":
        native = []
        counts = {"agrees": 0, "refuses_by_name": 0, "diverges": 0}
        for c in cases:
            r = one(c, "native", ident if os.path.exists(ident) else None)
            cls, note = classify_native(r, expected.get(r["case"]))
            r["class"] = cls; r["class_note"] = note
            counts[cls] += 1
            native.append(r)
            print(f"native {r['case']:<28} {cls:<16} {note}")
        json.dump({"summary": counts, "total": len(native), "native": native},
                  open(os.path.join(CONF,"native-results.json"),"w"), indent=1)
        print("native summary:", counts, "of", len(native))
        return 0
    results = {"interp": [], "js": []}
    new_expected = []
    for c in cases:
        ri = one(c, "interp", ident if os.path.exists(ident) else None)
        if record or ri["case"] not in expected:
            new_expected.append({k: ri[k] for k in ("case","rc","stdout","fault","head","check_ok","check_faults")})
        results["interp"].append(ri)
        rj = one(c, "js", ident if os.path.exists(ident) else None)
        results["js"].append(rj)
    if record or new_expected:
        merged = {e["case"]: e for e in expected.values()} if not record else {}
        for e in new_expected: merged[e["case"]] = e
        json.dump(sorted(merged.values(), key=lambda e: e["case"]), open(exp_path,"w"), indent=1)
        expected = merged
    # Spec-conforming JS compile refusals (SPEC SS10): these verbs are
    # interpreter-only; the JS backend MUST refuse them by name at
    # compile time. That refusal IS the conforming JS outcome.
    JS_REFUSAL = {"37-serve-compile": "serve", "38-channel-compile": "ws_connect",
                  "43-httpfetch-nogrant": "http_fetch",
                  # serve is interpreter-only (SPEC §9), so the JS
                  # backend's compile-time refusal naming it is the
                  # conforming outcome for a branch that calls it
                  # (SPEC §13) — the interpreter refuses it at
                  # block entry with PARALLEL REFUSED
                  "50-parallel-nondet-refusal": "serve"}
    SKIP_INTERP = {"37-serve-compile"}  # serve blocks by design; no finite interp outcome
    summary = {}
    divergences = []
    for be in ("interp","js"):
        passed = 0
        for r in results[be]:
            e = expected.get(r["case"])
            ok = e and r["rc"]==e["rc"] and r["stdout"]==e["stdout"] and r["fault"]==e["fault"] and r["head"]==e["head"]
            if be=="js" and r["case"] in JS_REFUSAL:
                ok = r["rc"]==-98 and JS_REFUSAL[r["case"]] in (r.get("compile_error") or "")
                r["conforming_refusal"] = bool(ok)
            if be=="js" and r["case"]=="41-syntax-error":
                ok = r["rc"]==-98  # both backends refuse pre-run; wording is host-shaped
                r["conforming_refusal"] = bool(ok)
            if be=="interp" and r["case"] in SKIP_INTERP:
                ok = True; r["pass_note"] = "blocking verb — no finite interpreter outcome; JS refusal is the conformance point"
            r["pass"] = bool(ok); passed += bool(ok)
            if be=="js" and not ok:
                divergences.append({"case": r["case"], "expected": {k: e[k] for k in ("rc","fault","head")} if e else None,
                                    "js": {k: r.get(k) for k in ("rc","fault","head")},
                                    "stdout_same": e and r["stdout"]==e["stdout"]})
        summary[be] = f"{passed}/{len(results[be])}"
    json.dump({"summary": summary, "interp": results["interp"], "js": results["js"], "divergences": divergences},
              open(os.path.join(CONF,"results.json"),"w"), indent=1)
    print("interp:", summary["interp"], " js:", summary["js"])
    for d in divergences: print("DIVERGENCE", d["case"], "expected", d["expected"], "js", d["js"], "stdout_same", d["stdout_same"])
    return 0
if __name__ == "__main__": sys.exit(main())
