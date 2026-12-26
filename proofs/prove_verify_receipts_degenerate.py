#!/usr/bin/env python3
"""Proof: the standalone verifier refuses degenerate Ed25519
sidecars BY NAME — the repair for Finding 3 of the VBD
implementation report (2026-12-25), owner-approved 2026-12-25.

Finding 3: standard/verify_receipts.py accepted an all-zero
pubkey/signature sidecar as VALID under the legacy profile (a
small-order-point property of its from-RFC-8032 verification
code, which performed no small-order rejection). Probing the
same property before the repair showed the accepted family is
the whole small-order family: for many combinations of
small-order public key A and small-order R component with
S = 0, the verification equation holds for a message nobody
signed, under the v1 profile, the legacy profile, or both.

The repair names each demonstrated case, in the verifier's
existing verdict vocabulary (verdict BROKEN, a snake_case
error string, exit 1):

  (a) pubkey and signature both all zero
      -> error "signature_degenerate_all_zero";
  (b) a small-order public key (the identity point; the
      y = q-1 point; an order-4 point; each with R = the same
      point's encoding and S = 0 — all VALID before the repair)
      -> error "signature_degenerate_small_order_pubkey";
  (c) mixed small-order A / R pairs with S = 0 (VALID before
      the repair) -> a "signature_degenerate_*" error;
  (d) a genuine public key with an all-zero signature: its R
      component is the small-order point the all-zero encoding
      decodes to -> error "signature_degenerate_small_order_r".
      (This case was already refused before the repair, as
      "signature_invalid"; it is now refused by name.)

Positive controls, unchanged by the repair:

  (e) the shipped genuine sidecar still verifies VALID,
      exit 0;
  (f) an unsigned chain still verifies VALID, exit 0;
  (g) a corrupted genuine signature is still refused as
      BROKEN / "signature_invalid" — the degenerate names do
      not swallow the ordinary invalid case.

Run: python3 proofs/prove_verify_receipts_degenerate.py
"""
import json, os, subprocess, sys, tempfile

ROOT = os.path.expanduser("~/workspace/projects/ola-lang")
VERIFY = os.path.join(ROOT, "standard", "verify_receipts.py")
CHAIN = os.path.join(ROOT, "examples", "shapes.ola.receipts.json")
GENUINE_SIG = os.path.join(
    ROOT, "examples", "shapes.ola.receipts.sig.json")
UNSIGNED = os.path.join(
    ROOT, "examples", "checkout-ok.ola.receipts.json")

passed = []


def ok(name, what):
    passed.append(name)
    print(f"  ok {name}: {what}")


def judge(chain, sig_path=None):
    args = [sys.executable, VERIFY, chain]
    if sig_path:
        args += ["--sig", sig_path]
    r = subprocess.run(args, capture_output=True, text=True)
    return r.returncode, json.loads(r.stdout)


def main():
    chain = json.load(open(CHAIN))
    head = chain[-1]["hash"]
    genuine = json.load(open(GENUINE_SIG))
    assert genuine["head"] == head

    tmp = tempfile.mkdtemp(prefix="degenerate-sidecars-")

    def sidecar(name, pubkey_hex, signature_hex):
        p = os.path.join(tmp, name + ".sig.json")
        with open(p, "w") as f:
            json.dump({"pubkey": pubkey_hex, "head": head,
                       "signature": signature_hex}, f)
        return p

    # (a) all-zero pubkey + signature (Finding 3's case)
    rc, v = judge(CHAIN, sidecar("zero", "00" * 32, "00" * 64))
    assert rc == 1 and v["verdict"] == "BROKEN" \
        and v["error"] == "signature_degenerate_all_zero", v
    ok("a-all-zero", "all-zero sidecar refuses as "
                     "signature_degenerate_all_zero")

    # (b) small-order public keys, R = same point, S = 0
    q = 2**255 - 19
    small_order_pks = {
        "identity": "01" + "00" * 31,
        "y=q-1": (q - 1).to_bytes(32, "little").hex(),
        "order-4": "ec" + "ff" * 30 + "7f",
    }
    for label, pk_hex in small_order_pks.items():
        rc, v = judge(CHAIN, sidecar("so-" + label, pk_hex,
                                     pk_hex + "00" * 32))
        assert rc == 1 and v["verdict"] == "BROKEN" and v["error"] \
            == "signature_degenerate_small_order_pubkey", (label, v)
        ok("b-small-order-pubkey-" + label,
           "small-order pubkey refuses as "
           "signature_degenerate_small_order_pubkey")

    # (c) mixed small-order A / R pairs, S = 0
    mixed = [("01" + "00" * 31, "ec" + "ff" * 30 + "7f"),
             ("ec" + "ff" * 30 + "7f", "01" + "00" * 31),
             ((q - 1).to_bytes(32, "little").hex(), "01" + "00" * 31)]
    for i, (a_hex, r_hex) in enumerate(mixed):
        rc, v = judge(CHAIN, sidecar(f"mixed-{i}", a_hex,
                                     r_hex + "00" * 32))
        assert rc == 1 and v["verdict"] == "BROKEN" \
            and v["error"].startswith("signature_degenerate_"), v
        ok(f"c-mixed-torsion-{i}",
           f"mixed small-order pair refuses as {v['error']}")

    # (d) genuine pubkey, all-zero signature -> small-order R
    rc, v = judge(CHAIN, sidecar("zero-sig", genuine["pubkey"],
                                 "00" * 64))
    assert rc == 1 and v["verdict"] == "BROKEN" \
        and v["error"] == "signature_degenerate_small_order_r", v
    ok("d-small-order-r", "all-zero signature under a genuine key "
                          "refuses as signature_degenerate_"
                          "small_order_r")

    # (e) genuine sidecar still VALID
    rc, v = judge(CHAIN, GENUINE_SIG)
    assert rc == 0 and v["verdict"] == "VALID" and v["signed_by"], v
    ok("e-genuine-valid", "the shipped genuine sidecar still "
                          "verifies VALID, exit 0")

    # (f) unsigned chain still VALID
    rc, v = judge(UNSIGNED)
    assert rc == 0 and v["verdict"] == "VALID" \
        and v["signed_by"] is None, v
    ok("f-unsigned-valid", "an unsigned chain still verifies "
                           "VALID, exit 0")

    # (g) corrupted genuine signature still signature_invalid
    bad = dict(genuine)
    s = bad["signature"]
    bad["signature"] = ("a" if s[0] != "a" else "b") + s[1:]
    p = os.path.join(tmp, "corrupt.sig.json")
    with open(p, "w") as f:
        json.dump(bad, f)
    rc, v = judge(CHAIN, p)
    assert rc == 1 and v["verdict"] == "BROKEN" \
        and v["error"] == "signature_invalid", v
    ok("g-corrupt-unchanged", "a corrupted genuine signature is "
                              "still signature_invalid")

    print(f"\nprove_verify_receipts_degenerate: all sections "
          f"passed ({len(passed)} groups)")


if __name__ == "__main__":
    main()
