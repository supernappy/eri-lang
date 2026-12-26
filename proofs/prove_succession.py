#!/usr/bin/env python3
"""Proof: attested succession (SPEC §22, Road v2 step 3).

Key loss is forever; this is the Road's answer — recovery as
derivation from prior testimony, never a reset button. A
grantor seals a succession grant while alive (successor,
silence, scope); the successor's claim against that grant
stands exactly when the grantor's stamped silence has run —
stamped activity being deal acts, clocked and ruled offers,
and the succession family's own records (transfers carry no
stamp and prove nothing about who holds a key). Revocation
and supersession are the grantor's living words; a returned
grantor's new activity un-stands a claim without erasing
it; and the family is bookkeeping only — no key, coin or
deal moves because a claim stands.

Throwaway identities throughout; time travel is OLA_NOW.
Run: python3 proofs/prove_succession.py
"""
import json, os, subprocess, sys, tempfile

ROOT = os.path.expanduser("~/workspace/projects/ola-lang")
sys.path.insert(0, ROOT)
import eri3, eriid  # noqa: E402

T0 = 2_100_000_000
FP = lambda hexkey: eriid.fingerprint(bytes.fromhex(hexkey))


class World:
    def __init__(self, name):
        self.dir = tempfile.mkdtemp(prefix=f"ola-succ-{name}-")
        self.env = dict(
            os.environ,
            OLA_LEDGER=os.path.join(self.dir, "ledger"),
            OLA_COMMONS=os.path.join(self.dir, "commons"),
            OLA_FRAGMENTS=os.path.join(self.dir, "fragments"))
        self.keys = {}
        for who in ("grantor", "heir", "second", "stranger"):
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
            engine="eri3.py", outfile=None):
        path = os.path.join(self.dir,
                            f"{who}-{abs(hash(src)) % 999999}.ola")
        with open(path, "w") as f:
            f.write(src)
        env = dict(self.env, OLA_IDENTITY=os.path.join(
            self.dir, who, "identity.json"))
        if now is not None:
            env["OLA_NOW"] = str(now)
        if engine == "js":
            js = path + ".js"
            rc = subprocess.run([sys.executable,
                                 os.path.join(ROOT, "eric.py"),
                                 path, "-o", js],
                                capture_output=True, text=True,
                                env=env, cwd=ROOT)
            assert rc.returncode == 0, (who, rc.stdout, rc.stderr)
            r = subprocess.run(["node", js], capture_output=True,
                               text=True, env=env, cwd=ROOT)
        elif outfile is not None:
            r = subprocess.run([sys.executable,
                                os.path.join(ROOT, engine), path,
                                "-o", outfile],
                               capture_output=True, text=True,
                               env=env, cwd=ROOT)
        else:
            r = subprocess.run([sys.executable,
                                os.path.join(ROOT, engine), path],
                               capture_output=True, text=True,
                               env=env, cwd=ROOT)
        if expect_fail:
            assert r.returncode != 0, (who, r.stdout, r.stderr)
            return (r.stdout + r.stderr).strip()
        assert r.returncode == 0, (who, r.stdout, r.stderr)
        return r.stdout.strip()

    def book(self):
        """The succession book, derived in-process from this
        world's ledger."""
        saved = {k: os.environ.get(k) for k in
                 ("OLA_LEDGER", "OLA_COMMONS", "OLA_FRAGMENTS")}
        os.environ.update({k: self.env[k] for k in saved})
        try:
            return eri3._succ_book()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def status(self, grant_id):
        book = self.book()
        return eri3._succ_status_dict(grant_id, book[grant_id])

    def grant(self, silence, scope, now, who="grantor",
              successor="heir"):
        out = self.run(who, "grant identity\n"
                            f'let g = succession_grant('
                            f'"{self.keys[successor]}", {silence}, '
                            f'"{scope}")\nprint g.id\n',
                       now=now)
        return out.splitlines()[-1]

    def claim(self, grant_id, now, who="heir", expect_fail=False):
        return self.run(who, "grant identity\n"
                             f'let c = succession_claim('
                             f'"{grant_id}")\nprint c.state\n',
                        now=now, expect_fail=expect_fail)


