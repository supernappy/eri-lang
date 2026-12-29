# Eri 2.9 — release notes

**Eri 2.10.3 — 2026-12-28.** Adds the
forms AI writers reach for, on the
shipped 2.10.2 line (WRITABILITY-006's
acceptance list, ruled in full by the
owner 2026-12-28, and WRITABILITY-008's
two levers). Break and continue are
contextual keywords — they remain
ordinary names outside loop bodies —
single-quoted text literals are sugar
for the double-quoted canonical hand,
nothing is the spellable absence
literal (tested specifically with
== nothing, distinct from false, 0,
the empty text and the empty list;
null stays refused by name), and
text.split(s, sep) is a
standard-library function. Tuples and
record method sugar stay refused, by
the same rulings. The refusal messages
teach (WRITABILITY-008 lever 1): an
unknown standard member, or a
mispairing of the sort family
(lists.sort / lists.sort_by /
lists.sort_with) or of text.split,
refuses under the same fault name as
before, with the nearest real form
named in the message — acceptance is
unchanged, only the message grows;
the gates differential against the
candidate line is 91 probes, 0 differ
on acceptance. And the reached-for
members are real (lever 2):
text.join(parts, sep) and
text.parse_int(s) join the text
module — parse_int strict: an optional
leading minus, then digits only,
anything else refused by name before
the walk. The bench standing the
release carries: WRITABILITY-007
BEHIND for the third consecutive run
(seat A 16/20 first-try, 17/20 within
bound; seat B 14/20, 15/20), and
WRITABILITY-008 seat A 15/20, 17/20
BEHIND with seat B unscored (a warm-up
gate failure on an invented member);
the teaching refusal converted its
target shape at n=1. Proofs on the
release tree: prove_parity holds,
prove_292_fixes 35/35, prove_package
11/11 on the owner's Mac; engine seals
as 2.10.3.

**Eri 2.10.2 — 2026-12-28.** Ships the
canonicalizer as a tool and adds floor
division `//`, on the shipped 2.10.1 line
(TOKEN-DESIGN-PASS-003, composed under
the owner's ship order, which also ruled
ACCEPT on writability-006's acceptance
item 5, with its gate). `//` is Python
floor division: exact on big integers,
an integer result for integer operands,
and named faults — a zero divisor is
the house ARITHMETIC FAULT, a
non-number operand faults as
`'//' needs two numbers`, a whole-tensor
operand faults by name. The gate the
ship had to pass comes from 003's own
catch: its first candidate's VM backend
silently miscompiled `//` (the
executor's catch-all read it as `>=`,
and printed `true` for `17 // 5`), and
its JS compiler emitted the operator
verbatim, where it begins a comment.
2.10.2 carries the form only where a
real port is proven against the
interpreter on a 27-row value matrix —
negatives in every sign combination,
big integers, floats, precedence and
expression contexts — and a 6-case
fault matrix: the interpreter carries
it (the reference), the VM carries it
(27/27 values byte-identical, 6/6 fault
texts identical; the port also closes
the executor's catch-all on both paths
with a named fault for any operator
without a case), and the JS compiler
carries it (27/27 and 6/6 identical,
routed through an exact BigInt helper,
`__floordiv`, never the verbatim
operator). The native and WASM
compilers refuse `//` by name in every
probed position (`unsupported operator
'//'`) — their number model is C
doubles, which cannot carry the form's
exact big-integer semantics; that is
the standing native number-model
limitation, not a defect of the form.
The canonicalizer ships as a tool
inside the package: `eri canon`
(ericanon.py), its rule body
byte-identical to 003's measured probe,
rewriting verbose-hand Eri into the
canonical hand by shape-checked
transforms, every firing logged, its
inputs never edited. Its soundness
gate re-ran against the shipped
candidate: the 24-program corpus
canonicalizes byte-identically to 003's
arm-(c) outputs (90 firings), every
canonicalized program's output on
2.10.2 is byte-identical to the
original's on shipped 2.10.1 with the
checker no worse (24/24), and the
corpus originals are themselves
unchanged on 2.10.2 (24/24
byte-identical, checker identical).
prove_parity holds and prove_292_fixes
passes 35/35 on the composed tree, and
prove_package passes 11/11 on the
owner's Mac. The canonicalizer's
measured standing
(TOKEN-MEASUREMENT-003, the 24-program
corpus) is pooled o200k tokens 5,348 →
4,109 (−23.2%), medians o200k 1.196×
Python / 1.023× JavaScript, cl100k
1.205/1.026, gpt2 1.003/1.033 (EVEN),
mistral 1.174/1.025 — MIXED under three
tokenizers, EVEN under gpt2. The bare
language's medians on the same ruler
(measurement-003 arm (b)) are o200k
1.272/1.224, cl100k 1.272/1.224, gpt2
1.103/1.168, mistral 1.233/1.151 —
BEHIND. This release's token standing
is the canonicalizer's, not the bare
language's; the two stand side by side
and are never blended. The 2.10.1
capsule repairs, the 2.10.0 compound
forms, the 2.9.9 declaration hardening,
the 2.9.8 resolver repair, and the
2.9.7 capsule authentication are
carried unchanged.

