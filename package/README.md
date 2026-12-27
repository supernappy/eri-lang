# Eri — the `eri-lang` distribution

**Eri** (Ẹ̀rí — Yoruba for *testimony, evidence, witness*) is a
programming language for the AI era: vows, grants, examples, and
sealed receipt testimony in every program, across three backends
(interpreter, JavaScript compiler, native compiler) that agree.

This package, **`eri-lang`**, is the stranger-installable
distribution of the full Eri toolchain: the `eri` command, every
`eri*.py` tool, the `std/` library shelf, and the SPEC / STDLIB /
README documents, carried verbatim from the source tree.

> **Status: name claimed; announced 2026-12-25.** This
> distribution was built and proven locally, and the `eri-lang`
> name was claimed on PyPI and npm with the 2.8.0 artifacts on
> 2026-12-25. The project was announced on 2026-12-25
> (ANNOUNCEMENT.md in the public repository). **License: SELECTED** (2026-12-24): Apache-2.0 for the
> core, commercial terms for the hosted layer — see the
> `LICENSE` file in this package and `LICENSE-MAP.md`. **This
> release, 2.9.1, is a packaging patch on Eri 2.9** — the
> language is unchanged from 2.9.0 (replay bindings,
> strict JSON/CSV ingestion, code-point text semantics on
> every backend, the `eri run --checked` gate, boundary
> declarations (VBD)). 2.9.1 corrects the developer
> guide's release wording and adds the standalone Eri-free
> receipt verifier to the wheel at
> `toolchain/standard/verify_receipts.py` — the same
> verifier the repository and the npm artifact carry at
> `standard/verify_receipts.py` — so the independent
> receipt check now runs from a PyPI install alone. It
> ships with the Eri developer skill included
> (`toolchain/developer-skill/`). On the recorded 13-task
> bench the native backend is fastest on 12 of 13 tasks,
> the thirteenth a dead heat. The language version is
> Eri 2.9; the distribution version is 2.9.1 (the engine
> seals as 2.9.0).
>
> **2.9.2** fixes the three gaps an independent deep trial
> found in 2.9.1, each reproduced before it was fixed.
> (1) Pinned packages: installing a package now records a
> per-file inventory of the extracted tree in the lockfile;
> re-adding verifies the installed tree against it and
> refuses a changed, missing, or extra file BY NAME (the
> archive hash alone never verified the working tree), and
> `eri run --checked` enforces the same inventory before
> the check gate. A checked run's genesis also binds the
> lockfile/package identity beside the dependency digests.
> (2) The check gate: program output produced while
> checking is routed to stderr under `check --json`, so
> stdout carries exactly one JSON verdict object, and an
> unreadable verdict refuses a checked run with a named
> fault (gate-output contamination) instead of no name.
> (3) The wheel's `toolchain/standard/` now ships the VBD
> companions — `vbd_eri.py`, `vbd_judge.py`,
> `vbd_profile.json` — beside `verify_receipts.py`, so
> declaration emit and judge run from a PyPI install
> alone. And the engine now reports its own release
> version: the distribution is 2.9.2 and the engine seals
> as 2.9.2. That last change has a stated consequence —
> 2.9.0 and 2.9.1 deliberately sealed byte-identical
> testimony, so the same program produced the same genesis
> under both; a 2.9.2 genesis names 2.9.2 and therefore
> differs. Cross-version chain-head equality no longer
> holds; every chain still verifies on its own record,
> exactly as before.
>
> **2.9.3** closes the three narrower gaps an independent
> follow-up trial found in 2.9.2 (REPAIR-INVENTORY-001).
> (1) A checked run now recomputes each pinned package's
> inventory digest from the installed tree before sealing
> and refuses by name on disagreement
> (INVENTORY_DIGEST_DISAGREES; file-set differences are
> named INVENTORY_FILE_ADDED / INVENTORY_FILE_REMOVED) —
> 2.9.2 sealed the lockfile's stored digest unexamined.
> (2) Inventory coverage widens to loadable files in
> cache directories and to directory links resolved
> inside the tree; a link escaping the tree refuses as
> INVENTORY_LINK_ESCAPES. (3) Judgment-time inventory
> recomputation is promoted into the standalone verifier
> (`--tree`) and the verifier agent's `binding_check`
> route; a receipt sealed before this repair keeps
> exactly the claim it was sealed under — judged without
> a tree, its inventory component is reported
> INVENTORY_NOT_RECOMPUTED, never silently upgraded. The
> bindings' shape is unchanged: for an honest tree the
> sealed digest is byte-identical to 2.9.2's. The engine
> seals as 2.9.3.

Eri was named **Ola** until 2026-12-21. Testimony is never
rewritten: chains, receipts, and identities sealed before the
rename keep their historical `ola:` prefixes exactly, and every
verifier accepts them forever. Source files keep the `.ola`
extension.

## Install

Prerequisites, stated plainly:

- **Python 3.9 or newer** — the toolchain is Python; this is the
  only hard requirement.
- **Node.js** — only if you want to *run* programs compiled with
  `eri build-js`. The interpreter needs no Node.
- **A C compiler** (e.g. `cc`/`gcc`/`clang`) — only for
  `eri build-native`.

The one documented install command for a stranger, once the owner
publishes:

