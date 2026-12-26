#!/usr/bin/env python3
"""Proof: the Deal's exit (SPEC §21, Road v2 step 3).

The Clock (prove_clock.py) already proved expiry-by-
derivation. This proof stands on its shoulders and judges
what step 3 added: the closing testimony (deal_expire —
sealed by a party, ignored by derivation, one per deal);
the dispute path (deal_dispute — either party, accepted or
delivered deals only, in time on a clocked deal, freezing
the escrow against release, refund, delivery and the clock
itself); and resolution under the rule the offer named
before the fight (deal_resolve — mutual pairs, a named
arbiter, latest-word supersession, release-without-delivery
inert). Tampered exit records evaporate like any rewrite.

Every scenario gets fresh throwaway identities and its own
ledger, so balances are exact per scenario. Status reads
derive in-process from the same ledger the subprocess runs
write — one book, two readers. Time travel is OLA_NOW, as
in prove_clock — no proof ever sleeps.
Run: python3 proofs/prove_deal_exit.py
"""
import hashlib, json, os, subprocess, sys, tempfile

ROOT = os.path.expanduser("~/workspace/projects/ola-lang")
sys.path.insert(0, ROOT)
import eri3, eriid  # noqa: E402

T0 = 2_100_000_000
FAR = T0 + 100_000_000  # a deadline so far out it is scenery


class World:
    def __init__(self, name):
        self.dir = tempfile.mkdtemp(prefix=f"ola-exit-{name}-")
        self.env = dict(
            os.environ,
            OLA_LEDGER=os.path.join(self.dir, "ledger"),
            OLA_COMMONS=os.path.join(self.dir, "commons"),
            OLA_FRAGMENTS=os.path.join(self.dir, "fragments"))
        self.keys = {}
        for who in ("buyer", "seller", "arbiter", "stranger"):
            self.keys[who] = self.make_key(who)
        self.run("buyer", "grant money identity issue\n"
                          "let m = issue(1000)\n", now=T0)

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

    def run(self, who, src, now=None, expect_fail=False):
        path = os.path.join(self.dir,
                            f"{who}-{abs(hash(src)) % 999999}.ola")
        with open(path, "w") as f:
            f.write(src)
        env = dict(self.env, OLA_IDENTITY=os.path.join(
            self.dir, who, "identity.json"))
        if now is not None:
            env["OLA_NOW"] = str(now)
        r = subprocess.run([sys.executable,
                            os.path.join(ROOT, "eri3.py"), path],
                           capture_output=True, text=True, env=env,
                           cwd=ROOT)
        if expect_fail:
            assert r.returncode != 0, (who, r.stdout, r.stderr)
            return (r.stdout + r.stderr).strip()
        assert r.returncode == 0, (who, r.stdout, r.stderr)
        return r.stdout.strip()

    def balances(self, now):
        out = self.run("buyer",
                       "print balance()\n"
                       f'print balance_of("{self.keys["seller"]}")\n',
                       now=now)
        mine, theirs = out.splitlines()[-2:]
        return int(mine), int(theirs)

    def status(self, deal_id, now):
        """The deal book, derived in-process from this
        world's ledger at the stated instant."""
        saved = {k: os.environ.get(k) for k in
                 ("OLA_LEDGER", "OLA_COMMONS", "OLA_FRAGMENTS")}
        os.environ.update({k: self.env[k] for k in saved})
        try:
            book = eri3._deal_book(now=now)
            if deal_id not in book:
                return {"state": "missing"}
            return eri3._deal_status_dict(deal_id, book[deal_id])
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def offer(self, amount, terms, now, deadline=None,
              resolve=None):
        parts = [f'"{self.keys["seller"]}"', str(amount),
                 f'"{terms}"']
        if deadline is not None or resolve is not None:
            parts.append('""')
            parts.append(str(deadline) if deadline is not None
                         else '""')
        if resolve is not None:
            parts.append(f'"{resolve}"')
        out = self.run("buyer",
                       "grant money identity\n"
                       f'let d = deal_offer({", ".join(parts)})\n'
                       "print d.id\n", now=now)
        return out.splitlines()[-1]

    def act(self, who, src, now, expect_fail=False):
        return self.run(who, "grant money identity\n" + src,
                        now=now, expect_fail=expect_fail)


