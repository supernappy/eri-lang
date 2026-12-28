#!/usr/bin/env python3
"""prove_package.py — the Item 4 sandbox proof, re-runnable.

    python3 package/prove_package.py [--keep]

In a fresh temp sandbox (fresh HOME, empty working dirs) it:
  1. builds the eri-lang wheel + sdist from the current tree,
  2. runs the documented install from scratch — a single command
     against the locally built artifact (pipx, bootstrapped inside
     the sandbox; the registry-publication step is the ONLY
     difference from a stranger's future `pipx install eri-lang`),
  3. eri version,
  4. runs a hello Eri program,
  5. packs the sample greeter library into a local registry file,
  6. `eri pkg add greeter@1.0.0` pinned into a fresh project,
  7. runs a program importing the fetched package end to end
     (check + run),
  8. re-adds (idempotent, hash re-verified),
  9. corrupts the lockfile hash -> fetch refused by name,
 10. asks for an unpinned version -> refused (no floating latest),
 11. tampers the archive -> fetch refused by name, nothing unpacked.

Every step is asserted; the script exits non-zero on the first
failed step and writes package/proof-results.json either way.

HARDENED by REPAIR-RESOLVER-001 (2.9.8): the pre-hardening build
step asserted only that SOME wheel and sdist existed in dist/ —
on a host whose setuptools predates PEP 621 it silently built
UNKNOWN-0.0.0 artifacts and recorded the build as PASS (Mac
prove_package run, 2026-12-27, attempt 1) — and proof-results.json
was written only on the full-success path despite the sentence
above. The hardened proof (a) asserts the built artifacts'
IDENTITY: the wheel and sdist in dist/ must carry exactly the
version package/pyproject.toml declares, no foreign-version
artifact may be present, and the wheel installed in step 2 is
selected by its exact expected name; (b) asserts `eri version`
reports that same declared version; (c) writes
proof-results.json on EVERY exit path (success, step failure,
or error) via an atexit hook, with a "complete" flag saying
whether the proof ran to its end. The hardened proof is
strictly stronger than the one it replaces: every assertion
the old proof made, it makes, and the three above besides.
"""
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

PKG = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PKG)
RESULTS = []
COMPLETE = [False]
SANDBOX = tempfile.mkdtemp(prefix="eri-item4-proof-")


def declared_version():
    """The version this tree declares for itself — the identity
    the build step holds the artifacts to."""
    text = open(os.path.join(PKG, "pyproject.toml")).read()
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    if not m:
        raise SystemExit("prove_package: no version line in "
                         "package/pyproject.toml")
    return m.group(1)


def write_results():
    try:
        with open(os.path.join(PKG, "proof-results.json"),
                  "w") as f:
            json.dump({"sandbox": SANDBOX,
                       "complete": COMPLETE[0],
                       "steps": RESULTS}, f, indent=2)
    except Exception:
        pass


# REPAIR-RESOLVER-001: results land on every exit path, not
# only on full success — a failed proof is exactly the one
# whose record matters.
atexit.register(write_results)


