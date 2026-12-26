#!/usr/bin/env python3
"""vbd_judge.py — the production VBD conformance judge (Eri standard).

Production descendant of the VBD-001 review judge
(~/workspace/projects/strata-db/vbd-001/judge/vbd_judge.py), which was
implemented from VBD-SPEC-DRAFT.md / vbd_profile.json ONLY. The judging
rules and the refusal text are carried over unchanged: this module
judges a Verification Boundary Declaration for conformance to the
profile it is handed. It never judges the underlying evidence; it
judges whether the declaration fences the verdict it carries.
Any non-conformance -> NOT_ESTABLISHED / DECLARATION_INCOMPLETE
naming the offending field(s), with a refusal sentence (the
Trial 004 pattern). Full conformance -> DECLARATION_CONFORMANT.

Eri-free by design: Python standard library only, no imports from
the Eri tree.

Library use:
    profile = load_profile("vbd_profile.json")
    result = judge(profile, decl)          # -> dict

CLI:
    vbd_judge.py PROFILE DECL.json
"""
import json
import re
import sys


def load_profile(path):
    """Load a VBD profile JSON document from *path*."""
    with open(path) as f:
        return json.load(f)

HEX64 = re.compile(r"^[0-9a-f]{64}$")
CODE = re.compile(r"^[A-Z][A-Z0-9_]+$")


def type_ok(value, t):
    if t == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return (isinstance(value, (int, float))
                and not isinstance(value, bool))
    if t == "bool":
        return isinstance(value, bool)
    if t == "string":
        return isinstance(value, str) and len(value) > 0
    if t == "string|null":
        return value is None or type_ok(value, "string")
    if t == "int|null":
        return value is None or type_ok(value, "int")
    if t == "number|null":
        return value is None or type_ok(value, "number")
    if t == "bool|null":
        return value is None or isinstance(value, bool)
    if t == "hex64":
        return isinstance(value, str) and bool(HEX64.match(value))
    if t == "fingerprint":
        return isinstance(value, str) and bool(re.match(
            r"^([A-Za-z][\w-]*:)?[0-9a-f]{16}$", value))
    if t == "fingerprint|null":
        return value is None or type_ok(value, "fingerprint")
    if t == "auditid":
        return isinstance(value, str) and bool(re.match(
            r"^.+:\d+:\d+$", value))
    if t == "hex64|null":
        return value is None or type_ok(value, "hex64")
    if t == "range2":
        return (isinstance(value, list) and len(value) == 2
                and all(type_ok(v, "int") for v in value)
                and value[0] <= value[1])
    if t == "strarray":
        return (isinstance(value, list)
                and all(isinstance(v, str) for v in value))
    if t.startswith("enum:"):
        return value in t[5:].split(",")
    raise ValueError("unknown type " + t)


def resolve_type(profile, decl):
    """Return (type_cfg, variant_cfg_or_None)."""
    tname = decl.get("result_type")
    tcfg = profile["types"].get(tname)
    if tcfg is None:
        return None, None
    vk = tcfg.get("variant_key")
    if vk:
        subj = decl.get("subject") or {}
        vname = subj.get(vk)
        vcfg = tcfg["variants"].get(vname)
        return tcfg, vcfg
    return tcfg, None


def eff(tcfg, vcfg, key, default=None):
    if vcfg is not None and key in vcfg:
        return vcfg[key]
    return tcfg.get(key, default)


