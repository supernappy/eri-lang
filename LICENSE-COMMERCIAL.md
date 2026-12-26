# COMMERCIAL TERMS — the testimony layer (notice, not contract)

License option (b), selected by the owner 2026-12-24.

The Eri **language** — engines, checker, standard library —
is open under the Apache License 2.0 (see `LICENSE`). The
**receipt verifier and the receipt-format draft** are carved
out under permissive MIT terms (see `standard/LICENSE`), so
anyone can verify Eri testimony without Eri infrastructure
and without a commercial license.

What is **not** granted by either of those licenses is the
testimony layer *as a service*:

- hosted verification of receipt chains as a service to
  third parties;
- a hosted registry / public verify endpoint operated for
  third parties;
- hosted runtime / residency operated for third parties;
- enterprise guardrails offered as a product.

Operating those services commercially requires a separate
commercial agreement with the copyright holder. The
machinery those services are operated with — `eriserve.py`
(road/registry server) and `erirun.py` (residency runner)
— is **not carried in this tree**; it is held privately
under these commercial terms, and is listed here and in
`LICENSE-MAP.md` so the boundary is visible in the tree
itself.

This file is a **notice of the split, not the commercial
contract**. The actual commercial terms have not been
drafted; drafting them, and legally defining the
open/commercial boundary so it is enforceable (including the
open boundary items listed in `LICENSE-MAP.md`), is
owner/counsel work that remains outstanding. Nothing in
this notice restricts any right granted by `LICENSE` or by
`standard/LICENSE`.
