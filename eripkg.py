#!/usr/bin/env python3
"""eripkg — Eri's package pin/fetch mechanism (ERI Improvements Item 4).

A package is a name + an exact version + a SHA-256 over its archive
bytes. A registry is a plain JSON file:

    { "<name>": { "<version>": {"sha256": "<hex>", "location": "<where>"} } }

`location` is a filesystem path (relative to the registry file), a
file:// URL, or an http(s):// URL. There is no floating "latest":
`add` resolves exactly the pinned version, verifies the archive's
SHA-256 BEFORE anything is unpacked, and refuses a mismatch by name.

    eri pkg add <name>@<version> --registry <file> --into <dir>
    eri pkg pack <dir> --name <n> --version <v> --registry <file>

`add` unpacks the archive into <into>/<name>/, where the EXISTING
import loader already reaches it: a program beside the lockfile says

    import "<name>/<module>"

and the standing local-module rule (a file beside the importing
program) finds <into>/<name>/<module>.ola. No parallel loader exists;
the interpreter, checker, and JS compiler all resolve the fetched
module through eri3's one module loader. (The native backend refuses
imports by name — its standing position, unchanged by this tool.)

`add` writes/updates <into>/eri.lock.json recording, per package:
name, version, sha256, the registry location used, and the registry's
own identity (absolute path + SHA-256 of the registry file). Re-running
`add` is idempotent: the archive is re-fetched and re-verified against
BOTH the registry entry and the lockfile; a lockfile whose recorded
hash disagrees with the registry/archive is refused by name, and an
already-installed, hash-verified package is left untouched.

`pack` is the publishing half used to build a local registry in the
proofs: it archives a directory deterministically (sorted members,
zeroed timestamps — the same source packs to the same bytes, hence
the same hash), writes the archive beside the registry under
packages/, and records the entry in the registry file.

This tool adds no authority of its own: it moves archive bytes whose
hash it has verified, and nothing else. Publish HOLD: this tool
publishes nothing anywhere public; a registry here is a local file.
"""
import hashlib
import io
import json
import os
import sys
import tarfile
import urllib.request

LOCK_NAME = "eri.lock.json"


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _fail(msg):
    print(f"eri pkg: REFUSED: {msg}", file=sys.stderr)
    return 1


def _load_registry(path):
    if not os.path.exists(path):
        raise ValueError(f"registry file not found: {path}")
    with open(path, "rb") as f:
        raw = f.read()
    try:
        reg = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise ValueError(f"registry {path} is not valid JSON: {e}")
    if not isinstance(reg, dict):
        raise ValueError(f"registry {path} must be a JSON object "
                         "mapping name -> version -> {sha256, location}")
    return reg, raw


def _fetch(location, registry_dir):
    if location.startswith(("http://", "https://")):
        with urllib.request.urlopen(location) as r:
            return r.read()
    if location.startswith("file://"):
        path = location[len("file://"):]
    elif os.path.isabs(location):
        path = location
    else:
        path = os.path.join(registry_dir, location)
    with open(path, "rb") as f:
        return f.read()


def _read_lock(into):
    p = os.path.join(into, LOCK_NAME)
    if not os.path.exists(p):
        return {"lockfile_version": 1, "packages": {}}
    with open(p) as f:
        lock = json.load(f)
    lock.setdefault("packages", {})
    return lock


def _write_lock(into, lock):
    p = os.path.join(into, LOCK_NAME)
    with open(p, "w") as f:
        json.dump(lock, f, indent=2, sort_keys=True)
        f.write("\n")


def _safe_members(tf, name):
    members = tf.getmembers()
    for m in members:
        if m.name.startswith("/") or ".." in m.name.split("/"):
            raise ValueError(
                f"package '{name}': archive member {m.name!r} escapes "
                "the target directory — archive refused")
    return members


