# ERI — SPECIFICATION (v1.31 + conformance fixes, 2026-12-21; §10.1 solver fragment (G5), §13 structured concurrency (G3) and §14 the declared host bridge / FFI (G6) added 2026-12-21)

Written FROM the implementations: `eri3.py` (interpreter, the reference),
`eri4.py` (checker), `eric.py` (JS compiler), `erin.py` (native).

**Name.** The language is **Eri** (Ẹ̀rí — testimony, evidence,
witness), renamed from Ola on 2026-12-21 before publication; the
full old→new mapping is in DESIGN.md, "The Eri rename". Wire and
testimony formats are NOT renamed: identity strings keep the
historical `ola:` prefix, the segmented manifest format stays
`ola-testimony-2`, and the graph seal domain stays `ola-graph-v1`
— sealed history is never rewritten, and verifiers accept those
formats forever. The `OLA_*` environment interface (e.g.
`OLA_IDENTITY`) likewise keeps its names.
**Ruling rule:** where implementations disagree, the interpreter's
observable behaviour is normative UNLESS this spec says otherwise and
says why. Every disagreement found by the conformance corpus
(`conformance/`, 50 cases) is named in §12 with its ruling.

## 1. Lexical structure
- Comments: `#` to end of line. Statement separators: newline or `;`.
- Strings: double-quoted; escapes `\n \t \" \\`; any other escaped char
  is itself. Unterminated string is a syntax fault naming the line.
- Numbers: integers and decimals (`12`, `3.5`); ints and floats are
  distinct values (a float keeps its floatness into receipts/graphs).
- Identifiers: `[A-Za-z_][A-Za-z0-9_]*`. Keywords: `let fn return if
  else while true false and or not print grant requires ensures
  example check for in atomic budget shape where import lazy retain
  parallel branch`.

## 2. Grammar (statements)
```
program    := stmt*
stmt       := import STRING
            | let NAME = expr | lvalue = expr
            | grant NAME+                       (top level only in effect)
            | budget NAME expr
            | retain segment expr window expr
            | shape NAME { field: rule [where expr], ... }
            | fn NAME(params) [requires expr] [ensures expr] block
            | example STRING block              (checks inside)
            | atomic block
            | if expr block [else block] | while expr block
            | for NAME in expr block
            | return expr | print expr | check expr | expr
lvalue     := NAME | expr[expr] | expr.NAME
expr       := or > and > == != > < <= > >= > + - > * / % > unary(-, not, lazy)
            > postfix(call, index, .field) > primary
primary    := NUMBER | STRING | true | false | NAME | [expr,...]
            | {NAME: expr, ...}                 (record)
            | ShapeName { NAME: expr, ... }     (shape construction)
            | parallel { branch block ... }     (§13; one or more branches)
            | ( expr )
```
Operator precedence is exactly the chain above; `lazy` binds like
`not`, to the one expression at its right. `o.item` and `o["item"]`
are the same AST node.

## 3. Core semantics
- Values: number, text, bool, nothing (null), list, record, tensor,
  function, channel (opaque, §9). `type_of` returns those names.
- **Text is a sequence of Unicode scalar values (code points)**
  (REPAIR-001, 2026-12-25). On every backend, `len` counts
  code points, indexing and slicing step by code points,
  iteration walks code points, and `ord`/`chr` speak code
  points. Before the repair the backends counted three
  different units (interpreter code points, JS UTF-16 code
  units, native UTF-8 bytes) under identical chain heads —
  the divergence Independent Usage Review 001 caught.
  Grapheme clusters are a different unit and, where offered,
  a separately named feature; nothing above silently counts
  them.
- Truthiness: false/nothing/0/""/[] are falsy (eri3 `truthy`).
- `+` on text concatenates via the canonical formatter (§11); lists
  concatenate; numbers add. `/` and `%` by zero fault (§8).
- Functions are values; recursion is bounded by the host stack and
  faults as STACK BROKEN, never a host traceback.
- Host errors are never exposed raw: they surface as named faults
  (`FAULT: <HostKind> — …` only for the unclassified residue).

## 4. Vows
`requires` is judged on entry, `ensures` on the result (bound as
`result`) on exit, on EVERY call, in every backend. Failure:
`VOW BROKEN in <fn>(): requires failed — (<vow>) with <values>` (or
`ensures failed`), exit 1, and the failed run still seals its chain.
Vows inside examples judge example calls identically. A vow is a
runtime obligation; the checker additionally proves some vows
statically (§10 — only inside the two declared solver fragments,
`linear-integer-arithmetic-v1` (§10.1) and `presburger-modulo-v1`
(§10.2); everything outside them is NOT_JUDGED by name) but a
checker pass never discharges a runtime vow.

## 5. Grants, budgets, atomic
- Powers are capabilities: money, net, files, identity, issue, serve,
  alert, host (§14), hand (§15), bridge (§16) (and the shed's derived needs — e.g. `transfer`
  needs money AND identity). A builtin whose grant is absent faults
  `CAPABILITY DENIED: <fn>() needs 'grant <cap>' at the top of the
  program`, before touching the world.
- `grant` belongs at the top level; a grant inside a block faults
  GRANT BROKEN at runtime and is a checker fault pre-run.
- `budget <cap> <n>`: judged at declaration (non-number → BUDGET
  BROKEN) and at every charge: crossing faults
  `BUDGET EXCEEDED: the program declared 'budget <cap> <limit>' and
  tried to reach <total>`. Charges must be positive
  (`BUDGET BROKEN: a charge … must be positive` — the stone-#34
  `pay(-100)` class: `PAY REFUSED: the amount must be positive`).
- `atomic { … }`: all-or-nothing across money AND files. Any failure
  inside reverses payments, restores files, seals a rollback receipt,
  and re-raises the original fault. A `return` leaving the block is
  NOT a failure: no rollback, no rollback receipt.

## 6. Shapes
`shape Name { field: rule [where pred] }`; rules: text, number,
cents (≥0), count (whole ≥0), bool, anything, or another shape's
name. Construction validates at birth — missing field, unknown
field, wrong kind, failed where-rule all fault `SHAPE BROKEN: …`
before the value exists. Nested records coerce to the nested shape.
EVERY later mutation (field set, index set) re-validates. The
checker faults wrong literal field lists pre-run (kind `shape`).

## 7. Receipts & testimony (the chain)
- Every vow judged and every granted power used seals one receipt.
  Entry: `{i, kind, detail, prev, hash}` plus optional `data` for
  replay-bearing powers. `i` is the chain's own count (under
  retention it is the entry's place in the WHOLE testimony).
- Hash: SHA-256 over the canonical pipe form
  `i|kind|detail|prev` (+ `|data` when data is present) — plain text,
  so any implementation in any language reproduces it byte-for-byte.
  Genesis prev is the literal `GENESIS`. Head = last entry's hash.
