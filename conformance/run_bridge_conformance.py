#!/usr/bin/env python3
"""Bridge conformance runner (SPEC §16) — SEPARATE subcorpus.

Runs conformance/bridge-cases/*.ola under interp / JS / native /
WASM in isolated temp dirs (the deterministic parity engine is
staged beside each case) and writes conformance/bridge-results.json.
Per-backend bridge counts are reported separately and are NEVER
folded into the 50-case main corpus counts
(conformance/results.json is untouched).

Verdicts: interp = the recorded expectation (rc + fault name);
js = AGREE when rc/stdout match interp, every receipt DETAIL is
byte-identical, and the chains are identical with wall_ms
canonicalized (wall_ms lives only in receipt data — the one field
two honest runs may differ in; see SPEC §16); native/WASM =
REFUSES-BY-NAME when compilation refuses naming 'bridge' (their
current position; see EXPANSION-BRIDGE-REPORT patch notes).
"""
import glob, hashlib, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
ENGINE = os.path.join(ROOT, "proofs", "bridge", "exhibits",
                      "parity", "parity_engine.py")
BRIDGE_JS = """const { spawnSync } = require("child_process");
module.exports = { bridge_run(engine_path, argv, cwd) {
  const t0 = Date.now();
  const r = spawnSync(engine_path, argv, {cwd, encoding: "utf8"});
  return {exit: r.status === null ? 1 : r.status,
          stdout: r.stdout || "", stderr: r.stderr || "",
          wall_ms: Date.now() - t0}; } };
"""
FAULT_RE = re.compile(r"(BRIDGE REFUSED|CAPABILITY DENIED|BUDGET EXCEEDED)")
EXPECT = {
    "01-bridge-ok": (0, None), "02-bridge-excerpt": (0, None),
    "03-bridge-ungranted": (1, "CAPABILITY DENIED"),
    "04-bridge-undeclared": (1, "BRIDGE REFUSED"),
    "05-bridge-budget": (1, "BUDGET EXCEEDED"),
    "06-bridge-escape": (1, "BRIDGE REFUSED"),
}

def run(cmd, cwd, env_extra=None, timeout=90):
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("ERI_BRIDGE"):
            del env[k]
    if env_extra:
        env.update(env_extra)
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                           text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -99, "", "<timeout>"

def fault(text):
    m = FAULT_RE.search(text or "")
    return m.group(1) if m else None

def receipts(path):
    try:
        return json.load(open(path))
    except Exception:
        return None

def canon_head(rec):
    if rec is None:
        return None
    prev = "GENESIS"
    for e in rec:
        data = e.get("data")
        if data:
            try:
                r = json.loads(data)
                if isinstance(r, dict) and "wall_ms" in r:
                    r["wall_ms"] = 0
                    data = json.dumps(r, sort_keys=True)
            except Exception:
                pass
        base = f"{e['i']}|{e['kind']}|{e['detail']}|{prev}"
        if data is not None:
            base += f"|{data}"
        prev = hashlib.sha256(base.encode()).hexdigest()
    return prev

def stage(case_path):
    d = tempfile.mkdtemp(prefix="eri-bridge-conf-")
    local = os.path.join(d, os.path.basename(case_path))
    shutil.copy(case_path, local)
    shutil.copy(ENGINE, os.path.join(d, "parity_engine.py"))
    return d, local