# ------------------------------------- (a) clean settle, ruled
w = World("a")
deal = w.offer(200, "stall website", T0, deadline=FAR,
               resolve="mutual")
st = w.status(deal, T0)
assert st["state"] == "offered" and st["resolve"] == "mutual", st
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
w.act("seller", f'let d = deal_deliver("{deal}", "site live")\n',
      T0 + 20)
w.act("buyer", f'let r = deal_release("{deal}")\n', T0 + 30)
assert w.status(deal, T0 + 40)["state"] == "released"
assert w.balances(T0 + 40) == (800, 200)
print("a. a ruled offer settles the old way end to end — the "
      "rule rides the status, the money moves on delivery + "
      "release (buyer 800, seller 200)")

# --------------------------------- (b) the closing testimony
w = World("b")
deal = w.offer(150, "banner", T0, deadline=T0 + 100)
assert w.balances(T0) == (850, 0)
err = w.act("buyer", f'let x = deal_expire("{deal}")\n', T0 + 50,
            expect_fail=True)
assert "not expired" in err and "DEAL REFUSED" in err, err
assert w.status(deal, T0 + 200)["state"] == "expired"
assert w.status(deal, T0 + 200).get("expire_sealed",
                                    False) is False
assert w.balances(T0 + 200) == (1000, 0)
err = w.act("stranger", f'let x = deal_expire("{deal}")\n',
            T0 + 200, expect_fail=True)
assert "only a party" in err, err
w.act("buyer", f'let x = deal_expire("{deal}")\n', T0 + 200)
st = w.status(deal, T0 + 300)
assert st["state"] == "expired" and st["expire_sealed"] is True, st
err = w.act("seller", f'let x = deal_expire("{deal}")\n',
            T0 + 300, expect_fail=True)
assert "already carries its closing" in err, err
assert w.balances(T0 + 300) == (1000, 0)
print("b. expiry stayed derivation (escrow home, no act), and "
      "the closing testimony sealed after it: refused early, "
      "refused for a stranger, sealed by the buyer, refused "
      "twice — expire_sealed rides the status")

# ----------------------- (c) dispute freeze, mutual -> refund,
#                          with a changed mind on the way
w = World("c")
deal = w.offer(300, "market stall build", T0, resolve="mutual")
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
w.act("seller", f'let d = deal_deliver("{deal}", "stall up")\n',
      T0 + 20)
assert w.balances(T0 + 20) == (700, 0)
w.act("buyer", f'let x = deal_dispute("{deal}", "the stall '
               f'leans; joints are wrong")\n', T0 + 30)
st = w.status(deal, T0 + 30)
assert st["state"] == "disputed" and st["disputes"] == 1, st
assert w.balances(T0 + 30) == (700, 0), "frozen means frozen"
err = w.act("buyer", f'let r = deal_release("{deal}")\n',
            T0 + 40, expect_fail=True)
assert "stands disputed" in err, err
err = w.act("buyer", f'let r = deal_refund("{deal}")\n',
            T0 + 40, expect_fail=True)
assert "stands disputed" in err, err
err = w.act("seller", f'let d = deal_deliver("{deal}", "again")\n',
            T0 + 40, expect_fail=True)
assert "stands disputed" in err, err
w.act("seller", f'let r = deal_resolve("{deal}", "refund", '
                f'"buyer is right")\n', T0 + 50)
assert w.status(deal, T0 + 50)["state"] == "disputed"
w.act("buyer", f'let r = deal_resolve("{deal}", "release", '
               f'"pay anyway")\n', T0 + 60)
assert w.status(deal, T0 + 60)["state"] == "disputed"
w.act("buyer", f'let r = deal_resolve("{deal}", "refund", '
               f'"on reflection, no")\n', T0 + 70)
