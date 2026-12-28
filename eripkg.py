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
program) finds <into>/<name>/<module>.eri (a pre-rename package's
<module>.ola resolves as a legacy fallback — REPAIR-RESOLVER-001).
No parallel loader exists;
the interpreter, checker, and JS compiler all resolve the fetched
module through eri3's one module loader. (The native backend refuses
imports by name — its standing position, unchanged by this tool.)

`add` writes/updates <into>/eri.lock.json recording, per package:
name, version, sha256, the registry location used, the registry's
own identity (absolute path + SHA-256 of the registry file), and —
since 2.9.2 — a per-file inventory of the extracted contents
(relative path -> SHA-256, plus the inventory's own digest).
Re-running `add` is idempotent: the archive is re-fetched and
re-verified against BOTH the registry entry and the lockfile, AND
the installed tree is re-verified against the recorded inventory.
A changed, missing, or extra file is refused BY NAME: the archive
hash verifies the archive, never the working tree, and "already
installed" is said only when the tree matches its inventory. (The
2.9.1 deep trial showed the hole this closes: an edited installed
file survived re-add unnoticed and a fresh checked run executed
it under the pin.) A lockfile entry recorded before inventories
existed is upgraded on its first re-add — the tree is checked
against the re-fetched archive's own per-file inventory, and the
inventory is recorded. The deliberate paths stay deliberate:
remove the installed tree and re-add to restore the pinned bytes;
pack a new version and move the pin to update. Checked runs
(`eri run --checked`) enforce the same inventory before the
check gate — see verify_lockfile_trees below.

