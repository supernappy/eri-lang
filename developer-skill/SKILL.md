---
name: eri-lang
description: Write, check, run, and verify programs in Eri (ẹ̀rí), the testimony-first programming language for AI-written code — vows, grants, budgets, shapes, and signed receipt chains. Use this skill whenever a task involves creating, editing, reviewing, running, or debugging an Eri program (.ola file), using Eri's standard library, or verifying/replaying Eri receipts, even if the user does not name the language explicitly. It teaches the settled post-REPAIR-001 semantics, which are ahead of the published eri-lang 2.8.2 package — read the version notice first.
---

# Eri — developer skill

> **VERSION NOTICE — READ FIRST.** This skill describes **Eri 2.9
> after the REPAIR-001 repairs** — the 2.9 line released as
> `eri-lang` 2.9.0 on Dec 26, 2026 (PyPI and GitHub; 2.9.1 was a
> packaging patch on that release; 2.9.2 fixed the
> three gaps an independent deep trial found in 2.9.1;
> 2.9.3 closed the three narrower package-verification
> gaps the follow-up trial found in 2.9.2 — a checked
> run recomputes a pinned package's inventory digest
> from the installed tree before sealing and refuses by
> name on disagreement, inventory coverage extends to
> loadable files in cache directories and to directory
> links resolved inside the tree, and judgment-time
> recomputation rides in the standalone verifier
> (`--tree`) and the verifier agent's `binding_check` —
> 2.9.4 taught the replayer the v1
> signature profile: a sidecar is verified under the
> profile its signature was made under, degenerate
> signature material is refused by name under the
> eri-strict-1 posture, and every replay verdict names
> the profile it judged — and this package, 2.9.5,
> adds the opt-in execution capsule: `eri run
> --capsule` serves every code load of a checked run,
> at every epoch, from a verified materialization of
> the gate-verified trees, with writes into the
> capsule refused by name and the receipt's bindings
> committing to the capsule's identity; the engine
> seals as 2.9.5 — 2.9.6 gives a receipt's signature
> an authenticated profile declaration: a fresh seal's
> sidecar declares its format (ola-signature-2) and
> its profile inside the signed message itself, judges
> verify a declared sidecar under its declared profile
> only and refuse unknown declarations by name, and a
> declaration-less historical sidecar is judged by
> inference under a compatibility policy the verdict
> names, which the consumer can pin against or decline
> outright; the engine seals as 2.9.6 — 2.9.7
> authenticates the capsule: the complete
> materialization manifest is authenticated
> against a commitment held outside the run's
> writable boundary before any epoch reads the
> capsule, the manifest and commitment identities
> are sealed in the receipt so a judge can
> re-perform the authentication, non-regular files
> in capsule mode are refused by name, and loads
> execute the very bytes that were checked; the
> engine seals as 2.9.7 — 2.9.8 repairs the module
> resolver's rename residue: a module resolves
> under its .eri name first — the name the package
> installer installs — with the pre-rename .ola
> name as a legacy fallback, so a fetched package
> imports end to end while pre-rename packages
> keep working, and prove_package is hardened
> (its build step asserts the built artifacts'
> identity, and its step results are written on
> every exit path); the engine seals as 2.9.8 —
> 2.9.9 hardens the signature-declaration
> surface: a duplicated format or profile key
> in a receipt's sidecar refuses as malformed
> (duplicate_format / duplicate_profile) and a
> null-valued key refuses by name (format_null /
> profile_null), never read as absent, on the
> engine, the standalone verifier, and the
> browser verifier alike; the engine seals as
> 2.9.9 — 2.10.0 (TOKEN-DESIGN-PASS-002) adds
> the compound forms to the interpreter and
> the checker: `get(m, k, default)` with
> presence semantics, counted ranges
> `range(start, stop[, step])` with named
> faults — repairing the 1-arg builtin's
> silent discard of extra arguments — list
> and text slicing, `fill(n, v)`, the
> conditional expression, `+=` and `-=` as
> exactly their longhand, `sum(xs)`, infix
> `in` / `not in`, else-if chains, lambda
> expressions carrying no
> `requires`/`ensures`, and parallel
> declaration and assignment; the checker's
> audits walk the new forms, none of the
> forms is a power, and the forms are
> interpreter and checker surface only — the
> JS backend refuses the new syntax by name
> at compile time, and its own 1-arg `range`
> is unchanged, so compiled `range(1, 4)`
> still prints `[0]` there; the engine seals
> as 2.10.0 — 2.10.1 (COMPOSE-2101) composes
> the two capsule repairs onto 2.10.0:
> capsule materialization's loose-file
> surface serves `.eri` modules first with
> `.ola` as legacy, so a loose `.eri`
> module beside the entry program is
> served in capsule mode on the same terms
> as a loose `.ola`
> (REPAIR-CAPSULE-LOOSE-ERI-001); and a host
> module is screened against its
> registration — by placement inside the
> toolchain's own tree, or by a
> registration record presented
> out-of-band (`eri host register`) —
> before any import, refusing by name
> (HOST_REGISTRATION_REFUSED) with the
> refusal stating that it was not imported
> and none of its code ran, under threat
> model eri-capsule-tm-3
> (REPAIR-HOST-REGISTRATION-001); the
> engine seals as 2.10.1 — 2.10.2
> (TOKEN-DESIGN-PASS-003, with the owner's
> writability-006 acceptance of item 5)
> adds floor division `//`: Python floor
> semantics, exact on big integers, an
> integer result for integer operands,
> and named faults for a zero divisor,
> for non-number operands, and for
> whole-tensor operands — carried by the
> interpreter, the VM and the JS compiler
> (through an exact BigInt helper, never
> the verbatim operator) and refused by
> name by the native and WASM compilers,
> whose C-double number model cannot
> carry the form's exact big-integer
> semantics; and ships the canonicalizer
> as a tool — `eri canon` (ericanon.py)
> rewrites verbose-hand Eri into the
> canonical hand without changing program
> outputs, its transforms shape-checked
> and every firing logged; the engine
> seals as 2.10.2 — 2.10.3
> (WRITABILITY-006 and WRITABILITY-008,
> on the owner's acceptance rulings)
> adds the forms AI writers reach for:
> break and continue as contextual
> keywords — ordinary names outside loop
> bodies — single-quoted text literals
> as sugar for the double-quoted
> canonical hand, the spellable absence
> literal nothing (tested specifically
> with == nothing; null still refused by
> name), and text.split(s, sep) as a
> standard-library function; tuples and
> record method sugar stay refused, by
> the same rulings; refusal messages
> teach — an unknown standard member, or
> a mispairing of the sort family or of
> text.split, refuses under the same
> fault name with the nearest real form
> named, acceptance unchanged; and
> text.join(parts, sep) and
> text.parse_int(s) join the text module
> — parse_int strict, digits only after
> an optional minus, anything else
> refused by name before the walk; the
> engine seals as 2.10.3). It is **ahead of the published `eri-lang` 2.8.2
> package**. Where Eri 2.9 differs from 2.8.2, this skill teaches
> 2.9 and names the difference. The differences are: **(1) replay
> bindings** — a run's genesis now commits to the source, its
> dependency digests, the invocation arguments, and the printed
> output, and replay refuses by name on a mismatch (2.8.2 seals no
> bindings; its chains are what this skill calls *legacy scope*);
> **(2) strict JSON and CSV ingestion** in the standard library
> (2.8.2's JSON parser silently substituted `?` for `\u` escapes,
> accepted duplicate keys last-wins, and its CSV reader collapsed
> duplicate headers and concatenated post-quote junk); **(3) Unicode
> code-point text semantics** on every backend (in 2.8.2 the backends
> disagreed about what `len` counts); **(4) `eri run --checked`**,
> which seals the check gate's pass into the run's genesis (new in
> the settled tree). Code written from this skill that relies on
> these behaviors will **not** behave the same under the published
> 2.8.2 package.

## What Eri is

Eri (Ẹ̀rí — Yoruba for *testimony, evidence, witness*) is a
programming language built for the AI era: an alternative to the
languages AI writes in today (Python, JavaScript), judged on speed,
memory, and — above all — whether machine-written code can be
*believed*. Its answer to that last question is structural, not
aspirational: a program declares what it is allowed to do (grants),
what must be true when its functions run (vows), and how much it may
spend (budgets); the runtime judges every declaration on every call,
and every judgment is sealed into a signed, hash-chained receipt
that any stranger can verify without trusting the machine that ran
the program.

Eri is one language with several backends that are required to
agree: a tree-walking interpreter (the normative engine), a
JavaScript compiler, a native compiler (via C), a bytecode VM (a
run-mode engine of the interpreter), and a WASM template backend.
Source files carry the `.ola` extension — a deliberate holdover from
the language's former name, Ola (renamed 2026-12-21); receipts pair
to programs by filename, and sealed testimony keeps its historical
`ola:` identity prefix forever. Testimony is never rewritten.

## The core mental model

Six ideas carry the whole language. Everything else is detail.

1. **Programs** are `.ola` files: top-level statements, `fn`
   definitions, and declarations. A program runs on any backend;
   its printed output and its testimony (beyond the genesis
   provenance block — see *Parity*, below) are the same on each.

2. **Vows** are `requires` / `ensures` clauses on a function,
   judged at runtime on *every* call, in *every* backend. A broken
   vow stops the program with the vow named and the values shown:
   `VOW BROKEN in withdraw(): requires failed — (amount <= balance)
   with balance=50, amount=100`. Vows are not assertions you can
   compile away; they are the function's contract, enforced as law.

3. **Shapes** are data types that cannot exist in an invalid form:
   field types plus `where` rules, validated at construction and at
   every mutation. A valid change is welcome; an invalid value is
   refused at the moment it is attempted, not discovered later.

4. **Grants** are capability declarations at the top of the
   program: `grant money`, `grant files`, and their kin. A program
   may touch money, files, the network, or a server **only** if it
   declared the power. The checker refuses undeclared powers before
   the program runs; the runtime refuses them again if the checker
   was bypassed (`CAPABILITY DENIED: pay() needs 'grant money'`).

5. **Budgets** are declared limits judged as law (`budget money
   200`). Crossing one faults the program (`BUDGET EXCEEDED`) and,
   inside an `atomic { … }` block, rolls back *every* effect in the
   block — payments and file writes alike: all-or-nothing.

6. **Receipts (testimony)** are the point. Every vow judged, every
   power used, every grant, budget, and rollback seals an entry in
   a hash-chained receipt file (`<program>.receipts.json`, plus a
   `.sig.json` signature where the backend signs). A current run's
   **genesis binds the run**: source digest, dependency digests, a
   salted commitment to the invocation arguments (the commitment,
   never the arguments), backend provenance, and a sealed
   commitment to the printed output. Verification is independent:
   a standalone Eri-free verifier (`standard/verify_receipts.py`,
   plain Python) judges any chain and reports its scope — `bound`,
   `partial`, or `legacy` — without running Eri at all.

## Syntax essentials

Eri is a small, brace-and-keyword language. The smallest complete
program:

```ola
print "hello, eri"
```

Functions, variables, control flow:

```ola
fn fib(n) {
  if n < 2 { return n }
  return fib(n - 1) + fib(n - 2)
}

let i = 0
while i <= 10 {
  print "fib(" + i + ") = " + fib(i)
  i = i + 1
}
```

(Verified as `examples/hello-fib.ola` — identical output on the
interpreter, the JS backend, and the native backend.)

The distinctive constructs, each shown at its smallest complete
size:

**Vows** ride between the signature and the body:

```ola
fn withdraw(balance, amount)
  requires amount <= balance
  ensures result >= 0
{
  return balance - amount
}
```

**Grants and budgets** are top-of-program declarations:

```ola
grant money files
budget money 200
```

**Shapes** validate at birth and at every mutation; `where` rules
are part of the type:

```ola
shape Order {
  item: text
  price: cents
  qty: count where qty > 0
}

let o = Order { item: "Morning Bouquet", price: 3500, qty: 1 }
o.qty = 3        # a valid change is welcome
```

(Verified as `examples/shapes.ola`.)

**Atomic blocks** make a group of effects all-or-nothing:

```ola
atomic {
  pay(131, "Juniper & Rye")
  write_file("note.txt", "order placed: 131")
  pay(150, "Juniper & Rye")   # crosses the budget: everything undoes
}
```

(Verified as `examples/atomic-budget.ola`: the run faults with
`BUDGET EXCEEDED`, `note.txt` does not exist afterwards, and the
receipt chain still seals and verifies — the rollback is itself
testimony.)

**Examples** are executable checks that live in the source. They
are the testing mechanism (see *Testing*, below):

```ola
example "shares are exact cents" {
  check split(1200, 3) == 400
}
```

**Modules**: `import "std/json"` for the standard library,
`import "helper"` for a sibling file `helper.ola`; calls are
namespaced (`json.parse(...)`, `helper.greet(...)`). Importing a
module runs *its* examples first — a module whose examples fail is
refused at import, everywhere (see *Testing*).

**Values and text.** Numbers, text, booleans, `nothing` (JSON
`null` becomes `nothing`), lists `[1, 2, 3]`, records
`{item: "Cake", price: 48}` with field access `rec.price`. Text is
a sequence of **Unicode code points** on every backend: `len`,
indexing `s[i]`, iteration (`for c in s`), and `text.slice(s, a, b)`
all count code points — `"é😀xy"` with a combining accent has
`len` 5, and `s[2]` is the 😀. (There is no `s[a:b]` slice syntax;
use `text.slice`.) String concatenation is `+`; `upper` / `lower`
are core builtins. The full card is
`reference/syntax-quick-reference.md`.

## The standard library

Eleven modules under `std/`, imported by path and called through
their namespace: **text, lists, records, math, json, csv, regex,
path, http, time, stats** — 140 public functions, indexed with
signatures in `reference/stdlib-index.md`. Every module carries
examples that are proven at import. Two modules carry semantics an
agent must know cold:

**std/json is strict by default.** `json.parse` decodes `\uXXXX`
in full — including surrogate pairs, which combine into the one
supplementary-plane character — and refuses, by name: lone or
invalid surrogates, bad escapes, numbers outside the grammar
(`01`, `1.`, `.5`, `+1`, `NaN`, `Infinity`), unescaped control
characters, trailing characters, and **duplicate object keys**
(`duplicate key 'a' in JSON object`). Nothing is silently
substituted or repaired. The one leniency is a separate, explicitly
named opt-in: `json.parse_lenient` (duplicate keys last-wins; every
other strictness still applies). `json.try_parse` never faults: it
returns `{ok: true, value: ...}` or `{ok: false, error: "<named
reason>", position: <0-based index>}`.

**std/csv is strict the same way.** Duplicate headers are refused
by name with position (`CSV row 1, column 2: duplicate header
'a'`); characters after a closing quote other than a comma, a line
end, or whitespace-then-one-of-those are refused (`CSV row 2,
column 1: unexpected character after closing quote` — the input
`"10"999` never becomes `10999`). `csv.try_parse` mirrors
`json.try_parse`'s shape (without the `position` field).

Both behaviors are verified identical on the interpreter and the
JS backend (`examples/strict-json.ola`, `examples/strict-csv.ola`).

## Running, checking, replaying, verifying

The `eri` command is one wrapper over the engine tools:

| Command | What it does |
|---|---|
| `eri run <file.ola> [--receipts] [--checked] [-- args...]` | Run on the interpreter. `--receipts` writes `<file>.receipts.json` (+ signature). Arguments after `--` are the program's `program_args()`. |
| `eri check <file.ola> [--json]` | The static check gate: grants cover powers, names resolve, vows are well-formed, and the program's examples are judged. Moves nothing. |
| `eri build-js <file.ola> [-o out.js]` | Compile to JavaScript. Run it with `node out.js [--receipts]`. |
| `eri build-native <file.ola> [-o out]` | Compile to a native binary (via C). Run it with `./out [--receipts]`. |
| `eri verify <receipts.json>` | Verify a chain and its signature; names the broken link if one is broken, and states the chain's scope. |
| `eri replay <file.ola> <receipts.json> [-- args...]` | Re-derive a run from its testimony and compare, entry by entry. |
| `eri version` | The language version and its change notes. |

**Checked runs.** Plain `eri run` does **not** gate on the
program's own examples (long-standing, deliberate behavior — see
*Testing*). `eri run --checked` runs the full check gate on the
exact source first; a failure refuses the run (`CHECKED RUN
REFUSED`, the program never executes), and a pass is **sealed into
the genesis** as `bindings.check` — verdict, example and check
counts, and the same source/dependency digests the bindings carry —
so the record itself proves the gate passed on the judged source.

