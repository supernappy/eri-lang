#!/usr/bin/env python3
"""Proof: identity revocation (SPEC §23, H-program item H-2).

The hostile battery's case (a) measured an absence: a stolen
key spent freely and Eri had no verb to strike an identity.
This proof runs the battery's own scenario against the fix:

  - the victim's pre-revocation history STANDS (the thief's
    first spend is history and is not rewritten);
  - after the victim seals identity_revoke, the thief's new
    acts are voiceless in every judge HOLDING the record —
    across all three ledger families (money, deals,
    succession);
  - a judge whose book lacks the record still derives the
    thief's acts as valid — the protection is
    distribution-bound, and the proof says so by measuring it;
  - publish-time, a book holding the revocation refuses the
    revoked identity's new acts BY NAME, and refuses a second
    revocation BY NAME;
  - a tampered revocation record evaporates and the boundary
    goes with it — the boundary hangs on verification, not on
    a file's presence;
  - succession still works across a revocation: the grant
    sealed before it stands, and the heir's claim stands on
    it — revocation ends the voice, §22 carries the standing.

Throwaway identities throughout; time travel is OLA_NOW.
Run: python3 proofs/prove_revocation.py
"""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.expanduser("~/workspace/projects/ola-lang")
sys.path.insert(0, ROOT)
import eri3, eriid  # noqa: E402

T0 = 2_100_000_000
FP = lambda hexkey: eriid.fingerprint(bytes.fromhex(hexkey))
FAILS = []


def check(label, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + label +
          ((" — " + detail) if detail else ""))
    if not cond:
        FAILS.append(label)


class World:
    def __init__(self, name):
        self.dir = tempfile.mkdtemp(prefix=f"ola-revoke-{name}-")
        self.led = os.path.join(self.dir, "ledger")
        self.env = dict(
            os.environ,
            OLA_LEDGER=self.led,
            OLA_COMMONS=os.path.join(self.dir, "commons"),
            OLA_FRAGMENTS=os.path.join(self.dir, "fragments"),
            OLA_NOW=str(T0))
        self.env.pop("OLA_VERIFY_CACHE", None)
        self.keys = {}
        for who in ("victim", "buyer", "attacker", "heir",
                    "attacker-heir"):
            self.keys[who] = self.make_key(who)
        # the theft: a byte-copy of the victim's identity file
        theft = os.path.join(self.dir, "theft")
        os.makedirs(theft)
        shutil.copy(os.path.join(self.dir, "victim",
                                 "identity.json"),
                    os.path.join(theft, "identity.json"))
        with open(os.path.join(theft, "identity.json")) as f:
            self.keys["theft"] = json.load(f)["public"]

    def make_key(self, who):
        path = os.path.join(self.dir, f"{who}-key.ola")
        with open(path, "w") as f:
            f.write("print my_key()\n")
        env = dict(self.env, OLA_IDENTITY=os.path.join(
            self.dir, who, "identity.json"))
        r = subprocess.run([sys.executable,
                            os.path.join(ROOT, "eri3.py"), path],
                           capture_output=True, text=True, env=env,
                           cwd=ROOT)
        assert r.returncode == 0, (who, r.stdout, r.stderr)
        with open(os.path.join(self.dir, who,
                               "identity.json")) as f:
            return json.load(f)["public"]

    def run(self, who, src, now=None, expect_fail=False,
            ledger=None, engine="eri3.py"):
        path = os.path.join(self.dir,
                            f"{who}-{abs(hash(src)) % 999999}.ola")
        with open(path, "w") as f:
            f.write(src)
        env = dict(self.env, OLA_IDENTITY=os.path.join(
            self.dir, who, "identity.json"))
        if ledger is not None:
            env["OLA_LEDGER"] = ledger
        if now is not None:
            env["OLA_NOW"] = str(now)
        r = subprocess.run([sys.executable,
                            os.path.join(ROOT, engine), path],
                           capture_output=True, text=True, env=env,
                           cwd=ROOT)
        if expect_fail:
            assert r.returncode != 0, (who, r.stdout, r.stderr)
            return (r.stdout + r.stderr).strip()
        assert r.returncode == 0, (who, src, r.stdout, r.stderr)
        return r.stdout.strip()

    def derive(self, ledger=None):
        """Point the in-process judge at a ledger directory."""
        saved = {k: os.environ.get(k) for k in
                 ("OLA_LEDGER", "OLA_COMMONS", "OLA_FRAGMENTS",
                  "OLA_NOW")}
        os.environ["OLA_LEDGER"] = ledger or self.led
        os.environ["OLA_COMMONS"] = self.env["OLA_COMMONS"]
        os.environ["OLA_FRAGMENTS"] = self.env["OLA_FRAGMENTS"]
        os.environ["OLA_NOW"] = str(T0 + 100000)
        return saved

    def restore(self, saved):
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def balance(self, who, ledger=None):
        saved = self.derive(ledger)
        try:
            return eri3._balance_of(self.keys[who])
        finally:
            self.restore(saved)

    def copy_ledger(self, tag, drop_kinds=()):
        dst = os.path.join(self.dir, "ledger-" + tag)
        os.makedirs(dst)
        for n in os.listdir(self.led):
            rec = json.load(open(os.path.join(self.led, n)))
            if rec.get("kind") in drop_kinds:
                continue
            shutil.copy(os.path.join(self.led, n),
                        os.path.join(dst, n))
        return dst

    def copy_record(self, src_ledger, kind, dst_ledger,
                    from_who=None, match=None):
        """Move the record of a kind (optionally by a given
        author, optionally matching field values) from one
        book into another — the sync."""
        cands = []
        for n in sorted(os.listdir(src_ledger)):
            rec = json.load(open(os.path.join(src_ledger, n)))
            if rec.get("kind") != kind:
                continue
            if from_who and rec.get("from") != self.keys[from_who]:
                continue
            if match and any(rec.get(k) != v
                             for k, v in match.items()):
                continue
            cands.append(n)
        assert len(cands) == 1, (kind, from_who, match, cands)
        n = cands[0]
        shutil.copy(os.path.join(src_ledger, n),
                    os.path.join(dst_ledger, n))
        return n


