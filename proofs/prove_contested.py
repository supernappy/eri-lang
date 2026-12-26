#!/usr/bin/env python3
"""Proof: CONTESTED fork refusal (SPEC §22.8, H-program H-3).

The hostile battery's case (f)(iv) built two validly signed
succession grants at the SAME sequence from one grantor —
the thief replays the grantor's key from a second machine
whose book never saw the first grant — merged the books,
and watched derivation silently crown one winner by record
order, naming no conflict. This proof rebuilds that exact
fork against the fix:

  - both branches derive state CONTESTED, each naming the
    other (contested_with) — no winner is crowned;
  - a claim against either branch is refused BY NAME at
    publish, and a claim sealed on a branch before the fork
    arrived derives to nothing in the merged book;
  - the contest resolves by the grantor's own living word:
    revoking all but one branch leaves the survivor
    standing, and its claim stands after silence;
  - revoking every branch leaves both revoked, not
    contested — a dead position is not a disputed one;
  - a fork BELOW a unique later grant does not touch the
    later grant's standing (the sequence rule, battery
    f-ii, keeps holding where the standing position itself
    is unforked), while both forked grants still carry the
    fork's name in their status.

Throwaway identities throughout; time travel is OLA_NOW.
Run: python3 proofs/prove_contested.py
"""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.expanduser("~/workspace/projects/ola-lang")
sys.path.insert(0, ROOT)
import eri3, eriid  # noqa: E402

T0 = 2_100_000_000
FAILS = []


def check(label, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + label +
          ((" — " + detail) if detail else ""))
    if not cond:
        FAILS.append(label)


class World:
    def __init__(self, name):
        self.dir = tempfile.mkdtemp(prefix=f"ola-fork-{name}-")
        self.led = os.path.join(self.dir, "ledger")
        self.env = dict(
            os.environ,
            OLA_LEDGER=self.led,
            OLA_COMMONS=os.path.join(self.dir, "commons"),
            OLA_FRAGMENTS=os.path.join(self.dir, "fragments"),
            OLA_NOW=str(T0))
        self.env.pop("OLA_VERIFY_CACHE", None)
        self.keys = {}
        for who in ("grantor", "heir-a", "heir-b", "heir-c"):
            self.keys[who] = self.make_key(who)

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
            ledger=None):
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
                            os.path.join(ROOT, "eri3.py"), path],
                           capture_output=True, text=True, env=env,
                           cwd=ROOT)
        if expect_fail:
            assert r.returncode != 0, (who, r.stdout, r.stderr)
            return (r.stdout + r.stderr).strip()
        assert r.returncode == 0, (who, src, r.stdout, r.stderr)
        return r.stdout.strip()

    def book(self, ledger=None):
        saved = {k: os.environ.get(k) for k in
                 ("OLA_LEDGER", "OLA_COMMONS", "OLA_FRAGMENTS",
                  "OLA_NOW")}
        os.environ["OLA_LEDGER"] = ledger or self.led
        os.environ["OLA_COMMONS"] = self.env["OLA_COMMONS"]
        os.environ["OLA_FRAGMENTS"] = self.env["OLA_FRAGMENTS"]
        os.environ["OLA_NOW"] = str(T0 + 100000)
        try:
            return eri3._succ_book()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def status(self, gid, ledger=None):
        b = self.book(ledger)
        if gid not in b:
            return None
        return eri3._succ_status_dict(gid, b[gid])


def make_fork(w):
    """The battery's (f)(iv) construction, verbatim in shape:
    grant A in the main book; a fork book whose grantor seals
    grant B at the same seq (its book never counted A); the
    two books merged by file copy, nothing edited."""
    ga = w.run("grantor", "grant identity succession\n"
               'let g = succession_grant("%s", 3600, "all")\n'
               "print g.id" % w.keys["heir-a"], now=T0)
    fork = os.path.join(w.dir, "ledger-fork")
    shutil.copytree(w.led, fork)
    os.remove(os.path.join(fork, ga + ".json"))
    gb = w.run("grantor", "grant identity succession\n"
               'let g = succession_grant("%s", 3600, "all")\n'
               "print g.id" % w.keys["heir-b"], now=T0,
               ledger=fork)
    merged = os.path.join(w.dir, "ledger-merged")
    os.makedirs(merged)
    for src in (w.led, fork):
        for n in os.listdir(src):
            shutil.copy(os.path.join(src, n),
                        os.path.join(merged, n))
    return ga, gb, merged


GS = "grant identity succession\n"

# ------------------------------------------- (c1) the fork itself
w = World("c1")
ga, gb, merged = make_fork(w)
sa = w.status(ga, merged)
sb = w.status(gb, merged)
check("c1. FLIP: branch A derives CONTESTED (was: silently "
      "crowned or silently dropped)", sa["state"] == "contested",
      sa["state"])
check("c1. FLIP: branch B derives CONTESTED",
      sb["state"] == "contested", sb["state"])
check("c1. each branch NAMES the other (contested_with)",
      sa.get("contested_with") == [gb]
      and sb.get("contested_with") == [ga],
      "%s / %s" % (sa.get("contested_with"),
                   sb.get("contested_with")))