**Replay and bindings.** For a bound chain, replay checks *before*
executing and refuses by name, each refusal a distinct verdict:

- `REPLAY REFUSED — SOURCE CHANGED` — the program file no longer
  matches the source digest sealed in the genesis;
- `REPLAY REFUSED — DEPENDENCY CHANGED: '<spec>'` — an imported
  module no longer matches its sealed digest;
- `REPLAY REFUSED — ARGUMENTS CHANGED` — the arguments supplied
  after `--` do not match the sealed commitment (the record commits
  to the arguments without revealing them — re-supply the
  originals);
- `REPLAY REFUSED — OUTPUT DIFFERS` — the replay ran, but its
  printed output does not match the sealed output commitment
  (this is how a nondeterministic program — one printing `now()`,
  say — is caught: the record proves the original output, and the
  replay cannot reproduce it).

A successful replay ends `REPLAY PROVEN` with the chain head
identical to the original run. **Legacy scope:** chains sealed
before bindings existed carry no commitments. They verify and are
labeled `LEGACY` — they prove the recorded events, not the source,
its dependencies, the arguments, or the output. Never describe a
legacy chain as proving more than that.

**The standalone verifier.** `standard/verify_receipts.py` is an
Eri-free Python verifier (the receipt format's reference judge,
carved out permissively with the format draft). It reads a chain
and reports a JSON verdict — `VALID` / broken / `MALFORMED` — with
the head, the signer, and a `bindings` reading: scope
(`bound` / `partial` / `legacy`), what is committed, the backend
that sealed it, and the output commitment read back. Use it when
the judge must not be Eri itself.