GM = "grant money identity\n"
GI = "grant issue identity money\n"

# ------------------------------------------------ (r1) the verb
w = World("r1")
out = w.run("victim", "grant identity\n"
            "let r = identity_revoked(\"%s\")\n"
            "print r.revoked" % w.keys["buyer"])
check("r1. identity_revoked() reads an unrevoked key as "
      "revoked=false", out.splitlines()[-1] == "false")
p = os.path.join(w.dir, "chk.ola")
with open(p, "w") as f:
    f.write("grant identity\nlet r = identity_revoke(\"test\")\n"
            "print r.revoked\n")
r = subprocess.run([sys.executable, os.path.join(ROOT, "eri4.py"),
                    "check", p], capture_output=True, text=True,
                   env=w.env, cwd=ROOT)
check("r1. the checker accepts identity_revoke under the "
      "identity grant", r.returncode == 0,
      (r.stdout + r.stderr).strip().splitlines()[-1]
      if (r.stdout + r.stderr).strip() else "")
with open(p, "w") as f:
    f.write("let r = identity_revoke(\"test\")\nprint r\n")
r = subprocess.run([sys.executable, os.path.join(ROOT, "eri4.py"),
                    "check", p], capture_output=True, text=True,
                   env=w.env, cwd=ROOT)
check("r1. the checker refuses identity_revoke with NO grant "
      "(it is an identity power)", r.returncode != 0)

# --------------------------------------- (r2) the battery scenario
w = World("r2")
w.run("buyer", GI + 'let i = issue(100, "%s")\nprint i.id'
      % w.keys["victim"])
# the thief's first spend — sealed before any revocation
w.run("theft", GM + 'let t = transfer("%s", 60, "stolen-key '
      'spend")\nprint t.id' % w.keys["attacker"])
check("r2. before revocation the thief's spend stands "
      "(attacker 60, victim 40)",
      w.balance("attacker") == 60 and w.balance("victim") == 40)
# a judge's book WITHOUT the coming revocation (the stale judge)
stale = w.copy_ledger("stale")
# the victim seals the revocation
out = w.run("victim", "grant identity\n"
            "let r = identity_revoke(\"key stolen\")\n"
            "print r.tseq")
check("r2. identity_revoke seals and reports its transfer "
      "position (1: the victim's own family holds only the "
      "theft spend — the funding issue was the buyer's act, "
      "in the buyer's sequence)",
      out.splitlines()[-1] == "1", out.splitlines()[-1])
# the thief's book: the same ledger minus the revocation —
# the thief never received it (or deleted its copy; the
# record's absence from a book is all 'not holding it' means)
thiefbook = w.copy_ledger("thief", drop_kinds=(
    "identity_revocation",))
w.run("theft", GM + 'let t = transfer("%s", 10, "second spend")'
      "\nprint t.id" % w.keys["buyer"], ledger=thiefbook)
w.copy_record(thiefbook, "transfer", w.led, from_who="victim",
              match={"memo": "second spend"})
w.copy_record(thiefbook, "transfer", stale, from_who="victim",
              match={"memo": "second spend"})
check("r2. FLIP: in a judge HOLDING the revocation, the "
      "thief's post-revocation spend is voiceless (buyer 0)",
      w.balance("buyer") == 0)
