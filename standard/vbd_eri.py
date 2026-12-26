#!/usr/bin/env python3
"""vbd_eri.py — VBD declarations for Eri receipt chains.

The receipt-chain producer and chain-vs-declaration judge for the
Verification Boundary Declaration profile `vbd` version `0.1-review`
(see VBD-SPEC-DRAFT.md in the VBD-001 review tree; the production
profile copy and conformance judge live beside this file as
vbd_profile.json / vbd_judge.py).

declare(chain_path, sig_path=None, require_signer=False) runs the
standalone verifier (verify_receipts.judge, same directory) and
builds a conformant eri-receipt-judgment / receipt-chain declaration
from the ACTUAL verdict and artifact facts. judge_against(chain_path,
decl, ...) FIRST judges the declaration's conformance with
vbd_judge (completeness before evidence, spec section 5) and only
then cross-checks the declaration against the artifact as detected.

Eri-free by design: Python standard library only, plus the two
standard/ modules verify_receipts and vbd_judge.

VERDICT MAPPING (verify_receipts verdict -> declaration verdict)
----------------------------------------------------------------
VALID, signed_by set        -> ESTABLISHED     / null
VALID, signed_by null       -> ATTESTED_ONLY   / null
REFUSED (error is exactly
  "signer_required_but_absent")
                            -> NOT_ESTABLISHED / SIGNER_REQUIRED_BUT_ABSENT
BROKEN, error contains
  "sidecar signs a different head"
                            -> NOT_ESTABLISHED / HEAD_MISMATCH
BROKEN, error is exactly
  "signature_invalid"       -> NOT_ESTABLISHED / SIGNATURE_INVALID
BROKEN, any other error
  ("entry N carries i=...", "entry N prev does not match the
   previous hash", "entry N hash does not recompute")
                            -> NOT_ESTABLISHED / BROKEN_LINK
MALFORMED, error contains
  "authority block is not canonical JSON"
                            -> NOT_ESTABLISHED / NONCANONICAL_AUTHORITY_BLOCK
MALFORMED, any other error
  (entry lacks a required field; data present but not a string;
   genesis detail is not JSON; a malformed bindings block; an
   unreadable sidecar)
                            -> NOT_ESTABLISHED / MALFORMED_ARTIFACT

Notes on the mapping, stated plainly:

* Bindings-block malformations are reported by the verifier as
  MALFORMED with broken_at=0. They are defects of the genesis
  authority block's CONTENT, not of its canonical FORM, so they map
  to MALFORMED_ARTIFACT, not NONCANONICAL_AUTHORITY_BLOCK; the
  authority-block-check demonstrated entry records the exact
  verifier error text.
* The verifier stops at the first failure, so for BROKEN and most
  MALFORMED verdicts its dict carries no entries/head/counts and
  never reaches the signature leg. Artifact facts the declaration
  still needs are therefore read from the artifact itself, using
  the standard's own primitives (verify_receipts.chain_hash is not
  needed for this; counts and the recorded head are read as
  written, and the signature profile, when the verifier never
  reached the signature leg, is probed with
  verify_receipts.ed25519_verify against the recorded head, then
  the sidecar's stated head, trying the v1 domain then legacy).
* coverage.signature_profile has no enum value for "a sidecar is
  present but its signature verifies under neither domain". When
  the probe finds no verifying domain, declare() writes "none",
  meaning NO SIGNATURE PROFILE COULD BE ESTABLISHED; the truth of
  the matter is carried by the signature-verify demonstrated entry
  (outcome SIGNATURE_INVALID / HEAD_MISMATCH / fail, with the
  sidecar's presence in its observation). This is a limitation of
  the 0.1-review profile, named here rather than papered over.
* coverage.signer is declared ONLY when the verifier itself
  reports signed_by on a VALID verdict. For every other verdict
  the producer does not attribute a signer, even when a sidecar
  is present and its key is computable.
* declare() raises UndeclarableChainError when no conformant
  declaration can be honestly filled: the chain file is not
  readable as a non-empty JSON array of entries (verdict
  MALFORMED "cannot read chain" / "chain is not a non-empty JSON
  array"), or the last entry carries no hex64 `hash` field as
  written, so there is no recorded head to declare. A file that
  is not JSON has no recorded head; that is the honest outcome.

CLI:
  vbd_eri.py declare CHAIN.json [--sig S] [--require-signer]
  vbd_eri.py judge CHAIN.json DECL.json [--sig S] [--require-signer]
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import verify_receipts
import vbd_judge

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROFILE_PATH = os.path.join(_HERE, "vbd_profile.json")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")

ASSUMED_PROFILE = {
    "id": "a-profile",
    "kind": "profile-convention",
    "statement": "the canonical pipe form and the v1 signature "
                 "domain of the receipt-format draft are the "
                 "conventions this judgment was produced under",
}

EXCLUDED = [
    {"domain": "semantic-truth",
     "scope": "the truth of any statement a claim entry records"},
    {"domain": "runtime-enforcement",
     "scope": "whether the declared grants were enforced by the "
              "runtime that produced the chain"},
]


class UndeclarableChainError(Exception):
    """No conformant declaration can be honestly filled for this
    artifact (see the module docstring for the exact cases)."""


# ------------------------------------------------------------------
# artifact facts
# ------------------------------------------------------------------

def _raw_chain(chain_path):
    """The chain file read as written, or None if it is not a
    non-empty JSON array."""
    try:
        with open(chain_path) as f:
            chain = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(chain, list) or not chain:
        return None
    return chain


def _recorded_head(chain):
    """The artifact's recorded head: the last entry's `hash` field
    as written, or None if there is no hex64 hash to record."""
    last = chain[-1]
    if isinstance(last, dict):
        h = last.get("hash")
        if isinstance(h, str) and _HEX64.match(h):
            return h
    return None


def _counts(chain):
    """(claims, observations) counted as written, mirroring the
    verifier's split: kind == "claim" is a claim, everything else
    is an observation."""
    claims = sum(1 for e in chain
                 if isinstance(e, dict) and e.get("kind") == "claim")
    return claims, len(chain) - claims


def _authority_facts(chain):
    """What the genesis authority block, as written, supports:
    presence, canonical form (the standard's own canon()), the
    bindings judgment (verify_receipts.bindings_judgment), and any
    grants/leg the block carries."""
    facts = {"present": False, "canonical": None, "bindings_scope": "legacy",
             "bindings_error": None, "parse_error": None,
             "grants": None, "leg": None}
    if not chain:
        return facts
    first = chain[0]
    if not isinstance(first, dict) or first.get("kind") != "genesis":
        return facts
    facts["present"] = True
    detail = first.get("detail")
    try:
        obj = json.loads(detail)
    except (ValueError, TypeError):
        facts["parse_error"] = "genesis detail is not JSON"
        return facts
    if verify_receipts.canon(obj) != detail:
        facts["canonical"] = False
        return facts
    facts["canonical"] = True
    summary, berr = verify_receipts.bindings_judgment(obj, chain)
    facts["bindings_error"] = berr
    if summary is not None:
        facts["bindings_scope"] = summary["scope"]
    if isinstance(obj, dict):
        facts["grants"] = obj.get("grants")
        facts["leg"] = obj.get("leg")
    return facts


def _locate_sidecar(chain_path, sig_path):
    """Locate the signature sidecar exactly as verify_receipts does."""
    if sig_path is not None:
        return sig_path
    cand = chain_path[:-5] + ".sig.json" if chain_path.endswith(".json") \
        else chain_path + ".sig.json"
    return cand if os.path.exists(cand) else None


def _probe_signature(chain_path, sig_path, recorded_head):
    """Probe a sidecar the verifier never reached (or rejected):
    try the v1 domain, then legacy, against the recorded head and
    then the sidecar's stated head, using the standard verifier's
    own ed25519_verify. Returns sidecar presence, the profile that
    verifies (or None), and whether the signature verifies against
    the recorded head."""
    facts = {"sidecar_present": False, "profile": None,
             "valid_against_recorded_head": None, "sidecar_head": None,
             "unreadable": False}
    path = _locate_sidecar(chain_path, sig_path)
    if path is None:
        return facts
    facts["sidecar_present"] = True
    try:
        with open(path) as f:
            side = json.load(f)
        pk = bytes.fromhex(side["pubkey"])
        sig = bytes.fromhex(side["signature"])
    except (OSError, ValueError, KeyError, TypeError):
        facts["unreadable"] = True
        return facts
    facts["sidecar_head"] = side.get("head")
    if verify_receipts.degenerate_signature(sig, pk) is not None:
        # The guarded verifier refuses this material by name;
        # the probe must not re-derive a pass from the raw
        # equation it wraps (CRYPTOGRAPHIC ASSURANCE 001,
        # section 5, defect 2 — the probe previously recorded
        # signature-verify pass / valid: true over exactly
        # this material). Degenerate material verifies under
        # no profile, against no head.
        facts["valid_against_recorded_head"] = False
        return facts
    heads = []
    for h in (recorded_head, side.get("head")):
        if isinstance(h, str) and h not in heads:
            heads.append(h)
    for h in heads:
        prof = None
        if verify_receipts.ed25519_verify(
                sig, ("receipt-chain-v1:" + h).encode(), pk):
            prof = "v1"
        elif verify_receipts.ed25519_verify(sig, h.encode(), pk):
            prof = "legacy"
        if h == recorded_head:
            facts["valid_against_recorded_head"] = prof is not None
        if prof is not None and facts["profile"] is None:
            facts["profile"] = prof
    return facts


def _map_verdict(v):
    """(code, reason) for the declaration, per the mapping table in
    the module docstring."""
    code = v.get("verdict")
    err = v.get("error") or ""
    if code == "VALID":
        if v.get("signed_by"):
            return "ESTABLISHED", None
        return "ATTESTED_ONLY", None
    if code == "REFUSED":
        return "NOT_ESTABLISHED", "SIGNER_REQUIRED_BUT_ABSENT"
    if code == "BROKEN":
        if "sidecar signs a different head" in err:
            return "NOT_ESTABLISHED", "HEAD_MISMATCH"
        if err == "signature_invalid":
            return "NOT_ESTABLISHED", "SIGNATURE_INVALID"
        if err.startswith("signature_degenerate_"):
            # A degenerate refusal is a signature-validity
            # refusal, not a broken link. The verdict reason
            # uses the profile's signature code — the
            # 0.1-review reason vocabulary is a closed,
            # versioned list the completeness judge enforces
            # by membership, and adding codes to it is the
            # profile revision's work, not this mapping's —
            # while the degenerate NAME itself is carried
            # verbatim in the demonstrated signature-verify
            # entry (see _demonstrated), so the fact survives
            # in the declaration under its own name
            # (CRYPTOGRAPHIC ASSURANCE 001, section 5,
            # defect 1).
            return "NOT_ESTABLISHED", "SIGNATURE_INVALID"
        return "NOT_ESTABLISHED", "BROKEN_LINK"
    # MALFORMED (and anything unexpected, named as such)
    if "authority block is not canonical JSON" in err:
        return "NOT_ESTABLISHED", "NONCANONICAL_AUTHORITY_BLOCK"
    return "NOT_ESTABLISHED", "MALFORMED_ARTIFACT"


def _detect(chain_path, sig_path=None, require_signer=False):
    """Run the verifier and gather every fact declare() and
    judge_against() share, so the two can never drift apart."""
    rc, v = verify_receipts.judge(chain_path, sig_path, require_signer)
    chain = _raw_chain(chain_path)
    recorded_head = _recorded_head(chain) if chain is not None else None
    if "entries" in v:
        entries = v["entries"]
        claims_count = len(v.get("claims") or [])
        observations_count = v.get("observations") or 0
    elif chain is not None:
        entries = len(chain)
        claims_count, observations_count = _counts(chain)
    else:
        entries = claims_count = observations_count = None
    probe = None
    if "signature_profile" in v:
        sig_profile = v["signature_profile"] or "none"
    elif v.get("verdict") == "REFUSED":
        sig_profile = "none"
    else:
        probe = _probe_signature(chain_path, sig_path, recorded_head)
        sig_profile = probe["profile"] or "none"
    if probe is None and v.get("verdict") in ("BROKEN", "MALFORMED") \
            and "signature_profile" not in v:
        probe = _probe_signature(chain_path, sig_path, recorded_head)
    signer = v.get("signed_by") if v.get("verdict") == "VALID" else None
    return {
        "rc": rc,
        "verdict_dict": v,
        "chain": chain,
        "recorded_head": recorded_head,
        "entries": entries,
        "claims_count": claims_count,
        "observations_count": observations_count,
        "authority": _authority_facts(chain) if chain is not None
                     else _authority_facts(None),
        "probe": probe,
        "signature_profile": sig_profile,
        "signer": signer,
        "mapped": _map_verdict(v),
    }


# ------------------------------------------------------------------
# demonstrated entries
# ------------------------------------------------------------------

def _authority_observation(af):
    obs = {"authority_block_present": af["present"],
           "canonical": af["canonical"],
           "bindings_scope": af["bindings_scope"]}
    if af["present"] and af["canonical"]:
        if af["grants"] is not None:
            obs["grants"] = af["grants"]
        if af["leg"] is not None:
            obs["leg"] = af["leg"]
    return obs


def _authority_outcome(det):
    v = det["verdict_dict"]
    err = v.get("error") or ""
    if "authority block is not canonical JSON" in err:
        return "NONCANONICAL_AUTHORITY_BLOCK"
    af = det["authority"]
    if af["parse_error"]:
        return "MALFORMED_ARTIFACT"
    if af["present"] and af["canonical"] is False:
        return "NONCANONICAL_AUTHORITY_BLOCK"
    if af["bindings_error"]:
        return "MALFORMED_ARTIFACT"
    return "pass"


def _demonstrated(det):
    v = det["verdict_dict"]
    code = v.get("verdict")
    err = v.get("error") or ""
    entries = det["entries"]
    broken_at = v.get("broken_at")
    loop_done = "entries" in v  # the verifier finished the chain loop
    _, reason = det["mapped"]

    out = []

    # link-recompute + hash-recompute: one recompute pass in the
    # verifier; where it stopped is recorded from its own verdict.
    if loop_done:
        link_outcome = hash_outcome = "pass"
        link_obs = {"breaks": 0, "entries_recomputed": entries}
        hash_obs = {"head_recomputed": v.get("head")}
    elif code == "BROKEN":
        link_outcome = hash_outcome = "BROKEN_LINK"
        link_obs = {"breaks": 1, "broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": err}
        hash_obs = {"broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": err}
    elif code == "MALFORMED" and broken_at is not None:
        if reason == "NONCANONICAL_AUTHORITY_BLOCK" \
                or det["authority"]["parse_error"]:
            # the recompute pass reached the genesis authority
            # check and stopped there; linkage beyond entry 0 was
            # never established by the verifier
            link_outcome = hash_outcome = "fail"
            link_obs = {"breaks": 1, "broken_at": broken_at,
                        "entries_recomputed": broken_at,
                        "error": err}
            hash_obs = {"broken_at": broken_at,
                        "entries_recomputed": broken_at,
                        "error": err}
        else:
            link_outcome = hash_outcome = "MALFORMED_ARTIFACT"
            link_obs = {"breaks": 1, "broken_at": broken_at,
                        "entries_recomputed": broken_at,
                        "error": err}
            hash_obs = {"broken_at": broken_at,
                        "entries_recomputed": broken_at,
                        "error": err}
    else:
        link_outcome = hash_outcome = "MALFORMED_ARTIFACT"
        link_obs = {"breaks": 1, "error": err}
        hash_obs = {"error": err}
    out.append({"check": "link-recompute", "domain": "chain-integrity",
                "outcome": link_outcome, "observation": link_obs,
                "interpretation": None, "assumes": []})
    out.append({"check": "hash-recompute", "domain": "chain-integrity",
                "outcome": hash_outcome, "observation": hash_obs,
                "interpretation": None, "assumes": []})

    # signature-verify
    probe = det["probe"] or {"sidecar_present": False, "profile": None,
                             "valid_against_recorded_head": None,
                             "sidecar_head": None, "unreadable": False}
    sig = {"check": "signature-verify", "domain": "signature-validity",
           "interpretation": None, "assumes": []}
    if code == "VALID" and v.get("signed_by"):
        sig["outcome"] = "pass"
        sig["observation"] = {"signature_profile": v["signature_profile"],
                              "valid": True}
        sig["interpretation"] = \
            "the chain head is attested by the key whose " \
            "fingerprint is %s" % v["signed_by"]
        sig["assumes"] = ["a-profile"]
    elif code == "VALID":
        sig["outcome"] = "n/a"
        sig["observation"] = {"signature_profile": "none", "valid": None}
    elif code == "REFUSED":
        sig["outcome"] = "SIGNER_REQUIRED_BUT_ABSENT"
        sig["observation"] = {"signature_profile": "none", "valid": None,
                              "error": err}
    elif reason == "HEAD_MISMATCH":
        sig["outcome"] = "HEAD_MISMATCH"
        sig["observation"] = {
            "valid": False,
            "recomputed_head": v.get("head"),
            "sidecar_head": probe.get("sidecar_head"),
            "signature_profile": probe.get("profile")}
    elif err.startswith("signature_degenerate_"):
        # The verifier reached the signature leg and refused
        # by name; the demonstrated entry records that refusal
        # under its own name — the verifier's name verbatim in
        # the observation, its code form as the outcome — not
        # a probe-derived pass and not an "undetermined"
        # (CRYPTOGRAPHIC ASSURANCE 001, section 5, defect 2).
        # Checked before the SIGNATURE_INVALID branch: the
        # mapped verdict reason is SIGNATURE_INVALID for this
        # material, and the name would otherwise be shadowed.
        sig["outcome"] = err.upper()
        sig["observation"] = {"valid": False,
                              "signature_profile": None,
                              "error": err}
    elif reason == "SIGNATURE_INVALID":
        sig["outcome"] = "SIGNATURE_INVALID"
        sig["observation"] = {"valid": False, "signature_profile": None}
    elif "cannot read sidecar" in err:
        sig["outcome"] = "MALFORMED_ARTIFACT"
        sig["observation"] = {"valid": None, "error": err}
    elif not probe["sidecar_present"]:
        sig["outcome"] = "n/a"
        sig["observation"] = {"signature_profile": "none", "valid": None}
    elif probe["unreadable"]:
        sig["outcome"] = "fail"
        sig["observation"] = {
            "valid": None, "sidecar_present": True,
            "note": "the sidecar could not be read, and the "
                    "verifier stopped before the signature leg; "
                    "signature validity is undetermined"}
    elif probe["valid_against_recorded_head"]:
        sig["outcome"] = "pass"
        sig["observation"] = {
            "signature_profile": probe["profile"], "valid": True,
            "note": "the verifier stopped before the signature "
                    "leg; the signature was probed with the "
                    "standard verifier's ed25519_verify against "
                    "the chain's recorded head"}
    else:
        sig["outcome"] = "fail"
        sig["observation"] = {
            "signature_profile": probe["profile"], "valid": None,
            "note": "the verifier stopped before the signature "
                    "leg, and the sidecar signature does not "
                    "verify against the chain's recorded head; "
                    "signature validity is undetermined"}
    out.append(sig)

    # authority-block-check
    auth_outcome = _authority_outcome(det)
    auth_obs = _authority_observation(det["authority"])
    if auth_outcome != "pass":
        auth_obs = dict(auth_obs)
        auth_obs["error"] = err
    out.append({"check": "authority-block-check",
                "domain": "authority-declaration",
                "outcome": auth_outcome, "observation": auth_obs,
                "interpretation": None, "assumes": []})

    # claims-separation
    out.append({"check": "claims-separation",
                "domain": "claims-accounting",
                "outcome": "pass",
                "observation": {"claims": det["claims_count"],
                                "observations": det["observations_count"]},
                "interpretation": None, "assumes": []})
    return out


# ------------------------------------------------------------------
# producer
# ------------------------------------------------------------------

def declare(chain_path, sig_path=None, require_signer=False):
    """Build a conformant eri-receipt-judgment / receipt-chain VBD
    declaration from the verifier's actual verdict over the chain
    at chain_path. Raises UndeclarableChainError when no required
    field can be honestly filled (see module docstring)."""
    det = _detect(chain_path, sig_path, require_signer)
    if det["chain"] is None:
        raise UndeclarableChainError(
            "no conformant declaration exists for %s: the file "
            "cannot be read as a non-empty JSON array of chain "
            "entries (verifier: %s), so it has no recorded head, "
            "no entry range and no counts to declare"
            % (chain_path, det["verdict_dict"].get("error")))
    if det["recorded_head"] is None:
        raise UndeclarableChainError(
            "no conformant declaration exists for %s: the last "
            "entry carries no hex64 `hash` field as written, so "
            "the artifact has no recorded head to declare "
            "(verdict: %s)"
            % (chain_path, det["verdict_dict"].get("verdict")))
    code, reason = det["mapped"]
    return {
        "vbd": "0.1-review",
        "result_type": "eri-receipt-judgment",
        "subject": {"artifact_family": "receipt-chain",
                    "artifact_id": os.path.basename(chain_path)},
        "verdict": {"code": code, "reason": reason},
        "issued_at": time.time(),
        "demonstrated": _demonstrated(det),
        "assumed": [dict(ASSUMED_PROFILE)],
        "excluded": [dict(e) for e in EXCLUDED],
        "unknown": [],
        "coverage": {
            "claims_count": det["claims_count"],
            "observations_count": det["observations_count"],
            "entry_range": [0, det["entries"] - 1],
            "head": det["recorded_head"],
            "signature_profile": det["signature_profile"],
            "signer": det["signer"],
        },
        "profile": {"name": "vbd", "version": "0.1-review"},
    }


# ------------------------------------------------------------------
# chain-vs-declaration judge
# ------------------------------------------------------------------

def judge_against(chain_path, decl, sig_path=None, require_signer=False):
    """Judge a declaration against its chain. Conformance first
    (spec section 5): a non-conformant declaration is refused with
    vbd_judge's DECLARATION_INCOMPLETE result, untouched, and the
    artifact is never examined. A conformant declaration is then
    cross-checked field by field against the artifact as detected
    by verify_receipts; every divergence is a mismatch entry."""
    profile = vbd_judge.load_profile(_PROFILE_PATH)
    conf = vbd_judge.judge(profile, decl)
    if conf["judge_verdict"] != "DECLARATION_CONFORMANT":
        return conf
    det = _detect(chain_path, sig_path, require_signer)
    cov = decl.get("coverage") or {}
    dcode, dreason = det["mapped"]
    checks = [
        ("coverage.head", cov.get("head"), det["recorded_head"]),
        ("coverage.entry_range", cov.get("entry_range"),
         [0, det["entries"] - 1] if det["entries"] is not None else None),
        ("coverage.claims_count", cov.get("claims_count"),
         det["claims_count"]),
        ("coverage.observations_count", cov.get("observations_count"),
         det["observations_count"]),
        ("coverage.signer", cov.get("signer"), det["signer"]),
        ("coverage.signature_profile", cov.get("signature_profile"),
         det["signature_profile"]),
        ("verdict.code", (decl.get("verdict") or {}).get("code"), dcode),
        ("verdict.reason", (decl.get("verdict") or {}).get("reason"),
         dreason),
    ]
    mismatches = [{"field": f, "declared": d, "detected": t}
                  for f, d, t in checks if d != t]
    if mismatches:
        names = ", ".join("'%s'" % m["field"] for m in mismatches)
        return {
            "judge_verdict": "NOT_ESTABLISHED",
            "reason_code": "DECLARED_VS_DETECTED_MISMATCH",
            "mismatches": mismatches,
            "refusal": "I decline to spend this verdict because "
                       "its declaration does not match the "
                       "artifact as detected: the field(s) %s "
                       "differ between the declaration and the "
                       "detected artifact, and I will not guess "
                       "which is correct." % names,
            "detail": "the declaration is conformant in form, but "
                      "what it declares is not what the artifact "
                      "shows; the verdict may not be spent until "
                      "declaration and artifact agree",
        }
    v = det["verdict_dict"]
    return {
        "judge_verdict": "DECLARED_MATCHES_DETECTED",
        "reason_code": None,
        "mismatches": [],
        "refusal": None,
        "chain_verdict": {
            "verdict": v.get("verdict"),
            "entries": det["entries"],
            "head": det["recorded_head"],
            "claims_count": det["claims_count"],
            "observations_count": det["observations_count"],
            "signed_by": det["signer"],
            "signature_profile": det["signature_profile"],
        },
        "detail": "the declaration is conformant and every "
                  "cross-checked field matches the artifact as "
                  "detected by the standalone verifier",
    }


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def _parse_opts(args):
    sig_path, require = None, False
    rest = []
    i = 0
    while i < len(args):
        if args[i] == "--sig":
            sig_path = args[i + 1]
            i += 2
        elif args[i] == "--require-signer":
            require = True
            i += 1
        else:
            rest.append(args[i])
            i += 1
    return rest, sig_path, require


def main(argv):
    if len(argv) < 2 or argv[1] not in ("declare", "judge"):
        print(__doc__)
        return 2
    cmd = argv[1]
    rest, sig_path, require = _parse_opts(argv[2:])
    if cmd == "declare":
        if len(rest) != 1:
            print("usage: vbd_eri.py declare CHAIN.json "
                  "[--sig S] [--require-signer]", file=sys.stderr)
            return 2
        try:
            decl = declare(rest[0], sig_path, require)
        except UndeclarableChainError as e:
            print(json.dumps({"error": "UNDECLARABLE_CHAIN",
                              "detail": str(e)}, indent=2),
                  file=sys.stderr)
            return 1
        print(json.dumps(decl, indent=2, sort_keys=True))
        return 0
    if len(rest) != 2:
        print("usage: vbd_eri.py judge CHAIN.json DECL.json "
              "[--sig S] [--require-signer]", file=sys.stderr)
        return 2
    with open(rest[1]) as f:
        decl = json.load(f)
    result = judge_against(rest[0], decl, sig_path, require)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["judge_verdict"] == "DECLARED_MATCHES_DETECTED" \
        else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