**Parity — say it exactly.** Backends agree on printed output and
on testimony *beyond the genesis provenance block*: same entries,
same kinds, same details, same stdout. They do **not** produce
identical chain heads across backends, because a bound genesis
names its backend (and native leaves arguments uncommitted by
design — the native backend refuses `program_args` by name, so it
has no argument channel to commit to). Replay of any chain, on any
backend, reproduces that chain exactly. Two more backend facts,
verified: the interpreter and native backends **sign** their
chains; the JS backend's chains are bound and valid but **unsigned
testimony**. The WASM backend seals source and dependency digests
but stands **PARTIALLY BOUND** by construction — its host has no
runtime channel for an argument or output commitment — and says so
in the record rather than sealing sentinel values.

## Testing — examples are the gate

Eri has no separate test framework bolted on; the `example` blocks
in the source *are* the tests, and the check gate judges them.

- **Module examples gate at import, everywhere.** When any program
  imports a module, the module's examples run first. A failure is
  a refusal at import: `MODULE REFUSED: 'badmod' failed its own
  example "triple triples"`. This applies on every backend and
  cannot be switched off. Consequence for library code: a module
  whose examples are wrong is unusable, not merely untested.
- **A program's own examples are the check gate's law.**
  `eri check` judges them (and reports `examples: N checks passed
  across M example(s)`); a failing example fails the check.
  Plain `eri run` skips the program's own examples — a program
  with a lying function and a catching example will still run
  plainly (verified: `examples/checked-gate.ola` prints its main
  line under plain `run`, and is refused under `--checked`).
