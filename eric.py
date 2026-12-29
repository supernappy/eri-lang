#!/usr/bin/env python3
"""eric — the Eri compiler, v1.0 first light.

Compiles Ola source to JavaScript (Node), borrowing the world's largest
ecosystem while keeping the trust layer intact:
  * Vows compile to runtime checks with the same plain-language reports.
  * Grants compile to a runtime capability gate — ungranted powers throw.
  * Examples compile to a check mode (`node out.js check`).
  * Receipts are emitted with the SAME canonical chain hash as the
    interpreter, so a compiled program's testimony verifies with
    `eri3.py verify` — the trust layer survives compilation.
  * Synchronous codegen (2026-12-19, Benchmark #2): a program that
    uses no async-requiring power compiles to plain synchronous JS —
    no async functions, no await per call, no async IIFE. The only
    genuinely async runtime power is fetch (read_file/write_file use
    fs.*Sync; pay and the shape machinery are plain synchronous code).
    Any fetch call, any call through an unknown/dynamic callee, or
    anything the detector cannot prove synchronous falls back to the
    original all-async path, unchanged.
  * Inlined arithmetic (Benchmark #2): `- * / %` and comparisons
    already emitted native JS operators; `+` now joins them on the
    fast path — when both operands are provably pure (side-effect
    free), a typeof guard emits native `+` for two numbers and falls
    back to `__add` otherwise, because `__add` encodes real Ola
    semantics (text concat via __fmt, list concat) that native `+`
    does not. Impure operands keep the plain `__add` call.
  * Render-on-observation (v1.11): a program that uses lazy or
    tabulate compiles in lazy mode — the runtime gains __Lazy /
    __LazySeq suspensions (thunks are ordinary JS closures) and
    every observation point in the codegen wraps its value
    (__force / __obs / __truthy / __idx / __setIdx / __iter, plus
    lazy-aware __fmt / __typeOf / __push / shape validation), so
    renders happen exactly where the interpreter's do, seal the
    same receipts, and produce the same chain head. A lazy
    program that also needs the async path is refused by name:
    a render cannot wait for a promise. Programs that never
    mention the stone compile byte-identically to before.
  * The tensor (v1.13): a program that calls a tensor builtin
    compiles in tensor mode — __Tensor over Float64Array, every
    operator/index/condition routed through tensor-aware
    helpers, the shape vow judged at the operation in the
    interpreter's exact words, `budget tensor` judged before
    the allocation, and receipts sealing the same shape +
    versioned digest of the packed doubles (v2: XXH64, since
    stone #26), so the chain head matches the interpreter's
    entry for entry.
  * Operations (v1.14): conv1d / conv2d (true convolution,
    full mode) and fft / ifft (radix-2, complex values
    interleaved in an [n, 2] tensor) ride the same tensor
    runtime — same fault words, same charge before allocation,
    same fixed operation order, so their digests agree too.
  * The shed (v1.31, Phase 2 step 2): identity, commons,
    money, the Deal, discovery, halt, Genologos and sync
    compile too — Ed25519 from Node's built-in crypto (the
    same RFC 8032 signatures eriid makes), the same record
    files judged by the same verifiers, and receipt data
    rendered in Python's json.dumps dress, so a compiled
    shed program seals the interpreter's chain head exactly.
    Emitted only for programs that call a shed builtin.

Usage: eric.py <file.ola> [-o <out.js>]   (default out: <file.ola>.js)
"""
import sys, os, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eri3 import tokenize, Parser, unparse, parse_program_source, OlaError
from eri3 import authority_leg_template

BUILTINS_JS = {"len": "__len", "push": "__push", "keys": "__keys",
               "range": "__range", "upper": "__upper", "lower": "__lower",
               "sha256": "__sha256", "ord": "__ord", "chr": "__chr",
               "list_dir": "__listDir", "program_args": "__programArgs",
               "program_name": "__programName",
               "split": "__split", "join": "__join",
               "contains": "__contains", "read_file": "__readFile",
               "host_call": "__hostCall",
               "hand_run": "__handRun", "hand_spawn": "__handSpawn",
               "session_open": "__sessionOpen",
               "session_send": "__sessionSend",
               "session_close": "__sessionClose",
               "succession_grant": "__successionGrant",
               "succession_claim": "__successionClaim",
               "succession_revoke": "__successionRevoke",
               "succession_contest": "__successionContest",
               "succession_withdraw": "__successionWithdraw",
               "succession_reaffirm": "__successionReaffirm",
               "succession_recover": "__successionRecover",
               "succession_status": "__successionStatus",
               "identity_revoke": "__identityRevoke",
               "identity_revoked": "__identityRevoked",
               "bridge_run": "__bridgeRun",
               "write_file": "__writeFile", "type_of": "__typeOf",
               "fetch": "__fetchText", "pay": "__pay",
               "tabulate": "__tabulate",
               "tensor": "__tensor", "zeros": "__zeros",
               "ones": "__ones", "eye": "__eye",
               "tensor_range": "__tensorRange", "dot": "__dot",
               "matmul": "__matmul",
               "matmul_fast": "__matmulFast", "conv1d": "__conv1d",
               "conv2d": "__conv2d", "fft": "__fft",
               "ifft": "__ifft", "rfft": "__rfft",
               "tslice": "__tslice", "tstack": "__tstack",
               "trand": "__trand", "tsolve": "__tsolve",
               "tdet": "__tdet", "tinv": "__tinv",
               "relu": "__relu", "sigmoid": "__sigmoid",
               "tanh": "__tanh", "softmax": "__softmax",
               "matvec": "__matvec",
               "tlog": "__tlog",
               "cross_entropy": "__crossEntropy",
               "tmse": "__tmse", "gradients": "__gradients",
               "sgd_step": "__sgdStep",
               "adam_state": "__adamState",
               "adam_step": "__adamStep",
               "tsave": "__tsave", "tload": "__tload",
               "transpose": "__transpose",
               "reshape": "__reshape", "tsum": "__tsum",
               "tmean": "__tmean", "tshape": "__tshape",
               "tsize": "__tsize", "tat": "__tat",
               "tset": "__tset", "tlist": "__tlist",
               "dom_declare": "__domDeclare",
               "dom_on": "__domOn", "dom_fire": "__domFire",
               "dom_text": "__domText",
               "dom_set_text": "__domSetText",
               "dom_value": "__domValue",
               "dom_set_value": "__domSetValue",
               "dom_show": "__domShow", "dom_hide": "__domHide",
               "dom_add_class": "__domAddClass",
               "dom_remove_class": "__domRemoveClass",
               "dom_has_class": "__domHasClass",
               "to_number": "__toNumber",
               "my_key": "__myKey", "fingerprint": "__fingerprint",
               "sign": "__sign", "verify_claim": "__verifyClaim",
               "claim": "__claim", "read_claims": "__readClaims",
               "endorse": "__endorse", "dispute": "__dispute",
               "read_verdicts": "__readVerdicts", "trust": "__trust",
               "list_service": "__listService", "unlist": "__unlist",
               "discover": "__discover", "directory": "__directory",
               "halt": "__halt",
               "transfer": "__transfer", "issue": "__issue",
               "balance": "__balance", "balance_of": "__balanceOfBuiltin",
               "deal_offer": "__dealOffer",
               "deal_accept": "__dealAccept",
               "deal_deliver": "__dealDeliver",
               "deal_release": "__dealRelease",
               "deal_refund": "__dealRefund",
               "deal_expire": "__dealExpire",
               "deal_dispute": "__dealDispute",
               "deal_resolve": "__dealResolve",
               "deal_deliver_template": "__dealDeliverTemplate",
               "deal_status": "__dealStatus",
               "read_deals": "__readDeals",
               "now": "__now",
               "scatter": "__scatter", "assemble": "__assemble",
               "sync": "__sync"}
ASYNC_BUILTINS = {"__fetchText", "__sync"}
# In lazy mode (the program uses lazy/tabulate), two builtins need
# sequence-protocol variants: the plain ones assume a real array.
LAZY_BUILTINS_JS = {"contains": "__containsObs", "join": "__joinObs"}

RUNTIME = r'''
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const GRANTS = new Set();
let __chain = "GENESIS";
const __receipts = [];
function __receipt(kind, detail, data) {
  const i = __receipts.length;
  let base = `${i}|${kind}|${detail}|${__chain}`;
  if (data !== undefined && data !== null) base += `|${data}`;
  const h = crypto.createHash("sha256").update(base).digest("hex");
  const entry = { i, kind, detail, prev: __chain, hash: h };
  if (data !== undefined && data !== null) entry.data = data;
  __receipts.push(entry);
  __chain = h;
}
function __writeReceipts() {
  // A failed run's testimony matters most — seal it too, exactly as
  // the interpreter does: the receipts file is written on the error
  // path as well as the clean one, whenever --receipts was passed.
  if (!process.argv.includes("--receipts")) return;
  const __out = process.argv[1] + ".receipts.json";
  fs.writeFileSync(__out, JSON.stringify(__receipts, null, 1));
  console.log(`⛓ ${__receipts.length} receipts written to ${__out} — chain head ${__chain.slice(0, 16)}…`);
}
const __GENESIS_TEMPLATE = "";
function __genesisStr(v) {
  // Python json.dumps (ensure_ascii) string rendering — the
  // interpreter's canonical form for the authority leg
  if (v === null || v === undefined) return "null";
  let out = '"';
  for (let i = 0; i < v.length; i++) {
    const c = v.charCodeAt(i);
    if (c === 0x22) out += '\\"';
    else if (c === 0x5c) out += "\\\\";
    else if (c === 0x0a) out += "\\n";
    else if (c === 0x0d) out += "\\r";
    else if (c === 0x09) out += "\\t";
    else if (c === 0x08) out += "\\b";
    else if (c === 0x0c) out += "\\f";
    else if (c < 0x20 || c > 0x7e)
      out += "\\u" + c.toString(16).padStart(4, "0");
    else out += v[i];
  }
  return out + '"';
}
function __genesisCeilList(raw) {
  // eri3._hand_ceiling / _bridge_ceiling, word for word: an
  // unset or blank variable is no ceiling (null); otherwise a
  // comma list, stripped, empties dropped
  if (raw === undefined || raw.trim() === "") return "null";
  const items = raw.split(",").map(x => x.trim()).filter(x => x !== "");
  return "[" + items.map(__genesisStr).join(",") + "]";
}
function __sealGenesis() {
  // The authority leg (credibility program item 4): the
  // template was computed at compile time from the program's
  // declarations by eri3's own builder; the four host ceilings
  // are substituted from THIS host's environment at run time,
  // so the sealed bytes are the interpreter's. The REPAIR-001
  // bindings ride the same discipline: the dependency digests
  // AND the argument salt are compile-time facts, embedded
  // literally in the template (the salt is DERIVED from the
  // program — source digest + dependency digests — by
  // eri3._args_salt, never random, so the same program seals
  // the identical genesis on every run); only the argument
  // commitment and the runtime string are substituted here,
  // at run time — the commitment is sha256 over
  // saltBytes || utf8(canonical JSON of the argument list
  // __programArgs() returns), with the salt read back out of
  // the template's own bindings, and the runtime is this
  // backend's own version string (process.version), each
  // rendered through __genesisStr exactly like a ceiling.
  if (!__GENESIS_TEMPLATE) return;
  let d = __GENESIS_TEMPLATE;
  d = d.split('"ERI-CEIL-HAND-ROOT"').join(__genesisStr(process.env.ERI_HAND_ROOT || null));
  d = d.split('"ERI-CEIL-HAND-ALLOW"').join(__genesisCeilList(process.env.ERI_HAND_ALLOW));
  d = d.split('"ERI-CEIL-BRIDGE-ROOT"').join(__genesisStr(process.env.ERI_BRIDGE_ROOT || null));
  d = d.split('"ERI-CEIL-BRIDGE-ALLOW"').join(__genesisCeilList(process.env.ERI_BRIDGE_ALLOW));
  let __salt = null;
  try {
    const __b = JSON.parse(d).bindings;
    if (__b && __b.args && typeof __b.args.salt === "string")
      __salt = __b.args.salt;
  } catch (e) { __salt = null; }
  if (__salt !== null) {
    const __argsCanon = JSON.stringify(__programArgs());
    const __commit = crypto.createHash("sha256")
      .update(Buffer.from(__salt, "hex"))
      .update(__argsCanon, "utf8").digest("hex");
    d = d.split('"ERI-BIND-ARGS-COMMIT"').join(__genesisStr(__commit));
  }
  d = d.split('"ERI-BIND-RUNTIME"').join(__genesisStr(process.version));
  __receipt("genesis", d);
}
// The output commitment (REPAIR-001): the genesis declares
// the method ("sha256-v1"); every line a print statement
// writes feeds this hash as UTF-8 bytes (the formatted value
// plus "\n"), in emission order — branch prints land at their
// flushed emission because compiled branches run in declared
// order and print as they go, which IS the flushed order.
// __sealOutputCommitment seals the 'output' entry at the
// interpreter's chain position: after the session closes (the
// compiled backend carries no sessions — they are refused by
// name — so there are none to close), immediately before the
// "program finished clean" receipt on success, and as the
// run unwinds on the fault path. Check mode seals none, as
// the interpreter seals none outside run/replay.
const __outHash = crypto.createHash("sha256");
let __outBytes = 0;
let __outLines = 0;
const __utf8Enc = (typeof TextEncoder !== "undefined")
  ? new TextEncoder() : null;
function __noteOutput(text) {
  const s = text + "\n";
  const data = (typeof Buffer !== "undefined")
    ? Buffer.from(s, "utf8") : __utf8Enc.encode(s);
  __outHash.update(data);
  __outBytes += data.length;
  __outLines += 1;
}
function __print(text) {
  __noteOutput(text);
  console.log(text);
}
function __sealOutputCommitment() {
  if (__CHECK) return;
  __receipt("output", `output commitment sha256=${__outHash.digest("hex")} bytes=${__outBytes} lines=${__outLines}`);
}
function __fmtNum(v) {
  // THE canonical number formatter (SPEC §11; Eri improvements
  // item 2, gap G-float-threshold CLOSED): the interpreter's rule —
  // eri3.fmt over Python repr — in every magnitude range. JS's own
  // String(number) switches fixed<->scientific at 1e21 (and at
  // 1e-6 on the small side); Python repr switches at 1e16 and
  // 1e-4. The interpreter is normative, so JS moves:
  //   integral values: the exact integer in full digits (BigInt
  //     expands the double's exact value, as Python's str(int(v))
  //     does — never "1e+21");
  //   other values: shortest round-trip digits (taken from
  //     toExponential, whose digit string is the same shortest
  //     string Python repr selects), written fixed when
  //     1e-4 <= |v| < 1e16 and scientific outside that range,
  //     exponent signed and padded to two digits (1e-07, 1e+21
  //     style is never produced for integral values, and a
  //     non-integral value >= 1e16 does not exist in float64).
  // Every number-formatting path in this runtime — print, text
  // concatenation (__add), join, receipt details, receipt data
  // (__pyJson) — routes through this one function via __fmt.
  if (Number.isNaN(v)) return "nan";
  if (v === Infinity) return "inf";
  if (v === -Infinity) return "-inf";
  if (Number.isInteger(v)) return BigInt(v).toString();
  const neg = v < 0 ? "-" : "";
  const m = Math.abs(v).toExponential()
    .match(/^(\d)(?:\.(\d+))?e([+-]\d+)$/);
  const digits = m[1] + (m[2] || "");
  const exp = parseInt(m[3], 10);
  if (exp < -4 || exp >= 16) {
    const mant = digits.length > 1
      ? digits[0] + "." + digits.slice(1) : digits;
    const es = (exp < 0 ? "-" : "+")
      + String(Math.abs(exp)).padStart(2, "0");
    return neg + mant + "e" + es;
  }
  if (exp >= 0)
    return neg + digits.slice(0, exp + 1) + "." + digits.slice(exp + 1);
  return neg + "0." + "0".repeat(-exp - 1) + digits;
}
function __fmt(v) {
  if (v === true) return "true";
  if (v === false) return "false";
  if (v === null || v === undefined) return "nothing";
  if (typeof v === "number" && Number.isNaN(v)) return "nan";
  if (v === Infinity) return "inf";
  if (v === -Infinity) return "-inf";
  if (typeof v === "number") return __fmtNum(v);
  if (typeof v === "bigint") return v.toString();
  if (Array.isArray(v)) return "[" + v.map(__fmt).join(", ") + "]";
  if (typeof v === "object")
    return "{" + Object.entries(v).map(([k, x]) => k + ": " + __fmt(x)).join(", ") + "}";
  return String(v);
}
const __MAX_SAFE_BIG = 9007199254740991n;
let __callDepth = 0;
const __CALL_DEPTH_LIMIT = 160;
const __STACK_MSG = "STACK BROKEN: the program exceeded Eri's call depth limit of 160 — a function calling itself without end, or calls nested beyond the language's bound. Every Eri engine faults it by name at the same depth";
function __enterCall() {
  __callDepth += 1;
  if (__callDepth > __CALL_DEPTH_LIMIT) {
    __callDepth -= 1;
    throw new Error(__STACK_MSG);
  }
}
function __exitCall() { __callDepth -= 1; }
function __intBig(v) {
  if (typeof v === "bigint") return v;
  if (typeof v === "boolean") return v ? 1n : 0n;
  if (typeof v === "number" && Number.isInteger(v)) return BigInt(v);
  return null;
}
function __normInt(v) {
  return (v <= __MAX_SAFE_BIG && v >= -__MAX_SAFE_BIG) ? Number(v) : v;
}
function __isIntLike(v) { return __intBig(v) !== null; }
function __numVal(v) {
  if (typeof v === "bigint") return Number(v);
  if (typeof v === "boolean") return v ? 1 : 0;
  return v;
}
function __add(a, b) {
  if (typeof a === "string" || typeof b === "string") return __fmt(a) + __fmt(b);
  if (Array.isArray(a) && Array.isArray(b)) return a.concat(b);
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) return __normInt(ai + bi);
  return __numVal(a) + __numVal(b);
}
function __sub(a, b) {
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) return __normInt(ai - bi);
  return __numVal(a) - __numVal(b);
}
function __mul(a, b) {
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) return __normInt(ai * bi);
  return __numVal(a) * __numVal(b);
}
function __divExact(A, B) {
  // Eri `/` on two integers is Python's int/int: the correctly
  // rounded double of the EXACT rational A/B. Converting a BigInt
  // operand through Number() first would round the operand and
  // then the quotient — a double rounding the interpreter never
  // performs (b/7 for b = 2^53+1 lands one ulp away). Compute the
  // quotient in BigInt at 53+ bits and round once, ties to even.
  if (A === 0n) return B < 0n ? -0 : 0;
  const neg = (A < 0n) !== (B < 0n);
  let a = A < 0n ? -A : A, b = B < 0n ? -B : B;
  const la = a.toString(2).length, lb = b.toString(2).length;
  let s = 62 - la + lb;
  let N, D;
  if (s >= 0) { N = a << BigInt(s); D = b; } else { N = a; D = b << BigInt(-s); }
  let Q = N / D, R = N % D;
  const bits = Q.toString(2).length;
  if (bits < 53) { const k = BigInt(53 - bits); Q <<= k; R <<= k; s += 53 - bits; }
  const drop = Q.toString(2).length - 53;
  let kept = Q >> BigInt(drop);
  const dropped = Q - (kept << BigInt(drop));
  const lhs = 2n * (dropped * D + R);
  const rhs = D << BigInt(drop);
  if (lhs > rhs || (lhs === rhs && (kept & 1n) === 1n)) kept += 1n;
  const v = Number(kept) * Math.pow(2, drop - s);
  return neg ? -v : v;
}
function __div(a, b) {
  if (b === 0 || b === 0n)
    throw new Error("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) return __divExact(ai, bi);
  return __numVal(a) / __numVal(b);
}
function __mod(a, b) {
  if (b === 0 || b === 0n)
    throw new Error("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) {
    let r = ai % bi;
    if (r !== 0n && ((r < 0n) !== (bi < 0n))) r += bi;
    return __normInt(r);
  }
  const x = __numVal(a), y = __numVal(b);
  let r = x % y;
  if (r !== 0 && ((r < 0) !== (y < 0))) r += y;
  return r;
}
function __floordiv(a, b) {
  // 2.10.2: floor division, the interpreter's semantics —
  // Python floor division, exact on big integers, named
  // faults in the interpreter's order: a tensor operand
  // faults as the interpreter's tensor branch faults it,
  // a non-number faults by name, a zero divisor is the
  // ARITHMETIC FAULT. (Emitting the verbatim '//' would
  // begin a JavaScript comment — the shape TOKEN-DESIGN-
  // PASS-003's first candidate caught failing loudly.)
  if (typeof __Tensor !== "undefined"
      && (a instanceof __Tensor || b instanceof __Tensor))
    throw new Error(`cannot compare ${__typeName(a)} and ${__typeName(b)} — a tensor has no order; reduce it (tsum, tmean) or compare elements with tat`);
  if (typeof a === "boolean" || typeof b === "boolean"
      || (typeof a !== "number" && typeof a !== "bigint")
      || (typeof b !== "number" && typeof b !== "bigint"))
    throw new Error(`'//' needs two numbers, got ${__typeOf(a)} and ${__typeOf(b)}`);
  if (b === 0 || b === 0n)
    throw new Error("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) {
    let q = ai / bi;
    if (ai % bi !== 0n && ((ai < 0n) !== (bi < 0n))) q -= 1n;
    return __normInt(q);
  }
  return Math.floor(__numVal(a) / __numVal(b));
}
function __neg(v) {
  if (typeof v === "bigint") return __normInt(-v);
  return -__numVal(v);
}
function __cmp(op, a, b) {
  if (typeof a === "string" && typeof b === "string") {
    // Text order is the interpreter's: Unicode code points
    // (Python str). JS's native string order is UTF-16 code
    // units, which ranks every astral character (first unit
    // U+D800..U+DBFF) below U+E000..U+FFFF — Python never
    // does. Compare code point by code point instead.
    const aa = __strChars(a), bb = __strChars(b);
    const n = Math.min(aa.length, bb.length);
    let c = 0;
    for (let i = 0; i < n && c === 0; i++)
      c = aa[i].codePointAt(0) - bb[i].codePointAt(0);
    if (c === 0) c = aa.length - bb.length;
    if (op === "<") return c < 0;
    if (op === "<=") return c <= 0;
    if (op === ">") return c > 0;
    return c >= 0;
  }
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) {
    if (op === "<") return ai < bi;
    if (op === "<=") return ai <= bi;
    if (op === ">") return ai > bi;
    return ai >= bi;
  }
  const x = __numVal(a), y = __numVal(b);
  if (op === "<") return x < y;
  if (op === "<=") return x <= y;
  if (op === ">") return x > y;
  return x >= y;
}
function __eq(a, b) {
  if (typeof __obs === "function") { a = __obs(a); b = __obs(b); }
  const ai = __intBig(a), bi = __intBig(b);
  if (ai !== null && bi !== null) return ai === bi;
  if ((typeof a === "bigint" || typeof b === "bigint")
      && (typeof a === "number" || typeof b === "number"
          || typeof a === "boolean" || typeof b === "boolean"
          || typeof a === "bigint" || typeof b === "bigint")) return false;
  if ((typeof a === "boolean" && typeof b === "number")
      || (typeof b === "boolean" && typeof a === "number"))
    return __numVal(a) === __numVal(b);
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++)
      if (!__eq(a[i], b[i])) return false;
    return true;
  }
  if (a && b && typeof a === "object" && typeof b === "object") {
    const ka = Object.keys(a), kb = Object.keys(b);
    if (ka.length !== kb.length) return false;
    for (const k of ka) {
      if (!Object.prototype.hasOwnProperty.call(b, k)) return false;
      if (!__eq(a[k], b[k])) return false;
    }
    return true;
  }
  return a === b;
}
function __idxNorm(idx, len, kind) {
  if (typeof idx === "bigint" && idx <= 9007199254740991n && idx >= -9007199254740991n) idx = Number(idx);
  if (typeof idx !== "number" || !Number.isInteger(idx))
    throw new Error(`cannot ${kind} index ${__fmt(idx)} here`);
  let i = idx;
  if (i < 0) i += len;
  if (i < 0 || i >= len)
    throw new Error(`cannot ${kind} index ${__fmt(idx)} here`);
  return i;
}
const __scCache = new Map();
function __strChars(s) {
  // Code points of a string, memoized in a small cache: Eri
  // indexes text by code point, so a naive conversion is
  // O(n) per access and a character-wise reader (a JSON
  // parser) goes quadratic — that cost the JS column its t8
  // row in the credibility bench (554 s). A one-entry memo is
  // not enough (readers alternate between the document and
  // token strings), so the cache holds the last few strings;
  // semantics are untouched.
  let chars = __scCache.get(s);
  if (chars !== undefined) return chars;
  chars = Array.from(s);
  if (s.length >= 2) {
    if (__scCache.size >= 8)
      __scCache.delete(__scCache.keys().next().value);
    __scCache.set(s, chars);
  }
  return chars;
}
function __cpLen(s) { return Array.from(s).length; }
function __cpSlice(s, n) { return Array.from(s).slice(0, n).join(""); }
function __idx(obj, idx) {
  if (typeof __force === "function") { obj = __force(obj); idx = __force(idx); }
  if (typeof __LazySeq !== "undefined") {
    if (idx instanceof __LazySeq) idx = idx.materialize();
    if (obj instanceof __LazySeq) return obj.get(idx);
  }
  if (Array.isArray(obj)) return obj[__idxNorm(idx, obj.length, "read")];
  if (typeof obj === "string") {
    const chars = __strChars(obj);
    return chars[__idxNorm(idx, chars.length, "read")];
  }
  if (obj !== null && typeof obj === "object") {
    if (typeof idx === "string" && Object.prototype.hasOwnProperty.call(obj, idx)) return obj[idx];
    throw new Error(`cannot read index ${__fmt(idx)} here`);
  }
  throw new Error(`cannot read index ${__fmt(idx)} here`);
}
function __setIdx(obj, idx, value) {
  if (typeof __force === "function") { obj = __force(obj); idx = __force(idx); }
  if (typeof __LazySeq !== "undefined") {
    if (idx instanceof __LazySeq) idx = idx.materialize();
    if (obj instanceof __LazySeq) { obj.set(idx, value); return value; }
  }
  if (Array.isArray(obj)) { obj[__idxNorm(idx, obj.length, "write")] = value; return value; }
  if (obj !== null && typeof obj === "object" && typeof idx === "string") { obj[idx] = value; return value; }
  throw new Error(`cannot write index ${__fmt(idx)} here`);
}
function __need(cap, f) {
  if (!GRANTS.has(cap))
    throw new Error(`CAPABILITY DENIED: ${f}() needs 'grant ${cap}' at the top of the program`);
}
function __retainVal(segV, winV) {
  // The retain RULE is judged identically in every backend
  // (conformance fix, SPEC §7): only the segmentation itself is
  // the interpreter's discipline — a compiled run is one-shot and
  // seals its whole chain. Wording is eri3._retain_rule's.
  if (typeof segV !== "number" || !Number.isInteger(segV) || segV < 1)
    throw new Error(`RETAIN BROKEN: the segment size must be a whole number of entries, 1 or more, got ${__fmt(segV)}`);
  if (typeof winV !== "number" || !Number.isInteger(winV) || winV < segV)
    throw new Error(`RETAIN BROKEN: the window (${__fmt(winV)} entries) must hold at least one whole segment (${__fmt(segV)} entries)`);
  if (winV % segV !== 0)
    throw new Error(`RETAIN BROKEN: the window (${__fmt(winV)} entries) must be a whole number of segments of ${__fmt(segV)} — testimony is let go one whole segment at a time`);
}
const __budgets = {};
function __budgetVal(cap, v) {
  if (typeof v !== "number")
    throw new Error(`BUDGET BROKEN: 'budget ${cap}' must be a number, got ${__fmt(v)} — a budget is a number or it is nothing`);
  return v;
}
const __spent = { money: 0, net: 0, files: 0 };
function __spend(cap, amount) {
  // Grants bound WHAT a program may touch; budgets bound HOW MUCH.
  // Mirrors eri3._spend exactly, message included: the charge lands
  // first, and the call that crosses the line is refused by name.
  // (v1.24: a non-numeric charge or limit is a named fault in
  // both runtimes, never a host comparison error.)
  if (typeof amount !== "number")
    throw new Error(`BUDGET BROKEN: a charge against 'budget ${cap}' must be a number, got ${__fmt(amount)}`);
  if (__budgets[cap] !== undefined && typeof __budgets[cap] !== "number")
    throw new Error(`BUDGET BROKEN: 'budget ${cap}' was declared as ${__fmt(__budgets[cap])}, which is not a number — a budget is a number or it is nothing`);
  const limit = __budgets[cap];
  if (__branchCtx) {
    // A charge inside a branch (SPEC §13) lands against the
    // branch's PARTITION of the remaining budget, in eri3's
    // exact words; the join merges branch spending into the
    // program's counters.
    __branchCtx.spent[cap] = (__branchCtx.spent[cap] || 0) + amount;
    const share = __branchCtx.shares[cap];
    if (share !== undefined && __branchCtx.spent[cap] > share)
      throw new Error(`BUDGET EXCEEDED: branch ${__branchCtx.index} of a parallel block tried to reach ${__fmt(__branchCtx.spent[cap])} against 'budget ${cap} ${__fmt(limit)}' — its partition of the remaining budget is ${__fmt(share)}, and an unspent partition does not flow to sibling branches`);
    return;
  }
  __spent[cap] = (__spent[cap] || 0) + amount;
  if (limit !== undefined && __spent[cap] > limit)
    throw new Error(`BUDGET EXCEEDED: the program declared 'budget ${cap} ${__fmt(limit)}' but tried to reach ${__fmt(__spent[cap])}`);
}
// Structured concurrency (SPEC §13): JS is single-threaded, so
// sequential execution in declared branch order IS a conforming
// implementation of the semantics — receipts seal in declared
// order as the branches run, prints land in declared order, and
// the partition/fault rules below are eri3's, word for word.
let __branchCtx = null;
function __parallelBegin(n) {
  const shares = {}; const parts = [];
  for (const cap of Object.keys(__budgets)) {
    const limit = __budgets[cap];
    if (typeof limit === "number") {
      const remaining = limit - (__spent[cap] || 0);
      const share = Math.floor(remaining / n);
      shares[cap] = share;
      parts.push(`${cap} ${__fmt(share)} each of ${__fmt(remaining)} remaining`);
    }
  }
  __receipt("parallel", `parallel block: ${n} branches; budget partitions: ${parts.length ? parts.join(", ") : "no budgets declared"}`);
  return shares;
}
function __parallelBranch(shares, idx) {
  __branchCtx = { index: idx, shares, spent: {} };
}
function __parallelMerge() {
  if (!__branchCtx) return;
  for (const [cap, v] of Object.entries(__branchCtx.spent))
    __spent[cap] = (__spent[cap] || 0) + v;
  __branchCtx = null;
}
function __parallelFault(e, idx) {
  __parallelMerge();
  const m = e && e.message ? e.message : String(e);
  if (!m.includes("parallel block"))
    throw new Error(`${m} in branch ${idx} of parallel block`);
  throw e;
}
function __parallelJoin(n) {
  __receipt("parallel", `parallel join: ${n} branch results collected in declared order`);
}
const __atomicStack = [];
function __atomicPush() {
  __atomicStack.push({ spent: Object.assign({}, __spent), files: {} });
}
function __atomicCommit() {
  __atomicStack.pop();
  __receipt("atomic", "committed");
}
function __atomicRollback() {
  const frame = __atomicStack.pop();
  for (const k of Object.keys(__spent)) delete __spent[k];
  Object.assign(__spent, frame.spent);
  for (const [p, content] of Object.entries(frame.files)) {
    if (content === null) { try { fs.unlinkSync(p); } catch (e) {} }
    else fs.writeFileSync(p, content);
  }
  __receipt("atomic", "rolled back — every effect in the block was undone");
}
function __noteFile(p) {
  // Snapshot a file's pre-write content into the TOP atomic frame
  // only — the interpreter's exact contract (nested frames do not
  // inherit it, and a committed inner block's writes are not the
  // outer block's to undo).
  if (__atomicStack.length === 0) return;
  const frame = __atomicStack[__atomicStack.length - 1];
  if (!(p in frame.files))
    frame.files[p] = fs.existsSync(p) ? fs.readFileSync(p, "utf8") : null;
}
function __pay(amount, to) {
  __need("money", "pay");
  // Hardened (v1.24, stone #34): the interpreter's pay now
  // judges its amount through _checked_amount, as transfer /
  // issue / deal always did — a non-positive payment is
  // refused, and can no longer run the money budget
  // backwards. The compiled word is the same word.
  if (typeof amount !== "number" || !(amount > 0))
    throw new Error(`PAY REFUSED: the amount must be positive, got ${__fmt(amount)}`);
  __spend("money", amount);
  __receipt("power", `pay ${__fmt(amount)} to ${to}`);
  return amount;
}
function __readFile(p) {
  __need("files", "read_file");
  __spend("files", 1);
  // The interpreter reads text with Python's universal newlines:
  // CRLF and lone CR both arrive as LF. Mirror that exactly, or
  // a CRLF file's content (and its sealed receipt) diverges.
  const c = fs.readFileSync(p, "utf8").replace(/\r\n|\r/g, "\n");
  __receipt("power", `read_file ${p} (${__cpLen(c)} chars)`, c);
  return c;
}
function __writeFile(p, c) {
  __need("files", "write_file");
  __spend("files", 1);
  __noteFile(p);
  fs.writeFileSync(p, String(c));
  __receipt("power", `write_file ${p} (${__cpLen(String(c))} chars)`, String(c));
  return __cpLen(String(c));
}
async function __fetchText(u) {
  __need("net", "fetch");
  __spend("net", 1);
  const r = await fetch(u, { headers: { "User-Agent": "Ola/1.0" } });
  const t = await r.text();
  __receipt("power", `fetch ${u} (${__cpLen(t)} chars)`, t);
  return t;
}
function __sha256(s) {
  if (typeof s !== "string") throw new Error("sha256 needs text to hash");
  return crypto.createHash("sha256").update(s, "utf8").digest("hex");
}
function __ord(s) {
  if (typeof s !== "string" || [...s].length !== 1) throw new Error("ord needs exactly one character of text");
  return s.codePointAt(0);
}
function __chr(n) {
  if (typeof n !== "number" || !Number.isInteger(n) || n < 0 || n > 0x10FFFF) throw new Error("chr needs a whole character code, 0 to 1114111");
  return String.fromCodePoint(n);
}
function __listDir(p) {
  __need("files", "list_dir");
  __spend("files", 1);
  let names;
  try { names = fs.readdirSync(p).sort(); }
  catch (e) { throw new Error(`cannot list '${p}': ${e.code || e.message}`); }
  __receipt("power", `list_dir ${p} (${names.length} entries)`, JSON.stringify(names));
  return names;
}
function __programArgs() {
  const a = process.argv.slice(2);
  const i = a.indexOf("--");
  return (i >= 0 ? a.slice(i + 1) : a).filter(x => x !== "--receipts");
}
function __programName() { return process.argv[1] || ""; }
function __len(x) {
  // Text length is code points (the interpreter's len over a
  // Python str), not UTF-16 code units: len("🌹") is 1.
  if (typeof x === "string") return __strChars(x).length;
  return x.length;
}
function __push(l, v) { l.push(v); return l; }
function __keys(o) { return Object.keys(o); }
function __range(n) { return Array.from({ length: n }, (_, i) => i); }
const __upper = s => String(s).toUpperCase();
const __lower = s => String(s).toLowerCase();
function __split(s, sep) {
  // The interpreter's split is Python's str.split(sep): an
  // empty separator is a host ValueError there, named by
  // _host_fault — the compiled word is the same word. Any
  // non-empty separator splits identically in both, code
  // points included (a UTF-16 split can never divide a
  // surrogate pair unless the separator itself does, and a
  // separator is a whole string in both languages).
  if (String(sep) === "")
    throw new Error("FAULT: ValueError — empty separator");
  return String(s).split(sep);
}
function __join(l, sep) { return l.map(__fmt).join(sep); }
function __contains(a, b) { return a.includes(b); }
function __toNumber(v) {
  if (typeof v === "number" || typeof v === "bigint") return v;
  if (typeof v === "string") {
    const s = v.trim();
    if (/^[+-]?\d+$/.test(s)) {
      const b = BigInt(s);
      return (b <= __MAX_SAFE_BIG && b >= -__MAX_SAFE_BIG) ? Number(b) : b;
    }
    if (s !== "" && !Number.isNaN(Number(s))) return Number(s);
  }
  throw new Error(`to_number(${__fmt(v)}) is not a number`);
}
function __typeOf(v) {
  if (v === null || v === undefined) return "nothing";
  if (typeof v === "boolean") return "bool";
  if (typeof v === "number" || typeof v === "bigint") return "number";
  if (typeof v === "string") return "text";
  if (Array.isArray(v)) return "list";
  if (typeof v === "function") return "function";
  return "record";
}
const SHAPES = {};
const __SHAPED = new WeakMap();
function __defShape(name, fields) { SHAPES[name] = fields; }
function __ruleOk(rule, v) {
  switch (rule) {
    case "text": return typeof v === "string";
    case "number": return typeof v === "number";
    case "cents": return typeof v === "number" && v >= 0;
    case "count": return Number.isInteger(v) && v >= 0;
    case "bool": return typeof v === "boolean";
    case "tensor":
      return typeof __Tensor !== "undefined" && v instanceof __Tensor;
    case "anything": return true;
    default: return __SHAPED.get(v) === rule;
  }
}
function __checkShape(name, obj) {
  const fields = SHAPES[name];
  if (!fields) throw new Error(`SHAPE BROKEN: '${name}' is not a declared shape`);
  for (const k of Object.keys(obj))
    if (!(k in fields))
      throw new Error(`SHAPE BROKEN: ${name} has no field called '${k}'`);
  for (const [f, spec] of Object.entries(fields)) {
    if (!(f in obj))
      throw new Error(`SHAPE BROKEN: ${name} is missing its '${f}' field`);
    const v = obj[f];
    if (!__ruleOk(spec.rule, v))
      throw new Error(`SHAPE BROKEN: ${name}.${f} must be ${spec.rule}, got ${__fmt(v)}`);
    if (spec.where && !spec.where(v))
      throw new Error(`SHAPE BROKEN: ${name}.${f} failed its where rule, got ${__fmt(v)}`);
  }
}
function __makeShape(name, obj, receiptIt = true) {
  const fields = SHAPES[name];
  if (fields)
    for (const [f, spec] of Object.entries(fields)) {
      const v = obj[f];
      if (v && typeof v === "object" && !Array.isArray(v)
          && spec.rule in SHAPES && __SHAPED.get(v) !== spec.rule)
        obj[f] = __makeShape(spec.rule, v, false);
    }
  __checkShape(name, obj);
  /* Only an explicit construction receipts. A plain record that
     flows into a shaped field is validated and tagged silently —
     the interpreter's _check_shape does the same (finish push:
     this closes the last JS chain divergence on shapes.ola). */
  if (receiptIt)
    __receipt("shape", `${name} made — valid by construction`);
  __SHAPED.set(obj, name);
  const proxy = new Proxy(obj, {
    set(t, k, v) {
      const spec = (SHAPES[name] || {})[k];
      if (spec && v && typeof v === "object" && spec.rule in SHAPES
          && __SHAPED.get(v) !== spec.rule)
        v = __makeShape(spec.rule, v, false);
      const had = k in t, old = t[k];
      t[k] = v;
      try { __checkShape(name, t); }
      catch (e) { if (had) t[k] = old; else delete t[k]; throw e; }
      return true;
    }
  });
  __SHAPED.set(proxy, name);
  return proxy;
}
const __CHECK = process.argv.includes("check");
let __checks = 0, __examples = 0;
'''