REPAIR-INVENTORY-001 (2.9.3) closes the digest half of that
enforcement: the checked-run gate now also RECOMPUTES the
inventory digest from the tree as it stands and refuses by
name (INVENTORY_DIGEST_DISAGREES) when it differs from the
lockfile's stored digest — 2.9.2 compared the tree against
the lockfile's files map but copied the stored digest into
the receipt, so an edited stored digest was sealed as-is
(5D attempt B1). Coverage is widened in the same repair:
loadable files under cache directories are inventoried
(gap 1), and directory links are resolved — an internal
link is inventoried by its target's content under the
link's path, an escaping link refuses by name
(INVENTORY_LINK_ESCAPES; gap 2). Only genuine interpreter
cache artifacts (*.pyc/*.pyo directly inside a __pycache__
directory) are excluded from inventories.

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


class InventoryLinkEscape(Exception):
    """A directory link inside a package tree whose target
    lies outside the tree (REPAIR-INVENTORY-001, gap 2). The
    inventory refuses by name — INVENTORY_LINK_ESCAPES — it
    never follows such a link and never skips it silently.
    Carries the link's path relative to the tree root."""

    def __init__(self, rel, detail=""):
        self.rel = rel
        super().__init__(rel + (f" ({detail})" if detail
                                else ""))


def _inventory_of_archive(data):
    """The per-file inventory of an archive's contents, computed
    from the archive bytes themselves: relative path -> SHA-256
    of the member's bytes (a link member records its target).
    This is the inventory an install is expected to reproduce
    on disk, byte for byte. Since REPAIR-INVENTORY-001, a link
    member whose target is a directory inside the archive is
    expanded in the tree walk's terms: the target's contents
    are inventoried under the link's path."""
    tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    files = {}
    links = {}
    for m in tf.getmembers():
        if m.isfile():
            files[m.name] = _sha256(tf.extractfile(m).read())
        elif m.issym() or m.islnk():
            links[m.name] = m.linkname
    inv = dict(files)
    for lname in sorted(links):
        tgt = links[lname].rstrip("/")
        under = [p for p in sorted(files)
                 if p.startswith(tgt + "/")]
        if under:
            for p in under:
                inv[lname + p[len(tgt):]] = files[p]
        else:
            inv[lname] = "link:" + links[lname]
    return inv


def _inventory_of_tree(target):
    """The per-file inventory of an installed tree on disk, in
    the same terms as _inventory_of_archive.

    Coverage since REPAIR-INVENTORY-001 (charter section 2.3):
    every file the runtime can load from the tree — including
    files under cache or auxiliary directories — is
    inventoried. The only exclusion left is the genuine
    interpreter cache artifact: a *.pyc/*.pyo file directly
    inside a __pycache__ directory. (2.9.2 excluded whole
    __pycache__ directories and *.pyc/*.pyo anywhere; a
    loadable module placed in an ignored directory was
    invisible to the inventory — gap 1.) Directory links are
    resolved before inventorying: a link whose target lies
    inside the tree is inventoried by its target's content
    under the link's path; a link whose target escapes the
    tree raises InventoryLinkEscape — refused by name, never
    followed, never skipped silently (gap 2). A file link
    records its target, as the archive inventory does."""
    inv = {}
    root_real = os.path.realpath(target)

    def walk(dirpath, relbase, ancestors):
        for name in sorted(os.listdir(dirpath)):
            full = os.path.join(dirpath, name)
            rel = os.path.join(relbase, name) if relbase \
                else name
            if os.path.islink(full) and os.path.isdir(full):
                tgt = os.path.realpath(full)
                if tgt != root_real and not tgt.startswith(
                        root_real + os.sep):
                    raise InventoryLinkEscape(rel)
                if tgt in ancestors:
                    raise InventoryLinkEscape(rel, "link loop")
                walk(full, rel, ancestors | {tgt})
            elif os.path.isdir(full):
                walk(full, rel,
                     ancestors | {os.path.realpath(full)})
            elif os.path.islink(full):
                inv[rel] = "link:" + os.readlink(full)
            else:
                if name.endswith((".pyc", ".pyo")) and \
                        os.path.basename(dirpath) == \
                        "__pycache__":
                    continue
                with open(full, "rb") as f:
                    inv[rel] = _sha256(f.read())

    walk(target, "", {root_real})
    return inv


def _inventory_digest(inv):
    return _sha256(json.dumps(inv, sort_keys=True,
                              separators=(",", ":")).encode())


def _diff_inventory(expected, actual):
    """[(relpath, kind)] — kind is 'changed since install',
    'missing from the installed tree', or 'not in the recorded
    inventory'. Empty means the tree is the pinned tree."""
    problems = []
    for rel in sorted(expected):
        if rel not in actual:
            problems.append((rel, "missing from the installed "
                                  "tree"))
        elif actual[rel] != expected[rel]:
            problems.append((rel, "changed since install"))
    for rel in sorted(actual):
        if rel not in expected:
            problems.append((rel, "not in the recorded "
                                  "inventory"))
    return problems


def _describe_problems(problems, limit=5):
    shown = "; ".join(f"'{rel}' {kind}"
                      for rel, kind in problems[:limit])
    if len(problems) > limit:
        shown += f"; and {len(problems) - limit} more"
    return shown


def verify_lockfile_trees(into):
    """Verify every locked package's installed tree under `into`
    against the inventory recorded in its lockfile entry.
    Returns {package: [(relpath, kind), ...]} — empty when every
    locked tree matches. An entry recorded before inventories
    existed reports its lockfile entry itself as the problem:
    enforcement cannot vouch for a tree it has no inventory of,
    and the remedy (re-add) is the caller's to state.

    Since REPAIR-INVENTORY-001 the verification also recomputes
    the inventory DIGEST from the tree as it stands and compares
    it against the lockfile's stored `inventory_sha256`: a
    lockfile whose files map honestly describes the tree but
    whose stored digest is stale or edited passes the files-map
    diff and is refused here, by name
    (INVENTORY_DIGEST_DISAGREES, with both digests named).
    File-set differences carry their fault names beside the
    per-file wording (INVENTORY_FILE_ADDED /
    INVENTORY_FILE_REMOVED), and a directory link escaping the
    tree is reported as INVENTORY_LINK_ESCAPES."""
    lock = _read_lock(into)
    out = {}
    for name in sorted(lock.get("packages", {})):
        entry = lock["packages"][name]
        inv = entry.get("files")
        if inv is None:
            out[name] = [("eri.lock.json entry",
                          "no install inventory recorded "
                          "(pre-2.9.2 lockfile)")]
            continue
        target = os.path.join(into, name)
        if not os.path.isdir(target):
            out[name] = [("installed tree", "missing")]
            continue
        try:
            actual = _inventory_of_tree(target)
        except InventoryLinkEscape as e:
            out[name] = [(e.rel,
                          "INVENTORY_LINK_ESCAPES — a directory "
                          "link inside the package tree points "
                          "outside it; refused by name, never "
                          "followed, never skipped")]
            continue
        problems = []
        for rel, kind in _diff_inventory(inv, actual):
            if kind == "not in the recorded inventory":
                kind += " (INVENTORY_FILE_ADDED)"
            elif kind == "missing from the installed tree":
                kind += " (INVENTORY_FILE_REMOVED)"
            problems.append((rel, kind))
        stored = entry.get("inventory_sha256")
        recomputed = _inventory_digest(actual)
        if stored is not None and recomputed != stored:
            problems.append(
                ("inventory_sha256",
                 "INVENTORY_DIGEST_DISAGREES — the lockfile "
                 f"stores {stored}, the tree as it stands "
                 f"recomputes to {recomputed}; the digest a "
                 "checked run seals is recomputed from the "
                 "tree, never copied from the lockfile"))
        if problems:
            out[name] = problems
    return out


def inventory_digests(into):
    """Per locked package: the lockfile's stored inventory
    digest, the digest recomputed from the installed tree as
    it stands, and the component grade of REPAIR-INVENTORY-001
    section 5 (INVENTORY_AGREES / INVENTORY_DIVERGES /
    INVENTORY_NOT_RECOMPUTED). The judging half's arithmetic,
    exposed for judges and proofs; the seal half refuses
    through verify_lockfile_trees above."""
    lock = _read_lock(into)
    out = {}
    for name in sorted(lock.get("packages", {})):
        entry = lock["packages"][name]
        stored = entry.get("inventory_sha256")
        target = os.path.join(into, name)
        row = {"package": name, "sealed_or_stored": stored,
               "tree": target}
        if stored is None or not os.path.isdir(target):
            row["recomputed"] = None
            row["grade"] = "INVENTORY_NOT_RECOMPUTED"
            row["detail"] = ("no stored digest recorded"
                             if stored is None else
                             "installed tree missing")
            out[name] = row
            continue
        try:
            recomputed = _inventory_digest(
                _inventory_of_tree(target))
        except InventoryLinkEscape as e:
            row["recomputed"] = None
            row["grade"] = "INVENTORY_DIVERGES"
            row["detail"] = f"INVENTORY_LINK_ESCAPES at {e.rel}"
            out[name] = row
            continue
        row["recomputed"] = recomputed
        row["grade"] = ("INVENTORY_AGREES"
                        if recomputed == stored else
                        "INVENTORY_DIVERGES")
        out[name] = row
    return out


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
    if os.path.isdir(target):
        # An installed tree is already here. "Already installed"
        # is a claim about the TREE, and since 2.9.2 it is made
        # only after the tree is verified against an inventory:
        # the one recorded at install, or — for a lockfile entry
        # that predates inventories, or a tree no lockfile entry
        # covers — the re-fetched archive's own.
        recorded = prev.get("files") if prev is not None else None
        if recorded is not None:
            expected, basis = recorded, "the install inventory"
        else:
            try:
                expected = _inventory_of_archive(data)
            except Exception as e:
                return _fail(f"package '{name}@{version}': archive "
                             f"is not a readable .tar.gz: {e}")
            basis = "the archive's per-file inventory"
        try:
            tree_inv = _inventory_of_tree(target)
        except InventoryLinkEscape as e:
            return _fail(
                f"package '{name}@{version}': "
                f"INVENTORY_LINK_ESCAPES — directory link "
                f"'{e.rel}' in the installed tree at {target} "
                "points outside the package tree; refused by "
                "name, never followed, never skipped")
        problems = _diff_inventory(expected, tree_inv)
        if problems:
            return _fail(
                f"package '{name}@{version}': the installed tree "
                f"in {target} does not match {basis} — "
                f"{_describe_problems(problems)}. The archive pin "
                "verifies the archive, not the working tree, so "
                "this is refused rather than called 'already "
                "installed'. If the change is deliberate, remove "
                f"{target} and re-run add to restore the pinned "
                "tree; if the package itself changed, pack a new "
                "version and move the pin deliberately.")
        entry = {
            "name": name,
            "version": version,
            "sha256": want,
            "location": location,
            "registry": {
                "path": os.path.abspath(registry),
                "sha256": _sha256(reg_raw),
            },
            "files": expected,
            "inventory_sha256": _inventory_digest(expected),
        }
        if prev is None:
            lock["packages"][name] = entry
            _write_lock(into, lock)
            print(f"eri pkg: {name}@{version} already present in "
                  f"{into} and verified against {basis} "
                  f"({len(expected)} file(s)); pin and inventory "
                  f"recorded in {os.path.join(into, LOCK_NAME)}; "
                  "nothing changed")
            return 0
        if recorded is None:
            lock["packages"][name] = entry
            _write_lock(into, lock)
            print(f"eri pkg: {name}@{version} already installed "
                  f"in {into} (installed tree verified against "
                  f"{basis} — {len(expected)} file(s); inventory "
                  f"now recorded in "
                  f"{os.path.join(into, LOCK_NAME)}; nothing "
                  "changed)")
            return 0
        print(f"eri pkg: {name}@{version} already installed in "
              f"{into} (sha256 {want} re-verified against registry "
              "and lockfile; installed tree re-verified against "
              f"the install inventory — {len(expected)} file(s); "
              "nothing changed)")
        return 0
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
        members = _safe_members(tf, name)
        arc_inv = _inventory_of_archive(data)
    except ValueError as e:
        return _fail(str(e))
    except Exception as e:
        return _fail(f"package '{name}@{version}': archive is not a "
                     f"readable .tar.gz: {e}")
    os.makedirs(target, exist_ok=True)
    tf.extractall(target, members=members)
    try:
        tree_inv = _inventory_of_tree(target)
    except InventoryLinkEscape as e:
        return _fail(
            f"package '{name}@{version}': "
            f"INVENTORY_LINK_ESCAPES — directory link '{e.rel}' "
            f"in the extracted tree at {target} points outside "
            "the package tree; refused by name, never followed, "
            "never skipped. The tree was left in place for "
            "inspection; no pin was recorded.")
    problems = _diff_inventory(arc_inv, tree_inv)
    if problems:
        return _fail(
            f"package '{name}@{version}': the extracted tree in "
            f"{target} does not match the archive it came from — "
            f"{_describe_problems(problems)}. The tree was left in "
            "place for inspection; no pin was recorded.")
    lock["packages"][name] = {
        "name": name,
        "version": version,
        "sha256": want,
        "location": location,
        "registry": {
            "path": os.path.abspath(registry),
            "sha256": _sha256(reg_raw),
        },
        "files": arc_inv,
        "inventory_sha256": _inventory_digest(arc_inv),
    }
    _write_lock(into, lock)
    print(f"eri pkg: installed {name}@{version} into {target} "
          f"(sha256 {want} verified before unpacking; per-file "
          f"inventory of {len(arc_inv)} file(s) recorded in "
          f"{os.path.join(into, LOCK_NAME)})")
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
