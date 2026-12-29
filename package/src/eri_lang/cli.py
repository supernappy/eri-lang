#!/usr/bin/env python3
"""eri — one command for the Eri language (installed entry point).

This is the console script of the `eri-lang` distribution. It mirrors
the source tree's `eri` wrapper exactly, except that the tools are
located in the `toolchain/` directory carried inside this package
instead of beside the wrapper file. Every subcommand delegates to the
proven tool in the toolchain and preserves its exit code. This entry
point adds no authority of its own.

The language was named Ola until 2026-12-21; it is Eri now. New
identities mint under `eri:` (2026-12-24 ruling); sealed testimony
keeps its historical `ola:` identity prefix forever.
"""
import os
import subprocess
import sys

HERE = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                    "toolchain")
VERSION = ("eri 2.10.3 (the language formerly named Ola; renamed "
           "2026-12-21 — testimony format unchanged; 2.6 adds the authority leg at entry 0, judged schema-agnostically by every earlier verifier; 2.7 adds identity revocation (SPEC §23), CONTESTED succession forks (§22.8) and scoped derivation (§24); 2.8 adds succession theft-hardening (SPEC §22.9): pre-committed challenge windows, contest franchise, and recovery keys on succession grants — ledger semantics, judged by every earlier verifier; 2.9 adds replay bindings — genesis-bound dependencies, salted argument commitments and sealed output entries, with replay refusing by name — strict JSON/CSV ingestion, code-point text semantics on every backend, the eri run --checked gate, and boundary declarations (VBD) in the standard verifier set; 2.9.2 adds installed-tree enforcement for pinned packages — a per-file inventory recorded at install, refused by name on re-add and in checked runs when the tree changes — a clean check-gate verdict channel (program output can no longer contaminate 'check --json'; gate failures name their fault), the VBD companions in the wheel, and an engine that reports its own release version in its genesis; 2.9.3 (REPAIR-INVENTORY-001) recomputes a checked run's package inventory digest from the installed tree before sealing and refuses by name on disagreement (INVENTORY_DIGEST_DISAGREES), widens inventory coverage to loadable files in cache directories and to directory links resolved inside the tree (an escaping link refuses as INVENTORY_LINK_ESCAPES), and promotes judgment-time inventory recomputation into the standalone verifier (--tree) and the verifier agent's binding_check route; 2.9.4 (TESTIFY 002) teaches the replayer the v1 signature profile: a sidecar is verified under the profile its signature was made under — the v1 domain-separated message or the legacy bare head — degenerate signature material is refused by name under the eri-strict-1 posture, and every replay verdict names the profile it judged; 2.9.5 (REPAIR-INVENTORY-003) adds the opt-in execution capsule — 'eri run --capsule': a checked run whose every code load, at every epoch, is served from a verified materialization of the gate-verified trees (the capsule, content-addressed by the lockfile's inventory digest), with writes into the capsule refused by name (CAPSULE_WRITE_REFUSED), call-time loads digest-checked at load time, and the whole capsule re-verified before the receipt seals; the receipt's bindings commit to the capsule's identity — the inventory digest it recomputes to — under threat model eri-capsule-tm-1; 2.9.6 (TESTIFY 004) gives a receipt's signature an authenticated profile declaration: a fresh seal's sidecar declares its format (ola-signature-2) and its profile (v1 or legacy) inside the signed message itself, judges verify a declared sidecar under its declared profile only and refuse unknown declarations by name, and a declaration-less historical sidecar is judged by inference under a compatibility policy the verdict names — with the consumer able to pin a profile or decline compatibility outright, by explicit act; 2.9.7 (REPAIR-INVENTORY-004) authenticates the capsule: before any epoch reads a capsule, its complete materialization manifest is authenticated against a commitment held outside the run's writable boundary — a signed manifest digest whose custody class the receipt names — and the manifest and commitment identities are sealed in the receipt so a judge can re-perform the authentication; non-regular files in capsule mode are refused by name (CAPSULE_NONREGULAR_REFUSED), a coordinated rewrite of live tree, capsule, and manifest refuses before execution (CAPSULE_COMMITMENT_DISAGREES), and loads execute the very bytes that were checked — verified bytes are executed bytes — under threat model eri-capsule-tm-2; 2.9.8 (REPAIR-RESOLVER-001) repairs the module resolver's rename residue: a module resolves under its .eri name first — the name the package installer installs and the std shelf carries — with the pre-rename .ola name as a legacy fallback, so a fetched package imports end to end (prove_package step 7, failed on the whole shipped 2.9.x line) while pre-rename packages keep working; prove_package is hardened in the same repair — its build step asserts the built artifacts' identity, and its step results are written on every exit path; 2.9.9 (TESTIFY 005) hardens the signature-declaration surface: a sidecar is parsed as text, pair-preservingly — a duplicated format or profile key refuses as MALFORMED (signature_declaration_malformed: duplicate_format / duplicate_profile) whether the duplicated values agree or differ, and a declaration key present with a null value is declaration material present, refusing as format_null / profile_null — never read as an absent key and never reaching the compatibility branch — on the engine, the standalone verifier, and the browser verifier alike; 2.10.0 (TOKEN-DESIGN-PASS-002) adds the compound forms to the interpreter and the checker: get(m, k, default) in core — presence is key membership, so a key holding a falsy value returns it, not the default — counted ranges range(start, stop[, step]) with named faults, repairing the 1-arg builtin's silent discard of extra arguments (range(1, 4) returned [0]), list and text slicing xs[a:b], fill(n, v), the conditional expression A if C else B, += and -= defined as exactly their longhand, sum(xs) in core, infix membership in / not in, else-if chains, lambda expressions fn(params) { body } — closures carrying no requires/ensures, vows staying on named declarations — and parallel declaration and assignment with every right-hand side evaluated before any binding; the checker's audits walk the new forms as they walk the old — a gated power inside a lambda faults the grant audit without a grant, and a grant buried in a lambda faults as buried — and none of the forms is a power; the forms are interpreter and checker surface: the JS compiler refuses the new syntax by name at compile time and the new builtins loudly at run time, and the JS backend's own 1-arg range is unchanged, so compiled range(1, 4) still prints [0] there; 2.10.1 (REPAIR-CAPSULE-LOOSE-ERI-001 + REPAIR-HOST-REGISTRATION-001) composes the two capsule repairs onto 2.10.0: capsule materialization's loose-file surface serves .eri modules first with .ola as legacy, in both the materialize copy filter and the verify cross-check filter, so a loose .eri module beside the entry program is served in capsule mode on the same terms as a loose .ola; and under threat model eri-capsule-tm-3 a host module is screened against its registration — by placement inside the toolchain's own tree, or by a registration record presented out-of-band (eri host register) — before any import, and an unregistered or mismatched module refuses by name (HOST_REGISTRATION_REFUSED) with the refusal stating that it was not imported and none of its code ran; 2.10.2 (TOKEN-DESIGN-PASS-003, with the owner's writability-006 acceptance of item 5) adds floor division // — Python floor semantics: exact on big integers, an integer result for integer operands, and named faults for a zero divisor (the ARITHMETIC FAULT), for non-number operands, and for whole-tensor operands — carried by the interpreter, the VM and the JS compiler (which routes it through an exact BigInt helper, never the verbatim operator: in JavaScript // would begin a comment) and refused by name by the native and WASM compilers, whose C-double number model cannot carry the form's exact big-integer semantics; and ships the canonicalizer as a tool — 'eri canon' (ericanon.py) rewrites verbose-hand Eri into the canonical hand without changing program outputs, its transforms shape-checked and every firing logged; its measured standing (TOKEN-MEASUREMENT-003, the 24-program corpus, o200k_base medians) is 1.196x Python / 1.023x JavaScript for canonicalized programs against the bare language's 1.272x / 1.224x on the same ruler — the tool's numbers, not the bare language's; 2.10.3 (WRITABILITY-006 + WRITABILITY-008, on the owner's acceptance rulings) adds the forms AI writers reach for: break and continue as contextual keywords — they remain ordinary names outside loop bodies — single-quoted text literals as sugar for the double-quoted canonical hand, the spellable absence literal nothing — tested specifically with == nothing, distinct from false, 0, the empty text and the empty list, with null still refused by name — and text.split(s, sep) as a standard-library function; tuples and record method sugar stay refused, by the same rulings; its refusal messages teach: an unknown standard member, or a mispairing of the sort family (lists.sort / lists.sort_by / lists.sort_with) or of text.split, refuses under the same fault name as before with the nearest real form named in the message — acceptance is unchanged, only the message grows; and text.join(parts, sep) and text.parse_int(s) join the text module — parse_int strict: an optional leading minus, then digits only, anything else refused by name before the walk")