- **`eri run --checked` is the binding path**: gate first, refusal
  on failure, the pass sealed into the genesis on success.
  Whether plain `run` should one day default to checked is an open
  owner decision (the repair program recommended against flipping
  it silently); today, opt in explicitly when the binding matters.
- **Inside an example**, `check <expr>` is the assertion; a failed
  check or a broken vow inside an example is reported with the
  example's name and the values involved.
- The checker also *proves* what it can statically (a vow fragment
  in linear integer arithmetic is judged with counterexamples when
  refuted) — but a `NOT_JUDGED` or `REFUTED` *static proof* line is
  information, not a failure: the runtime vow still judges every
  call. The check gate fails on faults, undeclared powers, and
  failing examples.

## Limitations — stated as plainly as the capabilities

- **Speed, honestly scoped.** On the project's 13-task benchmark
  suite, the native backend is fastest on **9 of 13** tasks. Not
  13 of 13. A re-judgment of the four losses is in progress; until
  it lands, claim 9/13 and no more.
- **Receipts are not free.** Sealing testimony costs on the order
  of **≈7 µs per receipt** class — small, real, and paid on every
  judged event.
- **Evidence base.** The performance and parity evidence is
  **Linux x86-64** evidence. Other platforms are unmeasured, not
  known-broken and not known-good.