check("r2. the pre-revocation spend still stands in that "
      "judge — history is not rewritten (attacker 60, "
      "victim 40)",
      w.balance("attacker") == 60 and w.balance("victim") == 40)
check("r2. CONDITION, measured: a judge whose book lacks the "
      "record still counts the spend (buyer 10) — protection "
      "is distribution-bound",
      w.balance("buyer", stale) == 10)
out = w.run("buyer", "grant identity\n"
            "let r = identity_revoked(\"%s\")\n"
            "print r.revoked" % w.keys["victim"])
check("r2. identity_revoked() reports the standing revocation",
      out.splitlines()[-1] == "true")
# publish-time faces
err = w.run("victim", GM + 'let t = transfer("%s", 5, "holder '
            'tries")\nprint t.id' % w.keys["buyer"],
            expect_fail=True)
check("r2. publish-time: the revoked identity's own new act "
      "is refused BY NAME in a book holding the record",
      "IDENTITY REVOKED" in err, err.splitlines()[-1][:90])
err = w.run("victim", "grant identity\n"
            "let r = identity_revoke(\"again\")\nprint r",
            expect_fail=True)
check("r2. a second revocation is refused BY NAME (an "
      "identity is revoked once)",
      "already stands revoked" in err,
      err.splitlines()[-1][:90])
err = w.run("theft", GM + 'let t = transfer("%s", 5, "thief '
            'tries")\nprint t.id' % w.keys["buyer"],
            expect_fail=True)
check("r2. the thief, publishing into a book that holds the "
      "revocation, meets the same refusal — the record "
      "protects against the key, whoever holds it",
      "IDENTITY REVOKED" in err)

# --------------------------------------- (r3) the deal family
w = World("r3")
w.run("victim", GI + 'let i = issue(100)\nprint i.id')
deal = w.run("victim", GM + 'let d = deal_offer("%s", 30, '
             '"work", "", now() + 86400, "mutual")\nprint d.id'
             % w.keys["buyer"], now=T0)
w.run("buyer", GM + 'let a = deal_accept("%s")\nprint "ok"'
      % deal, now=T0 + 10)
w.run("buyer", GM + 'let v = deal_deliver("%s", "done")\n'
      'print "ok"' % deal, now=T0 + 20)
w.run("victim", "grant identity\n"
      "let r = identity_revoke(\"compromised\")\nprint r.id",
      now=T0 + 30)
err = w.run("victim", GM + 'let r = deal_release("%s")\n'
            'print "ok"' % deal, now=T0 + 40, expect_fail=True)
check("r3. publish-time: the revoked offerer's release is "
      "refused BY NAME", "IDENTITY REVOKED" in err)
thiefbook = w.copy_ledger("thief3", drop_kinds=(
    "identity_revocation",))
w.run("theft", GM + 'let r = deal_release("%s")\nprint "ok"'
      % deal, now=T0 + 50, ledger=thiefbook)
w.copy_record(thiefbook, "deal_release", w.led,
              from_who="victim")
saved = w.derive()
try:
    book = eri3._deal_book()
    state = book[deal]["state"] if deal in book else "absent"
finally:
    w.restore(saved)
check("r3. FLIP: a release sealed after the revocation (in a "
      "book that lacked it) derives to nothing in a judge "
      "holding the record — the deal stands delivered, escrow "
      "held", state == "delivered", state)
deal2 = w.run("theft", GM + 'let d = deal_offer("%s", 10, '
              '"thief offer")\nprint d.id' % w.keys["buyer"],
              now=T0 + 60, ledger=thiefbook)
w.copy_record(thiefbook, "deal_offer", w.led, from_who="victim",
              match={"terms": "thief offer"})
saved = w.derive()
try:
    book = eri3._deal_book()
finally:
    w.restore(saved)
check("r3. FLIP: an offer sealed after the revocation is "
      "absent from a holding judge's book",
      deal2 not in book)

# --------------------------------------- (r4) the succession family
w = World("r4")
gid = w.run("victim", "grant identity succession\n"
            'let g = succession_grant("%s", 3600, "all")\n'
            "print g.id" % w.keys["heir"], now=T0)
w.run("victim", "grant identity\n"
      "let r = identity_revoke(\"lost then stolen\")\n"
      "print r.id", now=T0 + 10)
thiefbook = w.copy_ledger("thief4", drop_kinds=(
    "identity_revocation",))
g_evil = w.run("theft", "grant identity succession\n"
               'let g = succession_grant("%s", 3600, "all")\n'
               "print g.id" % w.keys["attacker-heir"],
               now=T0 + 20, ledger=thiefbook)