```
pipx install eri-lang
```

(pipx keeps the toolchain in its own environment and puts `eri` on
your PATH. `pip install --user eri-lang` also works.)

**How the local proof differs from a stranger's future run — the
only difference:** the proof in `prove_package.py` installs from
the locally built artifact file instead of from the public index:

```
pipx install ./eri_lang-2.0.0-py3-none-any.whl
```

Same package, same bytes, same install machinery. The registry
step has since been exercised for the name claim: `eri-lang`
2.8.0 was uploaded to PyPI and npm on 2026-12-25, so the
stranger's install above now resolves against the public
index. What has *not* been taken is the owner's announcement —
the publication decision — which remains the owner's call.

## Why the name is `eri-lang`, not `eri`

The language and its command are plainly **Eri** / `eri`. The
*distribution* name is qualified, because the bare name is taken:

- npm, name `eri`: **taken** (an existing package — someone's
  personal design system).
- Direct registry checks run **2026-12-21** (ERI Improvements
  Item 4), by the registries' own APIs —
  `GET https://registry.npmjs.org/<name>` and
  `GET https://pypi.org/pypi/<name>/json`:
  - `eri` → HTTP 200 on **both** npm and PyPI (taken on both).
  - `eri-lang` → HTTP 404 on **both** npm and PyPI —
    **`eri-lang` is apparently free as of 2026-12-21** on both
    registries. "Apparently free" is the strongest claim a check
    can make: checking reserves nothing, and a name can be taken
    by anyone at any time until the owner actually publishes.

So the distribution is `eri-lang` on every registry the story
touches (PyPI for the install above; npm if a JS-side artifact is
ever distributed), while the language and the command stay Eri /
`eri`.

**Update, 2026-12-25:** the owner claimed the name. `eri-lang`
2.8.0 was uploaded to PyPI and npm on 2026-12-25; the name is
now held by this project on both registries. The checks above
stand as the record of how the name was chosen.

## What the version numbers promise

The distribution version is the language version: **`eri-lang`
2.0.0 is Eri 2.0** (`eri version` reports `eri 2.0`). One
exception, by design: a packaging release may correct the
distribution's own text or metadata without touching the
language — **2.8.2 is such a release; the language it carries
is Eri 2.8.0**, and `eri version` reports 2.8.

- **MAJOR** — a breaking change: language semantics change in a
  way that can refuse or re-judge an existing program, **or** the
  receipt/testimony format changes in a way older verifiers
  cannot read. (Historical `ola:`-prefixed testimony stays
  verifiable forever — that promise survives any MAJOR.)
- **MINOR** — backward-compatible additions: new verbs, new std
  modules, new checker faults that only fire on programs that
  were already refused or could not be written before.
- **PATCH** — fixes with no semantic change: a program that ran
  before runs identically, sealing identical testimony; only
  defects (wrong output, crashes, wrong wording) change.

A **package pin** (`eri pkg add name@version`) promises something
different and stronger: **exact bytes**. The registry entry binds
the version to one SHA-256 over the archive; the fetch verifies
that hash before unpacking and refuses any other bytes by name.
A pin never floats: there is no "latest". If the bytes change,
the version must change, and the lockfile (`eri.lock.json`) makes
any silent change a named refusal.

## Packages: pin and fetch

A registry is a plain JSON file mapping name → version →
`{sha256, location}` (a path relative to the registry file, a
`file://` URL, or an `http(s)://` URL — no public hosting is
implied or required):

```
eri pkg pack ./greeter --name greeter --version 1.0.0 --registry ./registry.json
eri pkg add greeter@1.0.0 --registry ./registry.json --into ./my-project
```

`add` fetches the exact pinned version, verifies the archive's
SHA-256 **before unpacking** (a tampered archive is refused by
name, and nothing is unpacked), unpacks into
`<into>/greeter/`, and records the pin in `<into>/eri.lock.json`
(name, version, sha256, location, and the registry's own identity:
absolute path + SHA-256 of the registry file). Re-running `add`
re-verifies against both the registry and the lockfile and
changes nothing when the pin already stands; a lockfile that
disagrees with the pinned hash is refused by name.

Fetched packages compose with the standing import loader — there
is no parallel loader. A program in the project imports the
fetched module by the ordinary local-module rule (a file beside
the importing program):

```ola
import "greeter/greeter"

print greeter.greet("world")
```

The interpreter, the checker, and the JS compiler all resolve
that import through the one module loader in `eri3.py`. (The
native backend refuses imports by name — its standing position,
unchanged.)

## What the announcement would still require

Stated plainly, so nobody mistakes the name claim for a
launch:

1. **The owner's announcement.** The name is claimed and the
   artifacts are uploaded; the public announcement — the
   publication decision — remains the owner's call and has not
   been taken. Nothing here authorizes it.
2. **A license decision — taken.** On 2026-12-24 the owner
   selected option (b): Apache-2.0 for the core, commercial
   terms for the hosted layer, with the receipt verifier and
   the receipt-format draft carved out under permissive terms.
   See `LICENSE` and `LICENSE-MAP.md`.
3. **Reserving/uploading the name — done.** The `eri-lang`
   project was created on PyPI and on npm, and the 2.8.0
   artifacts were uploaded to both, on 2026-12-25.
