#!/usr/bin/env python3
"""eriw — the Eri WebAssembly backend (gap G4).

Compiles a DECLARED CORE SUBSET of Eri to WebAssembly and runs it.
Route (chosen over hand-emitted WAT): generate C in erin's
discipline — the shared eri3 parser, a tagged value type, the
interpreter's exact fault/vow/shape words — and compile that C
with `clang --target=wasm32 -nostdlib -ffreestanding`, importing
only a three-function host shim (out / err / exit). C was chosen
because the subset's hard parts are not instruction selection but
the canonical number formatter (SPEC SS11), the SHA-256 receipt
chain (SS7) and text/list/record values; all three are plain C
that ports word-for-word from erin.py's native runtime, whereas
WAT would have meant re-deriving them in a second notation for
no behavioural gain. The Node harness (written by this tool,
below) instantiates the module, collects stdout/stderr through
the shim, and writes the receipts JSON the module sealed.

CARRIED SUBSET — anything outside it is REFUSED at compile time,
loudly, with the construct named; nothing is silently mis-run:
  * values: numbers (IEEE doubles — integers exact to 2^53, the
    native backend's disclosed limit; the interpreter's
    arbitrary-precision ints are NOT reproduced), text, bools,
    nothing, lists, records, shape-tagged records, function
    values (top-level functions only)
  * statements: let / assignment (name, index, field), print,
    check, if/else, while, for (over lists, text, records),
    return (inside functions), expression statements, grant
    (top level, runtime state gating the carried powers; a
    nested grant faults GRANT BROKEN at runtime, exactly as
    the interpreter judges it), budget declarations (judged:
    a non-number faults BUDGET BROKEN; `budget money` is
    charged by pay through the interpreter's _spend rule,
    BUDGET EXCEEDED judged before the offending receipt seals)
  * functions: top-level only, recursion, requires/ensures vows
    with the interpreter's exact VOW BROKEN messages and vow
    receipts; examples are inert in a run, as in the interpreter
  * shapes: top-level declarations; construction and every
    mutation re-validate, with the interpreter's SHAPE BROKEN
    messages and shape receipts
  * builtins: len, push, keys, range, upper, lower, split,
    join, contains, type_of, to_number, pay (grant-gated,
    amount judged PAY REFUSED, one power receipt whose detail
    carries the amount in the SS11 canonical form)
  * judgements carried without the power itself: the
    CAPABILITY DENIED judgement for http_fetch / fetch in a
    program that grants `net` nowhere (the granted form stays
    refused by name); the RETAIN BROKEN judgement for an
    invalid LITERAL retain rule, emitted at the statement's
    position (a valid rule — segmentation itself — and any
    computed rule stay refused by name)
  * lazy: scalar thunks whose captures are globals only,
    forced at the interpreter's observation points, sealing
    the render receipt after the thunk's own effects; a lazy
    capturing a function local is refused by name
  * tensors (BETTER W1B completeness pass): dense doubles
    with the shape in the value — tensor/zeros/ones/eye,
    tsum/tmean/tshape/tsize, transpose/reshape, dot/matmul,
    broadcast elementwise + - * / and neg, relu/softmax,
    tmse, and gradients over the graph the results carry;
    every verb seals the interpreter's tensor receipt
    (detail + digest2:xxh64 over shape | packed doubles).
    The remaining tensor verbs (fft/conv family, tat/tset,
    tload/tsave, the step verbs, ...) stay refused by name
  * parallel (SPEC SS13): the declared-order discipline
    itself — branches run in written order under the branch
    scope rules, budgets partition at the block (the entry
    receipt names each share), branch spending merges at
    each branch's end, results collect in declared order;
    the interpreter's branch-offence scan runs at codegen
    and its judgement is emitted at the block's position
  * import: compile-time module expansion by eri3's own
    loader (parse_program_source — renamed, dependencies
    first, loaded once), exactly the native mechanism:
    module fn/shape definitions are hoisted like the
    program's own, module lets execute at the import point,
    and module examples RUN there in order, sealing their
    receipts entry for entry as the interpreter's do;
    member access arrives already renamed (math.clamp is
    math__clamp). One named residue: a FAILING module
    example dies in the underlying fault's own words, not
    the interpreter's MODULE REFUSED wrapping — the wrap
    needs a fault-catching frame and freestanding WASM
    has none (the atomic refusal's reason, below)
  * names: resolved dynamically, as the interpreter
    resolves them — an undefined name is a runtime fault at
    the read's exact position (rc 1, no fault name), never
    a compile refusal
  * operators: + - * / % (Python floor-mod semantics; / and %
    by zero fault ARITHMETIC FAULT), == != < <= > >=, and/or
    (short-circuit, bool result), not, unary -
  * text formatting: the one canonical formatter of SPEC SS11
    (integral doubles print their exact integer in full digits;
    other values follow the interpreter's fixed/scientific
    thresholds, exponent signed and padded to two digits) —
    proven against the conformance corpus's float cases
  * receipts: run / vow / shape entries sealed in-wasm with the
    SS7 SHA-256 pipe form; the chain HEAD equals the
    interpreter's for every carried case. The harness writes
    the chain as <program>.receipts.json. No Ed25519 sidecar
    is written (the compiled JS backend's standing position,
    SPEC SS7: a chain signature is the runner's, and this
    runner signs nothing).

REFUSED BY NAME at compile time: atomic (no
fault-catching frame exists in freestanding WASM — die()
leaves through the host shim and cannot be caught in
module; see BETTER-W1B-REPORT.md's proposed narrowing),
retain (segmentation, and any computed or valid literal
rule — see the judgement carried above),
tabulate, serve, http_fetch / fetch WITH `grant net` (the
ungranted judgement is carried above), probe, the
ws_* channels, read_file / write_file / stat_file, alert,
every other shed power (transfer, issue, balance, balance_of,
my_key, fingerprint, sign, verify_claim, claim, read_claims,
endorse, dispute, read_verdicts, trust, list_service, unlist,
discover, directory, deal_*, scatter, assemble, halt, sync),
the tensor verbs outside the carried set above (fft/ifft,
conv1d/conv2d, tat/tset/tlist, tload/tsave, sigmoid/tanh/
tlog/cross_entropy, sgd_step/adam_*, tensor_range, ...),
the dom_* and strata_* families, nested function
definitions, shapes declared inside a block, and return
at the top level.

Usage: eriw.py build <file.ola> [-o <out.wasm>] [--cc clang]
       eriw.py run   <file.ola> [--receipts]
       eriw.py <file.ola> [-o <out.wasm>]   (same as build)
"""
import sys, os, subprocess, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eri3 import unparse, OlaError, BUILTINS, \
    _retain_rule, _parallel_branch_offence, parse_program_source, \
    authority_leg_template, _CEIL_SENTINELS


class WasmError(Exception):
    pass