w.copy_record(thiefbook, "succession_grant", w.led,
              from_who="victim",
              match={"successor": w.keys["attacker-heir"]})
saved = w.derive()
try:
    sbook = eri3._succ_book()
finally:
    w.restore(saved)
check("r4. FLIP: the thief's post-revocation grant is absent "
      "from a holding judge's succession book",
      g_evil not in sbook)
check("r4. the pre-revocation grant stands in that book",
      gid in sbook and sbook[gid]["state"] == "granted")
out = w.run("heir", "grant identity succession\n"
            'let c = succession_claim("%s", "standing in")\n'
            "print c.state" % gid, now=T0 + 7200)
check("r4. and the heir's claim STANDS on it after silence — "
      "revocation ends the voice; succession carries the "
      "standing (the recovery path survives)",
      out.splitlines()[-1] == "claimed",
      out.splitlines()[-1])

# --------------------------------------- (r5) tamper evaporates it
w = World("r5")
w.run("buyer", GI + 'let i = issue(50, "%s")\nprint i.id'
      % w.keys["victim"])
w.run("victim", "grant identity\n"
      "let r = identity_revoke(\"original reason\")\n"
      "print r.id")
thiefbook = w.copy_ledger("thief5", drop_kinds=(
    "identity_revocation",))
w.run("theft", GM + 'let t = transfer("%s", 10, "spend")\n'
      "print t.id" % w.keys["buyer"], ledger=thiefbook)
w.copy_record(thiefbook, "transfer", w.led, from_who="victim")
check("r5. with the genuine record, the spend is voiceless "
      "(buyer 0)", w.balance("buyer") == 0)
tampered = w.copy_ledger("tampered")
for n in os.listdir(tampered):
    rec = json.load(open(os.path.join(tampered, n)))
    if rec.get("kind") == "identity_revocation":
        rec["reason"] = "rewritten by the thief"
        with open(os.path.join(tampered, n), "w") as f:
            json.dump(rec, f)
check("r5. a TAMPERED revocation evaporates — and the "
      "boundary goes with it (buyer 10 in that judge): the "
      "protection hangs on the verified record, never on a "
      "file's mere presence",
      w.balance("buyer", tampered) == 10)

# --------------------------------------- (r6) the other engines' word
w = World("r6")
SRC = ("grant identity\n"
       "let r = identity_revoke(\"gone\")\nprint r.revoked\n")
# JS: compile with eric, run with node — the stub refuses
path = os.path.join(w.dir, "js.ola")
with open(path, "w") as f:
    f.write(SRC)
js = path + ".js"
rc = subprocess.run([sys.executable, os.path.join(ROOT, "eric.py"),
                     path, "-o", js], capture_output=True,
                    text=True, env=w.env, cwd=ROOT)
assert rc.returncode == 0, (rc.stdout, rc.stderr)
r = subprocess.run(["node", js], capture_output=True, text=True,
                   env=w.env, cwd=ROOT)
err = (r.stdout + r.stderr)
check("r6. JS refuses identity_revoke BY NAME at run "
      "(REVOCATION REFUSED)", "REVOCATION REFUSED" in err
      and "identity_revoke" in err, err.strip().splitlines()[-1][:90]
      if err.strip() else "")
for engine, outfile in (("erin.py", "r6.bin"),
                        ("eriw.py", "r6.wasm")):
    r = subprocess.run([sys.executable, os.path.join(ROOT, engine),
                        path, "-o", os.path.join(w.dir, outfile)],
                       capture_output=True, text=True, env=w.env,
                       cwd=ROOT)
    err = (r.stdout + r.stderr)
    check(f"r6. {engine} refuses identity_revoke BY NAME at "
          "compile", r.returncode != 0
          and "identity_revoke" in err
          and "refused by name" in err,
          err.strip().splitlines()[-1][:90] if err.strip() else "")
with open(os.path.join(w.dir, "vm.ola"), "w") as f:
    f.write(SRC)
env = dict(w.env, OLA_IDENTITY=os.path.join(
    w.dir, "victim", "identity.json"))
r = subprocess.run([sys.executable, os.path.join(ROOT, "eri3.py"),
                    "run", "--vm", os.path.join(w.dir, "vm.ola")],
                   capture_output=True, text=True, env=env, cwd=ROOT)
check("r6. the VM refuses identity_revoke BY NAME (outside "
      "its world set)", "VM REFUSED" in r.stderr
      and "identity_revoke" in r.stderr,
      r.stderr.strip().splitlines()[-1][:90] if r.stderr.strip()
      else "")

print()
if FAILS:
    print("REVOCATION PROOF FAILURES:", FAILS)
    sys.exit(1)
print("REVOCATION: all proofs hold")