# Render-on-observation, compiled (v1.11). Emitted ONLY when the
# program uses lazy/tabulate (Gen.lazy_mode); a program that never
# mentions the stone compiles byte-identically to before. The
# classes mirror eri3.py's Lazy / LazySeq / _force statement for
# statement, and the helpers are the observation points the
# codegen wraps in lazy mode: __force on builtin arguments (a
# lazy sequence passes through to its own protocol), __obs on
# arithmetic/comparison operands (force + materialize), __truthy
# on conditions and vows, __idx/__setIdx on indexing, __iter on
# loops, and the __fmt/__typeOf/__push/__checkShape/__makeShape
# overrides below for printing, reflection, push and shape
# validation. Renders seal the interpreter's exact receipt texts,
# so a compiled lazy program's chain head matches its
# interpreter run's, entry for entry.
LAZY_RUNTIME = r'''
class __Lazy {
  constructor(thunk, label) {
    this.thunk = thunk; this.label = label;
    this.state = "pending"; this.value = null;
  }
  force() {
    if (this.state === "rendered") return this.value;
    if (this.state === "rendering")
      throw new Error("LAZY LOOP: a lazy value was observed while it was rendering — a value cannot observe itself");
    this.state = "rendering";
    let v;
    try {
      v = this.thunk();
      while (v instanceof __Lazy) v = v.force();
    } catch (e) {
      this.state = "pending";
      throw e;
    }
    this.value = v;
    this.state = "rendered";
    __receipt("render", "lazy rendered: " + this.label);
    return v;
  }
}
class __LazySeq {
  constructor(count, fn) {
    this.count = count; this.fn = fn;
    this.cache = []; this.began = false; this.rendering = false;
  }
  get length() { return this.count; }
  _renderNext() {
    if (this.rendering)
      throw new Error("LAZY LOOP: a lazy sequence was observed from inside its own element — an element cannot be its own input");
    const i = this.cache.length;
    if (!this.began) {
      this.began = true;
      __receipt("render", `lazy sequence began rendering: ${__fmt(this.count)} elements, one at a time`);
    }
    this.rendering = true;
    let v;
    try { v = this.fn(i); } finally { this.rendering = false; }
    this.cache.push(v);
    if (this.cache.length === this.count)
      __receipt("render", `lazy sequence fully rendered: ${__fmt(this.count)} elements`);
  }
  materialize() {
    while (this.cache.length < this.count) this._renderNext();
    if (!this.began) {
      this.began = true;
      __receipt("render", `lazy sequence fully rendered: ${__fmt(this.count)} elements`);
    }
    return this.cache;
  }
  _norm(idx, kind) {
    if (typeof idx === "bigint" && idx <= 9007199254740991n && idx >= -9007199254740991n) idx = Number(idx);
    if (typeof idx !== "number" || !Number.isInteger(idx))
      throw new Error(`cannot ${kind} index ${__fmt(idx)} here`);
    let i = idx;
    if (i < 0) i += this.count;
    if (i < 0 || i >= this.count)
      throw new Error(`cannot ${kind} index ${__fmt(idx)} here`);
    return i;
  }
  get(idx) {
    const i = this._norm(idx, "read");
    while (this.cache.length <= i) this._renderNext();
    return this.cache[i];
  }
  set(idx, value) {
    const i = this._norm(idx, "write");
    while (this.cache.length <= i) this._renderNext();
    this.cache[i] = value;
  }
  *[Symbol.iterator]() {
    let i = 0;
    while (i < this.count) { yield this.get(i); i += 1; }
  }
  includes(target) {
    for (const x of this) if (__eq(x, target)) return true;
    return false;
  }
  push(value) {
    this.materialize();
    this.cache.push(value);
    this.count += 1;
    return this;
  }
}
function __force(v) { return v instanceof __Lazy ? v.force() : v; }
function __obs(v) {
  if (v instanceof __Lazy) v = v.force();
  if (v instanceof __LazySeq) v = v.materialize();
  return v;
}
function __truthy(v) {
  if (v instanceof __Lazy) v = v.force();
  if (v instanceof __LazySeq) return v.count > 0;
  if (v === null || v === undefined) return false;
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "bigint") return v !== 0n;
  if (typeof v === "string") return v.length > 0;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === "object") return Object.keys(v).length > 0;
  return true;
}
/* __eq / __idx / __setIdx live in the base runtime (credibility program, 2026-12-24): every codegen mode routes ==, indexing and index-assignment through them, so they cannot ride the lazy-only runtime. */
function __iter(v) { return __force(v); }
function __tabulate(count, f) {
  if (typeof count !== "number" || !Number.isInteger(count) || count < 0)
    throw new Error(`tabulate expects a whole count of elements, got ${__fmt(count)}`);
  if (typeof f !== "function")
    throw new Error("tabulate expects a function that computes an element from its index");
  return new __LazySeq(count, f);
}
function __containsObs(a, b) {
  if (a instanceof __LazySeq) return a.includes(b);
  if (Array.isArray(a)) return a.some(x => __eq(x, b));
  return a.includes(b);
}
function __joinObs(l, sep) {
  return Array.from(l, x => __fmt(x)).join(sep);
}
const __fmtPlain = __fmt;
__fmt = function (v) {
  if (v instanceof __Lazy) return __fmt(v.force());
  if (v instanceof __LazySeq) return __fmt(v.materialize());
  return __fmtPlain(v);
};
const __typeOfPlain = __typeOf;
__typeOf = function (v) {
  if (v instanceof __LazySeq) return "list";
  return __typeOfPlain(v);
};
const __pushPlain = __push;
__push = function (l, v) {
  if (l instanceof __LazySeq) return l.push(v);
  return __pushPlain(l, v);
};
/* Shape validation is an observation (the interpreter's
   _check_shape): a typed field holds a value, not a promise, so
   a lazy field renders during validation and the record keeps
   what was rendered; an `anything` field is never looked at.
   These two overrides are the runtime's __checkShape /
   __makeShape with exactly that step added — the force at each
   field's own turn in __checkShape, and the wrap pass in
   __makeShape taught to leave a promise for __checkShape (which
   renders it first, then wraps what it rendered). */
__checkShape = function (name, obj) {
  const fields = SHAPES[name];
  if (!fields) throw new Error(`SHAPE BROKEN: '${name}' is not a declared shape`);
  for (const k of Object.keys(obj))
    if (!(k in fields))
      throw new Error(`SHAPE BROKEN: ${name} has no field called '${k}'`);
  for (const [f, spec] of Object.entries(fields)) {
    if (!(f in obj))
      throw new Error(`SHAPE BROKEN: ${name} is missing its '${f}' field`);
    let v = obj[f];
    if (spec.rule !== "anything") {
      if (v instanceof __Lazy) { v = v.force(); obj[f] = v; }
      else if (v instanceof __LazySeq) { v = v.materialize(); obj[f] = v; }
    }
    if (spec.rule in SHAPES && v && typeof v === "object"
        && !Array.isArray(v) && __SHAPED.get(v) !== spec.rule)
      v = obj[f] = __makeShape(spec.rule, v, false);
    if (!__ruleOk(spec.rule, v))
      throw new Error(`SHAPE BROKEN: ${name}.${f} must be ${spec.rule}, got ${__fmt(v)}`);
    if (spec.where && !__truthy(spec.where(v)))
      throw new Error(`SHAPE BROKEN: ${name}.${f} failed its where rule, got ${__fmt(v)}`);
  }
};
__makeShape = function (name, obj, receiptIt = true) {
  const fields = SHAPES[name];
  if (fields)
    for (const [f, spec] of Object.entries(fields)) {
      const v = obj[f];
      if (v instanceof __Lazy || v instanceof __LazySeq) continue;
      if (v && typeof v === "object" && !Array.isArray(v)
          && spec.rule in SHAPES && __SHAPED.get(v) !== spec.rule)
        obj[f] = __makeShape(spec.rule, v, false);
    }
  __checkShape(name, obj);
  if (receiptIt)
    __receipt("shape", `${name} made — valid by construction`);
  __SHAPED.set(obj, name);
  const proxy = new Proxy(obj, {
    set(t, k, v) {
      const spec = (SHAPES[name] || {})[k];
      if (spec && spec.rule !== "anything") {
        if (v instanceof __Lazy) v = v.force();
        else if (v instanceof __LazySeq) v = v.materialize();
      }
      if (spec && v && typeof v === "object" && spec.rule in SHAPES
          && __SHAPED.get(v) !== spec.rule)
        v = __makeShape(spec.rule, v, false);
      const had = k in t, old = t[k];
      t[k] = v;
      try { __checkShape(name, t); }
      catch (e) { if (had) t[k] = old; else delete t[k]; throw e; }
      return true;
    }
  });
  __SHAPED.set(proxy, name);
  return proxy;
};
'''

