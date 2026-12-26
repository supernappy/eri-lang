#!/usr/bin/env python3
"""build_dist.py — assemble and build the `eri-lang` distribution.

Stages a clean copy of the distribution under package/_build/stage
(the toolchain carried from the project root: the `eri` wrapper,
every Apache-2.0 eri*.py tool, the std/ shelf, and SPEC.md /
STDLIB.md / README.md / LICENSE-MAP.md), then builds a wheel
and an sdist into
package/dist/ with setuptools (no build isolation — the local
setuptools/wheel are used, so the build works offline).

The commercial hosted-layer machinery (LICENSE-MAP.md:
`eriserve.py`, `erirun.py`) is NOT staged: the Apache-2.0
distribution must not carry it. The files remain in the project
root; only the distribution excludes them. (Pre-claim fix,
2026-12-25, closing Finding 2 of RELEASE-REHEARSAL-REPORT.md.)

From 2.9.1 the standalone Eri-free receipt verifier is staged
too: `standard/verify_receipts.py` from the project root lands
at `toolchain/standard/verify_receipts.py` in the distribution
— the same relative path it carries in the repository and the
npm artifact — so a PyPI-only install can run the independent
receipt check from the wheel alone. The verifier's plain chain
path is self-contained (Python standard library only); its
optional declaration-judge mode imports `vbd_eri` lazily and
only on that path. From 2.9.2 the VBD companions ship too —
`standard/vbd_eri.py`, `standard/vbd_judge.py`, and
`standard/vbd_profile.json` land beside the verifier — because
2.9.1's wheel left declaration emit/judge silently unable to
run from an installed wheel (the 2.9.1 deep trial's third
finding: chain VALID, exit 0, declaration_error "No module
named 'vbd_eri'", no declaration file).

    python3 package/build_dist.py

Nothing is uploaded anywhere. Publish HOLD stands.
"""
import os
import shutil
import subprocess
import sys

PKG = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PKG)
STAGE = os.path.join(PKG, "_build", "stage")
DIST = os.path.join(PKG, "dist")

# Commercial hosted-layer machinery, per LICENSE-MAP.md /
# LICENSE-COMMERCIAL.md (the road/registry server and the
# residency runner). Never staged into the Apache-2.0
# distribution; the installed `eri serve` / `eri reside`
# routes report the missing tool by name, exactly as the
# distribution already does for development-only tooling.
COMMERCIAL_LAYER_FILES = ("eriserve.py", "erirun.py")

TOOL_FILES = ["eri"] + sorted(
    f for f in os.listdir(ROOT)
    if f.startswith("eri") and f.endswith(".py")
    and f not in COMMERCIAL_LAYER_FILES)
DOC_FILES = ["SPEC.md", "STDLIB.md", "README.md", "LICENSE-MAP.md"]


def stage():
    if os.path.exists(STAGE):
        shutil.rmtree(STAGE)
    os.makedirs(os.path.join(STAGE, "src", "eri_lang", "toolchain",
                             "std"))
    for f in ("pyproject.toml", "LICENSE", "README.md"):
        shutil.copy2(os.path.join(PKG, f), os.path.join(STAGE, f))
    for f in ("__init__.py", "cli.py"):
        shutil.copy2(os.path.join(PKG, "src", "eri_lang", f),
                     os.path.join(STAGE, "src", "eri_lang", f))
    tc = os.path.join(STAGE, "src", "eri_lang", "toolchain")
    for f in TOOL_FILES:
        shutil.copy2(os.path.join(ROOT, f), os.path.join(tc, f))
    for f in DOC_FILES:
        shutil.copy2(os.path.join(ROOT, f), os.path.join(tc, f))
    for f in sorted(os.listdir(os.path.join(ROOT, "std"))):
        # Release convention (2.8.x line): the distribution's std
        # shelf is carried in .eri form, byte-identical content.
        # The settled tree authors the shelf as .ola; stage each
        # module under its .eri name.
        if f.endswith(".eri"):
            shutil.copy2(os.path.join(ROOT, "std", f),
                         os.path.join(tc, "std", f))
        elif f.endswith(".ola"):
            # BOTH names are staged. The release tree's engine
            # resolves std imports by the .eri name (2026-12-24
            # naming ruling, implemented in that tree only); the
            # settled tree's engine resolves them by the .ola
            # name (eri3.py STDLIB_DIR lookup). 2.9 is built
            # from the settled tree, so the shelf must answer to
            # both — same bytes under each name.
            shutil.copy2(os.path.join(ROOT, "std", f),
                         os.path.join(tc, "std", f))
            shutil.copy2(os.path.join(ROOT, "std", f),
                         os.path.join(tc, "std",
                                        f[:-len(".ola")] + ".eri"))
    # The Eri developer skill rides in the distribution from 2.9
    # (owner's 2.9 release decision, 2026-12-25): toolchain /
    # developer-skill, verbatim from the tree.
    shutil.copytree(os.path.join(ROOT, "developer-skill"),
                    os.path.join(tc, "developer-skill"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    # The standalone Eri-free receipt verifier joins the wheel
    # in 2.9.1, at toolchain/standard/verify_receipts.py — the
    # documented home named in package/README.md (2.9.1 entry).
    # In 2.9.2 its VBD companions (vbd_eri.py, vbd_judge.py,
    # vbd_profile.json) join it, so declaration emit and judge
    # run from the installed wheel alone.
    std_dir = os.path.join(tc, "standard")
    os.makedirs(std_dir, exist_ok=True)
    for f in ("verify_receipts.py", "vbd_eri.py", "vbd_judge.py",
              "vbd_profile.json"):
        shutil.copy2(os.path.join(ROOT, "standard", f),
                     os.path.join(std_dir, f))
    print(f"staged {len(TOOL_FILES)} tools + std shelf + "
          f"{len(DOC_FILES)} docs -> {STAGE}")


def build(kind):
    code = ("import sys; sys.argv=['setup.py', %r, '--dist-dir', %r];"
            " import setuptools; setuptools.setup()") % (
                kind, DIST if kind == "bdist_wheel"
                else os.path.join(PKG, "dist"))
    cmd = [sys.executable, "-c", code]
    r = subprocess.run(cmd, cwd=STAGE, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-3000:])
        print(r.stderr[-3000:], file=sys.stderr)
        raise SystemExit(f"build_dist: {kind} FAILED (rc {r.returncode})")


def main():
    stage()
    os.makedirs(DIST, exist_ok=True)
    build("bdist_wheel")
    build("sdist")
    for f in sorted(os.listdir(DIST)):
        p = os.path.join(DIST, f)
        print(f"built {f} ({os.path.getsize(p)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