- **The authority leg (credibility program item 4, v2.6):** entry 0
  of every chain sealed by a current engine is a `genesis` entry
  whose detail is the canonical JSON (keys sorted, no spaces) of
  the run's authority object: `{leg: 1, eri: <engine version>,
  source_sha256: <SHA-256 of the exact source text>, grants:
  [sorted], budgets: {…}, hand: {root, allow, excerpt, timeout} |
  null, bridge: {root, engines, excerpt} | null, sessions: {max,
  lifetime, idle} | null, retain: {segment, window} | null,
  ceilings: {hand_root, hand_allow, bridge_root, bridge_allow}}`.
  Declaration values written as literals bind as themselves; a
  computed value binds as `{"expr": "<source text>"}` — the leg
  binds what was DECLARED, never a value the run happened to
  compute. The ceilings are the host's `ERI_HAND_*` / `ERI_BRIDGE_*`
  environment at run time: the leg binds the authority the run
  actually ran under, program declarations and host ceilings
  together. The object is producer-neutral: any implementation
  that can state its source hash, its declared grants/budgets/
  policy, its host ceilings and its own version can emit the same
  leg (it is the receipt standard's authority block). Judging is
  schema-agnostic, as always: verifiers recompute links and never
  interpret entry kinds, so chains sealed before the leg existed
  verify in their own terms forever. Replay re-enacts the RECORDED
  leg verbatim (the replay host's ceilings govern whether the
  replay may run, never what the recorded run's authority was);
  a pre-leg chain replays with no leg.
- **The bindings (REPAIR-001, 2026-12-25):** the authority object
  also carries `bindings` — the genesis committing to WHAT the
  run was, added after Independent Usage Review 001 showed a
  replay re-enacting a changed program under the original head.
  `{v: 1, deps: [{spec, sha256}…] | null, args: {salt, commit} |
  null, backend: {engine, runtime}, output: "sha256-v1"}`.
  `deps` digests the resolved transitive dependency sources (raw
  file bytes, loader resolution); `args` is a salted hash
  commitment to the invocation arguments (sha256 of salt ‖ the
  canonical JSON argument list; the record never carries the
  arguments). The salt is DERIVED from the program (source +
  dependency digests), never random — Eri's chains are
  reproducible, and a random salt would make every head unique.
  Derivation makes commitments program-bound (no precomputed
  matching across programs); it is not encryption, and a
  record-holder can test a guessed argument list against the
  commitment for this program; `backend` names the backend
  (the bytecode VM seals as the interpreter — it is a run-mode
  engine of that backend, and its chains are the interpreter's
  chains) and is provenance only (cross-backend replay
  stays lawful; a backend difference never refuses). Under
  `output: "sha256-v1"` the run seals an entry of kind `output`
  as its last-but-one entry (after session closes, before the
  finish receipt; on fault paths as the run unwinds) with detail
  `output commitment sha256=<hex> bytes=<n> lines=<n>` — the
  digest of exactly what the run's print statements wrote to
  stdout, in emission order. Printed output was previously
  committed by nothing, so identical heads could cover
  divergent outputs; now they cannot, on a bound chain.
  **Replay classes.** A replay of a bound chain checks the
  bindings BEFORE executing and refuses BY NAME:
  `REPLAY REFUSED — SOURCE CHANGED` (the program file no longer
  matches the genesis `source_sha256`), `DEPENDENCY CHANGED:
  '<spec>'`, `ARGUMENTS CHANGED` (the re-supplied arguments do
  not match the commitment); after executing, an output-entry
  mismatch refuses as `REPLAY REFUSED — OUTPUT DIFFERS`. A chain
  whose genesis carries no `bindings` is **LEGACY SCOPE**: it
  verifies and replays exactly as before, and the tools label
  it in plain words — its proof covers the recorded events
  only, not the source, its dependencies, the arguments, or
  the output. A chain with some components uncommitted (a
  backend that cannot seal them yet) is **PARTIALLY BOUND** and
  names what is not committed; committed components are still
  checked. Verifiers report the scope with the verdict
  (`eri3.py verify`; the standalone verifier's `bindings`
  summary — structural only: recomputation is the replayer's
  work). The bindings are additive and judged
  schema-agnostically like the leg itself: every earlier
  verifier judges a bound chain VALID, and legacy chains are
  never rewritten.
- Signing: with `--receipts`, the chain file is accompanied by a
  signature sidecar: Ed25519 (RFC 8032, deterministic) over the head
  by the runner's identity (`OLA_IDENTITY`, else the installation
  default). Unsigned chains are legal testimony; a forged signature
  fails verification. Compiled JS writes no sidecar (standing
  position; its chains verify standalone) — the graph seal (§11) is
  the author's, a chain signature is the runner's; never conflated.
- Verification (`eri3.py verify`): recomputes every link; verdicts
  are `RECEIPT CHAIN VALID`, `RECEIPT CHAIN BROKEN at entry N`, or
  for the segmented family `TESTIMONY BROKEN — …`. Malformed files
  break BY NAME, never by traceback (v1.24 hardening).
- **Segmented family + retain (v1.23, #33, #40):**
  `retain segment S window W` requires S whole ≥1, W ≥ S, W a whole
  multiple of S — else `RETAIN BROKEN: …` (judged identically by
  checker for literals and runtime for computed values; **the JS
  backend now judges the rule too** — conformance fix D-retain —
  while the segmentation itself remains the interpreter's
  discipline: compiled runs are one-shot and seal the whole chain).
  The rule cannot change mid-run (RETAIN BROKEN). On disk: live
  segment files + seals (hash-chained attestations over rested
  segments) + a manifest (`format: ola-testimony-2`) whose digest
  binds them. Expired segments are provably gone: replay and
  verification judge the family as manifest + seals + live window,
  and replay cannot cross an expiry. On restart a serving run
  reconciles manifest/seals/segments from disk and seals a
  `testimony resumed` entry (#40) — the count continues, never resets.

## 8. Fault taxonomy (names are normative)
A fault's NAME (the leading ALL-CAPS phrase) is part of the
language: conformance compares faults by name, not just exit code.
Principal names: VOW BROKEN · SHAPE BROKEN · BUDGET EXCEEDED ·
BUDGET BROKEN · CAPABILITY DENIED · GRANT BROKEN · PARALLEL
REFUSED · HOST REFUSED (§14) · HAND REFUSED (§15) · BRIDGE REFUSED (§16) · PAY REFUSED ·
TRANSFER REFUSED · DEAL REFUSED · LISTING REFUSED · CHANNEL
REFUSED · GRADIENT REFUSED · ARITHMETIC FAULT (division or modulo
by zero, overflow) · RETAIN BROKEN · LAZY LOOP · STACK BROKEN ·
TENSOR TOO LARGE · MODULE REFUSED · RECEIPT CHAIN BROKEN ·
TESTIMONY BROKEN · GRAPH SEAL BROKEN · DOM FAULT · FAULT (residue).
Exit codes: 0 clean; 1 any fault (the run's chain is still sealed
when receipts were requested); checker 0/1 by `ok`.

## 9. Verb families
- **Core/control:** let/set, if/while/for, fn/return, print, check.
- **Money:** pay (grant money; budget money), transfer/issue/
  balance/balance_of (signed ledger records; balances computed from
  verified records only; negative/non-positive amounts refused by
  name; budget–money crossing faults identically in all backends).
- **Identity/commons/trust:** my_key/fingerprint(key)/sign/
  verify_claim (free to all), claim/read_claims, endorse/dispute/
  read_verdicts/trust (distinct verified voices, author excluded,
  duplicates count once, tampered records lose their voice).
  **Revocation (§23):** identity_revoke(reason) (grant identity)
  seals the identity's own revocation record; identity_revoked(key)
  is a free read of whether one stands.
- **Discovery:** list_service/unlist/discover/directory — signed
  listings, highest sequence wins, unlist withdraws.
- **The Deal:** deal_offer/accept/deliver/release/refund/
  deliver_template/status/read_deals — escrow on offer, state
  machine offered→accepted→delivered→released (refund only while
  offered), self-deals and born-expired offers refused by name,
  deadlines derived (the Clock), template delivery settles by
  derivation from fragments. **The exit (§21):** deal_expire
  (the closing testimony), deal_dispute/deal_resolve (the
  contested deal's path under the offer's pre-named rule).
- **Genologos:** scatter/assemble (grants files+identity); assembly
  of wrong fragments refused by name.
- **Files/net (interpreter-first):** read_file/write_file/stat_file
  (grant files), fetch (grant net). **list_dir(path)** (grant
  files; BUILDABLE item 6, adoption G5): the sorted entry names
  of one directory, sealed as a data-bearing power receipt like
  read_file's and replayed from record.
- **STRATA bindings (interpreter-only; the JS backend does
  not carry them and the native/WASM backends refuse them by
  name):** strata_put/append/get/read/verify/ask (grant
  strata) — data planes and whole-store verify over a NAMED
  store under the strata root. **The anchor surface (BUILDABLE
  item 6, adoption G7):** `strata_anchor_export(name)` returns
  the store's signed head statement {signer, entries,
  signed_through, head, exported_at, sig};
  `strata_anchor_check(name, stmt, pubkey_hex)` judges a
  statement against the LIVE store it describes and returns
  {ok, code, signer, signed_through[, live_entries]} with
  STRATA's own failure codes (SIGNER_UNEXPECTED,
  SIGNATURE_INVALID, STORE_SHRANK, HEAD_DISAGREES_WITH_ANCHOR,
  AGREES); `strata_anchor_pubkey(name)` returns the store
  signer's public-key hex. All three are judged by STRATA's
  own bindings/replication.py — the interpreter reimplements
  no part of the anchor mathematics — and seal data-bearing
  power receipts replayed from record. The verdict's
  anchor_age_s is deliberately not carried: a wall-clock
  reading, not a judgment.
- **Pure text/hash/argv builtins (BUILDABLE item 6):**
  `sha256(text)` (adoption G4) — the SHA-256 hex of the text's
  UTF-8 bytes; `ord(text)` / `chr(number)` (adoption G10) — the
  one-character code pair (ord of anything but exactly one
  character faults by name); `program_args()` /
  `program_name()` (adoption G8) — the run's own invocation:
  the arguments after the program path (after `--` when the
  separator is used) and the program path as invoked. All four
  are pure: no grant, no receipt. Carried by the interpreter
  and the JS backend with identical chains; the native and
  WASM backends refuse each BY NAME at compile time (their
  standing refusal for builtins outside their subsets).
  Replay note: a run that read program_args() replays only
  under the same invocation — `eri3 replay prog receipts --
  <args>` re-supplies them; program_name() under replay is
  the replayed program's path as invoked.
- **Serve/net/channels:** serve(port, handler[, limit]) (grant
  serve; handler takes one request record), http_fetch (grant net;
  options record: method/headers/body/timeout_ms/tls_trust/follow —
  invalid options fault pre-run where literal), ws_connect/ws_send/
  ws_receive/ws_close (channels: live, present-tense, budget net per
  message). **Backend position (updated by buildable item 3,
  2026-12-22; §12 D-native-completeness-3): the native backend
  carries `serve` and the `ws_*` channel verbs with identical
  behaviour and identical chains (corpus cases 37/38 AGREE); the
  JS backend still refuses them BY NAME at compile time rather
  than mis-run them.** Two network verbs stay refused by name on
  every compiled backend, on the same line: granted `http_fetch`/
  `fetch` and `ws_exchange` — their receipt data seals wall-clock
  milliseconds, so no compiled run can reproduce another run's
  chain, and a by-name refusal is the conforming outcome.
  A compiled program that needs a network reach today takes it
  as a **host contract under §14** — the host declares an
  `http_fetch`-shaped function in its manifest and supplies a
  synchronous implementation; the program runs under
  `grant host` with host receipts, not under `grant net` with
  net receipts. That route is proven (proofs/
  prove_host_net_route.py, BUILDABLE item 1e); it does not make
  `std/http` itself compile, and no compiled form of the `net`
  builtin is claimed.
- **Tensor/ops:** tensor/zeros/ones/eye/tensor_range, elementwise
  + − * / with the stated broadcast rule (trailing-axis alignment,
  equal-or-1, missing leading dim = 1; `%` is NOT a tensor op),
  dot/matmul/matmul_fast/matvec, transpose/reshape/tslice/tstack,
  tsum/tmean/tshape/tsize/tat/tset/tlist, conv1d/conv2d, fft/ifft/
  rfft, tsolve/tdet/tinv (one LU family), trand (pure function of
  shape+seed, identical in every backend), tsave/tload (.npy,
  byte-compatible with NumPy). Shapes are vows: literal mismatches
  fault pre-run (kind `tensor-shape`); runtime mismatches fault by
  name. Element budgets: `budget tensor N` judged before allocating.
- **ML/autograd:** relu/sigmoid/tanh/softmax/tlog/cross_entropy/
  tmse, gradients(loss, [params]) (reverse mode over the recorded
  graph; a loss depending on an op with no backward rule faults
  GRADIENT REFUSED), sgd_step, adam_state/adam_step (a forged state
  record faults by name).
- **Lazy / render-on-observation:** `lazy expr` and
  `tabulate(n, f)` produce values rendered on FIRST observation,
  once, however often observed; an unobserved lazy power never
  fires; self-observation faults LAZY LOOP. Observation order is
  operand order (both operands evaluated, then rendered).
- **DOM/UI & frontend:** dom_* verbs drive the page machine; the
  page and the interpreter are the same machine (same states, same
  refusals, same chain head). UI event wiring faults are kind `ui`.
- **The testified hand (§15):** `hand_run(argv[, cwd[, stdin]])`
  runs one command synchronously under a declared policy
  (grant hand; budget hand per call); `hand_spawn` is excluded
  by name (§15). The optional stdin path and the `hand timeout`
  policy declaration are BUILDABLE item 6 (adoption G1), §15.
- **The testified engine bridge (§16):**
  `bridge_run(engine, argv, inputs, outputs)` conducts one
  declared external engine artifact under a declared policy
  (grant bridge; budget bridge per call); inputs/outputs are
  hashed into the testimony (engine identity = the artifact's
  SHA-256).
- **Host bridge / FFI (§14):** `host_call(name, args...)` calls a
  function the HOST declared in a manifest and registered
  out-of-band (grant host; budget host per call). Eri invents no
  implementation.
- **Graph form (§11).**

## 10. Checker (eri4.py) vs runtime — who enforces what
Checker (`check [--json]`) NEVER executes powers: side-effect
builtins are inert in check mode (shaped like the real thing,
touching nothing — a check can never move money or publish).
It enforces PRE-RUN, as JSON faults `{kind, message}` with kinds:
syntax · io · wrong-tool · module · name (undefined, with
did-you-mean) · arity · grant (use before/without grant, grant
order) · budget (static bound proofs) · vow (violations provable
inside the declared solver fragments only — §10.1
`linear-integer-arithmetic-v1` and §10.2 `presburger-modulo-v1`;
everything outside them is NOT_JUDGED, never judged by
implication) · shape · tensor-shape · retain (literal rules) · net
(http_fetch/ws literal options) · dom · ui · resident · deadline ·
parallel (§13: refused-in-branch constructs by name, and the
literal budget-partition proof) · bridge (§16: declared engines
judged by name, excerpt range, engines-without-root).
The runtime enforces EVERYTHING dynamically regardless of the
checker's verdict: vows, shapes, budgets, grants, retain rules,
tensor shapes, deal states. A checker pass is evidence, not a
discharge. **Import-time execution, named (credibility program
item 5):** a module's `example` blocks execute when the module
is imported, at run time, under the IMPORTING program's grants —
that is the §10 design (a module proves itself at import), and
no surface may report it as inert. The run's chain seals a
`module` entry at the import point, before any example power,
naming the module and the fact; `check` stays physically inert
(its example judgements run on shaped dummies) but its verdict
carries an `import_time_examples` disclosure naming every
imported module whose examples will execute live powers at
import, with the powers used. Examples run under `check` (their `check` assertions
judge the program); a module whose examples fail is MODULE REFUSED
at import in checker, interpreter, and compiled program alike.
Modules hold definitions only (fn/shape/let/example/import) —
anything else is MODULE REFUSED.

**The examples contract, stated exactly (REPAIR-001, P1-B).**
A program's OWN `example` blocks are judged by the checker and
by nothing else: plain `eri run` skips them by design, so a
program whose examples fail RUNS under plain `run` — examples
are the check gate's law, not the runner's, and any wording
that reads otherwise is wrong. (Module examples are the
exception above: they execute at import in every mode, and a
failure is MODULE REFUSED before the program proceeds.) The
checked run binds the gate to the run: `eri run --checked`
first runs the full check gate on the exact source; on any
fault the program does not run (`CHECKED RUN REFUSED`, the
faults named); on a pass, the run proceeds and its genesis
`bindings.check` seals the verdict — `{verdict: "pass",
examples, checks, source_sha256, deps}` — the same source and
dependency digests the bindings themselves carry, so the
testimony states what was checked and on what. `--checked`
changes nothing else about the run.

**Skipped flow and flow-dependent lets (G9, BUILDABLE item 1a,
2026-12-22).** The checker's execution phase runs definitions
and examples only; the main flow is skipped, by design above.
A top-level `let` whose inputs a skipped statement may have
written (assignment, index-assignment, a loop variable, a let
inside the flow, or a `push` mutation — transitively through
the global reads/writes of any program function it calls) is
therefore **not judged by the checker**: semantically it is
part of the main flow, and judging it against the pre-flow
environment faulted programs the interpreter runs clean (the
interpreter is normative). Its binding is deferred, and the
deferral is **named** — in the text verdict (a `note:` line
listing the deferred lets/examples) and in the JSON verdict
(a `deferred` object with the reason). An example that faults
while depending on a deferred name is likewise not judged
(its counters are rolled back) and named the same way. Every
other let and example is judged exactly as before, fault and
all: flow-independent faults still fault pre-run, and names
inside a deferred let are still audited statically. The
runtime judges deferred lets when the program runs — a
checker pass over a program with deferred lets is evidence
about everything except those lets, and says so on its face.
The graph checker (`erigraph.check_program`) applies the
identical rule and prints the identical words, solver proof
lines (§10.1) included — the two check surfaces are one
checker (BUILDABLE item 1b).

### 10.1 Solver-backed proof fragment (G5, v1.32)

The checker additionally runs a **proof pass** over vows, in the
fragment declared here — declared before it was built, and the
pass judges nothing outside it. A vow outside the fragment is
reported `NOT_JUDGED` with the exclusion that caught it named;
it is never `PROVEN`.

**The fragment — linear integer arithmetic (name:
`linear-integer-arithmetic-v1`).** A vow is in-fragment when:

- every value it speaks of is an **integer**: integer literals,
  the function's own parameters (taken as integer variables),
  and — for `ensures` only — `result`;
- its formula is built from **comparisons** `== != < <= > >=`
  between linear expressions, combined with `and` / `or` / `not`
  (and the literals `true` / `false`);
- a **linear expression** is an integer literal, a parameter (or
  `result`), a sum/difference of linear expressions, a negation,
  or a product in which at least one side is a constant linear
  expression (multiplication by an integer constant);
- for `ensures`, the function **body is straight-line**: a
  sequence of `let` / plain-variable assignments whose
  right-hand sides are in-fragment linear expressions, ending in
  a single final `return` of an in-fragment linear expression —
  so `result` is a known linear expression in the parameters;
- for `ensures`, a present `requires` must itself be
  in-fragment: it is the hypothesis the `ensures` is proved
  under (a counterexample must satisfy it). A `requires` vow is
  judged on its own, over all integer parameter values.

**Excluded by name** (any one makes the vow `NOT_JUDGED`, with
the exclusion named in the proof output): division `/` and
modulo `%` in any form (including by constants — Eri's `/` is
not integer division); non-linear terms (a product of two
non-constant expressions); function calls of any kind; floats
(non-integral literals, float-valued operations); text, bool,
list and record values used as arithmetic; indexing and field
access; conditionals, loops and early/multiple returns in the
body; branches of any kind; names that are not the function's
parameters (or `result`).

**The decision procedure is Eri's own**: exact rational
Fourier–Motzkin elimination (stdlib `fractions` only) for the
rational relaxation, plus integer branching (a fractional
witness branches `x ≤ ⌊v⌋` / `x ≥ ⌊v⌋+1`, disequalities split
`<` / `>`) — no external solver, no new runtime dependency. A
bounded search that exceeds its node budget reports
`NOT_JUDGED` (reason `solver bound exceeded`), never a guess.

**Verdicts**, reported additively in `check --json` as a
`proofs` list alongside `faults` (existing fault entries and
the `ok` verdict are unchanged; a `REFUTED` vow is proof output
only and does not become a fault):

- `PROVEN` — the vow holds for every integer assignment in
  scope (for `ensures`: every assignment satisfying
  `requires`, with `result` the body's value). The entry names
  the fragment.
- `REFUTED` — with a concrete **counterexample**: actual
  integer values for the parameters (and the `result` value
  the body produces, for `ensures`) that break the vow. Every
  counterexample in the proof corpus is executed against the
  runtime and must break the vow there (`VOW BROKEN`).
- `NOT_JUDGED` — out of fragment, or beyond the solver bound;
  the reason names the exclusion or the bound.

**Principled boundary (unchanged from §4):** a proof never
discharges a runtime vow. A `PROVEN` vow is still judged on
every call at runtime and still seals its receipt; the
runtime is untouched by this pass. The self-hosted checker
(`selfhost/`) carries this fragment (the item-3 port, proven at
parity — see §10.2's boundary note and the ledger's Buildable
item 3 record). An earlier draft of this paragraph called its
absence a named residue; that residue is CLOSED, and this
sentence is corrected so the record does not contradict itself
(credibility program item 10, P-6).

### 10.2 Second solver fragment — Presburger modulo (Buildable item 5)

Declared here **before** it was built, in the §10.1 manner:
the pass judges nothing outside the fragments declared in
§10.1 and this section, and this section adds **exactly one**
new fragment. The §10.1 fragment is unchanged; a vow that
uses no modulo term is still judged (and named) under
`linear-integer-arithmetic-v1` exactly as before.

**The fragment — Presburger modulo / divisibility (name:
`presburger-modulo-v1`).** A vow is in this fragment when it
is in the §10.1 fragment except that **modulo terms** may
appear wherever a linear expression may appear (in the vow
formula, in the `requires` hypothesis, and in the
straight-line body's right-hand sides and final `return`):

- a **modulo term** is `L % k`, where `L` is itself a linear
  expression possibly containing modulo terms (nesting is
  allowed), and `k` is a **positive integer literal**
  (`k ≥ 1`). Divisibility is expressed in this fragment as
  `L % k == 0`; parity, rounding-bucket and remainder-window
  vows are its natural citizens.
- the term's meaning is the runtime's: Eri's `%` is the host
  (Python) remainder, so for `k > 0` the value of `L % k`
  lies in `0 … k-1` for **every** integer `L`, positive or
  negative (e.g. `-3 % 2 == 1`). The fragment speaks only of
  integer values, as §10.1 does.

**Excluded by name** (any one makes the vow `NOT_JUDGED`
under this fragment's name, with the exclusion named):
modulo by a non-literal, a variable, zero or a negative
divisor; division `/` in any form (unchanged from §10.1);
every §10.1 exclusion otherwise (non-linear terms — a
product of two modulo terms is non-linear —, calls, floats,
text/bool/list/record arithmetic, indexing, branches, loops,
early/multiple returns, names outside the parameters).

**The decision procedure is Eri's own** (no external solver,
no new runtime dependency): each modulo term `L % k` is
replaced by a fresh remainder variable `m` together with a
fresh quotient variable `q` and the defining constraints
`L = k·q + m` and `0 ≤ m ≤ k-1` — the Presburger encoding,
which is exact for the runtime's remainder convention at
positive `k`. The proof then **case-splits on the
remainders**: each `m` is pinned to each of its `k` values
in turn (a quotient variable appears in exactly one
defining equality, so with the remainders pinned the
remaining system is the §10.1 class; the split is also what
keeps the search terminating on tight remainder windows,
where branching on a single linked variable descends
forever). The assignment count (the product of the
divisors) is capped at 1024. Each case is decided by the
§10.1 procedure (exact rational Fourier–Motzkin, gcd
equality elimination, integer branching), with one
strengthening that §10.1's procedure also gained with this
item: **gcd tightening** of integer rows (the Omega test's
inequality tightening — a row whose coefficients share
`g > 1` is tightened and divided by `g`; a disequality
whose constant is not divisible by `g` is always true).
Everything runs under the same node budget; exceeding any
bound reports `NOT_JUDGED` (reason `solver bound
exceeded`), never a guess.

**Verdicts** are §10.1's, with the entry's `fragment` field
naming `presburger-modulo-v1` when the judged material (vow,
hypothesis or body) contains a modulo term, and
`linear-integer-arithmetic-v1` otherwise. A `REFUTED`
counterexample names parameter values (and `result`, for
`ensures`) only — the auxiliary quotient/remainder values
are the solver's internal witnesses, uniquely determined by
the parameters, and every counterexample is executed against
the runtime in the proof corpus and must break the vow
there.

**Principled boundary (restated for this fragment):** the
solver is a pre-run proof for its fragment, **never a
waiver**. Vows remain runtime obligations regardless: a
`PROVEN` vow is still judged on every call at runtime and
still seals its receipt; the runtime is untouched by this
pass. The self-hosted checker (`selfhost/eri_check.ola`)
carries this fragment with the same encoding, so its proof
lines name the same fragment and verdicts as eri4's on the
parity corpus (see BUILDABLE-ITEM5-REPORT.md).

## 11. Canonical forms
- Number formatting (print, `+` concatenation, join, receipt
  details, receipt data): ONE canonical rule, the interpreter's.
  Integers print plain, in full digits at any magnitude. A float
  whose value is integral prints as that exact integer, in full
  digits (never an exponent form). Any other float prints in
  Python-repr form: shortest round-trip digits, fixed notation
  for 1e-4 ≤ |x| < 1e16, scientific notation outside that range,
  the exponent signed and padded to two digits (`1e-07`,
  `1.5e-05`, `1234567890123456.5`). Every formatting path in every
  backend routes through the one canonical formatter (in compiled
  JS, `__fmtNum`, reached via `__fmt`; in native code, `__fmt_num`
  — brought to this same rule by Eri improvements item 3, §12).
  **Eri improvements item 2
  (gap G-float-threshold, §12): JS moved to this rule** — its
  native `String(number)` switches at 1e21 / 1e-6 and is not the
  language's rule in any range; the interpreter did not move, so
  no sealed interpreter receipt detail changed.
- Graph form (erigraph, v1.29): a program as a canonical sealed
  graph — nodes for operations/vows/grants/shapes/declarations,
  edges naming each child's role; canonical bytes = one JSON object
  (sorted keys, tight separators, ASCII), node ids in deterministic
  pre-order; comments/formatting/parenthesization erased, every
  name/literal/operator/order/vow/grant preserved (ints and floats
  distinct; floats as exact hex). Seal = SHA-256 digest + Ed25519
  signature by the AUTHOR over `ola-graph-v1|<digest>`; a broken
  seal is GRAPH SEAL BROKEN, judged before checking or running.
  A graph renders back to runnable canonical text; re-graphing a
  rendering yields the identical graph. Source positions are NOT
  carried (honest loss).

## 12. Divergences found by the conformance corpus — rulings
Corpus: `conformance/` (50 cases, fixed test identity, pinned
stores; the corpus stood at 46 when §12's first rulings were
written and grew by cases 47–50 — the historical run records
below keep their own counts).
- **D-depth (engines bounded call recursion by their HOST's
  stack, so the same program faulted at different depths —
  or not at all — per engine; found by the due-diligence
  differential campaign, 2026-12-23):** the LANGUAGE's bound
  is **160 Eri calls**, enforced by an explicit counter in
  every engine (interpreter, VM, JS, native, WASM), faulting
  identically: `STACK BROKEN: the program exceeded Eri's
  call depth limit of 160 …`. 160 is the largest bound every
  engine's lightest shape was measured to honour (≈163–164).
  Receipt-sealing recursive programs and pathological
  expression nesting remain host-shaped residues, named.
  Ruled and closed by the credibility program (item 1),
  2026-12-24.
- **D-bigint-range (compiled backends' doubles silently
  rounded integers past 2^53; the campaign's bigint family):**
  JS now carries exact integers (BigInt-backed) — identical,
  no residue. Native (and WASM, whose numbers are also
  doubles): a literal a double cannot carry EXACTLY is
  refused by name at compile time, and arithmetic that
  PROVABLY leaves the exact range (static interval proof)
  is refused by name at compile time; the data-dependent
  residue — a value that only at run time grows past exact
  range — remains the backends' disclosed double semantics
  (D-17's standing position). Ruled and closed to that
  standard by the credibility program (item 1), 2026-12-24.
- **D-retain (JS ignored an invalid retain rule; ran clean):**
  spec takes the INTERPRETER's side — the rule is a judgement, not
  a segmentation detail. FIXED in eric.py (`__retainVal`).
- **D-divzero (JS `/` and `%` by zero returned inf/NaN, rc 0):**
  spec takes the INTERPRETER's side — ARITHMETIC FAULT is the
  language's word. FIXED in eric.py (`__tBinop`/`__tMod`).
- **D-float (JS printed `1e-7` for interp's `1e-07`):** spec takes
  the INTERPRETER's (Python-repr) side. FIXED for the exponent
  digits in `__fmt`; the fixed↔exponent threshold residue was
  **G-float-threshold** — **CLOSED by Eri improvements item 2**:
  JS's native thresholds (scientific at 1e21, fixed down to 1e-6)
  were replaced wholesale by the interpreter's rule (§11) in the
  one canonical formatter `__fmtNum`; both switch points moved
  (1e16 on the large side, 1e-4 on the small side — the small
  side diverged too: JS printed `0.00001` where the interpreter
  prints `1e-05`). Corpus cases 44–46 pin both thresholds, both
  signs, integral floats at/above them, concatenation, join, and
  a power receipt whose detail carries numbers on both sides.
- **D-serve / D-channel / D-httpfetch (JS refuses at compile time;
  interpreter runs or faults at runtime):** NOT divergences — the
  spec's standing rule (§9): these verbs are interpreter-only and a
  compile-time refusal BY NAME is the conforming JS outcome. The
  corpus scores them as conforming refusals.
- **D-syntax (both backends refuse a syntax error pre-run, exit
  nonzero, host-shaped wording differs):** conforming; fault-name
  comparison applies to runtime faults, syntax wording is the
  host parser's in both backends.
- **Native (erin.py) — corpus run (Eri improvements item 3):**
  the native backend was run through all 46 cases
  (`conformance/run_conformance.py --backend native`, artifact
  `conformance/native-results.json`). Verdict: **22 AGREE**
  (rc/stdout/fault/head identical, incl. case 41 under D-syntax),
  **24 REFUSE BY NAME AS DESIGNED**, **0 DIVERGE**. The refusal
  set is erin's standing position (its header + codegen): every
  power/shed builtin (`pay`, `issue`, `transfer`, `my_key`,
  `claim`, `list_service`, `deal_offer`, `write_file`,
  `scatter`, `serve`, `halt`, …), `http_fetch` and the `ws_*`
  channels by their special refusals, `atomic`, `import`,
  `lazy`/`tabulate`, `retain`, and budgets on powers (only
  `budget tensor` is carried); case 18 (undefined name) is also
  a by-name compile refusal, as the checker refuses it pre-run.
- **D-native-completeness (GAP G7, 2026-12-21):** the safe
  subset of the standing refusals moved into erin.py, family by
  family, each held to the same byte-equality gate. New corpus
  verdict: **38 AGREE, 8 REFUSE BY NAME, 0 DIVERGE**. Moved:
  grants as runtime state (a grant outside the top level is
  GRANT BROKEN at its position) and budgets on powers
  (`budget money`/`files`/… under the one `_spend` rule);
  `pay` (no store in any backend); `atomic` over exactly the
  state native powers touch — budget charges, written files,
  store publications — via a fault-catching frame (receipts
  are never rolled back; a `return` leaving the block seals
  nothing, as the interpreter); files (`read_file`/`write_file`/
  `stat_file`, data-bearing receipts); identity (`my_key`/
  `fingerprint`/`sign`/`verify_claim` — the verify side is
  §-exact `checkvalid`, S < L judged, over the existing RFC
  8032 port); commons `claim`/`read_claims` and `halt`
  (signed records in the pinned stores, verify-on-read);
  the money ledger (`issue`/`transfer`/`balance`/`balance_of`,
  balances derived by verifying every record — a ledger
  holding deal-family records is refused BY NAME at runtime
  rather than mis-derived, the deal book not being carried);
  scalar `lazy` over global captures only (a lazy capturing a
  function local is refused by name — a frame's slots die with
  the frame, a promise may outlive it; `tabulate` still needs
  first-class function values and stays refused); the
  CAPABILITY DENIED judgement for `http_fetch`/`fetch` in a
  program granting `net` nowhere (the granted form stays
  refused by name); and the RETAIN BROKEN judgement for an
  invalid *literal* retain rule, at its statement, in the
  shared words (segmentation itself — case 26 — stays the
  interpreter's). Still refused by name, on the record in
  GAP-G7-REPORT.md: 18 (dynamic name resolution is a language
  position, not a subset), 26 (retain segmentation), 32 (the
  Deal), 33 (discovery), 34 (genologos), 35 (import — blocked
  by evidence: the interpreter itself currently diverges from
  the recorded expected head for this case, because
  `std/lists.ola` gained a vowed `chunk` after expected.json
  was recorded; re-recording is a separate ruling), 37 (serve)
  and 38 (channels) — live resources, interpreter-only under
  §9 as before.
  Two divergences were found and both were small/safe fixes in
  erin.py, so **no D-native-\* gap entries exist**:
  **D-native-float** — C `%g` printed `1e+20`/`1e+21` for
  integral floats above 9e18 where §11 requires full digits;
  FIXED by rewriting `__fmt_num` as the canonical formatter
  (integral doubles print their exact integer in full digits;
  non-integral values follow the §11 thresholds), proven by
  corpus cases 39/44/45 and a 323-double fuzz against the
  interpreter's formatter with 0 mismatches. **D-native-divzero**
  — native died with a bare `division by zero` where the fault
  name is ARITHMETIC FAULT; FIXED (the `/` and `%` zero paths
  now die with the interpreter's exact ARITHMETIC FAULT
  wording), case 36. A third form-only fix: a syntax error
  reached erin's caller as a host traceback; erin now reports
  it as a named compile refusal (SPEC §3), case 41. Case 46's
  pay-receipt float detail cannot be exercised natively (pay
  is in the refusal set); the native receipt-detail number
  path is proven instead by a vow-failure detail carrying
  1e20 in full digits (see the ledger, item 3).
- **Structured concurrency (§13, gap G3):** at G3's landing
  the native (erin) and WASM (eriw) backends refused
  `parallel` BY NAME at compile time; the interpreter carried
  it fully and the JS compiler carried it with the same
  deterministic merge. **Superseded 2026-12-22** by
  D-native-completeness-2 and D-wasm-completeness below: both
  backends now carry `parallel` with byte-identical chains —
  corpus cases 47–50 AGREE on all four backends.
- **D-native-completeness-2 (Workstream 1a, 2026-12-22):**
  the remaining safe refusals moved into erin.py under the
  same byte-equality gate. New corpus verdict: **48 AGREE,
  2 REFUSE BY NAME, 0 DIVERGE** (artifact
  `conformance/native-results.json`). Moved: `parallel`
  (§13, cases 47–50); `import` (35 — the G7 "blocked by
  evidence" note is superseded: the interpreter's own
  behavior for this case changed when `std/math` grew, the
  expected head was re-recorded 8a8fa992… → 4765eedf…
  against the interpreter and documented in
  BETTER-W1C-REPORT.md, and native matches it); genologos
  (34); discovery (33); the Deal family (32 — escrow-aware
  balance derivation, replacing the G7 runtime refusal of
  ledgers holding deal records); `retain` (26 — the one-shot
  legacy receipts form; live segmentation remains the
  interpreter's); undefined-name (18 — a poison-value
  dynamic fault in the interpreter's words, replacing the
  G7 compile-time refusal, which was itself a language
  position and is now recorded as changed by this ruling).
  The only remaining native refusals are cases 37 (`serve`)
  and 38 (channels) — live resources, interpreter-only under
  §9, the standing position unchanged. Memory proof: the
  widest native binary (case 35) peaks at 7.3 MB RSS.
- **D-native-completeness-3 (Buildable item 3, 2026-12-22):**
  the last two native refusals moved into erin.py under the
  same byte-equality gate. New corpus verdict: **50 AGREE,
  0 REFUSE BY NAME, 0 DIVERGE** (artifact
  `conformance/native-results.json`). Moved: `serve` (37) —
  POSIX sockets under the interpreter's exact judgement
  order, receipts flushed mid-flight after the listening
  entry and after every request, SIGTERM/SIGINT a clean
  ending — and the `ws_*` channel verbs (38) — connect (with
  TLS via OpenSSL where the build has it; a build without
  OpenSSL refuses wss by name at connect time), send,
  receive (ping→pong, fragmentation, close facts), close;
  a channel is a distinct value kind (prints
  `<channel #N url (open|closed)>`, identity equality).
  Proofs: `proofs/prove_serve_native.py` (answer battery,
  budget cap, taken port, argument battery, mid-flight
  flush, the 501 page for unknown methods, byte-equal
  chains throughout) and `proofs/prove_ws_native.py`
  (scripted-peer conversation, close/ping/fragment/timeout
  facts, judgement battery, 200 KB echo, byte-equal chains).
  Standing positions taken by name in this move:
  (i) **serve with a `retain` rule in force is refused by
  name on native** — testimony segmentation is a
  serving-run discipline the native backend does not carry
  (the interpreter carries it); a `retain` declared after
  the serve call is unaffected, matching the interpreter's
  engagement point. (ii) Native serve accepts
  **sequentially** where the interpreter threads; responses
  and chains are identical, concurrency of service is not
  part of the testimony. (iii) On handler responses the
  `Server`/`Date` headers are omitted (library furniture,
  the KERNEL row #20 precedent); the 501 page for an unknown
  method reproduces them. (iv) A malformed request line
  closes the connection silently on native; the
  interpreter's library answers 400 with its own page — the
  difference is outside the testimony and outside the
  handler contract. Named residues: verbs that treat a
  channel as data (len/keys/index/JSON) read it as an empty
  record where the interpreter faults — confined to programs
  that misuse a channel value; a handler fault from a zero
  written `0.0` reads in the integral words (the raw-word
  channel distinguishes integral values, not spellings).
  What native still refuses by name, unchanged: granted
  `http_fetch`/`fetch` and `ws_exchange` (wall-clock
  milliseconds sealed in their receipt data — no run can
  reproduce another's chain), `sync`, `tabulate`, examples
  in compiled form, check-mode execution, and `host_call`
  (the host contract is the interpreter's surface; §14).
  The native backend's refusal set is now exactly the
  verbs whose testimony cannot be reproduced by
  construction, plus the §14 host surface.
- **D-native-stdports (Polish WS1, 2026-12-23):** the two
  Eri-written stdlib modules the benchmarks exercise —
  std/text and std/regex — gained native C ports inside
  erin.py's codegen (the t7_strings debt: the Eri bodies
  raced CPython's C text machinery and lost). A port is not
  a second implementation of the module: the codegen emits,
  at the head of the compiled Eri body of a ported function
  (after its requires check, which stays the Eri one), a
  tag-guarded jump to the C port; any argument outside the
  guard falls through to the compiled Eri body, which
  remains in the binary as the fallback. Provenance is by
  fn-tuple identity — the port fires only when the function
  being emitted IS the stdlib module's own definition, so a
  user module shadowing a stdlib name can never inherit one.
  Ports carry no ensures (a ported function with an ensures
  block is never ported). Ported: the std/text shelf
  (is_space, slice, trim family, shout, whisper,
  starts/ends_with, replace, repeat, pad_left/right,
  index_of, contains, count, lines, words, slug, title,
  _is_slug_char) and the std/regex shelf (search, test,
  match, full_match, find_all, split, replace) — the regex
  engine is the Eri parser/matcher transcribed (outcome
  enumeration, greediest count first), and a malformed
  pattern dies with _fail's own composed VOW BROKEN text.
  Admission evidence: `proofs/prove_native_text.py` — a
  seeded differential corpus (3000+ shelf results incl. the
  five parser fault messages and the fallback law) with
  byte-identical stdout and identical chain heads;
  bench7 A/B against the v2.4 compiler — t7_strings
  0.163s → 0.011s interleaved, every other task's stdout,
  chain head and signature file identical; conformance
  native unchanged at 50 AGREE / 0 REFUSE / 0 DIVERGE.
  Named residues: (i) matcher/parser recursion depth is the
  C stack's, larger than the interpreter's Python stack —
  pathological pattern nesting faults STACK BROKEN at
  different depths (the native backend's standing recursion
  position, not a semantic difference); (ii) `{n,m}`
  quantifier values clamp at 2,000,000,000 — beyond any
  feasible repetition count, so no feasible run can observe
  it; (iii) FOUND, pre-existing, not caused by the ports:
  a fractional string index (e.g. text.slice with a
  fractional start, which makes the loop index fractional)
  faults in the interpreter and truncates in the compiled
  body — the v2.4 compiler's binary is byte-identical to
  the new one on the probe program; the item is recorded
  here for a future ruling, untouched by this work.
- **D-wasm-completeness (Workstream 1b, 2026-12-22):** the
  WASM backend (eriw) was carried through the same gate. New
  corpus verdict: **37 AGREE, 13 REFUSE BY NAME,
  0 DIVERGE** (artifact `conformance/wasm-results.json`).
  Moved: the pay family (09–12, 46), the denied-path
  judgement (43), the literal retain judgement (27), `lazy`,
  `parallel` (47–50), undefined-name, the tensor family
  incl. autograd (digest2:xxh64 exact), and `import` (35,
  compile-time expansion, byte-equal). The 13 remaining
  refusals are recorded as the WASM TARGET's standing
  positions N1–N6 — target-level narrowings, not language
  narrowings (the language carries every one of these on the
  interpreter, JS, and native backends): **N1** `atomic`
  (no fault-catching frame exists in freestanding WASM; the
  same root means a failing module example dies in the
  underlying fault's words rather than the interpreter's
  MODULE REFUSED wrapping — folded into N1); **N2** files
  (the host filesystem is shim growth, not semantics);
  **N3** identity (signing secrets stay host-side);
  **N4** persistent stores (cases 29–34, 40); **N5** retain
  segmentation; **N6** `serve`/channels (the §9 standing
  position). N7 (`import`) is MOOT — landed, above.

## 13. Structured concurrency (`parallel`, gap G3)

The invariant is §7's: **determinism of testimony**. The same
program over the same inputs seals the SAME chain head,
parallel or not. Any construct that cannot be made
deterministic stays out of branches BY NAME.

**Syntax.** `parallel { branch { … } branch { … } }` is an
expression (§2), with one or more branches. It is structured:
there is no `spawn`/`join` surface — branches are lexically
scoped blocks, every branch is joined before the block's
value exists, and a branch cannot outlive its block. A
branch's value is the value of its `return` (falling off the
end yields nothing); the block evaluates to the list of
branch results **in declared branch order**, never completion
order. Parallel blocks do not nest.

**Execution & merge rule.** The semantics are declared-order.
Each branch's receipts are buffered and sealed at the join in
declared branch order, each branch's receipts contiguous, so
the sealed chain is identical regardless of scheduling; the
block seals an entry receipt (`parallel block: N branches;
budget partitions: …`) before any branch receipt and a join
receipt (`parallel join: N branch results collected in
declared order`) after the last one. A branch's `print`s are
likewise buffered and emitted at the join in declared order —
stdout never interleaves by scheduling. The interpreter
executes branches sequentially in declared order under this
discipline; a future threaded engine conforms iff it produces
byte-identical testimony under the same buffering and merge.
The JS backend, being single-threaded, executes sequentially
in declared order and seals as it goes — the same chain.

**Scope.** A branch reads the enclosing scope as it stands at
block entry; its `let`s are private; assigning to a name that
belongs to an enclosing scope faults PARALLEL REFUSED (the
interpreter judges this; branches communicate only through
their return values).

**Budget partition rule.** Every declared budget's REMAINING
amount at block entry (declared limit minus what the program
has already spent) is split **equally** across the branches by
floor division; the remainder is held by the block and returns
unspent to the program. **An unspent partition does not flow
to sibling branches.** The partition is sealed in the block's
entry receipt, one clause per declared budget (`<cap> <share>
each of <remaining> remaining`). A branch whose charges pass
its partition faults `BUDGET EXCEEDED`, naming the branch and
the partition; tensor charges judge against the partition
with the tensor rule (a refused charge does not land). The
checker proves the literal case pre-run (kind `budget`): a
branch whose provable minimum charges exceed its equal share
of a literally declared budget faults before the run — the
static share is computed against the full declared limit,
which is never less than the runtime's remaining-based
partition, so the static fault is sound.

**Grants.** Branches inherit the program's grants. A branch
cannot declare grants: a `grant` inside a branch is GRANT
BROKEN, checker (kind `grant`, as for any buried grant) and
runtime alike.

**Fault rule.** A branch fault halts the whole program by the
standing rules. The receipts and prints of every branch up to
and including the faulting one are merged in declared order
(they are testimony of work actually done — a faulted run
still seals its chain, §8); later branches never run. The
fault's message names the branch: `… in branch K of parallel
block` (a fault that already names the block — a partition
fault, a refused construct — is not suffixed twice).

**Refused in branches, by name** (checker kind `parallel`
pre-run; PARALLEL REFUSED at block entry in the interpreter
and at compile time in the JS backend; the runtime also
refuses them when reached through a function called from a
branch): `serve` (a socket held open in the present tense);
`ws_connect` / `ws_send` / `ws_receive` / `ws_close` /
`ws_exchange` (live channels); `http_fetch` / `fetch` /
`probe` / `sync` (a real network reach — status and timing
are the world's); `now` (the wall clock); `halt` (publishes
to the commons) and `alert` (a host flag with a wall-clock
timestamp); `lazy` and `tabulate` (deferred observation — a
render fires at its observation point, which a branch cannot
order against its siblings); `atomic` (a rollback spanning
branches has no declared order to roll back in); `retain`
(rewrites the testimony discipline mid-run); `budget`
(partitions are declared at the block); a nested `parallel`.
Everything else — money, files, identity, the shed, tensors,
vowed functions — is carried in branches under the partition
and merge rules above.

**Backends.** Interpreter: full. JS (eric): full, same chain
heads. Native (erin) and WASM (eriw): full, same chain heads
(corpus 47–50) — carried by the everything program's
completeness workstreams, 2026-12-22 (§12,
D-native-completeness-2 / D-wasm-completeness). The
self-hosted checker (`selfhost/eri_check.ola`) does not carry
the `parallel` audit — a named residue, like the solver
(§10.1); eri4 is the checker of record for §13.

## 14. The declared host bridge — FFI (gap G6)

Eri programs run inside a host (an embedding application, a
test harness, a page). The bridge by which a program may call
OUT into that host is **declared, granted, and testified** —
there is no ambient foreign-function surface.

**Manifest (the declaration).** Host functions are declared
in a **sidecar JSON manifest**, never in source: the file
`<program>.host.json` beside the program, or a path named by
`--host-manifest` / `ERI_HOST_MANIFEST` (the explicit path
wins). A sidecar, not a source declaration, because the
manifest is the HOST's contract with the program — it must be
readable by the checker, the interpreter and the compiler
without executing or even parsing the host's code, and it
must be replaceable by the host without touching the
program's sealed source. Format: a JSON object mapping each
function name to `{"args": [<shape>, ...], "returns":
<shape>}`, with shapes from Eri's vocabulary: `number`,
`text`, `bool`, `list`, `record`, `anything`, `nothing`. A
manifest that cannot be read or is malformed declares
nothing and is itself refused (`HOST REFUSED`, by name).

**Call surface.** One builtin: `host_call("double", 21)`.
The name is the first argument — data, not syntax — so the
grammar does not grow, a user function keeps every name it
had (a user `fn host_call` shadows the bridge, as with any
builtin), and every backend validates calls in the same
form. Every call requires **`grant host`** at the top of the
program; without it the call faults `CAPABILITY DENIED`,
exactly as any other power. **The name must be a literal**
(ruling, credibility program item 5): the checker judges
host declarations BY NAME against the manifest, so a computed
name (`host_call("dou" + "ble", …)`) cannot be checked — and
what cannot be checked is not called. The checker refuses it
pre-run and the RUNTIME enforces the identical rule
(`HOST REFUSED: host_call's first argument must be a literal
host function name …`), so `eri run` alone cannot bypass the
checker's by-name discipline; checker, interpreter and
compilers agree, proven on the review's computed-name repro.

**Checker duties (eri4, kind `host` — a new fault kind,
additive: no program that never calls `host_call` can gain
or lose a verdict).** Pre-run, the checker validates EVERY
host call against the manifest: a program calling the host
with **no manifest present is refused by name**; an
**undeclared function is refused by name**; the argument
count is judged always; an argument's shape is judged where
the argument is a literal (mirroring the shape/tensor
discipline — a computed argument is the runtime's to judge);
a non-literal function name is refused, because the checker
judges declarations by name. The grant audit covers
`host_call` as it covers any gated power (kind `grant`).

**Runtime (eri3).** The interpreter re-judges everything
dynamically (manifest present, function declared, count,
argument shapes, result shape — a host that returns the
wrong shape is `HOST REFUSED` by name). Implementations are
registered **out-of-band**: `--host-module PATH` (a Python
module whose `HOST` dict, else its public callables, are the
implementations), `--host-answers PATH` (a JSON file mapping
a name to a constant result, or to `{"queue": [...]}` consumed
in call order — the testing host), or the `ERI_HOST_MODULE` /
`ERI_HOST_ANSWERS` environment equivalents. **Eri invents no
implementation**: a declared-but-unregistered function faults
`HOST REFUSED` by name at call time.

**Testimony & replay (the heart of the item).** Every host
call seals a `power` receipt whose detail is
`host <name>(<canonical arguments>) -> sha256:<hash>`, the
hash over the result's canonical form, and whose `data`
carries **the result itself** (canonical JSON, sorted keys —
§7's data discipline). **Position on size and privacy:**
testimony is the record of what the program did, and a host
call is something the program did; the result is therefore
recorded whole, exactly as a fetched body or a read file
already is. A host result too large or too secret to testify
does not belong behind `host_call` — the host should return
a reference (a name, an id) instead, and the reference is
what gets testified. **Replay runs from the recorded
answers**: replaying a run with host calls reproduces it
EXACTLY (same chain head) with **no manifest, no host table
and no host registered** — the receipt queue is the only
host a replay has.

**Budgets.** Each host call charges **1 against
`budget host`** when one is declared (`_spend`'s rule, so
crossing faults `BUDGET EXCEEDED` naming the declared
budget). With no `budget host` declared the call is
uncharged but receipted — the standing rule for powers
(budgets bound only what they declare), chosen over a
required budget because a manifest already bounds WHAT may
be called; the budget bounds HOW OFTEN, and that is the
program author's declaration to make or omit.

**Concurrency.** Host calls are **refused inside `parallel`
branches, by name** (`PARALLEL REFUSED`, checker kind
`parallel`, §13's precedent): a live host is the world — its
answers can depend on when the branch runs — and §13 admits
into branches only what the merge discipline can make
deterministic. (A host call's ANSWER is testimony-replayable,
but its live invocation is not schedulable testimony.)

**Backends.** Interpreter: full. JS (eric): full, same chain
heads — the compiler reads the same manifest and embeds the
DECLARATIONS (never implementations); a program calling
`host_call` with no manifest is refused by name at compile
time; at run time implementations come from the embedding
host as `globalThis.__ERI_HOST__` or the module named by
`ERI_HOST_JS`, and a call with no host object, or an object
missing the named function, faults `HOST REFUSED` by name
at the call. **The JS bridge is synchronous** (a host call's
result is sealed into the receipt chain at the call, in
program order): a JS host function returning a Promise
faults `HOST REFUSED` by name at the call — it is never
sealed as an empty record (BUILDABLE item 1e, 2026-12-22).
Native (erin) and WASM (eriw): **refuse
`host_call` by name at compile time** — neither subset has a
host bridge to declare against. Graph form (erigraph):
**refuses `host_call` by name** — the graph carries the
program, not its host manifest, so it will not encode a call
whose declaration it does not hold. Check mode: `host_call`
is inert like every power (shaped dummy of the declared
return shape, touching nothing, sealing nothing). The
self-hosted checker does not carry the host audit — a named
residue, like the solver (§10.1) and §13; eri4 is the
checker of record for §14.

Proof: `proofs/prove_ffi.py` (interpreter run + receipts,
checker refusals by name, unregistered refusal, replay with
the host removed, compiled parity + hostless fault, budget,
branch and backend refusals).

## 15. The testified hand (Workstream 6, 2026-12-22)

Eri gains the powers it otherwise refuses — running commands,
wider filesystem action, process execution — **only in testified
form**, on the pattern §14 proves. The fence moves from "can't
touch the world" to "can touch anything it can testify about";
untestified action remains refused, by name, forever.

**Standing statement (normative): testimony proves an action
happened as recorded; it does not make the action safe; the
grant is the safety decision.**

**Grant.** Every hand call requires **`grant hand`** at the top
of the program; absent, it faults `CAPABILITY DENIED` (runtime)
and is a checker fault (kind `grant`) pre-run. New checker fault
kind **`hand`** (additive: no program that never uses a hand
verb can gain or lose a verdict) and new fault name
**`HAND REFUSED`**.

**Verbs.** One verb is offered: **`hand_run(argv[, cwd])`** —
argv a non-empty list of text (the exact argv is testified, so
it must be data), cwd an optional text working directory. It
runs the command synchronously, with no shell, and returns the
fact record `{exit, stdout, stderr, ok}` (`ok` is `exit == 0`).
A non-zero exit is a FACT, not a fault — the command ran and
testified its failure. **`hand_spawn` is EXCLUDED BY NAME:**
detached/async spawn has no completion moment at which its
exit and output can be testified, so the hand offers no spawn
surface at all; any use of `hand_spawn` is refused by name by
the checker (kind `hand`) and by the runtime (`HAND REFUSED`).
This exclusion is a ruling proposal recorded here for the
coordinator/owner; the synchronous core is the whole hand v1.

**Policy (declared in-program).** Bounds live first in the
program, as declarations in the grant/budget/retain family —
the new statement keyword is `hand`:

```
grant hand
budget hand 10
hand root "root"          # exactly the subtree the hand may touch
hand allow "echo"         # repeatable: command NAMES, never paths
hand allow "cat"
hand excerpt 5            # optional, whole 0..200, default 0
let r = hand_run(["cat", "data.txt"])
```

A `hand` declaration belongs at the top level; a buried one
declares nothing and faults by name. The command name
(argv[0]) must be in the allow list and must contain no path
separator. The working directory defaults to the root; a
relative cwd resolves inside the declared root. Every
path-shaped argv token (one containing `/`, or `.`/`..`)
resolves — relative to the cwd — inside the effective root.
Anything outside is refused **by name before anything
executes**; a refusal is a verdict, never a partial execution.

**Host ceiling (narrows only).** The host may set
`ERI_HAND_ROOT` and/or `ERI_HAND_ALLOW` (comma-separated
command names). The effective policy is the **intersection**:
the effective root is whichever of the program root and the
ceiling root contains the other (disjoint roots refuse); the
effective allow list is the program's list ∩ the ceiling's.
A ceiling can only narrow, never widen, and a refusal names
the layer that refused — `program policy` or `host ceiling` —
in the fault text.

**Budgets.** Each hand call charges **1 against
`budget hand`** when declared, under `_spend`'s rule (crossing
faults `BUDGET EXCEEDED` naming the declared budget); with no
budget declared the call is uncharged but receipted (§14's
standing rule).

**Stdin and duration (BUILDABLE item 6, adoption G1).** Two
additions, both additive — a program that uses neither seals
byte-identical testimony to before:

- `hand_run(argv, cwd, stdin_path)` — the optional third
  argument names ONE stdin source: a path resolved (relative
  to the working directory) inside the effective root, read
  BEFORE anything executes (an outside or unreadable source
  refuses by name, nothing executed). The content is fed to
  the command's stdin; its SHA-256 joins the receipt detail
  (`stdin=sha256:<hash>`, present only when a source was
  given) and the content + path + hash ride in the receipt
  `data` (`stdin`, `stdin_path`, `stdin_sha256`) for replay,
  which re-derives and re-checks them exactly like stdout's.
- `hand timeout <seconds>` — a policy declaration in the
  hand family: a whole number 1..600 bounding every hand
  call's execution; the standing default is 10. A command
  that outlives its bound is killed by the host and the call
  faults HAND REFUSED naming the failure (a timed-out command
  has no exit to testify, so it seals nothing — the same
  position as a command that cannot start).

**Backends for the G1 additions:** interpreter full; JS full
(the compiled runtime reads and hashes the source itself and
hands content + bound to the host table as
`hand_run(argv, cwd, stdin, timeout_s)` — tables written to
the old two-argument contract simply ignore them, and a
program that uses neither seals identical chains as before);
**native refuses both by name** (a `hand timeout` declaration
dies HAND REFUSED at the declaration; a three-argument
hand_run dies HAND REFUSED at the call — the native hand
keeps the standing 10-second, stdin-less contract); WASM
refuses the hand entire, as before. The self-hosted checker
does not carry the timeout/stdin audit (eri4 does); named
residue, in the position of its other named residues.

**Receipts (in full).** Every hand call seals a `power`
receipt. Its **detail** is
`hand run argv=<canonical JSON argv> cwd=<resolved cwd> exit=<n> stdout=sha256:<hash> stderr=sha256:<hash> excerpt …`
— argv, cwd and exit in the clear; stdout/stderr as **hashes,
not content**. Its **`data`** carries the replay record
(canonical JSON, sorted keys): `{argv, cwd, exit, stdout,
stderr, stdout_sha256, stderr_sha256, excerpt_declared,
excerpt_chars}`. **Excerpt rule:** a bounded excerpt of stdout
appears in the receipt detail **only** when the policy declares
`hand excerpt N` with N > 0, and the detail then states it
(`excerpt declared N: "<first N chars>"`); otherwise the
detail states `excerpt none`. The full stdout/stderr in `data`
are replay data (the §7/§14 discipline — a fetched body and a
host result are recorded the same way); the detail, which is
what reports quote, is hash-only unless an excerpt was
declared.

**Replay (from record, never re-execution).** Replay answers
hand calls from the recorded data alone — no policy is
consulted, no command exists, no root need exist. Replay
recomputes the SHA-256 of the recorded stdout/stderr and
checks them against the hashes sealed in the receipt data, and
re-derives the detail from the record and checks it against
the sealed detail: tampered replay data refuses at replay by
name (`REPLAY DIVERGED … hand … hash …`), and a tampered
receipt detail breaks the chain at its entry under `verify`,
as any tampering does.

**Concurrency.** Hand calls are **refused inside `parallel`
branches, by name** (§13's precedent, via the shared
`PARALLEL_REFUSED_CALLS` table): a live command is the world.

**Backends.** Interpreter: full. JS (eric): full, same chain
heads — hand calls are emitted to a **host-provided testified
table** (the §14 host-object shape): `globalThis.__ERI_HAND__`
or the module named by `ERI_HAND_JS`, whose
`hand_run(argv, cwd)` returns `{exit, stdout, stderr}`; policy,
ceiling, budget and receipt construction are the compiler
runtime's, byte-for-byte the interpreter's; an absent table
faults `HAND REFUSED` by name at the call. **Native (erin):
CARRIES the hand since buildable item 3(b)** — the policy
machinery is Eri-side and the kernel exposes one spawn
primitive (fork/exec with piped capture under the 10-second
deadline); proofs (a)–(f) re-run against native pass in
`proofs/prove_hand_native.py`, including replay of a native
chain from record with the hand physically unavailable, and
the hand subcorpus reads native 6/6 AGREE. **WASM (eriw):
still refuses hand programs by name, re-stated with its
reason (item 3(b)):** the freestanding WASM target's host
shim exposes only out/err/exit — no spawn power exists in the
target, and §15 testimony needs argv/exit/output-hash capture
from a live process; adding a spawn import is host-shim
growth, a target decision in the N2 family, not a carry.
Graph (erigraph): refuses the `hand` statement by name — the
graph does not carry the policy. Check mode: `hand_run` is
inert like every power (shaped dummy, touching nothing,
sealing nothing). The self-hosted checker carries the hand
audit since buildable item 3(c) (parity corpus:
`selfhost/prove_checker_parity.py`); eri4 remains the checker
of record for §15.

**Versioning.** This is a MINOR-class addition under the
versioning promise: a new grant, new verbs, new declarations;
existing programs and the testimony format are unaffected (a
hand receipt is an ordinary `power` entry with `data`).

Proof: `proofs/prove_hand.py`; programs in `proofs/hand/`;
separate hand conformance subcorpus in
`conformance/hand-cases/` with its own runner
(`conformance/run_hand_conformance.py`) and artifact
(`conformance/hand-results.json`) — its counts are reported
separately and never folded into the 50-case counts.

## 16. The testified engine bridge (Expansion Program, Workstream A, 2026-12-22)

§14 lets a program call functions the HOST declared; §15 lets it
run COMMANDS under a declared policy. The bridge generalizes the
two: a program may conduct an **external engine** — a whole
external program (a training job, a host library Eri lacks
natively, any executable artifact) — under grant + policy, with
the run testified end to end: the engine's identity, its inputs,
its outputs and its streams are sealed, and replay answers from
the record with the engine absent.

**Standing honesty statement (normative): testimony proves the
engine ran as recorded, on those inputs, producing those
outputs — it does NOT prove the engine's internals are correct;
the grant + allowlist is the trust decision.** A sealed accuracy
figure is testimony that THIS engine, on THIS dataset, produced
THIS metrics artifact — not that the model is good, and not that
the engine computed what its author intended.

**Grant.** Every bridge call requires **`grant bridge`** at the
top of the program; absent, it faults `CAPABILITY DENIED`
(runtime) and is a checker fault (kind `grant`) pre-run. New
checker fault kind **`bridge`** (additive: no program that never
uses the bridge can gain or lose a verdict) and new fault name
**`BRIDGE REFUSED`**.

**Policy (declared in-program).** Bounds live first in the
program, as declarations in the grant/budget/retain family — the
new statement keyword is `bridge`, top-level only (a buried one
declares nothing and faults by name):

```
grant bridge
budget bridge 5
bridge root "."                       # the subtree inputs/outputs/cwd live in
bridge engine "train" "train_engine.py"   # repeatable; name -> artifact
bridge excerpt 5                      # optional, whole 0..200, default 0
let r = bridge_run("train", ["data.csv", "model.json"],
                   ["data.csv"], ["model.json"])
```

**Engine artifact.** An executable file; for a script engine the
artifact IS the script (a Python engine carries a
`#!/usr/bin/env python3` shebang), and **the engine's identity
is the artifact's SHA-256**, sealed in every receipt. The
declared path must resolve **inside the effective bridge root**
(relative spellings resolve against the declared root) — this is
the one placement rule: there is no second, host-side artifact
location in bridge v1, so an engine that cannot live under the
root cannot be conducted. The allowlist is exactly the declared
engines (name → artifact); a `bridge_run` naming an undeclared
engine is refused by name **pre-execution**.

**Verb.** `bridge_run("<engine>", argv, inputs, outputs)` —
exactly four arguments, all data. **argv[0] is NOT used**: the
engine artifact is argv[0]; argv is the argument list handed to
it. Path-shaped argv tokens (containing `/`, or `.`/`..`)
resolve inside the root, the §15 rule. The working directory is
the effective root. It runs synchronously, with no shell, and
returns the fact record `{exit, stdout, stderr, ok, wall_ms,
engine_sha256, inputs, outputs}` — `inputs`/`outputs` lists of
`{path, sha256}` records, `ok` is `exit == 0`; a non-zero exit is
a FACT, not a fault. **Inputs are hashed BEFORE the run** — a
missing input faults `BRIDGE REFUSED` by name pre-execution.
**Outputs are hashed AFTER the run** — a declared output the
engine did not produce is sealed in the receipt with
`sha256: null` and **then** the verb faults `BRIDGE REFUSED`
naming the missing output: the chain seals what happened, and
the fault names what is missing (the same order at replay).

**Host ceiling (narrows only).** `ERI_BRIDGE_ROOT` and/or
`ERI_BRIDGE_ALLOW` (comma-separated engine names). The effective
root is the intersection of program root and ceiling root
(disjoint roots refuse); the effective engine allowlist is the
program's declarations ∩ the ceiling's names. A ceiling may
only narrow, never widen, and a refusal names the layer that
refused — `program policy` or `host ceiling`.

**Budgets.** Each bridge call charges **1 against
`budget bridge`** when declared, under `_spend`'s rule (crossing
faults `BUDGET EXCEEDED` naming the declared budget); with no
budget declared the call is uncharged but receipted (§14's
standing rule).

**Receipts (in full).** Every bridge call seals a `power`
receipt. Its **detail** is
`bridge run engine=<name> engine_sha256=<hash> engine_path=<resolved path> argv=<canonical JSON argv> cwd=<resolved cwd> exit=<n> inputs=<canonical JSON [{path, sha256}]> outputs=<canonical JSON [{path, sha256}]> stdout=sha256:<hash> stderr=sha256:<hash> excerpt …`
— the §15 excerpt rule exactly: a bounded excerpt of stdout
appears **only** when `bridge excerpt N` (N > 0) is declared,
and the detail then states it (`excerpt declared N: "…"`),
otherwise `excerpt none`. Its **`data`** carries the replay
record (canonical JSON, sorted keys): `{engine, engine_path,
engine_sha256, argv, cwd, inputs, outputs, exit, stdout, stderr,
stdout_sha256, stderr_sha256, wall_ms, excerpt_declared,
excerpt_chars}`. **`wall_ms` lives ONLY in `data`, never in
`detail`** — two honest runs differ in ms; the detail must be
re-derivable from the record, and it is. (Consequence, stated
plainly: because §7 binds `data` into the chain hash, two honest
runs of the same bridge program seal different heads when their
wall_ms differs. Bridge testimony is therefore a record of THIS
run, not a run-invariant — unlike §14/§15 testimony. The JS
parity proof below is stated in exactly those terms.)

**Replay (from record, never re-execution).** Replay answers
bridge calls from the recorded data alone — no policy is
consulted, no engine need exist, no root need exist. Replay
recomputes the SHA-256 of the recorded stdout/stderr and checks
them against the hashes sealed in the receipt data, checks the
recorded engine/argv equal the call's, and re-derives the detail
from the record and checks it against the sealed detail:
tampered replay data refuses at replay by name
(`REPLAY DIVERGED … bridge … hash …`), and a tampered receipt
detail breaks the chain at its entry under `verify`. **Artifact
verification surface:** a sealed output artifact is verified by
re-hashing the file on disk against the receipt's sealed output
hash — a mismatch is the tamper verdict (proven in
`proofs/prove_bridge.py` against the training exhibit's model
artifact).

**Concurrency.** Bridge calls are **refused inside `parallel`
branches, by name** (§13's precedent, via the shared
`PARALLEL_REFUSED_CALLS` table): a live engine is the world.

**Checker duties (eri4, kind `bridge`).** Pre-run: a buried
`bridge` declaration faults by name; `bridge excerpt` outside
0..200 (literal) faults; engines declared with no root fault;
a `bridge_run` with no root or no engines declared faults; a
**non-literal engine name** is refused (the checker judges
declarations by name); an **undeclared engine name** (literal)
is refused by name. The checker touches no filesystem and hashes
nothing: engine identity, artifact existence/executability,
containment on canonical paths, and input/output hashing are
the runtime's judgements, by name, pre-execution (the §15
static-judgement boundary, mirrored). The grant audit covers
`bridge_run` as it covers any gated power (kind `grant`).