check("c1. no claim stands on either branch",
      sa.get("claim_at") is None and sb.get("claim_at") is None)
err = w.run("heir-a", GS + 'let c = succession_claim("%s", '
            '"mine")\nprint "ok"' % ga, now=T0 + 7200,
            expect_fail=True, ledger=merged)
check("c1. a claim against branch A is refused BY NAME "
      "(CONTESTED)", "CONTESTED" in err,
      err.splitlines()[-1][:90])
err = w.run("heir-b", GS + 'let c = succession_claim("%s", '
            '"mine")\nprint "ok"' % gb, now=T0 + 7200,
            expect_fail=True, ledger=merged)
check("c1. a claim against branch B is refused BY NAME "
      "(CONTESTED)", "CONTESTED" in err)

# ----------------------- (c2) a claim sealed before the fork lands
w = World("c2")
ga = w.run("grantor", GS + 'let g = succession_grant("%s", '
           '3600, "all")\nprint g.id' % w.keys["heir-a"], now=T0)
w.run("heir-a", GS + 'let c = succession_claim("%s", '
      '"standing in")\nprint "ok"' % ga, now=T0 + 7200)
check("c2. before the fork: the claim stands",
      w.status(ga)["state"] == "claimed")
fork = os.path.join(w.dir, "ledger-fork")
shutil.copytree(w.led, fork)
# remove the grant AND the claim from the fork book: that
# machine never saw either
for n in list(os.listdir(fork)):
    rec = json.load(open(os.path.join(fork, n)))
    if rec.get("kind") in ("succession_grant",
                           "succession_claim"):
        os.remove(os.path.join(fork, n))
gb = w.run("grantor", GS + 'let g = succession_grant("%s", '
           '3600, "all")\nprint g.id' % w.keys["heir-b"],
           now=T0, ledger=fork)
merged = os.path.join(w.dir, "ledger-merged")
os.makedirs(merged)
for src in (w.led, fork):
    for n in os.listdir(src):
        shutil.copy(os.path.join(src, n),
                    os.path.join(merged, n))
sa = w.status(ga, merged)
check("c2. after the fork merges in, the previously standing "
      "claim derives to NOTHING — standing is judged on the "
      "whole book a judge holds, and a contested position "
      "carries no claim", sa["state"] == "contested"
      and sa.get("claim_at") is None, sa["state"])

# ----------------------- (c3) resolution by the grantor's word
w = World("c3")
ga, gb, merged = make_fork(w)
w.run("grantor", GS + 'let v = succession_revoke("%s")\n'
      'print "ok"' % gb, now=T0 + 10, ledger=merged)
sa = w.status(ga, merged)
sb = w.status(gb, merged)
check("c3. revoking one branch resolves the contest: the "
      "survivor stands granted", sa["state"] == "granted",
      sa["state"])
check("c3. the revoked branch reads revoked, not contested",
      sb["state"] == "revoked", sb["state"])
out = w.run("heir-a", GS + 'let c = succession_claim("%s", '
            '"standing in")\nprint c.state' % ga,
            now=T0 + 7200, ledger=merged)
check("c3. and the survivor's claim STANDS after silence",
      out.splitlines()[-1] == "claimed", out.splitlines()[-1])

# ----------------------- (c4) every branch revoked: dead, not disputed
w = World("c4")
ga, gb, merged = make_fork(w)
w.run("grantor", GS + 'let v = succession_revoke("%s")\n'
      'print "ok"' % ga, now=T0 + 10, ledger=merged)
w.run("grantor", GS + 'let v = succession_revoke("%s")\n'
      'print "ok"' % gb, now=T0 + 20, ledger=merged)
sa = w.status(ga, merged)
sb = w.status(gb, merged)
check("c4. with every branch revoked the position is dead, "
      "not contested (both read revoked)",
      sa["state"] == "revoked" and sb["state"] == "revoked",
      "%s / %s" % (sa["state"], sb["state"]))

# ----------------------- (c5) a fork below a unique later grant
w = World("c5")
ga, gb, merged = make_fork(w)
gc = w.run("grantor", GS + 'let g = succession_grant("%s", '
           '3600, "latest")\nprint g.id' % w.keys["heir-c"],
           now=T0 + 30, ledger=merged)
sc = w.status(gc, merged)
sa = w.status(ga, merged)
check("c5. a unique LATER grant stands over a forked "
      "position (the sequence rule holds where the standing "
      "position is unforked — battery f-ii)",
      sc["state"] == "granted", sc["state"])
check("c5. the forked pair are superseded — and still carry "
      "the fork's name in their status",
      sa["state"] == "superseded"
      and sa.get("contested_with") == [gb], sa["state"])
out = w.run("heir-c", GS + 'let c = succession_claim("%s", '
            '"standing in")\nprint c.state' % gc,
            now=T0 + 7200, ledger=merged)
check("c5. the later grant's claim stands",
      out.splitlines()[-1] == "claimed", out.splitlines()[-1])

print()
if FAILS:
    print("CONTESTED PROOF FAILURES:", FAILS)
    sys.exit(1)
print("CONTESTED: all proofs hold")