st = w.status(deal, T0 + 70)
assert st["state"] == "refunded" and \
    st["dispute_outcome"] == "refund", st
assert w.balances(T0 + 70) == (1000, 0)
err = w.act("buyer", f'let x = deal_dispute("{deal}", "again")\n',
            T0 + 80, expect_fail=True)
assert "DEAL REFUSED" in err, err
print("c. the freeze held against release, refund and a second "
      "delivery; one word settled nothing, mismatched words "
      "settled nothing, and the buyer's changed mind — its "
      "latest word — met the seller's on 'refund': escrow "
      "home (buyer 1000, seller 0)")

# ----------------------- (d) mutual resolution -> release
w = World("d")
deal = w.offer(120, "flower cart", T0, resolve="mutual")
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
w.act("seller", f'let d = deal_deliver("{deal}", "cart built")\n',
      T0 + 20)
w.act("seller", f'let x = deal_dispute("{deal}", "buyer has '
                f'not paid a week past delivery")\n', T0 + 30)
assert w.status(deal, T0 + 30)["state"] == "disputed"
w.act("buyer", f'let r = deal_resolve("{deal}", "release", '
               f'"fair — pay")\n', T0 + 40)
assert w.status(deal, T0 + 40)["state"] == "disputed"
w.act("seller", f'let r = deal_resolve("{deal}", "release", '
                f'"agreed")\n', T0 + 50)
st = w.status(deal, T0 + 50)
assert st["state"] == "released" and \
    st["dispute_outcome"] == "release", st
assert w.balances(T0 + 50) == (880, 120)
print("d. the seller's dispute froze a delivered deal, and "
      "both words on 'release' paid it (buyer 880, seller 120)")

# ------------------------------------- (e) the arbiter rule
w = World("e")
arb = w.keys["arbiter"]
deal = w.offer(250, "greenhouse frame", T0, resolve=f"arbiter:{arb}")
assert w.status(deal, T0)["resolve"] == f"arbiter:{arb}"
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
w.act("seller", f'let d = deal_deliver("{deal}", "frame up")\n',
      T0 + 20)
w.act("buyer", f'let x = deal_dispute("{deal}", "frame is '
               f'short a wall")\n', T0 + 30)
assert w.status(deal, T0 + 30)["state"] == "disputed"
err = w.act("buyer", f'let r = deal_resolve("{deal}", '
                     f'"release", "I judge for me")\n',
            T0 + 40, expect_fail=True)
assert "arbiter rule" in err, err
err = w.act("stranger", f'let r = deal_resolve("{deal}", '
                        f'"refund", "nor me")\n',
            T0 + 40, expect_fail=True)
assert "arbiter rule" in err, err
w.act("arbiter", f'let r = deal_resolve("{deal}", "refund", '
                 f'"a wall is missing; the deal is void")\n',
      T0 + 50)
st = w.status(deal, T0 + 50)
assert st["state"] == "refunded" and \
    st["dispute_outcome"] == "refund", st
assert w.balances(T0 + 50) == (1000, 0)
err = w.run("buyer", 'grant money identity\n'
                     f'let d = deal_offer("{w.keys["seller"]}", '
                     f'10, "x", "", "", "fact:the sky is blue")\n',
            now=T0, expect_fail=True)
assert "resolve rule must read" in err, err
err = w.run("buyer", 'grant money identity\n'
                     f'let d = deal_offer("{w.keys["seller"]}", '
                     f'10, "x", "", "", "arbiter:notakey")\n',
            now=T0, expect_fail=True)
assert "resolve rule must read" in err, err
print("e. under an arbiter rule both parties were refused the "
      "verdict — evidence is theirs, the word is the named "
      "judge's — and the arbiter's 'refund' voided the deal "
      "(buyer 1000, seller 0); 'fact:' and a bad arbiter key "
      "were refused at offer time, by name")

# --------------------------- (f) the dispute stops the clock
w = World("f")
DL = T0 + 100
deal = w.offer(180, "cold frame", T0, deadline=DL)
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 50)
w.act("buyer", f'let x = deal_dispute("{deal}", "seller has '
               f'gone quiet")\n', T0 + 60)