**Backends.** Interpreter: full. JS (eric): full — bridge calls
are emitted to a **host-provided testified table** (the §14/§15
host-object shape): `globalThis.__ERI_BRIDGE__` or the module
named by `ERI_BRIDGE_JS`, whose
`bridge_run(engine_path, argv, cwd)` returns `{exit, stdout,
stderr, wall_ms}`; policy, ceiling, budget, artifact/input/
output hashing (Node fs/crypto) and receipt construction are
the compiled runtime's, byte-for-byte the interpreter's; an
absent table faults `BRIDGE REFUSED` by name at the call.
Parity, stated exactly: for the deterministic exhibit engine,
stdout is identical, every receipt **detail** is byte-identical,
and receipt **data** is identical in every field except
`wall_ms`; the chains are identical with `wall_ms`
canonicalized. Literal head equality between two honest runs is
not claimed — `wall_ms` in hashed data forbids it (see
Receipts, above). Native (erin) and WASM (eriw): **refuse
bridge programs at compile time naming the `bridge` statement**
(`erin: REFUSED: unsupported statement 'bridge' in the native
backend`; `eriw: REFUSED: unsupported statement 'bridge' in the
WASM subset` — both tested), and each already refuses a bare
`bridge_run` call by name (erin's generic unsupported-call
refusal names `bridge_run`; eriw's `REFUSED_BUILTINS` set
difference names it) — the fuller by-name statement messages
each needs are specified as patch notes in
EXPANSION-BRIDGE-REPORT.md (those files are owned by other
workstreams today). Graph form (erigraph): refuses the `bridge`
statement by name (`GRAPH REFUSED: statement construct
'bridge'…`, tested); a `bridge_run` call in a program with NO
bridge statements is currently **encoded, not refused** — a
named gap with an exact patch note in
EXPANSION-BRIDGE-REPORT.md (mirroring its `host_call`/`hand_run`
special cases). Check mode: `bridge_run` is inert like every
power (shaped dummy of the fact record, touching nothing,
sealing nothing). The self-hosted checker does not carry the
bridge audit — a named residue; eri4 is the checker of record
for §16.