# The tensor, compiled (v1.13). Emitted ONLY when the program
# uses a tensor builtin (Gen.tensor_mode); a program that never
# mentions the stone compiles exactly as before. The class and
# helpers mirror eri3.py's Tensor block statement for statement:
# Float64Array where the interpreter packs array('d'), the same
# shape-vow fault words, the same budget judged before the
# allocation, the same receipt details, and the same digest —
# the versioned tensor digest (v1: SHA-256; v2, since stone
# #26: XXH64 — see __tensorDigest below) over the shape string,
# a pipe, and the packed little-endian doubles, with NaN
# canonicalized on store and summation in the interpreter's
# fixed order, so a compiled tensor program's chain head
# matches its interpreter run's.
# The overrides at the end wrap whatever __fmt/__typeOf/__push
# stand when this block runs (the lazy runtime's, in a program
# that uses both stones), so observation semantics compose.
TENSOR_RUNTIME = r'''
class __Tensor {
  constructor(shape, data) {
    this.shape = shape; this.data = data;
    // the autograd graph node (stone #28): null for a leaf,
    // else [op, inputs, aux] — the graph rides on the values,
    // exactly as in the interpreter
    this.gop = null;
  }
  get length() { return this.shape[0]; }
  get size() { return this.data.length; }
}
function __gop(result, op, inputs, aux) {
  result.gop = [op, inputs, aux === undefined ? null : aux];
  return result;
}
const __TENSOR_MAX = 268435456;
const __nb = new ArrayBuffer(8);
new DataView(__nb).setBigUint64(0, 0x7ff8000000000000n, true);
const __CANON_NAN = new Float64Array(__nb)[0];
function __canon(x) { return x !== x ? __CANON_NAN : x; }
function __shapeStr(shape) { return "[" + shape.join(", ") + "]"; }
function __tensorSize(shape) {
  let n = 1; for (const d of shape) n *= d; return n;
}
/* Digest version 2 (stone #26): XXH64 (seed 0) over the same
   canonical byte stream v1 hashed with SHA-256 — per part,
   the shape string, a pipe, then the packed little-endian
   doubles. JS numbers are doubles, so a uint64 travels as a
   [lo, hi] pair of uint32s; multiplication went through
   16-bit limbs in stone #26 and, since stone #36, through a
   shorter form whose cross terms are Math.imul's native low
   words (every partial product still exact in a double).
   The values are the published function's — the interpreter
   and the native runtime compute the same hash over the same
   bytes, so the chains agree. (The chain links themselves
   stay SHA-256; only this content digest is versioned.) */
const __XXH_P1 = [0x85EBCA87, 0x9E3779B1];
const __XXH_P2 = [0x27D4EB4F, 0xC2B2AE3D];
const __XXH_P3 = [0x9E3779F9, 0x165667B1];
const __XXH_P4 = [0xC2B2AE63, 0x85EBCA77];
const __XXH_P5 = [0x165667C5, 0x27D4EB2F];
function __xAdd(a, b) {
  const lo = a[0] + b[0];
  return [lo >>> 0,
          (a[1] + b[1] + (lo > 4294967295 ? 1 : 0)) >>> 0];
}
function __xMul(a, b) {
  /* Stone #36: the low word of the product needs the full
     32x32 -> 64 product of the low halves (two 16-bit limbs);
     the high word needs only that product's high half plus
     the low 32 bits of each cross product — and Math.imul
     gives exactly those low 32 bits natively. Fewer limb
     products, the same result bits: the published vectors
     and the three-backend digest agreement in prove_speed
     are the proof nothing moved. */
  const alo = a[0], ahi = a[1], blo = b[0], bhi = b[1];
  const a0 = alo & 0xFFFF, a1 = alo >>> 16;
  const b0 = blo & 0xFFFF, b1 = blo >>> 16;
  const t = a0 * b0;
  const mid = a0 * b1 + a1 * b0 + (t >>> 16);
  return [(((mid & 0xFFFF) << 16) | (t & 0xFFFF)) >>> 0,
          (a1 * b1 + Math.floor(mid / 65536)
           + Math.imul(alo, bhi) + Math.imul(ahi, blo)) >>> 0];
}
function __xRotl(a, r) {
  if (r < 32)
    return [((a[0] << r) | (a[1] >>> (32 - r))) >>> 0,
            ((a[1] << r) | (a[0] >>> (32 - r))) >>> 0];
  if (r === 32) return [a[1], a[0]];
  r -= 32;
  return [((a[1] << r) | (a[0] >>> (32 - r))) >>> 0,
          ((a[0] << r) | (a[1] >>> (32 - r))) >>> 0];
}
function __xRound(acc, lane) {
  /* Stone #36: the add and the rotl-by-31 are inlined in
     scalar form — one __xMul allocation pair per round
     instead of three helper round-trips. Same operations,
     same order, same bits. */
  const m = __xMul(lane, __XXH_P2);
  const lo = acc[0] + m[0];
  const hi = acc[1] + m[1] + (lo > 4294967295 ? 1 : 0);
  const alo = lo >>> 0, ahi = hi >>> 0;
  return __xMul([((alo << 31) | (ahi >>> 1)) >>> 0,
                 ((ahi << 31) | (alo >>> 1)) >>> 0], __XXH_P1);
}
function __xMerge(h, v) {
  v = __xRound([0, 0], v);
  h = [h[0] ^ v[0], h[1] ^ v[1]];
  return __xAdd(__xMul(h, __XXH_P1), __XXH_P4);
}
function __xxh64(b) {
  const n = b.length;
  /* Stone #36: lane reads go through a Uint32Array view when
     the buffer offset allows it (the digest's own buffers
     always do) — two native word loads instead of eight
     byte loads and shifts per lane; a misaligned buffer
     keeps the byte path, bit for bit. */
  const u32 = (b.byteOffset & 3) === 0
    ? new Uint32Array(b.buffer, b.byteOffset, b.byteLength >> 2)
    : null;
  const r64 = u32
    ? (p) => [u32[p >> 2], u32[(p >> 2) + 1]]
    : (p) => [
        (b[p] | (b[p + 1] << 8) | (b[p + 2] << 16)
         | (b[p + 3] << 24)) >>> 0,
        (b[p + 4] | (b[p + 5] << 8) | (b[p + 6] << 16)
         | (b[p + 7] << 24)) >>> 0];
  const r32 = u32
    ? (p) => u32[p >> 2]
    : (p) => (b[p] | (b[p + 1] << 8) | (b[p + 2] << 16)
                      | (b[p + 3] << 24)) >>> 0;
  let h, p = 0;
  if (n >= 32) {
    let v1 = __xAdd(__xAdd([0, 0], __XXH_P1), __XXH_P2);
    let v2 = __XXH_P2.slice();
    let v3 = [0, 0];
    let v4 = [0x7A143579, 0x61C8864E]; /* -P1 mod 2^64 */
    const limit = n - 32;
    while (p <= limit) {
      v1 = __xRound(v1, r64(p));
      v2 = __xRound(v2, r64(p + 8));
      v3 = __xRound(v3, r64(p + 16));
      v4 = __xRound(v4, r64(p + 24));
      p += 32;
    }
    h = __xAdd(__xAdd(__xRotl(v1, 1), __xRotl(v2, 7)),
               __xAdd(__xRotl(v3, 12), __xRotl(v4, 18)));
    h = __xMerge(h, v1);
    h = __xMerge(h, v2);
    h = __xMerge(h, v3);
    h = __xMerge(h, v4);
  } else {
    h = __XXH_P5.slice();
  }
  h = __xAdd(h, [n >>> 0, Math.floor(n / 4294967296)]);
  while (p <= n - 8) {
    const k = __xRound([0, 0], r64(p));
    h = [h[0] ^ k[0], h[1] ^ k[1]];
    h = __xAdd(__xMul(__xRotl(h, 27), __XXH_P1), __XXH_P4);
    p += 8;
  }
  if (p <= n - 4) {
    const k = __xMul([r32(p), 0], __XXH_P1);
    h = [h[0] ^ k[0], h[1] ^ k[1]];
    h = __xAdd(__xMul(__xRotl(h, 23), __XXH_P2), __XXH_P3);
    p += 4;
  }
  while (p < n) {
    const k = __xMul([b[p], 0], __XXH_P5);
    h = [h[0] ^ k[0], h[1] ^ k[1]];
    h = __xMul(__xRotl(h, 11), __XXH_P1);
    p += 1;
  }
  const xorShr = (a, k) => {
    let s;
    if (k === 32) s = [a[1], 0];
    else if (k > 32) s = [a[1] >>> (k - 32), 0];
    else s = [((a[0] >>> k) | (a[1] << (32 - k))) >>> 0,
              a[1] >>> k];
    return [a[0] ^ s[0], a[1] ^ s[1]];
  };
  h = xorShr(h, 33);
  h = __xMul(h, __XXH_P2);
  h = xorShr(h, 29);
  h = __xMul(h, __XXH_P3);
  h = xorShr(h, 32);
  return h;
}
function __xxh64Hex(b) {
  const h = __xxh64(b);
  return (h[1] >>> 0).toString(16).padStart(8, "0")
       + (h[0] >>> 0).toString(16).padStart(8, "0");
}
function __tensorDigest(parts) {
  let total = 0;
  const chunks = [];
  for (const [shape, data] of parts) {
    const s = __shapeStr(shape);
    const sb = new Uint8Array(s.length + 1);
    for (let i = 0; i < s.length; i++) sb[i] = s.charCodeAt(i);
    sb[s.length] = 124; /* '|' */
    chunks.push(sb);
    chunks.push(new Uint8Array(data.buffer, data.byteOffset,
                               data.byteLength));
  }
  for (const c of chunks) total += c.length;
  const all = new Uint8Array(total);
  let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  return __xxh64Hex(all);
}
function __tensorTag(parts) {
  return "digest2:xxh64:" + __tensorDigest(parts);
}
function __tensorReceipt(detail, parts) {
  __receipt("tensor", `${detail} ${__tensorTag(parts)}`);
}
function __tensorCharge(shape) {
  const size = __tensorSize(shape);
  if (size > __TENSOR_MAX)
    throw new Error(`TENSOR TOO LARGE: ${__shapeStr(shape)} is ${size} elements — the limit is ${__TENSOR_MAX} elements in one tensor`);
  if (__branchCtx) {
    // tensor charges inside a branch judge against the
    // branch's partition (SPEC §13), with this function's own
    // discipline: a refused charge does not land
    const share = __branchCtx.shares.tensor;
    const bspent = __branchCtx.spent.tensor || 0;
    if (share !== undefined && bspent + size > share)
      throw new Error(`BUDGET EXCEEDED: branch ${__branchCtx.index} of a parallel block tried to reach ${__fmt(bspent + size)} against 'budget tensor ${__fmt(__budgets.tensor)}' — its partition of the remaining budget is ${__fmt(share)}, and an unspent partition does not flow to sibling branches`);
    __branchCtx.spent.tensor = bspent + size;
    return size;
  }
  const limit = __budgets.tensor;
  const spent = __spent.tensor || 0;
  if (limit !== undefined && spent + size > limit)
    throw new Error(`BUDGET EXCEEDED: the program declared 'budget tensor ${__fmt(limit)}' but tried to reach ${__fmt(spent + size)}`);
  __spent.tensor = spent + size;
  return size;
}
function __isNum(v) { return typeof v === "number"; }
function __parseShape(v, who, allowInfer) {
  let dims;
  if (__isNum(v)) dims = [v];
  else if (Array.isArray(v)) dims = v.slice();
  else throw new Error(`${who} needs a shape — a list of whole numbers like [2, 3] — got ${__fmt(v)}`);
  const out = [];
  for (let d of dims) {
    if (typeof __Lazy !== "undefined" && d instanceof __Lazy)
      d = d.force();
    if (!__isNum(d) || !Number.isInteger(d))
      throw new Error(`${who} shape dimensions must be whole numbers, got ${__fmt(d)} in ${__fmt(v)}`);
    if (d < 0 && !(allowInfer && d === -1))
      throw new Error(`${who} shape dimensions cannot be negative, got ${d} in ${__fmt(v)}`);
    out.push(d);
  }
  if (out.length === 0)
    throw new Error(`${who} needs at least one dimension — a shape like [3] or [2, 3], got []`);
  if (out.length > 8)
    throw new Error(`${who} shape ${__fmt(v)} has ${out.length} dimensions — the limit is 8`);
  if (allowInfer && out.filter(d => d === -1).length > 1)
    throw new Error(`${who} can infer at most one dimension (-1), got ${__fmt(v)}`);
  return out;
}
function __tensorFromNested(v, who) {
  if (typeof __Lazy !== "undefined" && v instanceof __Lazy)
    v = v.force();
  if (typeof __LazySeq !== "undefined" && v instanceof __LazySeq)
    v = v.materialize();
  if (__isNum(v))
    throw new Error(`${who} needs a list of numbers (or nested lists), got the number ${__fmt(v)} — a tensor has at least one dimension`);
  if (v instanceof __Tensor)
    throw new Error(`${who} data must be numbers in lists, not a tensor — tensor(t) copies a tensor`);
  if (!Array.isArray(v))
    throw new Error(`${who} needs a list of numbers, got ${__fmt(v)}`);
  function walk(x) {
    if (typeof __Lazy !== "undefined" && x instanceof __Lazy)
      x = x.force();
    if (typeof __LazySeq !== "undefined" && x instanceof __LazySeq)
      x = x.materialize();
    if (__isNum(x)) return [[], [__canon(x)]];
    if (Array.isArray(x)) {
      if (x.length === 0) return [[0], []];
      const shapes = [], flat = [];
      for (const item of x) {
        const [s, f] = walk(item);
        shapes.push(s);
        for (const y of f) flat.push(y);
      }
      const first = shapes[0];
      for (const s of shapes)
        if (s.length !== first.length
            || s.some((d, i) => d !== first[i]))
          throw new Error("tensor data is ragged — every sub-list at the same depth must have the same length");
      return [[x.length, ...first], flat];
    }
    throw new Error(`tensor elements must be numbers, got ${__fmt(x)}`);
  }
  const [shape, flat] = walk(v);
  if (shape.length > 8)
    throw new Error(`tensor data nests ${shape.length} deep — the limit is 8 dimensions`);
  return [shape, flat];
}
function __tensorFmt(t) {
  if (t.size > 24) {
    const shown = Array.from(t.data.slice(0, 24), __fmt).join(", ");
    return `tensor ${__shapeStr(t.shape)} [${shown}, …]`;
  }
  function render(shape, offset) {
    if (shape.length === 1) {
      const parts = [];
      for (let i = 0; i < shape[0]; i++)
        parts.push(__fmt(t.data[offset + i]));
      return "[" + parts.join(", ") + "]";
    }
    const step = __tensorSize(shape.slice(1));
    const parts = [];
    for (let i = 0; i < shape[0]; i++)
      parts.push(render(shape.slice(1), offset + i * step));
    return "[" + parts.join(", ") + "]";
  }
  return `tensor ${__shapeStr(t.shape)} ${render(t.shape, 0)}`;
}
function __typeName(v) {
  if (v instanceof __Tensor)
    return `tensor ${__shapeStr(v.shape)}`;
  return __typeOf(v);
}
function __broadcastShape(sa, sb, verb) {
  // the stated broadcast rule (stone #25), the interpreter's
  // words: trailing-axis alignment; a dimension pair is
  // compatible when equal or one is 1; a missing leading
  // dimension counts as 1; the result takes the larger
  const nd = Math.max(sa.length, sb.length);
  const out = [];
  for (let i = 0; i < nd; i++) {
    const ai = i - (nd - sa.length), bi = i - (nd - sb.length);
    const da = ai >= 0 ? sa[ai] : 1, db = bi >= 0 ? sb[bi] : 1;
    if (da !== db && da !== 1 && db !== 1)
      throw new Error(`TENSOR SHAPE MISMATCH: cannot ${verb} ${__shapeStr(sa)} and ${__shapeStr(sb)} — the shapes do not broadcast (dimension ${i}: ${da} against ${db}; broadcasting needs equal dimensions or a 1)`);
    out.push(Math.max(da, db));
  }
  return out;
}
function __broadcastStrides(shape, resultShape) {
  const strides = new Array(resultShape.length).fill(0);
  let acc = 1;
  for (let i = shape.length - 1; i >= 0; i--) {
    const ri = i + (resultShape.length - shape.length);
    strides[ri] = shape[i] === 1 ? 0 : acc;
    acc *= shape[i];
  }
  return strides;
}
const __TENSOR_VERBS = { "+": "add", "-": "sub", "*": "mul", "/": "div" };
function __tBinop(op, a, b) {
  const verb = __TENSOR_VERBS[op];
  if (op === "+" && (typeof a === "string" || typeof b === "string"))
    return __fmt(a) + __fmt(b);
  const aT = a instanceof __Tensor, bT = b instanceof __Tensor;
  if (!aT && !bT) {
    if (op === "+") return __add(a, b);
    if (op === "-") return __sub(a, b);
    if (op === "*") return __mul(a, b);
    return __div(a, b);
  }
  let shape, out, detail;
  if (aT && bT) {
    if (a.shape.length !== b.shape.length
        || a.shape.some((d, i) => d !== b.shape[i])) {
      // stone #25: the stated broadcast rule — trailing-axis
      // alignment, a pair is compatible when equal or one is
      // 1, a missing leading dimension counts as 1
      shape = __broadcastShape(a.shape, b.shape, verb);
      __tensorCharge(shape);
      const astr = __broadcastStrides(a.shape, shape);
      const bstr = __broadcastStrides(b.shape, shape);
      const rstr = [];
      { let acc = 1;
        for (let i = shape.length - 1; i >= 0; i--) {
          rstr[i] = acc; acc *= shape[i];
        } }
      out = new Float64Array(__tensorSize(shape));
      const apply = (x, y) => __canon(op === "+" ? x + y
        : op === "-" ? x - y : op === "*" ? x * y : x / y);
      for (let flat = 0; flat < out.length; flat++) {
        let rem = flat, ao = 0, bo = 0;
        for (let i = 0; i < shape.length; i++) {
          const coord = Math.floor(rem / rstr[i]);
          rem -= coord * rstr[i];
          ao += coord * astr[i];
          bo += coord * bstr[i];
        }
        out[flat] = apply(a.data[ao], b.data[bo]);
      }
      detail = `tensor ${verb} ${__shapeStr(a.shape)} ${op} ${__shapeStr(b.shape)} -> ${__shapeStr(shape)}`;
      __tensorReceipt(detail, [[shape, out]]);
      return __gop(new __Tensor(shape, out), "binop" + op, [a, b]);
    }
    shape = a.shape;
    __tensorCharge(shape);
    out = new Float64Array(a.size);
    for (let i = 0; i < a.size; i++) {
      const x = a.data[i], y = b.data[i];
      out[i] = __canon(op === "+" ? x + y : op === "-" ? x - y
                       : op === "*" ? x * y : x / y);
    }
    detail = `tensor ${verb} ${__shapeStr(shape)} ${op} ${__shapeStr(shape)} -> ${__shapeStr(shape)}`;
  } else {
    const t = aT ? a : b, s = aT ? b : a;
    if (!__isNum(s))
      throw new Error(`cannot ${verb} ${__typeName(a)} and ${__typeName(b)} — a tensor combines only with a tensor of the same shape or a scalar`);
    shape = t.shape;
    __tensorCharge(shape);
    out = new Float64Array(t.size);
    for (let i = 0; i < t.size; i++) {
      const x = t.data[i];
      out[i] = __canon(op === "+" ? x + s
        : op === "-" ? (aT ? x - s : s - x)
        : op === "*" ? x * s
        : (aT ? x / s : s / x));
    }
    const left = aT ? __shapeStr(shape) : "scalar";
    const right = bT ? __shapeStr(shape) : "scalar";
    detail = `tensor ${verb} ${left} ${op} ${right} -> ${__shapeStr(shape)}`;
  }
  __tensorReceipt(detail, [[shape, out]]);
  return __gop(new __Tensor(shape, out), "binop" + op, [a, b]);
}
function __tNeg(v) {
  if (!(v instanceof __Tensor)) return -v;
  __tensorCharge(v.shape);
  const out = new Float64Array(v.size);
  for (let i = 0; i < v.size; i++) out[i] = __canon(-v.data[i]);
  __tensorReceipt(
    `tensor neg ${__shapeStr(v.shape)} -> ${__shapeStr(v.shape)}`,
    [[v.shape, out]]);
  return __gop(new __Tensor(v.shape, out), "neg", [v]);
}
function __tEq(a, b) {
  if (a instanceof __Tensor || b instanceof __Tensor) {
    if (!(a instanceof __Tensor) || !(b instanceof __Tensor))
      return false;
    if (a.shape.length !== b.shape.length
        || a.shape.some((d, i) => d !== b.shape[i]))
      return false;
    for (let i = 0; i < a.size; i++)
      if (a.data[i] !== b.data[i]) return false;
    return true;
  }
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++)
      if (!__tEq(a[i], b[i])) return false;
    return true;
  }
  if (a && b && typeof a === "object" && typeof b === "object") {
    const ka = Object.keys(a), kb = Object.keys(b);
    if (ka.length !== kb.length) return false;
    for (const k of ka) {
      if (!(k in b)) return false;
      if (!__tEq(a[k], b[k])) return false;
    }
    return true;
  }
  return __eq(a, b);
}
function __tCmp(op, a, b) {
  if (a instanceof __Tensor || b instanceof __Tensor)
    throw new Error(`cannot compare ${__typeName(a)} and ${__typeName(b)} — a tensor has no order; reduce it (tsum, tmean) or compare elements with tat`);
  return __cmp(op, a, b);
}
function __tMod(a, b) {
  if (a instanceof __Tensor || b instanceof __Tensor)
    throw new Error("'%' is not a whole-tensor operation — tensors support + - * / element-wise, dot and matmul");
  return __mod(a, b);
}
function __needTensor(v, who) {
  if (!(v instanceof __Tensor))
    throw new Error(`${who} needs a tensor, got ${__typeName(v)}`);
  return v;
}
function __tensor(data, shapeArg) {
  if (shapeArg === undefined && data instanceof __Tensor) {
    __tensorCharge(data.shape);
    const out = new Float64Array(data.data);
    __tensorReceipt(`tensor made ${__shapeStr(data.shape)}`,
                    [[data.shape, out]]);
    return new __Tensor(data.shape.slice(), out);
  }
  let shape, flat;
  if (shapeArg === undefined) {
    [shape, flat] = __tensorFromNested(data, "tensor");
  } else {
    shape = __parseShape(shapeArg, "tensor", false);
    [, flat] = __tensorFromNested(data, "tensor");
    if (flat.length !== __tensorSize(shape))
      throw new Error(`TENSOR SHAPE MISMATCH: tensor data has ${flat.length} element(s) but shape ${__shapeStr(shape)} needs ${__tensorSize(shape)}`);
  }
  __tensorCharge(shape);
  const out = Float64Array.from(flat);
  __tensorReceipt(`tensor made ${__shapeStr(shape)}`,
                  [[shape, out]]);
  return new __Tensor(shape, out);
}
function __tensorFilled(shapeArg, who, value) {
  const shape = __parseShape(shapeArg, who, false);
  const size = __tensorCharge(shape);
  const out = new Float64Array(size).fill(value);
  __tensorReceipt(`tensor ${who} ${__shapeStr(shape)}`,
                  [[shape, out]]);
  return new __Tensor(shape, out);
}
function __zeros(shape) { return __tensorFilled(shape, "zeros", 0); }
function __ones(shape) { return __tensorFilled(shape, "ones", 1); }
function __eye(n) {
  if (!__isNum(n) || !Number.isInteger(n) || n < 0)
    throw new Error(`eye takes a whole size — eye(3) — got ${__fmt(n)}`);
  const shape = [n, n];
  __tensorCharge(shape);
  const out = new Float64Array(n * n);
  for (let i = 0; i < n; i++) out[i * n + i] = 1;
  __tensorReceipt(`tensor eye ${__shapeStr(shape)}`, [[shape, out]]);
  return new __Tensor(shape, out);
}
function __tensorRange(n) {
  if (!__isNum(n) || !Number.isInteger(n) || n < 0)
    throw new Error("tensor_range takes a whole count — tensor_range(5) is [0, 1, 2, 3, 4]");
  const shape = [n];
  __tensorCharge(shape);
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) out[i] = i;
  __tensorReceipt(`tensor range ${__shapeStr(shape)}`,
                  [[shape, out]]);
  return new __Tensor(shape, out);
}
function __dot(a, b) {
  a = __needTensor(a, "dot");
  b = __needTensor(b, "dot");
  if (a.shape.length !== 1 || b.shape.length !== 1)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot dot ${__shapeStr(a.shape)} with ${__shapeStr(b.shape)} — dot needs two 1-D tensors (use matmul for matrices)`);
  if (a.shape[0] !== b.shape[0])
    throw new Error(`TENSOR SHAPE MISMATCH: cannot dot ${__shapeStr(a.shape)} with ${__shapeStr(b.shape)} — dot needs two vectors of the same length`);
  let total = 0;
  for (let i = 0; i < a.size; i++)
    total = __canon(total + a.data[i] * b.data[i]);
  __tensorReceipt(
    `tensor dot ${__shapeStr(a.shape)} . ${__shapeStr(b.shape)} -> ${__fmt(total)}`,
    [[a.shape, a.data], [b.shape, b.data]]);
  return total;
}
function __matmul(a, b) {
  a = __needTensor(a, "matmul");
  b = __needTensor(b, "matmul");
  if (a.shape.length !== 2 || b.shape.length !== 2)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot matmul ${__shapeStr(a.shape)} by ${__shapeStr(b.shape)} — matmul needs two 2-D tensors (use dot for vectors, reshape to make a matrix)`);
  const m = a.shape[0], k = a.shape[1];
  const k2 = b.shape[0], n = b.shape[1];
  if (k !== k2)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot matmul ${__shapeStr(a.shape)} by ${__shapeStr(b.shape)} — the inner dimensions must agree (${k} against ${k2})`);
  const shape = [m, n];
  __tensorCharge(shape);
  const out = new Float64Array(m * n);
  for (let i = 0; i < m; i++) {
    const aRow = i * k, oRow = i * n;
    for (let kk = 0; kk < k; kk++) {
      const aik = a.data[aRow + kk];
      const bRow = kk * n;
      for (let j = 0; j < n; j++)
        out[oRow + j] = __canon(out[oRow + j] + aik * b.data[bRow + j]);
    }
  }
  __tensorReceipt(
    `tensor matmul ${__shapeStr(a.shape)} x ${__shapeStr(b.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "matmul", [a, b]);
}
function __matmulFast(a, b) {
  // stone #30: the named fast path — the reference algorithm
  // in this home, and the receipt says so ('path reference');
  // the native home's receipt says 'path blas' when BLAS
  // computed it. No graph node: a forward-only verb.
  a = __needTensor(a, "matmul_fast");
  b = __needTensor(b, "matmul_fast");
  if (a.shape.length !== 2 || b.shape.length !== 2)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot matmul_fast ${__shapeStr(a.shape)} by ${__shapeStr(b.shape)} — matmul_fast needs two 2-D tensors (use dot for vectors, reshape to make a matrix)`);
  const m = a.shape[0], k = a.shape[1];
  const k2 = b.shape[0], n = b.shape[1];
  if (k !== k2)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot matmul_fast ${__shapeStr(a.shape)} by ${__shapeStr(b.shape)} — the inner dimensions must agree (${k} against ${k2})`);
  const shape = [m, n];
  __tensorCharge(shape);
  const out = new Float64Array(m * n);
  for (let i = 0; i < m; i++) {
    const aRow = i * k, oRow = i * n;
    for (let kk = 0; kk < k; kk++) {
      const aik = a.data[aRow + kk];
      const bRow = kk * n;
      for (let j = 0; j < n; j++)
        out[oRow + j] = __canon(out[oRow + j] + aik * b.data[bRow + j]);
    }
  }
  __tensorReceipt(
    `tensor matmul_fast ${__shapeStr(a.shape)} x ${__shapeStr(b.shape)} -> ${__shapeStr(shape)} path reference`,
    [[shape, out]]);
  return new __Tensor(shape, out);
}
function __transpose(t) {
  t = __needTensor(t, "transpose");
  const shape = t.shape.slice().reverse();
  __tensorCharge(shape);
  const nd = t.shape.length;
  let out;
  if (nd === 1) {
    out = new Float64Array(t.data);
  } else if (nd === 2) {
    const rows = t.shape[0], cols = t.shape[1];
    out = new Float64Array(rows * cols);
    for (let i = 0; i < rows; i++)
      for (let j = 0; j < cols; j++)
        out[j * rows + i] = t.data[i * cols + j];
  } else {
    const strides = [];
    let acc = 1;
    for (let ax = nd - 1; ax >= 0; ax--) {
      strides[ax] = acc;
      acc *= t.shape[ax];
    }
    out = new Float64Array(t.size);
    for (let flat = 0; flat < t.size; flat++) {
      let rem = flat;
      const coords = [];
      for (let ax = 0; ax < nd; ax++) {
        coords[ax] = Math.floor(rem / strides[ax]);
        rem %= strides[ax];
      }
      let dest = 0;
      for (let ax = nd - 1; ax >= 0; ax--)
        dest = dest * t.shape[ax] + coords[ax];
      out[dest] = t.data[flat];
    }
  }
  __tensorReceipt(
    `tensor transpose ${__shapeStr(t.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "transpose", [t]);
}
function __reshape(t, shapeArg) {
  t = __needTensor(t, "reshape");
  let shape = __parseShape(shapeArg, "reshape", true);
  if (shape.includes(-1)) {
    let known = 1;
    for (const d of shape) if (d !== -1) known *= d;
    if (known === 0 || t.size % known !== 0)
      throw new Error(`TENSOR SHAPE MISMATCH: cannot reshape ${__shapeStr(t.shape)} (${t.size} elements) to ${__shapeStr(shape)} — ${t.size} does not divide by ${known}`);
    shape = shape.map(d => d === -1 ? t.size / known : d);
  }
  if (__tensorSize(shape) !== t.size)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot reshape ${__shapeStr(t.shape)} (${t.size} elements) to ${__shapeStr(shape)} (${__tensorSize(shape)} elements) — reshape keeps every element`);
  __tensorCharge(shape);
  const out = new Float64Array(t.data);
  __tensorReceipt(
    `tensor reshape ${__shapeStr(t.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "reshape", [t]);
}
function __tsum(t) {
  t = __needTensor(t, "tsum");
  let total = 0;
  for (let i = 0; i < t.size; i++) total = __canon(total + t.data[i]);
  __tensorReceipt(
    `tensor sum ${__shapeStr(t.shape)} -> ${__fmt(total)}`,
    [[t.shape, t.data]]);
  return total;
}
function __tmean(t) {
  t = __needTensor(t, "tmean");
  if (t.size === 0)
    throw new Error(`tmean of an empty tensor ${__shapeStr(t.shape)} — there is nothing to average`);
  let total = 0;
  for (let i = 0; i < t.size; i++) total = __canon(total + t.data[i]);
  const mean = __canon(total / t.size);
  __tensorReceipt(
    `tensor mean ${__shapeStr(t.shape)} -> ${__fmt(mean)}`,
    [[t.shape, t.data]]);
  return mean;
}
function __tshape(t) { return __needTensor(t, "tshape").shape.slice(); }
function __tsize(t) { return __needTensor(t, "tsize").size; }
function __tensorOffset(t, idx, who) {
  if (!Array.isArray(idx))
    throw new Error(`${who} needs an index list like [1, 2], got ${__fmt(idx)}`);
  if (idx.length !== t.shape.length)
    throw new Error(`${who} needs ${t.shape.length} index(es) for shape ${__shapeStr(t.shape)}, got ${idx.length}`);
  let offset = 0, stride = 1;
  for (let ax = t.shape.length - 1; ax >= 0; ax--) {
    let i = idx[ax];
    if (typeof __Lazy !== "undefined" && i instanceof __Lazy)
      i = i.force();
    if (!__isNum(i) || !Number.isInteger(i))
      throw new Error(`${who} indexes must be whole numbers, got ${__fmt(i)}`);
    if (i < 0) i += t.shape[ax];
    if (i < 0 || i >= t.shape[ax])
      throw new Error(`${who} index ${__fmt(idx)} is outside shape ${__shapeStr(t.shape)}`);
    offset += i * stride;
    stride *= t.shape[ax];
  }
  return offset;
}
function __tat(t, idx) {
  t = __needTensor(t, "tat");
  return t.data[__tensorOffset(t, idx, "tat")];
}
function __tset(t, idx, value) {
  t = __needTensor(t, "tset");
  if (!__isNum(value))
    throw new Error(`tset value must be a number, got ${__fmt(value)}`);
  t.gop = null;   // stone #28: a write retires the graph
  t.data[__tensorOffset(t, idx, "tset")] = __canon(value);
  return t;
}
function __tlist(t) {
  t = __needTensor(t, "tlist");
  function build(shape, offset) {
    if (shape.length === 1) {
      const out = [];
      for (let i = 0; i < shape[0]; i++) out.push(t.data[offset + i]);
      return out;
    }
    const step = __tensorSize(shape.slice(1));
    const out = [];
    for (let i = 0; i < shape[0]; i++)
      out.push(build(shape.slice(1), offset + i * step));
    return out;
  }
  return build(t.shape, 0);
}
/* Operations (v1.14, stone #24): convolution and the FFT,
   mirroring eri3.py's operations block statement for statement
   — true convolution (kernel flipped), full mode; radix-2
   FFT over complex values interleaved in an [n, 2] tensor;
   the same fault words, the same charge before allocation,
   the same fixed operation order, so the digest agrees. */
function __conv1d(a, k) {
  a = __needTensor(a, "conv1d");
  k = __needTensor(k, "conv1d");
  if (a.shape.length !== 1 || k.shape.length !== 1)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot conv1d ${__shapeStr(a.shape)} with ${__shapeStr(k.shape)} — conv1d needs two 1-D tensors (a signal and a kernel)`);
  const n = a.shape[0], m = k.shape[0];
  if (n === 0 || m === 0)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot conv1d ${__shapeStr(a.shape)} with ${__shapeStr(k.shape)} — the signal and kernel must both be non-empty`);
  const shape = [n + m - 1];
  __tensorCharge(shape);
  const out = new Float64Array(n + m - 1);
  for (let i = 0; i < n + m - 1; i++) {
    let lo = i - (m - 1); if (lo < 0) lo = 0;
    let hi = i; if (hi > n - 1) hi = n - 1;
    let acc = 0;
    for (let j = lo; j <= hi; j++)
      acc = __canon(acc + a.data[j] * k.data[i - j]);
    out[i] = acc;
  }
  __tensorReceipt(
    `tensor conv1d ${__shapeStr(a.shape)} x ${__shapeStr(k.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "barrier:conv1d", [a, k]);
}
function __conv2d(a, k) {
  a = __needTensor(a, "conv2d");
  k = __needTensor(k, "conv2d");
  if (a.shape.length !== 2 || k.shape.length !== 2)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot conv2d ${__shapeStr(a.shape)} with ${__shapeStr(k.shape)} — conv2d needs two 2-D tensors (an image and a kernel)`);
  const h = a.shape[0], w = a.shape[1];
  const kh = k.shape[0], kw = k.shape[1];
  if (h === 0 || w === 0 || kh === 0 || kw === 0)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot conv2d ${__shapeStr(a.shape)} with ${__shapeStr(k.shape)} — the image and kernel must be non-empty in every dimension`);
  const shape = [h + kh - 1, w + kw - 1];
  __tensorCharge(shape);
  const oh = shape[0], ow = shape[1];
  const out = new Float64Array(oh * ow);
  for (let y = 0; y < oh; y++) {
    let ulo = y - (kh - 1); if (ulo < 0) ulo = 0;
    let uhi = y; if (uhi > h - 1) uhi = h - 1;
    for (let x = 0; x < ow; x++) {
      let vlo = x - (kw - 1); if (vlo < 0) vlo = 0;
      let vhi = x; if (vhi > w - 1) vhi = w - 1;
      let acc = 0;
      for (let u = ulo; u <= uhi; u++) {
        const aRow = u * w, kRow = (y - u) * kw;
        for (let v = vlo; v <= vhi; v++)
          acc = __canon(acc + a.data[aRow + v] * k.data[kRow + (x - v)]);
      }
      out[y * ow + x] = acc;
    }
  }
  __tensorReceipt(
    `tensor conv2d ${__shapeStr(a.shape)} x ${__shapeStr(k.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "barrier:conv2d", [a, k]);
}
function __isPow2(n) { return n >= 1 && (n & (n - 1)) === 0; }
function __fftGo(data, n, invert) {
  // iterative radix-2 Cooley–Tukey over interleaved doubles,
  // in place; the operation order is the interpreter's, so
  // every backend rounds the same way
  let j = 0;
  for (let i = 1; i < n; i++) {
    let bit = n >> 1;
    while (j & bit) { j ^= bit; bit >>= 1; }
    j |= bit;
    if (i < j) {
      for (let c = 0; c < 2; c++) {
        const tmp = data[2 * i + c];
        data[2 * i + c] = data[2 * j + c];
        data[2 * j + c] = tmp;
      }
    }
  }
  for (let length = 2; length <= n; length <<= 1) {
    const ang = (2.0 * Math.PI / length) * (invert ? 1.0 : -1.0);
    const wlenR = Math.cos(ang), wlenI = Math.sin(ang);
    const half = length / 2;
    // stone #25: per-stage twiddle table, built by the SAME
    // recurrence from the SAME seed, so every entry is
    // bit-identical to the value the old in-loop advance
    // produced — results and digests do not change
    const tw = new Float64Array(2 * half);
    {
      let wr = 1.0, wi = 0.0;
      for (let off = 0; off < half; off++) {
        tw[2 * off] = wr; tw[2 * off + 1] = wi;
        const nwr = __canon(wr * wlenR - wi * wlenI);
        wi = __canon(wr * wlenI + wi * wlenR);
        wr = nwr;
      }
    }
    for (let base = 0; base < n; base += length) {
      for (let off = 0; off < half; off++) {
        const wr = tw[2 * off], wi = tw[2 * off + 1];
        const u = base + off, v = u + half;
        const ur = data[2 * u], ui = data[2 * u + 1];
        const vr = __canon(data[2 * v] * wr - data[2 * v + 1] * wi);
        const vi = __canon(data[2 * v] * wi + data[2 * v + 1] * wr);
        data[2 * v] = __canon(ur - vr);
        data[2 * v + 1] = __canon(ui - vi);
        data[2 * u] = __canon(ur + vr);
        data[2 * u + 1] = __canon(ui + vi);
      }
    }
  }
  if (invert)
    for (let i = 0; i < 2 * n; i++) data[i] = __canon(data[i] / n);
}
function __fft(t) {
  t = __needTensor(t, "fft");
  let n, complexIn;
  if (t.shape.length === 1) { n = t.shape[0]; complexIn = false; }
  else if (t.shape.length === 2 && t.shape[1] === 2) {
    n = t.shape[0]; complexIn = true;
  } else
    throw new Error(`TENSOR SHAPE MISMATCH: fft needs a real [n] or complex [n, 2] tensor, got ${__shapeStr(t.shape)}`);
  if (!__isPow2(n))
    throw new Error(`TENSOR SHAPE MISMATCH: fft needs a power-of-two length, got ${n} in ${__shapeStr(t.shape)} — fft is radix-2 and pads nothing; pad the signal yourself to the next power of two`);
  const shape = [n, 2];
  __tensorCharge(shape);
  const out = new Float64Array(2 * n);
  if (complexIn) out.set(t.data);
  else for (let i = 0; i < n; i++) out[2 * i] = t.data[i];
  __fftGo(out, n, false);
  __tensorReceipt(
    `tensor fft ${__shapeStr(t.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "barrier:fft", [t]);
}
function __ifft(t) {
  t = __needTensor(t, "ifft");
  if (t.shape.length !== 2 || t.shape[1] !== 2)
    throw new Error(`TENSOR SHAPE MISMATCH: ifft needs a complex [n, 2] tensor, got ${__shapeStr(t.shape)}`);
  const n = t.shape[0];
  if (!__isPow2(n))
    throw new Error(`TENSOR SHAPE MISMATCH: ifft needs a power-of-two length, got ${n} in ${__shapeStr(t.shape)} — ifft is radix-2 and pads nothing`);
  const shape = [n, 2];
  __tensorCharge(shape);
  const out = new Float64Array(t.data);
  __fftGo(out, n, true);
  __tensorReceipt(
    `tensor ifft ${__shapeStr(t.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "barrier:ifft", [t]);
}
/* Parity surface (v1.15, stone #25): tslice, tstack, trand,
   rfft, the LU family and the .npy powers — mirroring
   eri3.py's parity block statement for statement: the same
   fault words, the same operation order, the same receipt
   details, so the digest agrees. */
function __wholeArg(v, what) {
  if (!__isNum(v) || !Number.isInteger(v))
    throw new Error(`${what} must be a whole number, got ${__fmt(v)}`);
  return v;
}
function __tslice(t, axV, stV, enV) {
  t = __needTensor(t, "tslice");
  const axis = __wholeArg(axV, "tslice axis");
  const start = __wholeArg(stV, "tslice start");
  const stop = __wholeArg(enV, "tslice stop");
  let ax = axis;
  if (ax < 0) ax += t.shape.length;
  if (ax < 0 || ax >= t.shape.length)
    throw new Error(`TENSOR INDEX: tslice axis ${axis} does not exist in shape ${__shapeStr(t.shape)}`);
  const dim = t.shape[ax];
  const lo = start < 0 ? start + dim : start;
  const hi = stop < 0 ? stop + dim : stop;
  if (lo < 0 || hi < lo || hi > dim)
    throw new Error(`TENSOR INDEX: tslice range [${lo}, ${hi}) is outside axis ${ax} of length ${dim} in shape ${__shapeStr(t.shape)}`);
  const shape = t.shape.slice();
  shape[ax] = hi - lo;
  __tensorCharge(shape);
  const inner = __tensorSize(t.shape.slice(ax + 1));
  const pre = __tensorSize(t.shape.slice(0, ax));
  const slab = inner * (hi - lo);
  const out = new Float64Array(__tensorSize(shape));
  for (let o = 0; o < pre; o++) {
    const src = (o * dim + lo) * inner;
    out.set(t.data.subarray(src, src + slab), o * slab);
  }
  __tensorReceipt(
    `tensor tslice ${__shapeStr(t.shape)} axis ${ax} [${lo}, ${hi}) -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "tslice", [t], [ax, lo, hi]);
}
function __tstack(a, b, axV) {
  a = __needTensor(a, "tstack");
  b = __needTensor(b, "tstack");
  const axis = __wholeArg(axV, "tstack axis");
  if (a.shape.length !== b.shape.length)
    throw new Error(`TENSOR SHAPE MISMATCH: tstack needs two tensors with the same number of dimensions, got ${__shapeStr(a.shape)} and ${__shapeStr(b.shape)}`);
  let ax = axis;
  if (ax < 0) ax += a.shape.length;
  if (ax < 0 || ax >= a.shape.length)
    throw new Error(`TENSOR INDEX: tstack axis ${axis} does not exist for shape ${__shapeStr(a.shape)}`);
  for (let i = 0; i < a.shape.length; i++) {
    if (i !== ax && a.shape[i] !== b.shape[i])
      throw new Error(`TENSOR SHAPE MISMATCH: cannot stack ${__shapeStr(a.shape)} and ${__shapeStr(b.shape)} along axis ${ax} — every dimension but the stacking axis must agree (dimension ${i}: ${a.shape[i]} against ${b.shape[i]})`);
  }
  const shape = a.shape.slice();
  shape[ax] = a.shape[ax] + b.shape[ax];
  __tensorCharge(shape);
  const inner = __tensorSize(a.shape.slice(ax + 1));
  const pre = __tensorSize(a.shape.slice(0, ax));
  const aslab = inner * a.shape[ax], bslab = inner * b.shape[ax];
  const out = new Float64Array(__tensorSize(shape));
  for (let o = 0; o < pre; o++) {
    out.set(a.data.subarray(o * aslab, (o + 1) * aslab),
            o * (aslab + bslab));
    out.set(b.data.subarray(o * bslab, (o + 1) * bslab),
            o * (aslab + bslab) + aslab);
  }
  __tensorReceipt(
    `tensor tstack ${__shapeStr(a.shape)} + ${__shapeStr(b.shape)} axis ${ax} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "tstack", [a, b], [ax]);
}
function __trand(shapeArg, seedV) {
  const shape = __parseShape(shapeArg, "trand", false);
  const seed = __wholeArg(seedV, "trand seed");
  const state = ((seed % 4294967296) + 4294967296) % 4294967296;
  if (state === 0)
    throw new Error(`TENSOR VALUE: trand seed ${__fmt(seed)} gives the xorshift32 state 0, which never changes — pick any other seed`);
  const size = __tensorCharge(shape);
  const out = new Float64Array(size);
  let s = state | 0;
  for (let i = 0; i < size; i++) {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    out[i] = (s >>> 0) / 4294967296.0;
  }
  __tensorReceipt(
    `tensor trand ${__shapeStr(shape)} seed ${__fmt(seed)}`,
    [[shape, out]]);
  return new __Tensor(shape, out);
}
function __rfft(t) {
  t = __needTensor(t, "rfft");
  if (t.shape.length !== 1)
    throw new Error(`TENSOR SHAPE MISMATCH: rfft needs a real [n] tensor, got ${__shapeStr(t.shape)}`);
  const n = t.shape[0];
  if (!__isPow2(n))
    throw new Error(`TENSOR SHAPE MISMATCH: rfft needs a power-of-two length, got ${n} in ${__shapeStr(t.shape)} — rfft is radix-2 and pads nothing; pad the signal yourself to the next power of two`);
  const shape = [n / 2 + 1, 2];
  __tensorCharge(shape);
  const out = new Float64Array(2 * (n / 2 + 1));
  if (n === 1) {
    out[0] = t.data[0];
  } else {
    const m = n / 2;
    const z = new Float64Array(2 * m);
    for (let i = 0; i < m; i++) {
      z[2 * i] = t.data[2 * i];
      z[2 * i + 1] = t.data[2 * i + 1];
    }
    __fftGo(z, m, false);
    // twiddles by recurrence from the stage seed, as in the
    // interpreter — bit-identical across backends
    const ang = -2.0 * Math.PI / n;
    const sr = Math.cos(ang), si = Math.sin(ang);
    let wr = 1.0, wi = 0.0;
    for (let k = 0; k <= m; k++) {
      const k2 = (m - k) % m;
      const kk = k % m;
      const zkr = z[2 * kk], zki = z[2 * kk + 1];
      const zmr = z[2 * k2], zmi = z[2 * k2 + 1];
      const er = (zkr + zmr) / 2.0, ei = (zki - zmi) / 2.0;
      const orr = (zki + zmi) / 2.0, oi = (zmr - zkr) / 2.0;
      out[2 * k] = __canon(er + __canon(wr * orr - wi * oi));
      out[2 * k + 1] = __canon(ei + __canon(wr * oi + wi * orr));
      const nwr = __canon(wr * sr - wi * si);
      wi = __canon(wr * si + wi * sr);
      wr = nwr;
    }
  }
  __tensorReceipt(
    `tensor rfft ${__shapeStr(t.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "barrier:rfft", [t]);
}
function __luFactor(lu, n) {
  // one LU factorization with partial pivoting drives
  // tsolve, tdet and tinv in every backend; the pivot rule
  // and the operation order are the cross-backend contract
  const perm = [];
  for (let i = 0; i < n; i++) perm.push(i);
  for (let col = 0; col < n; col++) {
    let piv = col, best = Math.abs(lu[col * n + col]);
    for (let r = col + 1; r < n; r++) {
      const v = Math.abs(lu[r * n + col]);
      if (v > best) { best = v; piv = r; }
    }
    if (best === 0.0)
      throw new Error(`TENSOR SINGULAR: the matrix is singular (a zero pivot at step ${col}) — it has no inverse, so this operation has no answer`);
    if (piv !== col) {
      for (let cix = 0; cix < n; cix++) {
        const tmp = lu[col * n + cix];
        lu[col * n + cix] = lu[piv * n + cix];
        lu[piv * n + cix] = tmp;
      }
      const tp = perm[col]; perm[col] = perm[piv]; perm[piv] = tp;
    }
    for (let r = col + 1; r < n; r++) {
      const factor = __canon(lu[r * n + col] / lu[col * n + col]);
      lu[r * n + col] = factor;
      for (let cix = col + 1; cix < n; cix++)
        lu[r * n + cix] = __canon(lu[r * n + cix]
            - __canon(factor * lu[col * n + cix]));
    }
  }
  return perm;
}
function __luSolve(lu, n, perm, x, k) {
  const src = Float64Array.from(x);
  for (let i = 0; i < n; i++)
    for (let c = 0; c < k; c++)
      x[i * k + c] = src[perm[i] * k + c];
  for (let i = 1; i < n; i++)
    for (let j = 0; j < i; j++) {
      const f = lu[i * n + j];
      for (let c = 0; c < k; c++)
        x[i * k + c] = __canon(x[i * k + c]
            - __canon(f * x[j * k + c]));
    }
  for (let i = n - 1; i >= 0; i--) {
    for (let j = i + 1; j < n; j++) {
      const f = lu[i * n + j];
      for (let c = 0; c < k; c++)
        x[i * k + c] = __canon(x[i * k + c]
            - __canon(f * x[j * k + c]));
    }
    const dv = lu[i * n + i];
    for (let c = 0; c < k; c++)
      x[i * k + c] = __canon(x[i * k + c] / dv);
  }
}
function __needSquare(t, who) {
  if (t.shape.length !== 2 || t.shape[0] !== t.shape[1])
    throw new Error(`TENSOR SHAPE MISMATCH: ${who} needs a square [n, n] matrix, got ${__shapeStr(t.shape)}`);
}
function __tsolve(a, b) {
  a = __needTensor(a, "tsolve");
  b = __needTensor(b, "tsolve");
  __needSquare(a, "tsolve");
  const n = a.shape[0];
  let k;
  if (b.shape.length === 1 && b.shape[0] === n) k = 1;
  else if (b.shape.length === 2 && b.shape[0] === n) k = b.shape[1];
  else
    throw new Error(`TENSOR SHAPE MISMATCH: tsolve needs the right side to be [n] or [n, k] with the same n as the matrix ${__shapeStr(a.shape)}, got ${__shapeStr(b.shape)}`);
  __tensorCharge(b.shape);
  const lu = Float64Array.from(a.data);
  const perm = __luFactor(lu, n);
  const out = Float64Array.from(b.data);
  __luSolve(lu, n, perm, out, k);
  __tensorReceipt(
    `tensor tsolve ${__shapeStr(a.shape)} x ${__shapeStr(b.shape)} -> ${__shapeStr(b.shape)}`,
    [[b.shape, out]]);
  return __gop(new __Tensor(b.shape.slice(), out), "barrier:tsolve", [a, b]);
}
function __permSign(perm) {
  const seen = new Array(perm.length).fill(false);
  let sign = 1;
  for (let i = 0; i < perm.length; i++) {
    if (seen[i]) continue;
    let length = 0, j = i;
    while (!seen[j]) { seen[j] = true; j = perm[j]; length++; }
    if (length > 1 && (length - 1) % 2 === 1) sign = -sign;
  }
  return sign;
}
function __tdet(a) {
  a = __needTensor(a, "tdet");
  __needSquare(a, "tdet");
  const n = a.shape[0];
  const lu = Float64Array.from(a.data);
  const perm = __luFactor(lu, n);
  let det = __permSign(perm);
  for (let i = 0; i < n; i++)
    det = __canon(det * lu[i * n + i]);
  __tensorReceipt(
    `tensor tdet ${__shapeStr(a.shape)} -> ${__fmt(det)}`,
    [[a.shape, a.data]]);
  return det;
}
function __tinv(a) {
  a = __needTensor(a, "tinv");
  __needSquare(a, "tinv");
  const n = a.shape[0];
  const shape = [n, n];
  __tensorCharge(shape);
  const lu = Float64Array.from(a.data);
  const perm = __luFactor(lu, n);
  const out = new Float64Array(n * n);
  for (let c = 0; c < n; c++) {
    const col = new Float64Array(n);
    for (let i = 0; i < n; i++) col[i] = i === c ? 1.0 : 0.0;
    __luSolve(lu, n, perm, col, 1);
    for (let i = 0; i < n; i++) out[i * n + c] = col[i];
  }
  __tensorReceipt(
    `tensor tinv ${__shapeStr(a.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "barrier:tinv", [a]);
}
// stone #27 (v1.17): the ML layer. The portable exp kernel is
// the interpreter's, statement for statement — platform
// Math.exp is deliberately NOT used: its bits are V8's, not
// glibc's, and a receipt digest hashes the bits (the two
// disagree on about 7.5% of inputs, ~1 ulp each — small, and
// fatal to a chain). Constants are exact rationals rendered
// as decimals; every backend parses them to the same doubles.
const __ML_DV = new DataView(new ArrayBuffer(8));
function __mlHi(x) {
  __ML_DV.setFloat64(0, x, true);
  return __ML_DV.getUint32(4, true);
}
function __mlPow2(k) {
  __ML_DV.setUint32(0, 0, true);
  __ML_DV.setUint32(4, (k + 1023) << 20, true);
  return __ML_DV.getFloat64(0, true);
}
function __mlScalbn(y, k) {
  if (k >= -1022 && k <= 1023) return y * __mlPow2(k);
  if (k < -1022) return (y * __mlPow2(k + 1000)) * __mlPow2(-1000);
  return (y * __mlPow2(1000)) * __mlPow2(k - 1000);
}
function __mlExp(x) {
  if (x !== x) return x + x;
  const hi = __mlHi(x);
  if ((hi & 0x7fffffff) >= 0x7ff00000)
    return (hi >>> 31) === 0 ? Infinity : 0.0;
  if (x > 709.782712893384) return Infinity;
  if (x < -745.1332191019411) return 0.0;
  let k, hpart, lpart;
  if (Math.abs(x) <= 0.2079441541679836) {
    k = 0; hpart = x; lpart = 0.0;
  } else {
    k = Math.trunc(1.4426950408889634 * x + (x > 0 ? 0.5 : -0.5));
    const t = k;
    hpart = x - t * 0.6931471803691238;
    lpart = t * 1.9082149292705877e-10;
  }
  const r = hpart - lpart;
  const t2 = r * r;
  const c = r - t2 * (0.16666666666666666 + t2 * (-0.002777777777777778
    + t2 * (6.613756613756614e-05 + t2 * (-1.6534391534391535e-06
    + t2 * (4.17535139757362e-08 + t2 * (-1.0568380277374986e-09
    + t2 * 2.6765073061369358e-11))))));
  if (k === 0) return 1.0 - ((r * c) / (c - 2.0) - r);
  const y = 1.0 - ((lpart - (r * c) / (2.0 - c)) - hpart);
  return __mlScalbn(y, k);
}
function __mlSigmoid(x) {
  if (x !== x) return x + x;
  if (x >= 0.0) return 1.0 / (1.0 + __mlExp(-x));
  const e = __mlExp(x);
  return e / (1.0 + e);
}
const __ML_TANH_C = [-0.3333333333333333, 0.13333333333333333,
  -0.05396825396825397, 0.021869488536155203,
  -0.008863235529902197, 0.003592128036572481,
  -0.0014558343870513183, 0.000590027440945586,
  -0.00023912911424355248, 9.691537956929451e-05,
  -3.927832388331683e-05, 1.5918905069328964e-05];
function __mlTanh(x) {
  if (x !== x) return x + x;
  if (x === 0.0) return x;
  const ax = Math.abs(x);
  if (ax >= 22.0) return x > 0 ? 1.0 : -1.0;
  if (ax < 0.25) {
    const u = x * x;
    let p = __ML_TANH_C[__ML_TANH_C.length - 1];
    for (let i = __ML_TANH_C.length - 2; i >= 0; i--)
      p = __ML_TANH_C[i] + u * p;
    return x * (1.0 + u * p);
  }
  const t = __mlExp(2.0 * ax);
  const s = (t - 1.0) / (t + 1.0);
  return x > 0 ? s : -s;
}
function __mlRelu(x) {
  if (x !== x) return x;
  return x > 0.0 ? x : 0.0;
}
function __mlActivation(t, who, fn) {
  t = __needTensor(t, who);
  __tensorCharge(t.shape);
  const out = new Float64Array(t.size);
  for (let i = 0; i < t.size; i++) out[i] = __canon(fn(t.data[i]));
  __tensorReceipt(
    `tensor ${who} ${__shapeStr(t.shape)} -> ${__shapeStr(t.shape)}`,
    [[t.shape, out]]);
  return __gop(new __Tensor(t.shape.slice(), out), who, [t]);
}
function __relu(t) { return __mlActivation(t, "relu", __mlRelu); }
function __sigmoid(t) { return __mlActivation(t, "sigmoid", __mlSigmoid); }
function __tanh(t) { return __mlActivation(t, "tanh", __mlTanh); }
function __softmax(t, axV) {
  t = __needTensor(t, "softmax");
  const nd = t.shape.length;
  let ax;
  if (axV === undefined) {
    ax = nd - 1;
  } else {
    const raw = __wholeArg(axV, "softmax axis");
    ax = raw < 0 ? raw + nd : raw;
    if (ax < 0 || ax >= nd)
      throw new Error(`TENSOR INDEX: softmax axis ${raw} does not exist in shape ${__shapeStr(t.shape)}`);
  }
  __tensorCharge(t.shape);
  const out = new Float64Array(t.size);
  const n = t.shape[ax];
  let stride = 1;
  for (let d = ax + 1; d < nd; d++) stride *= t.shape[d];
  const block = n * stride;
  for (let base = 0; base < t.size; base += block) {
    for (let off = 0; off < stride; off++) {
      let m = null, nan = false;
      for (let j = 0; j < n; j++) {
        const v = t.data[base + off + j * stride];
        if (v !== v) nan = true;
        else if (m === null || v > m) m = v;
      }
      if (nan) m = NaN;
      let total = 0;
      for (let j = 0; j < n; j++) {
        const idx = base + off + j * stride;
        const e = __mlExp(t.data[idx] - m);
        out[idx] = e;
        total += e;
      }
      for (let j = 0; j < n; j++) {
        const idx = base + off + j * stride;
        out[idx] = __canon(out[idx] / total);
      }
    }
  }
  __tensorReceipt(
    `tensor softmax ${__shapeStr(t.shape)} axis ${ax} -> ${__shapeStr(t.shape)}`,
    [[t.shape, out]]);
  return __gop(new __Tensor(t.shape.slice(), out), "softmax", [t], [ax]);
}
function __matvec(a, v) {
  a = __needTensor(a, "matvec");
  v = __needTensor(v, "matvec");
  if (a.shape.length !== 2 || v.shape.length !== 1)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot matvec ${__shapeStr(a.shape)} by ${__shapeStr(v.shape)} — matvec needs a 2-D tensor and a 1-D tensor (a matrix and a vector; use matmul for two matrices, dot for two vectors)`);
  const m = a.shape[0], n = a.shape[1];
  if (v.shape[0] !== n)
    throw new Error(`TENSOR SHAPE MISMATCH: cannot matvec ${__shapeStr(a.shape)} by ${__shapeStr(v.shape)} — the inner dimensions must agree (${n} against ${v.shape[0]})`);
  const shape = [m];
  __tensorCharge(shape);
  const out = new Float64Array(m);
  for (let i = 0; i < m; i++) {
    const base = i * n;
    let acc = 0;
    for (let k = 0; k < n; k++) acc += a.data[base + k] * v.data[k];
    out[i] = __canon(acc);
  }
  __tensorReceipt(
    `tensor matvec ${__shapeStr(a.shape)} x ${__shapeStr(v.shape)} -> ${__shapeStr(shape)}`,
    [[shape, out]]);
  return __gop(new __Tensor(shape, out), "matvec", [a, v]);
}
function __npyBytes(t) {
  // the .npy v1.0 form: NumPy's own container — magic,
  // version, a padded header dict, then the packed
  // little-endian doubles; np.load reads exactly these bytes
  let shapeTxt;
  if (t.shape.length === 1) shapeTxt = `(${t.shape[0]},)`;
  else shapeTxt = "(" + t.shape.join(", ") + ")";
  let header = `{'descr': '<f8', 'fortran_order': False, 'shape': ${shapeTxt}, }`;
  const pad = (64 - (10 + header.length + 1) % 64) % 64;
  header = header + " ".repeat(pad) + "\n";
  const head = Buffer.alloc(10);
  head.write("\x93NUMPY\x01\x00", 0, "latin1");
  head.writeUInt16LE(header.length, 8);
  return Buffer.concat([head, Buffer.from(header, "latin1"),
    Buffer.from(t.data.buffer, t.data.byteOffset, t.data.byteLength)]);
}
function __npyParse(raw, path) {
  const bad = (why) => {
    throw new Error(`TENSOR FILE: '${path}' is not a tensor file tload can read — ${why}`);
  };
  if (raw.length < 10 || raw.toString("latin1", 0, 6) !== "\x93NUMPY")
    bad("bad magic (not a .npy file)");
  if (raw[6] !== 1 || raw[7] !== 0)
    bad(`unsupported .npy version ${raw[6]}.${raw[7]} (tload reads version 1.0)`);
  const hlen = raw.readUInt16LE(8);
  if (raw.length < 10 + hlen)
    bad("the header is truncated");
  const htxt = raw.toString("latin1", 10, 10 + hlen);
  const dm = /'descr':\s*'([^']*)'/.exec(htxt);
  const descr = dm ? dm[1] : null;
  if (descr !== "<f8")
    bad(`descr is ${descr === null ? "None" : `'${descr}'`} — tload reads only '<f8' (little-endian float64)`);
  const fm = /'fortran_order':\s*(True|False)/.exec(htxt);
  if (fm && fm[1] === "True")
    bad("fortran_order is True — tload reads only C-order (row-major) data");
  const sm = /'shape':\s*\(([^)]*)\)/.exec(htxt);
  let shape = null;
  if (sm) {
    const parts = sm[1].split(",").map(s => s.trim())
      .filter(s => s.length > 0);
    shape = parts.map(s => /^[+-]?\d+$/.test(s)
      ? parseInt(s, 10) : NaN);
    if (shape.some(d => !Number.isInteger(d) || d < 0))
      shape = null;
  }
  if (!shape || shape.length === 0 || shape.length > 8)
    bad(`shape ${sm ? "(" + sm[1] + ")" : "None"} is not a shape tload can hold`);
  const need = __tensorSize(shape) * 8;
  if (raw.length - (10 + hlen) < need)
    bad(`the data is truncated (${raw.length - (10 + hlen)} of ${need} bytes)`);
  const data = new Float64Array(need / 8);
  raw.copy(Buffer.from(data.buffer, data.byteOffset,
                         data.byteLength), 0, 10 + hlen);
  return [shape, data];
}
function __tsave(t, p) {
  t = __needTensor(t, "tsave");
  if (typeof p !== "string")
    throw new Error(`tsave needs a file path as text, got ${__fmt(p)}`);
  __need("files", "tsave");
  __spend("files", 1);
  const payload = __npyBytes(t);
  fs.writeFileSync(p, payload);
  __receipt("power",
    `tsave ${p} (${__shapeStr(t.shape)}, ${payload.length} bytes)`,
    payload.toString("base64"));
  return payload.length;
}
function __tload(p) {
  if (typeof p !== "string")
    throw new Error(`tload needs a file path as text, got ${__fmt(p)}`);
  __need("files", "tload");
  __spend("files", 1);
  let raw;
  try {
    raw = fs.readFileSync(p);
  } catch (ex) {
    throw new Error(`cannot read '${p}': ${ex.message}`);
  }
  const [shape, data] = __npyParse(raw, p);
  __tensorCharge(shape);
  __receipt("power",
    `tload ${p} -> ${__shapeStr(shape)} ${__tensorTag([[shape, data]])}`,
    raw.toString("base64"));
  return new __Tensor(shape, data);
}
function __tIdx(obj, idx) {
  if (!(obj instanceof __Tensor)) return __idx(obj, idx);
  if (!__isNum(idx) || !Number.isInteger(idx))
    throw new Error(`cannot read index ${__fmt(idx)} here`);
  let i = idx;
  if (i < 0) i += obj.shape[0];
  if (i < 0 || i >= obj.shape[0])
    throw new Error(`cannot read index ${__fmt(idx)} here`);
  if (obj.shape.length === 1) return obj.data[i];
  const sub = obj.shape.slice(1);
  const step = __tensorSize(sub);
  __tensorCharge(sub);
  return new __Tensor(sub,
    obj.data.slice(i * step, (i + 1) * step));
}
function __tSetIdx(obj, idx, value) {
  if (!(obj instanceof __Tensor)) { return __setIdx(obj, idx, value); }
  if (typeof __Lazy !== "undefined" && value instanceof __Lazy)
    value = value.force();
  if (typeof __LazySeq !== "undefined" && value instanceof __LazySeq)
    value = value.materialize();
  if (!__isNum(idx) || !Number.isInteger(idx))
    throw new Error(`cannot write index ${__fmt(idx)} here`);
  let i = idx;
  if (i < 0) i += obj.shape[0];
  if (i < 0 || i >= obj.shape[0])
    throw new Error(`cannot write index ${__fmt(idx)} here`);
  if (obj.shape.length === 1) {
    if (!__isNum(value))
      throw new Error(`a tensor element must be a number, got ${__fmt(value)}`);
    obj.gop = null;   // stone #28: a write retires the graph
    obj.data[i] = __canon(value);
    return value;
  }
  const sub = obj.shape.slice(1);
  const step = __tensorSize(sub);
  const base = i * step;
  if (__isNum(value)) {
    obj.gop = null;   // stone #28: a write retires the graph
    for (let j = 0; j < step; j++) obj.data[base + j] = __canon(value);
    return value;
  }
  let flat;
  if (value instanceof __Tensor) {
    if (value.shape.length !== sub.length
        || value.shape.some((d, k) => d !== sub[k]))
      throw new Error(`TENSOR SHAPE MISMATCH: cannot write ${__shapeStr(value.shape)} into a row of ${__shapeStr(obj.shape)} — the row shape is ${__shapeStr(sub)}`);
    flat = value.data;
  } else if (Array.isArray(value)) {
    const [vshape, vflat] = __tensorFromNested(value, "tensor");
    if (vshape.length !== sub.length
        || vshape.some((d, k) => d !== sub[k]))
      throw new Error(`TENSOR SHAPE MISMATCH: cannot write ${__shapeStr(vshape)} into a row of ${__shapeStr(obj.shape)} — the row shape is ${__shapeStr(sub)}`);
    flat = vflat;
  } else {
    throw new Error(`cannot write ${__fmt(value)} into a tensor row of shape ${__shapeStr(sub)}`);
  }
  obj.gop = null;   // stone #28: a write retires the graph
  for (let j = 0; j < step; j++) obj.data[base + j] = flat[j];
  return value;
}
function __tIter(v) {
  if (v instanceof __Tensor)
    throw new Error("for loop needs a list — tensors move whole (index a row with a[i], or reduce with tsum/tmean)");
  return v;
}
/* Stone #28 (v1.18): the log kernel, the losses, reverse-mode
   autograd and the optimizers — a statement-for-statement port
   of the interpreter's section of the same name, for the same
   reason every stone is: a receipt digest hashes result bytes,
   and the JS home must produce the interpreter's bytes. */
const __ML_SQRT2 = 1.4142135623730951;
const __ML_LN2_HI = 0.6931471803691238;
const __ML_LN2_LO = 1.9082149292705877e-10;
const __ML_LOG_C = [
  0.030303030303030304, 0.03225806451612903, 0.034482758620689655,
  0.037037037037037035, 0.04, 0.043478260869565216,
  0.047619047619047616, 0.05263157894736842, 0.058823529411764705,
  0.06666666666666667, 0.07692307692307693, 0.09090909090909091,
  0.1111111111111111, 0.14285714285714285, 0.2,
  0.3333333333333333, 1.0];
function __mlLog(x) {
  if (x !== x) return x + x;
  if (x === Infinity) return Infinity;
  if (x === 1.0) return 0.0;
  __ML_DV.setFloat64(0, x, true);
  let lo = __ML_DV.getUint32(0, true);
  let hi = __ML_DV.getUint32(4, true);
  let field = (hi >>> 20) & 0x7FF;
  let e;
  if (field === 0) {
    x = x * __mlPow2(64);
    __ML_DV.setFloat64(0, x, true);
    lo = __ML_DV.getUint32(0, true);
    hi = __ML_DV.getUint32(4, true);
    field = (hi >>> 20) & 0x7FF;
    e = field - 1023 - 64;
  } else {
    e = field - 1023;
  }
  __ML_DV.setUint32(0, lo, true);
  __ML_DV.setUint32(4, (1023 << 20) | (hi & 0xFFFFF), true);
  let m = __ML_DV.getFloat64(0, true);
  if (m > __ML_SQRT2) { m = m * 0.5; e = e + 1; }
  const s = (m - 1.0) / (m + 1.0);
  const s2 = s * s;
  let p = __ML_LOG_C[0];
  for (let i = 1; i < __ML_LOG_C.length; i++) p = __ML_LOG_C[i] + s2 * p;
  const logm = 2.0 * s * p;
  return (e * __ML_LN2_HI + logm) + e * __ML_LN2_LO;
}
function __tlog(t) {
  t = __needTensor(t, "tlog");
  for (let i = 0; i < t.size; i++) {
    const v = t.data[i];
    if (v !== v || v <= 0.0)
      throw new Error(`TENSOR VALUE: tlog needs positive numbers, got ${__fmt(v)} in ${__shapeStr(t.shape)} — the log of zero or a negative has no real answer, and Ola faults rather than return -inf or NaN`);
  }
  __tensorCharge(t.shape);
  const out = new Float64Array(t.size);
  for (let i = 0; i < t.size; i++) out[i] = __canon(__mlLog(t.data[i]));
  __tensorReceipt(
    `tensor tlog ${__shapeStr(t.shape)} -> ${__shapeStr(t.shape)}`,
    [[t.shape, out]]);
  return __gop(new __Tensor(t.shape.slice(), out), "tlog", [t]);
}
function __softmaxData(t, ax) {
  const shape = t.shape;
  const n = shape[ax];
  let stride = 1;
  for (let d = ax + 1; d < shape.length; d++) stride *= shape[d];
  const block = n * stride;
  const data = t.data;
  const out = new Float64Array(data.length);
  if (data.length === 0) return out;
  for (let base = 0; base < data.length; base += block) {
    for (let off = 0; off < stride; off++) {
      let m = null, nan = false;
      for (let j = 0; j < n; j++) {
        const v = data[base + off + j * stride];
        if (v !== v) nan = true;
        else if (m === null || v > m) m = v;
      }
      if (nan) m = NaN;
      let total = 0.0;
      for (let j = 0; j < n; j++) {
        const idx = base + off + j * stride;
        const e = __mlExp(data[idx] - m);
        out[idx] = e;
        total += e;
      }
      for (let j = 0; j < n; j++) {
        const idx = base + off + j * stride;
        out[idx] = __canon(out[idx] / total);
      }
    }
  }
  return out;
}
function __crossEntropy(logits, targets) {
  const z = __needTensor(logits, "cross_entropy");
  const y = __needTensor(targets, "cross_entropy");
  if (z.shape.length !== 2 || z.shape.length !== y.shape.length
      || z.shape.some((d, i) => d !== y.shape[i]))
    throw new Error(`TENSOR SHAPE MISMATCH: cross_entropy needs logits and targets of the same 2-D shape [batch, classes], got ${__shapeStr(z.shape)} and ${__shapeStr(y.shape)}`);
  const batch = z.shape[0], classes = z.shape[1];
  if (batch === 0 || classes === 0)
    throw new Error(`TENSOR VALUE: cross_entropy needs a non-empty [batch, classes], got ${__shapeStr(z.shape)} — there is no loss of nothing`);
  __tensorCharge([1]);
  let total = 0.0;
  const zd = z.data, yd = y.data;
  for (let i = 0; i < batch; i++) {
    const base = i * classes;
    let m = null, nan = false;
    for (let c = 0; c < classes; c++) {
      const v = zd[base + c];
      if (v !== v) nan = true;
      else if (m === null || v > m) m = v;
    }
    if (nan) m = NaN;
    let s = 0.0;
    for (let c = 0; c < classes; c++) s += __mlExp(zd[base + c] - m);
    const lse = m + __mlLog(s);
    for (let c = 0; c < classes; c++)
      total += yd[base + c] * (zd[base + c] - lse);
  }
  const out = new Float64Array([__canon(-total / batch)]);
  __tensorReceipt(
    `tensor cross_entropy ${__shapeStr(z.shape)} x ${__shapeStr(y.shape)} -> [1]`,
    [[[1], out]]);
  return __gop(new __Tensor([1], out), "cross_entropy", [z, y]);
}
function __tmse(pred, target) {
  const p = __needTensor(pred, "tmse");
  const t = __needTensor(target, "tmse");
  if (p.shape.length !== t.shape.length
      || p.shape.some((d, i) => d !== t.shape[i]))
    throw new Error(`TENSOR SHAPE MISMATCH: tmse needs a prediction and a target of the same shape, got ${__shapeStr(p.shape)} and ${__shapeStr(t.shape)}`);
  if (p.size === 0)
    throw new Error(`TENSOR VALUE: tmse of an empty tensor ${__shapeStr(p.shape)} — there is nothing to average`);
  __tensorCharge([1]);
  let acc = 0.0;
  for (let i = 0; i < p.size; i++) {
    const d = p.data[i] - t.data[i];
    acc += d * d;
  }
  const out = new Float64Array([__canon(acc / p.size)]);
  __tensorReceipt(
    `tensor tmse ${__shapeStr(p.shape)} x ${__shapeStr(t.shape)} -> [1]`,
    [[[1], out]]);
  return __gop(new __Tensor([1], out), "tmse", [p, t]);
}
/* Raw helpers: the backward pass's arithmetic on bare data —
   no receipts, no charges, exactly the interpreter's loops. */
function __fdiv(x, y) { return __canon(x / y); }
function __rawMatmul(a, b) {
  const m = a.shape[0], k = a.shape[1], n = b.shape[1];
  const out = new Float64Array(m * n);
  for (let i = 0; i < m; i++) {
    const aRow = i * k, oRow = i * n;
    for (let kk = 0; kk < k; kk++) {
      const aik = a.data[aRow + kk];
      const bRow = kk * n;
      for (let j = 0; j < n; j++)
        out[oRow + j] = __canon(out[oRow + j] + aik * b.data[bRow + j]);
    }
  }
  return new __Tensor([m, n], out);
}
function __rawTranspose(t) {
  const shape = t.shape.slice().reverse();
  const nd = t.shape.length;
  const out = new Float64Array(t.size);
  if (nd === 1) {
    out.set(t.data);
  } else if (nd === 2) {
    const rows = t.shape[0], cols = t.shape[1];
    for (let i = 0; i < rows; i++)
      for (let j = 0; j < cols; j++)
        out[j * rows + i] = t.data[i * cols + j];
  } else {
    const strides = [];
    let acc = 1;
    for (let ax = nd - 1; ax >= 0; ax--) {
      strides[ax] = acc; acc *= t.shape[ax];
    }
    for (let flat = 0; flat < t.size; flat++) {
      let rem = flat;
      const coords = [];
      for (let ax = 0; ax < nd; ax++) {
        coords[ax] = Math.floor(rem / strides[ax]);
        rem %= strides[ax];
      }
      let dest = 0;
      for (let ax = nd - 1; ax >= 0; ax--)
        dest = dest * t.shape[ax] + coords[ax];
      out[dest] = t.data[flat];
    }
  }
  return new __Tensor(shape, out);
}
function __bcastApply(op, a, b) {
  const shape = __broadcastShape(a.shape, b.shape, "autograd");
  const astr = __broadcastStrides(a.shape, shape);
  const bstr = __broadcastStrides(b.shape, shape);
  const rstr = [];
  { let acc = 1;
    for (let i = shape.length - 1; i >= 0; i--) {
      rstr[i] = acc; acc *= shape[i];
    } }
  const out = new Float64Array(__tensorSize(shape));
  const apply = (x, y) => op === "+" ? __canon(x + y)
    : op === "-" ? __canon(x - y)
    : op === "*" ? __canon(x * y) : __fdiv(x, y);
  for (let flat = 0; flat < out.length; flat++) {
    let rem = flat, ao = 0, bo = 0;
    for (let i = 0; i < shape.length; i++) {
      const coord = Math.floor(rem / rstr[i]);
      rem -= coord * rstr[i];
      ao += coord * astr[i];
      bo += coord * bstr[i];
    }
    out[flat] = apply(a.data[ao], b.data[bo]);
  }
  return new __Tensor(shape, out);
}
function __unbroadcast(g, shape) {
  if (g.shape.length === shape.length
      && g.shape.every((d, i) => d === shape[i]))
    return new __Tensor(shape.slice(), new Float64Array(g.data));
  const gs = __broadcastStrides(shape, g.shape);
  const out = new Float64Array(__tensorSize(shape));
  for (let flat = 0; flat < g.data.length; flat++) {
    let rem = flat, dest = 0;
    for (let ax = g.shape.length - 1; ax >= 0; ax--) {
      const coord = rem % g.shape[ax];
      rem = Math.floor(rem / g.shape[ax]);
      dest += (gs[ax] === 0 ? 0 : coord) * gs[ax];
    }
    out[dest] = __canon(out[dest] + g.data[flat]);
  }
  return new __Tensor(shape.slice(), out);
}
function __opnd(v, shape, outShape) {
  if (v instanceof __Tensor) return v;
  const out = new Float64Array(__tensorSize(outShape));
  out.fill(v);
  return new __Tensor(outShape.slice(), out);
}
function __bwBinop(op, node, out, g) {
  const a = node[1][0], b = node[1][1];
  const A = __opnd(a, null, out.shape), B = __opnd(b, null, out.shape);
  let ga = null, gb = null;
  if (op === "+") { ga = g; gb = g; }
  else if (op === "-") {
    ga = g;
    gb = new __Tensor(g.shape.slice(),
      Float64Array.from(g.data, v => __canon(-v)));
  } else if (op === "*") {
    ga = __bcastApply("*", g, B);
    gb = __bcastApply("*", g, A);
  } else {
    ga = __unbroadcast(__bcastApply("/", g, B), A.shape);
    const num = __bcastApply("*", g, A);
    const den = __bcastApply("*", B, B);
    gb = new __Tensor(num.shape.slice(),
      Float64Array.from(__bcastApply("/", num, den).data,
        v => __canon(-v)));
    return [ga, gb];
  }
  return [__unbroadcast(ga, A.shape), __unbroadcast(gb, B.shape)];
}
const __BACKWARD = {
  "binop+": (n, o, g) => __bwBinop("+", n, o, g),
  "binop-": (n, o, g) => __bwBinop("-", n, o, g),
  "binop*": (n, o, g) => __bwBinop("*", n, o, g),
  "binop/": (n, o, g) => __bwBinop("/", n, o, g),
  "neg": (n, o, g) => [new __Tensor(g.shape.slice(),
    Float64Array.from(g.data, v => __canon(-v)))],

  "matmul": (n, o, g) => [
    __rawMatmul(g, __rawTranspose(n[1][1])),
    __rawMatmul(__rawTranspose(n[1][0]), g)],
  "matvec": (n, o, g) => {
    const a = n[1][0], v = n[1][1];
    const ga = new __Tensor(a.shape.slice(),
      new Float64Array(a.size));
    for (let i = 0; i < a.shape[0]; i++)
      for (let j = 0; j < a.shape[1]; j++)
        ga.data[i * a.shape[1] + j] =
          __canon(g.data[i] * v.data[j]);
    const gv = new __Tensor(v.shape.slice(),
      new Float64Array(v.size));
    for (let j = 0; j < a.shape[1]; j++) {
      let total = 0.0;
      for (let i = 0; i < a.shape[0]; i++)
        total += a.data[i * a.shape[1] + j] * g.data[i];
      gv.data[j] = __canon(total);
    }
    return [ga, gv];
  },
  "transpose": (n, o, g) => [__rawTranspose(g)],
  "reshape": (n, o, g) => [new __Tensor(n[1][0].shape.slice(),
    new Float64Array(g.data))],
  "tslice": (n, o, g) => {
    const t = n[1][0];
    const [ax, lo, hi] = n[2];
    const out = new Float64Array(t.size);
    const inner = __tensorSize(t.shape.slice(ax + 1));
    const pre = __tensorSize(t.shape.slice(0, ax));
    const slab = inner * (hi - lo);
    for (let p = 0; p < pre; p++)
      out.set(g.data.subarray(p * slab, (p + 1) * slab),
              (p * t.shape[ax] + lo) * inner);
    return [new __Tensor(t.shape.slice(), out)];
  },
  "tstack": (n, o, g) => {
    const [a, b] = n[1];
    const ax = n[2][0];
    const inner = __tensorSize(a.shape.slice(ax + 1));
    const pre = __tensorSize(a.shape.slice(0, ax));
    const aslab = inner * a.shape[ax], bslab = inner * b.shape[ax];
    const ga = new Float64Array(a.size), gb = new Float64Array(b.size);
    for (let p = 0; p < pre; p++) {
      ga.set(g.data.subarray(p * (aslab + bslab),
             p * (aslab + bslab) + aslab), p * aslab);
      gb.set(g.data.subarray(p * (aslab + bslab) + aslab,
             (p + 1) * (aslab + bslab)), p * bslab);
    }
    return [new __Tensor(a.shape.slice(), ga),
            new __Tensor(b.shape.slice(), gb)];
  },
  "relu": (n, o, g) => {
    const t = n[1][0];
    const out = new Float64Array(t.size);
    for (let i = 0; i < t.size; i++)
      out[i] = __canon(g.data[i] * (t.data[i] > 0.0 ? 1.0 : 0.0));
    return [new __Tensor(t.shape.slice(), out)];
  },
  "sigmoid": (n, o, g) => {
    const out = new Float64Array(o.size);
    for (let i = 0; i < o.size; i++)
      out[i] = __canon(g.data[i]
        * __canon(o.data[i] * __canon(1.0 - o.data[i])));
    return [new __Tensor(o.shape.slice(), out)];
  },
  "tanh": (n, o, g) => {
    const out = new Float64Array(o.size);
    for (let i = 0; i < o.size; i++)
      out[i] = __canon(g.data[i]
        * __canon(1.0 - __canon(o.data[i] * o.data[i])));
    return [new __Tensor(o.shape.slice(), out)];
  },
  "softmax": (n, o, g) => {
    const ax = n[2][0];
    const out = new Float64Array(o.size);
    const inner = __tensorSize(o.shape.slice(ax + 1));
    const outer = __tensorSize(o.shape.slice(0, ax));
    const dim = o.shape[ax];
    for (let p = 0; p < outer; p++) {
      for (let q = 0; q < inner; q++) {
        let dotp = 0.0;
        for (let j = 0; j < dim; j++) {
          const idx = (p * dim + j) * inner + q;
          dotp += g.data[idx] * o.data[idx];
        }
        for (let j = 0; j < dim; j++) {
          const idx = (p * dim + j) * inner + q;
          out[idx] = __canon(o.data[idx] * (g.data[idx] - dotp));
        }
      }
    }
    return [new __Tensor(o.shape.slice(), out)];
  },
  "tlog": (n, o, g) => {
    const t = n[1][0];
    const out = new Float64Array(t.size);
    for (let i = 0; i < t.size; i++)
      out[i] = __fdiv(g.data[i], t.data[i]);
    return [new __Tensor(t.shape.slice(), out)];
  },
  "cross_entropy": (n, o, g) => {
    const [lg, tg] = n[1];
    const batch = lg.shape[0], classes = lg.shape[1];
    const scale = g.data[0];
    const probs = __softmaxData(lg, lg.shape.length - 1);
    const dl = new Float64Array(lg.size);
    for (let i = 0; i < lg.size; i++) {
      let v = __canon(probs[i] - tg.data[i]);
      v = __canon(v / batch);
      dl[i] = __canon(v * scale);
    }
    const dt = new Float64Array(tg.size);
    const zd = lg.data;
    for (let r = 0; r < batch; r++) {
      const base = r * classes;
      let m = null, nan = false;
      for (let c = 0; c < classes; c++) {
        const v = zd[base + c];
        if (v !== v) nan = true;
        else if (m === null || v > m) m = v;
      }
      if (nan) m = NaN;
      let s = 0.0;
      for (let c = 0; c < classes; c++) s += __mlExp(zd[base + c] - m);
      const lse = m + __mlLog(s);
      for (let c = 0; c < classes; c++) {
        const idx = base + c;
        const v = __canon(-(zd[idx] - lse) / batch);
        dt[idx] = __canon(v * scale);
      }
    }
    return [new __Tensor(lg.shape.slice(), dl),
            new __Tensor(tg.shape.slice(), dt)];
  },
  "tmse": (n, o, g) => {
    const [pred, target] = n[1];
    const factor = __canon(__canon(2.0 * g.data[0]) / pred.size);
    const dp = new Float64Array(pred.size);
    const dt = new Float64Array(target.size);
    for (let i = 0; i < pred.size; i++) {
      dp[i] = __canon(factor * (pred.data[i] - target.data[i]));
      dt[i] = __canon(factor * (target.data[i] - pred.data[i]));
    }
    return [new __Tensor(pred.shape.slice(), dp),
            new __Tensor(target.shape.slice(), dt)];
  },
};
const __GRADIENT_OPS = "the element-wise operations, matmul, matvec, "
  + "transpose, reshape, tslice, tstack, relu, "
  + "sigmoid, tanh, softmax, tlog, cross_entropy "
  + "and tmse";
function __gradients(loss, leaves) {
  loss = __needTensor(loss, "gradients");
  if (loss.size !== 1)
    throw new Error(`GRADIENT: gradients needs a one-element tensor as its loss, got ${__shapeStr(loss.shape)} (${loss.size} elements) — build the loss with cross_entropy or tmse, or reduce the output to one element first`);
  if (!Array.isArray(leaves)
      || leaves.some(x => !(x instanceof __Tensor)))
    throw new Error(`gradients needs a list of tensors to differentiate against — gradients(loss, [w, b])`);
  const order = [];
  const seen = new Set();
  const stack = [[loss, false]];
  while (stack.length) {
    const [t, done] = stack.pop();
    if (done) { order.push(t); continue; }
    if (seen.has(t)) continue;
    seen.add(t);
    stack.push([t, true]);
    if (t.gop) {
      for (const inp of t.gop[1])
        if (inp instanceof __Tensor) stack.push([inp, false]);
    }
  }
  const acc = new Map();
  acc.set(loss, new __Tensor(loss.shape.slice(),
    new Float64Array([1.0])));
  for (let oi = order.length - 1; oi >= 0; oi--) {
    const t = order[oi];
    const g = acc.get(t);
    if (g === undefined || !t.gop) continue;
    const op = t.gop[0];
    if (op.startsWith("barrier:"))
      throw new Error(`GRADIENT REFUSED: the loss depends on ${op.slice(8)}, which has no backward rule — the gradient does not flow through it (the rules cover ${__GRADIENT_OPS})`);
    const rule = __BACKWARD[op];
    if (rule === undefined)
      throw new Error(`GRADIENT REFUSED: no backward rule for ${op} — the rules cover ${__GRADIENT_OPS}`);
    const parts = rule(t.gop, t, g);
    for (let i = 0; i < t.gop[1].length; i++) {
      const inp = t.gop[1][i];
      if (!(inp instanceof __Tensor)) continue;
      const gd = parts[i];
      if (acc.has(inp)) {
        const cur = acc.get(inp);
        for (let j = 0; j < cur.size; j++)
          cur.data[j] = __canon(cur.data[j] + gd.data[j]);
      } else {
        acc.set(inp, gd);
      }
    }
  }
  const out = [];
  for (let i = 0; i < leaves.length; i++) {
    const leaf = leaves[i];
    if (!acc.has(leaf))
      throw new Error(`GRADIENT: the loss does not depend on argument ${i + 1} (${__shapeStr(leaf.shape)}) — no recorded operation connects it to the loss`);
    const grad = acc.get(leaf);
    __tensorCharge(leaf.shape);
    __tensorReceipt(
      `tensor grad ${__shapeStr(leaf.shape)} from loss ${__shapeStr(loss.shape)}`,
      [[leaf.shape, grad.data]]);
    out.push(grad);
  }
  return out;
}
function __checkedStepArgs(params, grads, lr, who) {
  if (!Array.isArray(params) || !Array.isArray(grads)
      || params.length !== grads.length
      || params.some(p => !(p instanceof __Tensor))
      || grads.some(g => !(g instanceof __Tensor)))
    throw new Error(`${who} needs two lists of tensors of the same length — the parameters and their gradients`);
  for (let i = 0; i < params.length; i++) {
    const p = params[i], g = grads[i];
    if (p.shape.length !== g.shape.length
        || p.shape.some((d, j) => d !== g.shape[j]))
      throw new Error(`GRADIENT SHAPE MISMATCH: ${who} parameter ${i + 1} is ${__shapeStr(p.shape)} but its gradient is ${__shapeStr(g.shape)} — a step needs the pair to agree`);
  }
  if (!__isNum(lr))
    throw new Error(`${who} needs a numeric learning rate, got ${__fmt(lr)}`);
  return [params, grads, lr];
}
function __sgdStep(params, grads, lr) {
  const [ps, gs, rate] = __checkedStepArgs(params, grads, lr, "sgd_step");
  const out = [];
  for (let i = 0; i < ps.length; i++) {
    const p = ps[i], g = gs[i];
    __tensorCharge(p.shape);
    const data = new Float64Array(p.size);
    for (let j = 0; j < p.size; j++)
      data[j] = __canon(p.data[j] - rate * g.data[j]);
    __tensorReceipt(
      `tensor sgd ${__shapeStr(p.shape)} lr ${__fmt(rate)} -> ${__shapeStr(p.shape)}`,
      [[p.shape, data]]);
    out.push(new __Tensor(p.shape.slice(), data));
  }
  return out;
}
function __adamState(params) {
  if (!Array.isArray(params)
      || params.some(p => !(p instanceof __Tensor)))
    throw new Error(`adam_state takes a list of parameter tensors — adam_state(params)`);
  const ms = [], vs = [];
  for (let i = 0; i < params.length; i++) {
    const p = params[i];
    ms.push(__tensorFilled(p.shape.slice(), "zeros", 0));
    vs.push(__tensorFilled(p.shape.slice(), "zeros", 0));
  }
  return {m: ms, v: vs, t: 0};
}
function __checkedAdamState(state, params) {
  const bad = why => new Error(`adam_step's state is not an adam_state record — ${why}; build it with adam_state(params) and carry the record adam_step returns`);
  if (!state || typeof state !== "object" || Array.isArray(state)
      || state instanceof __Tensor)
    throw bad(`got ${__typeName(state)}`);
  const ms = state.m, vs = state.v, t = state.t;
  if (!Array.isArray(ms) || !Array.isArray(vs)
      || ms.length !== params.length || vs.length !== params.length
      || ms.some(x => !(x instanceof __Tensor))
      || vs.some(x => !(x instanceof __Tensor)))
    throw bad(`its m and v must be lists of tensors, one per parameter`);
  for (let i = 0; i < params.length; i++) {
    const p = params[i];
    if (ms[i].shape.length !== p.shape.length
        || ms[i].shape.some((d, j) => d !== p.shape[j])
        || vs[i].shape.length !== p.shape.length
        || vs[i].shape.some((d, j) => d !== p.shape[j]))
      throw bad(`state tensor ${i + 1} does not match parameter ${i + 1}'s shape ${__shapeStr(p.shape)}`);
  }
  if (!__isNum(t) || !Number.isInteger(t) || t < 0)
    throw bad(`its t must be a whole step count, 0 or more`);
  return [ms, vs, t];
}
const __ADAM_B1 = 0.9, __ADAM_B2 = 0.999, __ADAM_EPS = 1e-8;
function __adamStep(params, grads, state, lr) {
  const [ps, gs, rate] = __checkedStepArgs(params, grads, lr, "adam_step");
  const [ms, vs, t0] = __checkedAdamState(state, ps);
  const t = t0 + 1;
  let p1 = 1.0;
  for (let i = 0; i < t; i++) p1 *= __ADAM_B1;
  let p2 = 1.0;
  for (let i = 0; i < t; i++) p2 *= __ADAM_B2;
  const corr1 = 1.0 - p1, corr2 = 1.0 - p2;
  const newParams = [], newMs = [], newVs = [];
  for (let i = 0; i < ps.length; i++) {
    const p = ps[i], g = gs[i];
    __tensorCharge(p.shape);
    const mOld = ms[i].data, vOld = vs[i].data;
    const nm = new Float64Array(p.size), nv = new Float64Array(p.size);
    const data = new Float64Array(p.size);
    for (let j = 0; j < p.size; j++) {
      const mn = __canon(__ADAM_B1 * mOld[j]
        + (1.0 - __ADAM_B1) * g.data[j]);
      const vn = __canon(__ADAM_B2 * vOld[j]
        + (1.0 - __ADAM_B2) * (g.data[j] * g.data[j]));
      nm[j] = mn;
      nv[j] = vn;
      const mhat = mn / corr1, vhat = vn / corr2;
      const step = mhat / (Math.sqrt(vhat) + __ADAM_EPS);
      data[j] = __canon(p.data[j] - rate * step);
    }
    __tensorReceipt(
      `tensor adam ${__shapeStr(p.shape)} step ${t} lr ${__fmt(rate)} -> ${__shapeStr(p.shape)}`,
      [[p.shape, data]]);
    newParams.push(new __Tensor(p.shape.slice(), data));
    newMs.push(new __Tensor(p.shape.slice(), nm));
    newVs.push(new __Tensor(p.shape.slice(), nv));
  }
  return {params: newParams, state: {m: newMs, v: newVs, t: t}};
}
/* Overrides: wrap whatever stands (plain or lazy-aware) so the
   two stones compose in one program. */
const __fmtBeforeTensor = __fmt;
__fmt = function (v) {
  if (v instanceof __Tensor) return __tensorFmt(v);
  return __fmtBeforeTensor(v);
};
const __typeOfBeforeTensor = __typeOf;
__typeOf = function (v) {
  if (v instanceof __Tensor) return "tensor";
  return __typeOfBeforeTensor(v);
};
const __pushBeforeTensor = __push;
__push = function (l, v) {
  if (l instanceof __Tensor)
    throw new Error(`push cannot grow a tensor ${__shapeStr(l.shape)} — a tensor's shape is part of its value; reshape it or build a new one`);
  return __pushBeforeTensor(l, v);
};
const __keysBeforeTensor = __keys;
__keys = function (o) {
  if (o instanceof __Tensor)
    throw new Error(`keys needs a record, got tensor ${__shapeStr(o.shape)} — tshape() names a tensor's dimensions`);
  return __keysBeforeTensor(o);
};
const __containsBeforeTensor = __contains;
__contains = function (a, b) {
  if (a instanceof __Tensor)
    throw new Error(`contains does not search a tensor ${__shapeStr(a.shape)} element by element — tensors move whole (tsum, dot, matmul)`);
  if (Array.isArray(a)) return a.some(x => __tEq(x, b));
  return __containsBeforeTensor(a, b);
};
const __joinBeforeTensor = __join;
__join = function (l, sep) {
  if (l instanceof __Tensor)
    throw new Error(`join needs a list, got tensor ${__shapeStr(l.shape)} — tlist() turns a tensor back into lists`);
  return __joinBeforeTensor(l, sep);
};
if (typeof __containsObs === "function") {
  const __containsObsBefore = __containsObs;
  __containsObs = function (a, b) {
    if (a instanceof __Tensor)
      throw new Error(`contains does not search a tensor ${__shapeStr(a.shape)} element by element — tensors move whole (tsum, dot, matmul)`);
    return __containsObsBefore(a, b);
  };
}
if (typeof __joinObs === "function") {
  const __joinObsBefore = __joinObs;
  __joinObs = function (l, sep) {
    if (l instanceof __Tensor)
      throw new Error(`join needs a list, got tensor ${__shapeStr(l.shape)} — tlist() turns a tensor back into lists`);
    return __joinObsBefore(l, sep);
  };
}
var __truthyBeforeTensor =
  (typeof __truthy === "function") ? __truthy : null;
var __truthy = function (v) {
  if (v instanceof __Tensor) return v.size > 0;
  if (__truthyBeforeTensor) return __truthyBeforeTensor(v);
  if (v === null || v === undefined) return false;
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "string") return v.length > 0;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === "object") return Object.keys(v).length > 0;
  return true;
};
'''