assert w.status(deal, T0 + 60)["state"] == "disputed"
st = w.status(deal, DL + 500)
assert st["state"] == "disputed", st
assert w.balances(DL + 500) == (820, 0)
w.act("buyer", f'let r = deal_resolve("{deal}", "refund", '
               f'"void it")\n', DL + 600)
w.act("seller", f'let r = deal_resolve("{deal}", "refund", '
                f'"agreed, void")\n', DL + 600)
assert w.status(deal, DL + 600)["state"] == "refunded"
assert w.balances(DL + 600) == (1000, 0)
deal2 = w.offer(90, "second frame", T0, deadline=DL)
w.act("seller", f'let a = deal_accept("{deal2}")\n', T0 + 50)
err = w.act("buyer", f'let x = deal_dispute("{deal2}", "too '
                     f'late")\n', DL + 10, expect_fail=True)
assert "expired" in err and "DEAL REFUSED" in err, err
assert w.status(deal2, DL + 10)["state"] == "expired"
assert w.balances(DL + 10) == (1000, 0)
print("f. a timely dispute stopped the clock cold — past the "
      "deadline the deal read 'disputed', the escrow still "
      "held — and the pair's refund settled it; a dispute "
      "arriving after the deadline was refused and the deal "
      "expired the ordinary way")

# ----------------- (g) release with no delivery is inert
w = World("g")
deal = w.offer(140, "potting bench", T0, resolve="mutual")
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
w.act("seller", f'let x = deal_dispute("{deal}", "buyer keeps '
                f'moving the date")\n', T0 + 20)
w.act("buyer", f'let r = deal_resolve("{deal}", "release", '
               f'"pay for the bench")\n', T0 + 30)
w.act("seller", f'let r = deal_resolve("{deal}", "release", '
                f'"agreed")\n', T0 + 40)
st = w.status(deal, T0 + 40)
assert st["state"] == "disputed", \
    f"release with no delivery must settle nothing, got {st}"
assert w.balances(T0 + 40) == (860, 0)
w.act("buyer", f'let r = deal_resolve("{deal}", "refund", '
               f'"then void it")\n', T0 + 50)
w.act("seller", f'let r = deal_resolve("{deal}", "refund", '
                f'"void")\n', T0 + 60)
assert w.status(deal, T0 + 60)["state"] == "refunded"
assert w.balances(T0 + 60) == (1000, 0)
print("g. both parties said 'release' over a deal with no "
      "delivery and nothing moved — the machinery will not "
      "pay for work that does not exist; the pair's 'refund' "
      "was the word that could settle, and did")

# ------------------------------------- (h) the tamper battery
w = World("h")
DL = T0 + 1000
deal = w.offer(160, "seed trays", T0, deadline=DL,
               resolve="mutual")
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
w.act("seller", f'let d = deal_deliver("{deal}", "trays done")\n',
      T0 + 20)
w.act("buyer", f'let x = deal_dispute("{deal}", "wrong size")\n',
      T0 + 30)
assert w.status(deal, T0 + 30)["state"] == "disputed"
ledger = w.env["OLA_LEDGER"]

def ledger_rec(kind, who=None):
    for name in sorted(os.listdir(ledger)):
        with open(os.path.join(ledger, name)) as f:
            rec = json.load(f)
        if rec["kind"] == kind and (who is None or
                                    rec["from"] == w.keys[who]):
            return name, rec
    raise AssertionError(kind)

# h1: rewrite the dispute's note — the dispute evaporates
name, rec = ledger_rec("deal_dispute")
with open(os.path.join(ledger, name), "w") as f:
    rec["note"] = "a rewritten grievance"
    json.dump(rec, f, indent=1)
assert w.status(deal, T0 + 30)["state"] == "delivered"
assert w.status(deal, T0 + 30).get("disputes", 0) == 0