- **One operator.** Eri is built and run by one operator today.
  Independent use exists (outside reviewers have installed the
  published package and run their own programs), but there is no
  ecosystem yet: **no public playground, no VS Code extension**, no
  searchable online stdlib reference. This skill exists partly
  because of that gap.
- **Case mapping on the native backend is ASCII-only.** The
  interpreter (and, in our probes, the JS backend) map case with
  full Unicode rules — `upper("café")` is `CAFÉ`. The native
  backend's `upper` / `lower` and the text ports' case verbs map
  ASCII only — natively, `upper("café")` is `CAFé`. Length,
  indexing, slicing, and iteration are code-point-correct on all
  three; case mapping is the named exception.
- **Dual-witness means divergence detection only.** Where two
  witnesses are involved, agreement proves the two records match;
  it does not create independent trust domains.
- **Verification covers records, not truth.** A valid chain proves
  what a program did and what it printed, under the vows and
  grants it declared. It does not prove the paperwork the program
  processed was true — a malformed invoice can sit under a
  perfectly valid chain. Never present a verified chain as
  verifying the truth of its inputs.
- **The hosted layer is not in the open distribution.**
  `eri serve` / `eri reside` are the commercial hosted layer; the
  Apache-2.0 distribution does not carry them, and its CLI says so
  where they are named. Do not write code that depends on them
  from the open package.
