#!/usr/bin/env python3
"""verify_receipts.py — an independent verifier for receipt chains.

Written from RECEIPT-STANDARD-DRAFT.md (draft 0.1, 2026-12-24)
ALONE. It imports nothing from the Eri tree and shares no code
with Eri's judge: the chain recompute is from the draft's §1,
the authority-block check from §2, the observed/claimed split
from §3, and the Ed25519 verification below is implemented from
RFC 8032's published mathematics using only hashlib.

The verdict JSON carries a "bindings" summary (draft §2,
REPAIR-001): "legacy" when the genesis commits to nothing
beyond the chain itself, "bound" when source, dependencies,
arguments and an output commitment are all sealed, "partial"
between — with the committed and uncommitted components named.
A present-but-malformed bindings block is a MALFORMED verdict,
named. The summary is structural: recomputing the digests
against a program is the replayer's work, not this judge's.

A degenerate sidecar — all-zero, or carrying a small-order
public key or R component — is refused by name before either
signature profile is tried (BROKEN, error
"signature_degenerate_*"): the plain RFC 8032 equation
accepts such sidecars for messages nobody signed, because a
small-order point constrains the equation to a handful of
values.

Every verdict carries "verification_policy" (draft section
8): the identifier of the verification policy the verdict was
reached under — this verifier's is "eri-strict-1". Verdicts
produced before the identifier existed carry no such field
and are pre-policy verdicts, readable as what they were.

Usage:
  verify_receipts.py CHAIN.json [--sig SIDECAR.json]
                     [--require-signer]
                     [--require-profile {v1,legacy}]
                     [--require-declared]
                     [--emit-declaration DECL.json]
                     [--tree DIR]
  verify_receipts.py CHAIN.json --declaration DECL.json
                     [--sig SIDECAR.json] [--require-signer]

Inventory component (REPAIR-INVENTORY-001) — additive; with
no lock component in the chain's genesis, nothing below
applies and the verdict is exactly as it was:

  --tree DIR
      DIR is the judged run's base directory (the directory
      holding eri.lock.json and the installed package
      trees). For each package the genesis lock component
      names, the inventory digest is recomputed from the
      tree as it stands at judgment time — the coverage of
      the repair charter section 2.3, implemented here
      independently: every file except genuine interpreter
      cache artifacts (*.pyc/*.pyo directly inside a
      __pycache__ directory); directory links resolved,
      an internal link inventoried by its target's content
      under the link's path, an escaping link graded as
      divergence with INVENTORY_LINK_ESCAPES named. The
      verdict JSON gains an "inventory" component:
      INVENTORY_AGREES or INVENTORY_DIVERGES per package,
      both digests named. The component grade never
      changes the chain verdict.

  (no --tree)
      The inventory component is reported as
      INVENTORY_NOT_RECOMPUTED: the digest the receipt
      carries was sealed under the rule in force at seal
      time, and this judgment did not recompute it —
      never as passed, never as failed.

The sidecar defaults to CHAIN.json with ".json" replaced by
".sig.json" when that file exists. Exit 0 = VALID (and, when a
signer is required, validly signed); exit 1 = a named failure.
The verdict is printed as JSON so other tools can consume it.

Boundary declarations (VBD, draft section 7) — additive flags;
with neither flag the behaviour above is unchanged:

  --emit-declaration PATH
      Judge the chain exactly as above, and also write a
      boundary declaration for the chain (vbd_eri.declare) as
      JSON to PATH. The printed verdict JSON gains one key,
      "declaration_file": PATH — or "declaration_error" when
      the declaration could not be produced (for example an
      unparseable chain file). The chain verdict and the exit
      code are unaffected either way.

  --declaration PATH
      Judge the chain against the boundary declaration at
      PATH instead (vbd_eri.judge_against): the plain chain
      verdict print is REPLACED by the judge result JSON.
      Exit 0 only when its "judge_verdict" is
      "DECLARED_MATCHES_DETECTED"; any other judge verdict
      exits 1. --sig / --require-signer pass through to the
      judge unchanged.
"""
import hashlib, json, os, sys