def cmd_add(argv):
    if not argv or "@" not in argv[0]:
        return _fail("usage: eri pkg add <name>@<version> "
                     "--registry <file> --into <dir>")
    name, version = argv[0].rsplit("@", 1)
    opts = dict(zip(argv[1::2], argv[2::2]))
    registry = opts.get("--registry")
    into = opts.get("--into", ".")
    if not registry:
        return _fail("add needs --registry <file>")
    try:
        reg, reg_raw = _load_registry(registry)
    except ValueError as e:
        return _fail(str(e))
    entry = reg.get(name, {}).get(version)
    if entry is None:
        return _fail(f"package '{name}' version '{version}' is not in "
                     f"registry {registry} — exact pins only, there is "
                     "no floating latest to fall back to")
    want = entry.get("sha256", "")
    location = entry.get("location", "")
    if not want or not location:
        return _fail(f"registry entry for '{name}@{version}' is "
                     "incomplete (needs sha256 and location)")
    try:
        data = _fetch(location, os.path.dirname(
            os.path.abspath(registry)))
    except Exception as e:
        return _fail(f"package '{name}@{version}': could not fetch "
                     f"archive from {location}: {e}")
    got = _sha256(data)
    if got != want:
        return _fail(f"package '{name}@{version}': archive hash "
                     f"mismatch — registry pins sha256 {want}, the "
                     f"fetched archive hashes to {got}. The archive "
                     "was NOT unpacked.")
    os.makedirs(into, exist_ok=True)
    lock = _read_lock(into)
    prev = lock["packages"].get(name)
    if prev is not None:
        if prev.get("version") != version or prev.get("sha256") != want:
            return _fail(
                f"package '{name}': lockfile {LOCK_NAME} records "
                f"{prev.get('name', name)}@{prev.get('version')} with "
                f"sha256 {prev.get('sha256')}, which disagrees with "
                f"the pinned {name}@{version} sha256 {want}. Refusing "
                "to move a pinned package silently — edit the "
                "lockfile deliberately if the pin is meant to change.")
    target = os.path.join(into, name)
    if prev is not None and os.path.isdir(target):
        print(f"eri pkg: {name}@{version} already installed in {into} "
              f"(sha256 {want} re-verified against registry and "
              "lockfile; nothing changed)")
        return 0
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
        members = _safe_members(tf, name)
    except ValueError as e:
        return _fail(str(e))
    except Exception as e:
        return _fail(f"package '{name}@{version}': archive is not a "
                     f"readable .tar.gz: {e}")
    os.makedirs(target, exist_ok=True)
    tf.extractall(target, members=members)
    lock["packages"][name] = {
        "name": name,
        "version": version,
        "sha256": want,
        "location": location,
        "registry": {
            "path": os.path.abspath(registry),
            "sha256": _sha256(reg_raw),
        },
    }
    _write_lock(into, lock)
    print(f"eri pkg: installed {name}@{version} into {target} "
          f"(sha256 {want} verified before unpacking; pin recorded "
          f"in {os.path.join(into, LOCK_NAME)})")
    return 0


def cmd_pack(argv):
    if not argv:
        return _fail("usage: eri pkg pack <dir> --name <n> "
                     "--version <v> --registry <file>")
    src = argv[0]
    opts = dict(zip(argv[1::2], argv[2::2]))
    name, version = opts.get("--name"), opts.get("--version")
    registry = opts.get("--registry")
    if not (name and version and registry):
        return _fail("pack needs --name, --version and --registry")
    if not os.path.isdir(src):
        return _fail(f"pack source {src} is not a directory")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for root, dirs, files in os.walk(src):
            dirs.sort()
            for fn in sorted(files):
                full = os.path.join(root, fn)
                arc = os.path.relpath(full, src)
                ti = tarfile.TarInfo(arc)
                ti.mtime = 0
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = ""
                with open(full, "rb") as f:
                    payload = f.read()
                ti.size = len(payload)
                tf.addfile(ti, io.BytesIO(payload))
    import gzip
    raw = gzip.compress(buf.getvalue(), mtime=0)
    digest = _sha256(raw)
    reg_dir = os.path.dirname(os.path.abspath(registry))
    pkg_dir = os.path.join(reg_dir, "packages")
    os.makedirs(pkg_dir, exist_ok=True)
    arc_name = f"{name}-{version}.tar.gz"
    with open(os.path.join(pkg_dir, arc_name), "wb") as f:
        f.write(raw)
    reg = {}
    if os.path.exists(registry):
        existing, _ = _load_registry(registry)
        reg = existing
    reg.setdefault(name, {})[version] = {
        "sha256": digest,
        "location": f"packages/{arc_name}",
    }
    with open(registry, "w") as f:
        json.dump(reg, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"eri pkg: packed {name}@{version} -> "
          f"packages/{arc_name} (sha256 {digest}); registry "
          f"{registry} updated")
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0 if argv else 1
    if argv[0] == "add":
        return cmd_add(argv[1:])
    if argv[0] == "pack":
        return cmd_pack(argv[1:])
    return _fail(f"unknown pkg command '{argv[0]}' — try 'eri pkg help'")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