**Eri 2.10.1 — 2026-12-27.** Composes the
two capsule repairs onto the shipped
2.10.0 line (COMPOSE-2101; the two deltas
share no line, and both composition
orders are byte-identical). Capsule
materialization's loose-file surface
serves `.eri` modules first, with `.ola`
as legacy — in the materialize copy
filter and the verify cross-check filter
alike — so a loose `.eri` module beside
the entry program materializes, loads,
and seals in capsule mode on the same
terms as a loose `.ola`, with
`.eri`-first precedence when both names
stand and the same-name
`CAPSULE_DIGEST_DISAGREES` refusal on
tamper (REPAIR-CAPSULE-LOOSE-ERI-001).
And under threat model
eri-capsule-tm-3, a host module is
screened against its registration — by
placement inside the toolchain's own
tree, or by a registration record (form
`eri-host-registration-1`) presented
out-of-band via `--host-registration` /
`ERI_HOST_REGISTRATION`, the operator's
act being `eri host register`, which
never imports — before any import, on
every presentation in every run mode; an
unregistered or mismatched module
refuses by name
(`HOST_REGISTRATION_REFUSED`) with the
refusal stating that it was not imported
and none of its code ran
(REPAIR-HOST-REGISTRATION-001, under the
owner's §4.4 ruling that
pre-registration screening is required).
This answers CAPSULE-ADVERSARIAL-002's
H1 finding against the shipped loader:
on 2.10.1 the H1a construction's
side-effect file does not exist, where
the shipped control reproduces the
class-(iii) record exactly. Registration
custody is SAME-OPERATOR — the record is
not self-authenticating; its authority
is its placement — and INDEPENDENT
remains unpopulated; registration is
identity screening, not a judgment of an
admitted module's behavior. Shipped
2.10.0 carried neither repair: its
capsule loose-file surface was
`.ola`-only and §4.4 stood unenforced on
every shipped line until this release.
Proofs on the composed tree: Repair A's
P0–P4 and the 004 A1 spot check hold
(P5's sole divergence is the sealed
block's threat-model field, tm-3 vs the
2.9.9 control's tm-2 — Repair B's
chartered disposition change; the
package-surface identity P5 exists to
prove holds in full); Repair B's H1
family and negative family refuse by
name before import in every form;
prove_parity holds, prove_292_fixes
35/35, the design002 verification
surface is outcome-identical to the
2.10.0 release record (the eleven forms
untouched, the compiled-range wart
included), the corpus baseline is 24/24
byte-identical against shipped 2.10.0,
and prove_package passes 11/11 on the
owner's Mac. The 2.10.0 compound forms,
the 2.9.9 declaration hardening, the
2.9.8 resolver repair, and the 2.9.7
capsule authentication are carried
unchanged.