# h2: a properly signed but LATE dispute, planted by hand —
# derivation judges timeliness, not just signatures
with open(os.path.join(w.dir, "seller", "identity.json")) as f:
    ident = json.load(f)
late = {"kind": "deal_dispute", "deal": deal,
        "from": w.keys["seller"], "note": "planted late",
        "at": DL + 50, "seq": 99, "pubkey": w.keys["seller"]}
late["id"] = hashlib.sha256(
    eri3._deal_payload(late)).hexdigest()[:24]
late["sig"] = eriid.sign(eri3._deal_payload(late),
                         bytes.fromhex(ident["secret"]),
                         bytes.fromhex(w.keys["seller"])).hex()
with open(os.path.join(ledger, late["id"] + ".json"), "w") as f:
    json.dump(late, f, indent=1)
assert eri3._verify_deal_record(late), "the plant must verify"
assert w.status(deal, DL + 60)["state"] == "delivered", \
    "a late dispute, however well signed, opens nothing"
os.remove(os.path.join(ledger, late["id"] + ".json"))

# h3: flip a resolve record's outcome — it evaporates
w.act("buyer", f'let x = deal_dispute("{deal}", "wrong size, '
               f'again")\n', T0 + 40)
w.act("buyer", f'let r = deal_resolve("{deal}", "release", '
               f'"pay")\n', T0 + 50)
w.act("seller", f'let r = deal_resolve("{deal}", "release", '
                f'"agreed")\n', T0 + 60)
assert w.status(deal, T0 + 60)["state"] == "released"
name, rec = ledger_rec("deal_resolve", who="seller")
with open(os.path.join(ledger, name), "w") as f:
    rec["outcome"] = "refund"
    json.dump(rec, f, indent=1)
st = w.status(deal, T0 + 60)
assert st["state"] == "disputed", \
    f"a flipped outcome must evaporate the record, got {st}"
print("h. the tamper battery: a rewritten dispute note "
      "evaporated the dispute; a well-signed but late dispute "
      "opened nothing (derivation judges timeliness, not just "
      "signatures); a flipped resolve outcome evaporated and "
      "the deal fell back to disputed — no rewrite moved money")

# ------------------------------------- (i) who may dispute
w = World("i")
deal = w.offer(75, "twine spools", T0, resolve="mutual")
err = w.act("buyer", f'let x = deal_dispute("{deal}", "early")\n',
            T0 + 10, expect_fail=True)
assert "accepted or delivered" in err, err
err = w.act("stranger", f'let x = deal_dispute("{deal}", '
                        f'"nosy")\n', T0 + 10, expect_fail=True)
assert "only a party" in err, err
w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 20)
err = w.act("stranger", f'let x = deal_dispute("{deal}", '
                        f'"nosy")\n', T0 + 30, expect_fail=True)
assert "only a party" in err, err
print("i. an offered deal refuses dispute (refund or walk "
      "away is the path), and a stranger's dispute is refused "
      "at every state — only parties contest a deal")

# --------------------------- the JS twin derives the same book
class JSWorld(World):
    """The same world, run through eric + node. The Deal's
    book is one derivation or it is two opinions — this
    section runs the dispute and the clock-stop under JS
    and demands the interpreter's exact outcomes."""

    def run(self, who, src, now=None, expect_fail=False):
        path = os.path.join(self.dir,
                            f"{who}-{abs(hash(src)) % 999999}.ola")
        with open(path, "w") as f:
            f.write(src)
        env = dict(self.env, OLA_IDENTITY=os.path.join(
            self.dir, who, "identity.json"))
        if now is not None:
            env["OLA_NOW"] = str(now)
        js = path + ".js"
        rc = subprocess.run([sys.executable,
                             os.path.join(ROOT, "eric.py"), path,
                             "-o", js],
                            capture_output=True, text=True, env=env,
                            cwd=ROOT)
        assert rc.returncode == 0, (who, rc.stdout, rc.stderr)
        r = subprocess.run(["node", js], capture_output=True,
                           text=True, env=env, cwd=ROOT)
        if expect_fail:
            assert r.returncode != 0, (who, r.stdout, r.stderr)
            return (r.stdout + r.stderr).strip()
        assert r.returncode == 0, (who, r.stdout, r.stderr)
        return r.stdout.strip()