# ------------------------------ (s1) grant, silence, claim
w = World("s1")
gid = w.grant(1000, "the watcher duties", T0)
st = w.status(gid)
assert st["state"] == "granted" and st["silence"] == 1000, st
assert st["scope"] == "the watcher duties", st
assert st["successor"] == FP(w.keys["heir"]), st
err = w.claim(gid, T0 + 500, expect_fail=True)
assert "has not run" in err and str(T0 + 1000) in err, err
out = w.claim(gid, T0 + 1000)
assert out.splitlines()[-1] == "claimed"
st = w.status(gid)
assert st["state"] == "claimed" and st["claim_at"] == T0 + 1000, st
assert "grantor_active_since" not in st, st
err = w.claim(gid, T0 + 2000, expect_fail=True)
assert "already carries a standing claim" in err, err
print("s1. the grant sealed at T0 with a 1000-second silence; "
      "a claim at +500 was refused naming the exact instant "
      "the silence completes, the claim at +1000 stood, and "
      "a second claim was refused — recovery judged against "
      "the pre-sealed grant, not anyone's say-so")

# ------------------------------ (s2) who may claim
w = World("s2")
err = w.claim("0" * 24, T0 + 10, expect_fail=True)
assert "no standing grant with id" in err, err
gid = w.grant(100, "duties", T0)
err = w.claim(gid, T0 + 200, who="stranger", expect_fail=True)
assert "as successor" in err and "stranger" in err, err
err = w.claim(gid, T0 + 200, who="second", expect_fail=True)
assert "as successor" in err, err
assert w.status(gid)["state"] == "granted"
print("s2. a claim against no grant is refused, and under a "
      "grant neither a stranger nor an unnamed second heir "
      "can claim — the grant names exactly one successor")

# ------------------------------ (s3) the living word: revoke
w = World("s3")
gid = w.grant(100, "duties", T0)
w.run("grantor", "grant identity\n"
                 f'let r = succession_revoke("{gid}")\n',
      now=T0 + 10)
assert w.status(gid)["state"] == "revoked"
err = w.claim(gid, T0 + 5000, expect_fail=True)
assert "was revoked" in err, err
print("s3. a grant revoked while the grantor lives derives "
      "nothing: the later claim was refused as revoked, and "
      "the status carries the revocation openly")

# ------------------------------ (s4) supersession
w = World("s4")
g1 = w.grant(5000, "first word", T0)
g2 = w.grant(10, "second word", T0 + 10, successor="second")
assert w.status(g1)["state"] == "superseded"
assert w.status(g2)["state"] == "granted"
assert w.status(g2)["scope"] == "second word"
err = w.claim(g1, T0 + 6000, who="heir", expect_fail=True)
assert "superseded" in err, err
out = w.claim(g2, T0 + 20, who="second")
assert out.splitlines()[-1] == "claimed"
print("s4. the second grant superseded the first: a claim "
      "on the old grant was refused as superseded even after "
      "its silence, and the second heir's claim stood on the "
      "new grant's own silence, counted from its stamp")

# ------------------------------ (s5) the tamper test
w = World("s5")
gid = w.grant(100, "the watcher duties", T0)
ledger = w.env["OLA_LEDGER"]
for name in os.listdir(ledger):
    path = os.path.join(ledger, name)
    with open(path) as f:
        rec = json.load(f)
    if rec["kind"] == "succession_grant":
        rec["scope"] = "everything, rewritten later"
        with open(path, "w") as f:
            json.dump(rec, f, indent=1)
assert gid not in w.book()
err = w.claim(gid, T0 + 5000, expect_fail=True)
assert "no standing grant with id" in err, err
print("s5. a grant with its scope rewritten after the fact "
      "evaporated — no standing grant, no claim: the grant "
      "testifies exactly as it was sealed, or not at all")

# ------------------------------ (s6) the grantor returns
w = World("s6")
w.run("grantor", "grant money identity issue\n"
                 "let m = issue(500)\n", now=T0)
gid = w.grant(100, "duties", T0)
out = w.claim(gid, T0 + 150)
assert out.splitlines()[-1] == "claimed"
st = w.status(gid)
assert st["state"] == "claimed" and \
    "grantor_active_since" not in st, st
out = w.run("grantor", "grant money identity\n"
                       f'let d = deal_offer("{w.keys["heir"]}", '
                       f'50, "a job", "", {T0 + 100000})\n'
                       "print d.id\n", now=T0 + 200)
st = w.status(gid)
assert st["state"] == "claimed", st
assert st["grantor_active_since"] == T0 + 200, st
bal = w.run("grantor", "print balance()\n", now=T0 + 200)
assert bal.splitlines()[-1] == "450", bal
print("s6. the claim stood at +150; the grantor's own deal "
      "offer at +200 did not erase it — the status still "
      "reads claimed, now with grantor_active_since at the "
      "offer's stamp for every reader to weigh — and the "
      "offer escrowed normally (450 of 500 left): a standing "
      "claim never touches the money")

# ------------------------------ (s7) isolation of the books
w = World("s7")
w.run("grantor", "grant money identity issue\n"
                 "let m = issue(400)\n", now=T0)