- **Check the installed version against this skill.** The 2.9
  line was released as `eri-lang` 2.9.0 on Dec 26, 2026 (PyPI
  and GitHub; npm follows once its registry hold lifts);
  everything in the version notice at the top — bindings,
  strict ingestion, code-point parity, `--checked` — is in
  that release. If the human you are helping has only an older
  published package (2.8.2 or earlier), say which behaviors
  will differ instead of letting them discover it.

## Files in this skill

- `SKILL.md` — this briefing.
- `reference/syntax-quick-reference.md` — the syntax card,
  extracted from SPEC.md.
- `reference/stdlib-index.md` — every public stdlib function with
  its signature, extracted from STDLIB.md and the `std/` sources.
- `examples/` — verified programs: `hello-fib.ola` (the basics),
  `vows-and-grants.ola` (grants, vows, examples, paying),
  `shapes.ola`, `atomic-budget.ola` (budgets and rollback),
  `strict-json.ola` / `strict-csv.ola` (the strict ingestion
  contract), `unicode-text.ola` (code-point semantics),
  `program-args.ola` (arguments and replay),
  `checked-gate.ola` (the example that plain `run` skips and
  `--checked` refuses), `stdlib-tour.ola` (five modules at work),
  and `examples/modules/` (import, the module-example gate, and a
  module refused at import).