def dispute_scenario(w):
    deal = w.offer(300, "market stall build", T0, resolve="mutual")
    w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 10)
    w.act("seller", f'let d = deal_deliver("{deal}", "stall up")\n',
          T0 + 20)
    w.act("buyer", f'let x = deal_dispute("{deal}", "leans")\n',
          T0 + 30)
    err = w.act("buyer", f'let r = deal_release("{deal}")\n',
                T0 + 40, expect_fail=True)
    assert "stands disputed" in err, err
    w.act("seller", f'let r = deal_resolve("{deal}", "refund", '
                    f'"agreed")\n', T0 + 50)
    w.act("buyer", f'let r = deal_resolve("{deal}", "refund", '
                   f'"agreed")\n', T0 + 60)
    st = w.status(deal, T0 + 70)
    return st["state"], st["dispute_outcome"], w.balances(T0 + 70)


def clockstop_scenario(w):
    DL = T0 + 100
    deal = w.offer(180, "cold frame", T0, deadline=DL)
    w.act("seller", f'let a = deal_accept("{deal}")\n', T0 + 50)
    w.act("buyer", f'let x = deal_dispute("{deal}", "quiet")\n',
          T0 + 60)
    st = w.status(deal, DL + 500)
    return st["state"], w.balances(DL + 500)


interp_c = dispute_scenario(World("js-twin-c-interp"))
js_c = dispute_scenario(JSWorld("js-twin-c-js"))
assert interp_c == js_c == ("refunded", "refund", (1000, 0)), \
    (interp_c, js_c)
interp_f = clockstop_scenario(World("js-twin-f-interp"))
js_f = clockstop_scenario(JSWorld("js-twin-f-js"))
assert interp_f == js_f == ("disputed", (820, 0)), (interp_f, js_f)
print("js. the compiled twin derived the identical book: the "
      "dispute froze, the freeze refused release in the same "
      "words, the mutual refund settled, and the timely "
      "dispute stopped the JS clock at the same instant — "
      "one derivation, two engines")

# ------------------------------------- the checker's word
def check(src):
    path = os.path.join(tempfile.mkdtemp(), "chk.ola")
    with open(path, "w") as f:
        f.write(src)
    r = subprocess.run([sys.executable,
                        os.path.join(ROOT, "eri4.py"), "check",
                        path],
                       capture_output=True, text=True, cwd=ROOT)
    return r.returncode, (r.stdout + r.stderr)

w = World("chk")
seller = w.keys["seller"]
HEAD = f'grant money identity\nlet seller = "{seller}"\n'
rc, out = check(HEAD + 'let d = deal_offer(seller, 10, "t", "", '
                       '2100000100, "whenever")\n')
assert rc != 0 and "resolve rule" in out, out
rc, out = check(HEAD + 'let d = deal_offer(seller, 10, "t", "", '
                       '2100000100, "arbiter:zz")\n')
assert rc != 0 and "resolve rule" in out, out
rc, out = check(HEAD + 'let d = deal_offer(seller, 10, "t", "", '
                       '2100000100, "mutual", "seventh")\n')
assert rc != 0 and "at most 6" in out, out
rc, out = check(HEAD + 'let d = deal_offer(seller, 10, "t", "", '
                       'now() + 3600, "mutual")\nprint d.state\n')
assert rc == 0, out
rc, out = check(HEAD + 'let d = deal_offer(seller, 10, "t", "", '
                       '"", "mutual")\nprint d.state\n')
assert rc == 0, out
rc, out = check('grant identity\n'
                'let g = succession_grant("zz", 10, "x")\n')
assert rc != 0, out
print("checker. a garbage rule, a bad arbiter key, and a "
      "seventh argument are static faults; 'mutual' beside "
      "now() + 3600, and the explicit no-clock \"\" beside a "
      "rule, check clean")

print("DEAL EXIT: all proofs hold")
