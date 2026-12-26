# RECEIPT CHAINS — a language-neutral format for testified execution

**DRAFT 0.1 — 2026-12-24. PRIVATE. Inside the publish fence: this is
a working draft for the owner's decision, not a launch, not a
public specification, and not an invitation to implement against
yet.**

Provenance: drafted under the Eri credibility program (item 8),
from the due-diligence review's receipts-standard verdict
(2026-12-23): Eri's chain format is *Eri-shaped with a portable
core* — a foreign producer, given only the format description and
RFC 8032, emitted a chain Eri's own judge accepted as VALID. This
draft writes down that portable core as a producer-neutral format,
and designs out the four Eri-dependencies the review named: the
judge being one implementation, the `ola:`-prefixed identity
namespace, the unversioned signature domain, and the absence of
any observed-vs-claimed distinction in the format.

## 1. The chain

A receipt chain is a JSON array of entries. Each entry is an
object:

    { "i": <int>, "kind": <string>, "detail": <string>,
      "prev": <string>, "hash": <string>,
      "data": <string, optional> }

- `i` is the entry's place in the chain, counting from 0.
- `prev` is the previous entry's `hash`. Entry 0's `prev` is the
  literal string `GENESIS`.
- `hash` is the lowercase hex SHA-256 of the UTF-8 encoding of
  the canonical pipe form:

      i | kind | detail | prev            (no data)
      i | kind | detail | prev | data     (data present)

  with `i` rendered in decimal, fields joined by a single `|`,
  no escaping (a `detail` or `data` containing `|` is legal; the
  form is a hash input, not a parse format).
- `detail` is a string. Producers SHOULD keep it a single line.
- `data`, when present, MUST be a string (never a nested JSON
  value). Producers that bind structured data SHOULD use
  canonical JSON inside the string: keys sorted, no spaces
  (`separators=(",", ":")`), UTF-8. The chain hash binds the
  string exactly as written; canonicalization is the producer's
  convention, stated here so independent producers converge.
- The chain's **head** is the last entry's `hash`.

A verifier MUST NOT interpret `kind` beyond §2 and §3: kind
vocabularies are the producer's, and an alien vocabulary is not
a defect. Verification is recompute-and-compare, nothing else.

## 2. The authority block (entry 0)

A conforming chain SHOULD open with an entry of kind `genesis`
whose `detail` is the canonical JSON (keys sorted, no spaces)
of an **authority object** declaring the run's authority:

    { "leg": 1,
      "producer": {"name": <string>, "version": <string>},
      "source_sha256": <hex string>,
      "grants": [<string>, ...],
      "budgets": {<string>: <number>, ...},
      "policy": { ... producer-defined ... },
      "ceilings": { ... host-imposed limits, producer-named ... } }

Rules:

- The block binds what was DECLARED and what the host IMPOSED,
  never a value the run happened to compute. A declared value
  that is itself computed is bound as `{"expr": "<source text>"}`.
- A verifier that finds a `genesis` entry MUST check that its
  detail is exactly the canonical re-serialization of its parsed
  JSON (a non-canonical block is a malformed block, reported by
  name) and MUST report the block's contents with its verdict.
  A verifier MUST NOT reject a chain for lacking the block:
  chains sealed before the block existed verify in their own
  terms (see §5).
- Eri's implementation (v2.6) emits this block with its
  declarations under the keys `hand` / `bridge` / `sessions` /
  `retain` (its policy), host ceilings under `ceilings`
  (`hand_root`, `hand_allow`, `bridge_root`, `bridge_allow`),
  and its identity as `"eri": <version>`; a future Eri revision
  aligns the identity key to `producer`. The block's SHAPE —
  source hash + declared authority + host ceilings + producer
  identity, in canonical JSON, at entry 0 — is the standard's;
  the policy vocabulary inside it is the producer's.

**Bindings (REPAIR-001, 2026-12-25).** The authority object MAY
carry a `bindings` object committing the run to what it ran:

    "bindings": {
      "v": 1,
      "deps":    [{"spec": <string>, "sha256": <hex>}, ...] | null,
      "args":    {"salt": <32 hex>, "commit": <64 hex>} | null,
      "backend": {"engine": <string>, "runtime": <string>},
      "output":  "sha256-v1"
    }

- `deps` digests the resolved transitive dependency sources
  (raw file bytes), so a replayer can check the libraries, not
  only the program. `null` commits to nothing.
- `args` is a salted hash commitment to the invocation
  arguments — sha256(salt ‖ canonical JSON of the argument
  list). The record never carries the arguments themselves.
  The salt SHOULD be derived from the program (its source and
  dependency digests), not random: a chain format whose runs
  are reproducible must not let a per-run random value make
  every head unique. A derived salt makes commitments
  program-bound (no precomputed matching across programs);
  it is not encryption — a holder of the record can test a
  guessed argument list against the commitment for that
  program. Producers MUST document this where they seal it.