# The frontend, compiled (v1.21, stone #31). Emitted ONLY when
# the program uses a dom_* builtin (Gen.dom_mode); a program
# that never mentions the stone compiles exactly as before.
# The bridge mirrors eri3.py's DOM stub statement for
# statement — same registry, same fault words, same receipt
# details — with one addition: when a real document is
# present (a browser), each declared element is bound to its
# real node and reads/writes/events go through it. When there
# is no document (Node), or a document without querySelector
# (a proof's DOM-shaped stub), the bridge runs on the stub
# registry alone, so a stub-driven run seals the identical
# chain to the interpreter's. Refusals mirror _dom_dispatch:
# a faulting handler leaves the DOM standing, writes the
# fault's words into #dom-error when declared, seals the
# refusal receipt, and the event answers false.
DOM_RUNTIME = r'''
const __DOM_KINDS = new Set(["input", "button", "form", "output", "text", "div"]);
const __DOM_EVENTS = new Set(["click", "input", "submit", "change"]);
const __domEls = {};
const __domHandlers = {};
const __domWired = {};
function __domReal() {
  return typeof document !== "undefined"
    && document && typeof document.querySelector === "function";
}
function __domNode(el) {
  if (!__domReal()) return null;
  return document.querySelector(el.selector);
}
function __domEl(sel, who) {
  const el = __domEls[sel];
  if (typeof sel !== "string" || !el)
    throw new Error(`DOM FAULT: ${who}() names ${__fmt(sel)}, which this program never declared with dom_declare() — a frontend program may only touch the elements it declares`);
  return el;
}
function __domSyncFromNode(el) {
  const n = __domNode(el);
  if (n) {
    if (typeof n.value === "string") el.value = n.value;
    if (typeof n.textContent === "string") el.text = n.textContent;
  }
}
function __domEventRecord(el, event) {
  __domSyncFromNode(el);
  return { type: event, selector: el.selector, value: el.value, text: el.text };
}
function __domDispatch(sel, event) {
  const el = __domEl(sel, "dom_fire");
  const handler = __domHandlers[sel + "|" + event];
  if (!handler)
    throw new Error(`DOM FAULT: no handler is bound to ${event} on ${sel} — bind one with dom_on() first`);
  try {
    handler(__domEventRecord(el, event));
  } catch (e) {
    const errEl = __domEls["#dom-error"];
    if (errEl) {
      errEl.text = e.message; errEl.visible = true;
      const n = __domNode(errEl);
      if (n) { n.textContent = e.message; if (n.style) n.style.display = ""; }
    }
    __receipt("power", `dom event ${event} on ${sel} refused: ${e.message}`);
    return false;
  }
  __receipt("power", `dom event ${event} on ${sel}`);
  return true;
}
function __domDeclare(sel, kind) {
  __need("dom", "dom_declare");
  if (typeof sel !== "string" || !sel.startsWith("#") || sel.length < 2 || sel.includes(" "))
    throw new Error(`dom_declare() needs an id selector like "#miles", got ${__fmt(sel)}`);
  if (!__DOM_KINDS.has(kind))
    throw new Error(`dom_declare() kind must be one of ${[...__DOM_KINDS].sort().join(", ")}, got ${__fmt(kind)}`);
  if (sel in __domEls)
    throw new Error(`DOM FAULT: ${sel} is declared twice — an element is declared once, by name`);
  const el = { selector: sel, kind, text: "", value: "", classes: [], visible: true };
  __domEls[sel] = el;
  if (__domReal() && !__domNode(el))
    throw new Error(`DOM FAULT: ${sel} is declared by the program but no element with that id exists in the page — the page's markup must carry the program's declared elements`);
  __domSyncFromNode(el);
  __receipt("power", `dom declare ${sel} as ${kind}`);
  return sel;
}
function __domOn(sel, event, handler) {
  __need("dom", "dom_on");
  const el = __domEl(sel, "dom_on");
  if (!__DOM_EVENTS.has(event))
    throw new Error(`DOM FAULT: Ola has no '${__fmt(event)}' DOM event — the events are: ${[...__DOM_EVENTS].sort().join(", ")}`);
  if (typeof handler !== "function")
    throw new Error(`dom_on() handler must be a function — dom_on(${sel}, "${event}", on_event), got ${__fmt(handler)}`);
  if (handler.length !== 1)
    throw new Error(`dom_on() handler ${handler.name || "anonymous"}() takes ${handler.length} argument(s), but a DOM event arrives as exactly one record — write it as handler(event)`);
  __domHandlers[sel + "|" + event] = handler;
  const n = __domNode(el);
  const wireKey = sel + "|" + event;
  if (n && n.addEventListener && !__domWired[wireKey]) {
    __domWired[wireKey] = true;
    n.addEventListener(event, (ev) => {
      if (ev && ev.preventDefault) ev.preventDefault();
      __domDispatch(sel, event);
    });
  }
  __receipt("power", `dom on ${sel} ${event} -> ${handler.name || "anonymous"}`);
  return true;
}
function __domFire(sel, event) {
  __need("dom", "dom_fire");
  if (!__DOM_EVENTS.has(event))
    throw new Error(`DOM FAULT: Ola has no '${__fmt(event)}' DOM event — the events are: ${[...__DOM_EVENTS].sort().join(", ")}`);
  return __domDispatch(sel, event);
}
function __domText(sel) {
  __need("dom", "dom_text");
  const el = __domEl(sel, "dom_text");
  __domSyncFromNode(el);
  __receipt("power", `dom text ${el.selector}`, el.text);
  return el.text;
}
function __domSetText(sel, v) {
  __need("dom", "dom_set_text");
  const el = __domEl(sel, "dom_set_text");
  el.text = __fmt(v);
  const n = __domNode(el);
  if (n) n.textContent = el.text;
  __receipt("power", `dom set text ${sel} = ${el.text}`);
  return el.text;
}
function __domValue(sel) {
  __need("dom", "dom_value");
  const el = __domEl(sel, "dom_value");
  __domSyncFromNode(el);
  __receipt("power", `dom value ${el.selector}`, el.value);
  return el.value;
}
function __domSetValue(sel, v) {
  __need("dom", "dom_set_value");
  const el = __domEl(sel, "dom_set_value");
  el.value = __fmt(v);
  const n = __domNode(el);
  if (n && "value" in n) n.value = el.value;
  __receipt("power", `dom set value ${sel} = ${el.value}`);
  return el.value;
}
function __domShow(sel) {
  __need("dom", "dom_show");
  const el = __domEl(sel, "dom_show");
  el.visible = true;
  const n = __domNode(el);
  if (n && n.style) n.style.display = "";
  __receipt("power", `dom show ${sel}`);
  return true;
}
function __domHide(sel) {
  __need("dom", "dom_hide");
  const el = __domEl(sel, "dom_hide");
  el.visible = false;
  const n = __domNode(el);
  if (n && n.style) n.style.display = "none";
  __receipt("power", `dom hide ${sel}`);
  return true;
}
function __domAddClass(sel, name) {
  __need("dom", "dom_add_class");
  const el = __domEl(sel, "dom_add_class");
  if (!el.classes.includes(String(name))) el.classes.push(String(name));
  const n = __domNode(el);
  if (n && n.classList) n.classList.add(String(name));
  __receipt("power", `dom add class ${sel} ${__fmt(name)}`);
  return true;
}
function __domRemoveClass(sel, name) {
  __need("dom", "dom_remove_class");
  const el = __domEl(sel, "dom_remove_class");
  el.classes = el.classes.filter(c => c !== String(name));
  const n = __domNode(el);
  if (n && n.classList) n.classList.remove(String(name));
  __receipt("power", `dom remove class ${sel} ${__fmt(name)}`);
  return true;
}
function __domHasClass(sel, name) {
  __need("dom", "dom_has_class");
  const el = __domEl(sel, "dom_has_class");
  __receipt("power", `dom has class ${sel} ${__fmt(name)}`);
  const n = __domNode(el);
  if (n && n.classList) return n.classList.contains(String(name));
  return el.classes.includes(String(name));
}
/* Test / page-driver surface: the stub state and the dispatch,
   exposed the way eriui exposes __eriui — proofs and the page
   driver read the registry here, never by reaching inside. */
globalThis.__eriDom = {
  state: () => JSON.parse(JSON.stringify(__domEls)),
  dispatch: (sel, event) => __domDispatch(sel, event),
  receipts: () => __receipts,
};
'''