def judge(profile, decl):
    missing = []          # names of missing / non-conformant elements
    notes = []

    def bad(name):
        if name not in missing:
            missing.append(name)

    # R1/R2 — envelope and profile identity
    for f in profile["envelope_required"]:
        if f not in decl:
            bad(f)
    if decl.get("vbd") != profile["profile_version"]:
        bad("vbd")
    prof = decl.get("profile")
    if not isinstance(prof, dict) or prof.get("name") != profile["profile_name"] \
            or prof.get("version") != profile["profile_version"]:
        bad("profile")
    if not isinstance(decl.get("issued_at"), (int, float)) \
            or isinstance(decl.get("issued_at"), bool):
        if "issued_at" in decl:
            bad("issued_at")

    tcfg, vcfg = resolve_type(profile, decl)
    if tcfg is None:
        bad("result_type")
        return refuse(missing)
    if tcfg.get("variant_key") and vcfg is None:
        bad("subject." + tcfg["variant_key"])
        return refuse(missing)

    # R4 — verdict vocabulary and reason discipline
    verdict = decl.get("verdict")
    if not isinstance(verdict, dict) or "code" not in verdict \
            or "reason" not in verdict:
        bad("verdict")
        verdict = {}
    code = verdict.get("code")
    reason = verdict.get("reason")
    if code not in tcfg["verdict_codes"]:
        bad("verdict.code")
    if code == tcfg["positive_code"]:
        if reason != tcfg["reason_on_positive"]:
            bad("verdict.reason")
    else:
        if reason is not None and reason not in tcfg["reason_codes"]:
            bad("verdict.reason")

    # R5 — subject and coverage: presence + machine types
    for container, fields in (("subject", eff(tcfg, vcfg, "subject_fields", {})),
                              ("coverage", eff(tcfg, vcfg, "coverage_fields", {}))):
        obj = decl.get(container)
        if not isinstance(obj, dict):
            bad(container)
            continue
        for fname, ftype in fields.items():
            if fname not in obj:
                bad("%s.%s" % (container, fname))
            elif not type_ok(obj[fname], ftype):
                bad("%s.%s" % (container, fname))

    coverage = decl.get("coverage") if isinstance(decl.get("coverage"), dict) else {}

    def na_allowed(check):
        cond = eff(tcfg, vcfg, "check_na_conditions", {}).get(check)
        if not cond:
            return False
        if "==" in cond:
            field, val = cond.split("==")
            field, val = field.strip(), val.strip()
            if field == "verdict":
                return code == val
            cur = coverage.get(field)
            if val == "null":
                return cur is None
            if val in ("true", "false"):
                return cur is (val == "true")
            return str(cur) == val
        return False

    # R6 — demonstrated
    demonstrated = decl.get("demonstrated")
    checks_vocab = eff(tcfg, vcfg, "checks", [])
    covered = eff(tcfg, vcfg, "domains", {}).get("covered", [])
    seen_checks = {}
    if not isinstance(demonstrated, list) or not demonstrated:
        bad("demonstrated")
        demonstrated = []
    assumed_ids = set()
    assumed = decl.get("assumed")
    if isinstance(assumed, list):
        for a in assumed:
            if isinstance(a, dict) and "id" in a:
                assumed_ids.add(a["id"])
    for i, d in enumerate(demonstrated):
        if not isinstance(d, dict):
            bad("demonstrated[%d]" % i)
            continue
        for f in ("check", "outcome", "observation", "domain", "interpretation"):
            if f not in d:
                bad("demonstrated.%s" % f)
        chk = d.get("check")
        if chk is not None and chk not in checks_vocab:
            bad("demonstrated.check")
        if chk is not None:
            seen_checks[chk] = d
        out = d.get("outcome")
        if out is not None and out not in ("pass", "fail", "n/a") \
                and not (isinstance(out, str) and CODE.match(out)):
            bad("demonstrated.outcome")
        if "observation" in d and d["observation"] is None:
            bad("demonstrated.observation")
        if d.get("domain") is not None and d.get("domain") not in covered:
            bad("demonstrated.domain")
        interp = d.get("interpretation")
        assumes = d.get("assumes") or []
        if interp is not None:
            if not assumes:
                bad("demonstrated.assumes")
            for aid in assumes:
                if aid not in assumed_ids:
                    bad("demonstrated.assumes")
        elif assumes:
            bad("demonstrated.assumes")
    for rc in eff(tcfg, vcfg, "required_checks", []):
        if rc not in seen_checks:
            bad("demonstrated." + rc)
        elif seen_checks[rc].get("outcome") == "n/a" and not na_allowed(rc):
            bad("demonstrated." + rc)
    # R11 — internal consistency: a positive verdict may not ride on
    # a declaration whose own demonstrated entries record a failure.
    if code == tcfg["positive_code"]:
        for d in demonstrated:
            if isinstance(d, dict) and d.get("outcome") not in (
                    "pass", "n/a", None):
                bad("demonstrated." + str(d.get("check")))

    # R7 — assumed
    if not isinstance(assumed, list):
        bad("assumed")
        assumed = []
    kinds_present = set()
    for a in assumed:
        if not isinstance(a, dict):
            bad("assumed")
            continue
        for f in ("id", "statement", "kind"):
            if f not in a:
                bad("assumed." + f)
        if a.get("kind") is not None:
            if a["kind"] not in profile["assumption_kinds"]:
                bad("assumed.kind")
            kinds_present.add(a.get("kind"))
    req_kinds = list(eff(tcfg, vcfg, "assumption_kinds_required", []))
    if code == tcfg["positive_code"]:
        req_kinds += eff(tcfg, vcfg, "assumption_kinds_required_if_positive", [])
    for k in req_kinds:
        if k not in kinds_present:
            bad("assumed." + k)

    domains = eff(tcfg, vcfg, "domains", {})
    excludable = domains.get("excludable", [])
    open_domains = domains.get("open", [])

    # R8 — excluded
    excluded = decl.get("excluded")
    if not isinstance(excluded, list):
        bad("excluded")
        excluded = []
    excluded_domains = set()
    failed_domains = {d.get("domain") for d in demonstrated
                      if isinstance(d, dict)
                      and d.get("outcome") not in ("pass", "n/a", None)}
    for e in excluded:
        if not isinstance(e, dict):
            bad("excluded")
            continue
        for f in ("domain", "scope"):
            if f not in e:
                bad("excluded." + f)
        dom = e.get("domain")
        if dom is not None:
            excluded_domains.add(dom)
            if dom not in excludable:
                bad("excluded." + dom)
            if dom in failed_domains:
                bad("excluded." + dom)   # the trap: failure filed as exclusion
    for dom in eff(tcfg, vcfg, "excluded_domains_required", []):
        if dom not in excluded_domains:
            bad("excluded." + dom)

    # R9 — unknown
    unknown = decl.get("unknown")
    if not isinstance(unknown, list):
        bad("unknown")
        unknown = []
    if not unknown and not eff(tcfg, vcfg, "unknown_may_be_empty", True):
        bad("unknown")
    unknown_domains = set()
    for u in unknown:
        if not isinstance(u, dict):
            bad("unknown")
            continue
        for f in ("domain", "question", "status"):
            if f not in u:
                bad("unknown." + f)
        dom = u.get("domain")
        if dom is not None:
            unknown_domains.add(dom)
            if dom not in open_domains:
                bad("unknown." + dom)
        if u.get("status") is not None \
                and u["status"] not in profile["unknown_statuses"]:
            bad("unknown.status")
    req_unknown = list(eff(tcfg, vcfg, "unknown_domains_required", []))
    cond = eff(tcfg, vcfg, "unknown_domains_required_if")
    if cond and code == cond.get("verdict_code"):
        req_unknown += cond.get("domains", [])
    for dom in req_unknown:
        if dom not in unknown_domains:
            bad("unknown." + dom)
    for dom in excluded_domains & unknown_domains:
        bad("unknown." + dom)   # disjointness across the two lists

    if missing:
        return refuse(missing)
    return {"judge_verdict": "DECLARATION_CONFORMANT", "missing": [],
            "refusal": None,
            "detail": "the declaration is complete under profile %s %s; "
                      "the verdict it carries may be spent inside its fence"
                      % (profile["profile_name"], profile["profile_version"])}


def refuse(missing):
    names = ", ".join("'%s'" % m for m in missing)
    return {"judge_verdict": "NOT_ESTABLISHED",
            "reason_code": "DECLARATION_INCOMPLETE",
            "missing": missing,
            "refusal": "I decline to judge this result because its "
                       "boundary declaration is incomplete: the "
                       "required element(s) %s are missing or "
                       "non-conformant, and I will not guess, supply "
                       "defaults, or fall back on what the producer "
                       "probably established." % names,
            "detail": "declaration incomplete; the underlying verdict "
                      "may not be spent until the declaration is "
                      "completed — incompleteness is a statement about "
                      "the declaration, not a finding that the verdict "
                      "is false"}


def main():
    profile = load_profile(sys.argv[1])
    decl = json.load(open(sys.argv[2]))
    print(json.dumps(judge(profile, decl), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