**Eri 2.10.0 — 2026-12-27.** Adds the compound
forms (TOKEN-DESIGN-PASS-002) to the
interpreter and the checker, on the shipped
2.9.9 line: core `get(m, k, default)` —
presence is key membership, so a key holding
a falsy value returns it, not the default —
counted ranges `range(start, stop[, step])`
with named faults, list and text slicing
`xs[a:b]`, core `fill(n, v)`, the conditional
expression `A if C else B`, `+=` and `-=`
defined as exactly their longhand, core
`sum(xs)`, infix membership `in` / `not in`,
else-if chains, lambda expressions
`fn(params) { body }` — closures carrying no
`requires`/`ensures`; vows stay on named
declarations — and parallel declaration and
assignment with every right-hand side
evaluated before any binding. The counted
range repairs a shipped wart as a recorded
behaviour change: the 1-arg builtin silently
discarded extra arguments, so `range(1, 4)`
returned `[0]`; it now computes `[1, 2, 3]`
and refuses bad counts, steps, and types by
name. The checker's audits walk the new
forms as they walk the old — a gated power
inside a lambda faults the grant audit
without a grant, and a grant buried in a
lambda faults as buried — and none of the
forms is a power: no form reads, writes,
fetches, pays, or seals. Scope, stated
plainly: the forms are interpreter and
checker surface. The JS compiler refuses the
new syntax by name at compile time and the
new builtins loudly at run time (no silent
miscompile), and the F2 range repair is
interpreter-only — the JS backend carries
its own 1-arg `range`, unchanged, so
compiled `range(1, 4)` still prints `[0]`
there. TOKEN-MEASUREMENT-002 measures this
release's Eri legs BEHIND under all four
tokenizers with every median improved
(o200k_base A_py 1.345 → 1.286, A_js 1.255 →
1.224); 001's BEHIND stands untouched as the
shipped language's grade before this
release. Proofs on the release tree:
prove_parity holds, prove_292_fixes 35/35,
the design002 verification surface re-run in
full with outcomes identical to the
candidate's (15/15 named fault cases fault
by name; the lambda grant-audit cases hold),
the TOKEN-MEASUREMENT corpus baseline 24/24
byte-identical against shipped 2.9.9, and
prove_package 11/11 on the owner's Mac. The
2.9.9 declaration hardening, the 2.9.8
resolver repair, and the 2.9.7 capsule
authentication are carried unchanged.