- `backend` is provenance. A verifier MUST NOT refuse a chain
  for a backend difference: cross-backend replay is lawful.
- `output` names the output-commitment method. Under
  `sha256-v1` the run seals an entry of kind `output` as its
  last-but-one entry, detail exactly
  `output commitment sha256=<hex> bytes=<n> lines=<n>`, the
  digest over the exact bytes the run's print statements
  wrote to stdout, in emission order.
- A verifier MUST report the binding scope with its verdict:
  `legacy` (no `bindings` — the chain proves its recorded
  events only), `bound` (source, dependencies, arguments and
  an output commitment all sealed), or `partial` (naming the
  committed and uncommitted components). A `bindings` block
  that is present but malformed is a MALFORMED verdict,
  named — a broken claim does not pass silently. Absence of
  the block is never a failure (§5).

## 3. Observed vs claimed — in the format

Testimony is worth only what it distinguishes. An entry is an
**observation** when it records the producer's own act or
judgment (a run boundary, a power exercised, a check judged).
An entry is a **claim** when it records an assertion the
producer did not itself observe — an operator's statement, a
third party's attestation, a derived conclusion.

- Claims MUST be sealed with kind exactly `claim`. The detail
  SHOULD name the claimant.
- Every other kind is an observation by construction.
- A verifier MUST report claims separately from observations
  and MUST NOT present a claim as an observed fact. A chain
  whose only support for a statement is a `claim` entry
  testifies that the claim was MADE, not that it is true.

## 4. Signing — versioned domain

A chain MAY be accompanied by a signature sidecar, a JSON
object:

    { "pubkey": <hex>, "head": <hex>, "signature": <hex> }

The signature is Ed25519 (RFC 8032) over the **domain-separated
message**:

    "receipt-chain-v1:" + head

signing the head as UTF-8 text. The domain prefix is part of
the standard: a receipt-chain signature can never be confused
with a signature over the same bytes in any other protocol.

- **Legacy profile.** Eri chains sealed before this draft sign
  the bare head (no domain prefix). A verifier MUST accept the
  legacy profile for historical chains and MUST say which
  profile verified (`signature_profile: "v1"` or `"legacy"`).
  New producers MUST use the v1 domain.