**Remote engines (a named bridge case).** An engine artifact
need not execute on the host that seals the testimony: a
*remote engine* is an engine whose artifact runs on a remote
host (a GPU pod, a render farm, a borrowed machine) under a
host-provided bridge table that conducts it — shipping the
declared artifact + inputs, running it there, and returning its
exit, streams and declared outputs. The bridge discipline is
unchanged and is the whole testimony: engine + dataset are
hashed and sealed **before** upload; the receipt records the
remote-engine facts the table attests — **engine identity =
the artifact's SHA-256 plus the recorded host facts** (the
remote GPU class and the container image identity, as
available); the returned artifacts are hash-sealed **on
return**, exactly as local outputs are. Replay never re-runs a
remote engine either — it answers from the record, pod absent.
The §16 honesty statement binds with full force: testimony
proves the recorded artifact ran on the recorded host class
producing the recorded outputs; it does not prove the remote
host was honest about its hardware — the table is the trust
decision, as the grant + allowlist are locally. (First
exhibit attempt: a RunPod GPU training run — see
EXPANSION-BRIDGE-REPORT.md for its recorded state.)

**Versioning.** This is a MINOR-class addition under the
versioning promise (folding into v2.3): a new grant, a new verb,
new declarations; existing programs and the testimony format are
unaffected (a bridge receipt is an ordinary `power` entry with
`data`).