def main():
    cases = sorted(glob.glob(os.path.join(CONF, "bridge-cases", "*.eri")))
    results = []
    counts = {"interp": {"pass": 0, "total": 0},
              "js": {"agree": 0, "diverge": 0, "total": 0},
              "native": {"refuses_by_name": 0, "other": 0, "total": 0},
              "wasm": {"refuses_by_name": 0, "other": 0, "total": 0}}
    for c in cases:
        name = os.path.basename(c)[:-4]
        exp_rc, exp_fault = EXPECT[name]
        d, local = stage(c)
        rc, so, se = run([PY, os.path.join(ROOT, "eri3.py"), local,
                          "--receipts"], d)
        prog_out = "\n".join(l for l in so.splitlines()
                             if not l.startswith(("⛓", "✍")))
        rec_i = receipts(local + ".receipts.json")
        irec = {"rc": rc, "stdout": prog_out, "fault": fault(se),
                "head": rec_i[-1]["hash"] if rec_i else None,
                "canon_head": canon_head(rec_i)}
        ipass = (rc == exp_rc and fault(se) == exp_fault)
        counts["interp"]["total"] += 1
        counts["interp"]["pass"] += bool(ipass)
        # js — SAME staged dir as interp (absolute paths in the
        # testimony are the staged dir's, exactly as prove_bridge)
        table = os.path.join(d, "bridge-table.js")
        open(table, "w").write(BRIDGE_JS)
        js = os.path.join(d, "out.js")
        crc, co, ce = run([PY, os.path.join(ROOT, "eric.py"), local,
                           "-o", js], d)
        if crc != 0:
            jrec = {"class": "compile_refused", "error": (co + ce)[:300]}
            counts["js"]["diverge"] += 1
        else:
            if os.path.exists(os.path.join(d, "out.txt")):
                os.remove(os.path.join(d, "out.txt"))
            rc2, so2, se2 = run(["node", js, "--receipts"], d,
                                {"ERI_BRIDGE_JS": table})
            prog2 = "\n".join(l for l in so2.splitlines()
                              if not l.startswith(("⛓", "✍")))
            rec_j = receipts(js + ".receipts.json")
            details_eq = (rec_i is not None and rec_j is not None
                          and [e["detail"] for e in rec_i]
                          == [e["detail"] for e in rec_j])
            agree = (rc2 == rc and prog2 == prog_out and details_eq
                     and canon_head(rec_j) == irec["canon_head"])
            jrec = {"rc": rc2, "stdout": prog2, "fault": fault(se2),
                    "head": rec_j[-1]["hash"] if rec_j else None,
                    "canon_head": canon_head(rec_j),
                    "details_identical": details_eq,
                    "class": "agree" if agree else "diverge"}
            counts["js"]["agree" if agree else "diverge"] += 1
        counts["js"]["total"] += 1
        nrec = {}
        for be, tool in (("native", "erin.py"), ("wasm", "eriw.py")):
            d3, local3 = stage(c)
            rc3, so3, se3 = run([PY, os.path.join(ROOT, tool), local3,
                                 "-o", os.path.join(d3, "x.out")], d3)
            refuses = rc3 != 0 and "bridge" in (so3 + se3)
            nrec[be] = {"rc": rc3,
                        "class": "refuses_by_name" if refuses else "other",
                        "error": (so3 + se3).strip()[:300]}
            counts[be]["refuses_by_name" if refuses else "other"] += 1
            counts[be]["total"] += 1
            shutil.rmtree(d3, ignore_errors=True)
        results.append({"case": name, "expected_rc": exp_rc,
                        "expected_fault": exp_fault,
                        "interp": irec, "interp_pass": ipass,
                        "js": jrec, "native": nrec["native"],
                        "wasm": nrec["wasm"]})
        print(f"{name}: interp {'PASS' if ipass else 'FAIL'} "
              f"js {jrec['class']} native {nrec['native']['class']} "
              f"wasm {nrec['wasm']['class']}")
        shutil.rmtree(d, ignore_errors=True)
    out = {"subcorpus": "bridge-cases (SPEC §16) — separate from the "
                        "50-case main corpus; counts never folded in",
           "counts": counts, "cases": results}
    json.dump(out, open(os.path.join(CONF, "bridge-results.json"), "w"),
              indent=1)
    print("bridge counts:", json.dumps(counts))
    return 0 if counts["interp"]["pass"] == counts["interp"]["total"] else 1

if __name__ == "__main__":
    sys.exit(main())