**Eri 2.9.9 — 2026-12-27.** Hardens the
signature-declaration surface (TESTIFY 005),
composed onto the 2.9.8 line (COMPOSE-299). A
receipt's sidecar declares its signature format
and profile; on the shipped 2.9.6, 2.9.7, and
2.9.8 lines the declaration was parsed by the
general JSON reader, and eight constructions
diverged from the declaration's own law, on the
engine, the standalone verifier, and the browser
verifier alike: a duplicated format or profile
key was silently absorbed — the parser kept the
last value, and the identical-duplicate forms
were accepted as VALID declared — and a format
or profile key present with a null value was
read as an absent key, in one form reaching the
compatibility branch and standing as a silent
compatibility acceptance. The divergences are
named against those releases; their records
stand unchanged. The declaration surface now
parses the sidecar as text, pair-preservingly:
a duplicated key refuses as MALFORMED
(`signature_declaration_malformed:
duplicate_format` / `duplicate_profile`) whether
the duplicated values agree or differ, and a
null-valued key refuses as `format_null` /
`profile_null`, never read as absent and never
reaching the compatibility branch. TESTIFY 005's
battery runs in full on the composed toolchain —
145/145 records across the engine, browser
verifier, replayer, and agent routes, with the
25 control constructions unmoved — and its D6
regression corpus holds: TESTIFY 004's
historical judgments reproduce identically
outside the enumerated compatibility naming.
The browser producer seals the declared format
itself (TESTIFY 005's D4), and pre-format judges
still refuse declared receipts as broken — the
format change's forward cost, stated wherever
its backward benefit is claimed. The 2.9.8
resolver repair is carried unchanged: a module
resolves under its .eri name first, the
pre-rename .ola name as legacy fallback, and
its decisive cases pass on this toolchain.
prove_292_fixes holds at 35/35 and prove_parity
holds. prove_package was not run for 2.9.9 (not
a leg of the composition program; its pipx step
remains environment-blocked on the staging VM) —
the 11/11 line stands claimed for 2.9.8 on the
Mac evidence, the declaration patch touches no
package-resolution code, and no 11/11 claim is
made for 2.9.9. The distribution is 2.9.9 and
the engine seals as 2.9.9.

---

**Eri 2.9.8 — 2026-12-27.** Repairs the module
resolver's rename residue (REPAIR-RESOLVER-001).
Since the 2026-12-21 Ola→Eri rename, a module is
authored and installed under the .eri name — that
is the name `pkg add` installs (the lockfile
records greeter.eri) and the name the std shelf is
staged under — but `_resolve_module_path` still
appended the pre-rename .ola name only, in both
its branches. A fetched package's module
therefore never resolved, and prove_package step
7 — a program importing a fetched package, run
end to end — failed identically on the shipped
2.9.6 and 2.9.7 lines; the defect is named
against those releases, and their records stand
unchanged. The resolver now computes the module
stem and tries the .eri name first, then the .ola
name as a legacy fallback — the fallback preserves
old artifacts as they are, it does not rename
them — and the IMPORT FAILED message names both
paths tried. prove_package is hardened in the
same repair, disclosed as its own change: its
build step asserts the built artifacts' identity
(the exact wheel and sdist of the declared
version, and no foreign artifact in dist/),
step 3 binds `eri version` to the declared
version, and proof-results.json is written on
every exit path with a flag distinguishing a
finished proof from an aborted one. The hardened
proof passes 11/11 on the owner's Mac — step 7
included — and the legacy fallback is
demonstrated end to end: a constructed pre-rename
package whose module exists only as .ola packs,
installs, imports, and runs, and where both names
exist the .eri module wins. prove_292_fixes holds
at 35/35 and prove_parity holds. One residue of
the same class is recorded, not repaired: capsule
materialization serves loose modules under the
.ola name only, so a loose .eri module beside an
entry program is not materialized into a capsule
(fetched package trees are copied entire and are
unaffected); it is sealed-behavior territory and
waits on its own charter. The distribution is
2.9.8 and the engine seals as 2.9.8.

---

**Eri 2.9.7 — 2026-12-27.** Authenticates the
execution capsule (REPAIR-INVENTORY-004), composed
onto the 2.9.6 line. The capsule's bindings
committed to its identity, but the materialization
manifest anchoring its loose files was itself held
inside the run's writable boundary: a coordinated
rewrite of live tree, capsule, and manifest in one
act rewrote the expectation together with the
evidence, and the rewritten bytes executed and
sealed (the 003 supplement's S5). A capsule run
now authenticates the complete materialization
manifest against a commitment held outside that
boundary — a signed manifest digest whose custody
class the receipt names — before any epoch reads
the capsule, and seals the manifest and commitment
identities in the receipt so a judge can re-perform
the authentication. The coordinated rewrite refuses
before execution (CAPSULE_COMMITMENT_DISAGREES);
a missing or forged commitment refuses by name;
and non-regular files in capsule mode are refused
by name (CAPSULE_NONREGULAR_REFUSED). The load
paths are closed to a single read, so loads execute
the very bytes that were checked — verified bytes
are executed bytes — under threat model
eri-capsule-tm-2. The composition carries TESTIFY
004's authenticated profile declarations unchanged,
and the battery that proved the anchor ran at
custody class same-operator, the commitment held
on a separate device; no stronger custody class is
claimed. Historical receipts are unchanged in
meaning, and no claim is made for non-capsule runs.
The distribution is 2.9.7 and the engine seals as
2.9.7.

---

**Eri 2.9.6 — 2026-12-27.** Gives a receipt's
signature an authenticated profile declaration
(TESTIFY 004). Eri's signature stage judged every
sidecar by inference — v1 profile tried, then legacy —
because the sealed sidecar carried no profile field at
all: the rules a judge applied were nowhere
authenticated (the TESTIFY 003 format finding). A
fresh seal's sidecar now declares its format
(`ola-signature-2`) and its profile (`v1` or
`legacy`) inside the signed message itself —
`"receipt-chain-v2:" + <format> + ":" + <profile> +
":" + <head>` — so the declaration is exactly as
tamper-evident as the signature it describes. Judges
verify a declared sidecar under its declared profile
only: a declaration that disagrees with the signature
refuses as `signature_profile_mismatch`, an unknown
profile as `signature_profile_unknown`, an unknown
format as `signature_format_unknown` — each by name,
before any signature trial — and a stripped sidecar
fails as broken, never as a compatibility acceptance.
A declaration-less historical sidecar is judged by
inference under a compatibility policy every such
verdict names, and the consumer's acts are explicit:
pin a profile (`--require-profile`), require
declarations (`--require-declared`), or decline
compatibility outright (`compatibility_declined`).
Backward compatibility preserves old evidence without
making it appear stronger than it is. The
distribution is 2.9.6 and the engine seals as 2.9.6.

---

**Eri 2.9.5 — 2026-12-27.** Adds the opt-in execution
capsule (REPAIR-INVENTORY-003). A checked run's
inventory gate proves which bytes were verified; it
cannot by itself prove those are the bytes that
later load — between the gate's recomputation and
each load, the live tree can change (the windows
REPAIR-INVENTORY-002 demonstrated, one of them
traceless once the tree is restored). `eri run
--capsule` closes the windows inside its threat
model (eri-capsule-tm-1): the gate-verified trees
are materialized into a content-addressed capsule
and every epoch roots there — gate, checker,
parser, bindings, and call-time loads — with
writes into the capsule refused by name
(CAPSULE_WRITE_REFUSED), call-time loads
digest-checked at load time, and the whole capsule
re-verified before the receipt seals. The receipt's
bindings commit to the capsule's identity — the
inventory digest the materialized bytes recompute
to — beside the mode marker and the threat-model
version. Capsule mode is opt-in and sits beside
`--checked`; pre-capsule receipts are unchanged in
meaning, and no claim is made for non-capsule runs.
The distribution is 2.9.5 and the engine seals as
2.9.5.

---

**Eri 2.9.4 — 2026-12-27.** Teaches the replayer the
v1 signature profile (TESTIFY 002, repair F1). The
earlier replayer verified every sidecar against the
bare chain head — the legacy profile — so a chain
sealed under the v1 profile (its signature made over
the domain-separated `receipt-chain-v1:` message, the
form the browser toolchain seals) was refused at the
signature gate even when honest. The replayer now
dispatches on the signature itself: v1 first, then
legacy, each judged on its own terms; degenerate
signature material is refused by name before either
profile is tried, under the same eri-strict-1 posture
the standalone verifier takes; and every verdict
issued after the signature stage names the profile it
judged — `[profile: v1]`, `[profile: legacy]`,
`[profile: segmented]`, or `[profile: none]` — as a
suffix on the verdict line, every other byte of the
output unchanged. Verdicts that refuse a chain before
the signature stage name no profile: none has been
established. The distribution is 2.9.4 and the engine
seals as 2.9.4.

---

**Eri 2.9.3 — 2026-12-27.** Closes the three narrower
package-verification gaps an independent follow-up trial
found in 2.9.2 (REPAIR-INVENTORY-001), each reproduced
before it was fixed. (1) A checked run recomputes each
pinned package's inventory digest from the installed
tree before sealing and refuses by name on disagreement
(INVENTORY_DIGEST_DISAGREES, both digests named; no
execution receipt is sealed; file-set differences carry
INVENTORY_FILE_ADDED / INVENTORY_FILE_REMOVED) — 2.9.2
enforced the inventory's files map but sealed the
lockfile's stored digest unexamined, so an edited stored
digest was sealed as-is. (2) Inventory coverage widens:
loadable files under cache directories are inventoried
(only genuine interpreter artifacts — *.pyc/*.pyo
directly inside a `__pycache__` directory — remain
excluded), and directory links are resolved before
inventorying — an internal link is inventoried by its
target's content under the link's path; a link escaping
the tree refuses as INVENTORY_LINK_ESCAPES. (3)
Judgment-time recomputation is promoted into the judges:
the standalone verifier's `--tree` mode and the verifier
agent's `binding_check` route recompute the digest from
the tree as it stands at judgment time and report the
component grade (INVENTORY_AGREES / INVENTORY_DIVERGES);
judged without a tree, a receipt's inventory component
is reported INVENTORY_NOT_RECOMPUTED. A component grade
never changes a chain verdict. Receipts sealed before
this repair are judged, never re-sealed, and keep
exactly the claim they were sealed under. The bindings'
shape is unchanged — for an honest tree the sealed
digest is byte-identical to 2.9.2's. The distribution is
2.9.3 and the engine seals as 2.9.3.

---

**Eri 2.9.2 — 2026-12-26.** Fixes the three gaps an
independent deep trial found in 2.9.1, each reproduced
before it was fixed. (1) Pinned packages: installing a
package records a per-file inventory of the extracted
tree in the lockfile; re-adding verifies the installed
tree against it and refuses a changed, missing, or extra
file by name (the archive hash alone never verified the
working tree), `eri run --checked` enforces the same
inventory before the check gate, and a checked run's
genesis binds the lockfile/package identity beside the
dependency digests. (2) The check gate: program output
produced while checking is routed to stderr under
`check --json`, so stdout carries exactly one JSON
verdict object, and an unreadable verdict refuses a
checked run with a named fault (gate-output
contamination) instead of no name. (3) The wheel's
`toolchain/standard/` ships the VBD companions —
`vbd_eri.py`, `vbd_judge.py`, `vbd_profile.json` —
beside `verify_receipts.py`, so declaration emit and
judge run from a PyPI install alone. The engine now
reports its own release version: the distribution is
2.9.2 and the engine seals as 2.9.2. 2.9.0 and 2.9.1
deliberately sealed byte-identical testimony; a 2.9.2
genesis names 2.9.2 and therefore differs, so
cross-version chain-head equality no longer holds —
every chain still verifies on its own record, exactly
as before.

---

**Eri 2.9.1 — 2026-12-26.** A packaging patch on 2.9.0. The
developer guide's release wording is corrected (it called
the released 2.9 line "unreleased"), and the standalone
Eri-free receipt verifier (`standard/verify_receipts.py`)
now ships inside the PyPI wheel at
`toolchain/standard/verify_receipts.py`, so the independent
receipt check runs from a PyPI install alone. The language
is unchanged; the engine seals as 2.9.0.

---

**Eri 2.9.0 — 2026-12-26.**

---

**Eri is a programming language designed for AI-generated
code that needs to be checked, constrained and independently
verified.**

Eri 2.9 is a language release. The language version is 2.9;
the distribution version is 2.9.0 (`ERI_VERSION` moves from
2.8.0 to 2.9.0 — the 2.8.1/2.8.2 distributions were
packaging-only and left the language at 2.8.0; 2.9 changes
the language, so the engine seals as 2.9.0).

## What is new

- **Replay bindings (REPAIR-001, P0-A).** A run's genesis
  now commits to its source, its resolved transitive
  dependencies, a salted commitment of its invocation
  arguments, its backend provenance, and a sealed output
  entry digests exactly what the run printed — on clean and
  fault paths alike. `eri replay` refuses *by name* before
  running when the source changed, a dependency changed, or
  the arguments changed, and reports OUTPUT DIFFERS when a
  re-run's output departs from the sealed commitment.
  Chains sealed before 2.9 verify and replay under the
  label LEGACY SCOPE; partially bound chains name their
  uncommitted components. The Eri-free standalone verifier
  reports the same binding scope.
- **Strict ingestion (REPAIR-001, P1-A).** `std/json` is
  strict by default: full `\u` escapes including surrogate
  pairs, strict numbers, and duplicate keys refused by
  name; the lenient behaviour survives only as the named
  opt-in `parse_lenient`, and `try_parse` never throws.
  `std/csv` refuses duplicate headers by name and reports
  malformed rows with 1-based row and column.
- **Code-point text on every backend (REPAIR-001, P0-B).**
  Text length, indexing, slicing and iteration count
  Unicode scalar values identically on the interpreter, the
  JavaScript backend, and the native backend (previously
  the backends disagreed). Parity is now judged as:
  identical testimony beyond the genesis provenance block,
  identical stdout, exact replay on any backend.
- **`eri run --checked` (REPAIR-001, P1-B).** Runs the full
  checker gate before the run and seals the pass into the
  genesis bindings. Plain `eri run` is unchanged.
- **Native backend completed (CLOSE-THE-FOUR).** The
  standard JSON module is carried by a native port admitted
  only on a full differential proof against the settled
  strict stdlib (byte-identical stdout, identical
  post-genesis testimony, identical fault texts), and
  `tabulate` is carried natively. The admission gate re-parks
  the port automatically if the stdlib changes again.
- **Boundary declarations (VBD).** The standard verifier
  set carries the VBD profile and judge: an evidence
  artifact declares the material conventions by which it
  was produced, and a judge can refuse an incomplete or
  mismatched declaration by name (DECLARATION_INCOMPLETE /
  DECLARED_VS_DETECTED_MISMATCH).
- **Degenerate signatures refused by name — on every
  surface.** The standalone verifier first stopped accepting
  degenerate Ed25519 material (all-zero or small-order
  public keys / R components with S = 0 — 81 accepted
  combinations before the fix), refusing it as
  `signature_degenerate_all_zero`,
  `signature_degenerate_small_order_pubkey`, or
  `signature_degenerate_small_order_r`. CRYPTOGRAPHIC
  ASSURANCE 001 then demonstrated the same acceptance
  living in the in-tree verifier, the native C backend, and
  STRATA's verifier (verdict CONTAINED: no case forged a
  legitimately generated key's signature, but holderless
  degenerate material was accepted as signed). The owner
  held this release until the repair closed it, and the
  repair did — on the demonstrated cases, verdict
  **RESOLVED**: the guard now stands in `eriid.checkvalid`
  and everything that delegates to it, in the native
  backend's emitted verifier (the identity case it
  previously accepted now refuses, restoring cross-backend
  parity), and in STRATA's dev-tree verifier; the VBD
  judges agree on degenerate material and neither records
  validity over it. Genuine signatures verify exactly as
  before — 19/19 legitimate historical chains still judge
  VALID. Published 2.8.x artifacts are unchanged and still
  carry the pre-repair verifiers.
- **Verdicts name their verification policy.** Eri verdicts
  now carry `"verification_policy": "eri-strict-1"` (the
  eri3 CLI prints it on its verify paths), and STRATA's
  `Store.verify` carries `"strata-strict-1"` — documented
  in the receipt standard draft §8. The identifier is
  additive: a verdict with no identifier is a pre-policy
  verdict, readable as what it was; no historical artifact
  was rewritten.
- **The Eri developer skill is included**
  (`toolchain/developer-skill/` in the Python distribution;
  also in the npm artifact): the skill that teaches AI
  coding agents — and humans — to write Eri, with its
  syntax quick reference, stdlib index, and worked examples.

## Speed, as re-judged (CLOSE-THE-FOUR, Step 4)

On the recorded 13-task bench (bench7, Benchmark #9
protocol, receipts on, Linux-x86-64, this box), **the
native backend is fastest on 12 of 13 tasks; t10 (shopbig)
is a dead heat — not a win.** The previous standing was
9 of 13. The movement is exactly: two tasks previously
refused by the native backend are now carried (t5, t6),
one flipped by the native JSON port (t8), and t10 moved
from a loss to a heat on the quietest measurement and
stays not-a-win. No task moved the other way. Receipts
cost ≈9 µs per receipt on the deciding field
(weather-flagged, against ≈7 µs measured earlier under
Benchmark #9). Quiet-box absolutes remain NOT
DEMONSTRATED.

## Known findings carried, not fixed

Recorded by CLOSE-THE-FOUR against the settled stdlib;
all three are pre-existing and are equally present in the
shipped 2.8.2. **Verified still present in the 2.9 tree at
rebuild (2026-12-25): F1 by byte inspection of the `_CTRL`
table (index 13 holds LF, not CR), F2 by source inspection
of `_escape`'s float index, F3 as the native number model
itself (untouched by the crypto repair, which changed only
the native signature verifier). None of the three is fixed
in 2.9.**

- **F1.** The stdlib's control-character table holds LF at
  the index for CR in one lookup path: CR is not treated
  as JSON whitespace by the interpreter, `\r` decodes to
  LF, and emit writes a real CR raw.
- **F2.** `json.emit` of strings holding unnamed control
  characters faults in the interpreter while the compiled
  body emits; the native port carries the normative fault.
- **F3.** Integers beyond the exact double range round in
  the native number model (body and port round
  identically); the interpreter and JS backends carry them
  exactly.

## Packaging notes

- The hosted-layer tools (`eriserve.py`, `erirun.py`)
  remain excluded from the Apache-2.0 distribution, as in
  2.8.x; `eri serve` / `eri reside` refuse by name and say
  where the tools live (LICENSE-MAP.md).
- **The `.ola` / `.eri` question, decided for 2.9.** The
  2.9 distribution ships exactly one engine — the settled
  tree's — and that engine resolves std imports (and local
  modules) by the `.ola` name. That is the release's
  resolution rule, named rather than worked around: the
  2.8.x release tree's engine resolved by `.eri`, but that
  engine is not part of this product, so the shipped
  artifact carries no divergence. The std shelf is staged
  under both names with identical bytes, so the shelf is
  name-complete for the `.eri` authoring convention (new
  files are `.eri`; sealed history keeps `ola:`), and a
  future engine that resolves by `.eri` will find the same
  shelf waiting. The normative engine's lookup was
  deliberately not changed inside a release build: its
  resolution behaviour is part of the replay/parity
  evidence base, and changing it belongs to its own gated
  program, not to packaging.