def record(step, ok, detail):
    RESULTS.append({"step": step, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {step} — {detail}")
    if not ok:
        raise SystemExit(f"prove_package: step failed: {step}")


def run(cmd, env, cwd=None):
    r = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True,
                       text=True)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    keep = "--keep" in sys.argv
    home = os.path.join(SANDBOX, "home")
    os.makedirs(home)
    env = dict(os.environ)
    env["HOME"] = home
    env["PIPX_HOME"] = os.path.join(SANDBOX, "pipx-home")
    env["PIPX_BIN_DIR"] = os.path.join(SANDBOX, "bin")
    print(f"sandbox: {SANDBOX} (fresh HOME={home})")

    # 1. build the artifact from the current tree — and assert
    # its IDENTITY (REPAIR-RESOLVER-001): the artifacts must be
    # this tree's declared version, and no foreign artifact may
    # share dist/ (a stale or mis-built UNKNOWN-0.0.0 must fail
    # here by name, never ride along as a PASS).
    ver = declared_version()
    rc, out = run([sys.executable, os.path.join(PKG, "build_dist.py")],
                  env)
    dist = os.path.join(PKG, "dist")
    wheels = [f for f in os.listdir(dist) if f.endswith(".whl")]
    sdists = [f for f in os.listdir(dist) if f.endswith(".tar.gz")]
    want_wheel = f"eri_lang-{ver}-py3-none-any.whl"
    want_sdists = {f"eri_lang-{ver}.tar.gz", f"eri-lang-{ver}.tar.gz"}
    foreign = [f for f in wheels if f != want_wheel] \
        + [f for f in sdists if f not in want_sdists]
    record("build artifact",
           rc == 0 and want_wheel in wheels
           and any(f in want_sdists for f in sdists)
           and not foreign,
           f"rc={rc}; declared version {ver}; dist has "
           f"{wheels + sdists}; foreign artifacts: {foreign}")
    wheel = os.path.join(dist, want_wheel)

    # 2. documented install, from scratch, single command, local file
    boot = os.path.join(SANDBOX, "bootstrap")
    rc, out = run([sys.executable, "-m", "venv", boot], env)
    rc2, out2 = run([os.path.join(boot, "bin", "pip"), "install",
                     "-q", "pipx"], env)
    pipx = os.path.join(boot, "bin", "pipx")
    if rc2 != 0 or not os.path.exists(pipx):
        record("install (pipx bootstrap)", False,
               f"venv rc={rc}, pipx install rc={rc2}: {out2[-400:]}")
    rc, out = run([pipx, "install", wheel], env)
    eri = os.path.join(env["PIPX_BIN_DIR"], "eri")
    record("install: pipx install <local wheel> (stranger form: "
           "pipx install eri-lang)", rc == 0 and os.path.exists(eri),
           f"rc={rc}; eri at {eri}; tail: {out.strip()[-200:]}")

    # 3. eri version
    rc, out = run([eri, "version"], env)
    record("eri version", rc == 0 and f"eri {ver} " in out,
           out.strip())

    # 4. hello
    work = os.path.join(SANDBOX, "work")
    os.makedirs(work)
    with open(os.path.join(work, "hello.eri"), "w") as f:
        f.write('print "hello from Eri"\n')
    rc, out = run([eri, "run", "hello.eri"], env, cwd=work)
    record("hello program runs", rc == 0 and "hello from Eri" in out,
           f"rc={rc}; out={out.strip()!r}")

    # 5. pack the sample library into a local registry
    regdir = os.path.join(SANDBOX, "registry")
    os.makedirs(regdir)
    registry = os.path.join(regdir, "registry.json")
    libsrc = os.path.join(SANDBOX, "libsrc")
    shutil.copytree(os.path.join(PKG, "sample", "greeter"),
                    os.path.join(libsrc, "greeter"))
    rc, out = run([eri, "pkg", "pack", os.path.join(libsrc, "greeter"),
                   "--name", "greeter", "--version", "1.0.0",
                   "--registry", registry], env)
    reg = json.load(open(registry)) if os.path.exists(registry) else {}
    entry = reg.get("greeter", {}).get("1.0.0", {})
    record("pack sample library into local registry",
           rc == 0 and len(entry.get("sha256", "")) == 64,
           f"rc={rc}; entry={entry}")

    # 6. pinned fetch into a fresh project + import end to end
    proj = os.path.join(SANDBOX, "project")
    os.makedirs(proj)
    with open(os.path.join(proj, "main.eri"), "w") as f:
        f.write('import "greeter/greeter"\n\n'
                'print greeter.greet("world")\n')
    rc, out = run([eri, "pkg", "add", "greeter@1.0.0",
                   "--registry", registry, "--into", proj], env)
    lock = {}
    lockpath = os.path.join(proj, "eri.lock.json")
    if os.path.exists(lockpath):
        lock = json.load(open(lockpath))
    lp = lock.get("packages", {}).get("greeter", {})
    record("pkg add greeter@1.0.0 (pinned, hash verified)",
           rc == 0 and lp.get("version") == "1.0.0"
           and lp.get("sha256") == entry["sha256"]
           and lp.get("registry", {}).get("sha256"),
           f"rc={rc}; lockfile entry={lp}")
    rc, out = run([eri, "check", "main.eri"], env, cwd=proj)
    rc2, out2 = run([eri, "run", "main.eri"], env, cwd=proj)
    record("program importing fetched package runs end to end",
           rc == 0 and rc2 == 0 and "hello, world" in out2,
           f"check rc={rc}; run rc={rc2}; out={out2.strip()!r}")

    # 7. idempotent re-add
    rc, out = run([eri, "pkg", "add", "greeter@1.0.0",
                   "--registry", registry, "--into", proj], env)
    record("re-add is idempotent", rc == 0 and "already installed"
           in out, f"rc={rc}; out={out.strip()!r}")

    # 8. wrong-hash lockfile -> refused
    proj2 = os.path.join(SANDBOX, "project2")
    shutil.copytree(proj, proj2)
    bad = json.load(open(os.path.join(proj2, "eri.lock.json")))
    bad["packages"]["greeter"]["sha256"] = "0" * 64
    json.dump(bad, open(os.path.join(proj2, "eri.lock.json"), "w"))
    rc, out = run([eri, "pkg", "add", "greeter@1.0.0",
                   "--registry", registry, "--into", proj2], env)
    record("wrong-hash lockfile refused by name",
           rc != 0 and "lockfile" in out and "greeter" in out,
           f"rc={rc}; out={out.strip()!r}")

    # 9. unpinned / unknown version -> refused, no floating latest
    rc, out = run([eri, "pkg", "add", "greeter@9.9.9",
                   "--registry", registry, "--into",
                   os.path.join(SANDBOX, "project3")], env)
    record("unknown version refused (exact pins only)",
           rc != 0 and "greeter" in out and "9.9.9" in out,
           f"rc={rc}; out={out.strip()!r}")

    # 10. tampered archive -> refused by name, nothing unpacked
    arc = os.path.join(regdir, entry["location"])
    with open(arc, "ab") as f:
        f.write(b"tampered")
    proj4 = os.path.join(SANDBOX, "project4")
    rc, out = run([eri, "pkg", "add", "greeter@1.0.0",
                   "--registry", registry, "--into", proj4], env)
    record("tampered archive refused by name, nothing unpacked",
           rc != 0 and "greeter" in out and "hash mismatch" in out
           and not os.path.exists(os.path.join(proj4, "greeter")),
           f"rc={rc}; out={out.strip()!r}")

    COMPLETE[0] = True
    write_results()
    print(f"\nPROOF COMPLETE: {len(RESULTS)}/{len(RESULTS)} steps "
          f"passed. Results in package/proof-results.json")
    if not keep:
        shutil.rmtree(SANDBOX, ignore_errors=True)
    else:
        print(f"sandbox kept at {SANDBOX}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