# ---------------- Ed25519 verification, from RFC 8032 ----------------
_q = 2**255 - 19
_l = 2**252 + 27742317777372353535851937790883648493

# The verification policy every verdict from this module is
# reached under (draft section 8). Bumped only when the rules
# a verdict is judged by change; a verdict carrying no such
# identifier predates the identifier and is a pre-policy
# verdict.
VERIFICATION_POLICY = "eri-strict-1"
_d = -121665 * pow(121666, _q - 2, _q) % _q
_I = pow(2, (_q - 1) // 4, _q)


def _xrecover(y):
    xx = (y * y - 1) * pow(_d * y * y + 1, _q - 2, _q) % _q
    x = pow(xx, (_q + 3) // 8, _q)
    if (x * x - xx) % _q != 0:
        x = (x * _I) % _q
    if x & 1:
        x = _q - x
    return x


_By = 4 * pow(5, _q - 2, _q) % _q
_B = [_xrecover(_By), _By]


def _edwards(P, Q):
    x1, y1 = P
    x2, y2 = Q
    t = _d * x1 * x2 * y1 * y2 % _q
    x3 = (x1 * y2 + x2 * y1) * pow(1 + t, _q - 2, _q) % _q
    y3 = (y1 * y2 + x1 * x2) * pow(1 - t, _q - 2, _q) % _q
    return [x3, y3]


def _scalarmult(P, e):
    if e == 0:
        return [0, 1]
    Q = _scalarmult(P, e // 2)
    Q = _edwards(Q, Q)
    if e & 1:
        Q = _edwards(Q, P)
    return Q


def _decodeint(s):
    return sum(2**i * ((s[i // 8] >> (i % 8)) & 1) for i in range(256))


def _decodepoint(s):
    y = sum(2**i * ((s[i // 8] >> (i % 8)) & 1) for i in range(255))
    x = _xrecover(y)
    if (s[31] >> 7) & 1:
        x = _q - x
    return [x, y]


def _hint(m):
    h = hashlib.sha512(m).digest()
    return sum(2**i * ((h[i // 8] >> (i % 8)) & 1) for i in range(512))


def ed25519_verify(sig, msg, pk):
    """RFC 8032 verification: [S]B == R + [H(R,A,M)]A."""
    if len(sig) != 64 or len(pk) != 32:
        return False
    R = _decodepoint(sig[:32])
    A = _decodepoint(pk)
    S = _decodeint(sig[32:])
    if S >= _l:
        return False
    h = _hint(sig[:32] + pk + msg) % _l
    return _scalarmult(_B, S) == _edwards(R, _scalarmult(A, h))


def _is_small_order(P):
    """True when P is an Ed25519 small-order point — its order
    divides the cofactor 8, the identity included, so [8]P is
    the identity. A public key or R component of small order
    constrains the verification equation to a handful of
    values, so messages nobody signed can satisfy it: the
    all-zero sidecar is the extreme case (VBD implementation
    report, Finding 3)."""
    return _scalarmult(P, 8) == [0, 1]


def degenerate_signature(sig, pk):
    """Name the degenerate case a sidecar presents, or None.
    Only cases demonstrated to verify as VALID before this
    check existed are named: an all-zero pubkey/signature
    sidecar, a small-order public key, and a small-order R
    component (in every demonstrated acceptance the signature's
    R component was a small-order point as well). Anything else
    falls through to the ordinary signature_invalid verdict."""
    if len(sig) != 64 or len(pk) != 32:
        return None
    if pk == bytes(32) and sig == bytes(64):
        return "signature_degenerate_all_zero"
    if _is_small_order(_decodepoint(pk)):
        return "signature_degenerate_small_order_pubkey"
    if _is_small_order(_decodepoint(sig[:32])):
        return "signature_degenerate_small_order_r"
    return None


# ---------------- the draft's chain rules ----------------
def chain_hash(i, kind, detail, prev, data_marker):
    base = f"{i}|{kind}|{detail}|{prev}"
    if data_marker is not None:
        base += f"|{data_marker}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


_HEX64 = set("0123456789abcdef")


def _is_hex(s, n):
    return isinstance(s, str) and len(s) == n \
        and all(c in _HEX64 for c in s)


def bindings_judgment(authority, chain):
    """The REPAIR-001 bindings judgment, from the standard
    draft's section 2 alone: what the genesis commits to.
    Returns (summary, error): summary is None for a chain whose
    genesis carries no bindings (legacy scope — judged in its
    own terms, never a failure); error is a named string when a
    bindings block is present but malformed. The judgment is
    structural: this verifier holds no program, so it cannot
    recompute source or dependency digests — it reports what
    the record commits to; recomputation is the replayer's
    work."""
    if not isinstance(authority, dict) \
            or "bindings" not in authority:
        return {"scope": "legacy"}, None
    b = authority["bindings"]
    if not isinstance(b, dict):
        return None, "bindings block is not an object"
    if b.get("v") != 1:
        return None, f"unsupported bindings version {b.get('v')!r}"
    deps = b.get("deps")
    if deps is not None:
        if not isinstance(deps, list) or any(
                not isinstance(d, dict)
                or not isinstance(d.get("spec"), str)
                or not _is_hex(d.get("sha256"), 64)
                for d in deps):
            return None, "bindings deps is malformed (entries " \
                         "must be {spec, sha256} records)"
    args = b.get("args")
    if args is not None:
        if not isinstance(args, dict) \
                or not _is_hex(args.get("salt"), 32) \
                or not _is_hex(args.get("commit"), 64):
            return None, "bindings args commitment is malformed"
    backend = b.get("backend")
    if backend is not None and (
            not isinstance(backend, dict)
            or not isinstance(backend.get("engine"), str)):
        return None, "bindings backend is malformed"
    out_entry = next((e for e in chain
                      if e.get("kind") == "output"), None)
    out_commit = None
    if b.get("output") is not None:
        if b["output"] != "sha256-v1":
            return None, f"unsupported output commitment " \
                         f"method {b['output']!r}"
        if out_entry is not None:
            import re
            m = re.fullmatch(
                r"output commitment sha256=([0-9a-f]{64}) "
                r"bytes=(\d+) lines=(\d+)", out_entry["detail"])
            if not m:
                return None, "output entry does not carry a " \
                             "sha256-v1 output commitment"
            out_commit = {"sha256": m.group(1),
                          "bytes": int(m.group(2)),
                          "lines": int(m.group(3))}
    parts = []
    if authority.get("source_sha256"):
        parts.append("source")
    if isinstance(deps, list):
        parts.append("dependencies")
    if isinstance(args, dict):
        parts.append("arguments")
    if out_commit is not None:
        parts.append("output")
    all_parts = ("source", "dependencies", "arguments", "output")
    summary = {
        "scope": "bound" if all(p in parts for p in all_parts)
                 else "partial",
        "committed": parts,
        "not_committed": [p for p in all_parts if p not in parts],
        "backend": backend,
        "deps": len(deps) if isinstance(deps, list) else None,
        "args_committed": isinstance(args, dict),
        "output_commitment": out_commit,
        "check": b.get("check"),
    }
    return summary, None


# ---------------- inventory component (REPAIR-INVENTORY-001) ----------------
def _tree_inventory(root):
    """The inventory of an installed package tree, computed
    from the draft alone in the repair charter's coverage
    terms (section 2.3): relative path -> SHA-256, a file
    link recording its target, a directory link inventoried
    by its target's content under the link's path. Raises
    ValueError naming INVENTORY_LINK_ESCAPES when a
    directory link's target lies outside the tree (or
    loops). Only *.pyc/*.pyo files directly inside a
    __pycache__ directory are excluded, as genuine
    interpreter cache artifacts."""
    inv = {}
    root_real = os.path.realpath(root)

    def walk(dirpath, relbase, ancestors):
        for name in sorted(os.listdir(dirpath)):
            full = os.path.join(dirpath, name)
            rel = os.path.join(relbase, name) if relbase \
                else name
            if os.path.islink(full) and os.path.isdir(full):
                tgt = os.path.realpath(full)
                if tgt != root_real and not tgt.startswith(
                        root_real + os.sep):
                    raise ValueError(
                        f"INVENTORY_LINK_ESCAPES at {rel}")
                if tgt in ancestors:
                    raise ValueError(
                        f"INVENTORY_LINK_ESCAPES at {rel} "
                        "(link loop)")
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
                    inv[rel] = hashlib.sha256(f.read()) \
                        .hexdigest()

    walk(root, "", {root_real})
    return inv


def _inventory_digest(inv):
    return hashlib.sha256(json.dumps(
        inv, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def inventory_component(authority, tree):
    """The judgment-half component for a chain whose
    genesis carries a lock component, or None when it
    carries none (legacy chains judge exactly as before).
    The grade rides beside the chain verdict and never
    changes it."""
    if not isinstance(authority, dict):
        return None
    bindings = authority.get("bindings")
    if not isinstance(bindings, dict):
        return None
    lock = bindings.get("lock")
    if not isinstance(lock, dict) or not lock.get("packages"):
        return None
    pkgs = []
    for item in lock["packages"]:
        pkgs.append({"name": item.get("name"),
                     "sealed": item.get("inventory_sha256")})
    if tree is None:
        return {"grade": "INVENTORY_NOT_RECOMPUTED",
                "note": "no tree supplied; the inventory "
                        "digest was sealed under the rule "
                        "in force at seal time and this "
                        "judgment did not recompute it",
                "packages": pkgs}
    worst = "INVENTORY_AGREES"
    for row in pkgs:
        target = os.path.join(tree, row["name"] or "")
        if not os.path.isdir(target):
            row["recomputed"] = None
            row["grade"] = "INVENTORY_DIVERGES"
            row["detail"] = "installed tree missing"
            worst = "INVENTORY_DIVERGES"
            continue
        try:
            recomputed = _inventory_digest(
                _tree_inventory(target))
        except (ValueError, OSError) as e:
            row["recomputed"] = None
            row["grade"] = "INVENTORY_DIVERGES"
            row["detail"] = str(e)
            worst = "INVENTORY_DIVERGES"
            continue
        row["recomputed"] = recomputed
        row["grade"] = ("INVENTORY_AGREES"
                        if recomputed == row["sealed"]
                        else "INVENTORY_DIVERGES")
        if row["grade"] == "INVENTORY_DIVERGES":
            worst = "INVENTORY_DIVERGES"
    return {"grade": worst, "tree": tree, "packages": pkgs}


SIGNATURE_FORMAT = "ola-signature-2"
SIGNATURE_PROFILES = ("v1", "legacy")


def _parse_sidecar_text(text):
    """Parse a sidecar's JSON text pair-preservingly
    (TESTIFY 005). Returns (side, dup): side is the ordinary
    dict — the last value of a repeated key wins, exactly as
    every parser here has always read it — and dup is the
    first duplicated declaration field ("format" before
    "profile") among the text's TOP-LEVEL keys, or None.
    A declaration two judges could read two ways is refused
    by name (FREEZE §3 step 0); it is never normalized."""
    tops = []

    def _hook(pairs):
        tops.append(pairs)
        return dict(pairs)

    side = json.loads(text, object_pairs_hook=_hook)
    dup = None
    if isinstance(side, dict) and tops:
        keys = [k for k, _v in tops[-1]]
        for field in ("format", "profile"):
            if keys.count(field) > 1:
                dup = field
                break
    return side, dup


def judge(chain_path, sig_path=None, require_signer=False,
          tree=None, require_profile=None, require_declared=False):
    if require_profile is not None \
            and require_profile not in SIGNATURE_PROFILES:
        raise ValueError(
            f"unknown required profile {require_profile!r} "
            f"(registry: {', '.join(SIGNATURE_PROFILES)})")
    verdict = {"chain": chain_path,
               "verification_policy": VERIFICATION_POLICY}
    try:
        with open(chain_path) as f:
            chain = json.load(f)
    except (OSError, ValueError) as e:
        verdict.update(verdict="MALFORMED", error=f"cannot read chain: {e}")
        return 1, verdict
    if not isinstance(chain, list) or not chain:
        verdict.update(verdict="MALFORMED",
                       error="chain is not a non-empty JSON array")
        return 1, verdict

    prev = "GENESIS"
    claims, observations = [], 0
    authority = None
    for n, e in enumerate(chain):
        if not isinstance(e, dict) or not all(
                k in e for k in ("i", "kind", "detail", "prev", "hash")):
            verdict.update(verdict="MALFORMED", broken_at=n,
                           error=f"entry {n} lacks a required field")
            return 1, verdict
        if e["i"] != n:
            verdict.update(verdict="BROKEN", broken_at=n,
                           error=f"entry {n} carries i={e['i']}")
            return 1, verdict
        if e["prev"] != prev:
            verdict.update(verdict="BROKEN", broken_at=n,
                           error=f"entry {n} prev does not match the "
                                 f"previous hash")
            return 1, verdict
        data = e.get("data")
        if data is not None and not isinstance(data, str):
            verdict.update(verdict="MALFORMED", broken_at=n,
                           error="data present but not a string "
                                 "(draft section 1)")
            return 1, verdict
        h = chain_hash(e["i"], e["kind"], e["detail"], e["prev"], data)
        if h != e["hash"]:
            verdict.update(verdict="BROKEN", broken_at=n,
                           error=f"entry {n} hash does not recompute")
            return 1, verdict
        prev = h
        if e["kind"] == "claim":
            claims.append({"i": n, "detail": e["detail"]})
        else:
            observations += 1
        if n == 0 and e["kind"] == "genesis":
            try:
                obj = json.loads(e["detail"])
            except ValueError:
                verdict.update(verdict="MALFORMED", broken_at=0,
                               error="genesis detail is not JSON")
                return 1, verdict
            if canon(obj) != e["detail"]:
                verdict.update(
                    verdict="MALFORMED", broken_at=0,
                    error="authority block is not canonical JSON "
                          "(draft section 2)")
                return 1, verdict
            authority = obj

    head = prev
    verdict.update(entries=len(chain), head=head,
                   observations=observations, claims=claims,
                   authority=authority)

    # ---- bindings (draft section 2, REPAIR-001) ----
    bindings, berr = bindings_judgment(authority, chain)
    if berr:
        verdict.update(verdict="MALFORMED", broken_at=0,
                       error=berr)
        return 1, verdict
    verdict.update(bindings=bindings)

    # ---- signature (draft section 4) ----
    if sig_path is None:
        cand = chain_path[:-5] + ".sig.json" if chain_path.endswith(
            ".json") else chain_path + ".sig.json"
        try:
            with open(cand):
                sig_path = cand
        except OSError:
            sig_path = None
    if sig_path is None:
        if require_signer:
            verdict.update(verdict="REFUSED",
                           error="signer_required_but_absent")
            return 1, verdict
        verdict.update(verdict="VALID", signed_by=None,
                       signature_profile=None,
                       signature_format=None,
                       signature_declaration=None,
                       signature_profile_naming=None)
        comp = inventory_component(authority, tree)
        if comp is not None:
            verdict["inventory"] = comp
        return 0, verdict
    try:
        with open(sig_path) as f:
            side, side_dups = _parse_sidecar_text(f.read())
        pk = bytes.fromhex(side["pubkey"])
        sig = bytes.fromhex(side["signature"])
    except (OSError, ValueError, KeyError) as e:
        verdict.update(verdict="MALFORMED",
                       error=f"cannot read sidecar: {e}")
        return 1, verdict
    if side.get("head") != head:
        verdict.update(verdict="BROKEN",
                       error="sidecar signs a different head")
        return 1, verdict
    degen = degenerate_signature(sig, pk)
    if degen is not None:
        verdict.update(verdict="BROKEN", error=degen)
        return 1, verdict
    fp = hashlib.sha256(pk).hexdigest()[:16]
    ns = None
    if authority and isinstance(authority.get("producer"), dict):
        ns = authority["producer"].get("namespace")
    shown = fp if not ns else (ns + fp if ns.endswith(":")
                               else f"{ns}:{fp}")

    # ---- signature profile declaration (TESTIFY 004) ----
    # Shape B: a new-format sidecar declares its format and
    # profile, and both are inside the signed message
    # ("receipt-chain-v2:" + format + ":" + profile + ":" +
    # head). The judge verifies under the DECLARED profile
    # or refuses by name — never by silent inference. A
    # declaration-less sidecar in the historical form is
    # judged by inference under the compatibility policy,
    # and the verdict names that it was.
    # TESTIFY 005: presence is a property of the sidecar TEXT.
    # A key present with a null value is declaration material
    # present — it is not an absent key, and it never reaches
    # the compatibility branch (FREEZE §3).
    fmt_present = "format" in side
    prof_present = "profile" in side
    fmt = side.get("format")
    prof = side.get("profile")

    def sig_fields(profile=None, sformat=None, decl=None,
                   naming=None):
        return {"signed_by": shown,
                "signature_profile": profile,
                "signature_format": sformat,
                "signature_declaration": decl,
                "signature_profile_naming": naming}

    if side_dups is not None:
        verdict.update(verdict="MALFORMED",
                       error="signature_declaration_malformed: "
                             "duplicate_" + side_dups,
                       **sig_fields())
        return 1, verdict
    if fmt_present and fmt is None:
        verdict.update(verdict="MALFORMED",
                       error="signature_declaration_malformed: "
                             "format_null",
                       **sig_fields(prof if isinstance(prof, str)
                                    else None))
        return 1, verdict
    if prof_present and prof is None:
        verdict.update(verdict="MALFORMED",
                       error="signature_declaration_malformed: "
                             "profile_null",
                       **sig_fields(None,
                                    fmt if isinstance(fmt, str)
                                    else None,
                                    "declared" if fmt_present
                                    else None))
        return 1, verdict
    if fmt is not None and not isinstance(fmt, str):
        verdict.update(verdict="MALFORMED",
                       error="signature_declaration_malformed: "
                             "format_not_a_string",
                       **sig_fields(prof if isinstance(prof, str)
                                    else None))
        return 1, verdict
    if prof is not None and not isinstance(prof, str):
        verdict.update(verdict="MALFORMED",
                       error="signature_declaration_malformed: "
                             "profile_not_a_string",
                       **sig_fields())
        return 1, verdict
    if fmt is not None and fmt != SIGNATURE_FORMAT:
        verdict.update(verdict="REFUSED",
                       error=f"signature_format_unknown: {fmt}",
                       **sig_fields(prof, fmt, "declared"))
        return 1, verdict
    if fmt_present != prof_present:
        detail = ("profile_without_format" if not fmt_present
                  else "format_without_profile")
        verdict.update(verdict="MALFORMED",
                       error="signature_declaration_malformed: "
                             + detail,
                       **sig_fields(prof, fmt,
                                    "declared" if fmt is not None
                                    else None))
        return 1, verdict
    if fmt is not None:
        # declared material: no inference, ever
        naming = f"{prof} [declared: {SIGNATURE_FORMAT}]"
        fields = sig_fields(prof, fmt, "declared", naming)
        if prof not in SIGNATURE_PROFILES:
            verdict.update(verdict="REFUSED",
                           error="signature_profile_unknown: "
                                 + prof,
                           **fields)
            return 1, verdict
        msg = (f"receipt-chain-v2:{fmt}:{prof}:{head}").encode()
        if not ed25519_verify(sig, msg, pk):
            verdict.update(verdict="BROKEN",
                           error="signature_profile_mismatch: "
                                 + prof,
                           **fields)
            return 1, verdict
        if require_profile is not None \
                and prof != require_profile:
            verdict.update(
                verdict="REFUSED",
                error="signature_profile_pin_mismatch: "
                      f"required {require_profile}; "
                      f"declared {prof}",
                **fields)
            return 1, verdict
        verdict.update(verdict="VALID", **fields)
        comp = inventory_component(authority, tree)
        if comp is not None:
            verdict["inventory"] = comp
        return 0, verdict
    # historical form: the compatibility policy
    if require_declared:
        verdict.update(verdict="REFUSED",
                       error="compatibility_declined",
                       **sig_fields(None, "historical",
                                    "inferred"))
        return 1, verdict
    profile = None
    if ed25519_verify(sig, ("receipt-chain-v1:" + head).encode(), pk):
        profile = "v1"
    elif ed25519_verify(sig, head.encode(), pk):
        profile = "legacy"
    if profile is None:
        # FREEZE §3.4 enumerates this outcome's fields
        # exactly: the pre-004 judge set signed_by and
        # signature_profile only on a holding signature, so
        # this refusal carries neither — the only additions
        # to the historical record are the three enumerated
        # declaration fields.
        verdict.update(verdict="BROKEN", error="signature_invalid",
                       signature_format="historical",
                       signature_declaration="inferred",
                       signature_profile_naming=None)
        return 1, verdict
    naming = f"{profile} [inferred: compatibility policy]"
    fields = sig_fields(profile, "historical", "inferred", naming)
    if require_profile is not None:
        verdict.update(
            verdict="REFUSED",
            error="signature_profile_pin_unsatisfied: "
                  f"required {require_profile}; "
                  "no authenticated declaration",
            **fields)
        return 1, verdict
    verdict.update(verdict="VALID", **fields)
    comp = inventory_component(authority, tree)
    if comp is not None:
        verdict["inventory"] = comp
    return 0, verdict


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    chain_path = args[0]
    sig_path, require = None, False
    emit_declaration, declaration_path = None, None
    tree = None
    require_profile, require_declared = None, False
    i = 1
    while i < len(args):
        if args[i] == "--sig":
            sig_path = args[i + 1]
            i += 2
        elif args[i] == "--require-signer":
            require = True
            i += 1
        elif args[i] == "--require-profile":
            if i + 1 >= len(args) \
                    or args[i + 1] not in SIGNATURE_PROFILES:
                print("unknown profile for --require-profile "
                      f"(registry: {', '.join(SIGNATURE_PROFILES)})",
                      file=sys.stderr)
                return 2
            require_profile = args[i + 1]
            i += 2
        elif args[i] == "--require-declared":
            require_declared = True
            i += 1
        elif args[i] == "--tree":
            tree = args[i + 1]
            i += 2
        elif args[i] == "--emit-declaration":
            emit_declaration = args[i + 1]
            i += 2
        elif args[i] == "--declaration":
            declaration_path = args[i + 1]
            i += 2
        else:
            print(f"unknown argument {args[i]}", file=sys.stderr)
            return 2
    if declaration_path is not None:
        # VBD judge mode (draft section 7): the judge result
        # replaces the plain chain verdict print. vbd_eri is
        # imported lazily, here only, so the no-flag path never
        # requires it to exist.
        try:
            import vbd_eri
            with open(declaration_path) as f:
                decl = json.load(f)
            result = vbd_eri.judge_against(chain_path, decl,
                                           sig_path=sig_path,
                                           require_signer=require)
        except Exception as e:
            result = {"chain": chain_path,
                      "judge_verdict": "NOT_ESTABLISHED",
                      "reason_code": "DECLARATION_INCOMPLETE",
                      "missing": [],
                      "mismatches": [],
                      "refusal": f"declaration could not be "
                                 f"judged: {e}"}
        print(json.dumps(result, indent=1, sort_keys=True))
        return 0 if result.get("judge_verdict") == \
            "DECLARED_MATCHES_DETECTED" else 1
    rc, verdict = judge(chain_path, sig_path, require,
                        tree=tree, require_profile=require_profile,
                        require_declared=require_declared)
    if emit_declaration is not None:
        # Additive only: the chain verdict and exit code stand
        # whatever happens here. vbd_eri is imported lazily,
        # here only, so the no-flag path never requires it.
        try:
            import vbd_eri
            decl = vbd_eri.declare(chain_path, sig_path=sig_path,
                                   require_signer=require)
            with open(emit_declaration, "w") as f:
                json.dump(decl, f, indent=1, sort_keys=True)
                f.write("\n")
            verdict["declaration_file"] = emit_declaration
        except Exception as e:
            verdict["declaration_error"] = str(e)
    print(json.dumps(verdict, indent=1, sort_keys=True))
    return rc


if __name__ == "__main__":
    sys.exit(main())
