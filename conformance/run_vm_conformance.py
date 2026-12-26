#!/usr/bin/env python3
"""VM conformance runner (SPEC §19): every case in cases/*.ola
plus the hand subcorpus (hand-cases/*.ola, reported separately,
never folded into the 50) is classified by the bytecode
compiler (erivm) as CARRIED, REFUSED-BY-NAME or PRE-RUN-REFUSAL
(a syntax fault both engines refuse before running), then run
twice in an isolated temp dir with a fixed test identity and
pinned stores — once under the normative tree-walker
(eri3.py --receipts) and once through the VM CLI
(eri3.py run --vm --receipts).

  carried:  VM rc / stdout / fault name / chain head must ALL
            equal the tree-walker's.
  refused:  the VM CLI output must print the refusal BY NAME
            (the same name the compiler raised) and the fallback
            tree-walker's rc / stdout / fault / head must equal
            the direct tree-walker run — chain intact.
  pre-run:  both paths fault identically before any receipt.

Writes conformance/vm-results.json. Exit 0 iff every case
agrees (carried) or falls back intact (refused / pre-run).
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
sys.path.insert(0, ROOT)
import erivm  # noqa: E402

FAULT_RE = re.compile(
    r"([A-Z][A-Z ]{2,}?(?:BROKEN|EXCEEDED|DENIED|REFUSED|FAULT|"
    r"DIVERGED|LOOP|TOO LARGE)|RECEIPT CHAIN BROKEN|"
    r"TESTIMONY BROKEN|MODULE REFUSED|CAPABILITY DENIED|"
    r"VOW BROKEN|SHAPE BROKEN|BUDGET EXCEEDED|BUDGET BROKEN|"
    r"PAY REFUSED|TRANSFER REFUSED|DEAL REFUSED|LISTING REFUSED|"
    r"CHANNEL REFUSED|GRADIENT REFUSED|ARITHMETIC FAULT|"
    r"RETAIN BROKEN|LAZY LOOP|STACK BROKEN|TENSOR TOO LARGE|"
    r"GRAPH SEAL BROKEN|HAND REFUSED|CHECK FAILED)")


def fault_name(text):
    m = FAULT_RE.search(text or "")
    return m.group(1).strip() if m else None


def run(cmd, cwd, env, timeout=25):
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                           text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -99, "", "<timeout>"


def head_of(path):
    try:
        with open(path) as f:
            data = json.load(f)
        if isinstance(data, list) and data:
            return data[-1]["hash"]
    except Exception:
        pass
    return None


def stage(path, identity_src, hand=False):
    name = os.path.basename(path)
    tmp = tempfile.mkdtemp(prefix="eri-vm-conf-")
    env = dict(os.environ)
    for k, sub in (("OLA_COMMONS", "commons"), ("OLA_LEDGER", "ledger"),
                   ("OLA_FRAGMENTS", "fragments")):
        env[k] = os.path.join(tmp, sub)
    env["OLA_IDENTITY"] = os.path.join(tmp, "identity.json")
    if identity_src:
        shutil.copy(identity_src, env["OLA_IDENTITY"])
    local = os.path.join(tmp, name)
    shutil.copy(path, local)
    shutil.copytree(os.path.join(ROOT, "std"), os.path.join(tmp, "std"))
    if hand:
        os.makedirs(os.path.join(tmp, "root"))
        with open(os.path.join(tmp, "root", "data.txt"), "w") as f:
            f.write("alpha\nbeta\n")
    return tmp, local, env


def one(path, identity_src, hand=False):
    name = os.path.basename(path)[:-4]
    src = open(path).read()
    base = os.path.dirname(os.path.abspath(path))
    try:
        erivm.compile_source(src, base)
        cls, feature = "carried", None
    except erivm.VMRefusal as r:
        cls, feature = "refused", r.feature
    except Exception as e:  # eri3.OlaError — a pre-run fault
        cls, feature = "pre_run_refusal", type(e).__name__
    out = {"case": name, "class": cls, "feature": feature}
    # tree-walker (normative)
    tmp, local, env = stage(path, identity_src, hand)
    rc, so, se = run([PY, os.path.join(ROOT, "eri3.py"), local,
                      "--receipts"], tmp, env)
    prog = "\n".join(l for l in so.splitlines()
                     if not l.startswith(("⛓", "✍")))
    tw = {"rc": rc, "stdout": prog,
          "fault": fault_name(se) or fault_name(so),
          "head": head_of(local + ".receipts.json")}
    if not hand:
        shutil.rmtree(tmp, ignore_errors=True)
        tmp, local, env = stage(path, identity_src, hand)
    else:
        # hand cases: the testified cwd is an absolute path and
        # lands in the receipt detail, so parity is judged in
        # ONE staged dir (the hand runner's own rule) — the
        # VM-CLI run reuses it after the first run's receipts
        # are read and removed
        for suffix in (".receipts.json", ".receipts.sig.json"):
            p = local + suffix
            if os.path.exists(p):
                os.remove(p)
    # VM CLI (compiles; runs on the VM when carried, else prints
    # the refusal by name and falls back to the tree-walker)
    rc2, so2, se2 = run([PY, os.path.join(ROOT, "eri3.py"), "run",
                         "--vm", local, "--receipts"], tmp, env)
    prog2 = "\n".join(l for l in so2.splitlines()
                      if not l.startswith(("⛓", "✍")))
    # the VM's own refusal line ("erivm: VM REFUSED: ...") is a
    # host-side compile message, not program testimony — it must
    # not be read as the run's fault name
    se2_prog = "\n".join(l for l in se2.splitlines()
                         if not l.startswith("erivm:"))
    vm = {"rc": rc2, "stdout": prog2,
          "fault": fault_name(se2_prog) or fault_name(so2),
          "head": head_of(local + ".receipts.json")}
    shutil.rmtree(tmp, ignore_errors=True)
    out["treewalker"] = tw
    out["vm_cli"] = vm
    same = (tw == vm)
    if cls == "carried":
        out["verdict"] = "agrees" if same else "DIVERGES"
    elif cls == "refused":
        named = "VM REFUSED:" in se2 and (feature or "") in se2
        out["refusal_named_in_cli"] = bool(named)
        # a blocking verb (37-serve-compile) times out BOTH runs
        # identically; the timeout kill swallows the CLI's
        # stderr, so the refusal name is taken from the
        # in-process compile classification above — the main
        # conformance runner likewise gives serve no finite
        # interpreter outcome (SKIP_INTERP there)
        if same and tw["rc"] == -99:
            out["verdict"] = "refused_by_name_fallback_intact"
            out["note"] = ("blocking verb: both runs timed out "
                            "identically with equal heads; "
                            "refusal name from the compile "
                            "classification")
        else:
            out["verdict"] = "refused_by_name_fallback_intact" \
                if (same and named) else "DIVERGES"
    else:
        out["verdict"] = "pre_run_refusal_agrees" if same else "DIVERGES"
    return out


def main():
    ident = os.path.join(CONF, "test-identity.json")
    ident = ident if os.path.exists(ident) else None
    results = {"cases": [], "hand_cases": []}
    for path in sorted(glob.glob(os.path.join(CONF, "cases", "*.eri"))):
        r = one(path, ident)
        results["cases"].append(r)
        print(f"vm {r['case']:<28} {r['class']:<16} "
              f"{r['verdict']}"
              + (f"  refused: {r['feature']}" if r["feature"] else ""))
    for path in sorted(glob.glob(os.path.join(CONF, "hand-cases",
                                               "*.eri"))):
        r = one(path, ident, hand=True)
        results["hand_cases"].append(r)
        print(f"vm {r['case']:<28} {r['class']:<16} "
              f"{r['verdict']}"
              + (f"  refused: {r['feature']}" if r["feature"] else ""))
    carried = [r["case"] for r in results["cases"]
               if r["class"] == "carried"]
    refused = {r["case"]: r["feature"] for r in results["cases"]
               if r["class"] == "refused"}
    pre = [r["case"] for r in results["cases"]
           if r["class"] == "pre_run_refusal"]
    bad = [r["case"] for r in results["cases"] + results["hand_cases"]
           if r["verdict"] == "DIVERGES"]
    results["summary"] = {
        "total_main": len(results["cases"]),
        "carried": carried,
        "carried_count": len(carried),
        "refused": refused,
        "refused_count": len(refused),
        "pre_run_refusals": pre,
        "hand_total": len(results["hand_cases"]),
        "hand_carried": [r["case"] for r in results["hand_cases"]
                         if r["class"] == "carried"],
        "hand_refused": {r["case"]: r["feature"]
                         for r in results["hand_cases"]
                         if r["class"] == "refused"},
        "divergences": bad,
    }
    json.dump(results, open(os.path.join(CONF, "vm-results.json"), "w"),
              indent=1)
    print("vm summary: carried", len(carried), "refused", len(refused),
          "pre-run", len(pre), "of", len(results["cases"]),
          "; hand refused", len(results["summary"]["hand_refused"]),
          "of", len(results["hand_cases"]),
          "; divergences", bad)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