def cstr(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            # octal, always three digits (see erin.py's cstr:
            # a \x escape absorbs a following hex digit)
            out.append(f"\\{ord(ch):03o}")
        elif ord(ch) > 0x7E:
            for b in ch.encode("utf-8"):
                out.append(f"\\{b:03o}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


CARRIED_BUILTINS = {
    "len", "push", "keys", "range", "upper", "lower", "split",
    "join", "contains", "type_of", "to_number", "pay",
    "tensor", "zeros", "ones", "eye", "tsum", "tmean", "tshape",
    "tsize", "transpose", "reshape", "dot", "matmul", "relu",
    "softmax", "tmse", "gradients",
}
# 'host_call' (the declared host bridge, SPEC §14) is NOT
# carried: it lands in REFUSED_BUILTINS by the set difference
# below and is refused BY NAME at compile time — the WASM
# subset has no host bridge to declare against.
REFUSED_BUILTINS = sorted(set(BUILTINS) - CARRIED_BUILTINS)

RUNTIME_C = r'''
/* ================= eriw runtime (freestanding wasm32) =================
   No libc: the only imports are the host shim (out/err/exit).
   Values ride in a tagged struct; heap values live in a bump
   arena that is never freed (a one-shot run's honest memory
   model — the native backend's refcounting is not carried). */
typedef __SIZE_TYPE__ size_t;
typedef __UINT32_TYPE__ uint32_t;
typedef __UINT64_TYPE__ uint64_t;

__attribute__((import_module("env"), import_name("out")))
void host_out(const char *p, unsigned int n);
__attribute__((import_module("env"), import_name("err")))
void host_err(const char *p, unsigned int n);
__attribute__((import_module("env"), import_name("exit")))
void host_exit(int code);

void *memcpy(void *d, const void *s, size_t n) {
  unsigned char *dd = (unsigned char *)d;
  const unsigned char *ss = (const unsigned char *)s;
  for (size_t i = 0; i < n; i++) dd[i] = ss[i];
  return d;
}
void *memset(void *d, int c, size_t n) {
  unsigned char *dd = (unsigned char *)d;
  for (size_t i = 0; i < n; i++) dd[i] = (unsigned char)c;
  return d;
}
void *memmove(void *d, const void *s, size_t n) {
  unsigned char *dd = (unsigned char *)d;
  const unsigned char *ss = (const unsigned char *)s;
  if (dd < ss) { for (size_t i = 0; i < n; i++) dd[i] = ss[i]; }
  else { for (size_t i = n; i-- > 0;) dd[i] = ss[i]; }
  return d;
}
int memcmp(const void *a, const void *b, size_t n) {
  const unsigned char *x = (const unsigned char *)a;
  const unsigned char *y = (const unsigned char *)b;
  for (size_t i = 0; i < n; i++)
    if (x[i] != y[i]) return x[i] < y[i] ? -1 : 1;
  return 0;
}
static unsigned int __strlen(const char *s) {
  unsigned int n = 0; while (s[n]) n++; return n;
}
static int __strcmp(const char *a, const char *b) {
  while (*a && *a == *b) { a++; b++; }
  return (unsigned char)*a - (unsigned char)*b;
}

static void die(const char *msg);
/* Arena size (Buildable Item 2, 2026-12-22): was 16 MB, which
   starved bench6 t2/t3/t7/t10 (arena exhausted). Measured
   appetite: t3 completes at 64 MB; t2/t7 need 128 MB; t10
   (150k-basket record churn, never freed) needs more than
   128 MB and completes at 192 MB. 256 MB is the smallest
   power of two above the largest measured appetite, with
   headroom. The arena is static linear memory: the size is a
   declared floor, but pages are only touched as the bump
   pointer reaches them — see BUILDABLE-ITEM2-REPORT.md for
   the measured RSS cost. */
static unsigned char __arena[256 * 1024 * 1024];
static unsigned int __apos = 0;
static void *__alloc(unsigned int n) {
  n = (n + 7u) & ~7u;
  if (__apos + n > sizeof(__arena)) die("arena exhausted");
  void *p = __arena + __apos; __apos += n; return p;
}
static char *__dupn(const char *s, unsigned int n) {
  char *p = (char *)__alloc(n + 1);
  memcpy(p, s, n); p[n] = 0; return p;
}
static char *__dup(const char *s) { return __dupn(s, __strlen(s)); }

/* string builder */
typedef struct { char *buf; unsigned int len, cap; } SB;
static void sb_putn(SB *sb, const char *s, unsigned int n) {
  if (sb->len + n + 1 > sb->cap) {
    unsigned int nc = sb->cap ? sb->cap : 64;
    while (sb->len + n + 1 > nc) nc *= 2;
    char *nb = (char *)__alloc(nc);
    if (sb->buf) memcpy(nb, sb->buf, sb->len);
    sb->buf = nb; sb->cap = nc;
  }
  memcpy(sb->buf + sb->len, s, n); sb->len += n; sb->buf[sb->len] = 0;
}
static void sb_put(SB *sb, const char *s) { sb_putn(sb, s, __strlen(s)); }
static void sb_putc(SB *sb, char c) { sb_putn(sb, &c, 1); }

/* ---------------- values ---------------- */
#define T_NOTHING 0
#define T_NUM 1
#define T_STR 2
#define T_BOOL 3
#define T_LIST 4
#define T_REC 5
#define T_FN 6
#define T_LAZY 7
#define T_TENSOR 8
typedef struct List List;
typedef struct Rec Rec;
typedef struct Lazy Lazy;
typedef struct Tensor Tensor;
typedef struct Val {
  int tag; double num; const char *str; int slen;
  List *list; Rec *rec; int fn; Lazy *lazy; Tensor *tensor;
} Val;
/* A tensor (v1.13, carried by the BETTER W1B completeness
   pass): dense doubles, shape in the value, and the autograd
   graph node (op, inputs, aux) riding on it exactly as in the
   interpreter — a result names the operation that made it. */
struct Tensor {
  int ndim; int dims[8]; int size; double *data;
  char op[16]; Val in0, in1; int has_graph; int aux;
  double *grad;  /* scratch: the backward walk's accumulator */
};
struct List { Val *items; int len, cap; };
struct Rec { char **keys; Val *vals; int len, cap; int shape; };

static Val mk_nothing(void) { Val v; memset(&v, 0, sizeof v); v.tag = T_NOTHING; return v; }
static Val mk_num(double d) { Val v = mk_nothing(); v.tag = T_NUM; v.num = d; return v; }
static Val mk_bool(int b) { Val v = mk_nothing(); v.tag = T_BOOL; v.num = b ? 1 : 0; return v; }
static Val mk_strn(const char *s, int n) {
  Val v = mk_nothing(); v.tag = T_STR; v.str = __dupn(s, (unsigned int)n); v.slen = n; return v;
}
static Val mk_str(const char *s) { return mk_strn(s, (int)__strlen(s)); }
static Val mk_fn(int id) { Val v = mk_nothing(); v.tag = T_FN; v.fn = id; return v; }
static Val mk_list(void) {
  Val v = mk_nothing(); v.tag = T_LIST;
  v.list = (List *)__alloc(sizeof(List)); memset(v.list, 0, sizeof(List)); return v;
}
static Val mk_rec(void) {
  Val v = mk_nothing(); v.tag = T_REC;
  v.rec = (Rec *)__alloc(sizeof(Rec)); memset(v.rec, 0, sizeof(Rec)); return v;
}
static int __isnum(Val v) { return v.tag == T_NUM || v.tag == T_BOOL; }
static double __asnum(Val v) { return v.num; }

static void __list_store(List *l, Val v) {
  if (l->len == l->cap) {
    int nc = l->cap ? l->cap * 2 : 4;
    Val *ni = (Val *)__alloc(sizeof(Val) * (unsigned int)nc);
    if (l->items) memcpy(ni, l->items, sizeof(Val) * (unsigned int)l->len);
    l->items = ni; l->cap = nc;
  }
  l->items[l->len++] = v;
}
static void __rec_set(Rec *r, const char *k, Val v) {
  for (int i = 0; i < r->len; i++)
    if (__strcmp(r->keys[i], k) == 0) { r->vals[i] = v; return; }
  if (r->len == r->cap) {
    int nc = r->cap ? r->cap * 2 : 4;
    char **nk = (char **)__alloc(sizeof(char *) * (unsigned int)nc);
    Val *nv = (Val *)__alloc(sizeof(Val) * (unsigned int)nc);
    if (r->keys) { memcpy(nk, r->keys, sizeof(char *) * (unsigned int)r->len);
                   memcpy(nv, r->vals, sizeof(Val) * (unsigned int)r->len); }
    r->keys = nk; r->vals = nv; r->cap = nc;
  }
  r->keys[r->len] = __dup(k); r->vals[r->len] = v; r->len++;
}
static int __rec_get(Rec *r, const char *k, Val *out) {
  for (int i = 0; i < r->len; i++)
    if (__strcmp(r->keys[i], k) == 0) { *out = r->vals[i]; return 1; }
  return 0;
}

/* ---------------- SHA-256 (erin's port, SS7 chain) ---------------- */
typedef struct { uint32_t h[8]; uint64_t total; unsigned char buf[64]; size_t n; } S256Ctx;
static const uint32_t __K256[64] = {
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
#define __RR32(x,n) (((x) >> (n)) | ((x) << (32-(n))))
static void __s256_block(S256Ctx *s, const unsigned char *p) {
  uint32_t w[16];
  for (int i = 0; i < 16; i++) {
    const unsigned char *q = p + i * 4;
    w[i] = ((uint32_t)q[0] << 24) | ((uint32_t)q[1] << 16) | ((uint32_t)q[2] << 8) | q[3];
  }
  uint32_t a=s->h[0],b=s->h[1],c=s->h[2],d=s->h[3],e=s->h[4],f=s->h[5],g=s->h[6],h=s->h[7];
  for (int i = 0; i < 64; i++) {
    if (i >= 16) {
      uint32_t x15 = w[(i-15) & 15], x2 = w[(i-2) & 15];
      w[i & 15] += (__RR32(x15,7) ^ __RR32(x15,18) ^ (x15 >> 3))
                   + w[(i-7) & 15]
                   + (__RR32(x2,17) ^ __RR32(x2,19) ^ (x2 >> 10));
    }
    uint32_t S1 = __RR32(e,6) ^ __RR32(e,11) ^ __RR32(e,25);
    uint32_t ch = (e & f) ^ (~e & g);
    uint32_t t1 = h + S1 + ch + __K256[i] + w[i & 15];
    uint32_t S0 = __RR32(a,2) ^ __RR32(a,13) ^ __RR32(a,22);
    uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
    uint32_t t2 = S0 + mj;
    h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
  }
  s->h[0]+=a; s->h[1]+=b; s->h[2]+=c; s->h[3]+=d; s->h[4]+=e; s->h[5]+=f; s->h[6]+=g; s->h[7]+=h;
}
static void __s256_init(S256Ctx *s) {
  const uint32_t h0[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
  memcpy(s->h, h0, 32); s->total = 0; s->n = 0;
}
static void __s256_update(S256Ctx *s, const unsigned char *p, size_t len) {
  s->total += len;
  if (s->n == 0) {
    while (len >= 64) { __s256_block(s, p); p += 64; len -= 64; }
  }
  while (len) {
    size_t take = 64 - s->n; if (take > len) take = len;
    memcpy(s->buf + s->n, p, take); s->n += take; p += take; len -= take;
    if (s->n == 64) { __s256_block(s, s->buf); s->n = 0; }
  }
}
static void __s256_final(S256Ctx *s, unsigned char out[32]) {
  uint64_t bits = s->total * 8;
  unsigned char pad = 0x80; __s256_update(s, &pad, 1); pad = 0;
  while (s->n != 56) __s256_update(s, &pad, 1);
  unsigned char lb[8]; for (int i = 0; i < 8; i++) lb[i] = (unsigned char)(bits >> (56 - 8*i));
  memcpy(s->buf + 56, lb, 8); __s256_block(s, s->buf);
  for (int i = 0; i < 8; i++) {
    out[i*4] = (unsigned char)(s->h[i] >> 24); out[i*4+1] = (unsigned char)(s->h[i] >> 16);
    out[i*4+2] = (unsigned char)(s->h[i] >> 8); out[i*4+3] = (unsigned char)(s->h[i]);
  }
}
static void __sha256(const void *data, size_t len, unsigned char out[32]) {
  S256Ctx s; __s256_init(&s); __s256_update(&s, data, len); __s256_final(&s, out);
}
static void __hex(const unsigned char *in, size_t n, char *out) {
  static const char *H = "0123456789abcdef";
  for (size_t i = 0; i < n; i++) { out[2*i] = H[in[i] >> 4]; out[2*i+1] = H[in[i] & 15]; }
  out[2*n] = 0;
}

/* ---------------- receipts ---------------- */
static char __rc_chain[65] = "GENESIS";
static long __rc_count = 0;
static SB __rc_json;
static int __rc_closed = 0;
static void __json_escape(SB *sb, const char *s) {
  sb_putc(sb, '"');
  const unsigned char *p = (const unsigned char *)s;
  while (*p) {
    unsigned char c = *p;
    if (c == '"') { sb_put(sb, "\\\""); p++; }
    else if (c == '\\') { sb_put(sb, "\\\\"); p++; }
    else if (c == '\n') { sb_put(sb, "\\n"); p++; }
    else if (c == '\r') { sb_put(sb, "\\r"); p++; }
    else if (c == '\t') { sb_put(sb, "\\t"); p++; }
    else if (c == 0x08) { sb_put(sb, "\\b"); p++; }
    else if (c == 0x0c) { sb_put(sb, "\\f"); p++; }
    else if (c < 0x20) {
      char b[8] = "\\u00"; b[4] = "0123456789abcdef"[c >> 4]; b[5] = "0123456789abcdef"[c & 15]; b[6] = 0;
      sb_put(sb, b); p++;
    } else if (c < 0x80) { sb_putc(sb, (char)c); p++; }
    else {
      /* Python json.dumps ensure_ascii: decode UTF-8, emit \uXXXX
         (with a surrogate pair above U+FFFF) */
      uint32_t cp; int n;
      if ((c & 0xE0) == 0xC0) { cp = c & 0x1F; n = 2; }
      else if ((c & 0xF0) == 0xE0) { cp = c & 0x0F; n = 3; }
      else if ((c & 0xF8) == 0xF0) { cp = c & 0x07; n = 4; }
      else { cp = 0xFFFD; n = 1; }
      for (int i = 1; i < n && p[i]; i++) cp = (cp << 6) | (p[i] & 0x3F);
      p += n;
      char b[16];
      if (cp > 0xFFFF) {
        cp -= 0x10000;
        uint32_t hi = 0xD800 + (cp >> 10), lo = 0xDC00 + (cp & 0x3FF);
        b[0]='\\'; b[1]='u';
        b[2]="0123456789abcdef"[(hi>>12)&15]; b[3]="0123456789abcdef"[(hi>>8)&15];
        b[4]="0123456789abcdef"[(hi>>4)&15]; b[5]="0123456789abcdef"[hi&15];
        b[6]='\\'; b[7]='u';
        b[8]="0123456789abcdef"[(lo>>12)&15]; b[9]="0123456789abcdef"[(lo>>8)&15];
        b[10]="0123456789abcdef"[(lo>>4)&15]; b[11]="0123456789abcdef"[lo&15]; b[12]=0;
      } else {
        b[0]='\\'; b[1]='u';
        b[2]="0123456789abcdef"[(cp>>12)&15]; b[3]="0123456789abcdef"[(cp>>8)&15];
        b[4]="0123456789abcdef"[(cp>>4)&15]; b[5]="0123456789abcdef"[cp&15]; b[6]=0;
      }
      sb_put(sb, b);
    }
  }
  sb_putc(sb, '"');
}
static void __receipt(const char *kind, const char *detail) {
  SB b = {0, 0, 0};
  char num[24]; int nl = 0; long t = __rc_count;
  if (t == 0) num[nl++] = '0';
  else { char tmp[24]; int tn = 0; while (t) { tmp[tn++] = (char)('0' + t % 10); t /= 10; }
         while (tn) num[nl++] = tmp[--tn]; }
  num[nl] = 0;
  sb_put(&b, num); sb_put(&b, "|"); sb_put(&b, kind); sb_put(&b, "|");
  sb_put(&b, detail); sb_put(&b, "|"); sb_put(&b, __rc_chain);
  unsigned char dig[32];
  __sha256(b.buf, b.len, dig);
  char hex[65]; __hex(dig, 32, hex);
  if (__rc_count) sb_put(&__rc_json, ",\n");
  sb_put(&__rc_json, " {\n  \"i\": "); sb_put(&__rc_json, num);
  sb_put(&__rc_json, ",\n  \"kind\": "); __json_escape(&__rc_json, kind);
  sb_put(&__rc_json, ",\n  \"detail\": "); __json_escape(&__rc_json, detail);
  sb_put(&__rc_json, ",\n  \"prev\": \""); sb_put(&__rc_json, __rc_chain);
  sb_put(&__rc_json, "\",\n  \"hash\": \""); sb_put(&__rc_json, hex);
  sb_put(&__rc_json, "\"\n }");
  memcpy(__rc_chain, hex, 65);
  __rc_count++;
}
static void __rc_close(void) {
  if (__rc_closed) return; __rc_closed = 1;
  sb_put(&__rc_json, "\n]");
}
static void die(const char *msg) {
  __rc_close();
  host_err("ola: ", 5);
  host_err(msg, __strlen(msg));
  host_err("\n", 1);
  host_exit(1);
  __builtin_unreachable();
}
'''

RUNTIME_C2 = r'''
/* ---------------- canonical number formatting (SPEC SS11) ----------------
   Exact decimal digits of a double via bignum (M * 2^E decomposed
   with digit-array multiplies by 2 or 5), shortest round-trip
   selection by exact rational comparison — the interpreter's
   repr rule without a host dtoa/strtod. */
typedef struct { unsigned char d[1400]; int n; } Digits; /* least significant first */
static void __dig_u64(Digits *g, uint64_t v) {
  g->n = 0;
  if (!v) { g->d[0] = 0; g->n = 1; return; }
  while (v) { g->d[g->n++] = (unsigned char)(v % 10); v /= 10; }
}
static void __dig_mul(Digits *g, unsigned int m) {
  unsigned int carry = 0;
  for (int i = 0; i < g->n; i++) {
    unsigned int x = g->d[i] * m + carry;
    g->d[i] = (unsigned char)(x % 10); carry = x / 10;
  }
  while (carry) { g->d[g->n++] = (unsigned char)(carry % 10); carry /= 10; }
}
/* Decompose |x| (x finite, nonzero) into digits + exp10 such that
   the leading digit sits at 10^exp10; also yield M and E with
   |x| = M * 2^E exactly. */
static void __dec(double x, Digits *g, int *exp10, uint64_t *Mp, long *Ep, int *Efp) {
  union { double d; uint64_t u; } un; un.d = x;
  uint64_t bits = un.u;
  int ef = (int)((bits >> 52) & 0x7FF);
  *Efp = ef;
  uint64_t mant = bits & ((1ULL << 52) - 1);
  uint64_t M; long E;
  if (ef == 0) { M = mant; E = -1074; }
  else { M = mant | (1ULL << 52); E = (long)ef - 1075; }
  *Mp = M; *Ep = E;
  __dig_u64(g, M);
  if (E >= 0) { for (long i = 0; i < E; i++) __dig_mul(g, 2); *exp10 = g->n - 1; }
  else { for (long i = 0; i < -E; i++) __dig_mul(g, 5); *exp10 = (g->n - 1) + (int)E; }
}
static int __dig_msf(const Digits *g, int i) { /* i-th digit from the top */
  return i < g->n ? g->d[g->n - 1 - i] : 0;
}
typedef struct { uint32_t w[300]; int n; } Big;
static void __big_u64(Big *b, uint64_t v) {
  b->n = 0;
  while (v) { b->w[b->n++] = (uint32_t)(v % 1000000000u); v /= 1000000000u; }
  if (!b->n) { b->w[0] = 0; b->n = 1; }
}
static void __big_mul(Big *b, uint32_t m) {
  uint64_t carry = 0;
  for (int i = 0; i < b->n; i++) {
    uint64_t x = (uint64_t)b->w[i] * m + carry;
    b->w[i] = (uint32_t)(x % 1000000000u); carry = x / 1000000000u;
  }
  while (carry) { b->w[b->n++] = (uint32_t)(carry % 1000000000u); carry /= 1000000000u; }
}
static void __big_add_small(Big *b, uint32_t a) {
  uint64_t carry = a;
  for (int i = 0; carry && i < b->n; i++) {
    uint64_t x = (uint64_t)b->w[i] + carry;
    b->w[i] = (uint32_t)(x % 1000000000u); carry = x / 1000000000u;
  }
  if (carry) b->w[b->n++] = (uint32_t)carry;
}
static int __big_cmp(const Big *a, const Big *b) {
  int na = a->n, nb = b->n;
  while (na > 1 && a->w[na - 1] == 0) na--;
  while (nb > 1 && b->w[nb - 1] == 0) nb--;
  if (na != nb) return na < nb ? -1 : 1;
  for (int i = na - 1; i >= 0; i--)
    if (a->w[i] != b->w[i]) return a->w[i] < b->w[i] ? -1 : 1;
  return 0;
}
/* Compare cand = C * 10^k against bound = Bc * 2^Be, exactly:
   both sides scaled to integers by clearing negative exponents
   of 2 and 5. Returns -1/0/1. */
static int __cmp_cand(const unsigned char *cdig, int p, long k,
                      uint64_t Bc, long Be) {
  Big A, B;
  __big_u64(&A, 0);
  for (int i = 0; i < p; i++) { __big_mul(&A, 10); __big_add_small(&A, cdig[i]); }
  __big_u64(&B, Bc);
  long ae2 = k, ae5 = k, be2 = Be;
  long s2 = ae2 < 0 ? -ae2 : 0; if (be2 < 0 && -be2 > s2) s2 = -be2;
  long s5 = ae5 < 0 ? -ae5 : 0;
  for (long i = 0; i < ae2 + s2; i++) __big_mul(&A, 2);
  for (long i = 0; i < ae5 + s5; i++) __big_mul(&A, 5);
  for (long i = 0; i < be2 + s2; i++) __big_mul(&B, 2);
  for (long i = 0; i < s5; i++) __big_mul(&B, 5);
  return __big_cmp(&A, &B);
}
/* Does the decimal C * 10^k parse back to exactly the double
   M * 2^E? Iff it lies in the half-ulp interval around M * 2^E
   (a boundary hit parses to M only when M is even — the
   round-to-even tie rule). ef is the raw exponent field, for
   the power-of-two lower-gap special case. */
static int __roundtrips(const unsigned char *cdig, int p, int exp10,
                        uint64_t M, long E, int ef) {
  long k = (long)exp10 - p + 1;
  int hi = __cmp_cand(cdig, p, k, 2 * M + 1, E - 1);
  if (hi > 0 || (hi == 0 && !(M & 1))) return 0;
  int lo;
  if (M == (1ULL << 52) && ef > 1)
    lo = __cmp_cand(cdig, p, k, 4 * M - 1, E - 2);
  else
    lo = __cmp_cand(cdig, p, k, 2 * M - 1, E - 1);
  if (lo < 0 || (lo == 0 && !(M & 1))) return 0;
  return 1;
}
static char *__fmt_num(double d) {
  if (d != d) return __dup("nan");
  if (d > 1.7976931348623157e308) return __dup("inf");
  if (d < -1.7976931348623157e308) return __dup("-inf");
  if (d == 0) return __dup("0");
  int neg = d < 0;
  double ax = neg ? -d : d;
  Digits g; int exp10; uint64_t M; long E; int ef;
  __dec(ax, &g, &exp10, &M, &E, &ef);
  SB sb = {0, 0, 0};
  if (neg) sb_putc(&sb, '-');
  if (ax == __builtin_floor(ax)) {
    /* integral: the exact integer in full digits */
    for (int pos = exp10; pos >= 0; pos--) {
      int idx = exp10 - pos;
      sb_putc(&sb, (char)('0' + (idx < g.n ? __dig_msf(&g, idx) : 0)));
    }
    return sb.buf ? sb.buf : __dup("0");
  }
  /* shortest round-trip digit string */
  unsigned char kept[20]; int p = 17, kexp = exp10;
  for (p = 1; p <= 17; p++) {
    unsigned char cand[20];
    for (int i = 0; i < p; i++) cand[i] = (unsigned char)__dig_msf(&g, i);
    int e2 = exp10;
    /* round the exact digits at p (half-to-even on an exact tie) */
    int rem0 = __dig_msf(&g, p);
    int up = 0;
    if (rem0 > 5) up = 1;
    else if (rem0 == 5) {
      int rest = 0;
      for (int i = p + 1; i < g.n; i++) if (__dig_msf(&g, i)) { rest = 1; break; }
      up = rest || (cand[p - 1] & 1);
    }
    if (up) {
      int i = p - 1;
      while (i >= 0 && cand[i] == 9) { cand[i] = 0; i--; }
      if (i < 0) { cand[0] = 1; e2 = exp10 + 1; }
      else cand[i]++;
    }
    if (__roundtrips(cand, p, e2, M, E, ef)) {
      for (int i = 0; i < p; i++) kept[i] = cand[i];
      kexp = e2;
      break;
    }
    if (p == 17) { for (int i = 0; i < p; i++) kept[i] = cand[i]; kexp = e2; }
  }
  while (p > 1 && kept[p - 1] == 0) p--;
  exp10 = kexp;
  if (exp10 < -4 || exp10 >= 16) {
    sb_putc(&sb, (char)('0' + kept[0]));
    if (p > 1) {
      sb_putc(&sb, '.');
      for (int i = 1; i < p; i++) sb_putc(&sb, (char)('0' + kept[i]));
    }
    sb_putc(&sb, 'e');
    sb_putc(&sb, exp10 < 0 ? '-' : '+');
    int ae = exp10 < 0 ? -exp10 : exp10;
    if (ae < 10) sb_putc(&sb, '0');
    char tmp[8]; int tn = 0;
    if (ae == 0) tmp[tn++] = '0';
    while (ae) { tmp[tn++] = (char)('0' + ae % 10); ae /= 10; }
    while (tn) sb_putc(&sb, tmp[--tn]);
  } else if (exp10 >= 0) {
    for (int i = 0; i <= exp10; i++)
      sb_putc(&sb, (char)('0' + (i < p ? kept[i] : 0)));
    if (p > exp10 + 1) {
      sb_putc(&sb, '.');
      for (int i = exp10 + 1; i < p; i++) sb_putc(&sb, (char)('0' + kept[i]));
    }
  } else {
    sb_put(&sb, "0.");
    for (int i = 0; i < -exp10 - 1; i++) sb_putc(&sb, '0');
    for (int i = 0; i < p; i++) sb_putc(&sb, (char)('0' + kept[i]));
  }
  return sb.buf;
}
static char *__fmt(Val v);
static Val __force(Val v);
static Val __tensor_binop_go(char op, Val a, Val b);
static Val __tensor_neg_go(Val a);
static char *__tensor_fmt(Val v);
static int __tensor_eq(Val a, Val b);
static char *__fmt_val_sb(SB *sb, Val v) { sb_put(sb, __fmt(v)); return sb->buf; }
static char *__fmt(Val v) {
  v = __force(v);  /* formatting is an observation */
  switch (v.tag) {
    case T_NOTHING: return __dup("nothing");
    case T_BOOL: return __dup(v.num ? "true" : "false");
    case T_NUM: return __fmt_num(v.num);
    case T_STR: return __dupn(v.str, (unsigned int)v.slen);
    case T_TENSOR: return __tensor_fmt(v);
    case T_FN: return __dup("<function>");
    case T_LIST: {
      SB sb = {0, 0, 0}; sb_putc(&sb, '[');
      for (int i = 0; i < v.list->len; i++) {
        if (i) sb_put(&sb, ", ");
        sb_put(&sb, __fmt(v.list->items[i]));
      }
      sb_putc(&sb, ']');
      return sb.buf ? sb.buf : __dup("[]");
    }
    case T_REC: {
      SB sb = {0, 0, 0}; sb_putc(&sb, '{');
      for (int i = 0; i < v.rec->len; i++) {
        if (i) sb_put(&sb, ", ");
        sb_put(&sb, v.rec->keys[i]); sb_put(&sb, ": ");
        sb_put(&sb, __fmt(v.rec->vals[i]));
      }
      sb_putc(&sb, '}');
      return sb.buf ? sb.buf : __dup("{}");
    }
  }
  return __dup("?");
}
static int __truthy(Val v) {
  v = __force(v);  /* testing truth is an observation */
  switch (v.tag) {
    case T_NOTHING: return 0;
    case T_BOOL: return v.num != 0;
    case T_NUM: return v.num != 0;
    case T_STR: return v.slen != 0;
    case T_LIST: return v.list->len != 0;
    case T_REC: return v.rec->len != 0;
    case T_TENSOR: return v.tensor->size != 0;
    case T_FN: return 1;
  }
  return 0;
}
static const char *__type_of(Val v) {
  switch (v.tag) {
    case T_NOTHING: return "nothing";
    case T_BOOL: return "bool";
    case T_NUM: return "number";
    case T_STR: return "text";
    case T_LIST: return "list";
    case T_REC: return "record";
    case T_TENSOR: return "tensor";
    case T_FN: return "function";
  }
  return "unknown";
}
static void __die2(const char *what, Val a, Val b) {
  SB sb = {0, 0, 0};
  sb_put(&sb, what); sb_putc(&sb, ' ');
  sb_put(&sb, __fmt(a)); sb_putc(&sb, ' '); sb_put(&sb, __fmt(b));
  die(sb.buf);
}
static int __eq(Val a, Val b) {
  a = __force(a); b = __force(b);  /* comparing observes */
  if (a.tag == T_TENSOR || b.tag == T_TENSOR) return __tensor_eq(a, b);
  if (__isnum(a) && __isnum(b)) return a.num == b.num;
  if (a.tag != b.tag) return 0;
  switch (a.tag) {
    case T_NOTHING: return 1;
    case T_STR:
      return a.slen == b.slen &&
             (a.slen == 0 || memcmp(a.str, b.str, (unsigned int)a.slen) == 0);
    case T_FN: return a.fn == b.fn;
    case T_LIST: {
      if (a.list->len != b.list->len) return 0;
      for (int i = 0; i < a.list->len; i++)
        if (!__eq(a.list->items[i], b.list->items[i])) return 0;
      return 1;
    }
    case T_REC: {
      if (a.rec->len != b.rec->len) return 0;
      for (int i = 0; i < a.rec->len; i++) {
        Val bv;
        if (!__rec_get(b.rec, a.rec->keys[i], &bv)) return 0;
        if (!__eq(a.rec->vals[i], bv)) return 0;
      }
      return 1;
    }
  }
  return 0;
}
static int __cmp(Val a, Val b) {
  a = __force(a); b = __force(b);
  if (a.tag == T_TENSOR || b.tag == T_TENSOR)
    die("cannot compare tensor and tensor \xe2\x80\x94 a tensor "
        "has no order; reduce it (tsum, tmean) or compare "
        "elements with tat");
  if (__isnum(a) && __isnum(b)) return a.num < b.num ? -1 : (a.num > b.num ? 1 : 0);
  if (a.tag == T_STR && b.tag == T_STR) {
    int n = a.slen < b.slen ? a.slen : b.slen;
    int c = n ? memcmp(a.str, b.str, (unsigned int)n) : 0;
    if (c) return c < 0 ? -1 : 1;
    return a.slen < b.slen ? -1 : (a.slen > b.slen ? 1 : 0);
  }
  __die2("cannot compare", a, b);
  return 0;
}
static Val __add(Val a, Val b) {
  a = __force(a); b = __force(b);  /* arithmetic observes */
  /* text concatenation wins for + with text, as it does for
     every value — tensors included (the interpreter's rule) */
  if (a.tag == T_STR || b.tag == T_STR) {
    SB sb = {0, 0, 0};
    if (a.tag == T_STR) sb_putn(&sb, a.str, (unsigned int)a.slen);
    else sb_put(&sb, __fmt(a));
    if (b.tag == T_STR) sb_putn(&sb, b.str, (unsigned int)b.slen);
    else sb_put(&sb, __fmt(b));
    return mk_strn(sb.buf, (int)sb.len);
  }
  if (a.tag == T_LIST && b.tag == T_LIST) {
    Val r = mk_list();
    for (int i = 0; i < a.list->len; i++) __list_store(r.list, a.list->items[i]);
    for (int i = 0; i < b.list->len; i++) __list_store(r.list, b.list->items[i]);
    return r;
  }
  if (a.tag == T_TENSOR || b.tag == T_TENSOR)
    return __tensor_binop_go('+', a, b);
  if (__isnum(a) && __isnum(b)) return mk_num(a.num + b.num);
  __die2("cannot add", a, b);
  return mk_nothing();
}
static Val __arith(char op, Val a, Val b) {
  a = __force(a); b = __force(b);
  if (a.tag == T_TENSOR || b.tag == T_TENSOR)
    return __tensor_binop_go(op, a, b);
  if (!__isnum(a) || !__isnum(b)) {
    char m[32]; const char *pre = "cannot apply '";
    int i = 0; while (pre[i]) { m[i] = pre[i]; i++; }
    m[i++] = op; m[i++] = '\''; m[i++] = ' '; m[i++] = 't'; m[i++] = 'o'; m[i] = 0;
    __die2(m, a, b);
  }
  double x = a.num, y = b.num;
  switch (op) {
    case '-': return mk_num(x - y);
    case '*': return mk_num(x * y);
    case '/':
      if (y == 0) die("ARITHMETIC FAULT: division by zero \xe2\x80\x94 nothing can be divided into zero parts");
      return mk_num(x / y);
  }
  return mk_nothing();
}
static Val __mod(Val a, Val b) {
  a = __force(a); b = __force(b);
  if (a.tag == T_TENSOR || b.tag == T_TENSOR)
    die("'%' is not a whole-tensor operation \xe2\x80\x94 tensors "
        "support + - * / element-wise, dot and matmul");
  if (!__isnum(a) || !__isnum(b)) __die2("cannot apply '%' to", a, b);
  double x = a.num, y = b.num;
  if (y == 0) die("ARITHMETIC FAULT: division by zero \xe2\x80\x94 nothing can be divided into zero parts");
  double r = x - __builtin_trunc(x / y) * y; /* C remainder (fmod) */
  if (r != 0 && ((r < 0) != (y < 0))) r += y; /* Python floor-mod */
  return mk_num(r);
}
static Val __neg(Val a) {
  a = __force(a);
  if (a.tag == T_TENSOR) return __tensor_neg_go(a);
  if (__isnum(a)) return mk_num(-a.num);
  __die2("cannot negate", a, mk_nothing());
  return mk_nothing();
}
/* UTF-8 codepoint helpers: Eri text is a Python str */
static int __cp_count(const char *s, int n) {
  int c = 0;
  for (int i = 0; i < n; i++) if ((s[i] & 0xC0) != 0x80) c++;
  return c;
}
static int __cp_offset(const char *s, int n, int idx) { /* byte offset of cp idx */
  int c = 0;
  for (int i = 0; i < n; i++) {
    if ((s[i] & 0xC0) != 0x80) { if (c == idx) return i; c++; }
  }
  return n;
}
static Val __index(Val obj, Val idx) {
  obj = __force(obj); idx = __force(idx);  /* indexing observes both */
  if (obj.tag == T_LIST) {
    if (!__isnum(idx)) __die2("cannot read index", idx, mk_str("here"));
    long i = (long)idx.num;
    if (i < 0) i += obj.list->len;
    if (i < 0 || i >= obj.list->len) __die2("cannot read index", idx, mk_str("here"));
    return obj.list->items[i];
  }
  if (obj.tag == T_STR) {
    if (!__isnum(idx)) __die2("cannot read index", idx, mk_str("here"));
    int n = __cp_count(obj.str, obj.slen);
    long i = (long)idx.num;
    if (i < 0) i += n;
    if (i < 0 || i >= n) __die2("cannot read index", idx, mk_str("here"));
    int off = __cp_offset(obj.str, obj.slen, (int)i);
    int end = __cp_offset(obj.str, obj.slen, (int)i + 1);
    return mk_strn(obj.str + off, end - off);
  }
  if (obj.tag == T_REC) {
    if (idx.tag != T_STR) __die2("cannot read index", idx, mk_str("here"));
    Val out;
    if (__rec_get(obj.rec, idx.str, &out)) return out;
    __die2("cannot read index", idx, mk_str("here"));
  }
  __die2("cannot read index", idx, mk_str("here"));
  return mk_nothing();
}
static Val __index_key(Val obj, const char *key) {
  if (obj.tag == T_REC) {
    Val out;
    if (__rec_get(obj.rec, key, &out)) return out;
  }
  SB sb = {0, 0, 0};
  sb_put(&sb, "cannot read index "); sb_put(&sb, key); sb_put(&sb, " here");
  die(sb.buf);
  return mk_nothing();
}
static const char *__validate_by_id(int id, Val rec);
static void __setindex(Val obj, Val idx, Val v) {
  if (obj.tag == T_LIST) {
    if (!__isnum(idx)) __die2("cannot write index", idx, mk_str("here"));
    long i = (long)idx.num;
    if (i < 0) i += obj.list->len;
    if (i < 0 || i >= obj.list->len) __die2("cannot write index", idx, mk_str("here"));
    obj.list->items[i] = v;
    return;
  }
  if (obj.tag == T_REC) {
    if (idx.tag != T_STR) __die2("cannot write index", idx, mk_str("here"));
    Val old; int had = __rec_get(obj.rec, idx.str, &old);
    __rec_set(obj.rec, idx.str, v);
    if (obj.rec->shape) {
      const char *e = __validate_by_id(obj.rec->shape, obj);
      if (e) {
        if (had) __rec_set(obj.rec, idx.str, old);
        die(e);
      }
    }
    return;
  }
  __die2("cannot write index", idx, mk_str("here"));
}
static Val __shape_make(int id, const char *name, Val rec) {
  const char *e = __validate_by_id(id, rec);
  if (e) die(e);
  rec.rec->shape = id;
  SB sb = {0, 0, 0};
  sb_put(&sb, name); sb_put(&sb, " made \xe2\x80\x94 valid by construction");
  __receipt("shape", sb.buf);
  return rec;
}
static Val __iter_list(Val v) {
  v = __force(v);  /* iterating is an observation */
  if (v.tag == T_LIST) return v;
  if (v.tag == T_STR) {
    Val r = mk_list();
    int n = __cp_count(v.str, v.slen);
    for (int i = 0; i < n; i++) {
      int off = __cp_offset(v.str, v.slen, i);
      int end = __cp_offset(v.str, v.slen, i + 1);
      __list_store(r.list, mk_strn(v.str + off, end - off));
    }
    return r;
  }
  if (v.tag == T_REC) {
    Val r = mk_list();
    for (int i = 0; i < v.rec->len; i++) __list_store(r.list, mk_str(v.rec->keys[i]));
    return r;
  }
  SB sb = {0, 0, 0};
  sb_put(&sb, "cannot iterate over "); sb_put(&sb, __fmt(v));
  die(sb.buf);
  return mk_nothing();
}
static void __print(Val v) {
  char *s = __fmt(v);
  host_out(s, __strlen(s));
  host_out("\n", 1);
}
/* ---- grants, budgets, pay, the denied-net judgement, lazy ----
   Ported from erin's GAP G7 runtime (BETTER W1B): grants are
   runtime state gating pay exactly as the interpreter's _need;
   budgets on powers are the interpreter's _spend; pay keeps no
   persistent state — a grant check, an amount judgement, a
   budget charge and one power receipt whose detail formats the
   amount with the SS11 canonical formatter. */
#define MAX_CAPS 24
static char __grants[MAX_CAPS][32];
static int __ngrants = 0;
static void __grant_add(const char *cap) {
  for (int i = 0; i < __ngrants; i++)
    if (__strcmp(__grants[i], cap) == 0) return;
  if (__ngrants < MAX_CAPS) {
    unsigned int n = __strlen(cap); if (n > 31) n = 31;
    memcpy(__grants[__ngrants], cap, n); __grants[__ngrants][n] = 0;
    __ngrants++;
  }
}
static int __has_grant(const char *cap) {
  for (int i = 0; i < __ngrants; i++)
    if (__strcmp(__grants[i], cap) == 0) return 1;
  return 0;
}
static void __need(const char *cap, const char *fname) {
  if (!__has_grant(cap)) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "CAPABILITY DENIED: "); sb_put(&sb, fname);
    sb_put(&sb, "() needs 'grant "); sb_put(&sb, cap);
    sb_put(&sb, "' at the top of the program");
    die(sb.buf);
  }
}
typedef struct { char cap[32]; int has_limit; double limit;
                 double spent; double par_spent, par_share; }
  PBudget;
static PBudget __pbudgets[MAX_CAPS];
static int __npbudgets = 0;
static PBudget *__budget_find(const char *cap, int create) {
  for (int i = 0; i < __npbudgets; i++)
    if (__strcmp(__pbudgets[i].cap, cap) == 0) return &__pbudgets[i];
  if (!create || __npbudgets >= MAX_CAPS) return (PBudget *)0;
  PBudget *b = &__pbudgets[__npbudgets++];
  unsigned int n = __strlen(cap); if (n > 31) n = 31;
  memcpy(b->cap, cap, n); b->cap[n] = 0;
  b->has_limit = 0; b->limit = 0; b->spent = 0;
  return b;
}
static void __budget_decl(const char *cap, Val v) {
  v = __force(v);
  if (v.tag != T_NUM) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "BUDGET BROKEN: 'budget "); sb_put(&sb, cap);
    sb_put(&sb, "' must be a number, got "); sb_put(&sb, __fmt(v));
    sb_put(&sb, " \xe2\x80\x94 a budget is a number or it is nothing");
    die(sb.buf);
  }
  PBudget *b = __budget_find(cap, 1);
  if (b) { b->limit = v.num; b->has_limit = 1; }
}
static int __par_active = 0, __in_branch = 0, __par_idx = 0;
static void __spend(const char *cap, double amount) {
  PBudget *b = __budget_find(cap, 1);
  if (!b) return;
  if (__par_active && __in_branch) {
    /* a charge inside a branch lands against the branch's
       PARTITION of the remaining budget (SPEC SS13) */
    b->par_spent += amount;
    if (b->has_limit && b->par_spent > b->par_share) {
      SB sb = {0, 0, 0};
      char ib[16]; int tn = 0, t = __par_idx;
      if (!t) ib[tn++] = '0';
      { char tmp[16]; int m = 0; while (t) { tmp[m++] = (char)('0' + t % 10); t /= 10; }
        while (m) ib[tn++] = tmp[--m]; }
      ib[tn] = 0;
      sb_put(&sb, "BUDGET EXCEEDED: branch "); sb_put(&sb, ib);
      sb_put(&sb, " of a parallel block tried to reach ");
      sb_put(&sb, __fmt_num(b->par_spent));
      sb_put(&sb, " against 'budget "); sb_put(&sb, cap);
      sb_putc(&sb, ' '); sb_put(&sb, __fmt_num(b->limit));
      sb_put(&sb, "' \xe2\x80\x94 its partition of the remaining "
             "budget is ");
      sb_put(&sb, __fmt_num(b->par_share));
      sb_put(&sb, ", and an unspent partition does not flow to "
             "sibling branches");
      die(sb.buf);
    }
    return;
  }
  b->spent += amount;
  if (b->has_limit && b->spent > b->limit) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "BUDGET EXCEEDED: the program declared 'budget ");
    sb_put(&sb, cap); sb_putc(&sb, ' ');
    sb_put(&sb, __fmt_num(b->limit));
    sb_put(&sb, "' but tried to reach ");
    sb_put(&sb, __fmt_num(b->spent));
    die(sb.buf);
  }
}
static double __checked_amount(Val v, const char *who) {
  v = __force(v);
  if (v.tag != T_NUM || v.num <= 0) {
    SB sb = {0, 0, 0};
    sb_put(&sb, who); sb_put(&sb, " REFUSED: the amount must be "
           "positive, got "); sb_put(&sb, __fmt(v));
    die(sb.buf);
  }
  return v.num;
}
static const char *__vtext(Val v) {
  /* the interpreter's str() of a power argument: text is
     itself; anything else goes through the canonical fmt */
  if (v.tag == T_STR) return v.str;
  return __fmt(v);
}
static void __arity(const char *name, int n, int want);
static Val __b_pay(int n, Val *a) {
  __arity("pay", n, 2);
  __need("money", "pay");
  double amt = __checked_amount(a[0], "PAY");
  __spend("money", amt);
  SB sb = {0, 0, 0};
  sb_put(&sb, "pay "); sb_put(&sb, __fmt_num(amt));
  sb_put(&sb, " to "); sb_put(&sb, __vtext(__force(a[1])));
  __receipt("power", sb.buf);
  return mk_num(amt);
}
/* The CAPABILITY DENIED judgement for net powers, compiled
   only into a program that grants `net` nowhere (codegen
   checks the static grant set): the interpreter's builtin can
   do exactly one thing there — judge the missing grant after
   its arguments are evaluated — so that is what this does.
   The granted form stays refused by name in codegen. */
static Val __power_nogrant(const char *cap, const char *fname,
                           int n, Val *a) {
  (void)n; (void)a;
  __need(cap, fname);
  return mk_nothing();
}
/* ---- lazy: scalar render-on-observation over global captures ----
   The thunk is a generated C function reading only globals
   (codegen refuses a lazy capturing a function local by name:
   a WASM frame's slots die with the frame, a promise may not).
   The state machine is the interpreter's (pending -> rendering
   -> rendered); rendering seals its render receipt after the
   thunk's own effects, exactly as the interpreter seals it.
   No fault-catching frame is needed: eriw's die() exits the
   run, which is the interpreter's observable outcome for a
   faulted render too (the promise-reset only matters if the
   fault is caught, and nothing in the carried subset catches
   faults — atomic, the one catcher, stays refused). */
struct Lazy { int state; Val value; Val (*thunk)(void);
              const char *src; };
static Val mk_lazy(Val (*thunk)(void), const char *src) {
  Val v = mk_nothing(); v.tag = T_LAZY;
  v.lazy = (Lazy *)__alloc(sizeof(Lazy));
  v.lazy->state = 0; v.lazy->value = mk_nothing();
  v.lazy->thunk = thunk; v.lazy->src = src;
  return v;
}
static Val __force(Val v) {
  if (v.tag != T_LAZY) return v;
  Lazy *o = v.lazy;
  if (o->state == 2) return o->value;
  if (o->state == 1)
    die("LAZY LOOP: a lazy value was observed while it was "
        "rendering \xe2\x80\x94 a value cannot observe itself");
  o->state = 1;
  Val r = o->thunk();
  while (r.tag == T_LAZY) r = __force(r);
  o->value = r;
  o->state = 2;
  SB sb = {0, 0, 0};
  sb_put(&sb, "lazy rendered: "); sb_put(&sb, o->src);
  __receipt("render", sb.buf);
  return r;
}
static Val __die_val(const char *m) { die(m); return mk_nothing(); }
/* ---- parallel (SPEC SS13): the declared-order discipline ----
   The interpreter's semantics ARE declared order: branches
   run one at a time in the order written, receipts and prints
   merge in that order, results collect in that order — so a
   sequential carry is the semantics, not an approximation of
   it. What codegen adds around the branches: the entry
   receipt with each declared budget's partition (remaining
   split equally, floor division, remainder held by the
   block), the per-branch partition charge in __spend, the
   spent merge at each branch's end, and the join receipt.
   A branch fault dies in place: the interpreter merges the
   branches up to the fault and re-raises with the same fault
   name — sequentially, the receipts and prints up to the
   fault are already exactly those, and the run halts either
   way, so the merge-on-fault is unobservable. */
static void __parallel_begin(int n) {
  if (__in_branch)
    die("PARALLEL REFUSED: 'parallel' cannot run inside a "
        "branch of a parallel block \xe2\x80\x94 parallel "
        "blocks do not nest (the partition rule is defined "
        "one level deep)");
  __par_active = 1;
  SB sb = {0, 0, 0};
  char nb[16]; int tn = 0, t = n;
  if (!t) nb[tn++] = '0';
  { char tmp[16]; int m = 0; while (t) { tmp[m++] = (char)('0' + t % 10); t /= 10; }
    while (m) nb[tn++] = tmp[--m]; }
  nb[tn] = 0;
  sb_put(&sb, "parallel block: "); sb_put(&sb, nb);
  sb_put(&sb, " branches; budget partitions: ");
  int any = 0;
  for (int i = 0; i < __npbudgets; i++) {
    PBudget *b = &__pbudgets[i];
    if (!b->has_limit) continue;
    double remaining = b->limit - b->spent;
    double share = __builtin_floor(remaining / n);
    b->par_share = share; b->par_spent = 0;
    if (any) sb_put(&sb, ", ");
    any = 1;
    sb_put(&sb, b->cap); sb_putc(&sb, ' ');
    sb_put(&sb, __fmt_num(share));
    sb_put(&sb, " each of ");
    sb_put(&sb, __fmt_num(remaining));
    sb_put(&sb, " remaining");
  }
  if (!any) sb_put(&sb, "no budgets declared");
  __receipt("parallel", sb.buf);
}
static void __par_branch(int idx) {
  __par_idx = idx; __in_branch = 1;
  for (int i = 0; i < __npbudgets; i++) __pbudgets[i].par_spent = 0;
}
static void __par_merge(void) {
  for (int i = 0; i < __npbudgets; i++) {
    __pbudgets[i].spent += __pbudgets[i].par_spent;
    __pbudgets[i].par_spent = 0;
  }
  __in_branch = 0;
}
static void __parallel_join(int n) {
  SB sb = {0, 0, 0};
  char nb[16]; int tn = 0, t = n;
  if (!t) nb[tn++] = '0';
  { char tmp[16]; int m = 0; while (t) { tmp[m++] = (char)('0' + t % 10); t /= 10; }
    while (m) nb[tn++] = tmp[--m]; }
  nb[tn] = 0;
  sb_put(&sb, "parallel join: "); sb_put(&sb, nb);
  sb_put(&sb, " branch results collected in declared order");
  __receipt("parallel", sb.buf);
  __par_active = 0;
}
/* ---------------- carried builtins ---------------- */
static void __arity(const char *name, int n, int want) {
  if (n == want) return;
  SB sb = {0, 0, 0};
  sb_put(&sb, name); sb_put(&sb, "() takes ");
  char tmp[16]; int tn = 0, t = want;
  if (!t) tmp[tn++] = '0';
  while (t) { tmp[tn++] = (char)('0' + t % 10); t /= 10; }
  while (tn) sb_putc(&sb, tmp[--tn]);
  sb_put(&sb, " argument(s)");
  die(sb.buf);
}
static Val __b_len(int n, Val *a) {
  __arity("len", n, 1);
  Val v = a[0];
  if (v.tag == T_STR) return mk_num(__cp_count(v.str, v.slen));
  if (v.tag == T_LIST) return mk_num(v.list->len);
  if (v.tag == T_REC) return mk_num(v.rec->len);
  __die2("len of", v, mk_str("is not defined"));
  return mk_nothing();
}
static Val __b_push(int n, Val *a) {
  __arity("push", n, 2);
  if (a[0].tag != T_LIST) __die2("push onto non-list", a[0], mk_nothing());
  __list_store(a[0].list, a[1]);
  return a[0];
}
static Val __b_keys(int n, Val *a) {
  __arity("keys", n, 1);
  if (a[0].tag != T_REC) __die2("keys of non-record", a[0], mk_nothing());
  Val r = mk_list();
  for (int i = 0; i < a[0].rec->len; i++) __list_store(r.list, mk_str(a[0].rec->keys[i]));
  return r;
}
static Val __b_range(int n, Val *a) {
  __arity("range", n, 1);
  if (!__isnum(a[0])) __die2("range of", a[0], mk_str("is not a number"));
  Val r = mk_list();
  long lim = (long)a[0].num;
  for (long i = 0; i < lim; i++) __list_store(r.list, mk_num((double)i));
  return r;
}
static Val __b_case(int n, Val *a, int upper) {
  __arity(upper ? "upper" : "lower", n, 1);
  const char *s = a[0].tag == T_STR ? a[0].str : __fmt(a[0]);
  int len = a[0].tag == T_STR ? a[0].slen : (int)__strlen(s);
  char *out = __dupn(s, (unsigned int)len);
  for (int i = 0; i < len; i++) {
    char c = out[i];
    if (upper && c >= 'a' && c <= 'z') out[i] = (char)(c - 32);
    if (!upper && c >= 'A' && c <= 'Z') out[i] = (char)(c + 32);
  }
  return mk_strn(out, len);
}
static Val __b_split(int n, Val *a) {
  __arity("split", n, 2);
  const char *s = a[0].tag == T_STR ? a[0].str : __fmt(a[0]);
  int sl = a[0].tag == T_STR ? a[0].slen : (int)__strlen(s);
  const char *sep = a[1].tag == T_STR ? a[1].str : __fmt(a[1]);
  int sepl = a[1].tag == T_STR ? a[1].slen : (int)__strlen(sep);
  if (sepl == 0) die("split separator cannot be empty");
  Val r = mk_list();
  int start = 0;
  for (int i = 0; i + sepl <= sl; i++) {
    if (memcmp(s + i, sep, (unsigned int)sepl) == 0) {
      __list_store(r.list, mk_strn(s + start, i - start));
      i += sepl - 1; start = i + 1;
    }
  }
  __list_store(r.list, mk_strn(s + start, sl - start));
  return r;
}
static Val __b_join(int n, Val *a) {
  __arity("join", n, 2);
  if (a[0].tag != T_LIST) die("join needs a list and a text separator");
  const char *sep = a[1].tag == T_STR ? a[1].str : __fmt(a[1]);
  SB sb = {0, 0, 0};
  for (int i = 0; i < a[0].list->len; i++) {
    if (i) sb_put(&sb, sep);
    sb_put(&sb, __fmt(a[0].list->items[i]));
  }
  return mk_strn(sb.buf ? sb.buf : "", (int)sb.len);
}
static Val __b_contains(int n, Val *a) {
  __arity("contains", n, 2);
  if (a[0].tag == T_STR && a[1].tag == T_STR) {
    if (a[1].slen == 0) return mk_bool(1);
    for (int i = 0; i + a[1].slen <= a[0].slen; i++)
      if (memcmp(a[0].str + i, a[1].str, (unsigned int)a[1].slen) == 0)
        return mk_bool(1);
    return mk_bool(0);
  }
  if (a[0].tag == T_LIST) {
    for (int i = 0; i < a[0].list->len; i++)
      if (__eq(a[0].list->items[i], a[1])) return mk_bool(1);
    return mk_bool(0);
  }
  if (a[0].tag == T_REC && a[1].tag == T_STR) {
    Val tmp; return mk_bool(__rec_get(a[0].rec, a[1].str, &tmp));
  }
  __die2("contains is not defined for", a[0], mk_nothing());
  return mk_nothing();
}
static Val __b_type_of(int n, Val *a) {
  __arity("type_of", n, 1);
  return mk_str(__type_of(a[0]));
}
static double __parse_num(const char *s, int len, int *ok) {
  /* Python int()/float() shapes, common cases: optional sign,
     digits, optional fraction/exponent */
  int i = 0; *ok = 0;
  while (i < len && (s[i] == ' ' || s[i] == '\t')) i++;
  int neg = 0;
  if (i < len && (s[i] == '+' || s[i] == '-')) { neg = s[i] == '-'; i++; }
  double v = 0; int any = 0;
  while (i < len && s[i] >= '0' && s[i] <= '9') { v = v * 10 + (s[i] - '0'); i++; any = 1; }
  if (i < len && s[i] == '.') {
    i++; double sc = 0.1;
    while (i < len && s[i] >= '0' && s[i] <= '9') { v += (s[i] - '0') * sc; sc /= 10; i++; any = 1; }
  }
  if (!any) return 0;
  if (i < len && (s[i] == 'e' || s[i] == 'E')) {
    i++; int eneg = 0;
    if (i < len && (s[i] == '+' || s[i] == '-')) { eneg = s[i] == '-'; i++; }
    int e = 0, eany = 0;
    while (i < len && s[i] >= '0' && s[i] <= '9') { e = e * 10 + (s[i] - '0'); i++; eany = 1; }
    if (!eany) return 0;
    double f = 1; for (int j = 0; j < e; j++) f *= 10;
    v = eneg ? v / f : v * f;
  }
  while (i < len && (s[i] == ' ' || s[i] == '\t')) i++;
  if (i != len) return 0;
  *ok = 1;
  return neg ? -v : v;
}
static Val __b_to_number(int n, Val *a) {
  __arity("to_number", n, 1);
  Val v = a[0];
  if (v.tag == T_NUM) return v;
  if (v.tag == T_BOOL) return mk_num(v.num);
  if (v.tag == T_STR) {
    int ok; double d = __parse_num(v.str, v.slen, &ok);
    if (ok) return mk_num(d);
  }
  SB sb = {0, 0, 0};
  sb_put(&sb, "to_number("); sb_put(&sb, __fmt(v)); sb_put(&sb, ") is not a number");
  die(sb.buf);
  return mk_nothing();
}
'''


TENSOR_C = r'''
/* ================= tensors (v1.13) + autograd =================
   Carried by the BETTER W1B completeness pass, ported from
   eri3's tensor block in eriw's value discipline: dense
   doubles, shape in the value, every verb sealing the
   interpreter's own tensor receipt (detail + digest2:xxh64
   over shape-string | packed little-endian doubles), and the
   graph node riding on each result so gradients() walks the
   same backward rules. NaN is canonicalized on store and at
   the interpreter's own canon points. */
static double __canon(double x) {
  if (x != x) { union { uint64_t u; double d; } un; un.u = 0x7FF8000000000000ULL; return un.d; }
  return x;
}
static double __fdiv(double x, double y) {
  if (y == 0) {
    if (x == 0 || x != x) return __canon(0.0 / 0.0);
    double s = (x < 0 || (x == 0 && (1.0 / x) < 0)) ? -1.0 : 1.0;
    if (y < 0 || (1.0 / y) < 0) s = -s;
    union { uint64_t u; double d; } un; un.u = s < 0 ? 0xFFF0000000000000ULL : 0x7FF0000000000000ULL;
    return un.d;
  }
  return __canon(x / y);
}
static void __sb_int(SB *sb, long v) {
  char tmp[24]; int tn = 0;
  if (v < 0) { sb_putc(sb, '-'); v = -v; }
  if (!v) tmp[tn++] = '0';
  while (v) { tmp[tn++] = (char)('0' + v % 10); v /= 10; }
  while (tn) sb_putc(sb, tmp[--tn]);
}
static char *__shape_str(Tensor *t) {
  SB sb = {0, 0, 0}; sb_putc(&sb, '[');
  for (int i = 0; i < t->ndim; i++) {
    if (i) sb_put(&sb, ", ");
    __sb_int(&sb, t->dims[i]);
  }
  sb_putc(&sb, ']');
  return sb.buf ? sb.buf : __dup("[]");
}
static int __shape_size(int ndim, const int *dims) {
  long s = 1;
  for (int i = 0; i < ndim; i++) s *= dims[i];
  return (int)s;
}
static Val __mk_tensor(int ndim, const int *dims, const double *data) {
  Tensor *t = (Tensor *)__alloc(sizeof(Tensor));
  memset(t, 0, sizeof(Tensor));
  t->ndim = ndim;
  for (int i = 0; i < ndim; i++) t->dims[i] = dims[i];
  t->size = __shape_size(ndim, dims);
  t->data = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
  for (int i = 0; i < t->size; i++) t->data[i] = __canon(data[i]);
  Val v = mk_nothing(); v.tag = T_TENSOR; v.tensor = t;
  return v;
}
static Val __gop(Val r, const char *op, Val a, Val b, int has_b, int aux) {
  Tensor *t = r.tensor;
  unsigned int n = __strlen(op); if (n > 15) n = 15;
  memcpy(t->op, op, n); t->op[n] = 0;
  t->in0 = a; t->in1 = has_b ? b : mk_nothing();
  t->has_graph = 1; t->aux = aux;
  return r;
}
/* XXH64 (digest version 2): the published algorithm, seed 0,
   one-shot over the canonical stream — the same function
   eri3 computes and erin streams. */
#define __XXP1 11400714785074694791ULL
#define __XXP2 14029467366897019727ULL
#define __XXP3 1609587929392839161ULL
#define __XXP4 9650029242287828579ULL
#define __XXP5 2870177450012600261ULL
static uint64_t __rotl64(uint64_t x, int r) { return (x << r) | (x >> (64 - r)); }
static uint64_t __xxround(uint64_t acc, uint64_t lane) {
  acc += lane * __XXP2; return __rotl64(acc, 31) * __XXP1;
}
static uint64_t __xxmerge(uint64_t h, uint64_t v) {
  h ^= __xxround(0, v); return h * __XXP1 + __XXP4;
}
static uint64_t __xxh64(const unsigned char *p, size_t len) {
  const unsigned char *end = p + len;
  uint64_t h;
  if (len >= 32) {
    uint64_t v1 = __XXP1 + __XXP2, v2 = __XXP2, v3 = 0, v4 = 0 - __XXP1;
    do {
      uint64_t l; memcpy(&l, p, 8); v1 = __xxround(v1, l);
      memcpy(&l, p + 8, 8); v2 = __xxround(v2, l);
      memcpy(&l, p + 16, 8); v3 = __xxround(v3, l);
      memcpy(&l, p + 24, 8); v4 = __xxround(v4, l);
      p += 32;
    } while (p <= end - 32);
    h = __rotl64(v1, 1) + __rotl64(v2, 7) + __rotl64(v3, 12) + __rotl64(v4, 18);
    h = __xxmerge(h, v1); h = __xxmerge(h, v2);
    h = __xxmerge(h, v3); h = __xxmerge(h, v4);
  } else h = __XXP5;
  h += (uint64_t)len;
  while (end - p >= 8) {
    uint64_t l; memcpy(&l, p, 8);
    h ^= __xxround(0, l); h = __rotl64(h, 27) * __XXP1 + __XXP4; p += 8;
  }
  if (end - p >= 4) {
    uint32_t l; memcpy(&l, p, 4);
    h ^= (uint64_t)l * __XXP1; h = __rotl64(h, 23) * __XXP2 + __XXP3; p += 4;
  }
  while (p < end) { h ^= (uint64_t)(*p) * __XXP5; h = __rotl64(h, 11) * __XXP1; p++; }
  h ^= h >> 33; h *= __XXP2; h ^= h >> 29; h *= __XXP3; h ^= h >> 32;
  return h;
}
static void __tdigest_hex(Tensor **parts, int np, char out[17]) {
  SB sb = {0, 0, 0};
  for (int i = 0; i < np; i++) {
    sb_put(&sb, __shape_str(parts[i]));
    sb_putc(&sb, '|');
    sb_putn(&sb, (const char *)parts[i]->data,
            (unsigned int)parts[i]->size * 8);
  }
  uint64_t h = __xxh64((const unsigned char *)(sb.buf ? sb.buf : ""), sb.len);
  static const char *H = "0123456789abcdef";
  for (int i = 0; i < 8; i++) {
    out[2 * i] = H[(h >> (60 - 8 * i)) & 15];
    out[2 * i + 1] = H[(h >> (56 - 8 * i)) & 15];
  }
  out[16] = 0;
}
static void __treceipt(const char *detail, Tensor **parts, int np) {
  char hex[17]; __tdigest_hex(parts, np, hex);
  SB sb = {0, 0, 0};
  sb_put(&sb, detail); sb_put(&sb, " digest2:xxh64:"); sb_put(&sb, hex);
  __receipt("tensor", sb.buf);
}
static void __tfmt_rec(SB *sb, Tensor *t, int dim, int off) {
  sb_putc(sb, '[');
  if (t->ndim == 0) { sb_put(sb, __fmt_num(t->data[0])); sb_putc(sb, ']'); return; }
  if (dim == t->ndim - 1) {
    for (int i = 0; i < t->dims[dim]; i++) {
      if (i) sb_put(sb, ", ");
      sb_put(sb, __fmt_num(t->data[off + i]));
    }
  } else {
    int stride = 1;
    for (int k = dim + 1; k < t->ndim; k++) stride *= t->dims[k];
    for (int i = 0; i < t->dims[dim]; i++) {
      if (i) sb_put(sb, ", ");
      __tfmt_rec(sb, t, dim + 1, off + i * stride);
    }
  }
  sb_putc(sb, ']');
}
static char *__tensor_fmt(Val v) {
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor "); sb_put(&sb, __shape_str(v.tensor));
  sb_putc(&sb, ' ');
  __tfmt_rec(&sb, v.tensor, 0, 0);
  return sb.buf;
}
static int __tensor_eq(Val a, Val b) {
  if (a.tag != T_TENSOR || b.tag != T_TENSOR) return 0;
  Tensor *x = a.tensor, *y = b.tensor;
  if (x->ndim != y->ndim || x->size != y->size) return 0;
  for (int i = 0; i < x->ndim; i++) if (x->dims[i] != y->dims[i]) return 0;
  for (int i = 0; i < x->size; i++) if (x->data[i] != y->data[i]) return 0;
  return 1;
}
static Tensor *__need_tensor(Val v, const char *who) {
  if (v.tag != T_TENSOR) {
    SB sb = {0, 0, 0};
    sb_put(&sb, who); sb_put(&sb, " needs a tensor, got ");
    sb_put(&sb, __type_of(v));
    die(sb.buf);
  }
  return v.tensor;
}
static void __tensor_charge(Tensor *t) {
  if (t->size > 268435456) die("TENSOR TOO LARGE: a tensor may "
    "hold at most 268435456 elements");
}
static double __exp1(double x) {
  /* exp for softmax: range-reduce by ln2 (hi/lo split), a
     degree-13 Taylor core on |r| <= 0.35, scaling by 2^k in
     the exponent bits. Correctly rounded in the cases the
     corpus seals; a last-ulp difference on an adversarial
     input would show in a softmax digest — named residue. */
  if (x != x) return x;
  if (x < -745) return 0;
  if (x > 709) { union { uint64_t u; double d; } un; un.u = 0x7FF0000000000000ULL; return un.d; }
  double kd = x * 1.4426950408889634;
  long k = (long)(kd >= 0 ? kd + 0.5 : kd - 0.5);
  double r = x - k * 6.93147180369123816490e-01
               - k * 1.90821492927058770002e-10;
  double s = 1.0, term = 1.0;
  for (int i = 1; i <= 13; i++) { term *= r / i; s += term; }
  if (k == 0) return s;
  union { uint64_t u; double d; } un;
  if (k > -1022 && k < 1023) {
    un.u = (uint64_t)(k + 1023) << 52;
    return s * un.d;
  }
  /* subnormal / overflow edges: split the scaling */
  long k1 = k / 2, k2 = k - k1;
  un.u = (uint64_t)(k1 + 1023) << 52; double f1 = un.d;
  un.u = (uint64_t)(k2 + 1023) << 52;
  return s * f1 * un.d;
}
/* ---- construction ---- */
typedef struct { int nd; int dims[8]; double *data; int size; } TFlat;
static int __tflat(Val v, TFlat *f) {
  if (v.tag == T_NUM || v.tag == T_BOOL) {
    f->nd = 0; f->size = 1;
    f->data = (double *)__alloc(sizeof(double));
    f->data[0] = v.num;
    return 1;
  }
  if (v.tag != T_LIST) return 0;
  if (v.list->len == 0) {
    f->nd = 1; f->dims[0] = 0; f->size = 0;
    f->data = (double *)__alloc(sizeof(double));
    return 1;
  }
  TFlat first; memset(&first, 0, sizeof first);
  if (!__tflat(v.list->items[0], &first)) return 0;
  if (first.nd + 1 > 8) return 0;
  f->nd = first.nd + 1;
  f->dims[0] = v.list->len;
  for (int i = 0; i < first.nd; i++) f->dims[i + 1] = first.dims[i];
  f->size = first.size * v.list->len;
  f->data = (double *)__alloc(sizeof(double) * (unsigned int)(f->size > 0 ? f->size : 1));
  memcpy(f->data, first.data, sizeof(double) * (unsigned int)first.size);
  for (int k = 1; k < v.list->len; k++) {
    TFlat cf; memset(&cf, 0, sizeof cf);
    if (!__tflat(v.list->items[k], &cf)) return 0;
    if (cf.nd != first.nd || cf.size != first.size) return 0;
    for (int i = 0; i < cf.nd; i++) if (cf.dims[i] != first.dims[i]) return 0;
    memcpy(f->data + k * first.size, cf.data, sizeof(double) * (unsigned int)cf.size);
  }
  return 1;
}
static Val __b_tensor(int n, Val *a) {
  if (n < 1 || n > 2) die("tensor takes data, or flat data "
    "and a shape \xe2\x80\x94 tensor([1, 2, 3]) or "
    "tensor([1, 2, 3, 4], [2, 2])");
  if (n == 1 && a[0].tag == T_TENSOR) {
    Tensor *src = a[0].tensor;
    Val r = __mk_tensor(src->ndim, src->dims, src->data);
    __tensor_charge(r.tensor);
    SB sb = {0, 0, 0};
    sb_put(&sb, "tensor made "); sb_put(&sb, __shape_str(r.tensor));
    Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
    return r;
  }
  if (n == 1 || n == 2) {
    TFlat f; memset(&f, 0, sizeof f);
    if (!__tflat(a[0], &f))
      die("TENSOR SHAPE MISMATCH: tensor data is not a "
          "rectangular nest of numbers");
    if (n == 2) {
      if (a[1].tag != T_LIST)
        die("tensor shape must be a list of whole numbers");
      int dims[8]; int nd = a[1].list->len;
      if (nd > 8) die("tensor shapes have at most 8 dimensions");
      for (int i = 0; i < nd; i++) {
        Val d = __force(a[1].list->items[i]);
        if (d.tag != T_NUM || d.num < 0 || d.num != __builtin_floor(d.num))
          die("tensor shape must be a list of whole numbers");
        dims[i] = (int)d.num;
      }
      if (__shape_size(nd, dims) != f.size) {
        SB sb = {0, 0, 0};
        sb_put(&sb, "TENSOR SHAPE MISMATCH: tensor data has ");
        __sb_int(&sb, f.size);
        sb_put(&sb, " element(s) but the shape needs ");
        __sb_int(&sb, __shape_size(nd, dims));
        die(sb.buf);
      }
      Val r = __mk_tensor(nd, dims, f.data);
      __tensor_charge(r.tensor);
      SB sb = {0, 0, 0};
      sb_put(&sb, "tensor made "); sb_put(&sb, __shape_str(r.tensor));
      Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
      return r;
    }
    Val r = __mk_tensor(f.nd, f.dims, f.data);
    __tensor_charge(r.tensor);
    SB sb = {0, 0, 0};
    sb_put(&sb, "tensor made "); sb_put(&sb, __shape_str(r.tensor));
    Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
    return r;
  }
  die("tensor takes data, or flat data and a shape");
  return mk_nothing();
}
static int __parse_shape(Val v, const char *who, int *dims) {
  if (v.tag != T_LIST) {
    SB sb = {0, 0, 0};
    sb_put(&sb, who); sb_put(&sb, " takes a shape list");
    die(sb.buf);
  }
  if (v.list->len > 8) die("tensor shapes have at most 8 dimensions");
  for (int i = 0; i < v.list->len; i++) {
    Val d = __force(v.list->items[i]);
    if (d.tag != T_NUM || d.num < 0 || d.num != __builtin_floor(d.num)) {
      SB sb = {0, 0, 0};
      sb_put(&sb, who); sb_put(&sb, " shape must be whole numbers");
      die(sb.buf);
    }
    dims[i] = (int)d.num;
  }
  return v.list->len;
}
static Val __b_filled(int n, Val *a, double value, const char *who) {
  __arity(who, n, 1);
  int dims[8]; int nd = __parse_shape(a[0], who, dims);
  int size = __shape_size(nd, dims);
  double *data = (double *)__alloc(sizeof(double) * (unsigned int)(size > 0 ? size : 1));
  for (int i = 0; i < size; i++) data[i] = value;
  Val r = __mk_tensor(nd, dims, data);
  __tensor_charge(r.tensor);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor "); sb_put(&sb, who); sb_putc(&sb, ' ');
  sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return r;
}
static Val __b_zeros(int n, Val *a) { return __b_filled(n, a, 0.0, "zeros"); }
static Val __b_ones(int n, Val *a) { return __b_filled(n, a, 1.0, "ones"); }
static Val __b_eye(int n, Val *a) {
  __arity("eye", n, 1);
  Val v = __force(a[0]);
  if (v.tag != T_NUM || v.num < 0 || v.num != __builtin_floor(v.num))
    die("eye takes a whole size \xe2\x80\x94 eye(3)");
  int dims[2] = { (int)v.num, (int)v.num };
  int size = dims[0] * dims[0];
  double *data = (double *)__alloc(sizeof(double) * (unsigned int)(size > 0 ? size : 1));
  for (int i = 0; i < size; i++) data[i] = 0;
  for (int i = 0; i < dims[0]; i++) data[i * dims[0] + i] = 1;
  Val r = __mk_tensor(2, dims, data);
  __tensor_charge(r.tensor);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor eye "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return r;
}
/* ---- reductions and shape reads (tsum/tmean seal over the
   INPUT; tshape/tsize seal nothing) ---- */
static Val __b_tsum(int n, Val *a) {
  __arity("tsum", n, 1);
  Tensor *t = __need_tensor(a[0], "tsum");
  __tensor_charge(t);
  double total = 0;
  for (int i = 0; i < t->size; i++) total = __canon(total + t->data[i]);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor sum "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> "); sb_put(&sb, __fmt_num(total));
  Tensor *pp[1] = { t }; __treceipt(sb.buf, pp, 1);
  return mk_num(total);
}
static Val __b_tmean(int n, Val *a) {
  __arity("tmean", n, 1);
  Tensor *t = __need_tensor(a[0], "tmean");
  if (t->size == 0) die("tmean of an empty tensor \xe2\x80\x94 "
    "there is nothing to average");
  __tensor_charge(t);
  double total = 0;
  for (int i = 0; i < t->size; i++) total = __canon(total + t->data[i]);
  double mean = __canon(total / t->size);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor mean "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> "); sb_put(&sb, __fmt_num(mean));
  Tensor *pp[1] = { t }; __treceipt(sb.buf, pp, 1);
  return mk_num(mean);
}
static Val __b_tshape(int n, Val *a) {
  __arity("tshape", n, 1);
  Tensor *t = __need_tensor(a[0], "tshape");
  Val r = mk_list();
  for (int i = 0; i < t->ndim; i++) __list_store(r.list, mk_num(t->dims[i]));
  return r;
}
static Val __b_tsize(int n, Val *a) {
  __arity("tsize", n, 1);
  Tensor *t = __need_tensor(a[0], "tsize");
  return mk_num(t->size);
}
/* ---- transpose / reshape ---- */
static void __raw_transpose(const double *data, int nd, const int *dims,
                            double *out) {
  int size = __shape_size(nd, dims);
  int rdims[8];
  for (int i = 0; i < nd; i++) rdims[i] = dims[nd - 1 - i];
  for (int flat = 0; flat < size; flat++) {
    int coords[8]; int rem = flat;
    for (int ax = nd - 1; ax >= 0; ax--) { coords[ax] = rem % dims[ax]; rem /= dims[ax]; }
    int dest = 0;
    for (int ax = nd - 1; ax >= 0; ax--) dest = dest * dims[ax] + coords[ax];
    out[dest] = data[flat];
  }
  (void)rdims;
}
static Val __b_transpose(int n, Val *a) {
  __arity("transpose", n, 1);
  Tensor *t = __need_tensor(a[0], "transpose");
  __tensor_charge(t);
  int dims[8];
  for (int i = 0; i < t->ndim; i++) dims[i] = t->dims[t->ndim - 1 - i];
  double *out = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
  __raw_transpose(t->data, t->ndim, t->dims, out);
  Val r = __mk_tensor(t->ndim, dims, out);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor transpose "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "transpose", a[0], mk_nothing(), 0, 0);
}
static Val __b_reshape(int n, Val *a) {
  __arity("reshape", n, 2);
  Tensor *t = __need_tensor(a[0], "reshape");
  int dims[8]; int nd = __parse_shape(a[1], "reshape", dims);
  int known = 1, neg = -1;
  for (int i = 0; i < nd; i++) {
    if (dims[i] == -1) { neg = i; }
    else known *= dims[i];
  }
  if (neg >= 0) {
    if (known == 0 || t->size % known != 0)
      die("TENSOR SHAPE MISMATCH: cannot reshape \xe2\x80\x94 the "
          "known dimensions do not divide the size");
    dims[neg] = t->size / known;
  }
  if (__shape_size(nd, dims) != t->size) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot reshape ");
    sb_put(&sb, __shape_str(t)); sb_put(&sb, " to the new shape");
    die(sb.buf);
  }
  Val r = __mk_tensor(nd, dims, t->data);
  __tensor_charge(r.tensor);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor reshape "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "reshape", a[0], mk_nothing(), 0, 0);
}
/* ---- dot / matmul ---- */
static Val __b_dot(int n, Val *a) {
  __arity("dot", n, 2);
  Tensor *x = __need_tensor(a[0], "dot");
  Tensor *y = __need_tensor(a[1], "dot");
  if (x->ndim != 1 || y->ndim != 1) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot dot ");
    sb_put(&sb, __shape_str(x)); sb_put(&sb, " with ");
    sb_put(&sb, __shape_str(y));
    sb_put(&sb, " \xe2\x80\x94 dot needs two 1-D tensors (use "
           "matmul for matrices)");
    die(sb.buf);
  }
  if (x->size != y->size) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot dot ");
    sb_put(&sb, __shape_str(x)); sb_put(&sb, " with ");
    sb_put(&sb, __shape_str(y));
    sb_put(&sb, " \xe2\x80\x94 dot needs two vectors of the "
           "same length");
    die(sb.buf);
  }
  __tensor_charge(x);
  double total = 0;
  for (int i = 0; i < x->size; i++) total = __canon(total + x->data[i] * y->data[i]);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor dot "); sb_put(&sb, __shape_str(x));
  sb_put(&sb, " . "); sb_put(&sb, __shape_str(y));
  sb_put(&sb, " -> "); sb_put(&sb, __fmt_num(total));
  Tensor *pp[2] = { x, y }; __treceipt(sb.buf, pp, 2);
  return mk_num(total);
}
static void __raw_matmul(const double *ad, int m, int k,
                         const double *bd, int nn, double *out) {
  for (int i = 0; i < m * nn; i++) out[i] = 0;
  for (int i = 0; i < m; i++)
    for (int kk = 0; kk < k; kk++) {
      double aik = ad[i * k + kk];
      for (int j = 0; j < nn; j++)
        out[i * nn + j] = __canon(out[i * nn + j] + aik * bd[kk * nn + j]);
    }
}
static Val __b_matmul(int n, Val *a) {
  __arity("matmul", n, 2);
  Tensor *x = __need_tensor(a[0], "matmul");
  Tensor *y = __need_tensor(a[1], "matmul");
  if (x->ndim != 2 || y->ndim != 2) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matmul ");
    sb_put(&sb, __shape_str(x)); sb_put(&sb, " by ");
    sb_put(&sb, __shape_str(y));
    sb_put(&sb, " \xe2\x80\x94 matmul needs two 2-D tensors "
           "(use dot for vectors, reshape to make a matrix)");
    die(sb.buf);
  }
  if (x->dims[1] != y->dims[0]) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matmul ");
    sb_put(&sb, __shape_str(x)); sb_put(&sb, " by ");
    sb_put(&sb, __shape_str(y));
    sb_put(&sb, " \xe2\x80\x94 the inner dimensions do not agree");
    die(sb.buf);
  }
  int dims[2] = { x->dims[0], y->dims[1] };
  double *out = (double *)__alloc(sizeof(double) * (unsigned int)(dims[0] * dims[1] > 0 ? dims[0] * dims[1] : 1));
  __raw_matmul(x->data, dims[0], x->dims[1], y->data, dims[1], out);
  Val r = __mk_tensor(2, dims, out);
  __tensor_charge(r.tensor);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor matmul "); sb_put(&sb, __shape_str(x));
  sb_put(&sb, " x "); sb_put(&sb, __shape_str(y));
  sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "matmul", a[0], a[1], 1, 0);
}
/* ---- elementwise verbs ---- */
static Val __b_relu(int n, Val *a) {
  __arity("relu", n, 1);
  Tensor *t = __need_tensor(a[0], "relu");
  __tensor_charge(t);
  double *out = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
  for (int i = 0; i < t->size; i++) out[i] = t->data[i] > 0 ? t->data[i] : 0;
  Val r = __mk_tensor(t->ndim, t->dims, out);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor relu "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "relu", a[0], mk_nothing(), 0, 0);
}
static Val __b_softmax(int n, Val *a) {
  if (n != 1 && n != 2) die("softmax takes a tensor and an "
    "optional axis \xe2\x80\x94 softmax(t) or softmax(t, axis)");
  Tensor *t = __need_tensor(a[0], "softmax");
  int ax = t->ndim - 1;
  if (n == 2) {
    Val v = __force(a[1]);
    if (v.tag != T_NUM || v.num != __builtin_floor(v.num))
      die("softmax axis must be a whole number");
    ax = (int)v.num;
    if (ax < 0) ax += t->ndim;
    if (ax < 0 || ax >= t->ndim) die("TENSOR INDEX: softmax axis "
      "does not exist in the shape");
  }
  __tensor_charge(t);
  int nn = t->dims[ax], stride = 1;
  for (int k = ax + 1; k < t->ndim; k++) stride *= t->dims[k];
  int block = nn * stride;
  double *out = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
  for (int base = 0; base < t->size; base += block) {
    for (int off = 0; off < stride; off++) {
      double m = 0; int have = 0, nan = 0;
      for (int j = 0; j < nn; j++) {
        double v = t->data[base + off + j * stride];
        if (v != v) nan = 1;
        else if (!have || v > m) { m = v; have = 1; }
      }
      if (nan) m = __canon(0.0 / 0.0);
      double s = 0;
      for (int j = 0; j < nn; j++) {
        double e = __exp1(t->data[base + off + j * stride] - m);
        out[base + off + j * stride] = e;
        s += e;
      }
      for (int j = 0; j < nn; j++) {
        int idx = base + off + j * stride;
        out[idx] = __canon(out[idx] / s);
      }
    }
  }
  Val r = __mk_tensor(t->ndim, t->dims, out);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor softmax "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " axis "); __sb_int(&sb, ax);
  sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "softmax", a[0], mk_nothing(), 0, ax);
}
static Val __b_tmse(int n, Val *a) {
  __arity("tmse", n, 2);
  Tensor *p = __need_tensor(a[0], "tmse");
  Tensor *t = __need_tensor(a[1], "tmse");
  int same = p->ndim == t->ndim && p->size == t->size;
  if (same) for (int i = 0; i < p->ndim; i++) if (p->dims[i] != t->dims[i]) same = 0;
  if (!same) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: tmse needs a prediction "
           "and a target of the same shape, got ");
    sb_put(&sb, __shape_str(p)); sb_put(&sb, " and ");
    sb_put(&sb, __shape_str(t));
    die(sb.buf);
  }
  if (p->size == 0) die("TENSOR VALUE: tmse of an empty tensor "
    "\xe2\x80\x94 there is nothing to average");
  double acc = 0;
  for (int i = 0; i < p->size; i++) {
    double d = p->data[i] - t->data[i];
    acc += d * d;
  }
  double outd[1] = { __canon(acc / p->size) };
  int dims[1] = { 1 };
  Val r = __mk_tensor(1, dims, outd);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor tmse "); sb_put(&sb, __shape_str(p));
  sb_put(&sb, " x "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> [1]");
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "tmse", a[0], a[1], 1, 0);
}
/* ---- broadcast binops ---- */
static const char *__tverb(char op) {
  return op == '+' ? "add" : op == '-' ? "sub" : op == '*' ? "mul" : "div";
}
static double __apply_op(char op, double x, double y) {
  switch (op) {
    case '+': return __canon(x + y);
    case '-': return __canon(x - y);
    case '*': return __canon(x * y);
    default: return __fdiv(x, y);
  }
}
static void __bcast_strides(Tensor *t, int ond, const int *odims, int *str) {
  int acc = 1;
  for (int i = ond - 1; i >= 0; i--) {
    int ti = i - (ond - t->ndim);
    if (ti < 0 || t->dims[ti] == 1) str[i] = 0;
    else { str[i] = acc; }
    if (ti >= 0) acc *= t->dims[ti];
  }
}
static Val __tensor_binop_go(char op, Val a, Val b) {
  const char *verb = __tverb(op);
  int at = a.tag == T_TENSOR, bt = b.tag == T_TENSOR;
  if (at && bt) {
    Tensor *x = a.tensor, *y = b.tensor;
    int ond = x->ndim > y->ndim ? x->ndim : y->ndim;
    int odims[8];
    for (int i = 0; i < ond; i++) {
      int xi = i - (ond - x->ndim), yi = i - (ond - y->ndim);
      int da = xi >= 0 ? x->dims[xi] : 1;
      int db = yi >= 0 ? y->dims[yi] : 1;
      if (da != db && da != 1 && db != 1) {
        SB sb = {0, 0, 0};
        sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot ");
        sb_put(&sb, verb); sb_putc(&sb, ' ');
        sb_put(&sb, __shape_str(x)); sb_put(&sb, " and ");
        sb_put(&sb, __shape_str(y));
        sb_put(&sb, " \xe2\x80\x94 the shapes do not broadcast "
               "(dimension ");
        __sb_int(&sb, i); sb_put(&sb, ": ");
        __sb_int(&sb, da); sb_put(&sb, " against ");
        __sb_int(&sb, db);
        sb_put(&sb, "; broadcasting needs equal dimensions or a 1)");
        die(sb.buf);
      }
      odims[i] = da > db ? da : db;
    }
    int osize = __shape_size(ond, odims);
    int xs[8], ys[8], rs[8];
    __bcast_strides(x, ond, odims, xs);
    __bcast_strides(y, ond, odims, ys);
    { int acc = 1; for (int i = ond - 1; i >= 0; i--) { rs[i] = acc; acc *= odims[i]; } }
    double *out = (double *)__alloc(sizeof(double) * (unsigned int)(osize > 0 ? osize : 1));
    for (int flat = 0; flat < osize; flat++) {
      int rem = flat, ao = 0, bo = 0;
      for (int i = 0; i < ond; i++) {
        int coord = rs[i] ? rem / rs[i] : 0; rem %= rs[i] ? rs[i] : 1;
        ao += coord * xs[i]; bo += coord * ys[i];
      }
      out[flat] = __apply_op(op, x->data[ao], y->data[bo]);
    }
    Val r = __mk_tensor(ond, odims, out);
    __tensor_charge(r.tensor);
    SB sb = {0, 0, 0};
    sb_put(&sb, "tensor "); sb_put(&sb, verb); sb_putc(&sb, ' ');
    sb_put(&sb, __shape_str(x)); sb_putc(&sb, ' '); sb_putc(&sb, op);
    sb_putc(&sb, ' '); sb_put(&sb, __shape_str(y));
    sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
    Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
    char gop[8] = { 'b', 'i', 'n', 'o', 'p', op, 0, 0 };
    return __gop(r, gop, a, b, 1, 0);
  }
  if (at || bt) {
    Tensor *t = at ? a.tensor : b.tensor;
    Val sv = at ? b : a;
    if (!__isnum(sv)) {
      SB sb = {0, 0, 0};
      sb_put(&sb, "cannot "); sb_put(&sb, verb); sb_putc(&sb, ' ');
      sb_put(&sb, __type_of(a)); sb_put(&sb, " and ");
      sb_put(&sb, __type_of(b));
      die(sb.buf);
    }
    double s = __asnum(sv);
    double *out = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
    for (int i = 0; i < t->size; i++)
      out[i] = at ? __apply_op(op, t->data[i], s) : __apply_op(op, s, t->data[i]);
    Val r = __mk_tensor(t->ndim, t->dims, out);
    __tensor_charge(r.tensor);
    SB sb = {0, 0, 0};
    sb_put(&sb, "tensor "); sb_put(&sb, verb); sb_putc(&sb, ' ');
    sb_put(&sb, at ? __shape_str(t) : "scalar"); sb_putc(&sb, ' ');
    sb_putc(&sb, op); sb_putc(&sb, ' ');
    sb_put(&sb, at ? "scalar" : __shape_str(t));
    sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
    Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
    char gop[8] = { 'b', 'i', 'n', 'o', 'p', op, 0, 0 };
    return __gop(r, gop, a, b, 1, 0);
  }
  die("tensor binop on non-tensors");
  return mk_nothing();
}
static Val __tensor_neg_go(Val a) {
  Tensor *t = a.tensor;
  __tensor_charge(t);
  double *out = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
  for (int i = 0; i < t->size; i++) out[i] = __canon(-t->data[i]);
  Val r = __mk_tensor(t->ndim, t->dims, out);
  SB sb = {0, 0, 0};
  sb_put(&sb, "tensor neg "); sb_put(&sb, __shape_str(t));
  sb_put(&sb, " -> "); sb_put(&sb, __shape_str(r.tensor));
  Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
  return __gop(r, "neg", a, mk_nothing(), 0, 0);
}
/* ---- gradients: the backward walk over the values' own
   graph nodes, post-order, rules in reverse — the
   interpreter's order, so accumulation rounds identically ---- */
static void __grad_accum(Tensor *t, double *gd) {
  if (!t->grad) { t->grad = gd; return; }
  for (int i = 0; i < t->size; i++) t->grad[i] = __canon(t->grad[i] + gd[i]);
}
static double *__grad_zeros(Tensor *t) {
  double *g = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
  for (int i = 0; i < t->size; i++) g[i] = 0;
  return g;
}
static double *__unbroadcast(const double *g, Tensor *node, Tensor *target) {
  if (node->ndim == target->ndim) {
    int same = 1;
    for (int i = 0; i < node->ndim; i++) if (node->dims[i] != target->dims[i]) same = 0;
    if (same) {
      double *out = (double *)__alloc(sizeof(double) * (unsigned int)(target->size > 0 ? target->size : 1));
      memcpy(out, g, sizeof(double) * (unsigned int)node->size);
      return out;
    }
  }
  double *out = __grad_zeros(target);
  int ts[8], rs[8];
  __bcast_strides(target, node->ndim, node->dims, ts);
  { int acc = 1; for (int i = node->ndim - 1; i >= 0; i--) { rs[i] = acc; acc *= node->dims[i]; } }
  for (int flat = 0; flat < node->size; flat++) {
    int rem = flat, to = 0;
    for (int i = 0; i < node->ndim; i++) {
      int coord = rs[i] ? rem / rs[i] : 0; rem %= rs[i] ? rs[i] : 1;
      to += coord * ts[i];
    }
    out[to] = __canon(out[to] + g[flat]);
  }
  return out;
}
static double *__expand_opnd(Val v, Tensor *node) {
  if (v.tag == T_TENSOR) {
    Tensor *t = v.tensor;
    if (t->ndim == node->ndim) {
      int same = 1;
      for (int i = 0; i < t->ndim; i++) if (t->dims[i] != node->dims[i]) same = 0;
      if (same) return t->data;
    }
    double *out = (double *)__alloc(sizeof(double) * (unsigned int)(node->size > 0 ? node->size : 1));
    int ts[8], rs[8];
    __bcast_strides(t, node->ndim, node->dims, ts);
    { int acc = 1; for (int i = node->ndim - 1; i >= 0; i--) { rs[i] = acc; acc *= node->dims[i]; } }
    for (int flat = 0; flat < node->size; flat++) {
      int rem = flat, so = 0;
      for (int i = 0; i < node->ndim; i++) {
        int coord = rs[i] ? rem / rs[i] : 0; rem %= rs[i] ? rs[i] : 1;
        so += coord * ts[i];
      }
      out[flat] = t->data[so];
    }
    return out;
  }
  double s = __asnum(v);
  double *out = (double *)__alloc(sizeof(double) * (unsigned int)(node->size > 0 ? node->size : 1));
  for (int i = 0; i < node->size; i++) out[i] = s;
  return out;
}
static void __grad_walk(Tensor *t, Tensor **order, int *on, Tensor **seen, int *sn) {
  for (int i = 0; i < *sn; i++) if (seen[i] == t) return;
  if (*sn >= 4096 || *on >= 4096) die("GRADIENT REFUSED: the "
    "graph is too large for the WASM backward walk");
  seen[(*sn)++] = t;
  if (t->has_graph) {
    if (t->in0.tag == T_TENSOR) __grad_walk(t->in0.tensor, order, on, seen, sn);
    if (t->in1.tag == T_TENSOR) __grad_walk(t->in1.tensor, order, on, seen, sn);
  }
  order[(*on)++] = t;
}
static Val __b_gradients(int n, Val *a) {
  __arity("gradients", n, 2);
  Tensor *loss = __need_tensor(a[0], "gradients");
  if (loss->size != 1) {
    SB sb = {0, 0, 0};
    sb_put(&sb, "GRADIENT: gradients needs a one-element "
           "tensor as its loss, got ");
    sb_put(&sb, __shape_str(loss));
    die(sb.buf);
  }
  if (a[1].tag != T_LIST) die("gradients needs a list of "
    "tensors to differentiate against");
  for (int i = 0; i < a[1].list->len; i++)
    if (a[1].list->items[i].tag != T_TENSOR)
      die("gradients needs a list of tensors to "
          "differentiate against");
  Tensor **order = (Tensor **)__alloc(sizeof(Tensor *) * 4096);
  Tensor **seen = (Tensor **)__alloc(sizeof(Tensor *) * 4096);
  int on = 0, sn = 0;
  __grad_walk(loss, order, &on, seen, &sn);
  for (int i = 0; i < sn; i++) seen[i]->grad = (double *)0;
  loss->grad = __grad_zeros(loss); loss->grad[0] = 1.0;
  for (int oi = on - 1; oi >= 0; oi--) {
    Tensor *node = order[oi];
    double *g = node->grad;
    if (!g || !node->has_graph) continue;
    const char *op = node->op;
    if (__strcmp(op, "tmse") == 0) {
      Tensor *p = node->in0.tensor, *t = node->in1.tensor;
      double factor = __canon(__canon(2.0 * g[0]) / p->size);
      double *dp = __grad_zeros(p), *dt = __grad_zeros(t);
      for (int i = 0; i < p->size; i++) {
        dp[i] = __canon(factor * (p->data[i] - t->data[i]));
        dt[i] = __canon(factor * (t->data[i] - p->data[i]));
      }
      __grad_accum(p, dp); __grad_accum(t, dt);
    } else if (__strcmp(op, "neg") == 0) {
      Tensor *t = node->in0.tensor;
      double *gd = __grad_zeros(t);
      for (int i = 0; i < t->size; i++) gd[i] = __canon(-g[i]);
      __grad_accum(t, gd);
    } else if (__strcmp(op, "relu") == 0) {
      Tensor *t = node->in0.tensor;
      double *gd = __grad_zeros(t);
      for (int i = 0; i < t->size; i++) gd[i] = __canon(g[i] * (t->data[i] > 0.0 ? 1.0 : 0.0));
      __grad_accum(t, gd);
    } else if (__strcmp(op, "transpose") == 0) {
      Tensor *t = node->in0.tensor;
      double *gd = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
      __raw_transpose(g, node->ndim, node->dims, gd);
      __grad_accum(t, gd);
    } else if (__strcmp(op, "reshape") == 0) {
      Tensor *t = node->in0.tensor;
      double *gd = (double *)__alloc(sizeof(double) * (unsigned int)(t->size > 0 ? t->size : 1));
      memcpy(gd, g, sizeof(double) * (unsigned int)t->size);
      __grad_accum(t, gd);
    } else if (__strcmp(op, "softmax") == 0) {
      Tensor *t = node->in0.tensor;
      int ax = node->aux, nn = node->dims[ax], stride = 1;
      for (int k = ax + 1; k < node->ndim; k++) stride *= node->dims[k];
      int block = nn * stride;
      double *gd = __grad_zeros(t);
      for (int base = 0; base < node->size; base += block)
        for (int off = 0; off < stride; off++) {
          double dot = 0;
          for (int j = 0; j < nn; j++) { int idx = base + off + j * stride; dot += g[idx] * node->data[idx]; }
          for (int j = 0; j < nn; j++) { int idx = base + off + j * stride; gd[idx] = __canon(node->data[idx] * (g[idx] - dot)); }
        }
      __grad_accum(t, gd);
    } else if (__strcmp(op, "matmul") == 0) {
      Tensor *x = node->in0.tensor, *y = node->in1.tensor;
      double *bt = (double *)__alloc(sizeof(double) * (unsigned int)(y->size > 0 ? y->size : 1));
      double *at = (double *)__alloc(sizeof(double) * (unsigned int)(x->size > 0 ? x->size : 1));
      __raw_transpose(y->data, 2, y->dims, bt);
      __raw_transpose(x->data, 2, x->dims, at);
      double *da = (double *)__alloc(sizeof(double) * (unsigned int)(x->size > 0 ? x->size : 1));
      double *db = (double *)__alloc(sizeof(double) * (unsigned int)(y->size > 0 ? y->size : 1));
      __raw_matmul(g, node->dims[0], node->dims[1], bt, y->dims[0], da);
      __raw_matmul(at, x->dims[1], x->dims[0], g, node->dims[1], db);
      __grad_accum(x, da); __grad_accum(y, db);
    } else if (op[0] == 'b' && op[1] == 'i' && op[2] == 'n') {
      char opc = op[5];
      Val av = node->in0, bv = node->in1;
      if (av.tag == T_TENSOR) {
        Tensor *t = av.tensor;
        double *gd;
        if (opc == '+') gd = __unbroadcast(g, node, t);
        else if (opc == '-') gd = __unbroadcast(g, node, t);
        else if (opc == '*') {
          double *bd = __expand_opnd(bv, node);
          double *full = (double *)__alloc(sizeof(double) * (unsigned int)node->size);
          for (int i = 0; i < node->size; i++) full[i] = __canon(g[i] * bd[i]);
          gd = __unbroadcast(full, node, t);
        } else {
          double *bd = __expand_opnd(bv, node);
          double *full = (double *)__alloc(sizeof(double) * (unsigned int)node->size);
          for (int i = 0; i < node->size; i++) full[i] = __fdiv(g[i], bd[i]);
          gd = __unbroadcast(full, node, t);
        }
        __grad_accum(t, gd);
      }
      if (bv.tag == T_TENSOR) {
        Tensor *t = bv.tensor;
        double *gd;
        if (opc == '+') gd = __unbroadcast(g, node, t);
        else if (opc == '-') {
          double *neg = (double *)__alloc(sizeof(double) * (unsigned int)node->size);
          for (int i = 0; i < node->size; i++) neg[i] = __canon(-g[i]);
          gd = __unbroadcast(neg, node, t);
        } else if (opc == '*') {
          double *ad = __expand_opnd(av, node);
          double *full = (double *)__alloc(sizeof(double) * (unsigned int)node->size);
          for (int i = 0; i < node->size; i++) full[i] = __canon(g[i] * ad[i]);
          gd = __unbroadcast(full, node, t);
        } else {
          double *ad = __expand_opnd(av, node);
          double *bd = __expand_opnd(bv, node);
          double *full = (double *)__alloc(sizeof(double) * (unsigned int)node->size);
          for (int i = 0; i < node->size; i++)
            full[i] = __canon(-__fdiv(__canon(g[i] * ad[i]), __canon(bd[i] * bd[i])));
          gd = __unbroadcast(full, node, t);
        }
        __grad_accum(t, gd);
      }
    } else {
      SB sb = {0, 0, 0};
      sb_put(&sb, "GRADIENT REFUSED: no backward rule for ");
      sb_put(&sb, op);
      sb_put(&sb, " \xe2\x80\x94 the rules cover the "
             "element-wise operations, matmul, transpose, "
             "reshape, relu, softmax and tmse");
      die(sb.buf);
    }
  }
  Val out = mk_list();
  for (int i = 0; i < a[1].list->len; i++) {
    Tensor *leaf = a[1].list->items[i].tensor;
    if (!leaf->grad) {
      SB sb = {0, 0, 0};
      sb_put(&sb, "GRADIENT: the loss does not depend on "
             "argument ");
      __sb_int(&sb, i + 1);
      sb_put(&sb, " \xe2\x80\x94 no recorded operation "
             "connects it to the loss");
      die(sb.buf);
    }
    Val r = __mk_tensor(leaf->ndim, leaf->dims, leaf->grad);
    SB sb = {0, 0, 0};
    sb_put(&sb, "tensor grad "); sb_put(&sb, __shape_str(leaf));
    sb_put(&sb, " from loss "); sb_put(&sb, __shape_str(loss));
    Tensor *pp[1] = { r.tensor }; __treceipt(sb.buf, pp, 1);
    __list_store(out.list, r);
  }
  return out;
}
'''

DISPATCH_PRELUDE = r'''
static int __call_depth = 0;
static Val __call(Val f, int n, Val *a);
static Val __call_id(int id, int n, Val *a) { return __call(mk_fn(id), n, a); }
static void __fn_arity(const char *name, int got, int want) {
  if (got == want) return;
  SB sb = {0, 0, 0};
  sb_put(&sb, name); sb_put(&sb, "() takes ");
  char tmp[16]; int tn = 0, t = want;
  if (!t) tmp[tn++] = '0';
  while (t) { tmp[tn++] = (char)('0' + t % 10); t /= 10; }
  while (tn) sb_putc(&sb, tmp[--tn]);
  sb_put(&sb, " arguments, got ");
  tn = 0; t = got;
  if (!t) tmp[tn++] = '0';
  while (t) { tmp[tn++] = (char)('0' + t % 10); t /= 10; }
  while (tn) sb_putc(&sb, tmp[--tn]);
  die(sb.buf);
}
static Val __list_make(int n, Val *items) {
  Val r = mk_list();
  for (int i = 0; i < n; i++) __list_store(r.list, items[i]);
  return r;
}
static Val __rec_make(int n, const char **keys, Val *vals) {
  Val r = mk_rec();
  for (int i = 0; i < n; i++) __rec_set(r.rec, keys[i], vals[i]);
  return r;
}
'''

BUILTIN_C = {
    "len": "__b_len", "push": "__b_push", "keys": "__b_keys",
    "range": "__b_range", "split": "__b_split", "join": "__b_join",
    "contains": "__b_contains", "type_of": "__b_type_of",
    "to_number": "__b_to_number", "pay": "__b_pay",
    "tensor": "__b_tensor", "zeros": "__b_zeros",
    "ones": "__b_ones", "eye": "__b_eye", "tsum": "__b_tsum",
    "tmean": "__b_tmean", "tshape": "__b_tshape",
    "tsize": "__b_tsize", "transpose": "__b_transpose",
    "reshape": "__b_reshape", "dot": "__b_dot",
    "matmul": "__b_matmul", "relu": "__b_relu",
    "softmax": "__b_softmax", "tmse": "__b_tmse",
    "gradients": "__b_gradients",
}


class CGen:
    def __init__(self, program):
        self.program = program
        self.fns = {}
        self.shapes = {}
        self.globals = set()
        self._seq = 0
        self._collect(program, top=True)
        self._collect_globals(program)
        self.fn_ids = {name: i for i, name in enumerate(self.fns)}
        self.shape_ids = {name: i + 1 for i, name in enumerate(self.shapes)}
        self._thunks = []  # (name, C code) for lazy thunks
        self._extra_fns = []  # (name, [C lines]) branch/parallel fns
        self._branch_locals = None  # set while generating a branch
        # The program's static grant set (top-level grants only):
        # used for exactly one judgement — a net power in a
        # program that grants `net` nowhere can only ever fault
        # CAPABILITY DENIED (see the http_fetch branch in _call).
        self.static_grants = set()
        for s in program:
            if s[0] == "grant":
                self.static_grants.update(s[1])

    # ---------- collection ----------
    def _collect(self, stmts, top):
        for s in stmts:
            k = s[0]
            if k == "fn":
                if not top:
                    raise WasmError(
                        f"nested 'fn' definition '{s[1]}' is outside the "
                        f"WASM subset — refused by name (functions are "
                        f"top-level in eriw, as in erin)")
                self.fns[s[1]] = s
            elif k == "shape":
                if not top:
                    raise WasmError(
                        f"shape '{s[1]}' is declared inside a block; "
                        f"the WASM backend hoists shapes, so declare it "
                        f"at the top level — refused by name")
                self.shapes[s[1]] = s[2]
            elif k == "example":
                continue  # inert in a run; never scanned (erin's rule)
            elif k == "module":
                # an imported module's fn/shape definitions are
                # top-level definitions of the program (eri3's
                # expansion has already renamed and inlined them)
                self._collect(s[3], top)
            elif k == "if":
                self._collect(s[2], False)
                if s[3]:
                    self._collect(s[3], False)
            elif k == "while":
                self._collect(s[2], False)
            elif k == "for":
                self._collect(s[3], False)
            elif k == "atomic":
                self._collect(s[1], False)

    def _collect_globals(self, stmts):
        for s in stmts:
            k = s[0]
            if k == "let":
                self.globals.add(s[1])
            elif k == "settarget" and s[1][0] == "var":
                self.globals.add(s[1][1])
            elif k == "if":
                self._collect_globals(s[2])
                if s[3]:
                    self._collect_globals(s[3])
            elif k == "while":
                self._collect_globals(s[2])
            elif k == "for":
                self.globals.add(s[1])
                self._collect_globals(s[3])
            elif k == "module":
                # an imported module's definitions are top-level
                # names of the program; its examples RUN at import,
                # so the names they bind are globals too
                self._collect_globals(s[3])
                self._collect_names_deep(s[4])

    def _collect_names_deep(self, stmts):
        """Every let/for name bound anywhere in a statement list
        (used for module examples, whose bodies execute)."""
        def walk(node):
            if isinstance(node, tuple):
                if node and node[0] in ("let", "for") \
                        and len(node) > 1 and isinstance(node[1], str):
                    self.globals.add(node[1])
                for x in node:
                    walk(x)
            elif isinstance(node, list):
                for x in node:
                    walk(x)
        for s in stmts:
            walk(s)

    def _fn_locals(self, fn):
        locals_ = set(fn[2])

        def scan(stmts):
            for s in stmts:
                k = s[0]
                if k == "let":
                    locals_.add(s[1])
                elif k == "settarget" and s[1][0] == "var":
                    if s[1][1] not in self.globals:
                        locals_.add(s[1][1])
                elif k == "for":
                    locals_.add(s[1])
                    scan(s[3])
                elif k == "if":
                    scan(s[2])
                    if s[3]:
                        scan(s[3])
                elif k == "while":
                    scan(s[2])

        scan(fn[5])
        return locals_

    def _fresh(self, prefix):
        self._seq += 1
        return f"__{prefix}{self._seq}"

    def _lazy_local_capture(self, node, scope):
        """The first name a lazy expression would capture from
        the enclosing function's locals, or None (erin's rule,
        ported: a call's callee name is not a capture; a name
        that is a global is not a local capture)."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) > 2:
                for a in node[2]:
                    bad = self._lazy_local_capture(a, scope)
                    if bad is not None:
                        return bad
                return None
            if node and node[0] == "var" and len(node) == 2:
                if node[1] in scope and node[1] not in self.globals:
                    return node[1]
                return None
            for ch in node:
                bad = self._lazy_local_capture(ch, scope)
                if bad is not None:
                    return bad
            return None
        if isinstance(node, list):
            for ch in node:
                bad = self._lazy_local_capture(ch, scope)
                if bad is not None:
                    return bad
        return None

    # ---------- names ----------
    def _read(self, name, scope):
        if name in scope:
            return scope[name]
        if name in self.globals:
            return f"g_{name}"
        if name in self.fns:
            return f"mk_fn({self.fn_ids[name]})"
        # The interpreter resolves names dynamically: an
        # undefined name is a RUNTIME fault at the read's exact
        # position (rc 1, no fault name, the chain standing at
        # whatever sealed before it) — so codegen emits that
        # judgement in place rather than refusing the compile.
        # A name in dead code faults never, exactly as there.
        return (f"__die_val({cstr(f'undefined name {name!r}')})")

    def _lvalue(self, name, scope):
        if name in scope:
            return scope[name]
        if name in self.globals:
            return f"g_{name}"
        raise WasmError(f"undefined name '{name}'")

    # ---------- expressions ----------
    def expr(self, node, scope):
        kind = node[0]
        if kind == "num":
            v = node[1]
            if isinstance(v, int) and abs(v) < 2 ** 53:
                return f"mk_num({v}.0)"
            return f"mk_num({float(v)!r})"
        if kind == "str":
            return (f"mk_strn({cstr(node[1])}, "
                    f"{len(node[1].encode('utf-8'))})")
        if kind == "bool":
            return f"mk_bool({1 if node[1] else 0})"
        if kind == "list":
            items = ", ".join(self.expr(x, scope) for x in node[1])
            return f"__list_make({len(node[1])}, (Val[]){{{items}}})" \
                if node[1] else "__list_make(0, (Val[]){0})"
        if kind == "record":
            keys = ", ".join(cstr(k) for k, _ in node[1])
            vals = ", ".join(self.expr(v, scope) for _, v in node[1])
            if not node[1]:
                return "__rec_make(0, (const char*[]){0}, (Val[]){0})"
            return (f"__rec_make({len(node[1])}, "
                    f"(const char*[]){{{keys}}}, (Val[]){{{vals}}})")
        if kind == "shape_make":
            name = node[1]
            if name not in self.shapes:
                raise WasmError(f"undefined shape '{name}'")
            keys = ", ".join(cstr(k) for k, _ in node[2])
            vals = ", ".join(self.expr(v, scope) for _, v in node[2])
            rec = (f"__rec_make({len(node[2])}, "
                   f"(const char*[]){{{keys}}}, (Val[]){{{vals}}})") \
                if node[2] else "__rec_make(0, (const char*[]){0}, (Val[]){0})"
            return f"__shape_make({self.shape_ids[name]}, {cstr(name)}, {rec})"
        if kind == "var":
            return self._read(node[1], scope)
        if kind == "index":
            obj, idx = node[1], node[2]
            if idx[0] == "str":
                return f"__index_key({self.expr(obj, scope)}, {cstr(idx[1])})"
            return f"__index({self.expr(obj, scope)}, {self.expr(idx, scope)})"
        if kind == "neg":
            return f"__neg({self.expr(node[1], scope)})"
        if kind == "not":
            return f"mk_bool(!__truthy({self.expr(node[1], scope)}))"
        if kind == "lazy":
            # Scalar lazy over global captures (BETTER W1B,
            # native family 6 the model): the deferred
            # expression compiles to a C thunk reading only
            # globals; a lazy capturing a function local is
            # refused by name (a frame's slots die with the
            # frame, a promise may outlive it).
            bad = self._lazy_local_capture(node[1], scope)
            if bad is not None:
                raise WasmError(
                    f"'lazy' capturing the local '{bad}' is "
                    f"outside the WASM subset — refused by name "
                    f"(a WASM lazy carries global captures only)")
            self._seq += 1
            nm = f"__thunk{self._seq}"
            code = self.expr(node[1], {})
            self._thunks.append((nm, code))
            return f"mk_lazy({nm}, {cstr(unparse(node[1]))})"
        if kind == "binop":
            op, l, r = node[1], self.expr(node[2], scope), self.expr(node[3], scope)
            if op == "and":
                return f"mk_bool(__truthy({l}) && __truthy({r}))"
            if op == "or":
                return f"mk_bool(__truthy({l}) || __truthy({r}))"
            if op == "+":
                return f"__add({l}, {r})"
            if op in ("-", "*", "/"):
                return f"__arith('{op}', {l}, {r})"
            if op == "%":
                return f"__mod({l}, {r})"
            if op == "==":
                return f"mk_bool(__eq({l}, {r}))"
            if op == "!=":
                return f"mk_bool(!__eq({l}, {r}))"
            if op in ("<", "<=", ">", ">="):
                c = {"<": "< 0", "<=": "<= 0", ">": "> 0", ">=": ">= 0"}[op]
                return f"mk_bool(__cmp({l}, {r}) {c})"
            raise WasmError(f"unsupported operator '{op}'")
        if kind == "call":
            return self._call(node, scope)
        if kind == "parallel":
            return self._parallel(node, scope)
        raise WasmError(f"unsupported expression '{kind}' in the WASM subset")

    def _parallel(self, node, scope):
        """Structured concurrency (SPEC §13), declared-order:
        the interpreter's own offence scan runs first (a
        refused verb in a branch is a runtime PARALLEL REFUSED
        at the block's position, before its entry receipt);
        each branch then compiles to its own C function under
        the branch scope rules, and a per-site join function
        seals the entry/join receipts and collects results."""
        branches = node[1]
        for i, b in enumerate(branches, 1):
            off = _parallel_branch_offence(b)
            if off is not None:
                name, reason = off
                if name == "grant":
                    msg = ("GRANT BROKEN: 'grant' belongs at the "
                           "top level of the program — a grant "
                           f"inside branch {i} of a parallel block "
                           "grants nothing (the checker faults "
                           "this before the run)")
                else:
                    msg = (f"PARALLEL REFUSED: '{name}' cannot "
                           f"run inside branch {i} of a parallel "
                           f"block — {reason}")
                return f"__die_val({cstr(msg)})"
        branch_names = []
        for b in branches:
            self._seq += 1
            bnm = f"__branch{self._seq}"
            fake = ("fn", bnm, [], None, None, b)
            locals_ = self._fn_locals(fake)
            bscope = {n: f"v_{n}" for n in locals_}
            lines = [f"static Val {bnm}(void) {{"]
            for lv in sorted(locals_):
                lines.append(f"  Val v_{lv} = mk_nothing();")
            lines.append("  Val __result = mk_nothing();")
            prev = self._branch_locals
            self._branch_locals = set(locals_)
            lines += self.block(b, bscope, in_fn=True, depth=1)
            self._branch_locals = prev
            lines.append("__epi:")
            lines.append("  return __result;")
            lines.append("}")
            self._extra_fns.append((bnm, lines))
            branch_names.append(bnm)
        self._seq += 1
        pnm = f"__parallel{self._seq}"
        plines = [f"static Val {pnm}(void) {{"]
        for j in range(len(branch_names)):
            plines.append(f"  Val __r{j};")
        plines.append(f"  __parallel_begin({len(branch_names)});")
        for j, bnm in enumerate(branch_names):
            plines.append(f"  __par_branch({j + 1});")
            plines.append(f"  __r{j} = {bnm}();")
            plines.append("  __par_merge();")
        plines.append(f"  __parallel_join({len(branch_names)});")
        items = ", ".join(f"__r{j}" for j in range(len(branch_names)))
        plines.append(f"  return __list_make({len(branch_names)}, "
                      f"(Val[]){{{items}}});")
        plines.append("}")
        self._extra_fns.append((pnm, plines))
        return f"{pnm}()"

    def _call(self, node, scope):
        callee, args = node[1], node[2]
        argstr = ", ".join(self.expr(a, scope) for a in args)
        arr = f"(Val[]){{{argstr}}}" if args else "(Val[]){0}"
        if callee[0] == "var":
            name = callee[1]
            shadowed = name in scope or name in self.globals or name in self.fns
            if not shadowed and name in ("http_fetch", "fetch") \
                    and "net" not in self.static_grants:
                # The CAPABILITY DENIED judgement (BETTER W1B,
                # native family 4 the model): in a program that
                # grants `net` nowhere, the call can only fault
                # on the missing grant after its arguments are
                # evaluated — compile exactly that judgement.
                # The granted form stays refused by name below.
                return (f"__power_nogrant(\"net\", {cstr(name)}, "
                        f"{len(args)}, {arr})")
            if not shadowed and name in CARRIED_BUILTINS:
                # builtin arguments are forced at the call, as
                # the interpreter's dispatch does (user-function
                # arguments are NOT forced)
                fargstr = ", ".join(
                    f"__force({self.expr(a, scope)})" for a in args)
                farr = f"(Val[]){{{fargstr}}}" if args else "(Val[]){0}"
                if name in ("upper", "lower"):
                    return f"__b_case({len(args)}, {farr}, {1 if name == 'upper' else 0})"
                return f"{BUILTIN_C[name]}({len(args)}, {farr})"
            if not shadowed and name in ("session_open",
                                         "session_send",
                                         "session_close"):
                raise WasmError(
                    f"'{name}' (testified sessions, SPEC §20) "
                    f"is outside the WASM subset — refused by "
                    f"name (no spawn power exists in the "
                    f"target; the interpreter carries sessions)")
            if not shadowed and name in ("succession_grant",
                                         "succession_claim",
                                         "succession_revoke",
                                         "succession_contest",
                                         "succession_withdraw",
                                         "succession_reaffirm",
                                         "succession_recover",
                                         "succession_status"):
                raise WasmError(
                    f"'{name}' (attested succession, SPEC §22) "
                    f"is outside the WASM subset — refused by "
                    f"name (the interpreter carries succession)")
            if not shadowed and name in ("identity_revoke",
                                         "identity_revoked"):
                raise WasmError(
                    f"'{name}' (identity revocation, SPEC §23) "
                    f"is outside the WASM subset — refused by "
                    f"name (the interpreter carries revocation)")
            if not shadowed and name in REFUSED_BUILTINS:
                raise WasmError(
                    f"'{name}' is outside the WASM subset — refused by "
                    f"name (the interpreter and the JS backend carry it; "
                    f"eriw does not)")
            if name in self.fns:
                return f"__call_id({self.fn_ids[name]}, {len(args)}, {arr})"
            return f"__call({self._read(name, scope)}, {len(args)}, {arr})"
        return f"__call({self.expr(callee, scope)}, {len(args)}, {arr})"

    # ---------- statements ----------
    def block(self, stmts, scope, in_fn, depth):
        lines = []
        for s in stmts:
            lines += self.stmt(s, scope, in_fn, depth)
        return lines

    def stmt(self, node, scope, in_fn, depth):
        kind = node[0]
        if kind == "let":
            return [f"{self._lvalue(node[1], scope)} = {self.expr(node[2], scope)};"]
        if kind == "settarget":
            target, value = node[1], self.expr(node[2], scope)
            if target[0] == "var" and self._branch_locals is not None \
                    and target[1] not in self._branch_locals:
                # BranchEnv.assign: a branch may not assign to a
                # name belonging to an enclosing scope — judged
                # at the statement, after the RHS is evaluated
                msg = (f"PARALLEL REFUSED: a branch assigns to "
                       f"'{target[1]}', which belongs to the "
                       f"enclosing scope — branches are isolated: "
                       f"keep writes branch-local with 'let' and "
                       f"return the result (results are collected "
                       f"in declared branch order)")
                return [f"(void)({value});", f"die({cstr(msg)});"]
            if target[0] == "var":
                return [f"{self._lvalue(target[1], scope)} = {value};"]
            return [f"__setindex({self.expr(target[1], scope)}, "
                    f"{self.expr(target[2], scope)}, {value});"]
        if kind == "print":
            return [f"__print({self.expr(node[1], scope)});"]
        if kind == "check":
            msg = f"CHECK FAILED: ({unparse(node[1])})"
            return [f"if (!__truthy({self.expr(node[1], scope)})) die({cstr(msg)});"]
        if kind == "expr":
            return [f"(void)({self.expr(node[1], scope)});"]
        if kind == "return":
            if not in_fn:
                raise WasmError("'return' at the top level is outside "
                                "the WASM subset — refused by name")
            val = self.expr(node[1], scope) if node[1] is not None else "mk_nothing()"
            return [f"__result = {val};", "goto __epi;"]
        if kind == "if":
            lines = [f"if (__truthy({self.expr(node[1], scope)})) {{"]
            lines += self.block(node[2], scope, in_fn, depth + 1)
            lines.append("}")
            if node[3] is not None:
                lines.append("else {")
                lines += self.block(node[3], scope, in_fn, depth + 1)
                lines.append("}")
            return lines
        if kind == "while":
            t = self._fresh("lp")
            lines = [f"{{ long {t} = 0;",
                     f"while (__truthy({self.expr(node[1], scope)})) {{"]
            lines += self.block(node[2], scope, in_fn, depth + 1)
            lines.append(f"if (++{t} > 100000000L) "
                         f"die(\"loop ran too long (safety stop)\");")
            lines.append("} }")
            return lines
        if kind == "for":
            t = self._fresh("it")
            lv = self._lvalue(node[1], scope)
            lines = [f"{{ Val {t} = __iter_list({self.expr(node[2], scope)});",
                     f"for (int {t}i = 0; {t}i < {t}.list->len; {t}i++) {{",
                     f"{lv} = {t}.list->items[{t}i];"]
            lines += self.block(node[3], scope, in_fn, depth + 1)
            lines.append("} }")
            return lines
        if kind == "fn" or kind == "shape":
            return []  # hoisted; nested forms refused at collection
        if kind == "example":
            return []  # inert in a run (the interpreter's rule)
        if kind == "grant":
            if depth > 0 or in_fn:
                msg = ("GRANT BROKEN: 'grant' belongs at the top level "
                       "of the program — a grant buried in a function, "
                       "a block or an example grants nothing (the "
                       "checker faults this before the run)")
                return [f"die({cstr(msg)});"]
            return [f"__grant_add({cstr(cap)});"
                    for cap in node[1]]
        if kind == "budget":
            return [f"__budget_decl({cstr(node[1])}, {self.expr(node[2], scope)});"]
        if kind == "retain":
            # The invalid-LITERAL-rule judgement only (BETTER
            # W1B, native family 5 the model): the checker
            # judges literal rules pre-run and the runtime at
            # the statement, in the same words (eri3's
            # _retain_rule) — emit that judgement at the
            # statement's exact position. A valid literal rule
            # (segmentation itself, case 26) or any computed
            # rule keeps the standing refusal by name.
            if node[1][0] == "num" and node[2][0] == "num":
                try:
                    _retain_rule(node[1][1], node[2][1])
                except OlaError as e:
                    return [f"die({cstr(str(e))});"]
                raise WasmError(
                    "'retain' is outside the WASM subset — "
                    "refused by name (segmentation stays with "
                    "the interpreter; only an invalid literal "
                    "rule's judgement is carried)")
            raise WasmError(
                "'retain' is outside the WASM subset — refused "
                "by name (only an invalid literal rule's "
                "judgement is carried)")
        if kind == "hand":
            raise WasmError(
                "'hand' policy declarations (the testified "
                "hand, SPEC §15) are not supported by the "
                "WASM subset — refused by name")
        if kind == "session":
            raise WasmError(
                "'session' policy declarations (testified "
                "sessions, SPEC §20) are not supported by the "
                "WASM subset — refused by name (no spawn power "
                "exists in the target, §15's reason)")
        if kind == "module":
            # An imported module (eri3's expansion has already
            # renamed and inlined it): its definitions enter at
            # the import point — fn/shape defs are hoisted like
            # the program's own — and its examples RUN there,
            # unconditionally, exactly as in the interpreter and
            # the native backend, so the vow receipts they seal
            # agree entry for entry. Named residue: an example
            # fault is NOT wrapped in MODULE REFUSED here — the
            # wrap needs a fault-catching frame (native uses
            # setjmp) and freestanding WASM has none, so a
            # failing example dies in the underlying fault's own
            # words; passing examples are byte-identical.
            lines = []
            for d in node[3]:
                if d[0] not in ("fn", "shape"):
                    lines += self.stmt(d, scope, in_fn, depth)
            if node[4]:
                # the import-time marker (credibility item 5):
                # the act is named in testimony at the import
                # point, before any example power, identically
                # in every backend
                _mod_detail = (
                    f"module '{node[2]}' imported: its "
                    f"{len(node[4])} example(s) execute at "
                    f"import under the importing program's grants")
                lines.append(
                    f'  __receipt("module", {cstr(_mod_detail)});')
            for e in node[4]:
                lines += self.block(e[2], scope, in_fn, depth)
            return lines
        if kind == "atomic":
            raise WasmError(f"'{kind}' is outside the WASM subset — "
                            f"refused by name")
        raise WasmError(f"unsupported statement '{kind}' in the WASM subset")

    # ---------- functions ----------
    def _vow_fail(self, name, which, vow_node, scope, given_parts):
        lines = ["{ SB __sb = {0, 0, 0};"]
        pre = f"VOW BROKEN in {name}(): {which} failed — ({unparse(vow_node)}) with "
        lines.append(f"sb_put(&__sb, {cstr(pre)});")
        for i, part in enumerate(given_parts):
            if i:
                lines.append('sb_put(&__sb, ", ");')
            lines.append(part)
        lines.append("die(__sb.buf); }")
        return lines

    def fn_def(self, name, fn):
        _, _, params, req, ens, body = fn
        locals_ = self._fn_locals(fn)
        scope = {n: f"v_{n}" for n in locals_}
        sig = ", ".join(f"Val v_{p}" for p in params) or "void"
        lines = [f"static Val fn_{name}({sig}) {{"]
        for lv in sorted(locals_ - set(params)):
            lines.append(f"  Val v_{lv} = mk_nothing();")
        lines.append("  Val __result = mk_nothing();")
        lines.append('  if (++__call_depth > 160) die("STACK BROKEN: '
                     'the program exceeded Eri\'s call depth limit '
                     'of 160 \u2014 a function calling itself without '
                     'end, or calls nested beyond the language\'s '
                     'bound. Every Eri engine faults it by name at '
                     'the same depth");')
        if req is not None:
            lines.append(f"  if (!__truthy({self.expr(req, scope)}))")
            given = []
            for p in params:
                given.append(f"sb_put(&__sb, {cstr(p + '=')});")
                given.append(f"sb_put(&__sb, __fmt(v_{p}));")
            lines += ["  " + l for l in
                      self._vow_fail(name, "requires", req, scope, given)]
            lines.append(f"  __receipt(\"vow\", {cstr(name + ' requires held')});")
        lines += self.block(body, scope, in_fn=True, depth=1)
        lines.append("__epi:")
        if ens is not None:
            escope = {p: f"v_{p}" for p in params}
            escope["result"] = "__result"
            lines.append(f"  if (!__truthy({self.expr(ens, escope)}))")
            given = ['sb_put(&__sb, "result=");',
                     'sb_put(&__sb, __fmt(__result));']
            lines += ["  " + l for l in
                      self._vow_fail(name, "ensures", ens, escope, given)]
            lines.append(f"  __receipt(\"vow\", {cstr(name + ' ensures held')});")
        lines.append("  __call_depth--;")
        lines.append("  return __result;")
        lines.append("}")
        return lines

    # ---------- shapes ----------
    def shape_validator(self, name, fields):
        lines = [f"static const char *__validate_{name}(Val __rec) {{"]
        # unknown fields first (the interpreter's order)
        lines.append("  for (int __i = 0; __i < __rec.rec->len; __i++) {")
        lines.append("    const char *__k = __rec.rec->keys[__i];")
        lines.append("    int __known = 0;")
        for fname, _, _ in fields:
            lines.append(f"    if (__strcmp(__k, {cstr(fname)}) == 0) __known = 1;")
        lines.append("    if (!__known) { SB __sb = {0, 0, 0};")
        lines.append(f"      sb_put(&__sb, {cstr(f'SHAPE BROKEN: {name} has no field called ')});")
        lines.append("      sb_put(&__sb, __k); sb_put(&__sb, \"'\");")
        lines.append("      return __sb.buf; }")
        lines.append("  }")
        for fname, rule, where in fields:
            lines.append("  { Val __fv;")
            miss = f"SHAPE BROKEN: {name} is missing its '{fname}' field"
            lines.append(f"    if (!__rec_get(__rec.rec, {cstr(fname)}, &__fv)) "
                         f"return __dup({cstr(miss)});")
            fail = (f"{{ SB __sb = {{0, 0, 0}}; "
                    f"sb_put(&__sb, {cstr(f'SHAPE BROKEN: {name}.{fname} must be {rule}, got ')}); "
                    f"sb_put(&__sb, __fmt(__fv)); return __sb.buf; }}")
            if rule == "text":
                lines.append(f"    if (__fv.tag != T_STR) {fail}")
            elif rule == "number":
                lines.append(f"    if (__fv.tag != T_NUM) {fail}")
            elif rule == "cents":
                lines.append(f"    if (__fv.tag != T_NUM || __fv.num < 0) {fail}")
            elif rule == "count":
                lines.append(f"    if (__fv.tag != T_NUM || __fv.num < 0 || "
                             f"__fv.num != __builtin_floor(__fv.num)) {fail}")
            elif rule == "bool":
                lines.append(f"    if (__fv.tag != T_BOOL) {fail}")
            elif rule == "anything":
                pass
            elif rule == "tensor":
                lines.append(f"    {fail}")
            elif rule in self.shapes:
                rid = self.shape_ids[rule]
                lines.append(f"    if (__fv.tag != T_REC) {fail}")
                lines.append(f"    else if (__fv.rec->shape != {rid}) {{")
                lines.append(f"      const char *__ne = __validate_{rule}(__fv);")
                lines.append("      if (__ne) return __ne;")
                lines.append(f"      __fv.rec->shape = {rid}; }}")
            else:
                unk = f"SHAPE BROKEN: unknown rule '{rule}' for {name}.{fname}"
                lines.append(f"    return __dup({cstr(unk)});")
            if where is not None:
                wscope = {fname: "__fv"}
                wfail = (f"{{ SB __sb = {{0, 0, 0}}; "
                         f"sb_put(&__sb, {cstr(f'SHAPE BROKEN: {name}.{fname} failed its where rule, got ')}); "
                         f"sb_put(&__sb, __fmt(__fv)); return __sb.buf; }}")
                lines.append(f"    if (!__truthy({self.expr(where, wscope)})) {wfail}")
            lines.append("  }")
        lines.append("  return (const char *)0;")
        lines.append("}")
        return lines

    # ---------- assembly ----------
    def compile(self):
        head = [RUNTIME_C, RUNTIME_C2, TENSOR_C, DISPATCH_PRELUDE]
        for g in sorted(self.globals):
            head.append(f"static Val g_{g};")
        for name, fn in self.fns.items():
            sig = ", ".join(f"Val v_{p}" for p in fn[2]) or "void"
            head.append(f"static Val fn_{name}({sig});")
        for name in self.shapes:
            head.append(f"static const char *__validate_{name}(Val __rec);")
        head.append("static const char *__validate_by_id(int id, Val rec) {")
        head.append("  switch (id) {")
        for name, sid in self.shape_ids.items():
            head.append(f"    case {sid}: return __validate_{name}(rec);")
        head.append("  }")
        head.append('  return "SHAPE BROKEN: unknown shape";')
        head.append("}")
        # Generate the body sections first: lazy thunks are
        # discovered while generating them, and their prototypes
        # must land in `head` (assembled below, after generation).
        validators = []
        for name, fields in self.shapes.items():
            validators += self.shape_validator(name, fields)
        fn_defs = []
        for name, fn in self.fns.items():
            fn_defs += self.fn_def(name, fn)
        out = []
        # dispatch
        out.append("static Val __call(Val f, int n, Val *a) {")
        out.append("  if (f.tag != T_FN) { SB __sb = {0, 0, 0}; "
                   "sb_put(&__sb, __fmt(f)); "
                   "sb_put(&__sb, \" is not callable\"); die(__sb.buf); }")
        out.append("  switch (f.fn) {")
        for name, fid in self.fn_ids.items():
            fn = self.fns[name]
            args = ", ".join(f"a[{i}]" for i in range(len(fn[2])))
            call = f"fn_{name}({args})" if args else f"fn_{name}()"
            out.append(f"    case {fid}: __fn_arity({cstr(name)}, n, "
                       f"{len(fn[2])}); return {call};")
        out.append("  }")
        out.append('  die("unknown function");')
        out.append("  return mk_nothing();")
        out.append("}")
        # main
        scope = {g: f"g_{g}" for g in self.globals}
        out.append("static void __eri_main(void) {")
        for s in self.program:
            if s[0] in ("fn", "shape"):
                continue
            out += self.stmt(s, scope, in_fn=False, depth=0)
        out.append("}")
        out.append(r'''
__attribute__((export_name("eri_run")))
int eri_run(void) {
  sb_put(&__rc_json, "[\n");
  __receipt("run", "program started");
  __eri_main();
  __receipt("run", "program finished clean");
  __rc_close();
  return 0;
}
__attribute__((export_name("eri_json")))
const char *eri_json(void) { return __rc_json.buf ? __rc_json.buf : ""; }
__attribute__((export_name("eri_json_len")))
int eri_json_len(void) { return (int)__rc_json.len; }
__attribute__((export_name("eri_head")))
const char *eri_head(void) { return __rc_chain; }
__attribute__((export_name("eri_head_len")))
int eri_head_len(void) { return 64; }
''')
        for nm, _code in self._thunks:
            head.append(f"static Val {nm}(void);")
        for nm, _lines in self._extra_fns:
            head.append(f"static Val {nm}(void);")
        thunk_defs = [
            f"static Val {nm}(void) {{ return {code}; }}"
            for nm, code in self._thunks]
        extra_defs = [line for _nm, lines in self._extra_fns
                      for line in lines]
        return "\n".join(head + validators + fn_defs
                         + thunk_defs + extra_defs + out) + "\n"


def compile_source(src, base_dir="."):
    # the interpreter's own parse: module shapes collected,
    # imports expanded (renamed, dependencies first, loaded
    # once) before codegen ever sees the program
    program = parse_program_source(src, base_dir)
    c_src = CGen(program).compile()
    # the authority leg (credibility program item 4): the WASM
    # host presents no ceiling environment — the harness's
    # imports carry no env channel — so the leg's ceilings are
    # null by construction and the detail is final at compile
    # time, sealed as entry 0 by eri_run. The REPAIR-001
    # bindings ride the same fact: dependency digests are
    # compile-time facts and seal here; the argument commitment
    # and an output entry need a runtime channel this host does
    # not have, so they seal uncommitted (live=False) and WASM
    # chains stand PARTIALLY BOUND, saying so.
    detail = authority_leg_template(src, program, base_dir,
                                    "wasm", live=False)
    for tok in _CEIL_SENTINELS.values():
        detail = detail.replace(f'"{tok}"', "null")
    marker = '  __receipt("run", "program started");'
    assert c_src.count(marker) == 1
    c_src = c_src.replace(
        marker,
        f'  __receipt("genesis", {cstr(detail)});\n' + marker, 1)
    return c_src


HARNESS_JS = r'''
"use strict";
const fs = require("fs");
const [wasmPath, receiptsPath] = process.argv.slice(2);
class ExitSignal { constructor(code) { this.code = code; } }
let memory = null;
function readBytes(ptr, len) {
  return Buffer.from(new Uint8Array(memory.buffer, ptr, len));
}
const imports = { env: {
  out: (p, l) => process.stdout.write(readBytes(p, l)),
  err: (p, l) => process.stderr.write(readBytes(p, l)),
  exit: (code) => { throw new ExitSignal(code); },
} };
(async () => {
  const bytes = fs.readFileSync(wasmPath);
  const { instance } = await WebAssembly.instantiate(bytes, imports);
  memory = instance.exports.memory;
  let rc = 0;
  try {
    rc = instance.exports.eri_run();
  } catch (e) {
    if (e instanceof ExitSignal) rc = e.code;
    else throw e;
  }
  if (receiptsPath && receiptsPath !== "-") {
    const jp = instance.exports.eri_json();
    const jl = instance.exports.eri_json_len();
    fs.writeFileSync(receiptsPath, readBytes(jp, jl));
  }
  process.exit(rc);
})();
'''


def build(src_path, out_path, cc="clang"):
    try:
        with open(src_path) as f:
            src = f.read()
    except OSError as e:
        print(f"eriw: cannot read {src_path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    try:
        c_src = compile_source(
            src, os.path.dirname(os.path.abspath(src_path)))
    except WasmError as e:
        print(f"eriw: REFUSED: {e}", file=sys.stderr)
        return 1
    except OlaError as e:
        # a syntax fault from the shared parser: refused by name at
        # compile time, never a host traceback (SPEC SS3, D-syntax)
        print(f"eriw: REFUSED: {e}", file=sys.stderr)
        return 1
    c_path = out_path + ".c"
    with open(c_path, "w") as f:
        f.write(c_src)
    # -z stack-size: wasm-ld's default C stack (64 KB) is sized
    # for small modules; a program whose main inlines imported
    # modules' examples (import, compile-time expansion) builds
    # argument arrays as compound literals on that stack and
    # overflows it mid-run (a memory trap, not a judgement).
    # 8 MB is the carried size — layout only, no semantics.
    cmd = [cc, "--target=wasm32", "-nostdlib", "-ffreestanding",
           "-fno-builtin", "-O2", "-Wl,--no-entry",
           "-Wl,-z,stack-size=8388608",
           "-Wl,--export=eri_run", "-Wl,--export=eri_json",
           "-Wl,--export=eri_json_len", "-Wl,--export=eri_head",
           "-Wl,--export=eri_head_len", "-Wl,--export-memory",
           "-o", out_path, c_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"eriw: clang failed:\n{r.stderr}", file=sys.stderr)
        return 1
    return 0


def run(src_path, want_receipts):
    tmp = tempfile.mkdtemp(prefix="eriw-")
    wasm = os.path.join(tmp, "prog.wasm")
    rc = build(src_path, wasm)
    if rc != 0:
        return rc
    harness = os.path.join(tmp, "harness.js")
    with open(harness, "w") as f:
        f.write(HARNESS_JS)
    receipts = src_path + ".receipts.json" if want_receipts else "-"
    r = subprocess.run(["node", harness, wasm, receipts],
                       capture_output=False)
    return r.returncode


def main():
    args = sys.argv[1:]
    if not args:
        print("usage: eriw.py build <file.ola> [-o <out.wasm>] | "
              "eriw.py run <file.ola> [--receipts]")
        return 1
    mode = "build"
    if args[0] in ("build", "run"):
        mode = args.pop(0)
    want_receipts = "--receipts" in args
    args = [a for a in args if a != "--receipts"]
    cc = "clang"
    if "--cc" in args:
        i = args.index("--cc")
        cc = args[i + 1]
        args = args[:i] + args[i + 2:]
    out_path = None
    if "-o" in args:
        i = args.index("-o")
        out_path = args[i + 1]
        args = args[:i] + args[i + 2:]
    if not args:
        print("eriw: no program given", file=sys.stderr)
        return 1
    src_path = args[0]
    if mode == "run":
        return run(src_path, want_receipts)
    if out_path is None:
        out_path = src_path[:-4] + ".wasm" if src_path.endswith(".ola") \
            else src_path + ".wasm"
    return build(src_path, out_path, cc)


if __name__ == "__main__":
    sys.exit(main())