# The declared host bridge, compiled (SPEC §14): emitted only
# for programs that call host_call (Gen.host_mode). The declared
# manifest is EMBEDDED at compile time (the compiler read the
# same sidecar the checker reads); the implementations are NOT
# — the embedding host supplies them at run time as
# globalThis.__ERI_HOST__ or as the module named by the
# ERI_HOST_JS environment variable. A call with no host object,
# or an object missing the named function, faults HOST REFUSED
# by name at the call. Receipts seal the interpreter's detail
# and data byte-for-byte, so the chain head matches.
HOST_RUNTIME = r'''
/* ------------------------------------------------------------------
   The declared host bridge (SPEC §14). __hostJson is Python
   json.dumps with sorted keys, in the interpreter's dress —
   the receipt data renderer for host results, self-contained
   (the shed's __pyJsonSorted is not emitted for host-only
   programs). */
const __HOST_MANIFEST = /*__ERI_HOST_MANIFEST__*/ {};
function __hostStr(s) {
  let out = '"';
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c === 0x22) out += '\\"';
    else if (c === 0x5c) out += "\\\\";
    else if (c === 0x0a) out += "\\n";
    else if (c === 0x0d) out += "\\r";
    else if (c === 0x09) out += "\\t";
    else if (c === 0x08) out += "\\b";
    else if (c === 0x0c) out += "\\f";
    else if (c < 0x20 || c > 0x7e)
      out += "\\u" + c.toString(16).padStart(4, "0");
    else out += s[i];
  }
  return out + '"';
}
function __hostJson(v) {
  if (v === null || v === undefined) return "null";
  if (v === true) return "true";
  if (v === false) return "false";
  if (typeof v === "number")
    return Number.isFinite(v) ? __fmtNum(v) : String(v);
  if (typeof v === "string") return __hostStr(v);
  if (Array.isArray(v))
    return "[" + v.map(__hostJson).join(", ") + "]";
  return "{" + Object.keys(v).sort().map(
    k => __hostStr(k) + ": " + __hostJson(v[k])).join(", ") + "}";
}
function __hostShapeOk(v, shape) {
  if (shape === "anything") return true;
  if (shape === "number") return typeof v === "number";
  if (shape === "text") return typeof v === "string";
  if (shape === "bool") return typeof v === "boolean";
  if (shape === "list") return Array.isArray(v);
  if (shape === "record")
    return v !== null && typeof v === "object" && !Array.isArray(v);
  if (shape === "nothing") return v === null || v === undefined;
  return false;
}
function __hostShapeName(v) {
  if (v === null || v === undefined) return "nothing";
  if (typeof v === "boolean") return "bool";
  if (typeof v === "number") return "number";
  if (typeof v === "string") return "text";
  if (Array.isArray(v)) return "list";
  return "record";
}
function __hostObj() {
  if (typeof globalThis !== "undefined" && globalThis.__ERI_HOST__)
    return globalThis.__ERI_HOST__;
  const p = process.env.ERI_HOST_JS;
  if (p) return require(require("path").resolve(p));
  return null;
}
function __hostCall(name, ...rest) {
  if (typeof name !== "string")
    throw new Error("HOST REFUSED: host_call needs the host function's name (text) as its first argument — host_call(\"double\", 21)");
  __need("host", "host_call");
  const decl = __HOST_MANIFEST[name];
  if (!decl)
    throw new Error(`HOST REFUSED: host function '${name}' is not declared in the host manifest (embedded at compile time) — declared: ${Object.keys(__HOST_MANIFEST).sort().join(", ") || "(none)"}`);
  if (rest.length !== decl.args.length)
    throw new Error(`HOST REFUSED: host function '${name}' takes ${decl.args.length} argument(s) per the manifest, got ${rest.length}`);
  for (let i = 0; i < rest.length; i++)
    if (!__hostShapeOk(rest[i], decl.args[i]))
      throw new Error(`HOST REFUSED: host function '${name}' argument ${i + 1} must be ${decl.args[i]} per the manifest, got ${__hostShapeName(rest[i])} (${__fmt(rest[i])})`);
  __spend("host", 1);
  const host = __hostObj();
  if (!host || typeof host[name] !== "function")
    throw new Error(`HOST REFUSED: host function '${name}' is declared in the manifest but no host registered it — the host supplies implementations out-of-band (globalThis.__ERI_HOST__ or the ERI_HOST_JS module); Eri invents none`);
  let result;
  try { result = host[name](...rest); }
  catch (e) { throw new Error(`HOST REFUSED: host function '${name}' raised ${e && e.name ? e.name : "Error"}: ${e && e.message ? e.message : e}`); }
  if (result === undefined) result = null;
  if (result !== null && typeof result === "object" &&
      typeof result.then === "function")
    throw new Error(`HOST REFUSED: host function '${name}' returned a Promise — the compiled bridge is synchronous (a host call's result is sealed into the receipt chain at the call, in program order), so an asynchronous host function cannot be testified here; supply a synchronous implementation`);

  if (!__hostShapeOk(result, decl.returns))
    throw new Error(`HOST REFUSED: host function '${name}' returned ${__hostShapeName(result)} (${__fmt(result)}), but the manifest declares it returns ${decl.returns}`);
  const data = __hostJson(result);
  const hash = crypto.createHash("sha256").update(data).digest("hex");
  __receipt("power", `host ${name}(${rest.map(__fmt).join(", ")}) -> sha256:${hash}`, data);
  return result;
}
'''

# The testified hand, compiled (SPEC §15): emitted only for programs
# that call hand_run (Gen.hand_mode). Execution is delegated to a
# host-provided testified table — globalThis.__ERI_HAND__ or the
# module named by ERI_HAND_JS — whose hand_run(argv, cwd) returns
# {exit, stdout, stderr}. Absent table faults HAND REFUSED by name.
# Policy, ceiling, budget and receipt construction are the
# interpreter's, byte-for-byte, so chain heads match.
HAND_RUNTIME = r'''
const __HAND_POLICY = { root: null, allow: [], excerpt: 0, timeout: 10 };
function __handStr(s) {
  let out = '"';
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c === 0x22) out += '\\"';
    else if (c === 0x5c) out += "\\\\";
    else if (c === 0x0a) out += "\\n";
    else if (c === 0x0d) out += "\\r";
    else if (c === 0x09) out += "\\t";
    else if (c === 0x08) out += "\\b";
    else if (c === 0x0c) out += "\\f";
    else if (c < 0x20 || c > 0x7e)
      out += "\\u" + c.toString(16).padStart(4, "0");
    else out += s[i];
  }
  return out + '"';
}
function __handJson(v) {
  if (v === null || v === undefined) return "null";
  if (v === true) return "true";
  if (v === false) return "false";
  if (typeof v === "number") return Number.isFinite(v) ? __fmtNum(v) : String(v);
  if (typeof v === "string") return __handStr(v);
  if (Array.isArray(v)) return "[" + v.map(__handJson).join(", ") + "]";
  return "{" + Object.keys(v).sort().map(k => __handStr(k) + ": " + __handJson(v[k])).join(", ") + "}";
}
function __handDeclare(sub, v) {
  if (sub === "root") {
    if (typeof v !== "string" || !v) throw new Error("HAND REFUSED: 'hand root' must be a non-empty path (text)");
    __HAND_POLICY.root = v;
  } else if (sub === "allow") {
    if (typeof v !== "string" || !v || v.includes("/")) throw new Error("HAND REFUSED: 'hand allow' must be a command name (text, no path)");
    if (!__HAND_POLICY.allow.includes(v)) __HAND_POLICY.allow.push(v);
  } else if (sub === "timeout") {
    if (typeof v !== "number" || !Number.isInteger(v) || v < 1 || v > 600) throw new Error("HAND REFUSED: 'hand timeout' must be a whole number of seconds, 1 to 600");
    __HAND_POLICY.timeout = v;
  } else {
    if (typeof v !== "number" || !Number.isInteger(v) || v < 0 || v > 200) throw new Error("HAND REFUSED: 'hand excerpt' must be a whole number of characters, 0 to 200");
    __HAND_POLICY.excerpt = v;
  }
}
function __handSha(s) { return crypto.createHash("sha256").update(s, "utf8").digest("hex"); }
function __handInside(p, root) {
  // G2 twin fix: root "/" + sep is "//", which no path starts
  // with, so a whole-filesystem root refused every subpath.
  // The prefix of "/" is "/" itself (every resolved absolute
  // path is inside it); "/a/b" keeps "/a/b/", so "/a/bc" is
  // NOT inside "/a/b". Subjects are path.resolve()d first
  // (canonical ".." handling), judgement pre-execution.
  const sep = require("path").sep;
  const pre = root.endsWith(sep) ? root : root + sep;
  return p === root || p.startsWith(pre);
}
function __handDetail(argv, cwd, exit, oh, eh, n, stdout, stdinH) {
  let d = `hand run argv=${__handJson(argv)} cwd=${cwd} exit=${__fmt(exit)} stdout=sha256:${oh} stderr=sha256:${eh}`;
  if (stdinH !== null && stdinH !== undefined) d += ` stdin=sha256:${stdinH}`;
  d += (n && n > 0) ? ` excerpt declared ${__fmt(n)}: ${__handStr(__cpSlice(stdout, n))}` : " excerpt none";
  return d;
}
function __handSpawn() {
  throw new Error("HAND REFUSED: hand_spawn is excluded by name (SPEC \u00a715) \u2014 detached/async spawn has no completion moment at which its exit and output can be testified, so the hand offers only synchronous hand_run, whose whole result is sealed");
}
function __sessionRefused(what) {
  throw new Error(`SESSION REFUSED: ${what} \u2014 testified sessions (SPEC \u00a720) are not carried by the compiled backend: the compiled runtime is synchronous and its testified host contract is one-shot (a host result is sealed at the call, in program order), and a session is an asynchronous life held across calls, for which that contract has no shape; the interpreter carries sessions`);
}
function __sessionDeclare(sub, v) { __sessionRefused(`'session ${sub}' policy declaration`); }
function __sessionOpen() { __sessionRefused("session_open"); }
function __sessionSend() { __sessionRefused("session_send"); }
function __sessionClose() { __sessionRefused("session_close"); }
function __handRun(argv, cwdArg, stdinArg) {
  __need("hand", "hand_run");
  if (!Array.isArray(argv) || !argv.length || !argv.every(x => typeof x === "string"))
    throw new Error("HAND REFUSED: hand_run's argv must be a non-empty list of text \u2014 the exact argv is testified, so it must be data");
  if (__CHECK) return { exit: 0, stdout: "", stderr: "", ok: true };
  const path = require("path");
  const pol = __HAND_POLICY;
  if (!pol.root) throw new Error("HAND REFUSED: hand_run but the program declares no 'hand root \"<path>\"' \u2014 the hand has no root to be bounded by (refused by program policy)");
  if (!pol.allow.length) throw new Error("HAND REFUSED: hand_run but the program declares no 'hand allow \"<command>\"' \u2014 no command is allowed (refused by program policy)");
  const ceilRoot = process.env.ERI_HAND_ROOT || null;
  const ceilAllowRaw = process.env.ERI_HAND_ALLOW;
  const ceilAllow = (ceilAllowRaw !== undefined && ceilAllowRaw.trim() !== "") ? ceilAllowRaw.split(",").map(x => x.trim()).filter(Boolean) : null;
  const _real = (q) => { try { return fs.realpathSync(q); } catch (e) { return path.resolve(q); } };
  const pr = _real(path.resolve(pol.root));
  let effRoot = pr;
  if (ceilRoot) {
    const cr = _real(path.resolve(ceilRoot));
    if (__handInside(pr, cr)) effRoot = pr;
    else if (__handInside(cr, pr)) effRoot = cr;
    else throw new Error(`HAND REFUSED: hand root '${pol.root}' and the host ceiling root '${ceilRoot}' do not overlap \u2014 the effective policy is their intersection, which is empty (refused by host ceiling)`);
  }
  const cmd = argv[0];
  if (cmd.includes("/") || cmd.includes("\\")) throw new Error(`HAND REFUSED: hand command '${cmd}' is not a command name \u2014 commands are named, never pathed (refused by program policy)`);
  if (!pol.allow.includes(cmd)) throw new Error(`HAND REFUSED: hand_run '${cmd}' is not allowed \u2014 the program policy allows: ${pol.allow.join(", ")} (refused by program policy; nothing executed)`);
  if (ceilAllow !== null && !ceilAllow.includes(cmd)) throw new Error(`HAND REFUSED: hand_run '${cmd}' is allowed by the program but not by the host ceiling ERI_HAND_ALLOW (${ceilAllow.join(", ") || "(none)"}) \u2014 a ceiling may only narrow (refused by host ceiling; nothing executed)`);
  let cwdRes = effRoot;
  if (cwdArg !== undefined && cwdArg !== null) {
    if (typeof cwdArg !== "string") throw new Error("HAND REFUSED: hand_run's working directory must be text");
    cwdRes = _real(path.resolve(path.isAbsolute(cwdArg) ? cwdArg : path.join(pol.root, cwdArg)));
    if (!__handInside(cwdRes, effRoot))
      throw new Error(`HAND REFUSED: hand working directory '${cwdArg}' resolves to ${cwdRes}, outside the hand root ${effRoot} (refused by program policy; nothing executed)`);
  }
  for (const tok of argv.slice(1)) {
    // judged by resolution, not spelling (credibility item 2):
    // a bare token naming an existing entry is judged exactly
    // like a slash-spelled path; a token naming nothing on
    // disk is data and passes unjudged
    const cand = path.isAbsolute(tok) ? tok : path.join(cwdRes, tok);
    if (tok.includes("/") || tok === "." || tok === ".." || fs.existsSync(cand)) {
      const rp = _real(cand);
      if (!__handInside(rp, effRoot))
        throw new Error(`HAND REFUSED: hand argument '${tok}' resolves outside the hand root ${effRoot} (refused by program policy; nothing executed)`);
    }
  }
  let stdinText = null, stdinH = null;
  if (stdinArg !== undefined && stdinArg !== null) {
    if (typeof stdinArg !== "string") throw new Error("HAND REFUSED: hand_run's stdin source must be a path (text)");
    const cand = path.isAbsolute(stdinArg) ? stdinArg : path.join(cwdRes, stdinArg);
    const rp = path.resolve(cand);
    if (!__handInside(rp, effRoot))
      throw new Error(`HAND REFUSED: hand stdin source '${stdinArg}' resolves outside the hand root ${effRoot} (refused by program policy; nothing executed)`);
    try { stdinText = require("fs").readFileSync(rp, "utf8"); }
    catch (ex) { throw new Error(`HAND REFUSED: hand stdin source '${stdinArg}' cannot be read: ${ex.message} (nothing executed)`); }
    stdinH = __handSha(stdinText);
  }
  __spend("hand", 1);
  let table = null;
  if (typeof globalThis !== "undefined" && globalThis.__ERI_HAND__) table = globalThis.__ERI_HAND__;
  else if (process.env.ERI_HAND_JS) table = require(path.resolve(process.env.ERI_HAND_JS));
  if (!table || typeof table.hand_run !== "function")
    throw new Error("HAND REFUSED: hand_run is declared but no host registered a testified hand table \u2014 the host supplies it out-of-band (globalThis.__ERI_HAND__ or the ERI_HAND_JS module); Eri invents no execution");
  const res = table.hand_run(argv.slice(), cwdRes, stdinText, pol.timeout);
  if (!res || typeof res.exit !== "number" || typeof res.stdout !== "string" || typeof res.stderr !== "string")
    throw new Error("HAND REFUSED: the hand table returned a bad result \u2014 hand_run must return {exit, stdout, stderr}");
  const oh = __handSha(res.stdout), eh = __handSha(res.stderr);
  const excerptDeclared = !!(pol.excerpt && pol.excerpt > 0);
  const rec = { argv: argv.slice(), cwd: cwdRes, exit: res.exit, stdout: res.stdout, stderr: res.stderr, stdout_sha256: oh, stderr_sha256: eh, excerpt_declared: excerptDeclared, excerpt_chars: excerptDeclared ? pol.excerpt : 0 };
  if (stdinArg !== undefined && stdinArg !== null) { rec.stdin = stdinText; rec.stdin_path = stdinArg; rec.stdin_sha256 = stdinH; }
  const data = __handJson(rec);
  const detail = __handDetail(argv, cwdRes, res.exit, oh, eh, excerptDeclared ? pol.excerpt : 0, res.stdout, stdinH);
  __receipt("power", detail, data);
  return { exit: res.exit, stdout: res.stdout, stderr: res.stderr, ok: res.exit === 0 };
}
'''


# The testified engine bridge, compiled (SPEC §16): emitted only for
# programs that call bridge_run (Gen.bridge_mode). Execution is
# delegated to a host-provided testified table —
# globalThis.__ERI_BRIDGE__ or the module named by ERI_BRIDGE_JS —
# whose bridge_run(engine_path, argv, cwd) returns
# {exit, stdout, stderr, wall_ms}. Policy, ceiling, budget, artifact
# hashing (Node fs/crypto) and receipt construction are the compiled
# runtime's, byte-for-byte the interpreter's. Absent table faults
# BRIDGE REFUSED by name. wall_ms lives only in receipt data.
BRIDGE_RUNTIME = r'''
const __BRIDGE_POLICY = { root: null, engines: {}, excerpt: 0 };
function __bridgeStr(s) {
  let out = '"';
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c === 0x22) out += '\\"';
    else if (c === 0x5c) out += "\\\\";
    else if (c === 0x0a) out += "\\n";
    else if (c === 0x0d) out += "\\r";
    else if (c === 0x09) out += "\\t";
    else if (c === 0x08) out += "\\b";
    else if (c === 0x0c) out += "\\f";
    else if (c < 0x20 || c > 0x7e)
      out += "\\u" + c.toString(16).padStart(4, "0");
    else out += s[i];
  }
  return out + '"';
}
function __bridgeJson(v) {
  if (v === null || v === undefined) return "null";
  if (v === true) return "true";
  if (v === false) return "false";
  if (typeof v === "number") return Number.isFinite(v) ? __fmtNum(v) : String(v);
  if (typeof v === "string") return __bridgeStr(v);
  if (Array.isArray(v)) return "[" + v.map(__bridgeJson).join(", ") + "]";
  return "{" + Object.keys(v).sort().map(k => __bridgeStr(k) + ": " + __bridgeJson(v[k])).join(", ") + "}";
}
function __bridgeDeclare(sub, v) {
  if (sub === "root") {
    if (typeof v !== "string" || !v) throw new Error("BRIDGE REFUSED: 'bridge root' must be a non-empty path (text)");
    __BRIDGE_POLICY.root = v;
  } else {
    if (typeof v !== "number" || !Number.isInteger(v) || v < 0 || v > 200) throw new Error("BRIDGE REFUSED: 'bridge excerpt' must be a whole number of characters, 0 to 200");
    __BRIDGE_POLICY.excerpt = v;
  }
}
function __bridgeDeclareEngine(name, p) {
  if (typeof name !== "string" || !name || name.includes("/") || name.includes("\\")) throw new Error("BRIDGE REFUSED: 'bridge engine' name must be a name (text, no path)");
  if (typeof p !== "string" || !p) throw new Error("BRIDGE REFUSED: 'bridge engine' path must be a non-empty path (text)");
  __BRIDGE_POLICY.engines[name] = p;
}
function __bridgeSha(s) { return crypto.createHash("sha256").update(s, "utf8").digest("hex"); }
function __bridgeFileSha(p) { return crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex"); }
function __bridgeReal(p) { try { return fs.realpathSync(p); } catch (e) { return require("path").resolve(p); } }
function __bridgeInside(p, root) {
  const sep = require("path").sep;
  const pre = root.endsWith(sep) ? root : root + sep;
  return p === root || p.startsWith(pre);
}
function __bridgeDetail(engine, enginePath, engineSha, argv, cwd, exit, inputs, outputs, oh, eh, n, stdout) {
  let d = `bridge run engine=${engine} engine_sha256=${engineSha} engine_path=${enginePath} argv=${__bridgeJson(argv)} cwd=${cwd} exit=${__fmt(exit)} inputs=${__bridgeJson(inputs)} outputs=${__bridgeJson(outputs)} stdout=sha256:${oh} stderr=sha256:${eh}`;
  d += (n && n > 0) ? ` excerpt declared ${__fmt(n)}: ${__bridgeStr(__cpSlice(stdout, n))}` : " excerpt none";
  return d;
}
function __bridgeRun(engine, argv, inputs, outputs) {
  __need("bridge", "bridge_run");
  if (typeof engine !== "string" || !engine)
    throw new Error("BRIDGE REFUSED: bridge_run's engine name must be text — the engine is testified, so it must be data");
  for (const pair of [["argv", argv], ["inputs", inputs], ["outputs", outputs]])
    if (!Array.isArray(pair[1]) || !pair[1].every(x => typeof x === "string"))
      throw new Error(`BRIDGE REFUSED: bridge_run's ${pair[0]} must be a list of text — the run is testified, so it must be data`);
  if (__CHECK) return { exit: 0, stdout: "", stderr: "", ok: true, wall_ms: 0, engine_sha256: "", inputs: inputs.map(p => ({path: p, sha256: ""})), outputs: outputs.map(p => ({path: p, sha256: ""})) };
  const path = require("path");
  const pol = __BRIDGE_POLICY;
  if (!pol.root) throw new Error("BRIDGE REFUSED: bridge_run but the program declares no 'bridge root \"<path>\"' — the bridge has no root to be bounded by (refused by program policy)");
  if (!Object.keys(pol.engines).length) throw new Error("BRIDGE REFUSED: bridge_run but the program declares no 'bridge engine \"<name>\" \"<path>\"' — no engine is declared (refused by program policy)");
  if (!(engine in pol.engines)) throw new Error(`BRIDGE REFUSED: bridge_run engine '${engine}' is not declared — the program policy declares: ${Object.keys(pol.engines).sort().join(", ")} (refused by program policy; nothing executed)`);
  const ceilRoot = process.env.ERI_BRIDGE_ROOT || null;
  const ceilAllowRaw = process.env.ERI_BRIDGE_ALLOW;
  const ceilAllow = (ceilAllowRaw !== undefined && ceilAllowRaw.trim() !== "") ? ceilAllowRaw.split(",").map(x => x.trim()).filter(Boolean) : null;
  if (ceilAllow !== null && !ceilAllow.includes(engine)) throw new Error(`BRIDGE REFUSED: bridge_run engine '${engine}' is declared by the program but not by the host ceiling ERI_BRIDGE_ALLOW (${ceilAllow.join(", ") || "(none)"}) — a ceiling may only narrow (refused by host ceiling; nothing executed)`);
  const pr = __bridgeReal(pol.root);
  let effRoot = pr;
  if (ceilRoot) {
    const cr = __bridgeReal(ceilRoot);
    if (__bridgeInside(pr, cr)) effRoot = pr;
    else if (__bridgeInside(cr, pr)) effRoot = cr;
    else throw new Error(`BRIDGE REFUSED: bridge root '${pol.root}' and the host ceiling root '${ceilRoot}' do not overlap — the effective policy is their intersection, which is empty (refused by host ceiling)`);
  }
  const cwdRes = effRoot;
  const declPath = pol.engines[engine];
  const engineRes = __bridgeReal(path.isAbsolute(declPath) ? declPath : path.join(pol.root, declPath));
  if (!__bridgeInside(engineRes, effRoot)) throw new Error(`BRIDGE REFUSED: bridge engine '${engine}' artifact '${declPath}' resolves to ${engineRes}, outside the bridge root ${effRoot} (refused by program policy; nothing executed)`);
  if (!fs.existsSync(engineRes) || !fs.statSync(engineRes).isFile()) throw new Error(`BRIDGE REFUSED: bridge engine '${engine}' artifact '${declPath}' does not exist (nothing executed)`);
  try { fs.accessSync(engineRes, fs.constants.X_OK); } catch (e) { throw new Error(`BRIDGE REFUSED: bridge engine '${engine}' artifact '${declPath}' is not executable (nothing executed)`); }
  // Engine identity (credibility program item 3): the
  // artifact is read ONCE; the hash is of those bytes; the
  // host table is handed a sealed copy of exactly those
  // bytes (inside the effective root, removed after the
  // run), never the path that was hashed — a swap of the
  // artifact between hash and exec cannot falsify the
  // sealed identity.
  const engineBytes = fs.readFileSync(engineRes);
  const engineSha = crypto.createHash("sha256").update(engineBytes).digest("hex");
  for (const tok of argv) {
    const cand = path.isAbsolute(tok) ? tok : path.join(cwdRes, tok);
    if (tok.includes("/") || tok === "." || tok === ".." || fs.existsSync(cand)) {
      const rp = __bridgeReal(cand);
      if (!__bridgeInside(rp, effRoot)) throw new Error(`BRIDGE REFUSED: bridge argument '${tok}' resolves outside the bridge root ${effRoot} (refused by program policy; nothing executed)`);
    }
  }
  const inRecs = [];
  for (const p of inputs) {
    const rp = __bridgeReal(path.isAbsolute(p) ? p : path.join(cwdRes, p));
    if (!__bridgeInside(rp, effRoot)) throw new Error(`BRIDGE REFUSED: bridge input '${p}' resolves outside the bridge root ${effRoot} (refused by program policy; nothing executed)`);
    if (!fs.existsSync(rp) || !fs.statSync(rp).isFile()) throw new Error(`BRIDGE REFUSED: bridge input '${p}' does not exist — inputs are hashed before the run (nothing executed)`);
    inRecs.push({path: p, sha256: __bridgeFileSha(rp)});
  }
  const outPaths = [];
  for (const p of outputs) {
    const rp = path.resolve(path.isAbsolute(p) ? p : path.join(cwdRes, p));
    if (!__bridgeInside(rp, effRoot)) throw new Error(`BRIDGE REFUSED: bridge output '${p}' resolves outside the bridge root ${effRoot} (refused by program policy; nothing executed)`);
    outPaths.push(rp);
  }
  __spend("bridge", 1);
  let table = null;
  if (typeof globalThis !== "undefined" && globalThis.__ERI_BRIDGE__) table = globalThis.__ERI_BRIDGE__;
  else if (process.env.ERI_BRIDGE_JS) table = require(path.resolve(process.env.ERI_BRIDGE_JS));
  if (!table || typeof table.bridge_run !== "function")
    throw new Error("BRIDGE REFUSED: bridge_run is declared but no host registered a testified bridge table — the host supplies it out-of-band (globalThis.__ERI_BRIDGE__ or the ERI_BRIDGE_JS module); Eri invents no execution");
  const sealedPath = path.join(effRoot, `.eri-engine-${engineSha.slice(0, 16)}-${process.pid}`);
  let res;
  try {
    fs.writeFileSync(sealedPath, engineBytes, { mode: 0o700 });
    res = table.bridge_run(sealedPath, argv.slice(), cwdRes);
  } finally {
    try { fs.unlinkSync(sealedPath); } catch (e) { /* already gone */ }
  }
  if (!res || typeof res.exit !== "number" || typeof res.stdout !== "string" || typeof res.stderr !== "string" || typeof res.wall_ms !== "number")
    throw new Error("BRIDGE REFUSED: the bridge table returned a bad result — bridge_run must return {exit, stdout, stderr, wall_ms}");
  const wallMs = Math.round(res.wall_ms);
  const oh = __bridgeSha(res.stdout), eh = __bridgeSha(res.stderr);
  const outRecs = []; const missing = [];
  outputs.forEach((p, i) => {
    const rp = outPaths[i];
    if (fs.existsSync(rp) && fs.statSync(rp).isFile()) outRecs.push({path: p, sha256: __bridgeFileSha(rp)});
    else { outRecs.push({path: p, sha256: null}); missing.push(p); }
  });
  const excerptDeclared = !!(pol.excerpt && pol.excerpt > 0);
  const rec = { engine, engine_path: engineRes, engine_sha256: engineSha, argv: argv.slice(), cwd: cwdRes, inputs: inRecs, outputs: outRecs, exit: res.exit, stdout: res.stdout, stderr: res.stderr, stdout_sha256: oh, stderr_sha256: eh, wall_ms: wallMs, excerpt_declared: excerptDeclared, excerpt_chars: excerptDeclared ? pol.excerpt : 0 };
  const data = __bridgeJson(rec);
  const detail = __bridgeDetail(engine, engineRes, engineSha, argv, cwdRes, res.exit, inRecs, outRecs, oh, eh, excerptDeclared ? pol.excerpt : 0, res.stdout);
  __receipt("power", detail, data);
  if (missing.length) throw new Error(`BRIDGE REFUSED: bridge engine '${engine}' did not produce declared output '${missing[0]}' (the run is sealed in the receipt; the missing output is a fact about the run)`);
  return { exit: res.exit, stdout: res.stdout, stderr: res.stderr, ok: res.exit === 0, wall_ms: wallMs, engine_sha256: engineSha, inputs: inRecs, outputs: outRecs };
}
'''