ROUTES = {
    "run": ("eri3.py", []),
    "check": ("eri4.py", ["check"]),
    "verify": ("eri3.py", ["verify"]),
    "replay": ("eri3.py", ["replay"]),
    "build-js": ("eric.py", []),
    "compile": ("eric.py", []),
    "build-native": ("erin.py", []),
    "native": ("erin.py", []),
    "bench": ("benchmarks/run_bench4.py", []),
    "ui": ("eriui.py", ["build"]),
    "frontend": ("erifront.py", ["build"]),
    "reside": ("erirun.py", ["reside"]),
    "serve": ("eriserve.py", []),
    "graph": ("erigraph.py", []),
    "host": ("eri3.py", ["host"]),
    "canon": ("ericanon.py", []),
}

HELP = """eri — one command for the Eri language.

  eri run <file.ola> [--receipts]   run a program (interpreter)
  eri check <file.ola> [--json]     static check only; moves nothing
  eri verify <receipts.json>        verify a receipt chain + signature
  eri replay <file.ola> <receipts.json>
  eri build-js <file.ola> [-o out.js]   compile to JavaScript
  eri build-native <file.ola> [-o out]  compile to a native binary
  eri ui <app.ola> [-o out.html]      build a UI program to one HTML file
  eri frontend <app.ola> [-o out.html]  build a frontend program
  eri reside <prog.ola> [--road URL] [--cycles N] [--interval S]
  eri serve [port]                    run the keyless road server
  eri graph <cmd> ...                 sealed graphs (erigraph.py)
  eri pkg add <name>@<version> --registry <file> --into <dir>
                                      fetch a pinned package (archive
                                      hash verified before unpacking;
                                      the extracted tree's per-file
                                      inventory is recorded in the
                                      lockfile and re-verified on
                                      re-add)
  eri pkg pack <dir> --name <n> --version <v> --registry <file>
  eri host register <module> [--record <file>]
                                      register a host module (§4.4
                                      pre-registration screening)
  eri canon <file.eri> [-o <out.eri>] [--log <file>]
                                      rewrite a program into the
                                      canonical hand (ericanon.py);
                                      --dir <in> <out> canonicalizes
                                      a whole directory; inputs are
                                      never edited
  eri version

Note: `eri bench` exists in the source tree but is not carried by
this distribution (the benchmark harness is development tooling,
not part of the language toolchain).

Note: `eri serve` and `eri reside` are the commercial hosted
layer (see LICENSE-MAP.md) and are not carried by this
Apache-2.0 distribution."""


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0 if argv else 1
    cmd, rest = argv[0], argv[1:]
    if cmd == "pkg":
        path = os.path.join(HERE, "eripkg.py")
        if not os.path.exists(path):
            print("eri: missing tool eripkg.py in the installed "
                  "toolchain", file=sys.stderr)
            return 1
        return subprocess.call([sys.executable, path] + rest)
    if cmd in ("version", "--version", "-V"):
        print(VERSION)
        return 0
    if cmd == "bench":
        print("eri: 'bench' is development tooling and is not "
              "carried by the eri-lang distribution", file=sys.stderr)
        return 1
    if cmd not in ROUTES:
        print(f"eri: unknown command '{cmd}' — try 'eri help'",
              file=sys.stderr)
        return 1
    tool, prefix = ROUTES[cmd]
    path = os.path.join(HERE, tool)
    if not os.path.exists(path):
        print(f"eri: missing tool {tool} in the installed toolchain",
              file=sys.stderr)
        if tool in ("eriserve.py", "erirun.py"):
            print("eri: that tool is the commercial hosted layer "
                  "(see LICENSE-MAP.md) and is not part of this "
                  "Apache-2.0 distribution", file=sys.stderr)
        return 1
    return subprocess.call([sys.executable, path] + prefix + rest)


if __name__ == "__main__":
    sys.exit(main())
