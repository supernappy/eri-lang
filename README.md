# Eri

**Eri** (Ẹ̀rí — Yoruba for *testimony, evidence, witness*) is a
programming language for the AI era: the best alternative to the
languages AI writes in today — faster, leaner with memory, and
built so that machine-written code can be *believed*.

> **Status: name claimed; announced 2026-12-25.** The
> `eri-lang` name was claimed on PyPI and npm with the 2.8.0
> artifacts on 2026-12-25. The project was announced on
> 2026-12-25 (ANNOUNCEMENT.md in this repository). **License: SELECTED** (2026-12-24): Apache-2.0 for the
> core, commercial terms for the hosted layer (see
> `LICENSE-MAP.md`). The 2.10.2 distribution
> (2026-12-28) ships the canonicalizer as
> a tool and adds floor division `//`
> (TOKEN-DESIGN-PASS-003, with the owner's
> writability-006 acceptance of item 5).
> `//` is Python floor division: exact on
> big integers, an integer result for
> integer operands, and named faults for
> a zero divisor (the ARITHMETIC FAULT),
> for non-number operands, and for
> whole-tensor operands. It is carried by
> the interpreter, the VM and the JS
> compiler — which routes it through an
> exact BigInt helper, never the verbatim
> operator (in JavaScript `//` would
> begin a comment) — and is refused by
> name by the native and WASM compilers,
> whose C-double number model cannot
> carry the form's exact big-integer
> semantics. The canonicalizer
> (`eri canon`, ericanon.py) rewrites
> verbose-hand Eri into the canonical
> hand without changing program outputs,
> its transforms shape-checked and every
> firing logged; its measured standing
> (TOKEN-MEASUREMENT-003, the 24-program
> corpus) is a median 1.196x Python /
> 1.023x JavaScript for canonicalized
> programs against the bare language's
> 1.272x / 1.224x on the same ruler — the
> tool's numbers, not the bare language's.
> The 2.10.3 distribution
> (2026-12-28) adds the forms AI writers
> reach for (WRITABILITY-006 and
> WRITABILITY-008, on the owner's
> acceptance rulings): break and continue
> as contextual keywords — ordinary names
> outside loop bodies — single-quoted text
> literals as sugar for the double-quoted
> canonical hand, the spellable absence
> literal nothing (tested specifically
> with == nothing; null still refused by
> name), and text.split(s, sep) as a
> standard-library function. Tuples and
> record method sugar stay refused, by
> the same rulings. Refusal messages now
> teach: an unknown standard member, or a
> mispairing of the sort family or of
> text.split, refuses under the same fault
> name as before with the nearest real
> form named — acceptance unchanged, only
> the message grows. And text.join(parts,
> sep) and text.parse_int(s) join the text
> module — parse_int strict: an optional
> leading minus, then digits only,
> anything else refused by name before
> the walk.
> The 2.10.1 distribution
> (2026-12-27) composes the two capsule
> repairs onto 2.10.0. Capsule
> materialization's loose-file surface now
> serves `.eri` modules first, with `.ola`
> as legacy, so a loose `.eri` module
> beside the entry program is served in
> capsule mode on the same terms as a
> loose `.ola`
> (REPAIR-CAPSULE-LOOSE-ERI-001). And a
> host module is screened against its
> registration — by placement inside the
> toolchain's own tree, or by a
> registration record presented
> out-of-band (`eri host register`) —
> before any import, and an unregistered
> or mismatched module refuses by name
> (`HOST_REGISTRATION_REFUSED`) with the
> refusal stating that it was not imported
> and none of its code ran, under threat
> model eri-capsule-tm-3
> (REPAIR-HOST-REGISTRATION-001, the
> owner's §4.4 ruling). Registration
> custody is SAME-OPERATOR; the record's
> authority is its placement. The 2.10.0
> compound forms are carried unchanged.
> The 2.10.0 distribution
> (2026-12-27) adds the compound forms
> (TOKEN-DESIGN-PASS-002) to the interpreter
> and the checker: `get(m, k, default)` with
> presence semantics in core, counted ranges
> `range(start, stop[, step])` with named
> faults — repairing the shipped wart that
> silently discarded extra arguments
> (`range(1, 4)` returned `[0]`) — list and
> text slicing, `fill(n, v)`, the conditional
> expression, `+=` and `-=` as exactly their
> longhand, `sum(xs)`, infix `in` / `not in`,
> else-if chains, lambda expressions carrying
> no `requires`/`ensures`, and parallel
> declaration and assignment, with every
> right-hand side evaluated before any
> binding. The checker's audits walk the new
> forms as they walk the old, and none of the
> forms is a power. The forms are interpreter
> and checker surface: the JS compiler
> refuses the new syntax by name at compile
> time and the new builtins loudly at run
> time, and the JS backend's own 1-arg
> `range` is unchanged, so compiled
> `range(1, 4)` still prints `[0]` there.
> TOKEN-MEASUREMENT-002 measures this
> release's Eri legs BEHIND under all four
> tokenizers, with every median improved.
> The 2.9.9 declaration hardening, the 2.9.8
> resolver repair, and the 2.9.7 capsule
> authentication are carried unchanged.
The engine seals as 2.10.3, and every chain still
verifies and replays on its own record.

Eri was named **Ola** until 2026-12-21. One rule from the
rename matters everywhere: **testimony is never rewritten.**
Chains, receipts, and identities sealed before the rename keep
their historical `ola:` prefixes exactly, and every verifier
accepts them forever.

## The shape of it

- **Vows** — `requires` / `ensures` on every function, judged on
  every call, in every backend.
- **Grants** — a program touches money, files, the network, or a
  server only if it declares the power at the top; the checker
  refuses undeclared powers before the program runs.
- **Examples** — the spec the machine reads first; a program whose
  examples fail does not run.
- **Receipts** — every vow judged and every power used seals a
  hash-chained, signed receipt. Any stranger can verify a run's
  testimony without trusting the runner.
- **Budgets, atomic blocks, shapes** — declared limits judged as
  law; all-or-nothing across money and files; values validated at
  birth and at every mutation.
- **One language, three backends** — the interpreter (`eri3.py`),
  the JavaScript compiler (`eric.py`), and the native compiler
  (`erin.py`) agree: the conformance corpus (43 cases) passes
  identically on interpreter and JS, and receipts chain to the
  same heads.

## The tools

| Command | Tool | What it does |
|---|---|---|
| `eri run` | `eri3.py` | run a program, seal its testimony |
| `eri check` | `eri4.py` | judge a program before it runs |
| `eri verify` | `eri3.py` | verify any receipt chain, by name of the broken link |
| `eri replay` | `eri3.py` | re-derive a run from its sealed receipts |
| `eri build-js` | `eric.py` | compile to JavaScript |
| `eri build-native` | `erin.py` | compile to a native binary |
| `eri canon` | `ericanon.py` | rewrite a program into the canonical hand |
| — | `eriforge.py` | the Forge: spec in → verified, receipted program out |
| — | `eritools.py` | the MCP seat (`eri_check`, `eri_run`, `eri_verify`, …) |
| — | `erigraph.py` | programs as sealed graphs — the Alien Form |
| — | `eriserve.py` | the road: testimony-first, no links (commercial hosted layer — not carried by this distribution; see `LICENSE-MAP.md`) |

The specification is [SPEC.md](SPEC.md); the release notes
are [RELEASE-NOTES.md](RELEASE-NOTES.md); and the project's
worked evidence ships in this tree, under `proofs/` and
`conformance/`.

Source files keep the `.ola` extension for now — receipts pair to
programs by filename, so the extension is a migration of its own
(see the packaging notes in RELEASE-NOTES.md). Identities are still minted
under the historical `ola:` prefix; that too is a named, pending
decision, not an oversight.