gid = w.grant(50, "duties", T0)
out = w.run("grantor", "grant money identity\n"
                       f'let d = deal_offer("{w.keys["heir"]}", '
                       f'120, "crates")\nprint d.id\n', now=T0 + 5)
deal = out.splitlines()[-1]
w.run("heir", "grant money identity\n"
              f'let a = deal_accept("{deal}")\n', now=T0 + 6)
w.run("heir", "grant money identity\n"
              f'let d = deal_deliver("{deal}", "crates done")\n',
      now=T0 + 7)
w.run("grantor", "grant money identity\n"
                 f'let r = deal_release("{deal}")\n', now=T0 + 8)
out = w.claim(gid, T0 + 100)
assert out.splitlines()[-1] == "claimed"
gbal = w.run("grantor", "print balance()\n", now=T0 + 100)
hbal = w.run("heir", "print balance()\n", now=T0 + 100)
assert gbal.splitlines()[-1] == "280", gbal
assert hbal.splitlines()[-1] == "120", hbal
print("s7. one ledger, three books: the deal settled clean "
      "through the succession records (grantor 280, heir "
      "120, exactly the deal's arithmetic) and the claim "
      "stood on its own derivation — the family's records "
      "move no money and bend no deal")

# ------------------------------ (s8) the grant's own refusals
w = World("s8")
err = w.run("grantor", "grant identity\n"
                       f'let g = succession_grant('
                       f'"{w.keys["heir"]}", 0, "x")\n',
            now=T0, expect_fail=True)
assert "the silence must be" in err, err
err = w.run("grantor", "grant identity\n"
                       f'let g = succession_grant('
                       f'"{w.keys["grantor"]}", 100, "x")\n',
            now=T0, expect_fail=True)
assert "name itself" in err, err
err = w.run("grantor",
            f'let g = succession_grant("{w.keys["heir"]}", '
            f'100, "x")\n', now=T0, expect_fail=True)
assert "grant" in err.lower(), err
print("s8. a zero silence, a self-succession, and a grant "
      "sealed without the identity grant are each refused "
      "by name — the grant is a serious instrument or it "
      "is nothing")

# ------------------------------ (s9) what counts as activity
w = World("s9")
w.run("grantor", "grant money identity issue\n"
                 "let m = issue(300)\n", now=T0)
gid = w.grant(100, "duties", T0)
w.run("grantor", "grant money identity\n"
                 f'let t = transfer("{w.keys["heir"]}", 10)\n',
      now=T0 + 50)
out = w.claim(gid, T0 + 100)
assert out.splitlines()[-1] == "claimed", \
    "a transfer must not reset the silence — it carries no stamp"
print("s9. the grantor moved money at +50 and the claim "
      "still stood at +100: transfers are standing, never "
      "the key — money in motion proves nothing about who "
      "holds it, so it is not activity")

# ------------------------------ (s10) the other engines' word
w = World("s10")
SRC = ("grant identity\n"
       f'let g = succession_grant("{w.keys["heir"]}", 100, '
       f'"duties")\nprint g.successor\n')
err = w.run("grantor", SRC, now=T0, expect_fail=True,
            engine="js")
assert "SUCCESSION REFUSED" in err, err
err = w.run("grantor", SRC, now=T0, expect_fail=True,
            engine="erin.py",
            outfile=os.path.join(w.dir, "s10.bin"))
assert "succession_grant" in err and "refused by name" in err, err
err = w.run("grantor", SRC, now=T0, expect_fail=True,
            engine="eriw.py",
            outfile=os.path.join(w.dir, "s10.wasm"))
assert "succession_grant" in err and "refused by name" in err, err
out = w.run("grantor", SRC, now=T0, engine="eri3.py")
assert FP(w.keys["heir"]) in out, out
with open(os.path.join(w.dir, "vm.ola"), "w") as f:
    f.write(SRC)
env = dict(w.env, OLA_IDENTITY=os.path.join(
    w.dir, "grantor", "identity.json"))
r = subprocess.run([sys.executable,
                    os.path.join(ROOT, "eri3.py"), "run", "--vm",
                    os.path.join(w.dir, "vm.ola")],
                   capture_output=True, text=True, env=env,
                   cwd=ROOT)
assert "VM REFUSED" in r.stderr and "succession_grant" in \
    r.stderr, r.stderr
print("s10. JS refuses succession by name (SUCCESSION "
      "REFUSED), native and WASM refuse it by name at "
      "compile, and the VM refuses it by name and falls "
      "back — the interpreter carries the family whole, "
      "and every other engine says so rather than improvise")

print("SUCCESSION: all proofs hold")