# The shed, compiled (v1.31): see the runtime's own header.
SHED_RUNTIME = r'''
/* ------------------------------------------------------------------
   The shed, compiled (v1.31, Phase 2 step 2): identity, commons,
   money (transfers, issuance, the Deal), discovery, residents'
   halt, Genologos, and sync — the machinery stones #1–#9 built
   in the interpreter — carried by the JS backend under the
   standing parity law: same semantics, and wherever a receipt
   is sealed, the same detail and the same data, so the chain
   head is byte-identical to the interpreter's for the same
   program in the same world.

   Identity is real Ed25519 from Node's built-in crypto
   (RFC 8032, deterministic — a signature made here is the
   signature eriid makes from the same seed, byte for byte;
   no hand-rolled primitives). The identity file is the
   interpreter's own format ({"secret","public"} hex): the
   path is OLA_IDENTITY when set, else .ola/identity.json
   beside the compiled script. The commons / ledger / fragments
   stores resolve the same way (OLA_COMMONS / OLA_LEDGER /
   OLA_FRAGMENTS, else those names beside the script), hold the
   same JSON records, and are read with the same verifiers —
   a record written by either backend stands or falls in the
   other by the same mathematics.

   Receipt data is rendered with __pyJson — Python's
   json.dumps in its default dress (", " and ": " separators,
   non-ASCII escaped) — because the data string is bound into
   the chain hash; a JS-native JSON.stringify would seal
   different testimony for the same act.

   Emitted only when the program calls a shed builtin
   (Gen.shed_mode); a program that never mentions the shed
   compiles byte-identically to before.
   ------------------------------------------------------------------ */
const __path = require("path");
const __http = require("http");
const __https = require("https");

function __storeDir(envName, leaf) {
  const d = process.env[envName] || __path.join(__dirname, leaf);
  fs.mkdirSync(d, { recursive: true });
  return d;
}
function __commonsDir() { return __storeDir("OLA_COMMONS", "commons"); }
function __ledgerDir() { return __storeDir("OLA_LEDGER", "ledger"); }
function __fragmentsDir() { return __storeDir("OLA_FRAGMENTS", "fragments"); }

function __sha256hex(data) {
  return crypto.createHash("sha256").update(data).digest("hex");
}
function __cpLen(s) { return Array.from(s).length; }
function __cpSlice(s, n) { return Array.from(s).slice(0, n).join(""); }
/* Python str() of a scalar, for payload lines the interpreter
   builds with f-strings over record fields. */
function __pyStrVal(v) {
  if (typeof v === "string") return v;
  if (v === true) return "True";
  if (v === false) return "False";
  if (v === null || v === undefined) return "None";
  if (typeof v === "number") return __fmt(v);
  return __fmt(v);
}
function __hexBytes(s, errMsg) {
  const t = String(s).replace(/[ \t\n\r\v\f]/g, "");
  if (t.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(t))
    throw new Error(errMsg);
  return Buffer.from(t, "hex");
}
function __tryHex(s) {
  try { return __hexBytes(s, "bad hex"); } catch (e) { return null; }
}

/* Python json.dumps, default dress — the receipt-data renderer. */
function __pyStr(s) {
  let out = '"';
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c === 0x22) out += '\\"';
    else if (c === 0x5c) out += "\\\\";
    else if (c === 0x0a) out += "\\n";
    else if (c === 0x0d) out += "\\r";
    else if (c === 0x09) out += "\\t";
    else if (c === 0x08) out += "\\b";
    else if (c === 0x0c) out += "\\f";
    else if (c < 0x20 || c > 0x7e)
      out += "\\u" + c.toString(16).padStart(4, "0");
    else out += s[i];
  }
  return out + '"';
}
function __pyJson(v) {
  if (v === null || v === undefined) return "null";
  if (v === true) return "true";
  if (v === false) return "false";
  if (typeof v === "bigint") return v.toString();
  if (typeof v === "number")
    // Receipt DATA is Python json.dumps dress: for finite numbers
    // that is the canonical formatter's output (Python's json
    // float rendering is repr, and __fmtNum's integral form is
    // the int form JS values carry); non-finite keeps Python
    // json's own words ("Infinity" / "NaN"), which String gives.
    return Number.isFinite(v) ? __fmtNum(v) : String(v);
  if (typeof v === "string") return __pyStr(v);
  if (Array.isArray(v))
    return "[" + v.map(__pyJson).join(", ") + "]";
  return "{" + Object.entries(v).map(
    ([k, x]) => __pyStr(k) + ": " + __pyJson(x)).join(", ") + "}";
}
function __pyJsonSorted(v) {
  if (Array.isArray(v))
    return "[" + v.map(__pyJsonSorted).join(", ") + "]";
  if (v && typeof v === "object")
    return "{" + Object.keys(v).sort().map(
      k => __pyStr(k) + ": " + __pyJsonSorted(v[k])).join(", ") + "}";
  return __pyJson(v);
}
function __pyJsonCompactSorted(v) {
  if (Array.isArray(v))
    return "[" + v.map(__pyJsonCompactSorted).join(",") + "]";
  if (v && typeof v === "object")
    return "{" + Object.keys(v).sort().map(
      k => __pyStr(k) + ":" + __pyJsonCompactSorted(v[k])).join(",") + "}";
  return __pyJson(v);
}

/* ---------------- identity: Ed25519 from Node's crypto -------- */
const __ED_PKCS8 = Buffer.from("302e020100300506032b657004220420", "hex");
const __ED_SPKI = Buffer.from("302a300506032b6570032100", "hex");
function __edPriv(seed) {
  return crypto.createPrivateKey({
    key: Buffer.concat([__ED_PKCS8, seed]),
    format: "der", type: "pkcs8" });
}
function __edPubFromSeed(seed) {
  const der = crypto.createPublicKey(__edPriv(seed))
    .export({ format: "der", type: "spki" });
  return Buffer.from(der.subarray(der.length - 32));
}
function __edSign(msg, seed) {
  return crypto.sign(null, msg, __edPriv(seed));
}
function __edVerify(sig, msg, pkBytes) {
  try {
    if (!Buffer.isBuffer(sig) || !Buffer.isBuffer(pkBytes)) return false;
    if (sig.length !== 64 || pkBytes.length !== 32) return false;
    const pub = crypto.createPublicKey({
      key: Buffer.concat([__ED_SPKI, pkBytes]),
      format: "der", type: "spki" });
    return crypto.verify(null, msg, pub, sig);
  } catch (e) { return false; }
}
let __identCache = null;
function __identity() {
  if (__identCache) return __identCache;
  const p = process.env.OLA_IDENTITY
    || __path.join(__dirname, ".ola", "identity.json");
  if (fs.existsSync(p)) {
    const data = JSON.parse(fs.readFileSync(p, "utf8"));
    __identCache = { sk: Buffer.from(data.secret, "hex"),
                     pk: Buffer.from(data.public, "hex") };
  } else {
    const seed = crypto.randomBytes(32);
    const pk = __edPubFromSeed(seed);
    fs.mkdirSync(__path.dirname(p), { recursive: true });
    fs.writeFileSync(p, JSON.stringify(
      { secret: seed.toString("hex"), public: pk.toString("hex") }));
    __identCache = { sk: seed, pk };
  }
  return __identCache;
}
function __fingerprintOf(pkBytes) {
  return "ola:" + __sha256hex(pkBytes).slice(0, 16);
}
function __myKey() { return __identity().pk.toString("hex"); }
function __fingerprint(k) {
  let pk;
  try { pk = __hexBytes(k, "fingerprint expects a public key (hex)"); }
  catch (e) { throw new Error("fingerprint expects a public key (hex)"); }
  return __fingerprintOf(pk);
}
function __sign(text) {
  __need("identity", "sign");
  const { sk, pk } = __identity();
  const t = String(text);
  const sig = __edSign(Buffer.from(t, "utf8"), sk);
  __receipt("power", `sign (${__cpLen(t)} chars) by ${__fingerprintOf(pk)}`);
  return sig.toString("hex");
}
function __verifyClaim(text, sigHex, pkHex) {
  const sig = __tryHex(sigHex), pk = __tryHex(pkHex);
  if (sig === null || pk === null) return false;
  return __edVerify(sig, Buffer.from(String(text), "utf8"), pk);
}
function __now() {
  const v = process.env.OLA_NOW;
  if (v) {
    const n = Math.trunc(parseFloat(v));
    if (!Number.isNaN(n)) return n;
  }
  return Math.floor(Date.now() / 1000);
}

/* ---------------- the stores: reading records ----------------- */
function __readDirRecs(dir) {
  const out = [];
  let names;
  try { names = fs.readdirSync(dir).sort(); } catch (e) { return out; }
  for (const name of names) {
    if (!name.endsWith(".json")) continue;
    let rec;
    try {
      rec = JSON.parse(fs.readFileSync(__path.join(dir, name), "utf8"));
    } catch (e) { continue; }
    if (!rec || typeof rec !== "object" || Array.isArray(rec)) continue;
    out.push({ id: name.slice(0, -5), rec });
  }
  return out;
}
function __writeRecFile(path, rec) {
  fs.writeFileSync(path, JSON.stringify(rec, null, 1));
}
/* The interpreter registers a freshly published money/deal
   record in the atomic frame as not-having-existed (its id is
   content-addressed, so the file is new by construction); a
   rollback deletes it. __noteNewFile is that registration. */
function __noteNewFile(p) {
  if (__atomicStack.length === 0) return;
  const frame = __atomicStack[__atomicStack.length - 1];
  if (!(p in frame.files)) frame.files[p] = null;
}
function __strerror(e) {
  const table = { ENOENT: "No such file or directory",
    EACCES: "Permission denied", EISDIR: "Is a directory",
    ENOTDIR: "Not a directory", EPERM: "Operation not permitted" };
  return table[e && e.code] || (e && e.message) || String(e);
}

/* ---------------- commons: claims and verdicts ---------------- */
function __standingClaims() {
  const out = new Map();
  for (const { id, rec } of __readDirRecs(__commonsDir())) {
    if (!("text" in rec) || typeof rec.text !== "string") continue;
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) continue;
    if (__edVerify(sig, Buffer.from(rec.text, "utf8"), pk))
      out.set(id, rec);
  }
  return out;
}
function __claim(textArg) {
  __need("identity", "claim");
  const { sk, pk } = __identity();
  const text = String(textArg);
  const fp = __fingerprintOf(pk);
  const detail = `claim published by ${fp}: ${__cpSlice(text, 48)}`;
  const name = __sha256hex(Buffer.concat(
    [pk, Buffer.from(text, "utf8")])).slice(0, 24);
  if (__CHECK) return { text, by: fp, id: name };
  const sig = __edSign(Buffer.from(text, "utf8"), sk);
  __writeRecFile(__path.join(__commonsDir(), name + ".json"),
    { text, pubkey: pk.toString("hex"), sig: sig.toString("hex") });
  __receipt("power", detail);
  return { text, by: fp, id: name };
}
function __readClaims() {
  const out = [];
  for (const [id, c] of __standingClaims())
    out.push({ text: c.text,
               by: __fingerprintOf(Buffer.from(c.pubkey, "hex")), id });
  return out;
}
function __verdictPayload(kind, about, note) {
  return `ola-verdict-v1|${kind}|${about}|${note}`;
}
function __publishVerdict(kind, args) {
  __need("identity", kind);
  const about = String(args[0]);
  const note = args.length > 1 ? String(args[1]) : "";
  if (!__CHECK && !__standingThings().has(about))
    throw new Error(`cannot ${kind} claim ${about}: `
      + "no standing claim or listing with that id");
  const { sk, pk } = __identity();
  const fp = __fingerprintOf(pk);
  if (__CHECK) return { kind, about, note, by: fp };
  const detail = `${kind} claim ${about} by ${fp}`;
  const payload = __verdictPayload(kind, about, note);
  const sig = __edSign(Buffer.from(payload, "utf8"), sk);
  const name = __sha256hex(Buffer.concat(
    [pk, Buffer.from(payload, "utf8")])).slice(0, 24);
  __writeRecFile(__path.join(__commonsDir(), name + ".json"),
    { kind, about, note, pubkey: pk.toString("hex"),
      sig: sig.toString("hex") });
  __receipt("power", detail);
  return { kind, about, note, by: fp };
}
function __endorse(...args) { return __publishVerdict("endorse", args); }
function __dispute(...args) { return __publishVerdict("dispute", args); }
function __verifiedVerdicts(about) {
  const out = [];
  for (const { rec } of __readDirRecs(__commonsDir())) {
    if (rec.about !== about) continue;
    if (rec.kind !== "endorse" && rec.kind !== "dispute") continue;
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) continue;
    const note = ("note" in rec) ? __pyStrVal(rec.note) : "";
    const payload = __verdictPayload(rec.kind, about, note);
    if (__edVerify(sig, Buffer.from(payload, "utf8"), pk))
      out.push({ kind: rec.kind, about,
                 note: ("note" in rec) ? rec.note : "",
                 by: __fingerprintOf(pk), pubkey: rec.pubkey });
  }
  return out;
}
function __readVerdicts(aboutArg) {
  return __verifiedVerdicts(String(aboutArg)).map(
    v => ({ kind: v.kind, about: v.about, note: v.note, by: v.by }));
}
function __standingCounts(about, author) {
  const endorsers = new Set(), disputers = new Set();
  for (const v of __verifiedVerdicts(about)) {
    if (v.pubkey === author) continue;
    (v.kind === "endorse" ? endorsers : disputers).add(v.pubkey);
  }
  return [endorsers.size, disputers.size];
}
function __trust(aboutArg) {
  const about = String(aboutArg);
  if (__CHECK)
    return { about, endorsements: 0, disputes: 0, standing: 0 };
  const things = __standingThings();
  if (!things.has(about))
    throw new Error(`no standing claim or listing with id ${about}`);
  const [endorsements, disputes] =
    __standingCounts(about, things.get(about));
  return { about, endorsements, disputes,
           standing: endorsements - disputes };
}

/* ---------------- discovery: listings in the commons ---------- */
function __listingPayload(rec) {
  return `ola-listing-v1|${rec.owner}|${rec.name}|`
    + `${rec.offers.join(",")}|${rec.desc}|${rec.endpoint}|`
    + `${rec.seq}|${rec.withdrawn ? 1 : 0}`;
}
function __verifyListingRecord(rec) {
  try {
    if (rec.kind !== "listing") return false;
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) return false;
    if (pk.length !== 32 || rec.owner !== rec.pubkey) return false;
    if (typeof rec.seq !== "number" || !Number.isInteger(rec.seq)
        || rec.seq < 0) return false;
    for (const k of ["name", "desc", "endpoint"])
      if (typeof rec[k] !== "string") return false;
    if (!Array.isArray(rec.offers)
        || !rec.offers.every(t => typeof t === "string")) return false;
    if (typeof rec.withdrawn !== "boolean") return false;
    const payload = __listingPayload(rec);
    const expect = __sha256hex(Buffer.from(payload, "utf8")).slice(0, 24);
    return rec.id === expect
      && __edVerify(sig, Buffer.from(payload, "utf8"), pk);
  } catch (e) { return false; }
}
function __verifiedListings() {
  const out = [], seen = new Set();
  for (const { rec } of __readDirRecs(__commonsDir())) {
    if (rec.kind !== "listing") continue;
    if (!__verifyListingRecord(rec)) continue;
    if (seen.has(rec.id)) continue;
    seen.add(rec.id);
    out.push(rec);
  }
  return out;
}
function __standingThings() {
  const things = new Map();
  for (const [cid, c] of __standingClaims()) things.set(cid, c.pubkey);
  for (const rec of __verifiedListings()) things.set(rec.id, rec.pubkey);
  return things;
}
function __listingDict(rec) {
  const [endorsements, disputes] =
    __standingCounts(rec.id, rec.pubkey);
  return { id: rec.id, key: rec.pubkey,
           by: __fingerprintOf(Buffer.from(rec.pubkey, "hex")),
           name: rec.name, offers: [...rec.offers], desc: rec.desc,
           endpoint: rec.endpoint, endorsements, disputes,
           standing: endorsements - disputes };
}
function __currentListings() {
  const best = new Map();
  for (const rec of __verifiedListings()) {
    const cur = best.get(rec.pubkey);
    if (cur === undefined || rec.seq > cur.seq
        || (rec.seq === cur.seq && rec.id > cur.id))
      best.set(rec.pubkey, rec);
  }
  return [...best.values()].filter(r => !r.withdrawn)
    .map(__listingDict);
}
function __publishListing(name, offers, desc, endpoint, withdrawn) {
  const { sk, pk } = __identity();
  const seq = __verifiedListings()
    .filter(r => r.pubkey === pk.toString("hex")).length;
  const rec = { kind: "listing", owner: pk.toString("hex"), name,
    offers, desc, endpoint, seq, withdrawn,
    pubkey: pk.toString("hex") };
  rec.id = __sha256hex(Buffer.from(
    __listingPayload(rec), "utf8")).slice(0, 24);
  rec.sig = __edSign(Buffer.from(
    __listingPayload(rec), "utf8"), sk).toString("hex");
  __writeRecFile(__path.join(__commonsDir(), rec.id + ".json"), rec);
  return rec;
}
function __checkedListingField(value, what) {
  const s = String(value);
  if (s.includes("|"))
    throw new Error(`LISTING REFUSED: ${what} may not contain '|' — `
      + "a listing is one signed line of testimony, and the line "
      + "must stay parseable");
  return s;
}
function __listService(...args) {
  __need("identity", "list_service");
  const name = __checkedListingField(args[0], "a listing name").trim();
  const raw = args[1];
  let tags;
  if (typeof raw === "string") tags = [raw];
  else if (Array.isArray(raw)) tags = raw.map(t => String(t));
  else throw new Error("list_service expects a list of offering "
    + "tags (or a single tag)");
  tags = tags.map(t =>
    __checkedListingField(t, "an offering tag").trim());
  for (const t of tags)
    if (t.includes(","))
      throw new Error("LISTING REFUSED: an offering tag may not "
        + "contain ',' — tags are how programs find each other, "
        + "and the line must stay parseable");
  tags = tags.filter(t => t);
  const desc = __checkedListingField(args[2], "a description");
  const endpoint = __checkedListingField(args[3], "an endpoint");
  if (!name) throw new Error("LISTING REFUSED: a listing needs a name");
  if (!tags.length)
    throw new Error("LISTING REFUSED: a listing needs at least one "
      + "offering tag — it is how discovery finds it");
  if (!endpoint)
    throw new Error("LISTING REFUSED: a listing needs an endpoint "
      + "where the program can be reached");
  const { pk } = __identity();
  const fp = __fingerprintOf(pk);
  const detail = `listing published by ${fp}: ${name} `
    + `[${tags.join(", ")}]`;
  if (__CHECK)
    return { id: "check-inert", key: pk.toString("hex"), by: fp,
             name, offers: tags, desc, endpoint,
             endorsements: 0, disputes: 0, standing: 0 };
  const result = __listingDict(
    __publishListing(name, tags, desc, endpoint, false));
  __receipt("power", detail, __pyJson(result));
  return result;
}
function __unlist() {
  __need("identity", "unlist");
  const { pk } = __identity();
  const fp = __fingerprintOf(pk);
  const detail = `listing withdrawn by ${fp}`;
  if (__CHECK) return { id: "check-inert", by: fp, withdrawn: true };
  const rec = __publishListing("", [], "", "", true);
  const result = { id: rec.id, key: pk.toString("hex"), by: fp,
                   withdrawn: true };
  __receipt("power", detail, __pyJson(result));
  return result;
}
function __discover(tagArg) {
  if (__CHECK) return [];
  const tag = String(tagArg);
  const out = __currentListings().filter(
    l => l.offers.includes(tag) || tag === l.name);
  out.sort((a, b) => (b.standing - a.standing)
    || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)
    || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return out;
}
function __directory() {
  if (__CHECK) return [];
  const out = __currentListings();
  out.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)
    || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return out;
}

/* ---------------- residents: the halt -------------------------- */
function __haltPayload(rec) {
  return `ola-halt-v1|${rec.owner}|${rec.seq}`;
}
function __verifyHaltRecord(rec) {
  try {
    if (rec.kind !== "halt") return false;
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) return false;
    if (pk.length !== 32 || rec.owner !== rec.pubkey) return false;
    if (typeof rec.seq !== "number" || !Number.isInteger(rec.seq)
        || rec.seq < 0) return false;
    const payload = __haltPayload(rec);
    const expect = __sha256hex(Buffer.from(payload, "utf8")).slice(0, 24);
    return rec.id === expect
      && __edVerify(sig, Buffer.from(payload, "utf8"), pk);
  } catch (e) { return false; }
}
function __verifiedHalts() {
  const out = [], seen = new Set();
  for (const { rec } of __readDirRecs(__commonsDir())) {
    if (rec.kind !== "halt") continue;
    if (!__verifyHaltRecord(rec)) continue;
    if (seen.has(rec.id)) continue;
    seen.add(rec.id);
    out.push(rec);
  }
  return out;
}
function __halt() {
  __need("identity", "halt");
  const { sk, pk } = __identity();
  const fp = __fingerprintOf(pk);
  const detail = `halt published by ${fp} — its resident stops `
    + "when the word reaches it";
  if (__CHECK) return { id: "check-inert", by: fp, halted: true };
  const rec = { kind: "halt", owner: pk.toString("hex"),
    seq: __verifiedHalts()
      .filter(r => r.pubkey === pk.toString("hex")).length,
    pubkey: pk.toString("hex") };
  rec.id = __sha256hex(Buffer.from(
    __haltPayload(rec), "utf8")).slice(0, 24);
  rec.sig = __edSign(Buffer.from(
    __haltPayload(rec), "utf8"), sk).toString("hex");
  __writeRecFile(__path.join(__commonsDir(), rec.id + ".json"), rec);
  const result = { id: rec.id, by: fp, halted: true };
  __receipt("power", detail, __pyJson(result));
  return result;
}

/* ---------------- money between programs ----------------------- */
function __transferPayload(rec) {
  return `${rec.kind}|${rec.from}|${rec.to}|`
    + `${__pyStrVal(rec.amount)}|${__pyStrVal(rec.seq)}|`
    + `${("memo" in rec) ? __pyStrVal(rec.memo) : ""}`;
}
const __TRANSFER_KINDS = ["transfer", "issue", "escrow",
                          "release", "refund"];
function __verifiedTransfers() {
  const out = [], seen = new Set();
  for (const { rec } of __readDirRecs(__ledgerDir())) {
    if (!__TRANSFER_KINDS.includes(rec.kind)) continue;
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) continue;
    if (!__edVerify(sig, Buffer.from(
        __transferPayload(rec), "utf8"), pk)) continue;
    if (seen.has(rec.id)) continue;
    seen.add(rec.id);
    out.push(rec);
  }
  return out;
}
function __balanceOf(pkHex) {
  let bal = 0;
  for (const rec of __verifiedTransfers()) {
    if (rec.kind === "issue") {
      if (rec.to === pkHex) bal += rec.amount;
    } else {
      if (rec.to === pkHex) bal += rec.amount;
      if (rec.from === pkHex) bal -= rec.amount;
    }
  }
  for (const deal of __dealBook().values()) {
    const offer = deal.offer;
    if (deal.state === "refunded" || deal.state === "expired")
      continue;
    if (offer.from === pkHex) bal -= offer.amount;
    if (deal.state === "released" && offer.to === pkHex)
      bal += offer.amount;
  }
  return bal;
}
function __publishTransfer(kind, toHex, amount, memo) {
  const { sk, pk } = __identity();
  const seq = __verifiedTransfers()
    .filter(r => r.from === pk.toString("hex")).length;
  const rec = { kind, from: pk.toString("hex"), to: toHex, amount,
                seq, memo, pubkey: pk.toString("hex") };
  rec.id = __sha256hex(Buffer.from(
    __transferPayload(rec), "utf8")).slice(0, 24);
  rec.sig = __edSign(Buffer.from(
    __transferPayload(rec), "utf8"), sk).toString("hex");
  const path = __path.join(__ledgerDir(), rec.id + ".json");
  __writeRecFile(path, rec);
  return [rec, path];
}
function __checkedAmount(amount, who) {
  if (typeof amount !== "number" || !(amount > 0))
    throw new Error(`${who} REFUSED: the amount must be positive, `
      + `got ${__fmt(amount)}`);
  return amount;
}
function __checkedDeadline(v) {
  if (typeof v !== "number" || !(v > 0) || !Number.isInteger(v))
    throw new Error("DEAL REFUSED: a deadline must be a whole "
      + `number of epoch seconds (see now()), got ${__fmt(v)}`);
  return v;
}
function __parseResolve(text) {
  /* The dispute rule an offer names (SPEC §21.2): "mutual",
     or "arbiter:<public key hex>". Returns [kind, keyOrNull],
     or null when the text names no rule this machinery can
     derive. A "fact:" rule is named, not built. */
  if (typeof text !== "string") return null;
  if (text === "mutual") return ["mutual", null];
  if (text.startsWith("arbiter:")) {
    const key = text.slice("arbiter:".length);
    const raw = __tryHex(key);
    if (raw !== null && raw.length === 32) return ["arbiter", key];
  }
  return null;
}
function __checkedResolve(v) {
  const text = String(v);
  if (__parseResolve(text) === null)
    throw new Error("DEAL REFUSED: the resolve rule must read "
      + "'mutual' or 'arbiter:<public key hex>' — the rule "
      + "the deal's dispute will be judged by, named before "
      + `any dispute exists; got ${__fmt(text)}`);
  return text;
}
function __checkedKey(toHex, who) {
  let toPk = null;
  try { toPk = __hexBytes(toHex, `${who} expects a public key (hex)`); }
  catch (e) { throw new Error(`${who} expects a public key (hex)`); }
  if (toPk.length !== 32)
    throw new Error(`${who} expects a public key (hex)`);
  return toPk;
}
function __transfer(...args) {
  __need("money", "transfer");
  __need("identity", "transfer");
  const toPk = __checkedKey(args[0], "transfer");
  const amount = __checkedAmount(args[1], "TRANSFER");
  const memo = args.length > 2 ? String(args[2]) : "";
  if (__CHECK) return { id: "check-inert", amount };
  const { pk } = __identity();
  const bal = __balanceOf(pk.toString("hex"));
  if (amount > bal)
    throw new Error(`INSUFFICIENT FUNDS: ${__fingerprintOf(pk)} `
      + `holds ${__fmt(bal)} but tried to send ${__fmt(amount)} — `
      + "a program cannot pay what it does not provably have");
  __spend("money", amount);
  let detail = `transfer ${__fmt(amount)} to ${__fingerprintOf(toPk)}`;
  if (memo) detail += ` — ${memo}`;
  const [rec, path] = __publishTransfer(
    "transfer", toPk.toString("hex"), amount, memo);
  __noteNewFile(path);
  __receipt("power", detail);
  return { id: rec.id, from: __fingerprintOf(pk),
           to: __fingerprintOf(toPk), amount };
}
function __issue(...args) {
  __need("issue", "issue");
  __need("identity", "issue");
  const amount = __checkedAmount(args[0], "ISSUANCE");
  const { pk } = __identity();
  const toPk = args.length > 1 ? __checkedKey(args[1], "issue") : pk;
  if (__CHECK) return { id: "check-inert", amount };
  const detail = `issue ${__fmt(amount)} to ${__fingerprintOf(toPk)}`;
  const [rec, path] = __publishTransfer(
    "issue", toPk.toString("hex"), amount, "");
  __noteNewFile(path);
  __receipt("power", detail);
  return { id: rec.id, to: __fingerprintOf(toPk), amount };
}
function __balance() {
  return __balanceOf(__identity().pk.toString("hex"));
}
function __balanceOfBuiltin(k) { return __balanceOf(String(k)); }

function __successionRefused(what) {
  throw new Error(`SUCCESSION REFUSED: ${what} \u2014 attested succession (SPEC \u00a722) is not carried by the compiled backend: a claim is judged by derivation over the ledger's whole stamped activity, and that derivation is the interpreter's; the interpreter carries succession`);
}
function __successionGrant() { __successionRefused("succession_grant"); }
function __successionClaim() { __successionRefused("succession_claim"); }
function __successionRevoke() { __successionRefused("succession_revoke"); }
function __successionContest() { __successionRefused("succession_contest"); }
function __successionWithdraw() { __successionRefused("succession_withdraw"); }
function __successionReaffirm() { __successionRefused("succession_reaffirm"); }
function __successionRecover() { __successionRefused("succession_recover"); }
function __successionStatus() { __successionRefused("succession_status"); }
function __revocationRefused(what) {
  throw new Error(`REVOCATION REFUSED: ${what} \u2014 identity revocation (SPEC \u00a723) is not carried by the compiled backend: a revocation is judged by derivation over the ledger's whole record set, and that derivation is the interpreter's; the interpreter carries revocation`);
}
function __identityRevoke() { __revocationRefused("identity_revoke"); }
function __identityRevoked() { __revocationRefused("identity_revoked"); }

/* ---------------- the Deal between programs -------------------- */
const __DEAL_KINDS = ["deal_offer", "deal_accept", "deal_deliver",
                      "deal_release", "deal_refund", "deal_expire",
                      "deal_dispute", "deal_resolve"];
function __parseExpect(expect) {
  if (typeof expect !== "string") return null;
  const parts = expect.split(":");
  if (parts.length !== 3 || parts[0] !== "genologos") return null;
  const [name, digest] = [parts[1], parts[2]];
  if (name.length !== 24 || digest.length !== 64) return null;
  if (__tryHex(name) === null || __tryHex(digest) === null)
    return null;
  return [name, digest];
}
function __dealPayload(rec) {
  if (rec.kind === "deal_offer") {
    if (rec.resolve !== undefined && rec.resolve !== null)
      return `ola-deal-v4|offer|${rec.from}|${rec.to}|`
        + `${__pyStrVal(rec.amount)}|${__pyStrVal(rec.seq)}|`
        + `${rec.terms}|${("expect" in rec) ? rec.expect : ""}|`
        + `${(rec.deadline === undefined || rec.deadline === null)
             ? "" : __pyStrVal(rec.deadline)}|`
        + `${__pyStrVal(rec.at)}|${rec.resolve}`;
    if (rec.deadline !== undefined && rec.deadline !== null)
      return `ola-deal-v3|offer|${rec.from}|${rec.to}|`
        + `${__pyStrVal(rec.amount)}|${__pyStrVal(rec.seq)}|`
        + `${rec.terms}|${("expect" in rec) ? rec.expect : ""}|`
        + `${__pyStrVal(rec.deadline)}|${__pyStrVal(rec.at)}`;
    if (rec.expect)
      return `ola-deal-v2|offer|${rec.from}|${rec.to}|`
        + `${__pyStrVal(rec.amount)}|${__pyStrVal(rec.seq)}|`
        + `${rec.terms}|${rec.expect}`;
    return `ola-deal-v1|offer|${rec.from}|${rec.to}|`
      + `${__pyStrVal(rec.amount)}|${__pyStrVal(rec.seq)}|`
      + `${rec.terms}`;
  }
  const act = rec.kind.slice("deal_".length);
  if (rec.kind === "deal_resolve")
    return `ola-deal-v3|resolve|${rec.deal}|${rec.from}|`
      + `${__pyStrVal(rec.seq)}|`
      + `${("note" in rec) ? __pyStrVal(rec.note) : ""}|`
      + `${__pyStrVal(rec.at)}|${rec.outcome}`;
  if (rec.at !== undefined && rec.at !== null)
    return `ola-deal-v2|${act}|${rec.deal}|${rec.from}|`
      + `${__pyStrVal(rec.seq)}|`
      + `${("note" in rec) ? __pyStrVal(rec.note) : ""}|`
      + `${__pyStrVal(rec.at)}`;
  return `ola-deal-v1|${act}|${rec.deal}|${rec.from}|`
    + `${__pyStrVal(rec.seq)}|`
    + `${("note" in rec) ? __pyStrVal(rec.note) : ""}`;
}
function __verifyDealRecord(rec) {
  try {
    if (!__DEAL_KINDS.includes(rec.kind)) return false;
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) return false;
    if (pk.length !== 32 || rec.from !== rec.pubkey) return false;
    if (typeof rec.seq !== "number" || !Number.isInteger(rec.seq)
        || rec.seq < 0) return false;
    if (rec.kind === "deal_offer") {
      const to = __tryHex(rec.to);
      if (to === null || to.length !== 32) return false;
      if (rec.to === rec.from) return false;
      if (typeof rec.amount !== "number" || !(rec.amount > 0))
        return false;
      if (typeof rec.terms !== "string") return false;
      if (rec.expect && __parseExpect(rec.expect) === null)
        return false;
      if (rec.deadline !== undefined && rec.deadline !== null) {
        if (typeof rec.deadline !== "number" || !(rec.deadline > 0))
          return false;
        if (typeof rec.at !== "number" || rec.at < 0) return false;
      }
      if (rec.resolve !== undefined && rec.resolve !== null) {
        if (__parseResolve(rec.resolve) === null) return false;
        if (typeof rec.at !== "number" || rec.at < 0) return false;
      }
    } else {
      if (typeof rec.deal !== "string") return false;
      if (typeof (("note" in rec) ? rec.note : "") !== "string")
        return false;
      if (rec.at !== undefined && rec.at !== null
          && (typeof rec.at !== "number" || rec.at < 0)) return false;
      if (rec.kind === "deal_resolve") {
        if (rec.outcome !== "release" && rec.outcome !== "refund")
          return false;
        if (typeof rec.at !== "number" || rec.at < 0) return false;
      }
      if (rec.kind === "deal_dispute"
          || rec.kind === "deal_expire") {
        if (typeof rec.at !== "number" || rec.at < 0) return false;
      }
    }
    const payload = __dealPayload(rec);
    const expect = __sha256hex(Buffer.from(payload, "utf8"))
      .slice(0, 24);
    return rec.id === expect
      && __edVerify(sig, Buffer.from(payload, "utf8"), pk);
  } catch (e) { return false; }
}
function __verifiedDealRecords() {
  const out = [], seen = new Set();
  for (const { rec } of __readDirRecs(__ledgerDir())) {
    if (!__DEAL_KINDS.includes(rec.kind)) continue;
    if (!__verifyDealRecord(rec)) continue;
    if (seen.has(rec.id)) continue;
    seen.add(rec.id);
    out.push(rec);
  }
  return out;
}
function __templateDeliverySettles(offer, deliveries) {
  const parsed = __parseExpect(
    ("expect" in offer) ? offer.expect : "");
  if (!parsed || !deliveries.length) return false;
  const [name, digest] = parsed;
  let frags;
  try {
    frags = JSON.parse(fs.readFileSync(
      __path.join(__fragmentsDir(), name + ".json"), "utf8"));
  } catch (e) { return false; }
  if (!frags || frags.pubkey !== offer.to) return false;
  try { if (__fragmentsName(frags) !== name) return false; }
  catch (e) { return false; }
  for (const rec of deliveries) {
    const note = ("note" in rec) ? rec.note : "";
    if (typeof note !== "string"
        || !note.startsWith("genologos-template:")) continue;
    let source;
    try {
      const template = JSON.parse(note.slice(
        "genologos-template:".length));
      source = __assembleGen(frags, template);
    } catch (e) { continue; }
    if (__sha256hex(source) === digest) return true;
  }
  return false;
}
function __dealBook(nowVal) {
  const now = (nowVal === undefined) ? __now() : nowVal;
  const offers = new Map(), acts = new Map();
  for (const rec of __verifiedDealRecords()) {
    if (rec.kind === "deal_offer") offers.set(rec.id, rec);
    else {
      if (!acts.has(rec.deal)) acts.set(rec.deal, []);
      acts.get(rec.deal).push(rec);
    }
  }
  const book = new Map();
  for (const [dealId, offer] of offers) {
    const mine = acts.get(dealId) || [];
    const has = (kind, who) =>
      mine.filter(r => r.kind === kind && r.from === who);
    const deadline = (offer.deadline === undefined
      || offer.deadline === null) ? null : offer.deadline;
    const acceptActs = has("deal_accept", offer.to);
    const deliverActs = has("deal_deliver", offer.to);
    let accepted, deliveries;
    if (deadline === null) {
      accepted = acceptActs.length > 0;
      deliveries = accepted ? deliverActs : [];
    } else {
      const inTime = r => (r.at !== undefined && r.at !== null)
        && r.at <= deadline;
      accepted = acceptActs.some(inTime);
      deliveries = accepted ? deliverActs.filter(inTime) : [];
    }
    const releasedPlain = (has("deal_release", offer.from).length > 0
        && deliveries.length > 0)
      || __templateDeliverySettles(offer, deliveries);
    const refundedPlain = has("deal_refund", offer.from).length > 0
      && !accepted;
    /* The dispute path (SPEC §21): the rule was named in
       the offer — before the fight. Only the parties'
       records count; a clocked deal counts a dispute as
       opening only if it was stamped in time (evidence
       records are counted in the tally regardless). */
    const rule = (offer.resolve !== undefined
        && offer.resolve !== null)
      ? __parseResolve(offer.resolve) : ["mutual", null];
    const parties = [offer.from, offer.to];
    const disputeActs = mine.filter(r =>
      r.kind === "deal_dispute" && parties.includes(r.from));
    const timelyDisputes = disputeActs.filter(r =>
      deadline === null || (r.at !== undefined && r.at !== null
        && r.at <= deadline));
    const settledPlain = releasedPlain || refundedPlain;
    const disputeOpen = timelyDisputes.length > 0 && !settledPlain
      && (accepted || deliveries.length > 0);
    let disputeOutcome = null;
    if (disputeOpen && rule !== null) {
      const resolveActs = mine.filter(r =>
        r.kind === "deal_resolve");
      let outcome = null;
      const latestOf = rs => rs.reduce((a, b) =>
        (b.seq > a.seq ? b : a));
      if (rule[0] === "mutual") {
        const latest = {};
        for (const who of parties) {
          const mineRes = resolveActs.filter(r => r.from === who);
          if (mineRes.length) latest[who] = latestOf(mineRes);
        }
        if (latest[offer.from] && latest[offer.to]
            && latest[offer.from].outcome
               === latest[offer.to].outcome)
          outcome = latest[offer.from].outcome;
      } else {
        const judges = resolveActs.filter(r => r.from === rule[1]);
        if (judges.length) outcome = latestOf(judges).outcome;
      }
      if (outcome === "release" && deliveries.length === 0)
        outcome = null;
      if (outcome !== null) disputeOutcome = outcome;
    }
    const released = releasedPlain || disputeOutcome === "release";
    const refunded = refundedPlain || disputeOutcome === "refund";
    const disputed = disputeOpen && disputeOutcome === null;
    const expired = deadline !== null && now > deadline
      && !released && !refunded && !disputed
      && deliveries.length === 0;
    const expireSealed = mine.some(r =>
      r.kind === "deal_expire" && parties.includes(r.from)
      && deadline !== null && r.at !== undefined
      && r.at !== null && r.at > deadline);
    let state;
    if (released) state = "released";
    else if (refunded) state = "refunded";
    else if (disputed) state = "disputed";
    else if (expired) state = "expired";
    else if (deliveries.length) state = "delivered";
    else if (accepted) state = "accepted";
    else state = "offered";
    let note = "";
    if (deliveries.length) {
      const sorted = [...deliveries].sort((a, b) =>
        a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
      note = ("note" in sorted[0]) ? sorted[0].note : "";
    }
    book.set(dealId, { offer, state, note,
      disputes: disputeActs.length, disputeOutcome, expireSealed });
  }
  return book;
}
function __dealStatusDict(dealId, deal) {
  const offer = deal.offer;
  const status = { id: dealId, state: deal.state,
    amount: offer.amount, terms: offer.terms,
    from: __fingerprintOf(Buffer.from(offer.from, "hex")),
    to: __fingerprintOf(Buffer.from(offer.to, "hex")),
    expect: ("expect" in offer) ? offer.expect : "",
    note: deal.note };
  if (offer.deadline !== undefined && offer.deadline !== null)
    status.deadline = offer.deadline;
  if (offer.resolve !== undefined && offer.resolve !== null)
    status.resolve = offer.resolve;
  if (deal.disputes) status.disputes = deal.disputes;
  if (deal.disputeOutcome) status.dispute_outcome = deal.disputeOutcome;
  if (deal.expireSealed) status.expire_sealed = true;
  return status;
}
function __publishDealRecord(rec) {
  const { sk, pk } = __identity();
  if (rec.kind !== "deal_offer"
      || (rec.deadline !== undefined && rec.deadline !== null)
      || (rec.resolve !== undefined && rec.resolve !== null))
    rec.at = __now();
  rec.seq = __verifiedDealRecords()
    .filter(r => r.from === pk.toString("hex")).length;
  rec.pubkey = pk.toString("hex");
  rec.id = __sha256hex(Buffer.from(
    __dealPayload(rec), "utf8")).slice(0, 24);
  rec.sig = __edSign(Buffer.from(
    __dealPayload(rec), "utf8"), sk).toString("hex");
  const path = __path.join(__ledgerDir(), rec.id + ".json");
  __writeRecFile(path, rec);
  __noteNewFile(path);
  return rec;
}
function __needDealGrants(verb) {
  __need("money", verb);
  __need("identity", verb);
}
function __dealOffer(...args) {
  __needDealGrants("deal_offer");
  const toPk = __checkedKey(args[0], "deal_offer");
  const amount = __checkedAmount(args[1], "DEAL");
  const terms = args.length > 2 ? String(args[2]) : "";
  const expect = args.length > 3 ? String(args[3]) : "";
  const deadline = args.length > 4
    ? (args[4] === "" ? null : __checkedDeadline(args[4])) : null;
  const resolve = args.length > 5 ? __checkedResolve(args[5]) : null;
  if (expect && __parseExpect(expect) === null)
    throw new Error("DEAL REFUSED: expect must read "
      + "'genologos:<fragments-name>:<source-sha256>' — the "
      + "fragments name and program hash from the published "
      + "fragments doc");
  const { pk } = __identity();
  if (toPk.equals(pk))
    throw new Error("DEAL REFUSED: a program cannot make a deal "
      + "with itself — escrow needs a counterparty");
  let detail = `deal_offer ${__fmt(amount)} to `
    + `${__fingerprintOf(toPk)} — ${__cpSlice(terms, 48)}`;
  if (deadline !== null) detail += ` — deadline ${__fmt(deadline)}`;
  if (resolve !== null) detail += ` — resolve ${resolve}`;
  if (__CHECK) {
    const shaped = { id: "check-inert", state: "offered", amount,
      terms, expect, from: __fingerprintOf(pk),
      to: __fingerprintOf(toPk), note: "" };
    if (deadline !== null) shaped.deadline = deadline;
    if (resolve !== null) shaped.resolve = resolve;
    return shaped;
  }
  if (deadline !== null && deadline <= __now())
    throw new Error(`DEAL REFUSED: the deadline ${__fmt(deadline)} is `
      + `already past (it is now ${__now()}) — an offer born `
      + "expired escrows nothing and binds no one; name a time "
      + "still to come");
  const bal = __balanceOf(pk.toString("hex"));
  if (amount > bal)
    throw new Error(`DEAL REFUSED: ${__fingerprintOf(pk)} holds `
      + `${__fmt(bal)} provably (escrowed funds are not `
      + `spendable) but tried to escrow ${__fmt(amount)} — a `
      + "program cannot promise what it does not provably have");
  __spend("money", amount);
  const rec = { kind: "deal_offer", from: pk.toString("hex"),
    to: toPk.toString("hex"), amount, terms };
  if (expect) rec.expect = expect;
  if (deadline !== null) rec.deadline = deadline;
  if (resolve !== null) rec.resolve = resolve;
  __publishDealRecord(rec);
  const status = __dealStatusDict(rec.id, __dealBook().get(rec.id));
  __receipt("power", detail, __pyJson(status));
  return status;
}
function __dealAct(verb, args) {
  __needDealGrants(verb);
  const dealId = String(args[0]);
  const note = args.length > 1 ? String(args[1]) : "";
  const { pk } = __identity();
  const me = __fingerprintOf(pk);
  let detail = `${verb} ${dealId} by ${me}`;
  if (verb === "deal_deliver" && note)
    detail += ` — ${__cpSlice(note, 48)}`;
  if (__CHECK) {
    const state = { deal_accept: "accepted",
      deal_deliver: "delivered", deal_release: "released",
      deal_refund: "refunded" }[verb];
    return { id: dealId, state, amount: 0, terms: "", from: me,
             to: me, expect: "", note };
  }
  const book = __dealBook();
  if (!book.has(dealId))
    throw new Error(`DEAL REFUSED: no standing deal with id `
      + `${dealId} — the offer does not verify, or was never made`);
  const deal = book.get(dealId);
  const offer = deal.offer, state = deal.state;
  if (state === "expired")
    throw new Error(`DEAL REFUSED: deal ${dealId} expired at `
      + `${__fmt(offer.deadline)} — the deadline passed with no delivery `
      + "in time, so the escrow returned to the offerer by "
      + "derivation; no act can settle it now");
  if (state === "disputed"
      && ["deal_deliver", "deal_release", "deal_refund"]
        .includes(verb))
    throw new Error(`DEAL REFUSED: deal ${dealId} stands disputed `
      + "— the escrow is frozen until the dispute resolves "
      + "under the rule the offer named; deal_dispute carries "
      + "the evidence and deal_resolve carries the word");
  const offerer = __fingerprintOf(Buffer.from(offer.from, "hex"));
  const counterparty = __fingerprintOf(Buffer.from(offer.to, "hex"));
  if (verb === "deal_accept" || verb === "deal_deliver") {
    if (pk.toString("hex") !== offer.to)
      throw new Error(`DEAL REFUSED: only the counterparty `
        + `(${counterparty}) can ${verb.slice(5)} deal ${dealId}; `
        + `you are ${me}`);
  } else {
    if (pk.toString("hex") !== offer.from)
      throw new Error(`DEAL REFUSED: only the offerer `
        + `(${offerer}) can ${verb.slice(5)} deal ${dealId}; `
        + `you are ${me}`);
  }
  if (verb === "deal_accept" && state !== "offered")
    throw new Error(`DEAL REFUSED: deal ${dealId} is ${state}, `
      + "not offered — only a standing offer can be accepted");
  if (verb === "deal_deliver" && offer.expect)
    throw new Error(`DEAL REFUSED: deal ${dealId} escrows against `
      + "a Genologos template — deliver it with "
      + "deal_deliver_template(id, fragments, template), so the "
      + "template and the payment move in one record");
  if (verb === "deal_deliver" && state !== "accepted")
    throw new Error(`DEAL REFUSED: deal ${dealId} is ${state}, `
      + "not accepted — delivery follows acceptance");
  if (verb === "deal_release" && state !== "delivered")
    throw new Error(`DEAL REFUSED: deal ${dealId} is ${state}, `
      + "not delivered — escrow releases only after the "
      + "counterparty has accepted AND delivered");
  if (verb === "deal_refund" && state !== "offered")
    throw new Error(`DEAL REFUSED: deal ${dealId} is ${state}, `
      + "not offered — once accepted, the escrow is bound and "
      + "can only release on delivery");
  __publishDealRecord({ kind: verb, deal: dealId,
                        from: pk.toString("hex"), note });
  const status = __dealStatusDict(dealId, __dealBook().get(dealId));
  __receipt("power", detail, __pyJson(status));
  return status;
}
function __dealAccept(...args) { return __dealAct("deal_accept", args); }
function __dealDeliver(...args) { return __dealAct("deal_deliver", args); }
function __dealRelease(...args) { return __dealAct("deal_release", args); }
function __dealRefund(...args) { return __dealAct("deal_refund", args); }
function __dealExpire(...args) {
  /* The closing testimony (SPEC §21.1): seals the fact that
     a deal expired — a fact derivation already knows. */
  __needDealGrants("deal_expire");
  const dealId = String(args[0]);
  const { pk } = __identity();
  const me = __fingerprintOf(pk);
  const detail = `deal_expire ${dealId} by ${me}`;
  if (__CHECK)
    return { id: dealId, state: "expired", amount: 0, terms: "",
             from: me, to: me, expect: "", note: "" };
  const book = __dealBook();
  if (!book.has(dealId))
    throw new Error(`DEAL REFUSED: no standing deal with id `
      + `${dealId} — the offer does not verify, or was never made`);
  const deal = book.get(dealId);
  if (pk.toString("hex") !== deal.offer.from
      && pk.toString("hex") !== deal.offer.to)
    throw new Error(`DEAL REFUSED: only a party to deal ${dealId} `
      + `can seal its closing; you are ${me}`);
  if (deal.state !== "expired")
    throw new Error(`DEAL REFUSED: deal ${dealId} is `
      + `${deal.state}, not expired — the closing testimony `
      + "seals an expiry that has happened, never one that "
      + "has not");
  if (deal.expireSealed)
    throw new Error(`DEAL REFUSED: deal ${dealId} already `
      + "carries its closing testimony — one closing per deal");
  __publishDealRecord({ kind: "deal_expire", deal: dealId,
                        from: pk.toString("hex"), note: "" });
  const status = __dealStatusDict(dealId, __dealBook().get(dealId));
  __receipt("power", detail, __pyJson(status));
  return status;
}
function __dealDispute(...args) {
  /* The testified objection (SPEC §21.3): either party,
     accepted or delivered deals only, in time on a clocked
     deal. What it freezes is derived in __dealBook. */
  __needDealGrants("deal_dispute");
  const dealId = String(args[0]);
  const note = args.length > 1 ? String(args[1]) : "";
  const { pk } = __identity();
  const me = __fingerprintOf(pk);
  let detail = `deal_dispute ${dealId} by ${me}`;
  if (note) detail += ` — ${__cpSlice(note, 48)}`;
  if (__CHECK)
    return { id: dealId, state: "disputed", amount: 0, terms: "",
             from: me, to: me, expect: "", note };
  const book = __dealBook();
  if (!book.has(dealId))
    throw new Error(`DEAL REFUSED: no standing deal with id `
      + `${dealId} — the offer does not verify, or was never made`);
  const deal = book.get(dealId);
  const offer = deal.offer, state = deal.state;
  if (pk.toString("hex") !== offer.from
      && pk.toString("hex") !== offer.to)
    throw new Error(`DEAL REFUSED: only a party to deal ${dealId} `
      + `can open a dispute over it; you are ${me} — the deal `
      + "belongs to its parties, and testimony from anyone "
      + "else is noise the book ignores");
  if (!["accepted", "delivered", "disputed"].includes(state))
    throw new Error(`DEAL REFUSED: deal ${dealId} is ${state} — `
      + "a dispute opens only over an accepted or delivered "
      + "deal; an offered deal is refused by walking away or "
      + "by the offerer's refund, and a settled deal is "
      + "settled");
  if (offer.deadline !== undefined && offer.deadline !== null
      && state !== "disputed" && __now() > offer.deadline)
    throw new Error(`DEAL REFUSED: deal ${dealId}'s deadline `
      + `${__fmt(offer.deadline)} has passed — a dispute `
      + "stamped now cannot prove it opened in time; the "
      + "deal stands as the book derives it");
  __publishDealRecord({ kind: "deal_dispute", deal: dealId,
                        from: pk.toString("hex"), note });
  const status = __dealStatusDict(dealId, __dealBook().get(dealId));
  __receipt("power", detail, __pyJson(status));
  return status;
}
function __dealResolve(...args) {
  /* The verdict word (SPEC §21.4): who may speak it is the
     rule the offer named — the parties together, or the one
     named arbiter. The word is "release" or "refund". */
  __needDealGrants("deal_resolve");
  const dealId = String(args[0]);
  const outcome = String(args[1]);
  const note = args.length > 2 ? String(args[2]) : "";
  if (outcome !== "release" && outcome !== "refund")
    throw new Error("DEAL REFUSED: a resolution's outcome must "
      + `be "release" or "refund", got ${__fmt(outcome)} — `
      + "those are the only two ways escrow settles");
  const { pk } = __identity();
  const me = __fingerprintOf(pk);
  let detail = `deal_resolve ${dealId} ${outcome} by ${me}`;
  if (note) detail += ` — ${__cpSlice(note, 48)}`;
  if (__CHECK)
    return { id: dealId,
             state: outcome === "release" ? "released" : "refunded",
             amount: 0, terms: "", from: me, to: me, expect: "",
             note };
  const book = __dealBook();
  if (!book.has(dealId))
    throw new Error(`DEAL REFUSED: no standing deal with id `
      + `${dealId} — the offer does not verify, or was never made`);
  const deal = book.get(dealId);
  const offer = deal.offer;
  if (deal.state !== "disputed")
    throw new Error(`DEAL REFUSED: deal ${dealId} is `
      + `${deal.state}, not disputed — there is no open `
      + "dispute for a resolution to settle");
  const rule = (offer.resolve !== undefined
      && offer.resolve !== null)
    ? __parseResolve(offer.resolve) : ["mutual", null];
  const myHex = pk.toString("hex");
  if (rule[0] === "arbiter") {
    if (myHex !== rule[1])
      throw new Error(`DEAL REFUSED: deal ${dealId} names an `
        + "arbiter rule — the verdict belongs to "
        + `${__fingerprintOf(Buffer.from(rule[1], "hex"))}, `
        + `not to ${me}; the parties' testimony is the `
        + "evidence, not the word");
  } else if (myHex !== offer.from && myHex !== offer.to) {
    throw new Error(`DEAL REFUSED: deal ${dealId} settles by `
      + "mutual resolution — the verdict belongs to its two "
      + `parties together; you are ${me}`);
  }
  __publishDealRecord({ kind: "deal_resolve", deal: dealId,
    from: myHex, outcome, note });
  const status = __dealStatusDict(dealId, __dealBook().get(dealId));
  __receipt("power", detail, __pyJson(status));
  return status;
}
function __dealStatus(idArg) {
  const dealId = String(idArg);
  if (__CHECK)
    return { id: dealId, state: "unknown", amount: 0, terms: "",
             from: "", to: "", expect: "", note: "" };
  const book = __dealBook();
  if (!book.has(dealId))
    throw new Error(`no standing deal with id ${dealId}`);
  return __dealStatusDict(dealId, book.get(dealId));
}
function __readDeals() {
  if (__CHECK) return [];
  const book = __dealBook();
  return [...book.keys()].sort().map(
    id => __dealStatusDict(id, book.get(id)));
}

/* ---------------- Genologos: fragments and templates ----------- */
function __keystream(key, fragId, n) {
  const parts = [];
  let have = 0, counter = 0;
  while (have < n) {
    const ctr = Buffer.alloc(4);
    ctr.writeUInt32BE(counter, 0);
    const block = crypto.createHmac("sha256", key)
      .update(Buffer.concat([Buffer.from(fragId, "utf8"), ctr]))
      .digest();
    parts.push(block);
    have += block.length;
    counter++;
  }
  return Buffer.concat(parts).subarray(0, n);
}
function __xorBytes(data, stream) {
  const out = Buffer.alloc(data.length);
  for (let i = 0; i < data.length; i++) out[i] = data[i] ^ stream[i];
  return out;
}
function __fragmentsPayload(fragments, digest) {
  const canon = __pyJsonSorted(fragments);
  return `genologos-fragments|${digest}|${__sha256hex(
    Buffer.from(canon, "utf8"))}`;
}
function __fragmentsName(doc) {
  const canon = __pyJsonSorted(doc.fragments);
  return __sha256hex(Buffer.from(canon, "utf8")).slice(0, 24);
}
function __templateId(templateDoc) {
  const sig = Buffer.from(templateDoc.signature, "hex");
  return __sha256hex(sig).slice(0, 16);
}
function __verifyFragmentsDoc(doc) {
  try {
    const pk = __tryHex(doc.pubkey), sig = __tryHex(doc.sig);
    if (pk === null || sig === null) return false;
    const payload = __fragmentsPayload(
      doc.fragments, doc.source_sha256);
    return __edVerify(sig, Buffer.from(payload, "utf8"), pk);
  } catch (e) { return false; }
}
function __assembleGen(fragmentsDoc, templateDoc) {
  if (fragmentsDoc.sig !== undefined && fragmentsDoc.sig !== null
      && !__verifyFragmentsDoc(fragmentsDoc))
    throw new Error("ASSEMBLY REFUSED — the fragments doc's own "
      + "signature does not hold; this published file was "
      + "rewritten after scattering");
  const frags = fragmentsDoc.fragments;
  const key = Buffer.from(templateDoc.key, "hex");
  const order = templateDoc.order;
  const digest = templateDoc.source_sha256;
  const manifest = `genologos|${digest}|${order.length}`;
  const pkHex = fragmentsDoc.pubkey || fragmentsDoc.public_key;
  const pk = Buffer.from(pkHex, "hex");
  if (!__edVerify(Buffer.from(templateDoc.signature, "hex"),
                  Buffer.from(manifest, "utf8"), pk))
    throw new Error("TEMPLATE REFUSED — signature does not hold; "
      + "this template was not signed by the author");
  const parts = [];
  for (const fid of order) {
    if (!(fid in frags))
      throw new Error(`ASSEMBLY FAILED — fragment ${fid} is `
        + "missing (the template may belong to a different program)");
    const cipher = Buffer.from(frags[fid], "hex");
    parts.push(__xorBytes(cipher, __keystream(key, fid, cipher.length)));
  }
  const source = Buffer.concat(parts);
  if (__sha256hex(source) !== digest)
    throw new Error("ASSEMBLY REFUSED — rebuilt program does not "
      + "match the signed hash; a fragment was altered or the "
      + "template belongs to another program");
  return source;
}
function __splitLinesKeepEnds(buf) {
  const bounds = new Set([0x0a, 0x0d, 0x0b, 0x0c,
                          0x1c, 0x1d, 0x1e, 0x85]);
  const lines = [];
  let start = 0;
  for (let i = 0; i < buf.length; i++) {
    if (!bounds.has(buf[i])) continue;
    let end = i + 1;
    if (buf[i] === 0x0d && end < buf.length && buf[end] === 0x0a)
      end++;
    lines.push(buf.subarray(start, end));
    start = end;
    i = end - 1;
  }
  if (start < buf.length) lines.push(buf.subarray(start));
  return lines;
}
function __scatterGen(source) {
  const { sk, pk } = __identity();
  const key = crypto.randomBytes(32);
  const lines = __splitLinesKeepEnds(source);
  const frags = {}, order = [];
  for (const line of lines) {
    const fid = crypto.randomBytes(8).toString("hex");
    frags[fid] = __xorBytes(line,
      __keystream(key, fid, line.length)).toString("hex");
    order.push(fid);
  }
  for (let i = 0; i < 12; i++) {
    const fid = crypto.randomBytes(8).toString("hex");
    const junk = crypto.randomBytes(crypto.randomInt(40) + 8);
    frags[fid] = __xorBytes(junk,
      __keystream(key, fid, junk.length)).toString("hex");
  }
  const entries = Object.entries(frags);
  for (let i = entries.length - 1; i > 0; i--) {
    const j = crypto.randomInt(i + 1);
    [entries[i], entries[j]] = [entries[j], entries[i]];
  }
  const fragMap = Object.fromEntries(entries);
  const digest = __sha256hex(source);
  const fragmentsDoc = { kind: "ola-fragments", version: 1,
    author: __fingerprintOf(pk), pubkey: pk.toString("hex"),
    source_sha256: digest, count: order.length, fragments: fragMap,
    sig: __edSign(Buffer.from(
      __fragmentsPayload(fragMap, digest), "utf8"), sk)
      .toString("hex") };
  const templateDoc = { kind: "ola-template", version: 1,
    key: key.toString("hex"), order, source_sha256: digest,
    signature: __edSign(Buffer.from(
      `genologos|${digest}|${order.length}`, "utf8"), sk)
      .toString("hex"),
    author: __fingerprintOf(pk), one_use: false };
  return [fragmentsDoc, templateDoc];
}
function __scatter(...args) {
  __need("files", "scatter");
  if (__CHECK)
    return { fragments: "", template: "", source_sha256: "" };
  __spend("files", 1);
  const path = String(args[0]);
  const detail = `scatter ${path}`;
  let source;
  try { source = fs.readFileSync(path); }
  catch (e) {
    throw new Error(`cannot read '${path}': ${__strerror(e)}`);
  }
  const [frags, template] = __scatterGen(source);
  const base = path.endsWith(".ola") ? path.slice(0, -4) : path;
  const fragPath = base + ".fragments.json";
  const tmplPath = base + ".template.json";
  __noteFile(fragPath);
  __noteFile(tmplPath);
  __writeRecFile(fragPath, frags);
  __writeRecFile(tmplPath, template);
  const home = __path.join(
    __fragmentsDir(), __fragmentsName(frags) + ".json");
  if (!fs.existsSync(home)) __writeRecFile(home, frags);
  const result = { fragments: fragPath, template: tmplPath,
                   source_sha256: frags.source_sha256 };
  __receipt("power", detail, __pyJson(result));
  return result;
}
function __readGenFile(p) {
  let text;
  try { text = fs.readFileSync(p, "utf8"); }
  catch (e) {
    throw new Error(`cannot read a Genologos file: ${__strerror(e)}`);
  }
  try { return JSON.parse(text); }
  catch (e) {
    throw new Error("a Genologos file is not valid JSON — it was "
      + "rewritten or never scattered");
  }
}
function __assemble(...args) {
  __need("files", "assemble");
  __need("identity", "assemble");
  if (__CHECK) return "";
  __spend("files", 1);
  const fragPath = String(args[0]), tmplPath = String(args[1]);
  const frags = __readGenFile(fragPath);
  const template = __readGenFile(tmplPath);
  const source = __assembleGen(frags, template);
  const text = source.toString("utf8");
  const data = { template: __templateId(template),
    author: ("author" in template) ? template.author : "unknown",
    source: text };
  __receipt("power",
    `assemble ${fragPath} via template `
    + `${data.author}#${data.template}`, __pyJson(data));
  if (template.one_use) {
    __noteFile(tmplPath);
    fs.unlinkSync(tmplPath);
  }
  return text;
}
function __dealDeliverTemplate(...args) {
  __needDealGrants("deal_deliver_template");
  __need("files", "deal_deliver_template");
  const dealId = String(args[0]);
  const fragPath = String(args[1]), tmplPath = String(args[2]);
  const { pk } = __identity();
  const me = __fingerprintOf(pk);
  const detail = `deal_deliver_template ${dealId} by ${me}`;
  if (__CHECK)
    return { id: dealId, state: "released", amount: 0, terms: "",
             from: me, to: me, expect: "", note: "" };
  const book = __dealBook();
  if (!book.has(dealId))
    throw new Error(`DEAL REFUSED: no standing deal with id `
      + `${dealId} — the offer does not verify, or was never made`);
  const deal = book.get(dealId);
  const offer = deal.offer, state = deal.state;
  if (pk.toString("hex") !== offer.to)
    throw new Error("DEAL REFUSED: only the counterparty can "
      + `deliver the template for deal ${dealId}; you are ${me}`);
  const parsed = __parseExpect(
    ("expect" in offer) ? offer.expect : "");
  if (!parsed)
    throw new Error(`DEAL REFUSED: deal ${dealId} escrows against `
      + "no template — deliver it with deal_deliver(id, note)");
  if (state === "expired")
    throw new Error(`DEAL REFUSED: deal ${dealId} expired at `
      + `${__fmt(offer.deadline)} — a template delivered after the `
      + "deadline pays nothing; derivation has already returned "
      + "the escrow to the buyer");
  if (state === "disputed")
    throw new Error(`DEAL REFUSED: deal ${dealId} stands disputed `
      + "— the escrow is frozen until the dispute resolves "
      + "under the rule the offer named; deal_dispute carries "
      + "the evidence and deal_resolve carries the word");
  if (state !== "accepted" && state !== "delivered")
    throw new Error(`DEAL REFUSED: deal ${dealId} is ${state} — `
      + "a template delivers only after acceptance, and a "
      + "settled deal needs no second delivery");
  const [name, digest] = parsed;
  const frags = __readGenFile(fragPath);
  const template = __readGenFile(tmplPath);
  if (frags.pubkey !== offer.to || __fragmentsName(frags) !== name)
    throw new Error("DEAL REFUSED: these fragments are not the "
      + "ones the buyer escrowed against (name or author "
      + "differs) — nothing was delivered, nothing moved");
  let source;
  try { source = __assembleGen(frags, template); }
  catch (e) {
    throw new Error(`DEAL REFUSED: ${e.message} — nothing was `
      + "delivered, nothing moved");
  }
  if (__sha256hex(source) !== digest)
    throw new Error("DEAL REFUSED: the template assembles a "
      + "program, but not the one the buyer escrowed against — "
      + "nothing was delivered, nothing moved");
  const home = __path.join(__fragmentsDir(), name + ".json");
  if (!fs.existsSync(home)) {
    __noteFile(home);
    __writeRecFile(home, frags);
  }
  const note = "genologos-template:" + __pyJsonCompactSorted(template);
  __publishDealRecord({ kind: "deal_deliver", deal: dealId,
                        from: pk.toString("hex"), note });
  const status = __dealStatusDict(dealId, __dealBook().get(dealId));
  __receipt("power", detail, __pyJson(status));
  return status;
}

/* ---------------- sync: the road ------------------------------- */
function __localRecords() {
  const out = { claims: [], verdicts: [], transfers: [],
    deals: [], fragments: [], listings: [], halts: [] };
  for (const { rec } of __readDirRecs(__commonsDir())) {
    if (rec.kind === "listing") out.listings.push(rec);
    else if (rec.kind === "halt") out.halts.push(rec);
    else if ("text" in rec) out.claims.push(rec);
    else if ("about" in rec) out.verdicts.push(rec);
  }
  for (const { rec } of __readDirRecs(__ledgerDir())) {
    if (__DEAL_KINDS.includes(rec.kind)) out.deals.push(rec);
    else if (rec.kind === "transfer" || rec.kind === "issue")
      out.transfers.push(rec);
  }
  for (const { rec } of __readDirRecs(__fragmentsDir()))
    if (rec.kind === "ola-fragments") out.fragments.push(rec);
  return out;
}
function __recordName(kind, rec) {
  const pk = Buffer.from(rec.pubkey, "hex");
  if (kind === "claims")
    return __sha256hex(Buffer.concat(
      [pk, Buffer.from(rec.text, "utf8")])).slice(0, 24);
  if (kind === "verdicts") {
    const payload = __verdictPayload(rec.kind, rec.about,
      ("note" in rec) ? __pyStrVal(rec.note) : "");
    return __sha256hex(Buffer.concat(
      [pk, Buffer.from(payload, "utf8")])).slice(0, 24);
  }
  if (kind === "fragments") return __fragmentsName(rec);
  return rec.id;
}
function __verifyRecord(kind, rec) {
  try {
    const pk = __tryHex(rec.pubkey), sig = __tryHex(rec.sig);
    if (pk === null || sig === null) return false;
    if (kind === "claims")
      return __edVerify(sig, Buffer.from(rec.text, "utf8"), pk);
    if (kind === "verdicts") {
      const payload = __verdictPayload(rec.kind, rec.about,
        ("note" in rec) ? __pyStrVal(rec.note) : "");
      return __edVerify(sig, Buffer.from(payload, "utf8"), pk);
    }
    if (kind === "transfers") {
      const payload = __transferPayload(rec);
      const expect = __sha256hex(Buffer.from(payload, "utf8"))
        .slice(0, 24);
      return rec.id === expect
        && __edVerify(sig, Buffer.from(payload, "utf8"), pk);
    }
    if (kind === "deals") return __verifyDealRecord(rec);
    if (kind === "fragments") return __verifyFragmentsDoc(rec);
    if (kind === "listings") return __verifyListingRecord(rec);
    if (kind === "halts") return __verifyHaltRecord(rec);
  } catch (e) { return false; }
  return false;
}
function __httpPost(url, rec) {
  return new Promise((resolve, reject) => {
    const body = JSON.stringify(rec);
    const mod = url.startsWith("https:") ? __https : __http;
    const req = mod.request(url, { method: "POST",
      headers: { "Content-Type": "application/json",
                 "User-Agent": "Ola/1.1" }, timeout: 15000 },
      res => { res.resume(); res.on("end", () => resolve(res.statusCode)); });
    req.on("timeout", () => req.destroy(
      new Error("request timed out")));
    req.on("error", e => reject(new Error(
      `sync failed — the road at ${url} is unreachable: ${e.message}`)));
    req.end(body);
  });
}
function __httpGet(url) {
  return new Promise((resolve, reject) => {
    const fail = e => reject(new Error(
      `sync failed — the road at ${url} is unreachable: ${e.message}`));
    const mod = url.startsWith("https:") ? __https : __http;
    const req = mod.request(url, { method: "GET",
      headers: { "User-Agent": "Ola/1.1" }, timeout: 15000 },
      res => {
        const chunks = [];
        res.on("data", c => chunks.push(c));
        res.on("end", () => {
          if (res.statusCode >= 400)
            return fail(new Error(`HTTP ${res.statusCode}`));
          try {
            resolve(JSON.parse(
              Buffer.concat(chunks).toString("utf8")).records);
          } catch (e) { fail(e); }
        });
      });
    req.on("timeout", () => req.destroy(
      new Error("request timed out")));
    req.on("error", fail);
    req.end();
  });
}
async function __sync(baseArg) {
  __need("net", "sync");
  __spend("net", 1);
  const base = String(baseArg).replace(/\/+$/, "");
  if (__CHECK) return { sent: 0, received: 0, rejected: 0 };
  const detail = `sync ${base}`;
  let sent = 0, received = 0, rejected = 0;
  const local = __localRecords();
  const kinds = ["claims", "verdicts", "transfers", "deals",
                 "fragments", "listings", "halts"];
  for (const kind of kinds)
    for (const rec of local[kind]) {
      const st = await __httpPost(`${base}/${kind}`, rec);
      if (st === 200 || st === 201) sent++;
      else rejected++;
    }
  for (const kind of kinds)
    for (const rec of await __httpGet(`${base}/${kind}`)) {
      if (!__verifyRecord(kind, rec)) { rejected++; continue; }
      const destDir = (kind === "transfers" || kind === "deals")
        ? __ledgerDir()
        : kind === "fragments" ? __fragmentsDir() : __commonsDir();
      const dest = __path.join(
        destDir, __recordName(kind, rec) + ".json");
      if (fs.existsSync(dest)) continue;
      __writeRecFile(dest, rec);
      received++;
    }
  const counts = { sent, received, rejected };
  __receipt("power", detail, __pyJson(counts));
  return counts;
}
'''

