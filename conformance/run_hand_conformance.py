#!/usr/bin/env python3
"""Hand conformance runner (SPEC §15) — SEPARATE subcorpus.

Runs conformance/hand-cases/*.ola under interp / JS / native /
WASM in isolated temp dirs (a root/ with data.txt is staged) and
writes conformance/hand-results.json. Per-backend hand counts are
reported separately and are NEVER folded into the 50-case main
corpus counts (conformance/results.json is untouched).

Verdicts: interp = the recorded expectation (rc + fault name);
js = AGREE when rc/stdout/head match interp (hand table over
child_process), REFUSES-BY-NAME for the fault cases it also
refuses at runtime by name is not expected — JS carries the hand;
native = AGREE when rc/stdout/head match interp — the native
backend CARRIES the hand since buildable item 3(b) (SPEC §15);
WASM = REFUSES-BY-NAME when compilation refuses naming 'hand'
(its position, re-stated in item 3(b): the freestanding host
shim has no spawn power).
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
HAND_JS = """const { spawnSync } = require("child_process");
module.exports = { hand_run(argv, cwd) {
  const r = spawnSync(argv[0], argv.slice(1), {cwd, encoding: "utf8"});
  return {exit: r.status === null ? 1 : r.status,
          stdout: r.stdout || "", stderr: r.stderr || ""}; } };
"""
FAULT_RE = re.compile(r"(HAND REFUSED|CAPABILITY DENIED|BUDGET EXCEEDED)")
EXPECT = {
    "01-hand-ok": (0, None), "02-hand-excerpt": (0, None),
    "03-hand-ungranted": (1, "CAPABILITY DENIED"),
    "04-hand-outofpolicy": (1, "HAND REFUSED"),
    "05-hand-budget": (1, "BUDGET EXCEEDED"),
    "06-hand-spawn": (1, "HAND REFUSED"),
}

def run(cmd, cwd, env_extra=None, timeout=90):
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("ERI_HAND"):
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

def head(path):
    try:
        data = json.load(open(path))
        return data[-1]["hash"] if data else None
    except Exception:
        return None

def stage(case_path):
    d = tempfile.mkdtemp(prefix="eri-hand-conf-")
    local = os.path.join(d, os.path.basename(case_path))
    shutil.copy(case_path, local)
    os.makedirs(os.path.join(d, "root"))
    open(os.path.join(d, "root", "data.txt"), "w").write("alpha\nbeta\n")
    return d, local

def main():
    cases = sorted(glob.glob(os.path.join(CONF, "hand-cases", "*.eri")))
    results = []
    counts = {"interp": {"pass": 0, "total": 0},
              "js": {"agree": 0, "diverge": 0, "total": 0},
              "native": {"agree": 0, "diverge": 0, "total": 0},
              "wasm": {"refuses_by_name": 0, "other": 0, "total": 0}}
    for c in cases:
        name = os.path.basename(c)[:-4]
        exp_rc, exp_fault = EXPECT[name]
        # interp
        d, local = stage(c)
        rc, so, se = run([PY, os.path.join(ROOT, "eri3.py"), local,
                          "--receipts"], d)
        prog_out = "\n".join(l for l in so.splitlines()
                             if not l.startswith(("⛓", "✍")))
        irec = {"rc": rc, "stdout": prog_out, "fault": fault(se),
                "head": head(local + ".receipts.json")}
        ipass = (rc == exp_rc and fault(se) == exp_fault)
        counts["interp"]["total"] += 1
        counts["interp"]["pass"] += bool(ipass)
        # js — SAME staged dir as interp: the testified cwd is an
        # absolute path, so parity is judged in one place, exactly
        # as prove_hand and prove_ffi judge it
        d2, local2 = d, local
        table = os.path.join(d2, "hand-table.js")
        open(table, "w").write(HAND_JS)
        js = os.path.join(d2, "out.js")
        crc, co, ce = run([PY, os.path.join(ROOT, "eric.py"), local2,
                           "-o", js], d2)
        if crc != 0:
            jrec = {"class": "compile_refused", "error": (co + ce)[:300]}
            counts["js"]["diverge"] += 1
        else:
            rc2, so2, se2 = run(["node", js, "--receipts"], d2,
                                {"ERI_HAND_JS": table})
            prog2 = "\n".join(l for l in so2.splitlines()
                              if not l.startswith(("⛓", "✍")))
            agree = (rc2 == rc and prog2 == prog_out
                     and head(js + ".receipts.json") == irec["head"])
            jrec = {"rc": rc2, "stdout": prog2, "fault": fault(se2),
                    "head": head(js + ".receipts.json"),
                    "class": "agree" if agree else "diverge"}
            counts["js"]["agree" if agree else "diverge"] += 1
        counts["js"]["total"] += 1
        # native — SAME staged dir as interp (the testified
        # cwd is absolute; parity is judged in one place)
        nbin = os.path.join(d, "out.native")
        crc, co, ce = run([PY, os.path.join(ROOT, "erin.py"), local,
                           "-o", nbin], d)
        if crc != 0:
            nrec = {"native": {"class": "compile_refused",
                               "error": (co + ce)[:300]}}
            counts["native"]["diverge"] += 1
        else:
            rc3, so3, se3 = run([nbin, "--receipts"], d)
            prog3 = "\n".join(l for l in so3.splitlines()
                              if not l.startswith(("⛓", "✍")))
            agree = (rc3 == rc and prog3 == prog_out
                     and head(nbin + ".receipts.json") == irec["head"])
            nrec = {"native": {"rc": rc3, "stdout": prog3,
                               "fault": fault(se3),
                               "head": head(nbin + ".receipts.json"),
                               "class": "agree" if agree else "diverge"}}
            counts["native"]["agree" if agree else "diverge"] += 1
        counts["native"]["total"] += 1
        # wasm
        for be, tool in (("wasm", "eriw.py"),):
            d3, local3 = stage(c)
            rc3, so3, se3 = run([PY, os.path.join(ROOT, tool), local3,
                                 "-o", os.path.join(d3, "x.out")], d3)
            refuses = rc3 != 0 and "hand" in (so3 + se3)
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
    out = {"subcorpus": "hand-cases (SPEC §15) — separate from the "
                        "50-case main corpus; counts never folded in",
           "counts": counts, "cases": results}
    json.dump(out, open(os.path.join(CONF, "hand-results.json"), "w"),
              indent=1)
    print("hand counts:", json.dumps(counts))
    return 0 if counts["interp"]["pass"] == counts["interp"]["total"] else 1

if __name__ == "__main__":
    sys.exit(main())
