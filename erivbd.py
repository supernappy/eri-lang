#!/usr/bin/env python3
"""erivbd.py — the IN-TREE VBD composition point for Eri receipt chains.

COMPOSITION DECISION (read this first)
--------------------------------------
This module is a WRAPPER, not an edit to eri3.py. eri3.py is being
actively edited by a parallel program (CLOSE-THE-FOUR), so the VBD
composition lives in this new module, which USES eri3's own
primitives — eri3.verify_receipts for the verdict, eri3._chain_hash
for recompute, eri3.eriid.checkvalid / eriid.fingerprint for the
signature leg, and eri3._chain_scope for the genesis bindings
scope. Because the declaration's facts are produced by the same
code Eri's judge runs, the declaration agrees with Eri's judge by
construction rather than by parallel reimplementation.

The natural in-tree composition points inside eri3.py — the
return of verify_receipts and cmd_replay's judgment path — were
NOT taken, precisely because of that parallel program. A future
integration, once eri3.py is quiet, would call declare()/judge()
from those two points (verify after its chain walk, replay after
its signature judgment) instead of from this wrapper's CLI.

WHAT THIS MODULE DOES
---------------------
declare(path) -> dict
    Build the VBD boundary declaration (profile "vbd",
    version "0.1-review"; result_type "eri-receipt-judgment",
    artifact family "receipt-chain") for the receipts file at
    `path`. The envelope, quadrants and coverage are exactly the
    standalone producer's shape (standard/vbd_eri.py): the same
    fields, the same assumed/excluded entries, the same five
    demonstrated checks with structured observations.

judge(path, decl) -> dict
    Judge a declaration against the chain at `path`, mirroring
    the standalone vbd_eri.judge_against semantics: FIRST the
    production VBD judge from standard/ (vbd_judge.judge over
    vbd_profile.json, loaded by file path via importlib — the
    pattern the VBD battery uses) decides conformance, and a
    DECLARATION_INCOMPLETE refusal is returned untouched; only
    then are declared coverage/verdict cross-checked against the
    facts this module's own walk detects (head, entry_range,
    counts, signer, signature_profile, verdict mapping) —
    DECLARED_MATCHES_DETECTED, or DECLARED_VS_DETECTED_MISMATCH
    naming the fields.

CLI:
    erivbd.py declare RECEIPTS.json          prints declaration JSON
    erivbd.py judge RECEIPTS.json DECL.json  prints result JSON;
                                             exit 0 iff
                                             DECLARED_MATCHES_DETECTED

VERDICT / REASON MAPPING (declare)
----------------------------------
    chain valid, signature verifies   ESTABLISHED     / None
    chain valid, no sidecar           ATTESTED_ONLY   / None
    link, prev, index or hash break   NOT_ESTABLISHED / BROKEN_LINK
    structurally incomplete entry     NOT_ESTABLISHED / MALFORMED_ARTIFACT
    genesis detail is not JSON        NOT_ESTABLISHED / MALFORMED_ARTIFACT
    genesis detail parses but is not
      canonical JSON                  NOT_ESTABLISHED / NONCANONICAL_AUTHORITY_BLOCK
    signature does not verify under
      either profile, or the sidecar
      record is malformed             NOT_ESTABLISHED / SIGNATURE_INVALID
    sidecar head != recorded head     NOT_ESTABLISHED / HEAD_MISMATCH

    One deliberate divergence from the standalone producer, taken
    because this wrapper follows eri3 by construction: eri3 names
    a malformed signature sidecar a SIGNATURE RECORD problem and
    refuses the chain on that leg, so it maps here to
    SIGNATURE_INVALID; the standalone verifier (written from the
    draft alone) reports an unreadable sidecar as MALFORMED and
    its producer maps it to MALFORMED_ARTIFACT. On every chain
    whose sidecar is readable the two producers agree.

    declare() raises UndeclarableChainError when no conformant
    declaration can be honestly filled — the file cannot be read
    as a non-empty JSON array of entries, or its last entry
    carries no hex64 `hash` as written, so there is no recorded
    head to declare (the standalone producer's rule, adopted
    unchanged).

SIGNATURE METHOD
----------------
eri3's Ed25519 verification is not inline-only: verify_receipts
itself calls eriid.checkvalid(sig, head.encode(), pk) (module
eriid, imported by eri3), so this wrapper reuses that exact
helper through eri3.eriid; the signer name is the fingerprint
hex eriid.fingerprint carries, rendered under the authority
block's declared namespace or bare, per draft section 4 (the
standalone verifier's rendering). The verdict comes from eri3.verify_receipts's return code
(0 = chain valid — it also checks the signature sidecar at
path.replace(".receipts.json", ".receipts.sig.json") and returns
1 on signature-record problems), called under
contextlib.redirect_stdout so callers get data, not prints; the
captured stdout text is used only to distinguish its named
signature outcomes ("SIGNATURE RECORD MALFORMED" / "SIGNATURE
INVALID") when mapping the reason code. The profile is
determined by probing both messages with eriid.checkvalid: the
domain-prefixed "receipt-chain-v1:" + head (profile "v1", draft
section 4) and the bare head (profile "legacy").
DETERMINED FROM eri3's SOURCE, NOT GUESSED: eri3 signs and
verifies the BARE head only — no domain-prefixed variant exists
in eri3 — so every in-tree Eri chain is the legacy profile; the
v1 probe exists so a foreign v1-signed chain is still named
correctly. Like the standalone producer, coverage.signer is
declared only on an ESTABLISHED verdict, and
coverage.signature_profile is "none" when no profile could be
established (a limitation of the 0.1-review profile, named in
the standalone producer's docstring and adopted here).

Scope note: this wrapper declares LIST chains (the form every
in-tree example takes). A segmented testimony manifest
(format "ola-testimony-2") is outside its scope and raises
UndeclarableChainError — declared, never silently passed.
"""