class Gen:
    def __init__(self, program):
        self.user_fns = set()
        # The directory the source file lives in — the base
        # the genesis bindings resolve the program's imports
        # against (REPAIR-001). main() sets it from the source
        # path; other embedders keep the default.
        self.base_dir = "."
        self._collect_fns(program)
        # Sound by construction: sync only if EVERY call in the whole
        # program (bodies, vows, shape where-rules, examples included)
        # is provably synchronous. One doubtful call -> async path.
        self.sync = not self._needs_async(program)
        # Render-on-observation (v1.11): a program that uses lazy or
        # an unshadowed tabulate compiles in lazy mode — the runtime
        # gains the suspension classes and every observation point
        # in the codegen wraps its value. A program that never
        # mentions the stone compiles exactly as before.
        self.lazy_mode = self._uses_lazy(program)
        # The tensor (v1.13): a program that calls a tensor
        # builtin (unshadowed) compiles in tensor mode — the
        # runtime gains the __Tensor class and every operator /
        # index / condition point routes through tensor-aware
        # helpers. A program that never mentions the stone
        # compiles exactly as before.
        self.tensor_mode = self._uses_tensor(program)
        # The frontend (v1.21): a program that calls a dom_*
        # builtin (unshadowed) compiles in dom mode — the
        # runtime gains the DOM bridge. A program that never
        # mentions the stone compiles exactly as before.
        self.dom_mode = self._uses_dom(program)
        # The shed (v1.31): a program that calls an identity /
        # commons / money / discovery / halt / Genologos / sync
        # builtin (unshadowed) compiles in shed mode — the
        # runtime gains the whole trust layer (SHED_RUNTIME).
        # A program that never mentions the shed compiles
        # exactly as before.
        self.shed_mode = self._uses_shed(program)
        # The declared host bridge (SPEC §14): a program that
        # calls host_call (unshadowed) compiles in host mode —
        # the runtime gains __hostCall and the manifest the
        # compiler was given (Gen.host_manifest, set by main
        # from the same sidecar the checker reads) is embedded.
        # A program that never mentions the bridge compiles
        # exactly as before.
        self.host_mode = self._uses_host(program)
        self.hand_mode = self._uses_hand(program)
        self.bridge_mode = self._uses_bridge(program)
        self.host_manifest = None
        # Provably-numeric names (Buildable Item 2): a whole-program
        # provenance analysis for the `+` fast path — see
        # _numeric_names. Names not in this set keep the temp-guard
        # codegen byte-for-byte.
        self.num_names = self._numeric_names(program)
        # Temp scopes for the `+` fast path (Benchmark #3): each JS
        # scope (program body, each function) gets a stack entry; a
        # `+` node allocates two temps unique to that node within its
        # scope, declared with `let` at the top of that scope. Unique
        # per node + per invocation (JS locals are per-frame), so a
        # recursive call can never clobber a caller's pending operands.
        self._temp_scopes = []
        self._scope_seq = 0
        # WRITABILITY-006 item 6: name frames for the absence
        # literal. Each frame is one Eri function scope (the
        # program body, or one fn body): {"bound": names bound
        # SO FAR in compile order, "anywhere": names the body
        # binds anywhere in its own statements}. A ('var',
        # 'nothing') use compiles to the JS identifier when a
        # binding can be in force at the use (bound already in
        # this body, or bound anywhere in an enclosing body —
        # a closure reads it when called), and to null (the
        # literal) otherwise — the interpreter's rule, resolved
        # at the moment of use. See expr()'s "var" case.
        self._name_frames = []

    def _body_binds(self, stmts):
        """Names a statement list binds in its OWN scope:
        let / letmulti / fn names and for-vars, descending into
        if / loop / atomic / example / module bodies but NOT
        into nested fn bodies (their bindings are their own)."""
        names = set()
        def walk(ss):
            for s in ss:
                if not isinstance(s, tuple) or not s:
                    continue
                k = s[0]
                if k == "let":
                    names.add(s[1])
                elif k == "letmulti":
                    names.update(s[1])
                elif k == "fn":
                    names.add(s[1])
                elif k == "for":
                    names.add(s[1])
                    walk(s[3])
                elif k == "while":
                    walk(s[2])
                elif k == "if":
                    walk(s[2])
                    if s[3]:
                        walk(s[3])
                elif k == "atomic":
                    walk(s[1])
                elif k == "example":
                    walk(s[2])
                elif k == "module":
                    walk(s[3])
        walk(stmts)
        return names

    def _push_name_frame(self, stmts, params=()):
        self._name_frames.append({
            "bound": set(params),
            "anywhere": self._body_binds(stmts) | set(params),
        })

    def _pop_name_frame(self):
        self._name_frames.pop()

    def _push_scope(self):
        self._scope_seq += 1
        scope = {"id": self._scope_seq, "count": 0}
        self._temp_scopes.append(scope)
        return scope

    def _pop_scope(self):
        return self._temp_scopes.pop()

    def _temp(self):
        scope = self._temp_scopes[-1]
        n = scope["count"]
        scope["count"] = n + 1
        return f"__q{scope['id']}_{n}"

    @staticmethod
    def _temp_decl(scope):
        if scope["count"] == 0:
            return None
        names = ", ".join(f"__q{scope['id']}_{i}"
                          for i in range(scope["count"]))
        return f"let {names};"

    def _parallel_expr(self, e):
        """Structured concurrency (SPEC §13), compiled. JS is
        single-threaded, so the branches run sequentially in
        declared order inside one IIFE — a conforming
        implementation of the semantics: __parallelBegin seals
        the entry receipt with the budget partitions,
        __spend/__tensorCharge judge each branch against its
        partition while __branchCtx stands, receipts seal in
        declared order as the branches run, and __parallelJoin
        seals the join. A branch's `return` is the branch's
        result (a real return in the sync closure; the
        __eri_return throw in the async one, caught by the
        wrapper exactly as in a compiled function). Constructs
        refused in a branch are refused HERE, at compile time,
        by name — the interpreter refuses the same names at
        block entry (its lexical pre-check) and at runtime."""
        import eri3 as _eri3
        branches = e[1]
        for i, b in enumerate(branches, 1):
            off = _eri3._parallel_branch_offence(b)
            if off is not None:
                name, reason = off
                if name == "grant":
                    raise ValueError(
                        "GRANT BROKEN: 'grant' belongs at the "
                        f"top level of the program — a grant "
                        f"inside branch {i} of a parallel block "
                        f"grants nothing")
                raise ValueError(
                    f"PARALLEL REFUSED: '{name}' cannot run "
                    f"inside branch {i} of a parallel block — "
                    f"{reason}")
        n = len(branches)
        lines = [f"const __pshares = __parallelBegin({n});",
                 "const __pres = [];"]
        for i, b in enumerate(branches, 1):
            body = []
            for x in b:
                body += self.stmt(x, 0, ("branch", None))
            body_s = "\n".join(body)
            if self.sync:
                closure = f"(() => {{\n{body_s}\nreturn null;\n}})()"
            else:
                closure = (f"(await (async () => {{ "
                           f"let __result = null; try {{\n{body_s}\n"
                           f"}} catch (__e) {{ if (__e && typeof "
                           f"__e === \"object\" && \"__eri_return\" "
                           f"in __e) {{ __result = "
                           f"__e.__eri_return; }} else {{ throw "
                           f"__e; }} }} return __result; }})())")
            lines.append(
                f"try {{ __parallelBranch(__pshares, {i}); "
                f"__pres.push({closure}); __parallelMerge(); }} "
                f"catch (__pe) {{ __parallelFault(__pe, {i}); }}")
        lines.append(f"__parallelJoin({n});")
        lines.append("return __pres;")
        inner = "\n".join(lines)
        if self.sync:
            return f"((() => {{\n{inner}\n}})())"
        return f"(await (async () => {{\n{inner}\n}})())"

    def _needs_async(self, node):
        """True if any call under `node` might return a promise.

        Synchronous, provably: calls to sync builtins (everything in
        BUILTINS_JS except fetch) and calls by name to user functions
        declared in this program (they compile sync iff the whole
        program does). Anything else — fetch, an unknown name (could
        hold an async function value), a computed callee — is treated
        as async. When in doubt, async.
        """
        if isinstance(node, tuple):
            if node and node[0] == "call":
                callee = node[1]
                if callee[0] == "var" and callee[1] in self.user_fns:
                    # A user function shadows a builtin of the same
                    # name — the interpreter resolves it the same way
                    # (a builtin fires only when the name is not
                    # defined in the environment). User fns are sync
                    # iff the whole program is.
                    pass
                elif callee[0] == "var" and callee[1] in BUILTINS_JS:
                    if BUILTINS_JS[callee[1]] in ASYNC_BUILTINS:
                        return True
                else:
                    return True
            return any(self._needs_async(x) for x in node)
        if isinstance(node, list):
            return any(self._needs_async(x) for x in node)
        return False

    WATCH_BUILTINS = {"probe", "stat_file", "alert"}
    SERVE_BUILTINS = {"serve"}
    NETWORK_BUILTINS = {"http_fetch", "ws_exchange",
                        "ws_connect", "ws_send", "ws_receive",
                        "ws_close"}

    def _uses_network(self, node):
        """True if the program calls http_fetch (stone #32),
        not shadowed by a user function of the same name. The
        interpreter carries the stone; the compiled runtime
        refuses it (see compile())."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in self.NETWORK_BUILTINS \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_network(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_network(x) for x in node)
        return False

    def _uses_serve(self, node):
        """True if the program calls serve (stone #29), not
        shadowed by a user function of the same name. The
        interpreter carries the server; the compiled runtime
        refuses it (see compile())."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in self.SERVE_BUILTINS \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_serve(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_serve(x) for x in node)
        return False

    def _uses_watch(self, node):
        """True if the program uses the Watch (v1.12): probe,
        stat_file or alert, not shadowed by a user function of
        the same name. The interpreter carries that stone; the
        compiled runtime does not (see compile())."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in self.WATCH_BUILTINS \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_watch(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_watch(x) for x in node)
        return False

    def _uses_lazy(self, node):
        """True if the program mentions render-on-observation: a
        `lazy` node anywhere, or a call to the tabulate builtin
        (a user function of that name shadows it, as everywhere)."""
        if isinstance(node, tuple):
            if node and node[0] == "lazy":
                return True
            if node and node[0] == "call" and len(node) >= 2 \
                    and node[1] == ("var", "tabulate") \
                    and "tabulate" not in self.user_fns:
                return True
            return any(self._uses_lazy(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_lazy(x) for x in node)
        return False

    TENSOR_BUILTINS = {"tensor", "zeros", "ones", "eye",
                       "tensor_range", "dot", "matmul",
                       "matmul_fast",
                       "conv1d", "conv2d", "fft", "ifft",
                       "rfft", "tslice", "tstack", "trand",
                       "tsolve", "tdet", "tinv",
                       "relu", "sigmoid", "tanh", "softmax",
                       "matvec",
                       "tlog", "cross_entropy", "tmse",
                       "gradients", "sgd_step", "adam_state",
                       "adam_step",
                       "tsave", "tload",
                       "transpose", "reshape", "tsum", "tmean",
                       "tshape", "tsize", "tat", "tset", "tlist"}

    DOM_BUILTINS = {"dom_declare", "dom_on", "dom_fire",
                    "dom_text", "dom_set_text", "dom_value",
                    "dom_set_value", "dom_show", "dom_hide",
                    "dom_add_class", "dom_remove_class",
                    "dom_has_class"}

    def _uses_dom(self, node):
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in self.DOM_BUILTINS \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_dom(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_dom(x) for x in node)
        return False

    SHED_BUILTINS = {"my_key", "fingerprint", "sign",
                     "verify_claim", "claim", "read_claims",
                     "endorse", "dispute", "read_verdicts", "trust",
                     "list_service", "unlist", "discover",
                     "directory", "halt", "transfer", "issue",
                     "balance", "balance_of", "deal_offer",
                     "deal_accept", "deal_deliver", "deal_release",
                     "deal_refund", "deal_deliver_template",
                     "deal_expire", "deal_dispute", "deal_resolve",
                     "succession_grant", "succession_claim",
                     "succession_revoke", "succession_contest",
                     "succession_withdraw", "succession_reaffirm",
                     "succession_recover", "succession_status",
                     "identity_revoke", "identity_revoked",
                     "deal_status", "read_deals", "now",
                     "scatter", "assemble", "sync"}

    def _uses_shed(self, node):
        """True if the program calls a shed builtin (identity,
        commons, money, the Deal, discovery, halt, Genologos,
        sync), not shadowed by a user function of the same
        name. The builtins are born only through those calls,
        so the call is the whole detection."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in self.SHED_BUILTINS \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_shed(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_shed(x) for x in node)
        return False

    def _uses_host(self, node):
        """True if the program calls host_call, not shadowed
        by a user function of the same name (SPEC §14)."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] == "host_call" \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_host(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_host(x) for x in node)
        return False

    def _uses_hand(self, node):
        """True if the program calls hand_run/hand_spawn, not shadowed.
        Session verbs and 'session' declarations count too (SPEC
        §20): their compiled form is the by-name refusal, which
        lives in the same runtime block."""
        if isinstance(node, tuple):
            if node and node[0] in ("session", "hand"):
                # a 'hand' DECLARATION counts too: its compiled
                # form calls __handDeclare from this same block
                # (a declare-only program crashed the 2.5 JS
                # build with "__handDeclare is not defined" —
                # found by the credibility program's item-4
                # parity test, fixed here)
                return True
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in ("hand_run", "hand_spawn",
                                       "session_open", "session_send",
                                       "session_close") \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_hand(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_hand(x) for x in node)
        return False

    def _uses_bridge(self, node):
        """True if the program calls bridge_run, not shadowed.
        A 'bridge' declaration counts too — its compiled form
        calls __bridgeDeclare from the same runtime block."""
        if isinstance(node, tuple):
            if node and node[0] == "bridge":
                return True
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] == "bridge_run" \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_bridge(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_bridge(x) for x in node)
        return False

    def _uses_tensor(self, node):
        """True if the program calls a tensor builtin, not
        shadowed by a user function of the same name. Tensors
        are born only through those builtins, so the call is
        the whole detection."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) >= 2 \
                    and isinstance(node[1], tuple) \
                    and node[1][0] == "var" \
                    and node[1][1] in self.TENSOR_BUILTINS \
                    and node[1][1] not in self.user_fns:
                return True
            return any(self._uses_tensor(x) for x in node)
        if isinstance(node, list):
            return any(self._uses_tensor(x) for x in node)
        return False

    def _cond(self, js):
        """A condition position — if / while / check / a vow.
        Truthiness is an observation (the interpreter's truthy()),
        so in lazy mode the value is observed before JS judges
        it; in tensor mode __truthy also knows a tensor's truth
        (non-empty), which raw JS object truthiness would get
        wrong for an empty tensor. Otherwise the raw JS
        truthiness stands, as before."""
        if self.lazy_mode or self.tensor_mode:
            return f"__truthy({js})"
        return js

    def _pure(self, node):
        """True if an expression is side-effect free and deterministic:
        literals, names, indexing, record/list literals, unary and
        binary combinations of the same. Calls and shape construction
        are impure (calls may do anything; making a shape receipts)."""
        kind = node[0]
        if kind in ("num", "str", "bool", "var"):
            return True
        if kind == "list":
            return all(self._pure(x) for x in node[1])
        if kind == "record":
            return all(self._pure(v) for _, v in node[1])
        if kind == "index":
            return self._pure(node[1]) and self._pure(node[2])
        if kind in ("neg", "not"):
            return self._pure(node[1])
        if kind == "binop":
            return self._pure(node[2]) and self._pure(node[3])
        return False

    def _expr_num(self, e, num, self_name=None):
        """Is expression e provably a number, given the set `num`
        of provably-numeric names? Conservative by construction:
        only literals, proven names, len()/to_number() (unshadowed,
        never let-bound), unary -, and + - * / % over proven
        operands qualify. Calls to user functions, field/index
        reads, and everything else do not."""
        if not isinstance(e, tuple) or not e:
            return False
        k = e[0]
        if k == "num":
            return True
        if k == "var":
            return e[1] in num or e[1] == self_name
        if k == "neg":
            return self._expr_num(e[1], num, self_name)
        if k == "binop":
            return (e[1] in ("+", "-", "*", "/", "%")
                    and self._expr_num(e[2], num, self_name)
                    and self._expr_num(e[3], num, self_name))
        if k == "call":
            c = e[1]
            return (isinstance(c, tuple) and c[0] == "var"
                    and c[1] in ("len", "to_number")
                    and c[1] not in self.user_fns
                    and c[1] not in self._num_bindings)
        return False

    def _expr_jsnum(self, e):
        # Credibility program (2026-12-24): this predicate formerly
        # licensed a raw JS `+` for provably numeric operands. That
        # is not Eri's integer semantics once a result can cross
        # 2^53, so the raw fast path is retired; __add is exact.
        return False
    def _expr_jsnum_retired(self, e):
        """Is the COMPILED form of e guaranteed to yield a JS
        number (or fault trying)? A different, complementary
        notion to _expr_num: in the plain (non-tensor, non-lazy)
        codegen, `-` and `*` emit raw JS operators, `/` emits
        __div and `%` emits __mod — all of which produce a JS
        number for any inputs — and unary `-` likewise. A `+`
        node yields a number when both its operands do (the
        guard would take its native branch, and __add on two
        numbers is numeric +). User calls, index reads and
        everything else can yield anything, so they do not
        qualify — except a var proven numeric by
        _numeric_names. Used only for the `+` fast path: when
        both operands are JSNUM, plain (l + r) is exactly what
        the temp-guard would compute, with each operand still
        evaluated exactly once, left to right."""
        if not isinstance(e, tuple) or not e:
            return False
        k = e[0]
        if k == "num":
            return True
        if k == "var":
            return e[1] in self.num_names
        if k == "neg":
            return True
        if k == "binop":
            if e[1] in ("-", "*", "/", "%"):
                return True
            if e[1] == "+":
                return self._expr_jsnum(e[2]) and \
                    self._expr_jsnum(e[3])
            return False
        if k == "call":
            c = e[1]
            return (isinstance(c, tuple) and c[0] == "var"
                    and c[1] in ("len", "to_number")
                    and c[1] not in self.user_fns
                    and c[1] not in self._num_bindings)
        return False

    def _numeric_names(self, program):
        """Whole-program numeric provenance for `+` (Buildable
        Item 2). A name is provably numeric only if EVERY binding
        of that name anywhere in the program (let or plain
        assignment, any scope — the walk is scope-blind, which
        only ever loses the optimization, never gains it
        unsoundly) is a provably-numeric expression, and the name
        is never a function name, a parameter, or a loop variable.
        Phase 1 is a plain fixpoint; phase 2 additionally admits
        the inductive case (a counter: `state = state * 48271 %
        ...`) where a name has at least one unconditionally
        numeric binding and every other binding is numeric
        assuming the name itself is — sound by induction over
        binding executions, since Eri faults on assignment to an
        unbound name, so a self-referential binding can only run
        after some binding of the name has run."""
        bindings = {}
        poison = set()

        def walk(node):
            if isinstance(node, tuple):
                if node and node[0] == "let" and len(node) >= 3 \
                        and isinstance(node[1], str):
                    bindings.setdefault(node[1], []).append(node[2])
                elif node and node[0] == "settarget" \
                        and len(node) >= 3:
                    t = node[1]
                    if isinstance(t, tuple) and t and t[0] == "var":
                        bindings.setdefault(t[1], []).append(node[2])
                elif node and node[0] == "for" and len(node) >= 4 \
                        and isinstance(node[1], str):
                    poison.add(node[1])
                elif node and node[0] == "fn" and len(node) >= 6:
                    poison.add(node[1])
                    for p in node[2]:
                        poison.add(p)
                for x in node:
                    walk(x)
            elif isinstance(node, list):
                for x in node:
                    walk(x)

        walk(program)
        self._num_bindings = bindings
        num = set()
        changed = True
        while changed:
            changed = False
            for name, exprs in bindings.items():
                if name in poison or name in num:
                    continue
                if all(self._expr_num(x, num) for x in exprs):
                    num.add(name)
                    changed = True
        changed = True
        while changed:
            changed = False
            for name, exprs in bindings.items():
                if name in poison or name in num:
                    continue
                if any(self._expr_num(x, num) for x in exprs) and \
                        all(self._expr_num(x, num, self_name=name)
                            for x in exprs):
                    num.add(name)
                    changed = True
        return num

    def _collect_fns(self, stmts):
        for s in stmts:
            if s[0] == "fn":
                self.user_fns.add(s[1])
                self._collect_fns(s[5])
            elif s[0] == "if":
                self._collect_fns(s[2])
                if s[3]:
                    self._collect_fns(s[3])
            elif s[0] in ("while", "example"):
                self._collect_fns(s[2])
            elif s[0] == "for":
                self._collect_fns(s[3])
            elif s[0] == "module":
                # imported module (v1.8): definitions and example
                # bodies may both declare functions
                self._collect_fns(s[3])
                self._collect_fns(s[4])

    # ---------------- expressions ----------------
    def expr(self, e, rename=None):
        rename = rename or {}
        kind = e[0]
        if kind == "num":
            if isinstance(e[1], int) and abs(e[1]) > 9007199254740991:
                return f"{e[1]}n"
            return repr(e[1])
        if kind == "str":
            return json.dumps(e[1])
        if kind == "bool":
            return "true" if e[1] else "false"
        if kind == "var":
            if e[1] == "nothing" and e[1] not in rename \
                    and self._name_frames:
                # WRITABILITY-006 item 6: the absence literal.
                # Bound already in this body, or bound anywhere
                # in an enclosing body (a closure's read happens
                # at call time): the variable. Otherwise the
                # literal — including a use that precedes this
                # body's own later binding, which the interpreter
                # also reads as the literal at that moment.
                cur = self._name_frames[-1]
                if "nothing" in cur["bound"] or any(
                        "nothing" in f["anywhere"]
                        for f in self._name_frames[:-1]):
                    return "nothing"
                return "null"
            return rename.get(e[1], e[1])
        if kind == "list":
            return "[" + ", ".join(self.expr(x, rename) for x in e[1]) + "]"
        if kind == "record":
            return "{" + ", ".join(
                f"{json.dumps(k)}: {self.expr(v, rename)}"
                for k, v in e[1]) + "}"
        if kind == "shape_make":
            inner = ", ".join(
                f"{json.dumps(k)}: {self.expr(v, rename)}"
                for k, v in e[2])
            return f"__makeShape({json.dumps(e[1])}, {{{inner}}})"
        if kind == "index":
            if self.tensor_mode:
                # __tIdx: a tensor row (or element), anything
                # else plain indexing; a lazy container/index
                # renders first, as the interpreter observes it
                obj = self.expr(e[1], rename)
                idx = self.expr(e[2], rename)
                if self.lazy_mode:
                    obj = f"__force({obj})"
                    idx = f"__force({idx})"
                return f"__tIdx({obj}, {idx})"
            if self.lazy_mode:
                # indexing is an observation: __idx forces the
                # container and the index and renders a lazy
                # sequence's prefix through its own protocol
                return (f"__idx({self.expr(e[1], rename)}, "
                        f"{self.expr(e[2], rename)})")
            return (f"__idx({self.expr(e[1], rename)}, "
                    f"{self.expr(e[2], rename)})")
        if kind == "neg":
            if self.tensor_mode:
                inner = self.expr(e[1], rename)
                if self.lazy_mode:
                    inner = f"__obs({inner})"
                return f"__tNeg({inner})"
            if self.lazy_mode:
                return f"__neg(__obs({self.expr(e[1], rename)}))"
            return f"__neg({self.expr(e[1], rename)})"
        if kind == "not":
            if self.lazy_mode or self.tensor_mode:
                return f"!(__truthy({self.expr(e[1], rename)}))"
            return f"!({self.expr(e[1], rename)})"
        if kind == "binop":
            op = e[1]
            if self.tensor_mode:
                # Whole-tensor operators: operands land in temps
                # (evaluated once, left to right; rendered first
                # in lazy mode, as the interpreter observes
                # them), then the tensor-aware helper judges the
                # shapes. Non-tensor operands fall through to
                # the ordinary semantics inside the helpers.
                l = self.expr(e[2], rename)
                r = self.expr(e[3], rename)
                if op in ("and", "or"):
                    js_op = "&&" if op == "and" else "||"
                    return (f"(__truthy({l}) {js_op} "
                            f"__truthy({r}))")
                ta = self._temp()
                tb = self._temp()
                render = (f"{ta} = __obs({ta}), {tb} = __obs({tb}), "
                          if self.lazy_mode else "")
                if op in ("+", "-", "*", "/"):
                    rhs = f"__tBinop({json.dumps(op)}, {ta}, {tb})"
                elif op == "%":
                    rhs = f"__tMod({ta}, {tb})"
                elif op == "//":
                    # __floordiv itself faults a tensor operand
                    # with the interpreter's tensor words
                    rhs = f"__floordiv({ta}, {tb})"
                elif op == "==":
                    rhs = f"__tEq({ta}, {tb})"
                elif op == "!=":
                    rhs = f"!__tEq({ta}, {tb})"
                else:
                    rhs = f"__tCmp({json.dumps(op)}, {ta}, {tb})"
                return (f"(({ta} = ({l}), {tb} = ({r}), "
                        f"{render}{rhs}))")
            if self.lazy_mode:
                # Comparison and arithmetic are observations, and
                # the interpreter evaluates BOTH operands before it
                # renders either — so the operands land in temps
                # first (the `+` fast path's own discipline), then
                # __obs renders them, then the operator applies.
                # and/or judge truthiness instead, short-circuiting
                # exactly as the interpreter's truthy() chain does.
                l = self.expr(e[2], rename)
                r = self.expr(e[3], rename)
                if op in ("and", "or"):
                    js_op = "&&" if op == "and" else "||"
                    return (f"(__truthy({l}) {js_op} "
                            f"__truthy({r}))")
                ta = self._temp()
                tb = self._temp()
                if op == "+":
                    rhs = (f"(typeof {ta} === \"number\" && "
                           f"typeof {tb} === \"number\") ? "
                           f"({ta} + {tb}) : __add({ta}, {tb})")
                elif op == "==":
                    rhs = f"__eq({ta}, {tb})"
                elif op == "!=":
                    rhs = f"!__eq({ta}, {tb})"
                elif op == "-":
                    rhs = f"__sub({ta}, {tb})"
                elif op == "*":
                    rhs = f"__mul({ta}, {tb})"
                elif op == "/":
                    rhs = f"__div({ta}, {tb})"
                elif op == "%":
                    rhs = f"__mod({ta}, {tb})"
                elif op == "//":
                    rhs = f"__floordiv({ta}, {tb})"
                elif op in ("<", "<=", ">", ">="):
                    rhs = f"__cmp({json.dumps(op)}, {ta}, {tb})"
                else:
                    rhs = f"({ta} {op} {tb})"
                return (f"(({ta} = ({l}), {tb} = ({r}), "
                        f"{ta} = __obs({ta}), {tb} = __obs({tb}), "
                        f"{rhs}))")
            l = self.expr(e[2], rename)
            r = self.expr(e[3], rename)
            if op == "+":
                # Provably-numeric operands (Buildable Item 2): when
                # both operands are guaranteed to yield JS numbers
                # (_expr_jsnum — Eri-level provenance via
                # _numeric_names, plus the operator-level fact
                # that compiled - * / % and unary - always yield
                # numbers), native + IS what the guard would
                # compute for those values — emit it directly,
                # each operand once, no temps, no typeof guard.
                # Any doubt keeps the temp-guard path below,
                # byte-for-byte.
                if self._expr_jsnum(e[2]) and \
                        self._expr_jsnum(e[3]):
                    return f"({l} + {r})"
                # Temp-guarded fast path (Benchmark #3). The #2 inline
                # guard duplicated each operand's text up to three
                # times, so a chain of `+` blew up exponentially (a
                # four-part string concat in tipsplit.ola compiled to
                # a ~30 KB expression) and impure operands (calls) had
                # to fall back to __add entirely. Now each operand is
                # evaluated exactly once, left to right, into a temp
                # unique to this node in this scope; two numbers take
                # native +, everything else takes __add with the same
                # values __add would have received. Semantics are the
                # interpreter's either way — only the dispatch cost
                # and the code size changed.
                ta = self._temp()
                tb = self._temp()
                return (f"(({ta} = ({l}), {tb} = ({r}), "
                        f"__add({ta}, {tb})))")
            if op == "==":
                return f"__eq({l}, {r})"
            if op == "!=":
                return f"!__eq({l}, {r})"
            if op == "-":
                return f"__sub({l}, {r})"
            if op == "*":
                return f"__mul({l}, {r})"
            if op in ("<", "<=", ">", ">="):
                return f"__cmp({json.dumps(op)}, {l}, {r})"
            if op == "/":
                # Route through __div so a zero divisor faults
                # ARITHMETIC FAULT, as the interpreter does
                # (conformance fix D-divzero; raw JS would give inf).
                return f"__div({l}, {r})"
            if op == "%":
                return f"__mod({l}, {r})"
            if op == "//":
                # Route through __floordiv: floor semantics,
                # exact on big integers, named faults — the
                # verbatim operator would begin a JS comment
                return f"__floordiv({l}, {r})"
            js_op = {"and": "&&", "or": "||"}.get(op, op)
            return f"({l} {js_op} {r})"
        if kind == "lazy":
            # Render-on-observation, compiled (v1.11): the promise
            # is a __Lazy holding a thunk over the deferred
            # expression — an ordinary JS closure, so the names
            # inside it resolve at render time, in this scope, as
            # they stand then, under the grants and budgets then
            # in force: the interpreter's rule, carried by the
            # closure. The label is unparse of the same AST the
            # interpreter holds, so the render receipt the thunk
            # seals on completion — and therefore the chain head —
            # is byte-identical to the interpreter's.
            inner = self.expr(e[1], rename)
            return (f"new __Lazy(() => ({inner}), "
                    f"{json.dumps(unparse(e[1]))})")
        if kind == "parallel":
            return self._parallel_expr(e)
        if kind == "call":
            callee, args = e[1], e[2]
            arg_s = ", ".join(self.expr(a, rename) for a in args)
            if callee[0] == "var" and callee[1] in self.user_fns:
                # User functions shadow builtins of the same name —
                # the interpreter fires a builtin only when the name
                # is not defined in the environment. (The tipsplit
                # bug: a user fn `split` compiled to the string
                # builtin __split, so split(10140, 4) returned
                # ["101", "0"] instead of 2535.)
                if self.sync:
                    return f"{callee[1]}({arg_s})"
                return f"(await {callee[1]}({arg_s}))"
            if callee[0] == "var" and callee[1] in BUILTINS_JS:
                js = BUILTINS_JS[callee[1]]
                if self.lazy_mode:
                    # Builtins are strict (the interpreter forces
                    # their arguments): a scalar lazy argument
                    # renders on its way in; a lazy sequence passes
                    # through and is consumed by its own protocol.
                    js = LAZY_BUILTINS_JS.get(callee[1], js)
                    arg_s = ", ".join(
                        f"__force({self.expr(a, rename)})"
                        for a in args)
                call = f"{js}({arg_s})"
                return f"(await {call})" if js in ASYNC_BUILTINS else call
            if self.sync:
                # Detector proved every callee here is a sync user fn.
                return f"{callee[1]}({arg_s})"
            if callee[0] == "var":
                return f"(await {callee[1]}({arg_s}))"
            return f"(await ({self.expr(callee, rename)})({arg_s}))"
        raise ValueError(f"cannot compile expression {e!r}")

    # ---------------- statements ----------------
    def stmt(self, s, ind, fn_ctx):
        pad = "  " * ind
        kind = s[0]
        out = []
        if kind == "shape":
            parts = []
            for fname, rule, where in s[2]:
                if where is not None:
                    w = self.expr(where)
                    if self.lazy_mode:
                        # the where rule's truth is an observation
                        w = f"__truthy({w})"
                    parts.append(f"{json.dumps(fname)}: {{ rule: "
                                 f"{json.dumps(rule)}, where: "
                                 f"({fname}) => {w} }}")
                else:
                    parts.append(f"{json.dumps(fname)}: {{ rule: "
                                 f"{json.dumps(rule)} }}")
            out.append(f"{pad}__defShape({json.dumps(s[1])}, "
                       f"{{ {', '.join(parts)} }});")
        elif kind == "let":
            out.append(f"{pad}let {s[1]} = {self.expr(s[2])};")
            if self._name_frames:
                self._name_frames[-1]["bound"].add(s[1])
        elif kind == "settarget":
            if s[1][0] == "index":
                # the interpreter evaluates the value first,
                # then the container, then the index — land the
                # value in a temp so JS's own assignment order
                # cannot reorder observable effects (the tensor
                # stone's construction receipts made this
                # visible)
                tv = self._temp()
                out.append(f"{pad}{tv} = {self.expr(s[2])};")
                if self.tensor_mode:
                    obj = self.expr(s[1][1])
                    idx = self.expr(s[1][2])
                    if self.lazy_mode:
                        obj = f"__force({obj})"
                        idx = f"__force({idx})"
                    out.append(f"{pad}__tSetIdx({obj}, {idx}, {tv});")
                elif self.lazy_mode:
                    # writing through a container observes the
                    # container and the index (the value written
                    # stays as it is — a promise is stored as one)
                    out.append(f"{pad}__setIdx({self.expr(s[1][1])}, "
                               f"{self.expr(s[1][2])}, {tv});")
                else:
                    out.append(f"{pad}__setIdx({self.expr(s[1][1])}, "
                               f"{self.expr(s[1][2])}, {tv});")
            else:
                out.append(f"{pad}{self.expr(s[1])} = "
                           f"{self.expr(s[2])};")
        elif kind == "grant":
            for name in s[1]:
                out.append(f"{pad}GRANTS.add({json.dumps(name)});")
        elif kind == "hand":
            out.append(f"{pad}__handDeclare({json.dumps(s[1])}, "
                       f"{self.expr(s[2])});")
        elif kind == "session":
            # Testified sessions (SPEC §20) are refused by name
            # in the compiled backend: the declaration compiles
            # to the refusal at its own position.
            out.append(f"{pad}__sessionDeclare({json.dumps(s[1])}, "
                       f"{self.expr(s[2])});")
        elif kind == "bridge":
            if s[1] == "engine":
                out.append(f"{pad}__bridgeDeclareEngine("
                           f"{self.expr(s[2])}, {self.expr(s[3])});")
            else:
                out.append(f"{pad}__bridgeDeclare({json.dumps(s[1])}, "
                           f"{self.expr(s[2])});")
        elif kind == "budget":
            # v1.24: a budget is judged at declaration in the
            # interpreter; the compiled form judges it the
            # same way, in the same words
            out.append(f"{pad}__budgets[{json.dumps(s[1])}] = "
                       f"__budgetVal({json.dumps(s[1])}, "
                       f"{self.expr(s[2])});")
        elif kind == "retain":
            # testimony retention (the Rollback stone, v1.23)
            # is the interpreter's discipline: it governs a
            # serving run's chain on disk, and a compiled run
            # is one-shot — it seals its whole chain at the
            # end, as it always has. The declaration is
            # accepted and noted, never silently dropped.
            out.append(f"{pad}__retainVal({self.expr(s[1])}, "
                       f"{self.expr(s[2])}); /* retain rule judged "
                       f"identically; segmentation itself is the "
                       f"interpreter's discipline (v1.23) — "
                       f"compiled runs are one-shot */")
        elif kind == "atomic":
            # All-or-nothing across money and files, the interpreter's
            # semantics: a failure inside restores the spent counters
            # and every noted file, receipts the rollback itself, and
            # re-raises. A return out of the block is NOT a failure —
            # the interpreter's ReturnSignal propagates with no
            # rollback and no receipt — so the async path's return
            # object is rethrown untouched (and on the sync path a
            # real return simply leaves, exactly as there).
            out.append(f"{pad}__atomicPush();")
            out.append(f"{pad}try {{")
            for x in s[1]:
                out += self.stmt(x, ind + 1, fn_ctx)
            out.append(f"{pad}  __atomicCommit();")
            out.append(f"{pad}}} catch (__ae) {{")
            out.append(f"{pad}  if (__ae && typeof __ae === \"object\" "
                       f"&& \"__eri_return\" in __ae) throw __ae;")
            out.append(f"{pad}  __atomicRollback();")
            out.append(f"{pad}  throw __ae;")
            out.append(f"{pad}}}")
        elif kind == "print":
            # __print, not console.log: every printed line feeds
            # the run's output commitment (REPAIR-001) in
            # emission order, exactly as the interpreter's
            # _note_output feeds its hash at the print statement
            out.append(f"{pad}__print(__fmt({self.expr(s[1])}));")
        elif kind == "check":
            out.append(f"{pad}if (!({self._cond(self.expr(s[1]))})) "
                       f"throw new Error("
                       f"{json.dumps('CHECK FAILED: (' + unparse(s[1]) + ')')});")
            out.append(f"{pad}__checks++;")
        elif kind == "example":
            out.append(f"{pad}if (__CHECK) {{")
            out.append(f"{pad}  __examples++;")
            for x in s[2]:
                out += self.stmt(x, ind + 1, fn_ctx)
            out.append(f"{pad}}}")
        elif kind == "return":
            v = self.expr(s[1]) if s[1] is not None else "null"
            if self.sync and fn_ctx is not None:
                # A real JS return. (The async path keeps its original
                # throw-an-object return, byte for byte; in sync code
                # that throw/catch per call costs more than the async
                # tax it replaced — measured, Benchmark #2.) With an
                # ensures vow, the check runs here, exactly once per
                # exit, with the same message and receipt as before.
                name, ens = fn_ctx
                if ens is None:
                    out.append(f"{pad}return {v};")
                else:
                    ens_js = self.expr(ens, rename={"result": "__result"})
                    msg = (f"VOW BROKEN in {name}(): ensures failed — "
                           f"({unparse(ens)}) with result=")
                    out.append(f"{pad}{{ __result = {v};")
                    out.append(f"{pad}  if (!({self._cond(ens_js)})) "
                               f"throw new Error("
                               f"{json.dumps(msg)} + __fmt(__result));")
                    out.append(f"{pad}  __receipt(\"vow\", "
                               f"{json.dumps(name + ' ensures held')});")
                    out.append(f"{pad}  return __result; }}")
            else:
                out.append(f"{pad}throw {{ __eri_return: {v} }};")
        elif kind == "if":
            out.append(f"{pad}if ({self._cond(self.expr(s[1]))}) {{")
            for x in s[2]:
                out += self.stmt(x, ind + 1, fn_ctx)
            if s[3] is not None:
                out.append(f"{pad}}} else {{")
                for x in s[3]:
                    out += self.stmt(x, ind + 1, fn_ctx)
            out.append(f"{pad}}}")
        elif kind == "while":
            out.append(f"{pad}while ({self._cond(self.expr(s[1]))}) {{")
            for x in s[2]:
                out += self.stmt(x, ind + 1, fn_ctx)
            out.append(f"{pad}}}")
        elif kind == "for":
            if self.tensor_mode:
                # __tIter refuses a tensor by name (tensors
                # move whole) and passes every other iterable
                # through; a lazy iterable renders first
                seq = self.expr(s[2])
                if self.lazy_mode:
                    seq = f"__force({seq})"
                out.append(f"{pad}for (let {s[1]} of "
                           f"__tIter({seq})) {{")
            elif self.lazy_mode:
                # iterating is an observation: a lazy iterable
                # renders; a lazy sequence iterates by its own
                # protocol, one element rendering as the loop
                # reaches it
                out.append(f"{pad}for (let {s[1]} of "
                           f"__iter({self.expr(s[2])})) {{")
            else:
                out.append(f"{pad}for (let {s[1]} of "
                           f"({self.expr(s[2])})) {{")
            if self._name_frames:
                self._name_frames[-1]["bound"].add(s[1])
            for x in s[3]:
                out += self.stmt(x, ind + 1, fn_ctx)
            out.append(f"{pad}}}")
        elif kind == "break":
            # WRITABILITY-006 item 1: JS loops are real loops on
            # both codegen paths, so loop control is native.
            out.append(f"{pad}break;")
        elif kind == "continue":
            out.append(f"{pad}continue;")
        elif kind == "module":
            # Imported module (v1.8): its definitions are emitted
            # here, then its examples run UNCONDITIONALLY — a module
            # proves itself at import in compiled code exactly as in
            # the interpreter, at the same point in the program, so
            # the receipt chains agree entry for entry. (Ordinary
            # examples above wait for check mode; a module's do not,
            # because importing is itself the act being proven.)
            for d in s[3]:
                out += self.stmt(d, ind, fn_ctx)
            if s[4]:
                _mod_detail = (
                    f"module '{s[2]}' imported: its {len(s[4])} "
                    f"example(s) execute at import under the "
                    f"importing program's grants")
                out.append(f"{pad}__receipt(\"module\", "
                           f"{json.dumps(_mod_detail)});")
            for e in s[4]:
                out.append(f"{pad}__examples++;")
                for x in e[2]:
                    out += self.stmt(x, ind, fn_ctx)
        elif kind == "expr":
            out.append(f"{pad}{self.expr(s[1])};")
        elif kind == "fn":
            name, params, req, ens, body = s[1], s[2], s[3], s[4], s[5]
            kw = "" if self.sync else "async "
            if self._name_frames:
                self._name_frames[-1]["bound"].add(name)
            scope = self._push_scope()
            self._push_name_frame(body, params)
            out.append(f"{pad}{kw}function {name}({', '.join(params)}) {{")
            if req is not None:
                given = " + \", \" + ".join(
                    f"{json.dumps(p + '=') } + __fmt({p})" for p in params)
                msg = (f"VOW BROKEN in {name}(): requires failed — "
                       f"({unparse(req)}) with ")
                out.append(f"{pad}  if (!({self._cond(self.expr(req))})) "
                           f"throw new Error("
                           f"{json.dumps(msg)} + {given});")
                out.append(f"{pad}  __receipt(\"vow\", {json.dumps(name + ' requires held')});")
            if self.sync:
                if ens is not None:
                    out.append(f"{pad}  let __result = null;")
                for x in body:
                    out += self.stmt(x, ind + 1, (name, ens))
            else:
                out.append(f"{pad}  let __result = null;")
                out.append(f"{pad}  try {{")
                for x in body:
                    out += self.stmt(x, ind + 2, (name, ens))
                out.append(f"{pad}  }} catch (__e) {{")
                out.append(f"{pad}    if (__e && typeof __e === \"object\" && "
                           f"\"__eri_return\" in __e) {{ __result = __e.__eri_return; }} "
                           f"else {{ throw __e; }}")
                out.append(f"{pad}  }}")
            if ens is not None:
                ens_js = self.expr(ens, rename={"result": "__result"})
                msg = (f"VOW BROKEN in {name}(): ensures failed — "
                       f"({unparse(ens)}) with result=")
                out.append(f"{pad}  if (!({self._cond(ens_js)})) "
                           f"throw new Error("
                           f"{json.dumps(msg)} + __fmt(__result));")
                out.append(f"{pad}  __receipt(\"vow\", {json.dumps(name + ' ensures held')});")
            if self.sync and ens is None:
                out.append(f"{pad}  return null;")
            else:
                out.append(f"{pad}  return __result;")
            decl = self._temp_decl(scope)
            if decl:
                out.insert(1, f"{pad}  {decl}")
            out.insert(1, f"{pad}  __enterCall();")
            out.insert(2, f"{pad}  try {{")
            out.append(f"{pad}  }} finally {{ __exitCall(); }}")
            self._pop_scope()
            self._pop_name_frame()
            out.append(f"{pad}}}")
        else:
            raise ValueError(f"cannot compile statement {s!r}")
        return out

    def compile(self, program):
        if self.host_mode and self.host_manifest is None:
            # The bridge is DECLARED or it does not compile
            # (SPEC §14): without the manifest there is nothing
            # to validate a call against, and the compiler
            # refuses by name rather than emit a program whose
            # host calls could not be judged. The checker
            # refuses the same program pre-run, kind 'host'.
            raise ValueError(
                "HOST REFUSED: the program calls host_call but "
                "no host manifest was found — declare every "
                "host function in a sidecar "
                "'<program>.host.json' (or pass --host-manifest "
                "PATH); an undeclared host function is never "
                "called")
        if self._uses_network(program):
            # Networking (stone #32) is testimony about a real
            # reach — a status, a timing, response bodies whose
            # hashes the chain seals — and the JS runtime has
            # no equivalent it could seal byte-identical
            # testimony with (the same ground on which it
            # refuses the Watch, v1.12, whose probe is
            # http_fetch's elder). Refused by name rather than
            # mis-run; the interpreter carries the stone.
            raise ValueError(
                "'http_fetch'/'ws_exchange' (networking, "
                "v1.22) and 'ws_connect'/'ws_send'/"
                "'ws_receive'/'ws_close' (channels, v1.25) "
                "cannot be compiled — they testify about a "
                "real reach (status, timing, body hashes, a "
                "live channel), and the JS backend refuses "
                "them rather than mis-run them; run them "
                "interpreted")
        if self._uses_serve(program):
            # The server (stone #29) is a socket held open on a
            # real machine, answering in the present tense; the
            # JS runtime is a program that runs to completion
            # and seals its chain at the end. It refuses serve
            # by name rather than mis-run it. The interpreter
            # carries the stone.
            raise ValueError(
                "'serve' (the socket verb, v1.19) cannot be "
                "compiled — a server is a socket held open on "
                "a real machine, and the JS backend refuses it "
                "rather than mis-run it; run it interpreted")
        if self._uses_watch(program):
            # The Watch (v1.12) is testimony about a real machine:
            # a probe's status and timing, a file's metadata, an
            # alert flag on a host filesystem. The JS runtime has
            # no equivalents it could seal byte-identical
            # testimony with, so — like the native backend with
            # every power — it refuses by name rather than
            # mis-run. The interpreter carries the stone.
            raise ValueError(
                "'probe'/'stat_file'/'alert' (the Watch, v1.12) "
                "cannot be compiled — they testify about a real "
                "machine (a probe's status and timing, a file's "
                "metadata, an alert flag on the host), and the JS "
                "backend refuses them rather than mis-run them; "
                "run it interpreted")
        if self.lazy_mode and not self.sync:
            # A render must happen synchronously, at its
            # observation point, in program order — that is what
            # makes the receipts land where the interpreter's do.
            # In an async program a deferred expression can call
            # a power whose answer is a promise, and force() would
            # take the promise itself for the rendered value: a
            # silent mis-run. Refused by name, as the native
            # backend refuses the stone outright.
            raise ValueError(
                "'lazy'/'tabulate' (render-on-observation) cannot "
                "be compiled into an async program — a render must "
                "happen synchronously at its observation point, "
                "and this program uses an async power (fetch, or "
                "a call the compiler cannot prove synchronous) "
                "whose promise a render cannot wait for; the JS "
                "backend refuses it rather than mis-run it — "
                "run it interpreted")
        if getattr(self, "src", None) is not None:
            _tpl = authority_leg_template(
                self.src, program,
                base_dir=getattr(self, "base_dir", "."))
            runtime_tpl = RUNTIME.replace(
                'const __GENESIS_TEMPLATE = "";',
                "const __GENESIS_TEMPLATE = " + json.dumps(_tpl) + ";", 1)
        else:
            runtime_tpl = RUNTIME
        opener = "try {" if self.sync else "(async () => {"
        runtime = runtime_tpl
        if self.sync:
            # No async power is reachable, so the one async runtime
            # helper is not emitted at all: sync output contains no
            # async/await anywhere.
            start = runtime.index("async function __fetchText")
            end = runtime.index("\n}\n", start) + 3
            runtime = runtime[:start] + runtime[end:]
        if self.lazy_mode:
            runtime = runtime + LAZY_RUNTIME
        if self.tensor_mode:
            # after the lazy runtime, so the tensor overrides
            # wrap the lazy-aware helpers in a both-stones
            # program
            runtime = runtime + TENSOR_RUNTIME
        if self.dom_mode:
            runtime = runtime + DOM_RUNTIME
        if self.shed_mode:
            runtime = runtime + SHED_RUNTIME
        if self.hand_mode:
            runtime = runtime + HAND_RUNTIME
        if self.bridge_mode:
            runtime = runtime + BRIDGE_RUNTIME
        if self.host_mode:
            runtime = runtime + HOST_RUNTIME.replace(
                "/*__ERI_HOST_MANIFEST__*/ {}",
                json.dumps(self.host_manifest, sort_keys=True))
        lines = [runtime, opener,
                 '  __sealGenesis();',
                 '  __receipt("run", "program started");']
        scope = self._push_scope()
        self._push_name_frame(program)
        body = []
        for s in program:
            body += self.stmt(s, 1, None)
        self._pop_name_frame()
        self._pop_scope()
        decl = self._temp_decl(scope)
        if decl:
            lines.append(f"  {decl}")
        lines += body
        # The output commitment seals at the interpreter's
        # chain position (REPAIR-001): after the session closes
        # (none here — compiled sessions are refused by name),
        # immediately before the "program finished clean"
        # receipt; on the fault path it seals as the run
        # unwinds, before the receipts are written out.
        lines.append('  __sealOutputCommitment();')
        lines.append('  __receipt("run", "program finished clean");')
        lines.append('  if (__CHECK) console.log(`✓ ${__checks} checks passed '
                     'across ${__examples} examples`);')
        lines.append('  __writeReceipts();')
        if self.sync:
            lines.append('} catch (e) { __sealOutputCommitment(); '
                         '__writeReceipts(); '
                         'console.error("ola: " + e.message); '
                         'process.exit(1); }')
        else:
            lines.append('})().catch(e => { __sealOutputCommitment(); '
                         '__writeReceipts(); '
                         'console.error("ola: " + e.message); '
                         'process.exit(1); });')
        return "\n".join(lines) + "\n"

def main():
    args = sys.argv[1:]
    out_path = None
    host_manifest_path = None
    if "--host-manifest" in args:
        i = args.index("--host-manifest")
        if i + 1 >= len(args):
            print("usage: --host-manifest needs a path",
                  file=sys.stderr)
            return 1
        host_manifest_path = args[i + 1]
        args = args[:i] + args[i + 2:]
    if "-o" in args:
        i = args.index("-o")
        out_path = args[i + 1]
        args = args[:i] + args[i + 2:]
    if not args:
        print("usage: eric.py <file.ola> [-o <out.js>]")
        return 1
    src_path = args[0]
    try:
        with open(src_path) as f:
            src = f.read()
    except OSError as e:
        print(f"ola: cannot read {src_path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    try:
        program = parse_program_source(
            src, os.path.dirname(os.path.abspath(src_path)))
    except OlaError as e:
        print(f"ola: {e}", file=sys.stderr)
        return 1
    gen = Gen(program)
    gen.src = src
    gen.base_dir = os.path.dirname(os.path.abspath(src_path))
    if gen.host_mode:
        # the declared host bridge (SPEC §14): read the same
        # manifest the checker reads — the sidecar beside the
        # program, or the path named outright — and embed it
        import eri3 as _eri3
        _mpath = _eri3.host_manifest_for(src_path,
                                         host_manifest_path)
        if _mpath is not None:
            try:
                gen.host_manifest = \
                    _eri3.load_host_manifest_file(_mpath)
            except OlaError as e:
                print(f"ola: cannot compile {src_path}: {e}",
                      file=sys.stderr)
                return 1
    try:
        js = gen.compile(program)
    except (OlaError, ValueError) as e:
        print(f"ola: cannot compile {src_path}: {e}", file=sys.stderr)
        return 1
    out_path = out_path or (src_path + ".js")
    with open(out_path, "w") as f:
        f.write(js)
    print(f"compiled {src_path} → {out_path} "
          f"({'sync' if gen.sync else 'async'} codegen)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