Proof: `proofs/prove_bridge.py` (training + xlsx exhibits,
refusals, tampering, JS parity as stated above, backend
positions); exhibits in `proofs/bridge/exhibits/`; separate
bridge conformance subcorpus in `conformance/bridge-cases/` with
its own runner (`conformance/run_bridge_conformance.py`) and
artifact (`conformance/bridge-results.json`) — its counts are
reported separately and never folded into the 50-case counts.

## 17. Human tooling: the record debugger + positioned diagnostics (Buildable Item 4, 2026-12-22)

Two human-facing surfaces, both presentational: neither changes
a judgement, a receipt, a graph byte, or a backend.

**The record debugger (`editor/eridap.py`).** A Debug Adapter
Protocol server whose debuggee is a SEALED RECORD, never a
process. `launch` names a receipts chain; the adapter first
verifies it (§7 links, erireplay's recomputation) — a broken
chain is refused at launch in the chain's own words
(`RECEIPT CHAIN BROKEN at entry N`), before any walking. The
record is presented as a virtual source whose line N (1-based)
is entry N-1, rendered as erireplay renders it
(`#i [kind] detail`); breakpoints bind to those lines.
Supported requests: `initialize`, `launch`, `setBreakpoints`,
`configurationDone`, `threads`, `stackTrace`, `scopes`,
`variables`, `continue`, `next`, `stepIn`, `source`,
`disconnect`. The stack frame is the current entry; variables
are its sealed fields (`i`, `kind`, `detail`, `prev`, `hash`,
optional `data`) plus erireplay's labelled derivations
(inferred construct, running pay charges, head-at-entry).
Record granularity is one entry, so `stepIn` advances exactly
one entry, like `next`. The adapter executes nothing: the
program's source need not exist, and no request can run it.
Every other request is refused BY NAME in its protocol
response (`UNSUPPORTED REQUEST '<cmd>' REFUSED BY NAME: …`):
`evaluate` / `setVariable` / `restart` would need a live,
unsealed process; `stepOut` / `stepBack` / `reverseContinue` /
`goto` need call frames or reversal the flat record does not
carry; `pause` has no running thread; function / instruction /
data / exception breakpoints and `disassemble` / `readMemory` /
`writeMemory` name machinery a receipt chain does not have.
Proof: `editor/prove_dap.py` — a real DAP client session over
the wire framing, the source deleted before launch, by-name
refusals asserted, a tampered chain refused at launch; the
full transcript is `editor/dap-transcript.txt`.

**Positioned diagnostics (eri4).** Checker fault output carries
source positions for the person reading it: human text appends
` (line L, col C)` to the fault line; `--json` faults gain
`line` / `col` fields (the `message` is byte-identical either
way). Positions are derived in eri4 from the source text alone,
by a position lexer that mirrors `eri3.tokenize` rule for rule
and adds columns, and by per-kind resolution over the names the
fault message itself quotes (call sites for arity/grant faults,
make sites for shape faults, the mentioned name in a vow,
declaration anchors for budget/retain, the offending token for
syntax faults, whose messages already name the line). DEFAULT:
ON. `--no-positions` (or `cmd_check(..., positions=False)`)
restores the pre-Item-4 output byte-for-byte, for consumers
that diff checker output. The AST carries no positions and is
not changed; the sealed graph stays position-free BY DESIGN
(§11: "Source positions are NOT carried (honest loss)") — a
graph check therefore faults in the same words WITHOUT
positions, and `proofs/prove_graph.py` §(d) compares the words
with the suffix stripped, by that design. Proof:
`proofs/prove_positions.py` — mirror-lexer token streams equal
eri3's over 158 corpus files; sealed-graph canonical digests
identical to the pre-Item-4 baseline on all 104 baseline files
(conformance + examples + std); `--no-positions` output
byte-identical to baseline; positions-on output equal to
baseline modulo the additive fields/suffixes; a synthetic
battery checks positions against independently computed sites.
Coverage on the baseline corpus: 25 of 31 faults positioned.
The 6 unpositioned are named: 5 runtime `example` faults (the
runtime's words carry no source position — the runtime does
not track one, and inventing one would be a lie) and 1
operator-form tensor-shape fault (the message names an
operation, `add`, that is an operator in the source, with no
unique site). `editor/erilsp.py` consumes the JSON positions
when present (LSP 0-based ranges), falling back to line 0 for
unpositioned faults.

**Versioning.** MINOR-class (folds into v2.3): no testimony-
format change, no semantics change; a new editor surface and a
presentational checker field.

## 18. The resident form — residency (2026-12-22)

A long-lived daemon is untestified by nature: it has no
completion moment, so there is no bounded run to seal, and its
in-memory state is bookkeeping, not record (the v1.6
`erirun reside` form keeps exactly such bookkeeping — its
watermark file is unsigned and unverified, and this section
does not retroactively testify it; the two forms have
different domains: v1.6 residents are road actors, §18
residents are jobs that must testify across sleeps). **The
resident form answers it: a resident is a chain of bounded
testified runs with sealed handoff state.** Each run wakes,
verifies the sealed handoff it left itself, does a bounded
piece of work, seals the next handoff, and sleeps. Between
wakes there is NO resident process — sleep is the absence of
a process, and the chain records it. The chain never breaks;
sleep is recorded, not hidden.

**The pieces.** A resident is three things under one name, in
one directory (the resident directory): a **program** (any Eri
program written to the handoff contract below), a **runner**
(one generic Eri program, `residency/runner.ola`, instantiated
per resident by generation — §15 policy is judged statically,
from literal `hand root` declarations, so the install step
writes the resident tree's root as a literal into the
instance's policy line and asserts the instance differs from
the canonical template in exactly that one line; the
instance's own file is what runs, so its receipts land in the
resident directory), and a **wake mechanism** (a host timer firing one
wake per interval — systemd timer + oneshot service in the
reference deployment; the runner never sleeps in-process, so
the timer is the whole of the host's part). The runner spawns
each run through the testified hand (§15) — the kernel's one
spawn primitive (`k_spawn`) under §15's policy and receipts.
Nothing in this section changes the runtime: eri3/eri4 are
untouched, and every mechanism used (§7 chains, §15 hand,
identity verbs, file verbs) already exists.

**Run bounds.** Bounds are per RUN, never per daemon, because
there is no daemon. Each run is a fresh process under its own
grants, budgets and vows (§5 applies unchanged); the runner's
own run is likewise bounded (its hand budget covers exactly
the spawns one wake needs: archive, the run, its verification,
the sealing copies). A run that faults still seals its chain
(§7's standing rule); the fault is a fact the handoff carries
(`run_exit`), not a break in the resident.

**The handoff record.** At the end of run *k* the runner seals
handoff *H_k* — a signed record in the deal/halt family
(canonical payload text + Ed25519 signature by the resident's
installation identity), written to `handoff.json` and archived
to `wakes/<k>/handoff.json`. The payload is

```
resident-handoff-v1|<name>|<run>|<base>|<run_head>|<run_entries>|<run_exit>|<adopted>|<lost_run>|<state_carried>|<state_sha256>|<wake_reason>|<sealed_at>|<prev_handoff>
```

and the record around it carries the state itself (below),
`state_bytes`, `state_ref`, `next_wake`, the payload, the
public key and the signature. What a handoff seals:

- **the run's testimony**: `run_head` + `run_entries` — the
  head and length of run *k*'s own §7 chain (the run's
  receipts file, verified by the runner before sealing), and
  `base`, the count of all entries in all earlier runs. An
  entry's GLOBAL sequence is `base + i`; bases are cumulative
  with no gaps and no overlaps, so the sequence of run chains
  plus the handoff chain is ONE chain at the residency layer:
  sequence continuous, heads linked.
- **the state**: the value the program handed over (below),
  sealed by `state_sha256` — SHA-256 of its canonical form.
  The canonical form is `std/json`'s emit of the value; state
  is judged in that form, and the std/json limits (its header)
  are the state's limits, named here rather than discovered.
- **the wake**: `wake_reason` from a fixed vocabulary —
  `genesis`, `timer`, `manual` (the reason the wake that
  produced this handoff's run was fired; a handoff sealing an
  adopted run keeps the killed wake's original reason, and
  the adoption itself is carried by the `adopted` field, not
  by the reason) — and
  `sealed_at` (epoch seconds). `next_wake` is the resident's
  declared intent (its cadence, as text): a declaration, not
  a promise.
- **the link**: `prev_handoff` — SHA-256 of *H_{k-1}*'s
  payload (`GENESIS` for *H_0*). *H_0* is the genesis handoff:
  run 0, head `GENESIS`, the configured initial state, sealed
  by the first wake before run 1 spawns.

**The handoff contract (the program's side).** Before
spawning run *k* the runner writes `wake.json`:
`{run, wake_reason, state, prev_head, base}` — the verified
state from *H_{k-1}*, the head it sealed, the global base.
The program reads it, does its bounded work, and writes
`sleep.json` — `{run, state}` echoing the run number — BEFORE
any vow whose failure it wants the state to survive (a faulted
run's chain seals anyway; its sleep record, if written, is
taken; if absent or stale — wrong run number — the state is
carried unchanged and the handoff says so, `state_carried`).

**Resume law.** A run trusts its handoff ONLY after the
runner has verified it, in this order: the record's signature
against its payload and the resident's own key; the link
(`prev_handoff` against the archived predecessor's payload
hash); the state's hash against its canonical form (inline or
the referenced state file). For a by-reference state the hash
is checked on the file's raw text BEFORE the text is parsed —
the runner writes that file as the canonical form itself, so
the raw hash is the canonical hash, and a tampered file
refuses by name here rather than faulting the wake inside a
parser. Any failure is a refusal BY NAME —
**`RESIDENT REFUSED`** — testified three ways: the runner
writes a `HALTED` marker whose content begins
`RESIDENT REFUSED: <reason>`, the refusal is sealed in the
runner's wake chain (the marker write is a receipted power),
and the wake exits non-zero. A refused resident HALTS: it
does not spawn the run, does not overwrite the handoff or the
state, and every later wake refuses the same way until a
human repairs the artifact and removes the marker. The
runner never improvises a state, never re-bases a sequence,
never seals over a break it has seen.

**Crash honesty — the run-open marker.** Before spawning, the
runner writes `run-open.json` `{run, sealed: false,
receipts_sha256_before, wake_reason}` (the fingerprint of the
program's receipts file as found). After sealing the handoff
it rewrites the marker `{run, sealed: true}`. The next wake
reads an unsealed marker for its run number as a crash to
judge, never as a gap to skip:

- the run's receipts fingerprint CHANGED and its sleep record
  is fresh → the run completed and sealed its own chain; only
  the handoff seal was lost. The wake ADOPTS the run: it
  verifies the run's chain, then seals its handoff with
  `adopted` set (and `run_exit` recorded as -1, unknown — the
  runner that saw the exit is dead, and the record says so).
- otherwise → the run sealed nothing that can be trusted: it
  is LOST. The wake re-runs the work from the last sealed
  state (the state was never advanced, so the redo is safe),
  and the handoff that seals the redo names the loss,
  `lost_run` = the lost run's number. Unsealed work is redone
  or named lost — never silently trusted, never silently
  dropped.

**Sleep honesty.** Sleeps and gaps are facts, not failures.
`sealed_at` in every handoff and the wake reasons make the
resident's whole rhythm judgable from its records: a wake that
comes late (a timer that missed, a box that was down) shows
as a gap between handoffs, and the first handoff after the
gap carries the reason it woke with. Nothing in the form
requires wakes to be on time; it requires them to be
recorded.

**The state-growth rule.** State is REPLACED each run, never
appended by the runner; anything append-only belongs in the
run chains (testimony), not in state. Two bounds, both
enforced by the runner at sealing time, both measured in
bytes of the canonical form and sealed into every handoff as
`state_bytes` — growth is measured by testimony, not
discovered in production:

- **inline cap 2048**: state at or under it rides inside the
  handoff record; above it, the handoff carries the state by
  attested reference (`state_ref` names `state.json` in the
  resident directory; `state_sha256` seals its exact content).
- **the resident's cap**: `state_cap_bytes` in the resident's
  config (default 16384). A run whose handed-over state
  exceeds it is refused BY NAME — `RESIDENT REFUSED: STATE
  OVER CAP` — and the resident halts (marker written, handoff
  NOT advanced): a state that outgrows its declared bound is
  a program defect, and the resident stops rather than
  carrying it quietly.

**The judge.** A resident's whole history is judged from its
records with the resident stopped, by `residency/judge.ola`:
for every archived wake in order — the handoff's signature,
link and base arithmetic; the run chain verified by §7 (the
judge invokes the toolchain's own `verify` through the hand);
the sidecar head against the handoff's `run_head`; the entry
count against `run_entries`; and the standing `handoff.json`
against the last archived handoff. The verdict is
`RESIDENT HISTORY VALID — <runs> runs, <entries> entries` or
a break named at its run. A single run's chain also replays
under §7's replay where the program's powers are replayable
(the contract's file powers are; the hand is, §15) — replay
is per-run, as chains are.

**Refusal vocabulary (all `RESIDENT REFUSED: …`).**
`HANDOFF SIGNATURE DOES NOT VERIFY` · `HANDOFF LINK BROKEN`
· `HANDOFF STATE HASH MISMATCH` · `HANDOFF STATE BYTES
MISMATCH` · `RUN CHAIN DOES NOT VERIFY` · `STATE OVER CAP` ·
`ALREADY HALTED — HUMAN REPAIR REQUIRED` · `CONFIG BROKEN`.
Each names the artifact and the run it was found at, in the
marker and in the runner's chain.

**Backends.** The form is interpreter-carried: the runner is
an Eri program executed by eri3, and it spawns eri3 — a
resident program therefore runs under the interpreter,
whatever backends its source also compiles to. Compiled
residency is not refused by name because it is not yet a
question: no compiled form of the RUNNER exists, and the
runner is the form. Named as the form's standing limit.

**Versioning.** MINOR-class addition: a new program form, a
new fault name (`RESIDENT REFUSED`, additive to §8's
taxonomy — no existing program can gain or lose a verdict),
no testimony-format change (§7 chains are untouched; the
handoff is a new record family in the deal/halt pattern), no
runtime change. Its version number is assigned at its deploy,
not here.

Proof: `proofs/prove_residency.py` (continuity, kill -9 in
both seats, tamper + repair, growth against the bound, two
residents, replay + judged history); machinery in
`residency/`; the first conversion is the fleet watcher
(`server-jobs/watcher_resident.ola`, RESIDENCY-REPORT.md).

## 19. The bytecode engine — the VM (Speed Program Workstream 2, 2026-12-22)

**Position.** The tree-walking interpreter (`eri3.py`) remains
NORMATIVE. The bytecode engine (`erivm.py`) is an alternate
execution path for one declared subset of the language, admitted
only on identical sealed chains: a program the VM carries must
produce byte-identical stdout, the identical fault name on
failure, and the identical receipt-chain head as the
tree-walker, or the VM is wrong by definition. Where the VM
cannot prove that by construction, it does not guess — it
refuses BY NAME at compile time and the run falls back to the
tree-walker automatically, with the refusal printed.

**Carried subset (the whole of it).** Literals (number, text,
bool, nothing); list and record literals; indexing and indexed
assignment (including shaped-record mutation, judged by the
interpreter's own shape checker); arithmetic, comparison and
logic operators with the interpreter's operand semantics
(text concatenation through the interpreter's `fmt`, division
and its faults through the interpreter's host-fault
translation); `let`, plain and indexed assignment; `if`/`else`,
`while`, `for` (with the interpreter's loop safety stop);
`fn` definitions, calls and recursion, including `requires` /
`ensures` vows (vow expressions are judged by the interpreter's
own evaluator and seal the interpreter's own vow receipts —
a vow or `where` rule that calls a user function is refused
by name, because that evaluator's call path executes AST
bodies and cannot call a bytecode-bodied function);
`shape` declarations and shape construction (sealed by the
interpreter's own shape machinery); `print`; `check`; and the
pure builtins `len`, `push`, `keys`, `range`, `upper`, `lower`,
`split`, `join`, `contains`, `type_of`, `sha256`, `ord`, `chr`,
`to_number`, `program_args`, `program_name` — each executed by
the interpreter's own builtin function, never reimplemented.
`example` blocks are carried as the no-ops they are in run
mode (the interpreter executes them only in check mode; the VM
is a run-mode engine and refuses check mode by name).

**Widening (Polish Stones, 2026-12-23).** The carried subset
grew, under the same admission law, by the grant class and the
tensor family. The construction that admits them is the one
this section already states: a construct is carried when its
testimony is produced by the interpreter's own code, not by a
VM-side reimplementation. On that rule the VM now also carries:
`grant` **at the program's top level** (the interpreter judges
a grant by runtime depth — a grant buried in a block, a loop
or a function faults GRANT BROKEN when it executes — and the
VM's flat frames keep no such depth, so a buried grant is
refused by name and the tree-walker names it); `budget` and
`retain` (runtime-state declarations whose judgements are the
interpreter's own functions and fault words); `atomic` (the
snapshot is the interpreter's frame shape, the rollback is the
interpreter's rollback word for word, the commit and rollback
receipts are the interpreter's — an atomic block rolls back on
an Eri fault and only on an Eri fault, and a `return` leaving
the block seals nothing, exactly as in the interpreter); and
every builtin whose whole semantics live in the interpreter's
own builtin function plus runtime state — the money verbs
(`pay`, `transfer`, `issue`, `balance`, `balance_of`), the
deal verbs, the identity and commons verbs (incl. `halt`),
discovery, genologos (`scatter`, `assemble`), the file verbs
(`read_file`, `write_file`, `stat_file`, `list_dir`), and the
whole tensor / ML / autograd family. A builtin call is
dispatched as the interpreter's evaluator dispatches it —
`BUILTINS[name]` over forced arguments — so its grants,
budget charges and receipts are the interpreter's by
construction. Whole-tensor operators route through the
interpreter's `_tensor_binop` and its two named faults,
exactly as the evaluator routes them. Admission evidence:
`proofs/prove_vm.py` over the full corpus — 39 of 50 cases
carried with identical chain heads, stdout, return codes and
fault names; the widening tranche is asserted per case there.

**Refused by name at compile time (the whole of the rest).**
Every declaration or verb whose receipt semantics the VM
cannot reproduce exactly by construction: `hand`, `bridge`,
session and `import` (and expanded modules) declarations;
`lazy`; `parallel`; a buried `grant` (above); calls through a
computed (non-name) callee; a vow or `where` rule calling a
user function; and every builtin outside the carried lists —
each refusal naming the first such construct in document
order: the network and the server (`fetch`, `http_fetch`,
`probe`, `sync`, `ws_*`, `serve` — blocking or wall-clock-
sealing verbs), the wall clock itself (`now` — no two runs
share its value), the hand (`hand_run`, `hand_spawn`), the
bridge (`bridge_run`), the host bridge (`host_call`), session
verbs, strata verbs, DOM verbs, `alert`, and `tabulate`.
A refusal is a compile-time act: no VM instruction
executes, no receipt seals, and the fallback tree-walker's run
is the run of record.

**Receipts.** The VM seals testimony ONLY through the
interpreter's own receipt machinery: it initialises the
interpreter's runtime state exactly as `run_source` does and
seals through `eri3.receipt` — the run start/finish entries,
vow entries and shape entries a carried program seals are the
interpreter's entries, produced by the interpreter's code.
The VM implements no digest, hash or signing code of its own
for testimony. A carried shape whose receipts could not be
produced identically by this construction would belong in the
refusal set, not in a VM-side reimplementation.

**Bytecode artifacts.** A compiled artifact is a JSON object
carrying the format magic `ERIVM1`, the SHA-256 of the source
it was compiled from, the compiled code payload, and a SHA-256
of that payload's canonical form. Loading an artifact verifies
the magic, the payload hash, and — when the source is at hand —
the source hash. A tampered, truncated or mismatched artifact
is REFUSED BY NAME (`VM REFUSED: bytecode artifact …`), never
executed on trust.

**CLI.** `python3 eri3.py run --vm <file.ola>` (equivalently
`--vm` on an ordinary `eri3.py <file.ola> [--receipts]`
invocation): compile; run on the VM when carried; on refusal,
print the refusal by name and run the tree-walker instead.
Exit code, stdout, fault and receipts are the carried run's or
the fallback run's, identically.

**Proof.** `proofs/prove_vm.py` over the full conformance
corpus (50 cases) plus the hand subcorpus (6): every carried
case's VM chain head and stdout equal the tree-walker's; every
refused case names its refusal and runs on the tree-walker
with its chain intact; a hand-altered artifact is refused, not
executed; fault cases agree on fault name and chain. The
conformance VM runner is `conformance/run_vm_conformance.py`
(writing `conformance/vm-results.json`); VM-shaped benchmarks
live under `benchmarks/bench7/`; measurements and every
partial are recorded in `SPEED-VM-REPORT.md`.

**Versioning.** MINOR-class addition: a new execution engine
for a named subset, no testimony-format change (§7 chains are
untouched — the VM seals through them), no new fault names in
program testimony (VM refusals are host-side compile messages,
never sealed), the interpreter's semantics unchanged.

## 20. Testified sessions — the persistent process (adoption G3, 2026-12-22)

§15's hand runs a command to completion and testifies the whole
result; its one-shot law is that a run HAS a completion moment.
Some work has none: a REPL, a database shell, an MCP seat — a
living process held across many exchanges, each exchange worth
testifying, none of them the last by construction. Item 6 gave
the hand a stdin channel (G1) and named what it did not give:
**a session is a different mechanism, not a longer hand_run.**
This section declares it. `hand_spawn` stays excluded by name
(§15, unchanged): a detached process still has no testimony.
A session is the opposite of detached — a process the program
holds, speaks to, and closes, with every step sealed.

**Standing honesty statement (normative, §16's idiom):
session testimony proves the interactions happened as
recorded — the argv the session opened with, each input sent,
each output received, and the ending — it does NOT prove what
the process did internally between interactions, that its
answers are correct, or that it held no other state; the
grant + allowlist remains the trust decision.** A sealed
transcript is testimony that THIS process, under THIS policy,
was asked THESE questions and answered THESE answers — never
that the answers are true.

**Grant.** Sessions ride the hand's grant: every session verb
requires **`grant hand`**; absent, it faults `CAPABILITY
DENIED` (runtime) and is a checker fault (kind `grant`)
pre-run. Session policy refusals fault **`SESSION REFUSED`**,
a new fault name in the hand family; the checker judges them
under the existing kind **`hand`** (additive: no program that
never uses a session verb can gain or lose a verdict). The
hand's policy is the session's policy — the same `hand root`,
`hand allow`, `hand excerpt`, `hand timeout` declarations and
the same host ceiling (`ERI_HAND_ROOT` / `ERI_HAND_ALLOW`,
intersection, layer named) bound a session exactly as they
bound a hand call. A session verb in a program declaring no
root or no allow list is refused by name before anything
executes, in §15's words with the verb named.

**Verbs.** Three, and a session is a live handle, not data
(the channel precedent): it is created only by `session_open`,
equals only itself, and cannot be built by hand, stored in a
record that outlives the run, or sent anywhere.

- **`session_open(argv[, cwd])`** → a session handle. argv and
  cwd are judged exactly as `hand_run`'s (command NAME in the
  allow list, no path separators; cwd defaults to the root,
  relative resolves inside it; every path-shaped argv token
  resolves inside the effective root) — refused by name
  **before anything executes**. The process starts with piped
  stdin/stdout/stderr, no shell. Opening charges **1 against
  `budget hand`** when declared, under `_spend`'s rule.
- **`session_send(session, input)`** → the fact record
  `{output, stderr, exited, exit, ok}`. input must be text —
  the exact bytes sent are testified, so they must be data.
  The input is written to the process's stdin and flushed;
  then the interaction's output is collected under the
  **collection rule**: before the first byte, the interaction
  waits up to the `hand timeout` bound for output or exit;
  once output begins, it is complete when the process falls
  silent for the **`session idle`** gap, exits, or the bound
  is reached. `output`/`stderr` are what THIS interaction
  produced on each stream (a process that says nothing
  answers with empty text — a fact, not a fault). `exited`
  tells whether the process ended during (or had already
  ended before) this interaction; `exit` is its code when
  `exited`, else `nothing`; `ok` is `exit == 0` when exited,
  else true. A non-zero exit discovered here is a FACT, not
  a fault (§15's rule). Each send charges **1 against
  `budget hand`** when declared.
- **`session_close(session)`** → the fact record
  `{exit, how, interactions}`. It closes the process's
  stdin, waits up to the `hand timeout` bound for it to end,
  and kills it if it outlives the bound. Closing charges
  nothing — an ending must always be affordable. Closing a
  session that is already closed, and sending to one, are
  refused by name (`SESSION REFUSED`): an interaction after
  the ending is exactly what the chain exists to prevent
  being imagined.

**Session policy (declared in-program).** One new statement
keyword, `session`, in the declaration family with `hand` and
`bridge` — top level only (a buried one declares nothing and
faults by name):

```
grant hand
hand root "root"
hand allow "python3"
session max 40          # optional: max interactions per session
session lifetime 300    # optional: max session age, whole seconds 1..86400
session idle 200        # optional: the collection gap, whole ms 10..60000, default 200
```

- `session max <n>` — a whole number ≥ 1: the maximum number
  of `session_send` interactions one session may carry.
- `session lifetime <seconds>` — a whole number 1..86400:
  the maximum age of one session, judged at every verb call
  on it (nothing runs between calls to judge it sooner — the
  residency section's sleep honesty, restated for a smaller
  machine).
- `session idle <ms>` — a whole number 10..60000: the
  collection gap above. Undeclared bounds are unbounded but
  receipted (the budget rule); the idle gap alone has a
  standing default, 200, because the collection rule needs
  a number to mean anything.

**Endings — every ending testified, none silent.** Every
opened session seals **exactly one** close receipt, and the
receipt names how the session ended (`how`):

- `exit` — the process ended: found already ended at a send
  or a close, or it ended within the close bound after its
  stdin closed. The receipt carries its real exit code.
- `killed` — an explicit close outlived its bound and the
  host killed the process (exit is the kill's code, −9).
- `session max` / `lifetime` / `budget` — a policy bound was
  reached: the send (or open) that would cross it FIRST
  seals the close — the process is ended for real, by the
  close procedure above, its ending named for the bound —
  and THEN faults by name (`SESSION REFUSED` naming the
  bound; a hand-budget crossing faults `BUDGET EXCEEDED` in
  `_spend`'s words, after the close has sealed). Exhaustion
  never truncates silently and never strands a live process
  behind a fault.
- `program end` / `fault` — the run ended (cleanly, or by a
  fault) with the session still open: the runtime closes
  every open session as the run unwinds, sealing each close
  with the ending named, before the run's own final receipt
  or its failure is reported. The one ending no testimony
  can seal is the interpreter's own violent death (a host
  kill of the interpreter itself): the open receipt stands
  as the record that the session began, and the absence of
  its close is itself legible — the residency section's
  crash honesty, at process scale.

**Streams are text.** Session input and output are Eri text.
Output bytes that are not valid UTF-8 end the session: the
interaction faults `SESSION REFUSED` naming the stream, and
the ending is testified by the close receipt (`how=fault`).
A session is a conversation with a text process (a REPL, a
shell, a stdio seat); binary protocols are the bridge's
world (§16), not this one's.

**Receipts (in full).** Every session act seals a `power`
receipt, in the hand's discipline (detail re-derivable from
`data`; streams hashed in the detail, content in `data`):

- open — detail `session open id=<n> argv=<canonical JSON
  argv> cwd=<resolved cwd>`; data `{kind: "session_open",
  session, argv, cwd}`.
- send — detail `session send id=<n> seq=<k> input=sha256:<h>
  stdout=sha256:<h> stderr=sha256:<h> exited=<true|false>
  exit=<code|none> excerpt …` under §15's excerpt rule
  applied to the interaction's stdout; data `{kind:
  "session_send", session, seq, input, output, stderr,
  input_sha256, output_sha256, stderr_sha256, exited, exit,
  excerpt_declared, excerpt_chars}`.
- close — detail `session close id=<n> how=<ending>
  exit=<code> interactions=<k>`; data `{kind:
  "session_close", session, how, exit, interactions}`.

`seq` counts the session's own interactions from 1;
`interactions` in the close is their final count. Timing is
never sealed: no wall-clock figure appears in any session
detail or data (two honest runs of the same conversation
seal identical chains when the process answers identically —
session testimony is run-invariant in §15's class, not
§16's; the lifetime judgement reads the host clock but
seals only its verdict's name).

**Replay (from record, never re-execution).** Replay answers
session verbs from the recorded data alone — no policy is
consulted, no process is spawned, no root need exist.
`session_open` re-creates the handle bound to the recorded
id (a replayed handle is a position in the record, not a
process); each `session_send` checks the recorded input
against the input the program now sends, recomputes the
recorded output/stderr hashes against the hashes sealed in
the receipt data, and re-derives the detail for
`_replay_expect`; `session_close` re-derives its detail the
same way. A program that ends with sessions open replays its
runtime closures from the record identically. Tampered
replay data refuses at replay by name (`REPLAY DIVERGED …
session …`), and a tampered receipt detail breaks the chain
at its entry under `verify`, as any tampering does. A
session chain verifies under the stock machinery: session
receipts are ordinary `power` entries with `data`.

**Concurrency.** Session verbs are **refused inside
`parallel` branches, by name** (§13's precedent, via the
shared `PARALLEL_REFUSED_CALLS` table): a live process is
the world. Session policy declarations inside a branch are
refused the same way, as the hand's are.

**Backends.** Interpreter: full. **JS (eric): refuses
sessions by name** — the compiled runtime is synchronous and
its testified host contract (§14/§15) is one-shot: a host
function's result is sealed at the call, in program order,
and a Promise-returning host function is already refused
there by name for exactly that reason; a session is an
asynchronous life held across calls, for which the compiled
contract has no shape. The refusal is `SESSION REFUSED`,
raised where the declaration or the verb stands, naming
this section. **Native (erin): refuses by name** — the
native hand carries the one-shot spawn primitive (§15); a
held process with a collection rule is not in the native
kernel, so a `session` declaration dies `SESSION REFUSED`
at the declaration and a session verb at the call, in the
position of the native hand's own named refusals. **WASM
(eriw): refuses by name** — no spawn power exists in the
target (§15's reason, unchanged). **VM (erivm): refuses by
name** — sessions stand behind `grant`, which §19 already
refuses, and the verbs are outside its pure carried set.
**Graph (erigraph): refuses the session verbs by name** —
the graph does not carry the hand policy that bounds them
(§15's position). Check mode: the session verbs are inert
like every power (shaped dummies — a handle, an empty
interaction record, a close record — touching nothing,
sealing nothing). The self-hosted checker does not carry
the session audit (eri4 does); named residue, in the
position of the G1 timeout/stdin residue.

**Versioning.** This is a MINOR-class addition under the
versioning promise: new verbs and declarations riding an
existing grant; existing programs and the testimony format
are unaffected (a session receipt is an ordinary `power`
entry with `data`), and a program that never opens a
session seals byte-identical testimony to before.

Proof: `proofs/prove_sessions.py`; programs in
`proofs/sessions/`. The consumer proof — `soma_facts.py`
(adoption G3's blocked piece) migrated onto sessions on the
standing identical-behavior proof — lives at
`bridge/soma_facts.ola` with its proof at
`adoption/proofs/prove_soma_facts_identity.py`.

## 21. The Deal's exit — expiry's closing and the dispute path (Road v2 step 3, 2026-12-23)

The Deal (§9) escrowed on offer and settled by derivation,
but until this section it had no exit: the Clock (v1.7) gave
a clocked deal expiry by derivation, and DESIGN stone 19
named the rest as designed-but-not-built — *"an accepted
deal whose delivery is contested still has only
release-or-nothing."* This section carries the exit whole.
The design page is `road-v2/STEP3-DESIGN.md`; the picture
that ordered it is `ROAD-V2-PICTURE.md` (build order step 3).

**21.1 Expiry's closing testimony — `deal_expire(id)`.**
The Clock's law is untouched and normative: a deal whose
deadline passes with no in-time delivery is **expired by
derivation**, escrow freed, no act required — and no act
may be required, since a record-gated expiry would hand
either party a veto over the other's freedom
(`proofs/prove_clock.py` (a) is the standing proof: expiry
publishes nothing). `deal_expire` seals the closing as
testimony: a `deal_expire` record in the deal family,
published by either party once the book derives the deal
expired. Derivation **ignores** the record for state.
Publishing refuses BY NAME when the deal is not expired at
the stated time, when the caller is neither party, or when
a closing already stands (one closing per deal; the first
stands). `deal_status` gains `expire_sealed` (present when
a closing stands). The verb needs grants `money` +
`identity`, is a `power` receipt like every deal act, is
testified-not-repeated in replay (a replayed run does not
seal a second closing), and is inert in check mode (shaped
like a status).

**21.2 The resolution rule — the offer's sixth argument.**
`deal_offer(to, amount, terms, expect, deadline, resolve)`:
`resolve` names how a dispute over this deal resolves,
agreed by the counterparty in accepting. Two rules exist:

- `"mutual"` — also the derived default when no rule is
  named: resolution requires `deal_resolve` records from
  BOTH parties naming the same outcome; a party's latest
  resolve record by its own seq is its standing word.
- `"arbiter:<pubkey-hex>"` — the named identity's single
  `deal_resolve` record decides.

A `fact:` rule is named and NOT built (bridge testimony
seals engine runs; binding an outcome to a standing
external fact needs a fact-attestation family that does
not exist). An offer whose resolve text parses as neither
rule is refused BY NAME at offer time and at record
verification: a rule nobody can derive is no rule. The
rule rides inside the signed payload — format
`ola-deal-v4|offer|from|to|amount|seq|terms|expect|deadline|at|resolve`,
where `deadline` is the epoch second or empty (a rule may
ride a deadline-less offer; the offer is then stamped like
a clocked one, since its payload carries the stamp). In
the verb, a deadline-less ruled offer names the empty
text `""` in the deadline slot — the explicit no-clock;
the checker judges a literal `""` there as exactly that,
and any other text as the Clock's fault it always was.
Payloads v1–v3 verify exactly as before. `deal_status`
reports `resolve` when the offer carries one. The checker
judges a literal rule statically (wrong shape, a bad
arbiter key, a seventh argument) in the position of its
deadline word.

**21.3 Dispute — `deal_dispute(id, note)`.** Either party
seals a `deal_dispute` record (act payload v2: the signing
stamp is inside the payload, so a dispute's timeliness is
itself testimony). Opening requires, at publish time and
again at derivation: the deal stands **accepted** or
**delivered** (an offered deal is refused BY NAME — the
offerer refunds, the counterparty walks); the deal is not
settled; and on a clocked deal the record's stamp is at or
before the deadline (a later stamp does not open; the deal
expired instead). The first timely dispute opens it;
further dispute records from either party are evidence in
the open dispute (evidence is not timeliness-bound; only
the opening is). Acts by a stranger never count, at
publish or at derivation, whatever they claim.

**21.4 The freeze.** While a dispute stands open the book
derives the state **`disputed`**, with precedence above
expired, delivered, and accepted. Consequences, all derived:
the escrow stays held (the balance derivation holds every
state except `refunded`/`expired`); a timely dispute stops
the clock — the deal does not derive expired while
disputed, even past its deadline; and the settlement acts
refuse BY NAME while the state stands: `deal_release`,
`deal_refund`, `deal_deliver`, `deal_accept`, `deal_expire`.
Only the dispute family moves a disputed deal.

**21.5 Resolution — `deal_resolve(id, outcome, note)`.**
`outcome` is `"release"` or `"refund"`; anything else is
refused BY NAME. Who may seal is the rule's: under mutual,
the two parties (a stranger's record never counts); under
arbiter, the named arbiter alone (a party's resolve under
an arbiter rule is refused BY NAME — its remedy is
evidence). When the rule fires, derivation settles the
deal: outcome `release` → state `released`, escrow to the
counterparty, **effective only if an in-time delivery
stands** (a release with no delivery behind it is recorded
but inert; the deal stays disputed); outcome `refund` →
state `refunded`, escrow to the offerer, delivery or none.
A resolved deal is settled; further dispute and resolve
acts refuse BY NAME. `deal_status` gains `disputes` (the
count of the parties' dispute records, when any) and
`dispute_outcome` (when a dispute resolution settled the
deal). Dispute and resolve records ride act payload v2,
except `deal_resolve`, whose payload is
`ola-deal-v3|resolve|deal|from|seq|note|at|outcome` — the
outcome is inside the signature, so a rewritten outcome
evaporates the record like any rewrite.

**21.6 What the exit does not do** (normative honesty, in
the position of §16's): the machinery enforces *that the
named rule fired*, never who was right; notes are testimony
and weighing them is the rule's work, not the derivation's;
a dispute whose rule cannot fire (a mutual pair that never
agrees, an arbiter who never seals) leaves the escrow
frozen — the price of no-holder, chosen in the offer,
before the fight, by both parties; settled deals, template
deals included, cannot be disputed.

**21.7 Backend positions.** Interpreter (eri3): carries
the exit whole — normative. JS (eric): carries it whole
(its deal book is the interpreter's mirror; a book that
ignored dispute records would mis-derive a frozen deal as
free, which no engine may do). VM (erivm): carries it —
the verbs are in its world set, dispatched through the
interpreter's own machinery, so the book it seals against
is the interpreter's. Native (erin): carries the pre-exit
Deal whole, and **refuses the exit by name** — a native
program calling a §21 verb faults `DEAL REFUSED` naming
the engine's position, a native `deal_offer` with a sixth
argument faults likewise, and a native deal book over a
ledger holding exit-family records (a dispute, resolve,
or expire record, or an offer carrying a rule) refuses BY
NAME rather than mis-derive; full native carriage of the
exit is the named follow-on. WASM (eriw): refuses the deal
family by name, the exit included, as before. Graph
(erigraph): encodes the new verbs as it encodes the deal
family — statements it cannot carry it refuses by name.
Check mode: the three verbs are inert, shaped like a deal
status, sealing nothing.

**Versioning.** MINOR-class: new verbs and one optional
offer argument riding existing grants; v1–v3 records
verify and derive exactly as before, and a program that
never touches the exit seals byte-identical testimony.

Proof: `proofs/prove_deal_exit.py` — clean settlement
unchanged; expiry's closing sealed and refused out of
turn; dispute freeze against release, refund, and the
clock; mutual resolution both ways (including a changed
mind); arbiter resolution; release-without-delivery
inert; tampered dispute, resolve, outcome, and rule
records evaporating by name.

## 22. Succession — attested continuity after key loss (Road v2 step 3, 2026-12-23)

A held identity whose key is lost is lost (§9's identities
are derived from keys; there is no reset). This section
builds the honest remainder: **succession of standing** —
a pre-sealed, publicly judgable claim to continuity. The
design page is `road-v2/STEP3-DESIGN.md` §2.

**22.1 Records.** A new signed record family in the
ledger: `succession_grant`, `succession_claim`,
`succession_revoke`. Payloads are
`ola-succession-v1|grant|from|seq|successor|silence|scope|at`,
`ola-succession-v1|claim|grant|from|seq|note|at`, and
`ola-succession-v1|revoke|grant|from|seq|at`; a record's
id is the sha256 of its payload (first 24 hex), signed —
a rewritten record evaporates like any rewritten record.
Every record carries its signing stamp inside the payload.

**22.2 The grant — `succession_grant(successor, silence, scope)`.**
Needs grant `identity`. Names one successor by pubkey
(refused BY NAME: oneself, a malformed key), a silence of
whole seconds > 0, and a scope text. The grantor's latest
grant by its own seq is its **standing grant**; earlier
grants are superseded, and claims against a superseded
grant do not stand.

**22.3 The claim — `succession_claim(grant_id, note)`.**
Only the named successor may seal one (anyone else is
refused BY NAME). A claim **stands**, by derivation from
the records alone, iff: the grant verifies and names the
claimant; the grant is the grantor's standing grant; no
revoke from the grantor stands stamped at or before the
claim; and the grantor's **stamped silence** has run —
judging only the grantor's stamped testimony in this
ledger (deal acts, clocked and ruled offers, succession
records), claim.stamp minus the grantor's last stamped
activity at or before the claim (the grant itself is the
floor of that activity) is at least the silence. The judgement needs no stated evaluation time: every fact
is a stamp inside a signed record, so any two judges
derive the same verdict on the same records. Publishing
refuses BY NAME a claim that cannot stand, naming the
reason (silence incomplete — and when it completes; a
revoked grant; a superseded grant); derivation re-judges
regardless, so a planted claim file derives to nothing.

**22.4 Revocation — `succession_revoke(grant_id)`.** The
grantor alone. A revoke stamped at or before a claim kills
the claim; a revoke after a standing claim does not
unstand it — history is not rewritten, and the status
reports both facts (`claim standing`, `grantor active
since`). Publishing a revoke after a claim stands is
refused BY NAME: there is nothing left to revoke.

**22.5 Reads.** `succession_status(grant_id)` and
`read_succession()` are free reads, in the position of
`deal_status`/`read_deals`: the status reports grantor,
successor, silence, scope, and the derived state —
`granted`, `claimed` (a claim stands), `revoked`,
`superseded`, `contested` (§22.8 — the position is
forked; the status names the other branches in
`contested_with`; §22.9 — a theft contest stands against
the grant; the status names the contestants in
`contested_by`) — plus the claim's stamp and note when one
stands. A §22.9 grant's status also reports its committed
policy (`challenge`, `witnesses`, `recovery` — the last
two as fingerprints), a superseding grant's
`supersedes`/`challenge_window`/`claimable_at`, a
recovery-restored grant's `recovery_restored`, and an
overridden claim's facts under `claim_overridden` with
the claim's own stamp and note preserved. A claim against an unknown or unverifying grant
is refused BY NAME at publish and derives to nothing in
the book.

**22.6 What succession is not** (normative honesty): it
transfers standing, never the key, the name, or the past —
the successor signs as itself, forever; it moves no assets
by itself (money and deals move only where a counterparty,
or a deal's own pre-sealed terms, honors the standing;
deal terms naming a successor are a future stone); it has
one successor per grant and no guardians quorum in this
form. And its limit, measured by the hostile battery
(cases (f)(i)/(f)(iii)) and stated without softening:
**succession survives key loss, not key theft** — a
superseding grant sealed with a stolen key is, to
derivation, the grantor changing its mind, and a claim
once stood cannot be revoked out from under the
successor. That sentence is the verdict for a grant line
that pre-commits nothing, and it stands for those lines
unchanged. For lines that pre-commit under §22.9 — a
challenge window, a contest franchise, a recovery key,
all sealed inside the grant before any theft — the
earned sentence is longer and conditional: **on a line
that pre-commits a challenge window and a recovery key,
succession survives key theft as well as key loss** —
a thief's superseding grant cannot ripen into a standing
claim inside the window, a franchised contest marks the
line CONTESTED until it resolves, and the recovery key
can un-stand even a claim that already stood, the
overridden claim remaining on the record as testimony.
Every word of that sentence hangs on the pre-commitment:
protection the grantor did not seal in advance does not
exist, and §22.9 claims nothing for a bare line.

**22.7 Backend positions.** Interpreter: carries whole —
normative. JS, native, WASM: **refuse the verbs by name**
(the family writes no record any other engine's books
read — money and deal derivations filter by kind in every
engine, so an uncarried succession record cannot
contaminate a balance; `proofs/prove_succession.py`
verifies the money and deal books are unmoved by a ledger
holding the family). VM: refuses by name (the family is
outside its world set). Graph: encodes the verbs as
calls, as it encodes the deal family — the graph carries
no ledger and executes nothing. Check mode: the sealing
verbs are inert, shaped like a succession status; the
reads are free.

**22.8 Contested positions — the fork refusal (H-program
item H-3, 2026-12-23).** §22.2's rule — the grantor's
latest grant by seq is its standing grant — has a hole the
hostile battery drove through (case (f)(iv)): two validly
signed grants at the **same** seq, sealed from two books
that had never seen each other (a replayed key is the
battery's route, but any partition produces it), merged
into one book that silently crowned one of them by record
order and named no conflict. A tie at a sequence position
is not a latest grant; it is a **fork**, and derivation
now treats it as one. Where the grantor's latest position
is claimed by two or more distinct unrevoked grants, **no
grant stands**: each branch derives state `contested`,
its status names the other branches (`contested_with`),
no claim stands on any branch, and publishing a claim
against one is refused BY NAME (`… is CONTESTED — …`).
The contest resolves only by the grantor's living word —
revoking all but one branch leaves the survivor standing
— or by abandonment of the line; it never resolves by
arrival order, file order, or a judge's preference. A
fork **below** a unique later grant does not disturb the
later grant's standing (the sequence rule, battery case
(f)(ii), holds exactly where the standing position is
unforked), but the forked pair still carry the fork's
name in their status: the conflict is testimony, not an
error to hide. If every branch of a fork is revoked, the
position is dead (`revoked`), not contested. And a claim
that stood on a branch in a partial book derives to
nothing once a fork at its position merges in — standing
is judged on the whole book a judge holds, the same
provisional-on-partial-books doctrine the Deal's merged
books already carry.

**Versioning.** MINOR-class: a new verb family under the
existing `identity` grant; no existing record format or
program changes meaning. (§22.8's fork ruling is the same
class: the tied case was unspecified — the old behaviour
was an artifact of record order, not a semantic any
program could rely on — and books holding no fork derive
identically.)

**22.9 Theft-hardening — pre-committed challenge windows,
contest franchise, and recovery keys (H-1 build,
2026-12-23; design `H1-SUCCESSION-THEFT-DESIGN.md`, the
owner's ruling taking all four recommendations).** The
hostile battery's (f)(i)/(f)(iii) verdicts named the hole:
a thief holding the identity key seals a superseding
grant naming its own accomplice, and derivation cannot
tell the thief's word from the grantor's. §22.9 adds no
detection — a stolen key's signature is valid — it adds
**friction and recourse the grantor pre-commits while
uncontested**, so a thief inherits the grantor's own
caution and cannot remove it.

*The policy lives in the grant.* `succession_grant` takes
three optional trailing arguments — a challenge window in
seconds, a list of witness keys, and a recovery key —
sealed into a version-2 grant payload
(`ola-succession-v2`). A grant with no policy seals the
version-1 payload, byte-identical to every grant sealed
before this section existed. Verification binds the
policy: the window is a whole number ≥ 0; witnesses are
distinct full keys, never the grantor; the recovery key
is named by its fingerprint (`ola:` + the first 16 hex of
its public-key hash — the key itself is never exposed by
the grant) and may be neither the grantor nor the
successor. A grant whose policy fields are malformed
evaporates at verification, like any tampered record.

*The window (ruling 1A).* A **superseding** grant — one
whose predecessor at the previous sequence position named
a **different** successor — is not claimable until
`grant.at + window`, where the window is read from the
**predecessor grant's** committed `challenge` field (a
recorded narrowing of the design stone, which offered the
predecessor's silence parameter as a fallback: protection
flows from pre-commitment only, and a silence period is a
timing parameter, not a commitment — see the stone's
dated addendum). No committed field means window 0: no
friction, exactly the pre-§22.9 world. A same-successor
renewal is never a supersession and takes no window,
however large the committed challenge. While a
supersession is unripe, the predecessor remains the
line's effective grant — its claim can still stand, the
line is never headless — and derivation judges claims
against the grant effective **at the claim's own stamp**,
so a claim planted inside the window derives to nothing
even after the window closes. Publishing a claim against
an unripe supersession is refused BY NAME, naming the
moment it becomes claimable. A forked predecessor
position commits nothing (window 0): §22.8 owns forks.

*The franchise and the contest (rulings 2A/2B, 3A).* Two
new records, `succession_contest` and
`succession_withdraw`, and one more, `succession_reaffirm`.
A contest may be sealed against a **superseding** grant
only, by a holder the predecessor grant's policy names:
the predecessor's successor (2A), or a witness in its
committed witness list (2B). Anyone else's contest is
refused BY NAME at publish (`no contest franchise`) and
derives to nothing planted. While any contest stands
unwithdrawn and unanswered, the superseding grant derives
state `contested` — the §22.8 machinery and name, reused:
no claim stands on it, and publishing a claim against it
is refused BY NAME as CONTESTED, naming the contestants.
A contest ends three ways: its author withdraws it
(`succession_withdraw`); the grantor reaffirms the
contested grant (`succession_reaffirm`) — an answering
act that also restarts the silence clock from its own
stamp, the price of overriding one's own witnesses; or a
recovery act names the grant (§22.9 below), which ends
every contest on it. A contest is a brake, not a verdict:
it cannot crown anyone, and it cannot be aimed at a
non-superseding grant at all.

*The recovery key (ruling 4A).* `succession_recover(grant_id)`,
signed by the key whose fingerprint the grant committed,
**un-stands the line**: derivation walks the line back to
the grant the act names, which becomes effective at every
stamp, and any claim that stood on a later grant of the
line is **overridden** — reported in the status
(`claim_overridden`, with the claim's stamp and note
preserved), never erased, the same doctrine as §22.4's
grantor-returned report. The restored grant's status
carries `recovery_restored`. Recovery is the one act that
reaches a claim already standing (§22.4's revoke cannot),
and it exists only where the grantor pre-committed it:
on a line whose grants name no recovery key the verb is
refused BY NAME (`no recovery policy`), and the (f)(iii)
verdict — FAILED, no in-protocol recovery — remains that
line's honest verdict, demonstrated in the proof, not
just stated. A recovery act is itself a record: a stolen
recovery key is a second theft, and the design does not
pretend otherwise; the keys are separate so that one
theft is not automatically both.

*Line exclusivity.* A succession line carries at most one
standing claim. Claims are judged in stamp order against
the grants effective at their stamps, and a claim on a
later grant of a line whose earlier grant already carries
the standing claim derives to nothing — standing, once
stood on a line, is not claimed twice (the §22.4 doctrine
— history is not rewritten — extended across the line).

**Backend positions.** Interpreter: carries whole —
normative. JS, native, WASM: **refuse the four new verbs
by name** (§22.7's position, extended). VM: refuses by
omission. Check mode: the new verbs are inert, shaped
like a succession status; the checker knows all four.

**Versioning.** MINOR-class, by the standing procedure:
cross-version judging against pristine 2.7.0 passed in
both directions (receipt chains sealed by each runtime
judged VALID by the other; the ledger-snapshot
differential byte-identical except three additive status
fields — `supersedes`, `challenge_window`, `claimable_at`
— on the corpus's sole superseding grant, no state,
balance, or claim verdict moved). Plain grants seal
byte-identical v1 payloads; the v2 payload exists only
where a policy was committed. Hence **2.8.0**.

Proof: `proofs/prove_h1.py` — the design's five
pre-registered acceptance tests, unedited: the window
refuses the thief's claim and names its moment; the
heir's contest marks the line CONTESTED; the recovery
key un-stands a claim that already stood while a bare
line demonstrates it cannot; a legitimate supersession
ripens after the window; a same-successor renewal takes
no window; reaffirmation ends a contest in one act;
griefing contests from strangers derive to nothing;
every other engine refuses the new verbs by name; a
tampered window evaporates its grant. The hostile
battery's (f)(i)/(f)(iii) cases still earn FAILED **on
the battery's own bare lines**, by design — the flips
live where the pre-commitment lives, in `prove_h1.py`.

Proof: `proofs/prove_succession.py` — a claim standing
after sealed silence; a claim too early refused with the
completion time named; a stranger's claim refused; a
revoked grant's claim refused and deriving to nothing; a
superseded grant's claim likewise; a tampered grant
evaporating; the grantor's return reported beside the
standing claim, never erasing it; the money and deal
books unmoved.

## 23. Identity revocation — an identity ends its own voice (H-program item H-2, 2026-12-23)

Before this section Eri had no verb to strike an identity:
the only revocation in the system was §22.4's, over grants.
A byte-copied key therefore spent freely and every
derivation accepted it — the signature verifies, because
the key IS the voice (hostile battery case (a), graded
FAILED). This section builds the missing verb, with its
limits stated in the same breath as its power.

**23.1 The record.** One new signed record kind in the
ledger: `identity_revocation`. Its payload is
`ola-revocation-v1|from|tseq|dseq|sseq|at|reason`; its id
is the sha256 of the payload (first 24 hex), signed — a
rewritten record evaporates like any rewritten record.
The three positions are the revoking identity's **next
sequence position in each ledger family at sealing time**:
`tseq` over the transfer family (transfer/issue/escrow/
release/refund records it authored), `dseq` over the deal
family, `sseq` over the succession family — in each case
the seq its next act in that family would have carried.
`at` is the sealing stamp and `reason` a free text; both
are testimony for human judges. The derivation boundary
is the positions, never the stamp, so no stated evaluation
time enters the judgement (§22.3's discipline).

**23.2 The verb — `identity_revoke(reason)`.** Needs grant
`identity`. It seals a revocation of the identity the
program IS: the record is signed by the key it kills and
the verb takes no target, so **no party can revoke another
identity** — not a counterparty, not a roster keeper, not
an arbiter. A keeper's roster strike remains what it
always was, a judge-side policy; this record is the
identity's own act, and derivation itself honours it.
Sealing a second revocation is refused BY NAME (an
identity is revoked once; the record stands). There is no
un-revoke: the recovery path for a revoked identity is
§22 succession sealed BEFORE the revocation, or a new
identity — never an erasure.

**23.3 The judgement.** In any book holding a valid
revocation for key K with positions (tseq, dseq, sseq):
an act authored by K sequenced **at or after** its
family's position has no voice — it moves no balance,
opens and settles no deal, grants and claims nothing.
An act sequenced **before** its position stands exactly
as it stood: revocation is prospective, and the thief's
early spends remain history (they are the evidence the
revocation answers). Where several valid revocations
from one key stand in a book, the boundary is the
earliest position claimed in each family — distress
signals from one key combine toward refusal, never
toward licence. Publish-time, a book holding the record
refuses the revoked identity's new acts BY NAME
(`IDENTITY REVOKED: …`), across transfer, issue, the deal
verbs and the succession verbs alike. `identity_revoked
(pubkey)` is a free read, in the position of
`succession_status`: it reports whether a revocation
stands in this book, and its positions.

**23.4 What revocation is not** (normative honesty).
(a) **It cannot prove who sealed it.** Holder and thief
hold the same key; either can seal the record. That is
the safe direction — sealing it ends the voice for both,
and the thief gains nothing by it but the loss of their
own access — but no sentence may claim the revocation
identifies the legitimate holder (TRUST-DISCOVERY-DESIGN
principle 6). (b) **It protects only judges who hold
it.** The record distributes as an ordinary ledger file,
by the same copy/merge machinery as every other record;
a judge whose book lacks it derives the revoked
identity's later acts as valid, and the window is exactly
the distribution gap — measured, not hidden, in the
proof. (c) **It does not reach backwards.** Acts sealed
before the boundary stand in every judge, forever; a
party who settled with the thief before the revocation
landed holds a real settlement and a real loss, and the
record is their evidence, not their remedy. (d) A
revocation claiming an artificially early position
voids more of the identity's own history in judges
holding it — scorched earth by the key's holder, whose
power to burn the identity's funds outright (spend to a
dead key) the system already grants; the boundary a
judge honours is the record as sealed, and §4.2-style
pre-committed recovery policies (TRUST-DISCOVERY-DESIGN)
remain the designed answer, not this verb.

**23.5 Backend positions.** Interpreter: carries whole —
normative. JS, native, WASM: **refuse the verbs by name**
(the judgement is derivation over the whole record set,
which is the interpreter's; an uncarried revocation record
cannot contaminate another engine's books — every
engine's derivations filter records by kind). VM: refuses
by name (outside its world set). Graph: encodes the verbs
as calls, as it encodes the succession family. Check
mode: `identity_revoke` is inert, shaped like a revocation
status; `identity_revoked` is a free read.

**Versioning.** MINOR-class: a new verb and record kind
under the existing `identity` grant; ledgers holding no
revocation derive identically under the old and new
judges, and no existing record format or program changes
meaning.

Proof: `proofs/prove_revocation.py` — the battery's case
(a) scenario flipped (pre-revocation spends stand,
post-revocation acts voiceless in a holding judge across
all three families), the stale judge measured still
accepting, publish-time refusals by name, a second
revocation refused, a tampered revocation evaporating
with its boundary, the heir's claim standing across the
grantor's revocation, and JS/native/WASM/VM refusing the
verbs by name.

## 24. Derivation cost — junk costs what junk is worth (H-program item H-4, 2026-12-23)

Derivation is the Road's judgement, and before this
section every judgement re-read and re-verified the whole
ledger directory: the hostile battery's case (d) measured
5,000 junk records (half unverifiable garbage, half
validly signed self-transfers by the spammer) stretching
one derivation from 0.028s to 55.567s — a ≈2,000x tax,
linear in junk, paid by every judge in every fresh
process. Correctness never moved; practicality did. The
fix is three layers, none of which may move a verdict:

**24.1 One parse.** The ledger directory is parsed once
per directory state (fingerprint: name, size, mtime per
file) and the parsed records are shared by every family
view, instead of each view re-listing and re-parsing the
directory on every call.

**24.2 Relevance-scoped verification.** A derivation
verifies only records that can affect its answer. A
balance derivation verifies transfer records touching
the key (either side) and the deals the key is a party
to — records between strangers cannot move this balance
nor count toward this sequence, by the balance formula
itself, so skipping their mathematics changes no
verdict; it declines to pay for it. Publish-time sequence
counts and stamped-activity reads are scoped to their
author the same way. The succession book is never
scoped: standing is a property of whole grantor lines.

**24.3 The verdict cache.** Signature verdicts are
remembered — in-process, and on the judge's own machine
across processes (`~/.eri-verify-cache.json`, or
`$OLA_VERIFY_CACHE`; `off` disables it) — keyed by the
sha256 of the full (signature, message, key) triple. A
tampered record is a different triple and is verified
fresh: the cache can never upgrade a record, only
remember a judgement already made about these exact
bytes. The cache is judge-local state, never testimony:
it is not a record, it never leaves the machine, and
deleting it costs time, never correctness.

**The invariant, and its proof:** verdicts are identical
with every layer on or off — the battery scenario derives
the same state and balances clean and spammed, scoped
derivations agree with unscoped ones on every key and
deal of a rich ledger, and warm-cache verdicts equal
cold ones. What remains, stated plainly: a judge deriving
a heavily spammed key's OWN balance pays the first
verification of every record touching that key (they
might be real; there is no honest shortcut), amortized
by §24.3 to once per judge machine; and nothing here
rate-limits a citizen's sealing — the tax is removed,
not the flood.

**Versioning.** MINOR-class: no record format, program,
or verdict changes; derivation returns the same world,
faster.

Proof: `proofs/prove_h4.py` — the battery's case (d)
rebuilt exactly (identical verdicts; 0.406s against the
battery's recorded 55.567s on the same shape), scoped/
unscoped agreement on the snapshot corpus, and the disk
cache measured cold vs warm with a tamper control.

## 25. WRITABILITY-006 candidate forms (CANDIDATE — not a shipped section)

Owner's rulings of 2026-12-28 on the writability-006 acceptance
list, implemented in the writability-006 candidate tree only.
Nothing in this section describes a shipped release.

- **Loop control (item 1).** `break` and `continue` are real
  statements: `break` exits the innermost enclosing loop,
  `continue` skips to its next turn (a continued turn counts
  toward the loop safety budget, as a completed one does).
  Both are CONTEXTUAL keywords: the claim is only a bare
  `break` / `continue` in statement position inside a loop
  body. Every other use of the words — a `let` name, a read,
  an index, a call — is an ordinary name, exactly as before,
  so existing programs that use them as variables are
  unaffected. A function boundary resets the claim: inside an
  `fn` (or lambda, example, or parallel branch) body, the
  words are ordinary names again, and an unbound one faults
  `undefined name 'break'` — loop control belongs to the loop
  in its own function. Inside `atomic`, the signals propagate
  like `return` (no rollback, no commit receipt — the standing
  treatment of control signals there).
- **Single-quoted text (item 2).** `'...'` is a text literal
  of any length, tokenized exactly as `"..."` (same escapes).
  Sugar only: the canonical hand is double-quoted (§11
  renderings — unparse and every sealed or measured form —
  emit `"..."` only). Purely additive: `'` could not appear
  as code in any earlier program.
- **The absence literal (item 6).** `nothing` is spellable.
  An unbound use of the name `nothing` IS the absent value;
  a bound use is the variable (the name resolves first — the
  contextual rule, judged at the moment of use, so a use
  before a later `let nothing` in the same body reads the
  literal). The value prints as `nothing`, its shape is the
  `nothing` shape, `type_of` returns `nothing`, and it is
  equal only to itself — never to `false`, `0`, `""` or `[]`,
  which truthiness alone could not say. `null` remains
  refused (`undefined name 'null'`). Assigning to an unbound
  `nothing` faults as assigning to any undefined name.
- **text.split (item 7).** `std/text` gains `split(s, sep)`:
  a literal separator (never a pattern), empty fields kept
  (leading, inner and trailing), and an empty separator
  refused by the function's `requires len(sep) > 0` vow —
  `VOW BROKEN in text__split(): requires failed — …`. The
  module's own `replace` and `lines` ride on it.
- **Refused, unchanged (items 3 and 4).** Tuple literals and
  unpacking, and record method-call sugar, were refused by
  the same rulings and are NOT implemented: `(10, 2)` still
  faults at the comma, `for (a, b)` still faults at the name,
  and `totals.has_key(name)` still faults `cannot read index
  has_key here`. Item 5 (`//`) is not in this candidate: it
  ships separately as 2.10.2, and this candidate's base
  (2.10.1) still faults it by name; a rebase onto 2.10.2 is
  owed when that ship lands.
