# LICENSE MAP — which terms cover which part of this tree

License option (b), selected by the owner 2026-12-24:

- **Apache License 2.0** (`LICENSE` at the tree root) — the
  core: the language, the engines, the checker, the standard
  library.
- **MIT** (`standard/LICENSE`) — the carve-out: the Eri-free
  receipt verifier and the published receipt-format draft, so
  independent verification never depends on Eri
  infrastructure or on a commercial license.
- **Commercial terms** (`LICENSE-COMMERCIAL.md`) — the
  testimony layer as a *service*: hosted verification,
  hosted registry, hosted runtime, enterprise guardrails.
  Those are offerings, not files; the machinery that exists
  to run them is listed below.

## Assignment by path

| Path | Terms | Notes |
|---|---|---|
| `eri`, `eri3.py`, `eri4.py`, `eric.py`, `erin.py`, `eriw.py`, `erivm.py`, `eriid.py`, `erigen.py`, `erigraph.py`, `eriforge.py`, `eripkg.py`, `eritools.py`, `eriui.py`, `erifront.py`, `erivbd.py` | Apache-2.0 | The toolchain: interpreter (normative), checker, JS / native / WASM / VM engines, identity, tools, and the VBD composition point. |
| `std/` | Apache-2.0 | The standard library (`.eri` sources). |
| `examples/`, `conformance/`, `proofs/` | Apache-2.0 | Example programs, the conformance corpus and runners, proof batteries. Sealed artifacts inside them (receipts, signatures) are historical records, not code. |
| `package/` | Apache-2.0 | The `eri-lang` distribution (`package/LICENSE` is the same Apache-2.0 text). |
| `SPEC.md`, `STDLIB.md`, `README.md`, `RELEASE-NOTES.md`, `ANNOUNCEMENT.md` | Apache-2.0 | Product documentation: the specification, the standard-library reference, the front door, the release notes, the announcement. |
| `standard/verify_receipts.py`, `standard/RECEIPT-STANDARD-DRAFT.md`, `standard/vbd_eri.py`, `standard/vbd_judge.py`, `standard/vbd_profile.json` | **MIT (carve-out)** | See `standard/LICENSE`. The VBD profile, judge, and composition ride in the carve-out with the verifier they declare and judge beside. |
| `eriserve.py`, `erirun.py` | **Commercial layer machinery — not carried in this tree** | The road/registry server and the residency runner — the machinery a hosted verification / registry / runtime service is operated with. Held privately under `LICENSE-COMMERCIAL.md`; listed here so the boundary is explicit. |

## Open boundary items — NOT silently assigned

The option-(b) split is only enforceable if its boundary is
legally defined (the caveat recorded with the license
decision). The following placements are genuinely ambiguous;
they are flagged here for the owner's / counsel's ruling
rather than decided by this map:

1. **The bridge machinery (SPEC §16)** lives *inside* the
   core engine files (`eri3.py`, `eric.py`, `erin.py`). It
   conducts outside engines under grant — arguably testimony
   *service* machinery, but inseparable from the Apache-2.0
   files that contain it. No file-level split is possible
   without restructuring the engines.
2. **The identity / deal / succession layer (the Road
   semantics, SPEC §21–§24)** likewise lives inside
   `eri3.py`. The hosted Road is a service; the semantics
   are core-file code.
3. **`eripkg.py` and the package-registry format** are
   dual-use: the client is a core tool any user runs
   locally; a *hosted* registry operated for others would
   be the commercial layer. The file is assigned Apache-2.0
   above; the service, if offered, is commercial.
4. **The in-engine `verify` command** (`eri3.py`) performs
   the same judgment as the carved-out verifier. It rides
   with the core (Apache-2.0); the standalone verifier is
   the carve-out exhibit. Two implementations, two licenses,
   one judgment — deliberate, but worth counsel's eye.
5. **`eriserve.py` / `erirun.py`** are also runnable
   self-hosted by anyone. Their assignment to the
   commercial layer follows the recorded license
   decision's own words ("the hosted verification/registry machinery");
   whether the *files* or only the *operated service* are
   commercial is exactly the boundary a lawyer must draw.
6. **`erigraph.py`** (sealed graphs) is testimony-adjacent;
   assigned Apache-2.0 provisionally.
7. **Legacy names in operational surface**: the identity
   store directory `.ola/`, the `OLA_*` environment
   variables (e.g. `OLA_IDENTITY`), and the genesis
   producer namespace `"ola:"` are unchanged by the rename.
   The first two are storage/config surface, not identity
   strings; the third is part of the sealed format
   (downgrade D-g). Flagged so nobody mistakes them for
   un-renamed identities.
