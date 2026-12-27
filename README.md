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
> `LICENSE-MAP.md`). The 2.9.3 distribution
> (2026-12-27) closes the three narrower gaps an
> independent follow-up trial found in 2.9.2: a checked
> run now recomputes a pinned package's inventory digest
> from the installed tree before sealing and refuses by
> name on disagreement; inventory coverage extends to
> loadable files in cache directories and to directory
> links resolved inside the tree; and judgment-time
> inventory recomputation is promoted into the standalone
> verifier (`--tree`) and the verifier agent's
> `binding_check` route. Receipts sealed before this
> repair keep exactly the claim they were sealed under.
> The engine seals as 2.9.3; for an honest tree the
> sealed inventory digest is byte-identical to 2.9.2's,
> and every chain still verifies on its own record.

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