import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import eri3  # noqa: E402  the in-tree interpreter/judge module

_eriid = eri3.eriid  # eri3's own Ed25519 helper module

VBD_VERSION = "0.1-review"
PROFILE_NAME = "vbd"

_STD_JUDGE_PATH = os.path.join(_HERE, "standard", "vbd_judge.py")
_STD_PROFILE_PATH = os.path.join(_HERE, "standard", "vbd_profile.json")

_HEX64 = re.compile(r"^[0-9a-f]{64}$")

# The standalone producer's assumed / excluded entries, verbatim:
# the in-tree declaration must carry the same fence.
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


def _load_standard():
    """Load the production VBD judge + profile from standard/ by
    file path (importlib — the pattern the VBD battery uses).
    Returns (vbd_judge_module, profile_dict). Raises RuntimeError
    naming the missing file when the parallel worker's files are
    not present."""
    for p in (_STD_JUDGE_PATH, _STD_PROFILE_PATH):
        if not os.path.exists(p):
            raise RuntimeError(
                f"standard VBD file missing: {p} — the production "
                f"judge/profile have not landed yet")
    spec = importlib.util.spec_from_file_location(
        "vbd_judge", _STD_JUDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    profile = mod.load_profile(_STD_PROFILE_PATH)
    return mod, profile


def _canon(obj):
    """Canonical JSON re-serialization, mirroring eri3's rule for
    the genesis authority block (sorted keys, no spaces)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _sidecar_path(path):
    return path.replace(".receipts.json", ".receipts.sig.json")


def _raw_chain(path):
    """The chain file read as written, or None if it is not a
    non-empty JSON array."""
    try:
        with open(path) as f:
            chain = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(chain, list) or not chain:
        return None
    return chain


def _recorded_head(chain):
    """The artifact's recorded head: the last entry's `hash`
    field as written, or None if there is no hex64 hash."""
    last = chain[-1]
    if isinstance(last, dict):
        h = last.get("hash")
        if isinstance(h, str) and _HEX64.match(h):
            return h
    return None


def _counts(chain):
    """(claims, observations) counted as written: kind == "claim"
    is a claim (receipt draft section 3), everything else is an
    observation."""
    claims = sum(1 for e in chain
                 if isinstance(e, dict) and e.get("kind") == "claim")
    return claims, len(chain) - claims


def _walk(chain):
    """Recompute the chain with eri3._chain_hash. Returns a facts
    dict; the first fault found is reported as
    (reason_code, break_index_or_None)."""
    facts = {
        "link_ok": False, "fault": None, "fault_detail": "",
        "authority_state": "absent", "authority": None,
        "bindings_scope": "legacy", "bindings_parts": [],
    }
    label, parts = eri3._chain_scope(chain)
    facts["bindings_scope"] = label
    facts["bindings_parts"] = list(parts)
    prev = "GENESIS"
    for n, e in enumerate(chain):
        if not isinstance(e, dict) or not all(
                k in e for k in ("i", "kind", "detail", "prev", "hash")) \
                or not isinstance(e.get("detail"), str) \
                or (e.get("data") is not None
                    and not isinstance(e.get("data"), str)):
            facts["fault"] = ("MALFORMED_ARTIFACT", n)
            facts["fault_detail"] = \
                f"entry {n} lacks a required field"
            return facts
        h = eri3._chain_hash(e["i"], e["kind"], e["detail"],
                             e["prev"], e.get("data"))
        if e["i"] != n or e["prev"] != prev or e["hash"] != h:
            facts["fault"] = ("BROKEN_LINK", n)
            facts["fault_detail"] = (
                f"entry {n} hash does not recompute" if e["hash"] != h
                else f"entry {n} prev does not match the previous hash"
                if e["prev"] != prev
                else f"entry {n} carries i={e['i']}")
            return facts
        prev = h
        if n == 0 and e["kind"] == "genesis":
            try:
                obj = json.loads(e["detail"])
            except ValueError:
                facts["authority_state"] = "unparseable"
                facts["fault"] = ("MALFORMED_ARTIFACT", 0)
                facts["fault_detail"] = "genesis detail is not JSON"
                return facts
            if _canon(obj) != e["detail"]:
                facts["authority_state"] = "noncanonical"
                facts["fault"] = ("NONCANONICAL_AUTHORITY_BLOCK", 0)
                facts["fault_detail"] = \
                    "authority block is not canonical JSON"
                return facts
            facts["authority_state"] = "canonical"
            facts["authority"] = obj
    facts["link_ok"] = True
    return facts


def _signature_facts(path, recorded_head, authority=None):
    """Signature facts for the sidecar, probed with eri3's own
    eriid.checkvalid (the helper verify_receipts uses): v1 domain
    first, then the bare head (legacy), against the recorded head
    and then the sidecar's stated head."""
    out = {"present": False, "state": "absent", "profile": None,
           "signer": None, "sidecar_head": None,
           "valid_against_recorded_head": None, "unreadable": False,
           "degenerate": None}
    sig_path = _sidecar_path(path)
    if not os.path.exists(sig_path):
        return out
    out["present"] = True
    try:
        with open(sig_path) as f:
            side = json.load(f)
        pk = bytes.fromhex(side["pubkey"])
        sig = bytes.fromhex(side["signature"])
    except (OSError, ValueError, KeyError, TypeError):
        out["unreadable"] = True
        out["state"] = "malformed"
        return out
    out["sidecar_head"] = side.get("head")
    # Degenerate material is named once, here, in the
    # standalone verifier's vocabulary, so the declaration's
    # verdict and its signature-verify entry carry the same
    # refusal the standalone path carries (CRYPTOGRAPHIC
    # ASSURANCE 001 repair — the two VBD compositions must
    # reach the same verdict on identical material).
    out["degenerate"] = _eriid.degenerate_signature(sig, pk)
    # Signer naming follows draft section 4, exactly as the
    # standalone verifier renders it: the fingerprint is the
    # first 16 hex of sha256(pubkey) (the hex eriid.fingerprint
    # carries), shown under the authority block's declared
    # producer namespace when it declares one, otherwise bare.
    # (eriid.fingerprint always prefixes "ola:"; on a chain whose
    # genesis declares the ola: namespace the two renderings are
    # identical, and on a pre-genesis chain the draft's rule —
    # bare hex — is the one the standalone producer follows.)
    fp = _eriid.fingerprint(pk).split(":", 1)[1]
    ns = None
    if isinstance(authority, dict) \
            and isinstance(authority.get("producer"), dict):
        ns = authority["producer"].get("namespace")
    out["signer"] = fp if not ns else (
        ns + fp if ns.endswith(":") else f"{ns}:{fp}")
    heads = []
    for h in (recorded_head, side.get("head")):
        if isinstance(h, str) and h not in heads:
            heads.append(h)
    for h in heads:
        prof = None
        if _eriid.checkvalid(sig, ("receipt-chain-v1:" + h).encode(), pk):
            prof = "v1"
        elif _eriid.checkvalid(sig, h.encode(), pk):
            prof = "legacy"
        if h == recorded_head:
            out["valid_against_recorded_head"] = prof is not None
        if prof is not None and out["profile"] is None:
            out["profile"] = prof
    if out["sidecar_head"] != recorded_head:
        out["state"] = "head_mismatch"
    elif out["valid_against_recorded_head"]:
        out["state"] = "valid"
    else:
        out["state"] = "invalid"
    return out


def _detect(path):
    """Every fact declare() and judge() share, so the two can
    never drift apart: eri3.verify_receipts's verdict (prints
    captured), plus this module's walk, counts and signature
    probe."""
    chain = _raw_chain(path)
    if chain is None:
        raise UndeclarableChainError(
            f"no conformant declaration exists for {path}: the "
            f"file cannot be read as a non-empty JSON array of "
            f"chain entries, so it has no recorded head, no entry "
            f"range and no counts to declare")
    if isinstance(chain, dict):  # unreachable via _raw_chain; kept explicit
        raise UndeclarableChainError(
            f"segmented testimony at {path} is outside this "
            f"wrapper's list-chain scope")
    recorded_head = _recorded_head(chain)
    if recorded_head is None:
        raise UndeclarableChainError(
            f"no conformant declaration exists for {path}: the "
            f"last entry carries no hex64 `hash` field as written, "
            f"so the artifact has no recorded head to declare")

    buf = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(buf), \
            contextlib.redirect_stderr(err):
        try:
            rc = eri3.verify_receipts(path)
        except Exception as e:  # a judge crash is a broken artifact
            rc = 1
            print(f"verify_receipts raised: {e}")
    text = buf.getvalue() + err.getvalue()

    facts = _walk(chain)
    claims, observations = _counts(chain)
    sig = _signature_facts(path, recorded_head, facts["authority"])

    # Verdict mapping: the walk's fault first (it is the finer
    # instrument), then the signature leg, then eri3's own
    # refusal mapped from its captured words — never upgraded.
    if facts["fault"] is not None:
        verdict, reason = "NOT_ESTABLISHED", facts["fault"][0]
    elif sig["state"] == "head_mismatch":
        verdict, reason = "NOT_ESTABLISHED", "HEAD_MISMATCH"
    elif sig.get("degenerate"):
        # Same form as the standalone composition: the
        # profile's signature code as the verdict reason, the
        # degenerate name carried in the demonstrated
        # signature-verify entry — identical verdict, reason
        # and entry on identical material.
        verdict, reason = "NOT_ESTABLISHED", "SIGNATURE_INVALID"
    elif sig["state"] in ("invalid", "malformed"):
        verdict, reason = "NOT_ESTABLISHED", "SIGNATURE_INVALID"
    elif rc != 0:
        if "SIGNATURE RECORD MALFORMED" in text \
                or "SIGNATURE INVALID" in text:
            verdict, reason = "NOT_ESTABLISHED", "SIGNATURE_INVALID"
        elif "malformed" in text.lower():
            verdict, reason = "NOT_ESTABLISHED", "MALFORMED_ARTIFACT"
        else:
            verdict, reason = "NOT_ESTABLISHED", "BROKEN_LINK"
    elif sig["state"] == "valid":
        verdict, reason = "ESTABLISHED", None
    else:
        verdict, reason = "ATTESTED_ONLY", None

    # eriid.fingerprint is eriid's own rendering ("ola:" +
    # sha256(pubkey)[:16]) — the same name verify_receipts prints.
    # Declared only on an ESTABLISHED verdict, as the standalone
    # producer declares it.
    signer = sig["signer"] if verdict == "ESTABLISHED" else None
    return {
        "chain": chain, "entries": len(chain),
        "recorded_head": recorded_head,
        "claims_count": claims, "observations_count": observations,
        "facts": facts, "sig": sig, "rc": rc, "verify_text": text,
        "verdict": verdict, "reason": reason,
        "signature_profile": sig["profile"] or "none",
        "signer": signer,
    }


def _demonstrated(det):
    facts, sig = det["facts"], det["sig"]
    fault = facts["fault"]
    broken_at = fault[1] if fault else None
    reason = det["reason"]
    entries = det["entries"]
    out = []

    if fault is None:
        link_outcome = hash_outcome = "pass"
        link_obs = {"breaks": 0, "entries_recomputed": entries}
        hash_obs = {"head_recomputed": det["recorded_head"]}
    elif reason == "BROKEN_LINK":
        link_outcome = hash_outcome = "BROKEN_LINK"
        link_obs = {"breaks": 1, "broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": facts["fault_detail"]}
        hash_obs = {"broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": facts["fault_detail"]}
    elif reason == "NONCANONICAL_AUTHORITY_BLOCK" \
            or facts["authority_state"] == "unparseable":
        # the recompute pass reached the genesis authority check
        # and stopped there; linkage beyond entry 0 was never
        # established by this walk
        link_outcome = hash_outcome = "fail"
        link_obs = {"breaks": 1, "broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": facts["fault_detail"]}
        hash_obs = {"broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": facts["fault_detail"]}
    else:
        link_outcome = hash_outcome = "MALFORMED_ARTIFACT"
        link_obs = {"breaks": 1, "broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": facts["fault_detail"]}
        hash_obs = {"broken_at": broken_at,
                    "entries_recomputed": broken_at,
                    "error": facts["fault_detail"]}
    out.append({"check": "link-recompute", "domain": "chain-integrity",
                "outcome": link_outcome, "observation": link_obs,
                "interpretation": None, "assumes": []})
    out.append({"check": "hash-recompute", "domain": "chain-integrity",
                "outcome": hash_outcome, "observation": hash_obs,
                "interpretation": None, "assumes": []})

    sig_e = {"check": "signature-verify", "domain": "signature-validity",
             "interpretation": None, "assumes": []}
    if det["verdict"] == "ESTABLISHED":
        sig_e["outcome"] = "pass"
        sig_e["observation"] = {
            "signature_profile": det["signature_profile"],
            "valid": True}
        sig_e["interpretation"] = \
            "the chain head is attested by the key whose " \
            "fingerprint is %s" % det["signer"]
        sig_e["assumes"] = ["a-profile"]
    elif det["verdict"] == "ATTESTED_ONLY":
        sig_e["outcome"] = "n/a"
        sig_e["observation"] = {"signature_profile": "none",
                                "valid": None}
    elif reason == "HEAD_MISMATCH":
        sig_e["outcome"] = "HEAD_MISMATCH"
        sig_e["observation"] = {
            "valid": False,
            "recomputed_head": det["recorded_head"],
            "sidecar_head": sig["sidecar_head"],
            "signature_profile": sig["profile"]}
    elif det["sig"].get("degenerate"):
        # The refusal keeps its name in the demonstrated
        # entry — the verifier's name verbatim in the
        # observation, its code form as the outcome — the
        # same entry the standalone composition records for
        # identical material. (Checked before the plain
        # SIGNATURE_INVALID branches: the verdict reason is
        # SIGNATURE_INVALID for this material too, and the
        # name would otherwise be shadowed by them.)
        sig_e["outcome"] = det["sig"]["degenerate"].upper()
        sig_e["observation"] = {"valid": False,
                                "signature_profile": None,
                                "error": det["sig"]["degenerate"]}
    elif reason == "SIGNATURE_INVALID" and sig["unreadable"]:
        sig_e["outcome"] = "SIGNATURE_INVALID"
        sig_e["observation"] = {
            "valid": False, "signature_profile": None,
            "error": "signature record malformed — authorship "
                     "unproven (eri3's named outcome)"}
    elif reason == "SIGNATURE_INVALID":
        sig_e["outcome"] = "SIGNATURE_INVALID"
        sig_e["observation"] = {"valid": False,
                                "signature_profile": None}
    elif not sig["present"]:
        sig_e["outcome"] = "n/a"
        sig_e["observation"] = {"signature_profile": "none",
                                "valid": None}
    elif sig["valid_against_recorded_head"]:
        sig_e["outcome"] = "pass"
        sig_e["observation"] = {
            "signature_profile": sig["profile"], "valid": True,
            "note": "eri3.verify_receipts stopped before the "
                    "signature leg; the signature was probed with "
                    "eriid.checkvalid against the chain's recorded "
                    "head"}
    else:
        sig_e["outcome"] = "fail"
        sig_e["observation"] = {
            "signature_profile": sig["profile"], "valid": None,
            "note": "eri3.verify_receipts stopped before the "
                    "signature leg, and the sidecar signature "
                    "does not verify against the chain's recorded "
                    "head; signature validity is undetermined"}
    out.append(sig_e)

    if facts["authority_state"] == "noncanonical":
        auth_outcome = "NONCANONICAL_AUTHORITY_BLOCK"
    elif facts["authority_state"] == "unparseable":
        auth_outcome = "MALFORMED_ARTIFACT"
    else:
        auth_outcome = "pass"
    auth_obs = {"authority_block_present":
                facts["authority_state"] != "absent",
                "canonical": (True if facts["authority_state"] == "canonical"
                              else False if facts["authority_state"]
                              in ("noncanonical", "unparseable")
                              else None),
                "bindings_scope": facts["bindings_scope"]}
    if facts["authority_state"] == "canonical" \
            and isinstance(facts["authority"], dict):
        if facts["authority"].get("grants") is not None:
            auth_obs["grants"] = facts["authority"]["grants"]
        if facts["authority"].get("leg") is not None:
            auth_obs["leg"] = facts["authority"]["leg"]
        # the bindings scope, structurally: which components the
        # genesis commits to (eri3._chain_scope's own reading)
        auth_obs["bindings_committed"] = facts["bindings_parts"]
        auth_obs["bindings_not_committed"] = [
            p for p in eri3._BINDING_PARTS
            if p not in facts["bindings_parts"]]
    if auth_outcome != "pass":
        auth_obs["error"] = facts["fault_detail"]
    out.append({"check": "authority-block-check",
                "domain": "authority-declaration",
                "outcome": auth_outcome, "observation": auth_obs,
                "interpretation": None, "assumes": []})

    out.append({"check": "claims-separation",
                "domain": "claims-accounting",
                "outcome": "pass",
                "observation": {"claims": det["claims_count"],
                                "observations":
                                det["observations_count"]},
                "interpretation": None, "assumes": []})
    return out


def declare(path):
    """Build the VBD declaration for the receipt chain at `path`.
    See the module docstring for the verdict/reason mapping."""
    det = _detect(path)
    return {
        "vbd": VBD_VERSION,
        "result_type": "eri-receipt-judgment",
        "subject": {
            "artifact_family": "receipt-chain",
            "artifact_id": os.path.basename(path),
        },
        "verdict": {"code": det["verdict"], "reason": det["reason"]},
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
        "profile": {"name": PROFILE_NAME, "version": VBD_VERSION},
    }


def judge(path, decl):
    """Judge declaration `decl` against the chain at `path`.
    Conformance first (standard judge; a DECLARATION_INCOMPLETE
    refusal is returned untouched), then declared-vs-detected
    cross-checks on coverage and verdict — mirroring the
    standalone vbd_eri.judge_against semantics."""
    vbd_judge, profile = _load_standard()
    conf = vbd_judge.judge(profile, decl)
    if conf["judge_verdict"] != "DECLARATION_CONFORMANT":
        return conf
    det = _detect(path)
    cov = decl.get("coverage") or {}
    checks = [
        ("coverage.head", cov.get("head"), det["recorded_head"]),
        ("coverage.entry_range", cov.get("entry_range"),
         [0, det["entries"] - 1]),
        ("coverage.claims_count", cov.get("claims_count"),
         det["claims_count"]),
        ("coverage.observations_count", cov.get("observations_count"),
         det["observations_count"]),
        ("coverage.signer", cov.get("signer"), det["signer"]),
        ("coverage.signature_profile", cov.get("signature_profile"),
         det["signature_profile"]),
        ("verdict.code", (decl.get("verdict") or {}).get("code"),
         det["verdict"]),
        ("verdict.reason", (decl.get("verdict") or {}).get("reason"),
         det["reason"]),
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
    return {
        "judge_verdict": "DECLARED_MATCHES_DETECTED",
        "reason_code": None,
        "mismatches": [],
        "refusal": None,
        "chain_verdict": {
            "verdict": det["verdict"],
            "entries": det["entries"],
            "head": det["recorded_head"],
            "claims_count": det["claims_count"],
            "observations_count": det["observations_count"],
            "signed_by": det["signer"],
            "signature_profile": det["signature_profile"],
        },
        "detail": "the declaration is conformant and every "
                  "cross-checked field matches the artifact as "
                  "detected by eri3 (the in-tree judge)",
    }


def main(argv):
    if len(argv) >= 3 and argv[1] == "declare":
        try:
            decl = declare(argv[2])
        except UndeclarableChainError as e:
            print(json.dumps({"error": "UNDECLARABLE_CHAIN",
                              "detail": str(e)}, indent=1,
                             sort_keys=True), file=sys.stderr)
            return 1
        print(json.dumps(decl, indent=1, sort_keys=True))
        return 0
    if len(argv) >= 4 and argv[1] == "judge":
        try:
            with open(argv[3]) as f:
                decl = json.load(f)
        except (OSError, ValueError) as e:
            print(json.dumps({
                "judge_verdict": "NOT_ESTABLISHED",
                "reason_code": "DECLARATION_INCOMPLETE",
                "missing": [], "mismatches": [],
                "refusal": f"declaration could not be read: {e}"},
                indent=1, sort_keys=True))
            return 1
        try:
            result = judge(argv[2], decl)
        except RuntimeError as e:
            print(json.dumps({
                "judge_verdict": "NOT_ESTABLISHED",
                "reason_code": "STANDARD_JUDGE_UNAVAILABLE",
                "missing": [], "mismatches": [],
                "refusal": str(e)}, indent=1, sort_keys=True))
            return 1
        except UndeclarableChainError as e:
            print(json.dumps({
                "judge_verdict": "NOT_ESTABLISHED",
                "reason_code": "MALFORMED_ARTIFACT",
                "missing": [], "mismatches": [],
                "refusal": str(e)}, indent=1, sort_keys=True))
            return 1
        print(json.dumps(result, indent=1, sort_keys=True))
        return 0 if result.get("judge_verdict") == \
            "DECLARED_MATCHES_DETECTED" else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
