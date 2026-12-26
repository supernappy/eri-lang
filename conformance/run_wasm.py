#!/usr/bin/env python3
"""Eri WASM conformance runner (gap G4): every case in cases/*.ola
run through the WASM backend (eriw.py build -> clang wasm32 ->
node harness) in an isolated temp dir with the same fixed test
identity and pinned stores as run_conformance.py. Expected
outcomes are expected.json (the interpreter's recorded
behaviour). Each case is classified exactly one of:

  AGREES          rc/stdout/fault-name/head all equal expected
                  (case 41 counts as AGREES under SPEC SS12
                  D-syntax: both backends refuse pre-run and the
                  wording is host-shaped)
  REFUSES-BY-NAME the compile refusal names a feature in the
                  standing WASM refusal set below (eriw's header:
                  the shed builtins other than pay, serve, ws_*
                  channels, granted http_fetch, files, tensors/ML,
                  atomic, tabulate, retain segmentation,
                  and undefined names)
  DIVERGES        anything else — the hard gate is zero of these

Usage: run_wasm.py   (writes wasm-results.json beside this file;
expected.json and results.json are never touched)
"""
import sys, os, json, subprocess, tempfile, shutil, glob, re
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
FAULT_RE = re.compile(r"([A-Z][A-Z ]{2,}?(?:BROKEN|EXCEEDED|DENIED|REFUSED|FAULT|DIVERGED|LOOP|TOO LARGE)|RECEIPT CHAIN BROKEN|TESTIMONY BROKEN|MODULE REFUSED|CAPABILITY DENIED|VOW BROKEN|SHAPE BROKEN|BUDGET EXCEEDED|BUDGET BROKEN|PAY REFUSED|TRANSFER REFUSED|DEAL REFUSED|LISTING REFUSED|CHANNEL REFUSED|GRADIENT REFUSED|ARITHMETIC FAULT|RETAIN BROKEN|LAZY LOOP|STACK BROKEN|TENSOR TOO LARGE|GRAPH SEAL BROKEN)")
def fault_name(text):
    m = FAULT_RE.search(text or "")
    return m.group(1).strip() if m else None
def run(cmd, cwd, env, timeout=120):
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -99, "", "<timeout>"
def head_of(path):
    try:
        with open(path) as f: data = json.load(f)
        if isinstance(data, list) and data: return data[-1]["hash"]
    except Exception: pass
    return None
def one(path, identity_src):
    name = os.path.basename(path)
    tmp = tempfile.mkdtemp(prefix="eriw-conf-")
    env = dict(os.environ)
    for k, sub in (("OLA_COMMONS","commons"),("OLA_LEDGER","ledger"),("OLA_FRAGMENTS","fragments")):
        env[k] = os.path.join(tmp, sub)
    env["OLA_IDENTITY"] = os.path.join(tmp, "identity.json")
    if identity_src: shutil.copy(identity_src, env["OLA_IDENTITY"])
    local = os.path.join(tmp, name); shutil.copy(path, local)
    shutil.copytree(os.path.join(ROOT,"std"), os.path.join(tmp,"std"))
    out = {"case": name[:-4]}
    rc, so, se = run([PY, os.path.join(ROOT,"eriw.py"), "run", local, "--receipts"], tmp, env)
    if "eriw: REFUSED:" in se:
        out.update(rc=-98, stdout="", fault=fault_name(se) or "COMPILE REFUSED",
                   head=None, compile_error=se.strip()[:600])
        shutil.rmtree(tmp, ignore_errors=True); return out
    prog = "\n".join(l for l in so.splitlines() if not l.startswith(("⛓","✍")))
    out.update(rc=rc, stdout=prog, fault=fault_name(se) or fault_name(so),
               head=head_of(local + ".receipts.json"))
    shutil.rmtree(tmp, ignore_errors=True); return out
# eriw's standing named-refusal set (eriw.py's header): every
# power / shed builtin, serve, the ws_* channels, http_fetch,
# files, tensors and ML, atomic, lazy/tabulate, retain.
# A case belongs here only when a feature it uses is refused;
# the refusal counts only if the compile error names a token.
WASM_REFUSALS = {
 # BETTER W1B: 09-12, 24, 25, 27, 43, 46 moved to AGREE —
 # their entries are gone from this table on purpose, so a
 # future refusal of a moved case classifies DIVERGES, never
 # silently refuses-by-name again.
 "13-atomic-rollback": ["'atomic'", "'pay'"],
 # 19-23 (tensor/ML/autograd) moved to AGREE in the
 # completeness pass — entries removed on purpose.
 "26-retain": ["'retain'", "'pay'"],
 "28-identity": ["'my_key'", "'fingerprint'", "'sign'", "'verify_claim'"],
 "29-commons": ["'claim'", "'read_claims'"],
 "30-money-ledger": ["'issue'", "'transfer'", "'balance'", "'my_key'"],
 "31-transfer-negative": ["'issue'", "'transfer'"],
 "32-deal-self-refusal": ["'issue'", "'deal_offer'"],
 "33-discovery": ["'list_service'", "'discover'", "'directory'"],
 "34-genologos": ["'write_file'", "'scatter'", "'assemble'"],
 # 35 (import, compile-time module expansion) moved to AGREE
 # in the N7 follow-up — entry removed on purpose.
 "37-serve-compile": ["'serve'"],
 "38-channel-compile": ["'ws_connect'"],
 "40-halt": ["'halt'"],
 "42-files": ["'write_file'", "'read_file'"],
 # BETTER W1B completeness pass: 47-50 (parallel, declared
 # order) and 18 (undefined name, positioned runtime fault)
 # moved to AGREE — entries removed so any regression
 # classifies DIVERGES, not refuses-by-name.
}
WASM_NAMED_CODEGEN_REFUSALS = {}
def classify(r, e):
    if e and r["rc"]==e["rc"] and r["stdout"]==e["stdout"] and r["fault"]==e["fault"] and r["head"]==e["head"]:
        return "agrees", "rc/stdout/fault/head all match expected"
    ce = r.get("compile_error") or ""
    if r["case"] == "41-syntax-error" and r["rc"] == -98:
        return "agrees", "conforming pre-run refusal (D-syntax: both backends refuse pre-run; wording is host-shaped)"
    for table, label in ((WASM_REFUSALS, "standing named-refusal set (eriw header)"),
                         (WASM_NAMED_CODEGEN_REFUSALS, "eriw codegen refuses by name; checker refuses pre-run too")):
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
    ident = os.path.join(CONF, "test-identity.json")
    cases = sorted(glob.glob(os.path.join(CONF,"cases","*.eri")))
    expected = {e["case"]: e for e in json.load(open(os.path.join(CONF,"expected.json")))}
    results = []
    counts = {"agrees": 0, "refuses_by_name": 0, "diverges": 0}
    for c in cases:
        r = one(c, ident if os.path.exists(ident) else None)
        cls, note = classify(r, expected.get(r["case"]))
        r["class"] = cls; r["class_note"] = note
        counts[cls] += 1
        results.append(r)
        print(f"wasm {r['case']:<28} {cls:<16} {note}")
    json.dump({"summary": counts, "total": len(results), "wasm": results},
              open(os.path.join(CONF,"wasm-results.json"),"w"), indent=1)
    print("wasm summary:", counts, "of", len(results))
    return 0
if __name__ == "__main__":
    sys.exit(main())
