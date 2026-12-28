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
> `LICENSE-MAP.md`). The 2.9.9 distribution
(2026-12-27) hardens the signature-declaration
surface (TESTIFY 005), composed onto the 2.9.8
line. A receipt's sidecar declares its signature
format and profile; on the shipped 2.9.6, 2.9.7,
and 2.9.8 lines a duplicated format or profile
key was silently absorbed by the parser — the
identical-duplicate forms were accepted as valid
declared — and a key present with a null value
was read as absent, in one form standing as a
silent compatibility acceptance. The declaration
surface now parses the sidecar pair-preservingly:
a duplicated key refuses as malformed
(duplicate_format / duplicate_profile) whether
the values agree or differ, and a null-valued
key refuses by name (format_null / profile_null),
never read as absent and never reaching the
compatibility branch — on the engine, the
standalone verifier, and the browser verifier
alike. TESTIFY 005's battery passes in full on
this toolchain (145/145 records, the 25 control
constructions unmoved) and its regression corpus
holds. The 2.9.8 resolver repair is carried
unchanged — a module resolves under its .eri
name first, the pre-rename .ola name as legacy
fallback — as are the 2.9.7 capsule
authentication and TESTIFY 004's authenticated
profile declarations.
The engine seals as 2.9.9, and every chain still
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