- The signer identity is the fingerprint of `pubkey`: the first
  16 hex chars of its SHA-256, reported under the producer's
  declared namespace when the authority block declares one
  (Eri's namespace is `ola:`), otherwise as bare hex. The
  namespace is a display convention, never part of verification.
- Unsigned chains are legal testimony. A verifier asked to
  require a signer MUST refuse an unsigned chain by name
  (`signer_required_but_absent`), never silently downgrade.

## 5. Compatibility

- Judging is schema-agnostic: a verifier recomputes links and
  interprets nothing else. Chains without an authority block,
  chains with alien kind vocabularies, and chains signed under
  the legacy profile all verify in their own terms, forever.
- A verifier MUST name the entry at which a chain breaks
  (`BROKEN at entry N`) and MUST distinguish: malformed file,
  broken link, non-canonical authority block, missing required
  signer, invalid signature, signature over a different head.
- Replay — re-executing a run from its testimony — is a
  producer-side discipline and is OUT OF SCOPE for this format.
  The format carries what replay needs (entry 0's authority
  block is re-enacted verbatim by Eri's replay); it does not
  standardize how any producer replays.

## 6. What this draft deliberately does not do

- No kind taxonomy beyond `genesis` and `claim` is reserved.
- No transport, registry, or anchoring protocol is specified.
- No claim is made that any second implementation exists yet
  beyond the reference verifier beside this draft
  (`verify_receipts.py`, written from this document alone,
  sharing no code with Eri's judge).

## 7. Boundary declarations (VBD)

*(Added 2026-12-25 by the VBD implementation.)*

A verification result over a chain MAY be accompanied by a
**boundary declaration**: a statement, by the judge that
produced the result, of exactly what that result does and
does not establish. The declaration is the eleven-field
envelope of the VBD profile:

    { "vbd": <profile version>, "result_type": <string>,
      "subject": { ... }, "verdict": { ... },
      "issued_at": <timestamp>,
      "demonstrated": [ ... ], "assumed": [ ... ],
      "excluded": [ ... ], "unknown": [ ... ],
      "coverage": { ... }, "profile": { ... } }

The declaration is carried BESIDE the result, as a companion
JSON artifact — never as a chain entry. A declaration fences
a judgment; it is not testimony, and sealing it into the
chain would change the chain's head and falsify the very
coverage it states.

For the receipt-chain family the declaration declares:

- **demonstrated** — the checks the judge actually performed
  (for this family: link recompute, hash recompute, signature
  verification, the authority-block check, and the separation
  of claims from observations, §3);
- **assumed** — the assumptions the judgment rests on,
  each named by kind;
- **excluded** — what the judgment does not reach. Semantic
  truth (that a claim recorded in the chain is TRUE, §3) and
  runtime enforcement are ALWAYS excluded for this family;
- **unknown** — the questions the judgment leaves open,
  stated rather than silently unanswered;
- **coverage** — machine-readable bounds of the judgment:
  the chain's `head`, its `entry_range`, its `claims_count`
  and `observations_count`, the `signature_profile` that
  verified (§4), and the `signer`.

**Composition with §2.** The bindings are the PRODUCER's
commitments about the run, sealed in genesis. The
declaration is the JUDGE's fence over a verification result,
carried beside the verdict. The two do not duplicate. The
declaration's authority-block check OBSERVES the bindings
scope — `legacy`, `bound`, or `partial`, with the committed
and uncommitted components (§2) — as part of its demonstrated
evidence; it does not re-make the producer's commitments.
Digest recomputation against a program remains the
replayer's work (§2, §5) and is outside the declaration's
demonstrated set. A declaration over a legacy-scope chain
fences a legacy-scope judgment: the scope travels with the
result, and no declaration widens it.

**Judge behaviour.** A judge presented with a declaration
MUST judge its completeness BEFORE examining the artifact:

- An incomplete declaration — any required envelope field,
  check, exclusion, or coverage element missing — refuses
  as `NOT_ESTABLISHED` / `DECLARATION_INCOMPLETE`, naming
  every missing element. The verdict the declaration carries
  MAY NOT be spent. Incompleteness is a statement about the
  declaration, not a finding that the verdict is false.
- A declaration whose stated coverage disagrees with the
  detected artifact refuses as
  `DECLARED_VS_DETECTED_MISMATCH`, naming the fields that
  disagree.
- Only a complete declaration whose coverage matches the
  detected artifact is `DECLARED_MATCHES_DETECTED`.

**Legacy rule.** Chains and results WITHOUT declarations
verify exactly as before, forever. Absence of a declaration
is never a failure — the same rule §5 and §2 give the absent
authority block and the absent bindings.

This section stands under the sentence the credibility
program adopted as its charter:

> "An evidence artifact must disclose not only what it
> claims, but the material conventions by which it was
> produced, so an independent judge can reconstruct the
> claim without relying on the producer's undocumented
> behavior."

A declaration does not strengthen a verdict; it fences it.

## 8. Verification-policy identification

*(Added 2026-12-25 by the CRYPTOGRAPHIC ASSURANCE 001
repair.)*

A verdict MUST name the verification policy it was reached
under: the versioned identifier of the rules the verifier
applied. Two fields that already exist are NOT policy
identifiers and must not be read as ones: `bindings.scope`
names what the chain's genesis commits to (an artifact
property), and `signature_profile` names the domain a
signature verified under (also an artifact property). The
policy is a property of the JUDGE, not of the artifact.

The current identifiers:

- `eri-strict-1` — the Eri receipt-chain policy: chain
  recompute per §1, the authority-block check per §2, and
  signature verification per §4 WITH the degenerate-material
  refusal — a sidecar that is all-zero, or whose public key
  or R component is a small-order point, is refused by name
  (`signature_degenerate_all_zero`,
  `signature_degenerate_small_order_pubkey`,
  `signature_degenerate_small_order_r`) before either
  signature profile is tried, because the plain RFC 8032
  equation accepts such material for messages nobody signed.
  The standalone verifier carries the identifier as a
  `verification_policy` field on every verdict; Eri's
  in-tree verifier prints it as a `verification policy:`
  line on its verdict output.
- `strata-strict-1` — STRATA's own verify-path policy (its
  store chains, its own Ed25519 copy, the same
  degenerate-material refusal under the same names), carried
  as a `verification_policy` field on its verify results.
  It is named separately because it is a separate
  implementation and a separate judge; the shared refusal
  vocabulary does not make the policies one policy.

Rules:

- The identifier is ADDITIVE. No historical artifact is
  rewritten and no chain is re-sealed to gain one; it rides
  on verdict output, never inside the chain.
- A verdict carrying NO identifier is a PRE-POLICY verdict:
  it was produced before the identifier existed and remains
  readable as exactly what it was. Absence of the identifier
  is never itself a failure — the same legacy rule §7 gives
  declarations.
- The identifier is bumped when, and only when, the rules a
  verdict is judged by change. A historical verdict can
  therefore always be re-judged against a separately
  identified policy, and a verdict reached under one policy
  is never silently presented as reached under another.

*End of draft 0.1.*
