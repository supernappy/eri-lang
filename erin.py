#!/usr/bin/env python3
"""erin — the Eri native compiler, v1 (Benchmark #3).

Compiles the pure subset of Ola to a single C file and builds it with
the system C compiler at -O3. This is the decisive step past V8: no
interpreter, no JS runtime, no 61 MB floor — a compiled Ola program is
a small native binary whose numbers, lists and records ride in a
tagged value type, and whose loops are C loops.

Supported subset — anything outside it is REFUSED at compile
time, loudly, with the construct named; nothing is silently
miscompiled:
  * numbers, text, bools, nothing; lists and records (literals,
    indexing, index assignment, push/len/keys/range/upper/lower/
    split/join/contains)
  * functions (incl. recursion), if/while/for, return, let/set
  * vows: requires/ensures compile to runtime checks with the
    interpreter's exact message format
  * shapes: construction + validation + mutation re-validation
    compiled in, with the interpreter's exact SHAPE BROKEN messages
    (finish push; a shape must be declared at the top level)
  * check statements compile to always-on assertions
  * the tensor (v1.13): packed doubles with the shape in the
    value, whole-tensor operations, `budget tensor` judged
    before each allocation, digest receipts identical to the
    other backends (the build adds -ffp-contract=off so matmul
    rounds bit-identically everywhere)
  * operations (v1.14): conv1d / conv2d (true convolution,
    full mode) and fft / ifft (radix-2, complex values
    interleaved in an [n, 2] tensor) in the same tensor
    runtime — same fault words, same charge before allocation,
    same fixed operation order, so their digests agree too
  * the deterministic powers (GAP G7, native completeness):
    grants are runtime state and gate every power exactly as
    the interpreter's _need does; budgets on powers (`budget
    money`, `budget files`, ...) are charged by the same
    _spend rule; `pay` (in-memory in every backend — no store);
    files (read_file / write_file / stat_file) under the
    working directory, sealing data-bearing power receipts;
    `atomic` over exactly the state these powers can touch
    (budget charges + written files), via a fault-catching
    frame — receipts are never rolled back, a `return` leaving
    the block seals nothing, exactly as the interpreter;
    identity (my_key / fingerprint / sign / verify_claim —
    the verify side is the interpreter's checkvalid equation,
    S < L judged, over the same RFC 8032 port that signs);
    the commons' claim / read_claims and the halt stop-word
    (signed records in the OLA_COMMONS store, verify-on-read);
    the money ledger (issue / transfer / balance / balance_of
    — signed records in the OLA_LEDGER store, balances derived
    by verifying every record); scalar `lazy` whose captures
    are globals only (a lazy capturing a function local is
    refused by name — a native frame's slots die with the
    frame, a promise may not); and the CAPABILITY DENIED
    judgement for http_fetch / fetch in a program that grants
    `net` nowhere (the granted form stays refused by name
    below).
  * the completeness families (BETTER W1a): imports (module
    functions compiled, module examples run at the import
    point under the interpreter's MODULE REFUSED wrapping,
    first-class function values so the std higher-order verbs
    compile); `parallel` blocks (SPEC §13: branches run in
    declared order, receipts and prints buffered per branch
    and sealed at the merge, budgets partitioned by the
    interpreter's own rule, branch faults suffixed and halted
    at the join); `retain` (the rule is judged with the
    interpreter's own messages; segmentation itself is born
    only in serving runs, so a one-shot run keeps the legacy
    receipts form byte-for-byte, exactly as the interpreter);
    an undefined name is a poison value that faults at its
    read with the interpreter's exact words; discovery
    (list_service / unlist / discover / directory — signed
    listings over the commons store, directory derived by
    verification); Genologos (scatter / assemble over the
    fragments store, the interpreter's payload and template
    judgements carried whole); and the Deal (deal_offer and
    the acts, deal_status / read_deals, the derived deal book,
    template settlement, and the escrow adjustment inside
    balance derivation).
Refused: examples (inert in a normal run everywhere; native
has no check mode yet) and the verbs whose
testimony seals wall-clock milliseconds (granted http_fetch /
fetch, ws_exchange — no run can reproduce another's chain),
plus sync. serve and the ws_* channels are CARRIED since
BUILDABLE item 3a (SPEC §9): raw sockets under the stage-3
kernel floor, the interpreter's judgements and receipts
word-for-word; the testified hand (SPEC §15) since item 3b;
`tabulate` (render-on-observation, SPEC §10's lazy sequences)
since CLOSE-THE-FOUR Step 3 — the LazySeqObj runtime above
__lazy_force, proven by proofs/prove_render_native.py.

RECEIPTS (finish push): a native binary run with --receipts
testifies exactly like the interpreter and the JS compiler — the
same hash-chained log (run/vow/shape receipts) at
<binary>.receipts.json, signed by the same Ed25519 identity
(eriid-compatible; `eri3.py verify` accepts it). The C port of
SHA-256/SHA-512/Ed25519 is validated against the Python
originals' vectors, and chain heads are proven identical across
all three backends.

MEMORY (memory-gap work, Dec 20): heap values — text, lists,
records — are reference-counted. Every value generated code holds
owns one count; scope exit, overwrite, and consumption release it,
and a value whose count reaches zero returns its storage to
size-classed free lists layered on the bump arena, so dead records
are reused by later allocations instead of accumulating. The
release cascade is iterative (data depth never becomes C stack
depth) and counts saturate rather than overflow. T3 shop peak
RSS: 16.9 MB -> 7.3 MB, below CPython's 10.0 MB; see
MEMORY-GAP-REPORT.md.

MEMORY 2 (memory-gap 2, Dec 20): the three costs that round
named are closed. (1) The count traffic itself: codegen borrows
every operand it can prove stays owned — variables and literals
through consume-flag helper twins, field keys interned without
becoming counted values, immortal startup string literals,
move-on-return, statement push, and for-loop borrows under
strict no-escape conditions — and pays full counting wherever
the proof fails. (2) Blocks over 64 KB: freed ones become
reusable spans over the arena (best-fit, split, coalesce)
instead of dying in it. (3) Reference cycles: a bounded
Bacon-style trial-deletion collector (see the cycle-collection
block below) reclaims unreachable lists/records; its disclosed
bounds — dropped candidacies under cascade pressure, a
65,536-node trial cap — leak until the next decref, never
dangle. The stress proofs (proofs/stress_memory.ola for live
cycles, proofs/stress_cycles.ola for dead ones, proofs/
prove_native_memory.py) demand byte-identical output and run
clean under ASan+UBSan; see MEMORY-GAP-2-REPORT.md.

Number limits (shared with the JS compiler, tighter than the
interpreter): numbers are IEEE doubles — integers are exact to 2^53;
the interpreter's arbitrary-precision ints are not reproduced.
Number formatting is the canonical SPEC SS11 rule (Eri improvements
item 3): an integral double prints its exact integer value in full
digits at any magnitude, and non-integral values follow the
interpreter's fixed/scientific thresholds — see __fmt_num.

Usage: erin.py <file.ola> [-o <out>] [--cc <compiler>]
       (default out: <file> with .ola stripped; the .c is kept
        alongside as <out>.c)
"""
import sys, os, subprocess, hashlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eri3 import tokenize, Parser, unparse, OlaError, _retain_rule
from eri3 import _parallel_branch_offence, parse_program_source
from eri3 import authority_leg_template as _authority_leg_template
from eri3 import STDLIB_DIR as _ERI3_STDLIB_DIR
from eri3 import BUILTINS as _ERI3_BUILTINS


class NativeError(Exception):
    pass


RUNTIME_C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <math.h>
#include <ctype.h>
#include <setjmp.h>
#include <errno.h>
#include <dirent.h>
#include <unistd.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <poll.h>
#include <signal.h>
#include <limits.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <fcntl.h>
#ifdef __OLA_SSL
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <openssl/x509_vfy.h>
#include <openssl/x509v3.h>
#endif
#include <time.h>

/* NaN-boxed values: a Val is 8 bytes. A double is stored as itself;
   the quiet-NaN space carries tagged payloads (pointer + tag in the
   low bits). One canonical NaN pattern is reserved for the number
   NaN itself. Heap objects (records, lists, strings) are reference
   counted and their blocks recycle through size-classed free lists
   layered on the bump arena, so dead records are reused instead of
   accumulating (Benchmark #4 addendum); transient C buffers (fmt
   output, string builders, interned keys) still live in the arena
   and are never freed. A value caught in a reference cycle is
   never reclaimed — it leaks into the arena rather than risk
   freeing something alive. */
typedef uint64_t Val;
#define QNAN 0x7FF8000000000000ULL
#define NEG_QNAN 0xFFF8000000000000ULL
#define TAG_MASK 0x7FF8000000000000ULL
enum { TG_STR = 0, TG_LIST = 1, TG_REC = 2, TG_BOOL = 3, TG_NOTHING = 4,
       TG_TENSOR = 5, TG_LAZY = 6, TG_FUNC = 7 };
enum { T_NUM = 10, T_BOOL, T_STR, T_LIST, T_REC, T_NOTHING, T_TENSOR,
       T_LAZY = 17, T_FUNC = 18, T_LAZYSEQ = 19 };
#define VAL_NOTHING (QNAN | TG_NOTHING)

static __attribute__((always_inline)) inline int __is_tagged(Val v) { return (v & TAG_MASK) == TAG_MASK && v != QNAN && v != NEG_QNAN; }
/* A lazy sequence (tabulate, the render stone) rides in a
   TG_LIST pointer with bit 48 set — a bit the 48-bit pointer
   mask never carries, so __ptr is untouched and the value
   still reads as a tagged list pointer until __tag splits it
   out as T_LAZYSEQ. Every helper that can observe a list
   gives the sequence its own behaviour (the interpreter's
   LazySeq protocol); nothing may __as_list a sequence. */
#define SEQ_BIT (1ULL << 48)
static __attribute__((always_inline)) inline int __tag(Val v) {
  if (!__is_tagged(v)) return T_NUM;
  switch (v & 7) {
    case TG_STR: return T_STR;
    case TG_LIST: return (v & SEQ_BIT) ? T_LAZYSEQ : T_LIST;
    case TG_REC: return T_REC;
    case TG_BOOL: return T_BOOL;
    case TG_TENSOR: return T_TENSOR;
    case TG_LAZY: return T_LAZY;
    case TG_FUNC: return T_FUNC;
    default: return T_NOTHING;
  }
}
static __attribute__((always_inline)) inline int __is_seq(Val v) {
  return __is_tagged(v) && (v & 7) == TG_LIST && (v & SEQ_BIT);
}
static __attribute__((always_inline)) inline double __num(Val v) { double d; memcpy(&d, &v, 8); return d; }
static __attribute__((always_inline)) inline Val mk_num(double d) { if (isnan(d)) return QNAN; Val v; memcpy(&v, &d, 8); return v; }
static __attribute__((always_inline)) inline Val mk_bool(int b) { return QNAN | TG_BOOL | ((uint64_t)(b ? 1 : 0) << 3); }
static Val mk_nothing(void) { return VAL_NOTHING; }
static __attribute__((always_inline)) inline void *__ptr(Val v) { return (void *)(uintptr_t)(v & 0x0000FFFFFFFFFFF8ULL); }
static Val mk_ptr(int tag, const void *p) { return QNAN | (uint64_t)tag | (uint64_t)(uintptr_t)p; }

static char *__arena_top = NULL, *__arena_end = NULL;
#define ARENA_MAX_CHUNKS 8192
static char *__arena_chunks[ARENA_MAX_CHUNKS];
static int __arena_nchunks = 0;
static void *__arena(size_t n) {
  /* Every heap type is 8-byte aligned at most (Val, pointers,
     uint32 pairs), so the arena packs at 8, not 16 — on churn
     workloads the saved slack is megabytes (Benchmark #4). */
  n = (n + 7) & ~(size_t)7;
  if (!__arena_top || (size_t)(__arena_end - __arena_top) < n) {
    size_t cap = n > ((size_t)1 << 20) ? n : ((size_t)1 << 20);
    char *base = malloc(cap);
    if (!base) { fprintf(stderr, "ola: out of memory\n"); exit(1); }
    /* the arena owns its chunks for the life of the process;
       keep every base on record — the backing store stays
       addressable as a whole instead of surviving only as
       long as objects happen to point into it */
    if (__arena_nchunks < ARENA_MAX_CHUNKS)
      __arena_chunks[__arena_nchunks++] = base;
    __arena_top = base; __arena_end = base + cap;
  }
  void *p = __arena_top; __arena_top += n; return p;
}
static void *__arena_grow(void *old, size_t oldn, size_t newn) {
  if (old && (char *)old + oldn == __arena_top) {
    size_t extra = newn - oldn;
    if ((size_t)(__arena_end - __arena_top) >= extra) { __arena_top += extra; return old; }
  }
  void *p = __arena(newn);
  if (old) memcpy(p, old, oldn);
  return p;
}

/* Large-block reclamation (memory-gap 2). A block over the
   largest size class still comes from the arena, but freeing one
   now records it as a reusable span, and a later large
   allocation is served from the best-fitting span before the
   arena is asked for fresh memory. Spans split when the
   remainder stays useful and coalesce with abutting spans on
   free, so a churn of large arrays recycles a bounded set of
   pages instead of walking the arena forever. The arena remains
   the backing store and __grow_arr's in-place extension at the
   arena top is untouched: a reused span is simply never the
   at-the-top case, exactly as a mid-arena block never was. */
#define LG_MAX_SPANS 256
static struct { char *p; size_t n; } __lg_spans[LG_MAX_SPANS];
static int __lg_nspans = 0;
static void *__lg_alloc(size_t n) {
  int best = -1;
  for (int i = 0; i < __lg_nspans; i++)
    if (__lg_spans[i].n >= n &&
        (best < 0 || __lg_spans[i].n < __lg_spans[best].n))
      best = i;
  if (best < 0) return NULL;
  char *p = __lg_spans[best].p;
  size_t rem = __lg_spans[best].n - n;
  if (rem >= 4096) {
    size_t take = (n + 15) & ~(size_t)15;
    __lg_spans[best].p = p + take;
    __lg_spans[best].n -= take;
    return p;
  }
  /* hand out the whole span: the few bytes past the request are
     out of accounting for good (bounded by the split threshold,
     once per span) — the span comes back at exactly the
     requested size and is stable from then on */
  __lg_spans[best] = __lg_spans[--__lg_nspans];
  return p;
}
static void __lg_free(void *p, size_t n) {
  if (__lg_nspans >= LG_MAX_SPANS) return;  /* table full: the
    span leaks back to the arena — bounded, never corruption */
  __lg_spans[__lg_nspans].p = (char *)p;
  __lg_spans[__lg_nspans].n = n;
  __lg_nspans++;
  /* coalesce abutting spans (restart after each merge; the
     table is small and large frees are rare) */
  for (int i = 0; i < __lg_nspans; i++)
    for (int j = 0; j < __lg_nspans; j++) {
      if (i == j) continue;
      if (__lg_spans[i].p + __lg_spans[i].n == __lg_spans[j].p) {
        __lg_spans[i].n += __lg_spans[j].n;
        __lg_spans[j] = __lg_spans[--__lg_nspans];
        i = -1;
        break;
      }
    }
}

/* Managed allocation for heap values (Benchmark #4 addendum).
   Blocks up to 64 KB recycle through size-classed free lists
   (powers of two); larger blocks are served by the span
   allocator above. __free_block must be handed the same size
   the block was allocated with; callers free arrays by their
   capacity, which is the allocated size by construction. */
#define RC_NCLASS 13  /* 16, 32, 64, ..., 65536 */
static void *__rc_free[RC_NCLASS];
static int __rc_class(size_t n) {
  int i = 0;
  size_t c = 16;
  while (c < n && i < RC_NCLASS - 1) { c <<= 1; i++; }
  return i;
}
static size_t __rc_class_size(int i) { return (size_t)16 << i; }
static __attribute__((always_inline)) inline void *__alloc(size_t n) {
  if (n > __rc_class_size(RC_NCLASS - 1)) {
    void *p = __lg_alloc(n);
    return p ? p : __arena(n);
  }
  int i = __rc_class(n);
  if (__rc_free[i]) {
    void *p = __rc_free[i];
    __rc_free[i] = *(void **)p;
    return p;
  }
  return __arena(__rc_class_size(i));
}
static void __free_block(void *p, size_t n) {
  if (!p) return;
  if (n > __rc_class_size(RC_NCLASS - 1)) { __lg_free(p, n); return; }
  int i = __rc_class(n);
  *(void **)p = __rc_free[i];
  __rc_free[i] = p;
}
/* Grow a managed array: in place when the block ends exactly at
   the arena top (the space beyond it is virgin by definition,
   whatever the block's provenance), else allocate-copy-release. */
static void *__grow_arr(void *old, size_t oldn, size_t newn) {
  if (old && (char *)old + oldn == __arena_top &&
      (size_t)(__arena_end - __arena_top) >= newn - oldn) {
    __arena_top += newn - oldn;
    return old;
  }
  void *p = __alloc(newn);
  if (old) { memcpy(p, old, oldn); __free_block(old, oldn); }
  return p;
}

/* Refcounted string values: the Val points at the chars; the 8
   bytes before them hold {uint32 rc, uint32 len}. Only string
   VALUES live behind this header — raw C buffers (fmt output,
   interned keys, builder scratch) stay plain arena memory and
   are never counted. */
static __attribute__((always_inline)) inline char *__str_buf(size_t len) {
  char *base = __alloc(8 + len + 1);
  uint32_t *h = (uint32_t *)base;
  h[0] = 1; h[1] = (uint32_t)len;
  return base + 8;
}
static __attribute__((always_inline)) inline Val __str_dupn(const char *s, size_t n) {
  char *c = __str_buf(n);
  memcpy(c, s, n); c[n] = 0;
  return mk_ptr(TG_STR, c);
}
static uint32_t *__str_hdr(Val v) {
  return (uint32_t *)((char *)__ptr(v) - 8);
}
/* A string VALUE's length lives in its header, never in strlen:
   Eri text may contain NUL bytes (std/json's _CTRL table is the
   standing example), and every value-semantics op below reads
   the length from the header so such text keeps its full size.
   strlen stays correct only for raw C buffers (fmt output,
   interned keys, builder scratch), which are NUL-free by
   construction. */
static __attribute__((always_inline)) inline size_t __slen(Val v) { return __str_hdr(v)[1]; }
static char *__dup(const char *s) { size_t n = strlen(s) + 1; char *p = __arena(n); memcpy(p, s, n); return p; }
static char *__dupn(const char *s, size_t n) { char *p = __arena(n + 1); memcpy(p, s, n); p[n] = 0; return p; }

static Val mk_str(const char *s) { return __str_dupn(s, strlen(s)); }
static const char *__str(Val v) { return (const char *)__ptr(v); }

/* ============ text: Unicode scalar values (REPAIR-001, P0-B) =====
   Eri text is a sequence of Unicode scalar values (code
   points): len counts them, indexing and slicing step by
   them, iteration walks them — on every backend, the
   interpreter's Python-str semantics being normative. The
   native string stays UTF-8 bytes in memory; this layer is
   the one place that translates between byte offsets and
   code-point indices. A byte that cannot start or continue a
   valid sequence decodes as a single-byte code point (a
   fallback that keeps such strings total; interpreter text
   is valid UTF-8 by construction, so the fallback is a
   power-manufactured corner, not a reading of real text). */
static int __u8_cplen(unsigned char c) {
  if (c < 0x80) return 1;
  if ((c & 0xE0) == 0xC0) return 2;
  if ((c & 0xF0) == 0xE0) return 3;
  if ((c & 0xF8) == 0xF0) return 4;
  return 1;
}
static uint32_t __u8_decode(const unsigned char *s, size_t n,
                            int *used) {
  int len = __u8_cplen(s[0]);
  if (len == 1 || (size_t)len > n) { *used = 1; return s[0]; }
  for (int k = 1; k < len; k++)
    if ((s[k] & 0xC0) != 0x80) { *used = 1; return s[0]; }
  uint32_t cp = s[0] & (len == 2 ? 0x1F : len == 3 ? 0x0F : 0x07);
  for (int k = 1; k < len; k++) cp = (cp << 6) | (s[k] & 0x3F);
  *used = len;
  return cp;
}
static size_t __str_cpcount(Val v) {
  const unsigned char *s = (const unsigned char *)__str(v);
  size_t n = __slen(v), i = 0, count = 0;
  while (i < n) {
    int used; __u8_decode(s + i, n - i, &used);
    i += (size_t)used; count++;
  }
  return count;
}
/* the byte offset of the cp-th code point (cp == count: the end) */
static size_t __str_cp_offset(Val v, size_t cp) {
  const unsigned char *s = (const unsigned char *)__str(v);
  size_t n = __slen(v), i = 0, k = 0;
  while (i < n && k < cp) {
    int used; __u8_decode(s + i, n - i, &used);
    i += (size_t)used; k++;
  }
  return i;
}

/* String interning for record keys. A record-heavy program mints
   the same handful of key strings ("price", "qty", ...) hundreds
   of thousands of times; interning stores each distinct key once
   (in the arena, which never resets) and makes key identity a
   pointer comparison. Only record keys are interned — arbitrary
   program strings are not, so the table stays as small as the
   program's vocabulary of field names. */
#define INTERN_SLOTS 8192
static const char *__intern_tab[INTERN_SLOTS];
static const char *__intern(const char *s) {
  uint64_t h = 1469598103934665603ULL;
  for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
    h ^= *p; h *= 1099511628211ULL;
  }
  size_t i = (size_t)(h & (INTERN_SLOTS - 1));
  while (__intern_tab[i]) {
    if (strcmp(__intern_tab[i], s) == 0) return __intern_tab[i];
    i = (i + 1) & (INTERN_SLOTS - 1);
  }
  const char *copy = __dup(s);
  __intern_tab[i] = copy;
  return copy;
}
/* Compile-time-key interning (SPEED bench7): __index_key_go is
   only ever called with a C string LITERAL — the generated code
   passes cstr(field name) at each field-access site — whose
   address is stable for the life of the process and whose bytes
   can never change or be recycled. A small direct-mapped cache
   keyed by that address therefore skips the hash + probe walk on
   every repeat field access (the t7 profile showed ~950k intern
   calls in one run). Runtime strings (a program value used as an
   index, and __rec_set_cstr's runtime callers) never take this
   path: they go through __intern above, where identity is by
   content, as it must be — a heap string's address CAN be
   recycled with different bytes. */
#define INTERN_LIT_SLOTS 1024
static const char *__intern_lit_src[INTERN_LIT_SLOTS];
static const char *__intern_lit_out[INTERN_LIT_SLOTS];
static const char *__intern_lit(const char *s) {
  size_t i = (size_t)((uintptr_t)s >> 4) & (INTERN_LIT_SLOTS - 1);
  if (__intern_lit_src[i] == s) return __intern_lit_out[i];
  const char *r = __intern(s);
  __intern_lit_src[i] = s;
  __intern_lit_out[i] = r;
  return r;
}

/* The first six words of List and Rec are one shared prefix —
   refcount, length, capacity, then the cycle collector's three
   scratch words (generation mark, trial count, pin/flags) — so
   the collector can read either through GcHdr. The structs stay
   in the size classes they already occupied (List 24->32 bytes,
   Rec 40->48): the words come out of the class padding. */
typedef struct { uint32_t rc, len, cap, gmark, gtrial, gcyc; } GcHdr;
typedef struct { uint32_t rc, len, cap, gmark, gtrial, gcyc; Val *items; } List;
typedef struct {
  uint32_t rc, len, cap, gmark, gtrial, gcyc;
  const char *shape;   /* NULL for a plain record; the shape's name
                          (an interned string) for a shaped one */
  char **keys;         /* interned key strings */
  Val *vals;
} Rec;
/* The tensor (v1.13): dense doubles packed contiguously, shape
   carried in the value. No Val children, so the cycle collector
   never sees it; refcounting alone reclaims it, data block and
   all, through the same size-classed free lists. */
/* The autograd graph node (stone #28, carried natively by
   stone #36): (op, inputs, aux) naming the operation that made
   this tensor and the values it was made from — the graph
   rides on the values, exactly as in the interpreter. Inputs
   are Vals (a tensor, or a scalar for a tensor-scalar binop);
   VAL_NOTHING marks an absent second input. aux carries the
   resolved axis (softmax, tstack) or (axis, lo, hi) (tslice).
   The node holds a count on each tagged input, released when
   the tensor dies or a hand write retires the graph. The
   graph is a DAG by construction (a result points only at
   older values), so refcounting alone reclaims it. */
typedef struct {
  char op[24];
  Val in[2];
  int64_t aux[3];
} Gop;
typedef struct {
  uint32_t rc, ndim;
  uint64_t size;
  uint64_t dims[8];
  double *data;
  Gop *gop;
} Tensor;
/* A lazy value (render-on-observation, v1.10; carried natively
   by GAP G7 for scalar lazy over global captures): the thunk is
   a generated C function, the state machine is the
   interpreter's (pending -> rendering -> rendered), and the
   rendered value is memoized under the object's own count.
   Rendering seals its receipt from __lazy_force (in the powers
   block below), never from here. */
typedef struct {
  uint32_t rc;
  int state;             /* 0 pending, 1 rendering, 2 rendered */
  Val value;             /* the memoized render (state 2) */
  Val (*thunk)(void);
  const char *src;       /* unparse of the deferred expression,
                            for the render receipt's detail */
} LazyObj;
/* A lazy sequence (tabulate(count, f), the render stone,
   v1.10): element i is f(i), rendered in prefix order on
   first observation and memoized in the cache — a plain list
   the object owns. The state machine is the interpreter's
   LazySeq (began / rendering / the prefix cache), and the
   render receipts seal from the render path in the lazy
   block below, never from here. */
typedef struct {
  uint32_t rc, len, cap, gmark, gtrial, gcyc;
  /* the GcHdr-compatible head every container carries (the
     len/cap slots are unused — the cache list keeps its own);
     the cycle collector reads its fields at these offsets */
  int64_t count;         /* the stated count (len is free) */
  Val fn;                /* the element function (owned) */
  Val cache;             /* a plain list: the rendered prefix
                            (owned) */
  int began;             /* the began-rendering receipt has
                            been sealed */
  int rendering;         /* a render is in flight (the LAZY
                            LOOP guard) */
} LazySeqObj;
/* A first-class function value (BETTER W1a): the interpreter's
   Function object. One immortal object per declared function
   (saturated count, like a string literal), so identity is
   pointer identity exactly as the interpreter's object identity
   is, and dispatch goes through the generated __callv table.
   User-function arguments are NOT forced on the way in, in the
   interpreter or here. */
typedef struct {
  uint32_t rc;
  int32_t idx;           /* row in the generated dispatch table */
  const char *name;      /* the (possibly module-renamed) name */
  int32_t arity;         /* declared parameter count (item 3a:
                            serve judges its handler pre-bind) */
} FnObj;
static Val __fn_value(int idx);   /* generated per program */
static Val __callv(Val f, int argc, Val *argv);  /* generated */
static Val mk_list(void) { List *l = __alloc(sizeof(List)); l->rc = 1; l->items = NULL; l->len = 0; l->cap = 0; l->gmark = 0; l->gtrial = 0; l->gcyc = 0; return mk_ptr(TG_LIST, l); }
static Val mk_rec(void) { Rec *r = __alloc(sizeof(Rec)); r->rc = 1; r->keys = NULL; r->vals = NULL; r->len = 0; r->cap = 0; r->gmark = 0; r->gtrial = 0; r->gcyc = 0; r->shape = NULL; return mk_ptr(TG_REC, r); }
static Val __rec_with_cap(uint32_t n) {
  /* A record literal knows its field count at birth: size the
     arrays exactly instead of growing into slack (Benchmark #4 —
     record churn was paying for 8 slots to hold 2). */
  Val v = mk_rec();
  Rec *r = (Rec *)__ptr(v);
  if (n) {
    r->keys = __alloc((size_t)n * sizeof(char *));
    r->vals = __alloc((size_t)n * sizeof(Val));
    r->cap = n;
  }
  return v;
}

/* Reference counting (Benchmark #4 addendum). The discipline is
   owned references: every value the generated code holds — a
   variable, a container slot, an expression result — owns one
   count; helpers consume the counts they are handed and return a
   fresh one. __own() takes an extra count on a borrowed value.
   A count that saturates at 2^32-1 pins the object forever
   (immortal, never freed): a leak in the pathological limit,
   never a dangling pointer. A cycle keeps its members' counts
   above zero forever, so cyclic garbage leaks by design — the
   alternative (freeing on suspicion) can kill live data, and
   that trade is never made. The release cascade runs on an
   explicit stack, so data depth cannot become C stack depth. */
#define RC_SATURATED 0xFFFFFFFFu
/* The count operations are small enough to inline at every site:
   most values in most programs are numbers (the tag test is the
   whole operation for them), and a heap value's count move is a
   single memory increment/decrement. Only the release cascade —
   the rare path where a count actually reaches zero — lives
   out of line. */
static int __rc_depth = 0;
#define GC_TRIGGER 512
static int __gc_nroots = 0;
static void __gc_consider(Val v);
static void __gc_collect(void);
static inline void __incref(Val v) {
  if (!__is_tagged(v)) return;
  switch (__tag(v)) {
    case T_STR: { uint32_t *h = __str_hdr(v);
      if (h[0] != RC_SATURATED) h[0]++; break; }
    case T_LIST: { List *l = (List *)__ptr(v);
      if (l->rc != RC_SATURATED) l->rc++; break; }
    case T_LAZYSEQ: { LazySeqObj *o = (LazySeqObj *)__ptr(v);
      if (o->rc != RC_SATURATED) o->rc++; break; }
    case T_REC: { Rec *r = (Rec *)__ptr(v);
      if (r->rc != RC_SATURATED) r->rc++; break; }
    case T_TENSOR: { Tensor *t = (Tensor *)__ptr(v);
      if (t->rc != RC_SATURATED) t->rc++; break; }
    case T_LAZY: { LazyObj *o = (LazyObj *)__ptr(v);
      if (o->rc != RC_SATURATED) o->rc++; break; }
    case T_FUNC: { FnObj *o = (FnObj *)__ptr(v);
      if (o->rc != RC_SATURATED) o->rc++; break; }
    default: break;
  }
}
static inline Val __own(Val v) { __incref(v); return v; }
/* Decrement v's count; return 1 iff it reached zero and v must
   be released. Saturated counts never move. */
static inline int __rc_dec(Val v) {
  switch (__tag(v)) {
    case T_STR: { uint32_t *h = __str_hdr(v);
      return h[0] != RC_SATURATED && --h[0] == 0; }
    case T_LIST: { List *l = (List *)__ptr(v);
      if (l->rc == RC_SATURATED) return 0;
      if (--l->rc == 0) return 1;
      __gc_consider(v);
      return 0; }
    case T_LAZYSEQ: { LazySeqObj *o = (LazySeqObj *)__ptr(v);
      if (o->rc == RC_SATURATED) return 0;
      if (--o->rc == 0) return 1;
      __gc_consider(v);
      return 0; }
    case T_REC: { Rec *r = (Rec *)__ptr(v);
      if (r->rc == RC_SATURATED) return 0;
      if (--r->rc == 0) return 1;
      __gc_consider(v);
      return 0; }
    case T_TENSOR: { Tensor *t = (Tensor *)__ptr(v);
      if (t->rc == RC_SATURATED) return 0;
      return --t->rc == 0; }
    case T_LAZY: { LazyObj *o = (LazyObj *)__ptr(v);
      if (o->rc == RC_SATURATED) return 0;
      return --o->rc == 0; }
    case T_FUNC: { FnObj *o = (FnObj *)__ptr(v);
      if (o->rc == RC_SATURATED) return 0;
      return --o->rc == 0; }
    default: return 0;
  }
}
static void __decref_zero(Val v);
static inline void __decref(Val v) {
  if (__is_tagged(v) && __rc_dec(v)) __decref_zero(v);
}
static Val *__rc_stack = NULL;
static size_t __rc_n = 0, __rc_cap = 0;
static void __rc_push(Val v) {
  if (__rc_n == __rc_cap) {
    size_t nc = __rc_cap ? __rc_cap * 2 : 256;
    Val *np = (Val *)realloc(__rc_stack, nc * sizeof(Val));
    if (!np) return;  /* cannot grow the cascade stack: the child
                         keeps its count and leaks — sound, bounded
                         by the failure, never corruption */
    __rc_stack = np; __rc_cap = nc;
  }
  __rc_stack[__rc_n++] = v;
}
/* Release a value whose count has just reached zero, and
   cascade: children whose counts reach zero in turn are released
   the same way, on the explicit stack, so data depth cannot
   become C stack depth. A child still holding counts from
   elsewhere (or from a cycle) is simply left standing. */
static void __decref_zero_go(Val v) {
  for (;;) {
    switch (__tag(v)) {
      case T_STR: { uint32_t *h = __str_hdr(v);
        __free_block(h, 8 + (size_t)h[1] + 1);
        break; }
      case T_LIST: { List *l = (List *)__ptr(v);
        for (uint32_t i = 0; i < l->len; i++)
          __rc_push(l->items[i]);
        __free_block(l->items, (size_t)l->cap * sizeof(Val));
        __free_block(l, sizeof(List));
        break; }
      case T_LAZYSEQ: { LazySeqObj *o = (LazySeqObj *)__ptr(v);
        __rc_push(o->fn);
        __rc_push(o->cache);
        __free_block(o, sizeof(LazySeqObj));
        break; }
      case T_REC: { Rec *r = (Rec *)__ptr(v);
        for (uint32_t i = 0; i < r->len; i++)
          __rc_push(r->vals[i]);
        __free_block(r->keys, (size_t)r->cap * sizeof(char *));
        __free_block(r->vals, (size_t)r->cap * sizeof(Val));
        __free_block(r, sizeof(Rec));
        break; }
      case T_LAZY: { LazyObj *o = (LazyObj *)__ptr(v);
        if (o->state == 2)
          __rc_push(o->value);
        __free_block(o, sizeof(LazyObj));
        break; }
      case T_FUNC: { FnObj *o = (FnObj *)__ptr(v);
        __free_block(o, sizeof(FnObj));
        break; }
      case T_TENSOR: { Tensor *t = (Tensor *)__ptr(v);
        if (t->gop) {
          /* the graph node holds a count on each tagged input;
             release them through the cascade like any child */
          for (int gi = 0; gi < 2; gi++)
            if (__is_tagged(t->gop->in[gi]))
              __rc_push(t->gop->in[gi]);
          __free_block(t->gop, sizeof(Gop));
        }
        __free_block(t->data, (size_t)t->size * sizeof(double));
        __free_block(t, sizeof(Tensor));
        break; }
      default: break;
    }
    for (;;) {
      if (!__rc_n) return;
      v = __rc_stack[--__rc_n];
      if (__rc_dec(v)) break;
    }
  }
}
/* The cascade runs under a depth counter so the cycle
   collector only ever fires between cascades, never inside one:
   at depth zero the release stack is empty and every object a
   helper is touching is held by an argument count, which a trial
   reads as a live reference — collection can only reclaim what
   no count anywhere can reach. */
static void __decref_zero(Val v) {
  __rc_depth++;
  __decref_zero_go(v);
  __rc_depth--;
  if (__rc_depth == 0 && __gc_nroots >= GC_TRIGGER)
    __gc_collect();
}

/* Shape validation lives in code the compiler generates per
   program (one validator per declared shape); the runtime reaches
   it through this hook, installed by __eri_init_shapes() when the
   program declares shapes. NULL in a shapeless program. */
static const char *(*__validate_hook)(const char *shape, Val v) = NULL;
static List *__as_list(Val v) { return (List *)__ptr(v); }
static Rec *__as_rec(Val v) { return (Rec *)__ptr(v); }
/* A WebSocket channel (SPEC §9, item 3a) rides in a record
   whose shape pointer is this sentinel — a name no Eri shape
   can declare (it begins with a control byte). The channel's
   live state (socket, peer URL, closed flag) is held in the
   channel table in the serve/channel section below; the
   record itself carries no fields. */
static const char __chan_magic_name[] = "\x01" "channel";
#define CHAN_SHAPE ((const char *)__chan_magic_name)
static int __is_chan(Val v) {
  return __tag(v) == T_REC && __as_rec(v)->shape == CHAN_SHAPE;
}
static char *__chan_fmt(Val v);   /* serve/channel section */
static Tensor *__as_tensor(Val v) { return (Tensor *)__ptr(v); }
/* The tensor runtime lives after the receipts block (its digest
   needs the SHA-256 port); the value helpers below reach it
   through these declarations. */
static char *__tensor_fmt(Val v);
static char *__tensor_shape_str(Val v);
static Val __tensor_binop_go(char op, Val a, Val b, int consume);
static Val __tensor_neg_go(Val a, int consume);
static int __tensor_eq(Val a, Val b);
static Val __tensor_index_go(Val obj, Val idx, int consume);
static void __tensor_setindex_go(Val obj, Val idx, Val v, int consume);
static void __for_check(Val v);
/* Lazy forcing (GAP G7), defined in the powers block below:
   __force_keep renders a lazy operand in place and returns the
   rendered value borrowed (the lazy object, kept alive by the
   caller's own count, holds the memoized count); __force_o is
   the consuming form — it takes the caller's count on the lazy
   and returns a count on the rendered value. Both pass every
   non-lazy value straight through. */
static Val __lazy_force(Val v);
static __attribute__((always_inline)) inline Val __force_keep(Val v) {
  /* inlined at every helper head (SPEED bench7): the tag test is
     the whole operation for every non-lazy value, which is every
     value in a program that never builds one */
  if (__tag(v) != T_LAZY) return v;
  return __lazy_force(v);
}
static Val __force_o(Val v);
static char *__type_name_c(Val v);
static int __is_list(Val v) { return __tag(v) == T_LIST; }
/* Lazy sequences (tabulate), implemented with the lazy block
   below: __seq_materialize renders every remaining element
   and returns the cache list (borrowed — the sequence owns
   it); __seq_elem_b renders the prefix through index i and
   returns the element borrowed. */
static LazySeqObj *__seq_obj(Val v) {
  return (LazySeqObj *)__ptr(v);
}
static Val __seq_materialize(Val v);
static Val __seq_elem_b(Val v, int64_t i);
static size_t __list_len(Val v) {
  /* a sequence's length is its stated count — free, and
     never a render (the interpreter's LazySeq.__len__) */
  if (__is_seq(v)) return (size_t)__seq_obj(v)->count;
  return __as_list(v)->len;
}
static Val *__list_items(Val v) { return __as_list(v)->items; }


/* ============ cycle collection (memory-gap 2) =============
   Bacon-style trial deletion. Refcounting alone cannot see a
   cycle die, so a container whose count drops but stays nonzero
   becomes a candidate root: it is pinned (one extra count, so
   the ordinary cascade can never free it while it awaits trial)
   and buffered. When the buffer fills — or a cascade drains
   with it half full — each root is tried in turn:

     1. traverse the subgraph, giving every visited node a
        trial count: its real count, minus the root pin, minus
        one for every edge arriving from inside the subgraph;
     2. a node with trial count left over has a reference from
        outside the subgraph — it, and everything reachable
        from it, is live;
     3. the rest are unreachable by construction. Their edges
        to the living are released with real decrefs, then
        their storage is freed directly, without cascading —
        two passes, so no pass ever reads a freed header.

   Soundness rests on the same discipline as the refcounts:
   every slot, argument and temporary owns a count, and a trial
   subtracts only edges it can see plus the pin it placed, so
   anything the program can still reach keeps a positive trial
   count. Trials touch only the scratch words until the verdict
   is in; an aborted trial (scratch stack could not grow, or a
   subgraph past the visit cap) leaves the counts exactly as
   they were and the candidate stays buffered for a later round.
   Collection never runs inside a cascade (see __rc_depth) and
   never while another collection runs; candidates arising
   mid-collection are simply reconsidered at their next decref.
   Saturated objects are never decremented, hence never roots,
   and a trial reads them as maximally referenced: live. */
#define GC_MAX_ROOTS 1024
#define GC_MAX_VISIT 65536
#define GC_LIVE 0x80000000u
static Val __gc_roots[GC_MAX_ROOTS];
static unsigned char __gc_root_state[GC_MAX_ROOTS];
static int __gc_active = 0;
static uint32_t __gc_gen = 0;
static Val *__gc_stack = NULL;
static size_t __gc_sn = 0, __gc_scap = 0;
static Val *__gc_visited = NULL;
static size_t __gc_vn = 0, __gc_vcap = 0;

static GcHdr *__gc_hdr(Val v) { return (GcHdr *)__ptr(v); }
static int __gc_is_container(Val v) {
  int t = __tag(v);
  return t == T_LIST || t == T_REC || t == T_LAZYSEQ;
}
static int __gc_spush(Val v) {
  if (__gc_sn == __gc_scap) {
    size_t nc = __gc_scap ? __gc_scap * 2 : 1024;
    Val *np = (Val *)realloc(__gc_stack, nc * sizeof(Val));
    if (!np) return 0;
    __gc_stack = np;
    __gc_scap = nc;
  }
  __gc_stack[__gc_sn++] = v;
  return 1;
}
static int __gc_vpush(Val v) {
  if (__gc_vn == __gc_vcap) {
    size_t nc = __gc_vcap ? __gc_vcap * 2 : 1024;
    Val *np = (Val *)realloc(__gc_visited, nc * sizeof(Val));
    if (!np) return 0;
    __gc_visited = np;
    __gc_vcap = nc;
  }
  __gc_visited[__gc_vn++] = v;
  return 1;
}
static uint32_t __gc_children(Val v, Val **out) {
  if (__tag(v) == T_LIST) {
    List *l = __as_list(v);
    *out = l->items;
    return l->len;
  }
  if (__tag(v) == T_LAZYSEQ) {
    /* a sequence's edges are its element function and its
       cache (the cache's own items are the cache's edges);
       the result is consumed before the next call, so one
       scratch pair serves every sequence */
    static Val seq_ch[2];
    LazySeqObj *o = (LazySeqObj *)__ptr(v);
    seq_ch[0] = o->fn;
    seq_ch[1] = o->cache;
    *out = seq_ch;
    return 2;
  }
  Rec *r = __as_rec(v);
  *out = r->vals;
  return r->len;
}

static void __gc_trial(Val root) {
  __gc_gen++;
  if (__gc_gen == 0) __gc_gen = 1;  /* generation 0: never visited */
  uint32_t gen = __gc_gen;
  __gc_sn = 0;
  __gc_vn = 0;
  GcHdr *rh = __gc_hdr(root);
  rh->gmark = gen;
  rh->gtrial = rh->rc - (rh->gcyc & 1u);
  if (!__gc_vpush(root) || !__gc_spush(root)) return;
  /* phase 1: trial deletion */
  while (__gc_sn) {
    Val v = __gc_stack[--__gc_sn];
    Val *ch;
    uint32_t n = __gc_children(v, &ch);
    for (uint32_t i = 0; i < n; i++) {
      Val c = ch[i];
      if (!__gc_is_container(c)) continue;
      GcHdr *h = __gc_hdr(c);
      if (h->gmark != gen) {
        h->gmark = gen;
        h->gtrial = h->rc - (h->gcyc & 1u);
        if (__gc_vn >= GC_MAX_VISIT) return;
        if (!__gc_vpush(c) || !__gc_spush(c)) return;
      }
      h->gtrial--;
    }
  }
  /* phase 2: whatever a positive trial count can reach is live */
  __gc_sn = 0;
  for (size_t i = 0; i < __gc_vn; i++) {
    GcHdr *h = __gc_hdr(__gc_visited[i]);
    if ((h->gtrial & ~GC_LIVE) > 0 && !(h->gtrial & GC_LIVE)) {
      h->gtrial |= GC_LIVE;
      if (!__gc_spush(__gc_visited[i])) return;
    }
  }
  while (__gc_sn) {
    Val v = __gc_stack[--__gc_sn];
    Val *ch;
    uint32_t n = __gc_children(v, &ch);
    for (uint32_t i = 0; i < n; i++) {
      Val c = ch[i];
      if (!__gc_is_container(c)) continue;
      GcHdr *h = __gc_hdr(c);
      if (h->gmark == gen && !(h->gtrial & GC_LIVE)) {
        h->gtrial |= GC_LIVE;
        if (!__gc_spush(c)) return;
      }
    }
  }
  /* roots this trial proved live need no trial of their own:
     no program code runs during a collection, so the verdict
     cannot change between trials — mark them subsumed and let
     the collection skip straight to their unpinning */
  for (size_t i = 0; i < __gc_vn; i++) {
    GcHdr *h = __gc_hdr(__gc_visited[i]);
    if ((h->gtrial & GC_LIVE) && (h->gcyc & 1u)) {
      for (int k = 0; k < __gc_nroots; k++)
        if (__gc_roots[k] == __gc_visited[i] && !__gc_root_state[k])
          __gc_root_state[k] = 2;
    }
  }
  /* phase 3, pass 1: release garbage edges to the living */
  for (size_t i = 0; i < __gc_vn; i++) {
    Val v = __gc_visited[i];
    if (__gc_hdr(v)->gtrial & GC_LIVE) continue;
    Val *ch;
    uint32_t n = __gc_children(v, &ch);
    for (uint32_t j = 0; j < n; j++) {
      Val c = ch[j];
      if (__gc_is_container(c)) {
        GcHdr *h = __gc_hdr(c);
        if (h->gmark == gen && !(h->gtrial & GC_LIVE))
          continue;  /* garbage too: dies in pass 2, edge and all */
      }
      __decref(c);
    }
  }
  /* phase 3, pass 2: free the garbage storage outright */
  for (size_t i = 0; i < __gc_vn; i++) {
    Val v = __gc_visited[i];
    GcHdr *h = __gc_hdr(v);
    if (h->gtrial & GC_LIVE) continue;
    h->gcyc |= 2u;  /* tombstone: __gc_consider may be holding
      this very node as its next candidate (see there) */
    if (h->gcyc & 1u) {
      /* a buffered root dies here: mark it reclaimed so the
         unpin pass never touches freed memory */
      for (int k = 0; k < __gc_nroots; k++)
        if (__gc_roots[k] == v) __gc_root_state[k] = 1;
    }
    if (__tag(v) == T_LIST) {
      List *l = __as_list(v);
      __free_block(l->items, (size_t)l->cap * sizeof(Val));
      __free_block(l, sizeof(List));
    } else if (__tag(v) == T_LAZYSEQ) {
      /* the cache is a visited node of its own and is freed
         by its own branch; the function is immortal */
      __free_block(__ptr(v), sizeof(LazySeqObj));
    } else {
      Rec *r = __as_rec(v);
      __free_block(r->keys, (size_t)r->cap * sizeof(char *));
      __free_block(r->vals, (size_t)r->cap * sizeof(Val));
      __free_block(r, sizeof(Rec));
    }
  }
}

static void __gc_collect(void) {
  if (__gc_active || __gc_nroots == 0) return;
  __gc_active = 1;
  memset(__gc_root_state, 0, sizeof(__gc_root_state));
  for (int i = 0; i < __gc_nroots; i++)
    if (!__gc_root_state[i]) __gc_trial(__gc_roots[i]);
  for (int i = 0; i < __gc_nroots; i++) {
    if (__gc_root_state[i] == 1) continue;  /* reclaimed: the
      pin died with the node */
    Val r = __gc_roots[i];
    __gc_hdr(r)->gcyc &= ~(uint32_t)1u;
    __decref(r);  /* release the pin */
  }
  __gc_nroots = 0;
  __gc_active = 0;
}

static void __gc_consider(Val v) {
  if (__gc_active) return;
  GcHdr *h = __gc_hdr(v);
  if (h->gcyc & 1u) return;  /* already a buffered root */
  if (__gc_nroots >= GC_MAX_ROOTS) {
    if (__rc_depth == 0) __gc_collect();
    if (__gc_nroots >= GC_MAX_ROOTS) return;  /* still full: the
      candidacy is dropped; the next decref reconsiders it */
    if (h->gcyc & 2u) return;  /* the collection just reclaimed
      the candidate itself — it was a cycle whose last outside
      edge was the decref that brought us here. Nothing to
      buffer: the node is gone, tombstoned in pass 2, and no
      allocation can have reused its block yet (collections
      never allocate), so the tombstone read is sound. */
  }
  h->gcyc |= 1u;
  __gc_roots[__gc_nroots++] = v;
  __incref(v);  /* the pin */
}

/* Receipts flush (defined by the receipts block below): a failed
   run's testimony is sealed too, exactly as the interpreter does —
   die() flushes the chain before it reports. */
static void __receipts_flush(void);
static void __seal_output(void);
static void __note_output(const char *line);
/* Fault catching (GAP G7): an `atomic` block — and a lazy render,
   whose state must reset when its computation faults — installs
   a catch frame. die() with a frame standing copies the fault
   into __fault_msg and longjmps to the innermost frame instead
   of flushing and exiting; the frame's owner judges the fault
   (atomic rolls back and re-raises; a render un-renders) and
   re-dies with the frame popped. With no frame standing, die()
   is exactly what it always was: flush the chain, report, exit 1. */
#define CATCH_MAX 64
static jmp_buf __catch[CATCH_MAX];
static int __catch_n = 0;
static char __fault_msg[8192];
/* the RAW words of a host-shaped fault (division family):
   the interpreter's run boundary wraps host faults into the
   language's words, but a serve handler answers with the
   fault as raised — see __serve_one. Set only by the
   arithmetic dies; read and cleared only there. */
static const char *__fault_raw = NULL;
static void __fault_raise(const char *msg) {
  if (__catch_n > 0) {
    char tmp[8192];
    snprintf(tmp, sizeof tmp, "%s", msg);
    memcpy(__fault_msg, tmp, strlen(tmp) + 1);
    longjmp(__catch[__catch_n - 1], 1);
  }
  __seal_output();
  __receipts_flush();
  fprintf(stderr, "ola: %s\n", msg);
  exit(1);
}
static void die(const char *msg) { __fault_raise(msg); }
static void die2(const char *what, const char *a, const char *b) {
  char buf[8192];
  snprintf(buf, sizeof buf, "%s %s %s", what, a, b);
  __fault_raise(buf);
}

static char *__fmt_num(double d) {
  /* THE canonical number formatter (SPEC SS11; Eri improvements
     item 3, native corpus): the interpreter's rule, same as
     eric's __fmtNum. Integral values print as the exact integer
     in full digits at any magnitude (printf %.0f renders a
     double's exact integer value, as Python's str(int(v)) and
     JS BigInt(v) do) — never "1e+21". Other values take the
     shortest round-trip digits (found via %.*e, the same digit
     string Python repr selects) dressed fixed for
     1e-4 <= |d| < 1e16 and scientific outside that range, the
     exponent signed and padded to two digits. The old %.*g
     loop switched at its own thresholds and printed 1e+20 /
     1e+21 for the corpus's integral floats above 9e18. */
  char buf[512];
  if (isnan(d)) return __dup("nan");
  if (isinf(d)) return __dup(d > 0 ? "inf" : "-inf");
  if (d == 0) return __dup("0");
  if (d == floor(d)) {
    snprintf(buf, sizeof buf, "%.0f", d);
    return __dup(buf);
  }
  char ebuf[64]; char digits[24]; int nd = 0, exp10 = 0;
  for (int p = 1; p <= 17; p++) {
    snprintf(ebuf, sizeof ebuf, "%.*e", p - 1, d);
    if (strtod(ebuf, NULL) == d) break;
  }
  {
    const char *s = ebuf; char *ep;
    if (*s == '-' || *s == '+') s++;
    for (; *s && *s != 'e' && *s != 'E'; s++)
      if (*s != '.') digits[nd++] = *s;
    digits[nd] = 0;
    exp10 = (int)strtol(strchr(ebuf, 'e') + 1, &ep, 10);
  }
  {
    /* plain buffer work: SB/sb_put are defined just below */
    char out[512]; int n = 0;
    if (d < 0) out[n++] = '-';
    if (exp10 < -4 || exp10 >= 16) {
      out[n++] = digits[0];
      if (nd > 1) {
        out[n++] = '.';
        memcpy(out + n, digits + 1, nd - 1); n += nd - 1;
      }
      n += snprintf(out + n, sizeof out - n, "e%c%02d",
                    exp10 < 0 ? '-' : '+',
                    exp10 < 0 ? -exp10 : exp10);
    } else if (exp10 >= 0) {
      int i;
      for (i = 0; i <= exp10; i++)
        out[n++] = i < nd ? digits[i] : '0';
      if (nd > exp10 + 1) {
        out[n++] = '.';
        memcpy(out + n, digits + exp10 + 1, nd - exp10 - 1);
        n += nd - exp10 - 1;
      }
    } else {
      int i;
      out[n++] = '0'; out[n++] = '.';
      for (i = 0; i < -exp10 - 1; i++) out[n++] = '0';
      memcpy(out + n, digits, nd); n += nd;
    }
    out[n] = 0;
    return __dup(out);
  }
}

static char *__fmt(Val v); /* fwd */

typedef struct { char *buf; size_t len, cap; } SB;
static void sb_put(SB *sb, const char *s) {
  size_t n = strlen(s);
  if (sb->len + n + 1 > sb->cap) {
    size_t nc = sb->cap ? sb->cap : 64;
    while (sb->len + n + 1 > nc) nc *= 2;
    sb->buf = __arena_grow(sb->buf, sb->cap, nc);
    sb->cap = nc;
  }
  memcpy(sb->buf + sb->len, s, n + 1); sb->len += n;
}
static void sb_putn(SB *sb, const char *s, size_t n) {
  if (sb->len + n + 1 > sb->cap) {
    size_t nc = sb->cap ? sb->cap : 64;
    while (sb->len + n + 1 > nc) nc *= 2;
    sb->buf = __arena_grow(sb->buf, sb->cap, nc);
    sb->cap = nc;
  }
  memcpy(sb->buf + sb->len, s, n); sb->len += n; sb->buf[sb->len] = 0;
}
static char *__fmt(Val v) {
  v = __force_keep(v);  /* printing is an observation */
  if (__is_seq(v)) v = __seq_materialize(v);  /* a sequence
    prints as what it renders: the whole prefix, whole price */
  switch (__tag(v)) {
    case T_NOTHING: return __dup("nothing");
    case T_BOOL: return __dup((v >> 3) & 1 ? "true" : "false");
    case T_NUM: return __fmt_num(__num(v));
    case T_STR: return __dupn(__str(v), __slen(v));
    case T_LIST: {
      SB sb = {0};
      sb_put(&sb, "[");
      List *l = __as_list(v);
      for (size_t i = 0; i < l->len; i++) { if (i) sb_put(&sb, ", "); sb_put(&sb, __fmt(l->items[i])); }
      sb_put(&sb, "]");
      return sb.buf ? sb.buf : __dup("");
    }
    case T_REC: {
      if (__is_chan(v)) return __chan_fmt(v);
      SB sb = {0};
      sb_put(&sb, "{");
      Rec *r = __as_rec(v);
      for (size_t i = 0; i < r->len; i++) { if (i) sb_put(&sb, ", "); sb_put(&sb, r->keys[i]); sb_put(&sb, ": "); sb_put(&sb, __fmt(r->vals[i])); }
      sb_put(&sb, "}");
      return sb.buf ? sb.buf : __dup("");
    }
    case T_FUNC: {
      /* the interpreter's str() of a Function is its host
         object repr (address-shaped, unmatchable by design);
         the native word names the function instead */
      FnObj *o = (FnObj *)__ptr(v);
      SB sb = {0};
      sb_put(&sb, "<function ");
      sb_put(&sb, o->name);
      sb_put(&sb, ">");
      return sb.buf ? sb.buf : __dup("");
    }
    case T_TENSOR: return __tensor_fmt(v);
  }
  return __dup("?");
}

static __attribute__((always_inline)) inline int __truthy(Val v) {
  v = __force_keep(v);  /* testing truth is an observation */
  switch (__tag(v)) {
    case T_NOTHING: return 0;
    case T_BOOL: return (int)((v >> 3) & 1);
    case T_NUM: return __num(v) != 0;
    case T_STR: return __slen(v) != 0;
    case T_LIST: return __as_list(v)->len != 0;
    case T_LAZYSEQ: return __seq_obj(v)->count != 0;
    case T_REC: return __as_rec(v)->len != 0;
    case T_TENSOR: return __as_tensor(v)->size != 0;
    case T_FUNC: return 1;
  }
  return 0;
}
/* Consuming truthiness for the generated code's conditions and
   vow checks, whose operand is an owned count. */
static int __truthyc(Val v) {
  int r = __truthy(v); __decref(v); return r;
}

static __attribute__((always_inline)) inline int __isnum(Val v) { int t = __tag(v); return t == T_NUM || t == T_BOOL; }
static __attribute__((always_inline)) inline double __asnum(Val v) { return __tag(v) == T_BOOL ? (double)((v >> 3) & 1) : __num(v); }

static __attribute__((always_inline)) inline void __list_store(List *l, Val v) {
  if (l->len == l->cap) {
    /* Start small (most lists are short) and double; __grow_arr
       extends in place when the array is the arena's latest
       allocation, which the common build-in-a-loop pattern is. */
    uint32_t nc = l->cap ? l->cap * 2 : 4;
    l->items = __grow_arr(l->items, (size_t)l->cap * sizeof(Val), (size_t)nc * sizeof(Val));
    l->cap = nc;
  }
  l->items[l->len++] = v;
}
/* The generated code's push: consumes the caller's count on the
   list and hands it back as the result, and takes ownership of
   the pushed value. Internal builders use the two below: _o
   stores a value the builder already owns (fresh products), _b
   stores a borrowed value (elements of a list being copied). */
static Val __list_push(Val lv, Val v) {
  if (__is_seq(lv)) {
    /* push is full observation of the container (the
       interpreter's LazySeq.append): every element renders,
       the new one stands after them, and the sequence grows
       past its stated count by the one element added */
    LazySeqObj *o = __seq_obj(lv);
    __seq_materialize(lv);
    __list_store(__as_list(o->cache), v);
    o->count++;
    return lv;
  }
  if (__tag(lv) == T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, "push cannot grow a tensor ");
    sb_put(&sb, __tensor_shape_str(lv));
    sb_put(&sb, " — a tensor's shape is part of its value; "
                "reshape it or build a new one");
    die(sb.buf);
  }
  if (__tag(lv) != T_LIST) die2("push onto non-list", __fmt(lv), "");
  __list_store(__as_list(lv), v);
  return lv;
}
static void __push_o(Val lv, Val v) { __list_store(__as_list(lv), v); }
static void __push_b(Val lv, Val v) { __incref(v); __list_store(__as_list(lv), v); }

/* Call-depth bound (credibility program item 1): the same
   160-deep Eri call limit every engine enforces, in the same
   words — the C stack is never the language's limit. */
static int __call_depth = 0;
static void __enter_call(void) {
  if (++__call_depth > 160)
    die("STACK BROKEN: the program exceeded Eri's call depth "
        "limit of 160 — a function calling itself without end, "
        "or calls nested beyond the language's bound. Every "
        "Eri engine faults it by name at the same depth");
}
static void __exit_call(void) { __call_depth--; }

/* The binop swap for a lazy sequence, in __force_o's shape:
   comparison and arithmetic are observations, and a sequence
   renders WHOLE for them (the interpreter's eval materializes
   the operand before the operation runs). Returns the cache
   list; in the consuming form the caller's count moves from
   the sequence to the cache, so the helper's own releases
   still balance. Non-sequences pass through untouched. */
static Val __seq_swap_go(Val v, int consume) {
  if (!__is_seq(v)) return v;
  Val c = __seq_materialize(v);
  if (consume) { __own(c); __decref(v); }
  return c;
}

static Val __add_go(Val a, Val b, int consume) {
  a = __force_keep(a); b = __force_keep(b);  /* arithmetic observes */
  a = __seq_swap_go(a, consume); b = __seq_swap_go(b, consume);
  if (__tag(a) == T_STR || __tag(b) == T_STR) {
    char *fa = __fmt(a), *fb = __fmt(b);
    const char *pa = fa, *pb = fb;
    size_t na = strlen(fa), nb = strlen(fb);
    if (__tag(a) == T_STR) { pa = __str(a); na = __slen(a); }
    if (__tag(b) == T_STR) { pb = __str(b); nb = __slen(b); }
    char *out = __str_buf(na + nb);
    memcpy(out, pa, na); memcpy(out + na, pb, nb); out[na + nb] = 0;
    Val r = mk_ptr(TG_STR, out);
    if (consume) { __decref(a); __decref(b); }
    return r;
  }
  if (__tag(a) == T_TENSOR || __tag(b) == T_TENSOR)
    return __tensor_binop_go('+', a, b, consume);
  if (__tag(a) == T_LIST && __tag(b) == T_LIST) {
    Val r = mk_list();
    List *la = __as_list(a), *lb = __as_list(b);
    for (size_t i = 0; i < la->len; i++) __push_b(r, la->items[i]);
    for (size_t i = 0; i < lb->len; i++) __push_b(r, lb->items[i]);
    if (consume) { __decref(a); __decref(b); }
    return r;
  }
  if (__isnum(a) && __isnum(b)) {
    double s = __asnum(a) + __asnum(b);
    if (consume) { __decref(a); __decref(b); }
    return mk_num(s);
  }
  die2("cannot add", __fmt(a), __fmt(b));
  return mk_nothing();
}
static Val __add(Val a, Val b) { return __add_go(a, b, 1); }
static Val __add_b(Val a, Val b) { return __add_go(a, b, 0); }

static Val __arith_go(char op, Val a, Val b, int consume) {
  a = __force_keep(a); b = __force_keep(b);
  a = __seq_swap_go(a, consume); b = __seq_swap_go(b, consume);
  if (__tag(a) == T_TENSOR || __tag(b) == T_TENSOR)
    return __tensor_binop_go(op, a, b, consume);
  if (!__isnum(a) || !__isnum(b)) {
    char m[32]; snprintf(m, sizeof m, "cannot apply '%c' to", op); die2(m, __fmt(a), __fmt(b));
  }
  double x = __asnum(a), y = __asnum(b);
  if (consume) { __decref(a); __decref(b); }
  switch (op) {
    case '-': return mk_num(x - y);
    case '*': return mk_num(x * y);
    case '/':
      if (y == 0) {
        /* the interpreter wraps this host fault at its run
           boundary (ARITHMETIC FAULT...) but a serve handler
           answers with the fault's raw words — __fault_raw
           carries them to the one place that needs them
           (__serve_one); every other catch sees the wrapped
           form in __fault_msg, exactly as eri3 wraps */
        __fault_raw = (x == floor(x))
            ? "division by zero" : "float division by zero";
        die("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
      }
      return mk_num(x / y);
  }
  return mk_nothing();
}
static Val __arith(char op, Val a, Val b) { return __arith_go(op, a, b, 1); }
static Val __arith_b(char op, Val a, Val b) { return __arith_go(op, a, b, 0); }

static Val __mod_go(Val a, Val b, int consume) {
  a = __force_keep(a); b = __force_keep(b);
  a = __seq_swap_go(a, consume); b = __seq_swap_go(b, consume);
  if (__tag(a) == T_TENSOR || __tag(b) == T_TENSOR)
    die("'%' is not a whole-tensor operation — tensors support "
        "+ - * / element-wise, dot and matmul");
  if (!__isnum(a) || !__isnum(b)) die2("cannot apply '%' to", __fmt(a), __fmt(b));
  double x = __asnum(a), y = __asnum(b);
  if (consume) { __decref(a); __decref(b); }
  if (y == 0) {
    __fault_raw = (x == floor(x) && y == floor(y))
        ? "integer modulo by zero" : "float modulo";
    die("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
  }
  double r = fmod(x, y);
  if (r != 0 && ((r < 0) != (y < 0))) r += y; /* Python semantics */
  return mk_num(r);
}
static Val __mod(Val a, Val b) { return __mod_go(a, b, 1); }
static Val __mod_b(Val a, Val b) { return __mod_go(a, b, 0); }

/* Raw-double division and modulo for the compiler's numeric
   fast path (SPEED bench7): the operands are provably numbers
   (or bools) at compile time, so the tag dispatch of __arith_go
   / __mod_go is pre-decided — but the fault behaviour is copied
   word for word, __fault_raw included, so a zero divisor dies
   in exactly the generic path's words. */
static __attribute__((always_inline)) inline double __divn(double x, double y) {
  if (y == 0) {
    __fault_raw = (x == floor(x))
        ? "division by zero" : "float division by zero";
    die("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
  }
  return x / y;
}
static __attribute__((always_inline)) inline double __modn(double x, double y) {
  if (y == 0) {
    __fault_raw = (x == floor(x) && y == floor(y))
        ? "integer modulo by zero" : "float modulo";
    die("ARITHMETIC FAULT: division by zero — nothing can be divided into zero parts");
  }
  double r = fmod(x, y);
  if (r != 0 && ((r < 0) != (y < 0))) r += y; /* Python semantics */
  return r;
}

static Val __neg_go(Val a, int consume) {
  a = __force_keep(a);
  a = __seq_swap_go(a, consume);
  if (__tag(a) == T_TENSOR) return __tensor_neg_go(a, consume);
  if (__tag(a) == T_NUM) { double d = __num(a); if (consume) __decref(a); return mk_num(-d); }
  if (__tag(a) == T_BOOL) { int bit = (int)((a >> 3) & 1); if (consume) __decref(a); return mk_num(bit ? -1 : 0); }
  die2("cannot negate", __fmt(a), "");
  return mk_nothing();
}
static Val __neg(Val a) { return __neg_go(a, 1); }
static Val __neg_b(Val a) { return __neg_go(a, 0); }

static int __eq(Val a, Val b) {
  a = __force_keep(a); b = __force_keep(b);  /* comparing observes */
  if (__tag(a) == T_TENSOR || __tag(b) == T_TENSOR)
    return __tensor_eq(a, b);
  if (__is_seq(a) || __is_seq(b)) {
    /* the interpreter's LazySeq.__eq__: the OTHER sequence
       renders first, then this one — and a sequence compared
       with anything that is not a list (or a sequence) is
       simply unequal, rendering nothing. (A top-level ==
       expression reaches here through __eq_binop below,
       which has already rendered both sides left-then-right,
       as the interpreter's binop evaluation does; this head
       governs the nested calls — elements, fields, contains.) */
    if (__is_seq(a) && __is_seq(b)) {
      __seq_materialize(b); __seq_materialize(a);
    } else if (__is_seq(a) && __tag(b) == T_LIST) {
      __seq_materialize(a);
    } else if (__is_seq(b) && __tag(a) == T_LIST) {
      __seq_materialize(b);
    } else {
      return 0;
    }
    List *la = __as_list(__is_seq(a) ? __seq_obj(a)->cache : a);
    List *lb = __as_list(__is_seq(b) ? __seq_obj(b)->cache : b);
    if (la->len != lb->len) return 0;
    for (size_t i = 0; i < la->len; i++)
      if (!__eq(la->items[i], lb->items[i])) return 0;
    return 1;
  }
  if (__isnum(a) && __isnum(b)) return __asnum(a) == __asnum(b);
  int ta = __tag(a), tb = __tag(b);
  if (ta != tb) return 0;
  switch (ta) {
    case T_NOTHING: return 1;
    case T_STR: {
      size_t na = __slen(a), nb = __slen(b);
      return na == nb && (na == 0 || memcmp(__str(a), __str(b), na) == 0);
    }
    case T_LIST: {
      List *la = __as_list(a), *lb = __as_list(b);
      if (la->len != lb->len) return 0;
      for (size_t i = 0; i < la->len; i++) if (!__eq(la->items[i], lb->items[i])) return 0;
      return 1;
    }
    case T_REC: {
      /* a channel is a live handle: it equals only itself
         (the interpreter's identity rule for channels) */
      if (__is_chan(a) || __is_chan(b)) return a == b;
      Rec *ra = __as_rec(a), *rb = __as_rec(b);
      if (ra->len != rb->len) return 0;
      for (size_t i = 0; i < ra->len; i++) {
        int found = 0;
        for (size_t j = 0; j < rb->len; j++)
          if (strcmp(ra->keys[i], rb->keys[j]) == 0) { found = __eq(ra->vals[i], rb->vals[j]); break; }
        if (!found) return 0;
      }
      return 1;
    }
    case T_FUNC: return a == b;  /* one object per function */
  }
  return 0;
}

static int __cmp(Val a, Val b) {
  a = __force_keep(a); b = __force_keep(b);
  a = __seq_swap_go(a, 0); b = __seq_swap_go(b, 0);
  if (__tag(a) == T_TENSOR || __tag(b) == T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, "cannot compare ");
    sb_put(&sb, __type_name_c(a));
    sb_put(&sb, " and ");
    sb_put(&sb, __type_name_c(b));
    sb_put(&sb, " — a tensor has no order; reduce it (tsum, "
                "tmean) or compare elements with tat");
    die(sb.buf);
  }
  if (__isnum(a) && __isnum(b)) { double x = __asnum(a), y = __asnum(b); return x < y ? -1 : (x > y ? 1 : 0); }
  if (__tag(a) == T_STR && __tag(b) == T_STR) {
    size_t na = __slen(a), nb = __slen(b), n = na < nb ? na : nb;
    int c = n ? memcmp(__str(a), __str(b), n) : 0;
    if (c) return c < 0 ? -1 : 1;
    return na < nb ? -1 : (na > nb ? 1 : 0);
  }
  if (__tag(a) == T_LIST && __tag(b) == T_LIST) {
    /* lists order lexicographically, as the interpreter's
       comparison does: element by element (equality first,
       then the first differing pair's own order), then by
       length */
    List *la = __as_list(a), *lb = __as_list(b);
    size_t n = la->len < lb->len ? la->len : lb->len;
    for (size_t i = 0; i < n; i++) {
      if (!__eq(la->items[i], lb->items[i]))
        return __cmp(la->items[i], lb->items[i]);
    }
    return la->len < lb->len ? -1 : (la->len > lb->len ? 1 : 0);
  }
  die2("cannot compare", __fmt(a), __fmt(b));
  return 0;
}

/* Consuming variants for the generated code, whose operands are
   owned counts: compare/test, then release both sides. The plain
   forms above stay borrowed for the runtime's own reads. */
static int __eqc(Val a, Val b) {
  int r = __eq(a, b); __decref(a); __decref(b); return r;
}
/* The generated code's == / !=: the interpreter's binop
   evaluation renders a sequence operand whole, LEFT before
   RIGHT, before the comparison runs — so a binop equality
   renders in operand order even though __eq's own nested
   protocol (elements, fields, contains) renders the other
   side first. */
static int __eq_binop_b(Val a, Val b) {
  if (__is_seq(a)) __seq_materialize(a);
  if (__is_seq(b)) __seq_materialize(b);
  return __eq(a, b);
}
static int __eqc_binop(Val a, Val b) {
  if (__is_seq(a)) __seq_materialize(a);
  if (__is_seq(b)) __seq_materialize(b);
  return __eqc(a, b);
}
static int __cmpc(Val a, Val b) {
  int r = __cmp(a, b); __decref(a); __decref(b); return r;
}

/* Indexing consumes both operands (owned counts from the
   generated code) and returns a fresh count on the element: the
   element is incref'd BEFORE the container is released, so
   reading the last reference out of a dying container is safe. */
static Val __index_go(Val obj, Val idx, int consume) {
  obj = __force_keep(obj); idx = __force_keep(idx);  /* indexing observes both */
  /* an index that is itself a sequence renders whole before
     the read (the interpreter's index evaluation), and the
     rendered list is what the read — and any fault's wording
     — sees; the counts released stay the originals' */
  Val idv = __is_seq(idx) ? __seq_materialize(idx) : idx;
  int t = __tag(obj);
  if (t == T_TENSOR) return __tensor_index_go(obj, idx, consume);
  if (t == T_LAZYSEQ) {
    /* the sequence's own protocol (the interpreter's
       LazySeq._norm + __getitem__): a whole-number index
       only (a bool is not one), negatives count back from
       the stated count, and the prefix renders through the
       index — no further. Every refusal is the read's own
       wording, with the index as it stood. */
    if (__tag(idv) != T_NUM) die2("cannot read index", __fmt(idv), "here");
    double d = __num(idv);
    if (d != floor(d)) die2("cannot read index", __fmt(idv), "here");
    LazySeqObj *o = __seq_obj(obj);
    double di = d < 0 ? d + (double)o->count : d;
    if (di < 0 || di >= (double)o->count)
      die2("cannot read index", __fmt(idv), "here");
    Val r = __seq_elem_b(obj, (int64_t)di);
    __incref(r);
    if (consume) { __decref(obj); __decref(idx); }
    return r;
  }
  if (t == T_LIST) {
    if (!__isnum(idv)) die2("cannot read index", __fmt(idv), "here");
    List *l = __as_list(obj);
    long i = (long)__asnum(idv);
    if (i < 0) i += (long)l->len;
    if (i < 0 || (size_t)i >= l->len) die2("cannot read index", __fmt(idv), "here");
    Val r = l->items[i];
    __incref(r);
    if (consume) { __decref(obj); __decref(idx); }
    return r;
  }
  if (t == T_STR) {
    if (!__isnum(idv)) die2("cannot read index", __fmt(idv), "here");
    const char *s = __str(obj);
    /* text indexes by code point (REPAIR-001, P0-B), as the
       interpreter does — the byte offset is derived, never
       the index itself */
    long n = (long)__str_cpcount(obj), i = (long)__asnum(idv);
    if (i < 0) i += n;
    if (i < 0 || i >= n) die2("cannot read index", __fmt(idv), "here");
    size_t off = __str_cp_offset(obj, (size_t)i);
    int used;
    __u8_decode((const unsigned char *)s + off, __slen(obj) - off,
                &used);
    Val r = __str_dupn(s + off, (size_t)used);
    if (consume) { __decref(obj); __decref(idx); }
    return r;
  }
  if (t == T_REC) {
    if (__tag(idv) != T_STR) die2("cannot read index", __fmt(idv), "here");
    Rec *r = __as_rec(obj);
    const char *k = __intern(__str(idv));
    for (size_t i = 0; i < r->len; i++)
      if (r->keys[i] == k) {
        Val out = r->vals[i];
        __incref(out);
        if (consume) { __decref(obj); __decref(idx); }
        return out;
      }
    die2("cannot read index", __str(idv), "here");
  }
  die2("cannot read index", __fmt(idv), "here");
  return mk_nothing();
}

static Val __index(Val obj, Val idx) { return __index_go(obj, idx, 1); }
static Val __index_b(Val obj, Val idx) { return __index_go(obj, idx, 0); }
/* Field access with a compile-time key: the key string is never
   materialized as a counted value at all — it is interned from
   the C string directly, exactly as record literals already do
   in __rec_set_cstr. The failure messages are __index's own,
   with the key where its formatted index stood. */
static Val __index_key_go(Val obj, const char *key, int consume) {
  if (__tag(obj) == T_REC) {
    Rec *r = __as_rec(obj);
    const char *k = __intern_lit(key);
    for (size_t i = 0; i < r->len; i++)
      if (r->keys[i] == k) {
        Val out = r->vals[i];
        __incref(out);
        if (consume) __decref(obj);
        return out;
      }
  }
  die2("cannot read index", key, "here");
  return mk_nothing();
}
static Val __index_key(Val obj, const char *key) {
  return __index_key_go(obj, key, 1);
}
static Val __index_key_b(Val obj, const char *key) {
  return __index_key_go(obj, key, 0);
}

/* Fast index paths for the compiler's proven shapes (SPEED
   bench7): the container is borrowed, the index is provably
   numeric at compile time and arrives both as a raw double and
   as its Val (for the fallback). A list/string container with
   the index in range takes the direct path; EVERY other case —
   wrong container kind (a lazy container included: its tag is
   not the container's), out-of-range index, negative index past
   the start — falls back to __index_b / __setindex_b, so the
   semantics and fault words are the generic path's own. */
static __attribute__((always_inline)) inline Val __lindex_b(Val obj, double di, Val idxv) {
  if (__tag(obj) == T_LIST) {
    List *l = __as_list(obj);
    long i = (long)di;
    if (i < 0) i += (long)l->len;
    if (i >= 0 && (size_t)i < l->len) {
      Val r = l->items[i];
      __incref(r);
      return r;
    }
  }
  if (__tag(obj) == T_STR) {
    long n = (long)__str_cpcount(obj), i = (long)di;
    if (i < 0) i += n;
    if (i >= 0 && i < n) {
      size_t off = __str_cp_offset(obj, (size_t)i);
      int used;
      __u8_decode((const unsigned char *)__str(obj) + off,
                  __slen(obj) - off, &used);
      return __str_dupn(__str(obj) + off, (size_t)used);
    }
  }
  return __index_b(obj, idxv);
}
static void __setindex_b(Val obj, Val idx, Val v);
static __attribute__((always_inline)) inline void __lsetindex_b(Val obj, double di, Val idxv, Val v) {
  if (__tag(obj) == T_LIST) {
    List *l = __as_list(obj);
    long i = (long)di;
    if (i < 0) i += (long)l->len;
    if (i >= 0 && (size_t)i < l->len) {
      Val old = l->items[i];
      l->items[i] = v;
      __decref(old);
      return;
    }
  }
  __setindex_b(obj, idxv, v);
}

/* Indexed assignment consumes all three operands: the container
   and index counts are released on the way out, and the stored
   value's count transfers into the slot (the evicted value's
   count is released once the new one stands). */
static void __setindex_go(Val obj, Val idx, Val v, int consume) {
  /* writing through a container observes the container and the
     index; the value written stays as it stands (a promise may
     be stored as a promise) — the interpreter's rule */
  obj = __force_keep(obj); idx = __force_keep(idx);
  /* an index that is itself a sequence renders whole first,
     as in the read (see __index_go) */
  Val idv = __is_seq(idx) ? __seq_materialize(idx) : idx;
  int t = __tag(obj);
  if (t == T_TENSOR) {
    __tensor_setindex_go(obj, idx, v, consume);
    return;
  }
  if (t == T_LAZYSEQ) {
    /* the write's own protocol (LazySeq.__setitem__): the
       prefix renders through the index, then the rendered
       slot is replaced. Every refusal is the write's own
       wording — "cannot write index … here" — with the
       index as it stood. */
    if (__tag(idv) != T_NUM) die2("cannot write index", __fmt(idv), "here");
    double d = __num(idv);
    if (d != floor(d)) die2("cannot write index", __fmt(idv), "here");
    LazySeqObj *o = __seq_obj(obj);
    double di = d < 0 ? d + (double)o->count : d;
    if (di < 0 || di >= (double)o->count)
      die2("cannot write index", __fmt(idv), "here");
    List *c = __as_list(o->cache);
    (void)__seq_elem_b(obj, (int64_t)di);  /* render the prefix */
    Val old = c->items[(size_t)di];
    c->items[(size_t)di] = v;
    __decref(old);
    if (consume) { __decref(obj); __decref(idx); }
    return;
  }
  if (t == T_LIST) {
    if (!__isnum(idx)) die2("cannot set index", __fmt(idx), "here");
    List *l = __as_list(obj);
    long i = (long)__asnum(idx);
    if (i < 0) i += (long)l->len;
    if (i < 0 || (size_t)i >= l->len) die2("cannot set index", __fmt(idx), "here");
    Val old = l->items[i];
    l->items[i] = v;
    __decref(old);
    if (consume) { __decref(obj); __decref(idx); }
    return;
  }
  if (t == T_REC) {
    if (__tag(idx) != T_STR) die2("cannot set index", __fmt(idx), "here");
    Rec *r = __as_rec(obj);
    const char *k = __intern(__str(idx));
    for (size_t i = 0; i < r->len; i++)
      if (r->keys[i] == k) {
        Val old = r->vals[i];
        r->vals[i] = v;
        /* A shaped record re-validates on every mutation (the
           interpreter's rule); a failed check restores the old
           value before the refusal, so the invalid state is
           never observable. */
        if (r->shape && __validate_hook) {
          const char *e = __validate_hook(r->shape, obj);
          if (e) { r->vals[i] = old; die(e); }
        }
        __decref(old);
        if (consume) { __decref(obj); __decref(idx); }
        return;
      }
    if (r->len == r->cap) {
      uint32_t nc = r->cap ? r->cap * 2 : 4;
      r->keys = __grow_arr(r->keys, (size_t)r->cap * sizeof(char *), (size_t)nc * sizeof(char *));
      r->vals = __grow_arr(r->vals, (size_t)r->cap * sizeof(Val), (size_t)nc * sizeof(Val));
      r->cap = nc;
    }
    r->keys[r->len] = (char *)k;
    r->vals[r->len] = v;
    r->len++;
    if (r->shape && __validate_hook) {
      const char *e = __validate_hook(r->shape, obj);
      if (e) { r->len--; die(e); }
    }
    if (consume) { __decref(obj); __decref(idx); }
    return;
  }
  die2("cannot set index on", __fmt(obj), "");
}
static void __setindex(Val obj, Val idx, Val v) {
  __setindex_go(obj, idx, v, 1);
}
/* Borrowed container + index: the caller's counts on obj and idx
   stand for the whole call. One path is excluded: a SHAPED
   record's mutation runs the validation hook, which executes
   program code — code that could release the very slots this
   call borrowed from. That path falls back to the counted form,
   whose protective counts hold throughout. */
static void __setindex_b(Val obj, Val idx, Val v) {
  if (__tag(obj) == T_REC && __as_rec(obj)->shape) {
    __incref(obj); __incref(idx);
    __setindex(obj, idx, v);
    return;
  }
  __setindex_go(obj, idx, v, 0);
}

static void __rec_set_cstr(Val rv, const char *k, Val v) {
  /* Record-literal construction with a compile-time key: intern
     the C string directly (no throwaway string object per field)
     and fill the pre-sized arrays. */
  Rec *r = __as_rec(rv);
  const char *ik = __intern(k);
  for (size_t i = 0; i < r->len; i++)
    if (r->keys[i] == ik) {
      Val old = r->vals[i];
      r->vals[i] = v;
      __decref(old);
      return;
    }
  if (r->len == r->cap) {
    uint32_t nc = r->cap ? r->cap * 2 : 4;
    r->keys = __grow_arr(r->keys, (size_t)r->cap * sizeof(char *), (size_t)nc * sizeof(char *));
    r->vals = __grow_arr(r->vals, (size_t)r->cap * sizeof(Val), (size_t)nc * sizeof(Val));
    r->cap = nc;
  }
  r->keys[r->len] = (char *)ik;
  r->vals[r->len] = v;
  r->len++;
}

/* The builtins below consume their arguments (owned counts from
   the generated code) and return a fresh count, like every other
   helper the generated code calls. */
static Val __len_go(Val v, int consume) {
  size_t n = 0;
  switch (__tag(v)) {
    case T_LIST: n = __as_list(v)->len; break;
    case T_LAZYSEQ: n = (size_t)__seq_obj(v)->count; break;
    case T_REC: n = __as_rec(v)->len; break;
    case T_TENSOR: n = (size_t)__as_tensor(v)->dims[0]; break;
    case T_STR: n = __str_cpcount(v); break;
    default:
      die2("len of", __fmt(v), "is not defined");
      return mk_nothing();
  }
  if (consume) __decref(v);
  return mk_num((double)n);
}
static Val __len(Val v) { return __len_go(v, 1); }
static Val __len_b(Val v) { return __len_go(v, 0); }

static Val __keys_go(Val v, int consume) {
  if (__tag(v) == T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, "keys needs a record, got tensor ");
    sb_put(&sb, __tensor_shape_str(v));
    sb_put(&sb, " — tshape() names a tensor's dimensions");
    die(sb.buf);
  }
  if (__tag(v) != T_REC) die2("keys of non-record", __fmt(v), "");
  Val r = mk_list();
  Rec *rec = __as_rec(v);
  /* The key strings are copied into counted strings of their
     own: the record's keys are interned arena memory, which no
     count may ever be taken on. */
  for (size_t i = 0; i < rec->len; i++)
    __push_o(r, __str_dupn(rec->keys[i], strlen(rec->keys[i])));
  if (consume) __decref(v);
  return r;
}
static Val __keys(Val v) { return __keys_go(v, 1); }
static Val __keys_b(Val v) { return __keys_go(v, 0); }

static Val __range(Val n) {
  if (!__isnum(n)) die2("range of", __fmt(n), "is not a number");
  Val r = mk_list();
  long lim = (long)__asnum(n);
  for (long i = 0; i < lim; i++) __push_o(r, mk_num((double)i));
  return r;
}

static Val __case_go(Val v, int upper, int consume) {
  int is_str = __tag(v) == T_STR;
  const char *s = is_str ? __str(v) : __fmt(v);
  size_t n = is_str ? __slen(v) : strlen(s);
  char *out = __str_buf(n);
  memcpy(out, s, n); out[n] = 0;
  for (size_t j = 0; j < n; j++)
    out[j] = (char)(upper ? toupper((unsigned char)out[j])
                          : tolower((unsigned char)out[j]));
  Val r = mk_ptr(TG_STR, out);
  if (consume) __decref(v);
  return r;
}
static Val __upper(Val v) { return __case_go(v, 1, 1); }
static Val __lower(Val v) { return __case_go(v, 0, 1); }
static Val __upper_b(Val v) { return __case_go(v, 1, 0); }
static Val __lower_b(Val v) { return __case_go(v, 0, 0); }

static Val __split_go(Val s, Val sep, int consume) {
  if (__tag(s) != T_STR || __tag(sep) != T_STR) die("split needs text and a text separator");
  if (__slen(sep) == 0) die("split separator cannot be empty");
  Val r = mk_list();
  const char *cur = __str(s), *sp = __str(sep);
  size_t sn = __slen(s), sl = __slen(sep), start = 0;
  for (;;) {
    size_t hit = (size_t)-1;
    if (sl <= sn - start)
      for (size_t j = start; j + sl <= sn; j++)
        if (memcmp(cur + j, sp, sl) == 0) { hit = j; break; }
    if (hit == (size_t)-1) { __push_o(r, __str_dupn(cur + start, sn - start)); break; }
    __push_o(r, __str_dupn(cur + start, hit - start));
    start = hit + sl;
  }
  if (consume) { __decref(s); __decref(sep); }
  return r;
}
static Val __split(Val s, Val sep) { return __split_go(s, sep, 1); }
static Val __split_b(Val s, Val sep) { return __split_go(s, sep, 0); }

static Val __join_go(Val l, Val sep, int consume) {
  if (__tag(l) == T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, "join needs a list, got tensor ");
    sb_put(&sb, __tensor_shape_str(l));
    sb_put(&sb, " — tlist() turns a tensor back into lists");
    die(sb.buf);
  }
  if (__is_seq(l)) {
    /* join walks the sequence as it is consumed (the
       interpreter iterates it): the prefix renders element
       by element, and joining reads every element, so the
       whole sequence renders by the end */
    if (__tag(sep) != T_STR) die("join needs a list and a text separator");
    SB sb = {0};
    LazySeqObj *o = __seq_obj(l);
    for (int64_t i = 0; i < o->count; i++) {
      if (i) sb_putn(&sb, __str(sep), __slen(sep));
      Val it = __force_keep(__seq_elem_b(l, i));
      if (__tag(it) == T_STR) sb_putn(&sb, __str(it), __slen(it));
      else sb_put(&sb, __fmt(it));
    }
    Val r = __str_dupn(sb.buf ? sb.buf : "", sb.len);
    if (consume) { __decref(l); __decref(sep); }
    return r;
  }
  if (__tag(l) != T_LIST || __tag(sep) != T_STR) die("join needs a list and a text separator");
  SB sb = {0};
  List *ll = __as_list(l);
  for (size_t i = 0; i < ll->len; i++) {
    if (i) sb_putn(&sb, __str(sep), __slen(sep));
    Val it = __force_keep(ll->items[i]);
    if (__tag(it) == T_STR) sb_putn(&sb, __str(it), __slen(it));
    else sb_put(&sb, __fmt(it));
  }
  Val r = __str_dupn(sb.buf ? sb.buf : "", sb.len);
  if (consume) { __decref(l); __decref(sep); }
  return r;
}
static Val __join(Val l, Val sep) { return __join_go(l, sep, 1); }
static Val __join_b(Val l, Val sep) { return __join_go(l, sep, 0); }

static Val __contains_go(Val a, Val b, int consume) {
  if (__tag(a) == T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, "contains does not search a tensor ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " element by element — tensors move whole "
                "(tsum, dot, matmul)");
    die(sb.buf);
  }
  int found;
  if (__tag(a) == T_STR && __tag(b) == T_STR) {
    size_t na = __slen(a), nb = __slen(b);
    found = nb == 0;
    for (size_t j = 0; !found && j + nb <= na; j++)
      if (memcmp(__str(a) + j, __str(b), nb) == 0) found = 1;
  }
  else if (__is_seq(a)) {
    /* the interpreter's LazySeq.__contains__: walk the
       prefix, forcing each element (and the target, through
       __eq's own forcing) until one matches — the search
       stops where the match is, and the rest never renders */
    LazySeqObj *o = __seq_obj(a);
    found = 0;
    for (int64_t i = 0; i < o->count && !found; i++)
      if (__eq(__seq_elem_b(a, i), b)) found = 1;
  }
  else if (__tag(a) == T_LIST) { List *l = __as_list(a); found = 0; for (size_t i = 0; i < l->len; i++) if (__eq(l->items[i], b)) { found = 1; break; } }
  else if (__tag(a) == T_REC && __tag(b) == T_STR) { Rec *r = __as_rec(a); found = 0; for (size_t i = 0; i < r->len; i++) if (strcmp(r->keys[i], __str(b)) == 0) { found = 1; break; } }
  else { die2("contains is not defined for", __fmt(a), ""); return mk_nothing(); }
  if (consume) { __decref(a); __decref(b); }
  return mk_bool(found);
}
static Val __contains(Val a, Val b) { return __contains_go(a, b, 1); }
static Val __contains_b(Val a, Val b) { return __contains_go(a, b, 0); }

/* ---- parallel state (SPEC §13, BETTER W1a) ----
   While a branch of a parallel block runs, receipts and prints
   are BUFFERED (not sealed, not emitted); the branch merge seals
   and emits them in declared branch order, exactly as the
   interpreter's _eval_parallel buffers them. Budget charges land
   against the branch's partition of the remaining budget. The
   state lives here, above the print and receipt paths it hooks;
   the block machinery itself (__par_begin and friends) sits in
   the powers section, beside the budgets it partitions. */
typedef struct { char *kind, *detail, *data; } ParRec;
static ParRec *__par_recs = NULL;
static int __par_nrecs = 0, __par_reccap = 0;
static char **__par_prints = NULL;
static int __par_nprints = 0, __par_printcap = 0;
static char **__par_allprints = NULL;
static int __par_nall = 0, __par_allcap = 0;
static int __par_active = 0;
static int __par_index = 0;
typedef struct { char cap[32]; int has_share; double share;
                 double limit; double spent; } ParShare;
static ParShare __par_shares[24];
static int __par_nshares = 0;
static int __par_has_tensor_share = 0;
static double __par_tensor_share = 0, __par_tensor_limit = 0;
static uint64_t __par_tensor_spent = 0;
static Val __par_results = 0;
static void __par_buf_receipt(const char *kind, const char *detail,
                              const char *data) {
  if (__par_nrecs == __par_reccap) {
    __par_reccap = __par_reccap ? __par_reccap * 2 : 16;
    __par_recs = (ParRec *)realloc(__par_recs,
                                   (size_t)__par_reccap * sizeof(ParRec));
  }
  ParRec *r = &__par_recs[__par_nrecs++];
  r->kind = __dup(kind);
  r->detail = __dup(detail);
  r->data = data ? __dup(data) : NULL;
}
static void __par_buf_print(char *s) {
  if (__par_nprints == __par_printcap) {
    __par_printcap = __par_printcap ? __par_printcap * 2 : 16;
    __par_prints = (char **)realloc(__par_prints,
                                    (size_t)__par_printcap * sizeof(char *));
  }
  __par_prints[__par_nprints++] = __dup(s);
}
static void __print(Val v) {
  if (__par_active) { __par_buf_print(__fmt(v)); __decref(v); return; }
  const char *_l = __fmt(v);
  __note_output(_l);
  puts(_l); __decref(v);
}
static void __print_b(Val v) {
  if (__par_active) { __par_buf_print(__fmt(v)); return; }
  const char *_l = __fmt(v);
  __note_output(_l);
  puts(_l);
}
/* Statement-position push on a borrowed list: __list_push never
   touched the list's count (it hands the same count back as its
   result); the traffic was the caller's own own/decref pair
   around the call, which the statement form simply never makes. */
static void __list_push_s(Val lv, Val v) { (void)__list_push(lv, v); }
/* A compile-time string literal as a value: built once at
   startup and pinned by a saturated count, so it is immortal and
   every count operation on it is a no-op branch. Strings are
   immutable in Ola (no setindex path accepts one), so sharing a
   literal between every evaluation site is unobservable. */
static Val __str_const(const char *s, size_t n) {
  Val v = __str_dupn(s, n);
  __str_hdr(v)[0] = RC_SATURATED;
  return v;
}

static int __rec_get(Rec *r, const char *k, Val *out) {
  const char *ik = __intern(k);
  for (uint32_t i = 0; i < r->len; i++)
    if (r->keys[i] == ik) { *out = r->vals[i]; return 1; }
  return 0;
}
/* Shape validation is an observation of every typed field
   (the interpreter's _check_shape rule): a lazy field renders
   at validation and the record keeps what was rendered. The
   generated validators call this for each field whose rule is
   not `anything` — an `anything` field is never looked at, so
   a promise stored in one stays a promise. */
static void __rec_force_field(Rec *r, const char *k) {
  const char *ik = __intern(k);
  for (uint32_t i = 0; i < r->len; i++)
    if (r->keys[i] == ik) {
      if (__is_seq(r->vals[i])) {
        /* a typed field holds a value, not a promise: the
           sequence renders here and the record keeps what
           was rendered (the interpreter's _check_shape) */
        Val c = __seq_materialize(r->vals[i]);
        __own(c);
        Val old = r->vals[i];
        r->vals[i] = c;
        __decref(old);
        return;
      }
      r->vals[i] = __force_o(r->vals[i]);
      return;
    }
}

/* Receipts (Benchmark #4): the native backend testifies like every
   other Ola implementation — same canonical chain, same signer.
   __eri_receipt is defined by the receipts block further down;
   it is a no-op unless the binary runs with --receipts. */
static void __eri_receipt(const char *kind, const char *detail);
static char __shape_err[2048];
static Val __shape_make(const char *name, Val v) {
  Rec *r = __as_rec(v);
  if (!__validate_hook) die("internal: shape used but no validators installed");
  const char *e = __validate_hook(name, v);
  if (e) die(e);
  r->shape = __intern(name);
  { char d[256]; snprintf(d, sizeof d, "%s made — valid by construction", name);
    __eri_receipt("shape", d); }
  return v;
}

/* ================= receipts (Benchmark #4) =================
   The native backend testifies like every other Ola
   implementation: the same canonical chain — entry i hashes
   "i|kind|detail|prev" (SHA-256) — written as the same JSON log
   and signed with the installation's Ed25519 identity. The C
   below is a straight port of eri3._chain_hash / receipt() and
   eriid.py (RFC 8032), validated against the Python originals'
   test vectors: a native run's chain head is byte-identical to
   the interpreter's for the same program, and `eri3.py verify`
   accepts the native log and its signature. */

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
  /* stone #25: bswap32 loads + a 16-word rolling schedule window
     (the digest VALUE is unchanged — same SHA-256, faster port) */
  uint32_t w[16];
  for (int i = 0; i < 16; i++)
    w[i] = __builtin_bswap32(((const uint32_t *)(const void *)p)[i]);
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
  memcpy(s->h, (uint32_t[]){0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19}, 32);
  s->total = 0; s->n = 0;
}
static void __s256_update(S256Ctx *s, const unsigned char *p, size_t len) {
  s->total += len;
  if (s->n == 0) {
    /* stone #25: hash whole blocks straight from the caller's
       buffer — a tensor digest no longer pays a byte-by-byte
       trip through the 64-byte staging buffer */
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
  /* write length directly: total already counted it via update of 8 more bytes would corrupt; do it manually */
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

/* ---- SHA-512 (for Ed25519) ---- */
typedef struct { uint64_t h[8]; uint64_t total; unsigned char buf[128]; size_t n; } S512Ctx;
static const uint64_t __K512[80] = {
  0x428a2f98d728ae22ULL,0x7137449123ef65cdULL,0xb5c0fbcfec4d3b2fULL,0xe9b5dba58189dbbcULL,
  0x3956c25bf348b538ULL,0x59f111f1b605d019ULL,0x923f82a4af194f9bULL,0xab1c5ed5da6d8118ULL,
  0xd807aa98a3030242ULL,0x12835b0145706fbeULL,0x243185be4ee4b28cULL,0x550c7dc3d5ffb4e2ULL,
  0x72be5d74f27b896fULL,0x80deb1fe3b1696b1ULL,0x9bdc06a725c71235ULL,0xc19bf174cf692694ULL,
  0xe49b69c19ef14ad2ULL,0xefbe4786384f25e3ULL,0x0fc19dc68b8cd5b5ULL,0x240ca1cc77ac9c65ULL,
  0x2de92c6f592b0275ULL,0x4a7484aa6ea6e483ULL,0x5cb0a9dcbd41fbd4ULL,0x76f988da831153b5ULL,
  0x983e5152ee66dfabULL,0xa831c66d2db43210ULL,0xb00327c898fb213fULL,0xbf597fc7beef0ee4ULL,
  0xc6e00bf33da88fc2ULL,0xd5a79147930aa725ULL,0x06ca6351e003826fULL,0x142929670a0e6e70ULL,
  0x27b70a8546d22ffcULL,0x2e1b21385c26c926ULL,0x4d2c6dfc5ac42aedULL,0x53380d139d95b3dfULL,
  0x650a73548baf63deULL,0x766a0abb3c77b2a8ULL,0x81c2c92e47edaee6ULL,0x92722c851482353bULL,
  0xa2bfe8a14cf10364ULL,0xa81a664bbc423001ULL,0xc24b8b70d0f89791ULL,0xc76c51a30654be30ULL,
  0xd192e819d6ef5218ULL,0xd69906245565a910ULL,0xf40e35855771202aULL,0x106aa07032bbd1b8ULL,
  0x19a4c116b8d2d0c8ULL,0x1e376c085141ab53ULL,0x2748774cdf8eeb99ULL,0x34b0bcb5e19b48a8ULL,
  0x391c0cb3c5c95a63ULL,0x4ed8aa4ae3418acbULL,0x5b9cca4f7763e373ULL,0x682e6ff3d6b2b8a3ULL,
  0x748f82ee5defb2fcULL,0x78a5636f43172f60ULL,0x84c87814a1f0ab72ULL,0x8cc702081a6439ecULL,
  0x90befffa23631e28ULL,0xa4506cebde82bde9ULL,0xbef9a3f7b2c67915ULL,0xc67178f2e372532bULL,
  0xca273eceea26619cULL,0xd186b8c721c0c207ULL,0xeada7dd6cde0eb1eULL,0xf57d4f7fee6ed178ULL,
  0x06f067aa72176fbaULL,0x0a637dc5a2c898a6ULL,0x113f9804bef90daeULL,0x1b710b35131c471bULL,
  0x28db77f523047d84ULL,0x32caab7b40c72493ULL,0x3c9ebe0a15c9bebcULL,0x431d67c49c100d4cULL,
  0x4cc5d4becb3e42b6ULL,0x597f299cfc657e2aULL,0x5fcb6fab3ad6faecULL,0x6c44198c4a475817ULL};
#define __RR64(x,n) (((x) >> (n)) | ((x) << (64-(n))))
static void __s512_block(S512Ctx *s, const unsigned char *p) {
  uint64_t w[80];
  for (int i = 0; i < 16; i++) {
    uint64_t v = 0; for (int j = 0; j < 8; j++) v = (v << 8) | p[i*8+j];
    w[i] = v;
  }
  for (int i = 16; i < 80; i++) {
    uint64_t s0 = __RR64(w[i-15],1) ^ __RR64(w[i-15],8) ^ (w[i-15] >> 7);
    uint64_t s1 = __RR64(w[i-2],19) ^ __RR64(w[i-2],61) ^ (w[i-2] >> 6);
    w[i] = w[i-16] + s0 + w[i-7] + s1;
  }
  uint64_t a=s->h[0],b=s->h[1],c=s->h[2],d=s->h[3],e=s->h[4],f=s->h[5],g=s->h[6],h=s->h[7];
  for (int i = 0; i < 80; i++) {
    uint64_t S1 = __RR64(e,14) ^ __RR64(e,18) ^ __RR64(e,41);
    uint64_t ch = (e & f) ^ (~e & g);
    uint64_t t1 = h + S1 + ch + __K512[i] + w[i];
    uint64_t S0 = __RR64(a,28) ^ __RR64(a,34) ^ __RR64(a,39);
    uint64_t mj = (a & b) ^ (a & c) ^ (b & c);
    uint64_t t2 = S0 + mj;
    h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
  }
  s->h[0]+=a; s->h[1]+=b; s->h[2]+=c; s->h[3]+=d; s->h[4]+=e; s->h[5]+=f; s->h[6]+=g; s->h[7]+=h;
}
static void __s512_init(S512Ctx *s) {
  memcpy(s->h, (uint64_t[]){0x6a09e667f3bcc908ULL,0xbb67ae8584caa73bULL,0x3c6ef372fe94f82bULL,0xa54ff53a5f1d36f1ULL,0x510e527fade682d1ULL,0x9b05688c2b3e6c1fULL,0x1f83d9abfb41bd6bULL,0x5be0cd19137e2179ULL}, 64);
  s->total = 0; s->n = 0;
}
static void __s512_update(S512Ctx *s, const unsigned char *p, size_t len) {
  s->total += len;
  while (len) {
    size_t take = 128 - s->n; if (take > len) take = len;
    memcpy(s->buf + s->n, p, take); s->n += take; p += take; len -= take;
    if (s->n == 128) { __s512_block(s, s->buf); s->n = 0; }
  }
}
static void __s512_final(S512Ctx *s, unsigned char out[64]) {
  uint64_t bits = s->total * 8;
  unsigned char pad = 0x80; __s512_update(s, &pad, 1); pad = 0;
  while (s->n != 112) __s512_update(s, &pad, 1);
  unsigned char lb[16] = {0};
  for (int i = 0; i < 8; i++) lb[8+i] = (unsigned char)(bits >> (56 - 8*i));
  memcpy(s->buf + 112, lb, 16); __s512_block(s, s->buf);
  for (int i = 0; i < 8; i++)
    for (int j = 0; j < 8; j++) out[i*8+j] = (unsigned char)(s->h[i] >> (56 - 8*j));
}
static void __sha512(const void *data, size_t len, unsigned char out[64]) {
  S512Ctx s; __s512_init(&s); __s512_update(&s, data, len); __s512_final(&s, out);
}
static void __sha512_2(const void *a, size_t na, const void *b, size_t nb, unsigned char out[64]) {
  S512Ctx s; __s512_init(&s); __s512_update(&s, a, na); __s512_update(&s, b, nb); __s512_final(&s, out);
}
static void __sha512_3(const void *a, size_t na, const void *b, size_t nb, const void *c, size_t nc, unsigned char out[64]) {
  S512Ctx s; __s512_init(&s); __s512_update(&s, a, na); __s512_update(&s, b, nb); __s512_update(&s, c, nc); __s512_final(&s, out);
}

/* ---- Ed25519 (radix-2^51 field arithmetic, affine Edwards
   formulas — the same mathematics as eriid.py, which mirrors
   RFC 8032; affine adds cost inversions, and signing happens
   once per run, so clarity wins over speed here) ---- */
typedef uint64_t fe[5];
#define __FMASK 0x0007FFFFFFFFFFFFULL
static void __fe_carry(fe a) {
  uint64_t c;
  c = a[0] >> 51; a[0] &= __FMASK; a[1] += c;
  c = a[1] >> 51; a[1] &= __FMASK; a[2] += c;
  c = a[2] >> 51; a[2] &= __FMASK; a[3] += c;
  c = a[3] >> 51; a[3] &= __FMASK; a[4] += c;
  c = a[4] >> 51; a[4] &= __FMASK; a[0] += c * 19;
  c = a[0] >> 51; a[0] &= __FMASK; a[1] += c;
}
static void __fe_add(fe r, const fe a, const fe b) {
  for (int i = 0; i < 5; i++) r[i] = a[i] + b[i];
  __fe_carry(r);
}
static void __fe_sub(fe r, const fe a, const fe b) {
  /* a + 2q - b, with 2q in radix 2^51 */
  static const fe TWOQ = {0x000FFFFFFFFFFFDAULL, 0x000FFFFFFFFFFFFEULL,
                          0x000FFFFFFFFFFFFEULL, 0x000FFFFFFFFFFFFEULL,
                          0x000FFFFFFFFFFFFEULL};
  for (int i = 0; i < 5; i++) r[i] = a[i] + TWOQ[i] - b[i];
  __fe_carry(r);
}
static void __fe_mul(fe r, const fe a, const fe b) {
  __int128 s0 = (__int128)a[0]*b[0] + 19*((__int128)a[1]*b[4] + (__int128)a[2]*b[3] + (__int128)a[3]*b[2] + (__int128)a[4]*b[1]);
  __int128 s1 = (__int128)a[0]*b[1] + (__int128)a[1]*b[0] + 19*((__int128)a[2]*b[4] + (__int128)a[3]*b[3] + (__int128)a[4]*b[2]);
  __int128 s2 = (__int128)a[0]*b[2] + (__int128)a[1]*b[1] + (__int128)a[2]*b[0] + 19*((__int128)a[3]*b[4] + (__int128)a[4]*b[3]);
  __int128 s3 = (__int128)a[0]*b[3] + (__int128)a[1]*b[2] + (__int128)a[2]*b[1] + (__int128)a[3]*b[0] + 19*((__int128)a[4]*b[4]);
  __int128 s4 = (__int128)a[0]*b[4] + (__int128)a[1]*b[3] + (__int128)a[2]*b[2] + (__int128)a[3]*b[1] + (__int128)a[4]*b[0];
  __int128 c;
  c = s0 >> 51; r[0] = (uint64_t)s0 & __FMASK; s1 += c;
  c = s1 >> 51; r[1] = (uint64_t)s1 & __FMASK; s2 += c;
  c = s2 >> 51; r[2] = (uint64_t)s2 & __FMASK; s3 += c;
  c = s3 >> 51; r[3] = (uint64_t)s3 & __FMASK; s4 += c;
  c = s4 >> 51; r[4] = (uint64_t)s4 & __FMASK; s0 = (__int128)r[0] + c * 19;
  r[0] = (uint64_t)s0 & __FMASK; r[1] += (uint64_t)(s0 >> 51);
  __fe_carry(r);
}
static void __fe_sq(fe r, const fe a) { __fe_mul(r, a, a); }
static void __fe_inv(fe r, const fe a) {
  /* r = a^(q-2) by square-and-multiply over the exponent's bits */
  static const unsigned char QM2[32] = {
    0xeb,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,
    0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0x7f};
  fe acc = {1,0,0,0,0}, base;
  memcpy(base, a, sizeof base);
  int started = 0;
  for (int i = 254; i >= 0; i--) {
    int bit = (QM2[i/8] >> (i%8)) & 1;
    if (!started && !bit) continue;
    if (started) __fe_sq(acc, acc);
    else { memcpy(acc, base, sizeof acc); started = 1; continue; }
    if (bit) __fe_mul(acc, acc, base);
  }
  memcpy(r, acc, sizeof acc);
}
static void __fe_tobytes(const fe a0, unsigned char out[32]) {
  fe a; memcpy(a, a0, sizeof a);
  __fe_carry(a); __fe_carry(a);
  /* conditional subtraction of q: compute a - q, keep it if no borrow */
  fe q = {__FMASK - 18, __FMASK, __FMASK, __FMASK, __FMASK};
  uint64_t diff[5]; int64_t borrow = 0;
  for (int i = 0; i < 5; i++) {
    int64_t d = (int64_t)a[i] - (int64_t)q[i] - borrow;
    if (d < 0) { d += (int64_t)1 << 51; borrow = 1; } else borrow = 0;
    diff[i] = (uint64_t)d;
  }
  if (!borrow) memcpy(a, diff, sizeof a);
  /* pack 51-bit limbs into 32 little-endian bytes */
  uint64_t acc = 0; int bits = 0, pos = 0;
  for (int i = 0; i < 5; i++) {
    acc |= a[i] << bits; bits += 51;
    while (bits >= 8) { out[pos++] = (unsigned char)acc; acc >>= 8; bits -= 8; }
  }
  if (bits) out[pos] = (unsigned char)acc;
}
static void __fe_frombytes(fe r, const unsigned char in[32]) {
  uint64_t acc = 0; int bits = 0, pos = 0;
  for (int i = 0; i < 5; i++) {
    while (bits < 51 && pos < 32) { acc |= (uint64_t)in[pos++] << bits; bits += 8; }
    r[i] = acc & __FMASK; acc >>= 51; bits -= 51;
  }
}
static fe __ED_D, __ED_BX, __ED_BY;
static fe __ED_D2;   /* 2*d, set by __ed_init (extended-coord adds) */
static int __ed_ready = 0;
static void __ed_init(void) {
  if (__ed_ready) return;
  __ed_ready = 1;
  static const unsigned char DB[32] = {
    0xa3,0x78,0x59,0x13,0xca,0x4d,0xeb,0x75,0xab,0xd8,0x41,0x41,0x4d,0x0a,0x70,0x00,
    0x98,0xe8,0x79,0x77,0x79,0x40,0xc7,0x8c,0x73,0xfe,0x6f,0x2b,0xee,0x6c,0x03,0x52};
  static const unsigned char BXB[32] = {
    0x1a,0xd5,0x25,0x8f,0x60,0x2d,0x56,0xc9,0xb2,0xa7,0x25,0x95,0x60,0xc7,0x2c,0x69,
    0x5c,0xdc,0xd6,0xfd,0x31,0xe2,0xa4,0xc0,0xfe,0x53,0x6e,0xcd,0xd3,0x36,0x69,0x21};
  static const unsigned char BYB[32] = {
    0x58,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,
    0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66,0x66};
  __fe_frombytes(__ED_D, DB);
  __fe_frombytes(__ED_BX, BXB);
  __fe_frombytes(__ED_BY, BYB);
  __fe_add(__ED_D2, __ED_D, __ED_D);
}
static void __point_add(fe rx, fe ry, const fe x1, const fe y1, const fe x2, const fe y2) {
  fe xy, yy, t, numx, denx, numy, deny, tmp;
  __fe_mul(xy, x1, x2);
  __fe_mul(yy, y1, y2);
  __fe_mul(t, xy, yy);
  __fe_mul(t, t, __ED_D);
  __fe_mul(numx, x1, y2);
  __fe_mul(tmp, x2, y1);
  __fe_add(numx, numx, tmp);
  { fe one = {1,0,0,0,0}; __fe_add(denx, one, t); }
  __fe_add(numy, yy, xy);
  { fe one = {1,0,0,0,0}; __fe_sub(deny, one, t); }
  __fe_inv(tmp, denx); __fe_mul(rx, numx, tmp);
  __fe_inv(tmp, deny); __fe_mul(ry, numy, tmp);
}
/* Extended coordinates (X, Y, Z, T) with x = X/Z, y = Y/Z,
   T = XY/Z (Hisil et al., a = -1 formulas — the same mathematics
   as the affine __point_add above, which stays for the one-off
   addition in __ed_checkvalid). The affine double-and-add paid
   TWO field inversions per point operation (~380 inversions per
   256-bit scalar multiplication, each a 255-step exponentiation);
   the extended ladder pays none — one inversion at the very end
   converts back to affine. Signing and key generation are pure
   scalar multiplications, so this is the whole receipts-sealing
   fixed cost: measured ~35 ms per run before, sub-ms after
   (SPEED program, bench7). The arithmetic is exact field math,
   so encoded points — and therefore signatures, which are
   deterministic in (key, message) — are byte-identical. */
typedef struct { fe X, Y, Z, T; } EPoint;
static void __ext_add(EPoint *r, const EPoint *p, const EPoint *q) {
  fe A, B, C, Dd, E, F, G, H, t1, t2;
  __fe_sub(t1, p->Y, p->X); __fe_sub(t2, q->Y, q->X);
  __fe_mul(A, t1, t2);
  __fe_add(t1, p->Y, p->X); __fe_add(t2, q->Y, q->X);
  __fe_mul(B, t1, t2);
  __fe_mul(t1, p->T, q->T); __fe_mul(C, t1, __ED_D2);
  __fe_mul(t1, p->Z, q->Z); __fe_add(Dd, t1, t1);
  __fe_sub(E, B, A);
  __fe_sub(F, Dd, C);
  __fe_add(G, Dd, C);
  __fe_add(H, B, A);
  __fe_mul(r->X, E, F);
  __fe_mul(r->Y, G, H);
  __fe_mul(r->T, E, H);
  __fe_mul(r->Z, F, G);
}
static void __ext_dbl(EPoint *r, const EPoint *p) {
  fe A, B, C, Dd, E, F, G, H, t1;
  __fe_sq(A, p->X);
  __fe_sq(B, p->Y);
  __fe_sq(t1, p->Z); __fe_add(C, t1, t1);
  __fe_sub(Dd, (fe){0,0,0,0,0}, A);
  __fe_add(t1, p->X, p->Y); __fe_sq(t1, t1);
  __fe_sub(t1, t1, A); __fe_sub(E, t1, B);
  __fe_add(G, Dd, B);
  __fe_sub(F, G, C);
  __fe_sub(H, Dd, B);
  __fe_mul(r->X, E, F);
  __fe_mul(r->Y, G, H);
  __fe_mul(r->T, E, H);
  __fe_mul(r->Z, F, G);
}
static void __scalarmult(fe rx, fe ry, const fe px, const fe py,
                         const unsigned char *scalar, int nbits) {
  __ed_init();
  EPoint q;
  memcpy(q.X, (fe){0,0,0,0,0}, sizeof q.X);
  memcpy(q.Y, (fe){1,0,0,0,0}, sizeof q.Y);
  memcpy(q.Z, (fe){1,0,0,0,0}, sizeof q.Z);
  memcpy(q.T, (fe){0,0,0,0,0}, sizeof q.T);
  EPoint p;
  memcpy(p.X, px, sizeof p.X); memcpy(p.Y, py, sizeof p.Y);
  { fe one = {1,0,0,0,0}; memcpy(p.Z, one, sizeof p.Z); }
  __fe_mul(p.T, px, py);
  for (int i = nbits - 1; i >= 0; i--) {
    __ext_dbl(&q, &q);
    int bit = (scalar[i/8] >> (i%8)) & 1;
    if (bit) __ext_add(&q, &q, &p);
  }
  fe iz;
  __fe_inv(iz, q.Z);
  __fe_mul(rx, q.X, iz);
  __fe_mul(ry, q.Y, iz);
}
static void __encode_point(const fe x, const fe y, unsigned char out[32]) {
  unsigned char xb[32];
  __fe_tobytes(y, out);
  __fe_tobytes(x, xb);
  out[31] |= (xb[0] & 1) << 7;
}
/* scalars mod l (the group order), as 4 little-endian uint64 */
static const uint64_t __ED_L[4] = {0x5812631a5cf5d3edULL, 0x14def9dea2f79cd6ULL,
                                   0x0000000000000000ULL, 0x1000000000000000ULL};
static void __modl_reduce(const unsigned char in[64], uint64_t out[4]) {
  uint64_t rem[5] = {0,0,0,0,0};
  for (int i = 511; i >= 0; i--) {
    int bit = (in[i/8] >> (i%8)) & 1;
    rem[4] = (rem[4] << 1) | (rem[3] >> 63);
    rem[3] = (rem[3] << 1) | (rem[2] >> 63);
    rem[2] = (rem[2] << 1) | (rem[1] >> 63);
    rem[1] = (rem[1] << 1) | (rem[0] >> 63);
    rem[0] = (rem[0] << 1) | (uint64_t)bit;
    int ge = rem[4] > 0;
    if (!ge) {
      ge = 1;
      for (int j = 3; j >= 0; j--) {
        if (rem[j] > __ED_L[j]) break;
        if (rem[j] < __ED_L[j]) { ge = 0; break; }
      }
    }
    if (ge) {
      __int128 borrow = 0;
      for (int j = 0; j < 4; j++) {
        __int128 d = (__int128)rem[j] - __ED_L[j] - borrow;
        rem[j] = (uint64_t)d;
        borrow = d < 0 ? 1 : 0;
      }
      rem[4] -= (uint64_t)borrow;
    }
  }
  for (int j = 0; j < 4; j++) out[j] = rem[j];
}
static void __modl_mul(uint64_t r[4], const uint64_t a[4], const uint64_t b[4]) {
  uint32_t a32[8], b32[8];
  for (int i = 0; i < 4; i++) {
    a32[2*i] = (uint32_t)a[i]; a32[2*i+1] = (uint32_t)(a[i] >> 32);
    b32[2*i] = (uint32_t)b[i]; b32[2*i+1] = (uint32_t)(b[i] >> 32);
  }
  __int128 acc[16] = {0};
  for (int i = 0; i < 8; i++)
    for (int j = 0; j < 8; j++)
      acc[i+j] += (unsigned long long)a32[i] * b32[j];
  unsigned char bytes[64];
  for (int i = 0; i < 16; i++) {
    uint64_t v = (uint64_t)acc[i];
    if (i + 1 < 16) acc[i+1] += acc[i] >> 32;
    uint32_t w = (uint32_t)v;
    bytes[4*i] = (unsigned char)w; bytes[4*i+1] = (unsigned char)(w >> 8);
    bytes[4*i+2] = (unsigned char)(w >> 16); bytes[4*i+3] = (unsigned char)(w >> 24);
  }
  __modl_reduce(bytes, r);
}
static void __modl_add(uint64_t r[4], const uint64_t a[4], const uint64_t b[4]) {
  __int128 carry = 0;
  uint64_t s[4];
  for (int j = 0; j < 4; j++) {
    __int128 v = (__int128)a[j] + b[j] + carry;
    s[j] = (uint64_t)v;
    carry = v >> 64;
  }
  int ge = carry > 0;
  if (!ge) {
    ge = 1;
    for (int j = 3; j >= 0; j--) {
      if (s[j] > __ED_L[j]) break;
      if (s[j] < __ED_L[j]) { ge = 0; break; }
    }
  }
  if (ge) {
    __int128 borrow = 0;
    for (int j = 0; j < 4; j++) {
      __int128 d = (__int128)s[j] - __ED_L[j] - borrow;
      s[j] = (uint64_t)d;
      borrow = d < 0 ? 1 : 0;
    }
  }
  for (int j = 0; j < 4; j++) r[j] = s[j];
}
static void __ed_publickey(const unsigned char seed[32], unsigned char pk[32]) {
  __ed_init();
  unsigned char h[64];
  __sha512(seed, 32, h);
  h[0] &= 248; h[31] &= 63; h[31] |= 64;
  fe rx, ry;
  __scalarmult(rx, ry, __ED_BX, __ED_BY, h, 256);
  __encode_point(rx, ry, pk);
}
static void __ed_sign(const unsigned char seed[32], const unsigned char pk[32],
                      const unsigned char *msg, size_t msglen,
                      unsigned char sig[64]) {
  __ed_init();
  unsigned char h[64];
  __sha512(seed, 32, h);
  unsigned char prefix[32];
  memcpy(prefix, h + 32, 32);
  h[0] &= 248; h[31] &= 63; h[31] |= 64;
  uint64_t a[4];
  for (int j = 0; j < 4; j++) {
    uint64_t v = 0; for (int k = 0; k < 8; k++) v |= (uint64_t)h[j*8+k] << (8*k);
    a[j] = v;
  }
  unsigned char rhash[64];
  __sha512_2(prefix, 32, msg, msglen, rhash);
  fe rx, ry;
  __scalarmult(rx, ry, __ED_BX, __ED_BY, rhash, 512);
  unsigned char encR[32];
  __encode_point(rx, ry, encR);
  unsigned char khash[64];
  __sha512_3(encR, 32, pk, 32, msg, msglen, khash);
  uint64_t k[4], rmod[4], ka[4], S[4];
  __modl_reduce(khash, k);
  __modl_reduce(rhash, rmod);
  __modl_mul(ka, k, a);
  __modl_add(S, rmod, ka);
  memcpy(sig, encR, 32);
  for (int j = 0; j < 4; j++)
    for (int k2 = 0; k2 < 8; k2++)
      sig[32 + j*8 + k2] = (unsigned char)(S[j] >> (8*k2));
}

/* ---- the chain itself ---- */
static int __rc_on = 0, __rc_done = 0;
/* The output commitment (REPAIR-001): every line the print
   statement puts on stdout is accumulated here, in emission
   order (parallel-branch prints at their flush, in
   __par_flush_prints), and __seal_output (below, beside
   __receipts_finish) seals its digest as the chain's
   'output' entry — the commitment the interpreter seals, in
   the same words. Fed only while receipts are on: testimony
   is the accumulation's only reader. */
static SB __out_acc = {0};
static long __out_bytes = 0, __out_lines = 0;
static void __note_output(const char *line) {
  if (!__rc_on) return;
  sb_put(&__out_acc, line);
  sb_put(&__out_acc, "\n");
  __out_bytes += (long)strlen(line) + 1;
  __out_lines++;
}
static char __rc_chain[65] = "GENESIS";
static long __rc_count = 0;
static char __rc_out[4096];
static SB __rc_json;
static void __json_escape(SB *sb, const char *s) {
  /* Python json.dumps with ensure_ascii: the interpreter's file
     format, byte for byte. */
  sb_put(sb, "\"");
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
    else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); sb_put(sb, b); p++; }
    else if (c < 0x80) { char b[2] = {(char)c, 0}; sb_put(sb, b); p++; }
    else {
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
        snprintf(b, sizeof b, "\\u%04x\\u%04x", 0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF));
      } else {
        snprintf(b, sizeof b, "\\u%04x", cp);
      }
      sb_put(sb, b);
    }
  }
  sb_put(sb, "\"");
}
static void __eri_receipt_d(const char *kind, const char *detail,
                            const char *data) {
  if (!__rc_on) return;
  if (__par_active) { __par_buf_receipt(kind, detail, data); return; }
  SB b = {0};
  char num[24];
  snprintf(num, sizeof num, "%ld", __rc_count);
  sb_put(&b, num); sb_put(&b, "|"); sb_put(&b, kind); sb_put(&b, "|");
  sb_put(&b, detail); sb_put(&b, "|"); sb_put(&b, __rc_chain);
  if (data) { sb_put(&b, "|"); sb_put(&b, data); }
  unsigned char dig[32];
  __sha256(b.buf, b.len, dig);
  char hex[65];
  __hex(dig, 32, hex);
  if (__rc_count) sb_put(&__rc_json, ",\n");
  sb_put(&__rc_json, " {\n  \"i\": ");
  sb_put(&__rc_json, num);
  sb_put(&__rc_json, ",\n  \"kind\": ");
  __json_escape(&__rc_json, kind);
  sb_put(&__rc_json, ",\n  \"detail\": ");
  __json_escape(&__rc_json, detail);
  sb_put(&__rc_json, ",\n  \"prev\": \"");
  sb_put(&__rc_json, __rc_chain);
  sb_put(&__rc_json, "\",\n  \"hash\": \"");
  sb_put(&__rc_json, hex);
  sb_put(&__rc_json, "\"");
  if (data) {
    sb_put(&__rc_json, ",\n  \"data\": ");
    __json_escape(&__rc_json, data);
  }
  sb_put(&__rc_json, "\n }");
  strcpy(__rc_chain, hex);
  __rc_count++;
}
static void __eri_receipt(const char *kind, const char *detail) {
  __eri_receipt_d(kind, detail, NULL);
}
static int __hexval(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}
static int __read_hex_field(const char *text, const char *key,
                            unsigned char *out, size_t n) {
  const char *p = strstr(text, key);
  if (!p) return 0;
  p = strchr(p + strlen(key), '"');
  if (!p) return 0;
  p++;
  for (size_t i = 0; i < n; i++) {
    int hi = __hexval(p[2*i]), lo = __hexval(p[2*i+1]);
    if (hi < 0 || lo < 0) return 0;
    out[i] = (unsigned char)(hi * 16 + lo);
  }
  return 1;
}
static void __load_identity(unsigned char seed[32], unsigned char pk[32]) {
  const char *path = getenv("OLA_IDENTITY");
  if (!path || !*path) path = "__OLA_IDENTITY_DEFAULT__";
  FILE *f = fopen(path, "r");
  if (f) {
    char text[1024];
    size_t n = fread(text, 1, sizeof text - 1, f);
    text[n] = 0;
    fclose(f);
    if (__read_hex_field(text, "\"secret\"", seed, 32) &&
        __read_hex_field(text, "\"public\"", pk, 32))
      return;
  }
  FILE *u = fopen("/dev/urandom", "r");
  if (u) { if (fread(seed, 1, 32, u) != 32) memset(seed, 0, 32); fclose(u); }
  __ed_publickey(seed, pk);
  f = fopen(path, "w");
  if (f) {
    char sh[65], ph[65];
    __hex(seed, 32, sh); __hex(pk, 32, ph);
    fprintf(f, "{\"secret\": \"%s\", \"public\": \"%s\"}", sh, ph);
    fclose(f);
  }
}
static void __receipts_flush(void) {
  if (!__rc_on || __rc_done) return;
  __rc_done = 1;
  FILE *f = fopen(__rc_out, "w");
  if (!f) return;
  if (__rc_json.buf) fwrite(__rc_json.buf, 1, __rc_json.len, f);
  fputs("\n]", f);
  fclose(f);
  printf("⛓ %ld receipts written to %s — chain head %.16s…\n",
         __rc_count, __rc_out, __rc_chain);
  unsigned char seed[32], pk[32];
  __load_identity(seed, pk);
  unsigned char sig[64];
  __ed_sign(seed, pk, (const unsigned char *)__rc_chain,
            strlen(__rc_chain), sig);
  char pkhex[65], sighex[129];
  __hex(pk, 32, pkhex); __hex(sig, 64, sighex);
  char sigpath[4200];
  snprintf(sigpath, sizeof sigpath, "%s", __rc_out);
  char *suffix = strstr(sigpath, ".receipts.json");
  if (suffix) strcpy(suffix, ".receipts.sig.json");
  f = fopen(sigpath, "w");
  if (f) {
    fprintf(f, "{\n \"pubkey\": \"%s\",\n \"head\": \"%s\",\n "
               "\"signature\": \"%s\"\n}", pkhex, __rc_chain, sighex);
    fclose(f);
  }
  unsigned char fdig[32];
  __sha256(pk, 32, fdig);
  char fp[17];
  __hex(fdig, 8, fp);
  printf("✍ testimony signed by ola:%s\n", fp);
  fflush(stdout);
}
static void __seal_output(void) {
  /* the output commitment seals last, after every session
     close, immediately before the finish receipt — the
     interpreter's position (REPAIR-001) */
  if (!__rc_on || __rc_done) return;
  unsigned char dig[32];
  __sha256(__out_acc.buf ? __out_acc.buf : "", __out_acc.len, dig);
  char hex[65];
  __hex(dig, 32, hex);
  char detail[192];
  snprintf(detail, sizeof detail,
           "output commitment sha256=%s bytes=%ld lines=%ld",
           hex, __out_bytes, __out_lines);
  __eri_receipt("output", detail);
}
static void __receipts_finish(void) {
  if (!__rc_on || __rc_done) return;
  __seal_output();
  __eri_receipt("run", "program finished clean");
  __receipts_flush();
}
/* The authority leg (credibility program item 4): the code
   generator embeds the program's leg template (computed by
   eri3's own builder); at run time the four host ceilings are
   substituted from THIS host's environment and the entry is
   sealed as entry 0, byte-identical to the interpreter's.
   The string rendering below is Python's json.dumps
   (ensure_ascii) written out longhand. */
static const char *__genesis_template(void);
static void __gputc(SB *sb, char c) { sb_putn(sb, &c, 1); }
static void __genesis_json_str(SB *sb, const char *v) {
  __gputc(sb, '"');
  const unsigned char *u = (const unsigned char *)v;
  while (*u) {
    unsigned cp; int n;
    if (*u < 0x80) { cp = *u; n = 1; }
    else if ((*u & 0xE0) == 0xC0) { cp = *u & 0x1F; n = 2; }
    else if ((*u & 0xF0) == 0xE0) { cp = *u & 0x0F; n = 3; }
    else { cp = *u & 0x07; n = 4; }
    for (int k = 1; k < n; k++) cp = (cp << 6) | (u[k] & 0x3F);
    u += n;
    if (cp == 0x22) sb_put(sb, "\\\"");
    else if (cp == 0x5C) sb_put(sb, "\\\\");
    else if (cp == 0x0A) sb_put(sb, "\\n");
    else if (cp == 0x0D) sb_put(sb, "\\r");
    else if (cp == 0x09) sb_put(sb, "\\t");
    else if (cp == 0x08) sb_put(sb, "\\b");
    else if (cp == 0x0C) sb_put(sb, "\\f");
    else if (cp < 0x20 || cp == 0x7F) {
      char b[8]; snprintf(b, sizeof b, "\\u%04x", cp); sb_put(sb, b);
    } else if (cp <= 0x7E) __gputc(sb, (char)cp);
    else if (cp <= 0xFFFF) {
      char b[8]; snprintf(b, sizeof b, "\\u%04x", cp); sb_put(sb, b);
    } else {
      cp -= 0x10000;
      char b[16];
      snprintf(b, sizeof b, "\\u%04x\\u%04x",
               0xD800 + (int)(cp >> 10), 0xDC00 + (int)(cp & 0x3FF));
      sb_put(sb, b);
    }
  }
  __gputc(sb, '"');
}
static void __genesis_ceil_str(SB *sb, const char *name) {
  const char *v = getenv(name);
  if (!v || !*v) { sb_put(sb, "null"); return; }
  __genesis_json_str(sb, v);
}
static void __genesis_ceil_list(SB *sb, const char *name) {
  /* eri3's ceiling parse, word for word: unset or blank is
     no ceiling (null); otherwise a comma list, stripped,
     empties dropped */
  const char *raw = getenv(name);
  if (!raw) { sb_put(sb, "null"); return; }
  int blank = 1;
  for (const char *q = raw; *q; q++)
    if (!isspace((unsigned char)*q)) { blank = 0; break; }
  if (blank) { sb_put(sb, "null"); return; }
  __gputc(sb, '[');
  int first = 1;
  const char *q = raw;
  for (;;) {
    const char *comma = strchr(q, ',');
    size_t len = comma ? (size_t)(comma - q) : strlen(q);
    while (len && isspace((unsigned char)q[0])) { q++; len--; }
    while (len && isspace((unsigned char)q[len - 1])) len--;
    if (len) {
      char *item = malloc(len + 1);
      memcpy(item, q, len); item[len] = 0;
      if (!first) __gputc(sb, ',');
      __genesis_json_str(sb, item);
      free(item);
      first = 0;
    }
    if (!comma) break;
    q = comma + 1;
  }
  __gputc(sb, ']');
}
static void __seal_genesis(void) {
  const char *tpl = __genesis_template();
  if (!tpl || !*tpl) return;
  static const char *S_ROOT = "\"ERI-CEIL-HAND-ROOT\"";
  static const char *S_ALLOW = "\"ERI-CEIL-HAND-ALLOW\"";
  static const char *S_BROOT = "\"ERI-CEIL-BRIDGE-ROOT\"";
  static const char *S_BALLOW = "\"ERI-CEIL-BRIDGE-ALLOW\"";
  SB sb = {0};
  const char *q = tpl;
  while (*q) {
    if (strncmp(q, S_ROOT, strlen(S_ROOT)) == 0) {
      __genesis_ceil_str(&sb, "ERI_HAND_ROOT"); q += strlen(S_ROOT);
    } else if (strncmp(q, S_ALLOW, strlen(S_ALLOW)) == 0) {
      __genesis_ceil_list(&sb, "ERI_HAND_ALLOW"); q += strlen(S_ALLOW);
    } else if (strncmp(q, S_BROOT, strlen(S_BROOT)) == 0) {
      __genesis_ceil_str(&sb, "ERI_BRIDGE_ROOT"); q += strlen(S_BROOT);
    } else if (strncmp(q, S_BALLOW, strlen(S_BALLOW)) == 0) {
      __genesis_ceil_list(&sb, "ERI_BRIDGE_ALLOW"); q += strlen(S_BALLOW);
    } else __gputc(&sb, *q++);
  }
  __eri_receipt("genesis", sb.buf ? sb.buf : "");
  /* sb.buf is arena memory (sb_putn grows through the arena),
     never freed — the arena outlives the run */
}
static void __receipts_init(int argc, char **argv) {
  for (int i = 1; i < argc; i++)
    if (strcmp(argv[i], "--receipts") == 0) __rc_on = 1;
  if (!__rc_on) return;
  snprintf(__rc_out, sizeof __rc_out, "%s.receipts.json", argv[0]);
  sb_put(&__rc_json, "[\n");
  __seal_genesis();
  __eri_receipt("run", "program started");
}
/* ================= grants, budgets, powers, atomic, lazy (GAP G7) =====
   The deterministic powers, carried statement for statement from
   eri3: grants are runtime state (a grant inside a block is
   GRANT BROKEN, judged by codegen placement — see the 'grant'
   statement in the code generator), budgets on powers are the
   interpreter's _spend, and each power seals the interpreter's
   own receipt (kind, detail, and data where the interpreter
   binds data) so the chain head agrees entry for entry. The
   stores are the interpreter's own: OLA_COMMONS / OLA_LEDGER
   directories of signed JSON records, read back and verified
   on every derivation — a rewritten record has no voice here
   either. What is NOT here, by design: the deal book, the
   directory, fragment assembly, serve, channels, and granted
   networking — the code generator refuses those by name. */
static uint64_t __tensor_spent;  /* tentative; defined by the
   tensor block below — atomic snapshots restore it */
static double __tensor_budget;   /* tentative; defined by the
   tensor block below — the parallel partition reads it */
static int __tensor_budget_set;  /* tentative; same */

/* ---- grants & budgets ---- */
#define MAX_CAPS 24
static char __grants[MAX_CAPS][32];
static int __ngrants = 0;
static void __grant_add(const char *cap) {
  for (int i = 0; i < __ngrants; i++)
    if (!strcmp(__grants[i], cap)) return;
  if (__ngrants < MAX_CAPS) {
    snprintf(__grants[__ngrants], 32, "%s", cap);
    __ngrants++;
  }
}
static int __has_grant(const char *cap) {
  for (int i = 0; i < __ngrants; i++)
    if (!strcmp(__grants[i], cap)) return 1;
  return 0;
}
static void __need(const char *cap, const char *fname) {
  if (!__has_grant(cap)) {
    char buf[512];
    snprintf(buf, sizeof buf,
             "CAPABILITY DENIED: %s() needs 'grant %s' at the "
             "top of the program", fname, cap);
    die(buf);
  }
}
typedef struct { char cap[32]; int has_limit; double limit;
                 double spent; } PBudget;
static PBudget __pbudgets[MAX_CAPS];
static int __npbudgets = 0;
static PBudget *__budget_find(const char *cap, int create) {
  for (int i = 0; i < __npbudgets; i++)
    if (!strcmp(__pbudgets[i].cap, cap)) return &__pbudgets[i];
  if (!create || __npbudgets >= MAX_CAPS) return NULL;
  PBudget *b = &__pbudgets[__npbudgets++];
  snprintf(b->cap, 32, "%s", cap);
  b->has_limit = 0; b->limit = 0; b->spent = 0;
  return b;
}
static void __budget_declare(const char *cap, Val v) {
  if (__tag(v) != T_NUM) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "BUDGET BROKEN: 'budget %s' must be a number, got "
             "%s — a budget is a number or it is nothing",
             cap, __fmt(v));
    __decref(v);
    die(buf);
  }
  PBudget *b = __budget_find(cap, 1);
  b->limit = __num(v);
  b->has_limit = 1;
  __decref(v);
}
static void __spend(const char *cap, double amount) {
  PBudget *b = __budget_find(cap, 1);
  if (__par_active) {
    /* A charge inside a branch lands against the branch's
       PARTITION of the remaining budget (SPEC §13), in the
       interpreter's _spend words; the branch merge folds the
       branch's spending into the program's counters. */
    ParShare *sh = NULL;
    for (int i = 0; i < __par_nshares; i++)
      if (!strcmp(__par_shares[i].cap, cap)) { sh = &__par_shares[i]; break; }
    if (!sh && __par_nshares < 24) {
      sh = &__par_shares[__par_nshares++];
      snprintf(sh->cap, 32, "%s", cap);
      sh->has_share = 0; sh->share = 0; sh->limit = 0; sh->spent = 0;
    }
    if (sh) {
      sh->spent += amount;
      if (sh->has_share && sh->spent > sh->share) {
        char buf[4400];
        snprintf(buf, sizeof buf,
                 "BUDGET EXCEEDED: branch %d of a parallel block "
                 "tried to reach %s against 'budget %s %s' — its "
                 "partition of the remaining budget is %s, and an "
                 "unspent partition does not flow to sibling "
                 "branches", __par_index, __fmt_num(sh->spent), cap,
                 __fmt_num(sh->limit), __fmt_num(sh->share));
        die(buf);
      }
    }
    return;
  }
  b->spent += amount;
  if (b->has_limit && b->spent > b->limit) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "BUDGET EXCEEDED: the program declared 'budget %s "
             "%s' but tried to reach %s",
             cap, __fmt_num(b->limit), __fmt_num(b->spent));
    die(buf);
  }
}
static double __checked_amount(Val v, const char *who) {
  v = __force_keep(v);
  if (__tag(v) != T_NUM || __num(v) <= 0) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "%s REFUSED: the amount must be positive, got %s",
             who, __fmt(v));
    die(buf);
  }
  return __num(v);
}

/* ---- small file / text helpers ---- */
static int __read_errno = 0;
static char *__read_all(const char *path, size_t *out_len) {
  FILE *f = fopen(path, "rb");
  if (!f) { __read_errno = errno; return NULL; }
  size_t cap = 4096, n = 0;
  char *buf = (char *)malloc(cap);
  for (;;) {
    if (n + 2048 > cap) { cap *= 2; buf = (char *)realloc(buf, cap); }
    size_t r = fread(buf + n, 1, cap - n - 1, f);
    n += r;
    if (r == 0) break;
  }
  fclose(f);
  buf[n] = 0;
  if (out_len) *out_len = n;
  return buf;
}
static void __write_text_file(const char *path, const char *text) {
  FILE *f = fopen(path, "wb");
  if (!f) {
    int e = errno;
    char buf[4400];
    snprintf(buf, sizeof buf, "cannot write '%s': %s", path,
             strerror(e));
    die(buf);
  }
  fwrite(text, 1, strlen(text), f);
  fclose(f);
}
static const char *__vtext(Val v) {
  /* the interpreter's str() of a value, for power arguments:
     text is itself; anything else goes through fmt */
  if (__tag(v) == T_STR) return __str(v);
  return __fmt(v);
}
static size_t __ulen(const char *s) {
  size_t n = 0;
  for (const unsigned char *p = (const unsigned char *)s; *p; p++)
    if ((*p & 0xC0) != 0x80) n++;
  return n;
}
static const char *__store_dir(const char *env, const char *fallback) {
  const char *d = getenv(env);
  if (!d || !*d) d = fallback;
  mkdir(d, 0777);
  return d;
}
static const char *__commons_dir(void) {
  return __store_dir("OLA_COMMONS", "__OLA_COMMONS_DEFAULT__");
}
static const char *__ledger_dir(void) {
  return __store_dir("OLA_LEDGER", "__OLA_LEDGER_DEFAULT__");
}

/* ---- atomic (restricted to what native powers can touch) ---- */
typedef struct { char *path; int existed; char *content; } FileSnap;
typedef struct {
  FileSnap *snaps; int n, cap;
  double spent[MAX_CAPS]; int nbud;
  uint64_t tensor_spent;
} AtomicFrame;
static AtomicFrame __atomic_frames[CATCH_MAX];
static int __atomic_n = 0;
static void __atomic_note(AtomicFrame *fr, const char *path,
                          int is_new) {
  for (int i = 0; i < fr->n; i++)
    if (!strcmp(fr->snaps[i].path, path)) return;
  if (fr->n == fr->cap) {
    fr->cap = fr->cap ? fr->cap * 2 : 8;
    fr->snaps = (FileSnap *)realloc(fr->snaps,
                                    (size_t)fr->cap * sizeof(FileSnap));
  }
  FileSnap *s = &fr->snaps[fr->n++];
  s->path = __dup(path);
  if (is_new) { s->existed = 0; s->content = NULL; }
  else {
    size_t len;
    s->content = __read_all(path, &len);
    s->existed = s->content != NULL;
  }
}
static void __atomic_note_file(const char *path) {
  if (__atomic_n > 0)
    __atomic_note(&__atomic_frames[__atomic_n - 1], path, 0);
}
static void __atomic_note_new(const char *path) {
  if (__atomic_n > 0)
    __atomic_note(&__atomic_frames[__atomic_n - 1], path, 1);
}
static void __atomic_begin(void) {
  if (__atomic_n >= CATCH_MAX || __catch_n >= CATCH_MAX)
    die("atomic nested too deep for the native backend");
  AtomicFrame *fr = &__atomic_frames[__atomic_n++];
  fr->snaps = NULL; fr->n = 0; fr->cap = 0;
  fr->nbud = __npbudgets;
  for (int i = 0; i < __npbudgets; i++)
    fr->spent[i] = __pbudgets[i].spent;
  fr->tensor_spent = __tensor_spent;
  __catch_n++;
}
static void __atomic_free_frame(AtomicFrame *fr) {
  for (int i = 0; i < fr->n; i++) free(fr->snaps[i].content);
  free(fr->snaps);
  fr->snaps = NULL; fr->n = 0; fr->cap = 0;
}
static void __atomic_commit(void) {
  __catch_n--;
  AtomicFrame *fr = &__atomic_frames[--__atomic_n];
  __atomic_free_frame(fr);
  __eri_receipt("atomic", "committed");
}
static void __atomic_rollback(void) {
  __catch_n--;
  AtomicFrame *fr = &__atomic_frames[--__atomic_n];
  for (int i = 0; i < fr->nbud; i++)
    __pbudgets[i].spent = fr->spent[i];
  for (int i = fr->nbud; i < __npbudgets; i++)
    __pbudgets[i].spent = 0;
  __tensor_spent = fr->tensor_spent;
  for (int i = 0; i < fr->n; i++) {
    FileSnap *s = &fr->snaps[i];
    if (!s->existed) remove(s->path);
    else {
      FILE *f = fopen(s->path, "wb");
      if (f) { fwrite(s->content, 1, strlen(s->content), f); fclose(f); }
    }
  }
  __atomic_free_frame(fr);
  __eri_receipt("atomic",
                "rolled back — every effect in the block was undone");
}
static void __atomic_drop(int d) {
  /* a `return` leaving atomic blocks: no rollback, no receipt —
     the interpreter's rule; the frames are simply forgotten */
  while (d-- > 0 && __atomic_n > 0) {
    AtomicFrame *fr = &__atomic_frames[--__atomic_n];
    __atomic_free_frame(fr);
  }
}

/* ---- retain: the rule judgement (BETTER W1a) ----
   Testimony segmentation is a SERVING-run discipline: the
   segment manager is born only when a run serves (eri3
   _dump_receipts — "a run that never serves keeps the legacy
   form byte-for-byte, rule or no rule"). For a run that never
   serves, the whole observable content of `retain` here is
   the rule JUDGEMENT itself, judged at the statement in the
   shared words (eri3._retain_rule), plus the standing fact
   of the declaration, which such a run never acts on. Since
   item 3a a native run CAN serve; a serve reached with a
   rule in force is refused by name in __b_serve —
   segmentation itself is not carried (SPEC §12,
   D-native-completeness-3). */
static int __retain_declared = 0;   /* set by __b_retain;
  read by __b_serve (item 3a's named boundary below) */
static void __b_retain(Val segv, Val winv) {
  segv = __force_keep(segv);
  winv = __force_keep(winv);
  __retain_declared = 1;
  char buf[4400];
  if (__tag(segv) != T_NUM || __num(segv) != floor(__num(segv))
      || __num(segv) < 1) {
    snprintf(buf, sizeof buf,
             "RETAIN BROKEN: the segment size must be a whole "
             "number of entries, 1 or more, got %s", __fmt(segv));
    __decref(segv); __decref(winv);
    die(buf);
  }
  double seg = __num(segv), win = __num(winv);
  if (__tag(winv) != T_NUM || win != floor(win) || win < seg) {
    snprintf(buf, sizeof buf,
             "RETAIN BROKEN: the window (%s entries) must hold "
             "at least one whole segment (%s entries)",
             __fmt(winv), __fmt(segv));
    __decref(segv); __decref(winv);
    die(buf);
  }
  if (fmod(win, seg) != 0) {
    snprintf(buf, sizeof buf,
             "RETAIN BROKEN: the window (%s entries) must be a "
             "whole number of segments of %s — testimony is let "
             "go one whole segment at a time",
             __fmt(winv), __fmt(segv));
    __decref(segv); __decref(winv);
    die(buf);
  }
  __decref(segv); __decref(winv);
}

/* ---- parallel blocks (SPEC §13, BETTER W1a) ----
   The interpreter's declared-order discipline, carried: the
   entry receipt seals the budget partitions; each branch runs
   with receipts and prints buffered and its charges judged
   against its partition; the merge folds branch spending into
   the program counters, seals the branch's buffered receipts
   in order and holds its prints for the join; a branch fault
   merges up to and including the faulting branch, emits the
   held prints, names the branch and halts; success emits every
   print in declared order and seals the join receipt. */
static void __par_begin(int n) {
  __par_nshares = 0;
  __par_has_tensor_share = 0;
  __par_tensor_spent = 0;
  __par_nall = 0;
  SB parts = {0};
  int nparts = 0;
  for (int i = 0; i < __npbudgets; i++) {
    PBudget *b = &__pbudgets[i];
    if (!b->has_limit) continue;
    double remaining = b->limit - b->spent;
    double share = floor(remaining / n);
    if (__par_nshares < 24) {
      ParShare *sh = &__par_shares[__par_nshares++];
      snprintf(sh->cap, 32, "%s", b->cap);
      sh->has_share = 1; sh->share = share; sh->limit = b->limit;
      sh->spent = 0;
    }
    if (nparts) sb_put(&parts, ", ");
    sb_put(&parts, b->cap);
    sb_put(&parts, " ");
    sb_put(&parts, __fmt_num(share));
    sb_put(&parts, " each of ");
    sb_put(&parts, __fmt_num(remaining));
    sb_put(&parts, " remaining");
    nparts++;
  }
  if (__tensor_budget_set) {
    double remaining = __tensor_budget - (double)__tensor_spent;
    double share = floor(remaining / n);
    __par_has_tensor_share = 1;
    __par_tensor_share = share;
    __par_tensor_limit = __tensor_budget;
    if (nparts) sb_put(&parts, ", ");
    sb_put(&parts, "tensor ");
    sb_put(&parts, __fmt_num(share));
    sb_put(&parts, " each of ");
    sb_put(&parts, __fmt_num(remaining));
    sb_put(&parts, " remaining");
    nparts++;
  }
  SB detail = {0};
  { char nb[64];
    snprintf(nb, sizeof nb, "parallel block: %d branches; budget "
             "partitions: ", n);
    sb_put(&detail, nb); }
  sb_put(&detail, nparts ? parts.buf : "no budgets declared");
  __eri_receipt("parallel", detail.buf);
  __par_results = mk_list();
}
static void __par_branch_start(int idx) {
  __par_active = 1;
  __par_index = idx;
  __par_nrecs = 0;
  __par_nprints = 0;
  __par_tensor_spent = 0;
  for (int i = 0; i < __par_nshares; i++) __par_shares[i].spent = 0;
}
static void __par_branch_merge(void) {
  __par_active = 0;
  for (int i = 0; i < __par_nshares; i++) {
    ParShare *sh = &__par_shares[i];
    if (sh->spent == 0) continue;
    PBudget *b = __budget_find(sh->cap, 1);
    if (b) b->spent += sh->spent;
  }
  __tensor_spent += __par_tensor_spent;
  __par_tensor_spent = 0;
  for (int i = 0; i < __par_nrecs; i++)
    __eri_receipt_d(__par_recs[i].kind, __par_recs[i].detail,
                    __par_recs[i].data);
  __par_nrecs = 0;
  for (int i = 0; i < __par_nprints; i++) {
    if (__par_nall == __par_allcap) {
      __par_allcap = __par_allcap ? __par_allcap * 2 : 16;
      __par_allprints = (char **)realloc(
          __par_allprints, (size_t)__par_allcap * sizeof(char *));
    }
    __par_allprints[__par_nall++] = __par_prints[i];
  }
  __par_nprints = 0;
}
static void __par_flush_prints(void) {
  for (int i = 0; i < __par_nall; i++) {
    __note_output(__par_allprints[i]);
    puts(__par_allprints[i]);
  }
  __par_nall = 0;
}
static void __par_fault(int idx) {
  __par_branch_merge();
  __par_flush_prints();
  char buf[8400];
  if (strstr(__fault_msg, "parallel block"))
    snprintf(buf, sizeof buf, "%s", __fault_msg);
  else
    snprintf(buf, sizeof buf, "%s in branch %d of parallel block",
             __fault_msg, idx);
  die(buf);
}
static Val __par_finish(int n) {
  __par_flush_prints();
  char detail[128];
  snprintf(detail, sizeof detail,
           "parallel join: %d branch results collected in "
           "declared order", n);
  __eri_receipt("parallel", detail);
  return __par_results;
}
static void __par_collect(Val v) { __push_o(__par_results, v); }
static Val __par_offence(const char *msg) {
  die(msg);
  return mk_nothing();
}

/* ---- undefined names: the interpreter's dynamic judgement ----
   The interpreter resolves names at run time: reading a name
   that was never bound faults THERE, at that point in the run,
   with the chain holding exactly what the run sealed before
   it. A poison value carries that judgement into compiled
   code: the read compiles to a call that dies in the
   interpreter's words at the read's own position. */
static Val __undef(const char *name) {
  char buf[4400];
  snprintf(buf, sizeof buf, "undefined name '%s'", name);
  die(buf);
  return mk_nothing();
}

/* ---- module example failure (import, BETTER W1a) ---- */
static void __module_fail(const char *spec, const char *exname) {
  char buf[8400];
  snprintf(buf, sizeof buf,
           "MODULE REFUSED: '%s' failed its own example \"%s\" "
           "— %s", spec, exname, __fault_msg);
  die(buf);
}

/* ---- identity: the verify side of the Ed25519 port ---- */
static int __id_ready = 0;
static unsigned char __id_seed[32], __id_pk[32];
static char __id_pkhex[65];
static char __id_fp[24];
static void __id_ensure(void) {
  if (__id_ready) return;
  __id_ready = 1;
  __load_identity(__id_seed, __id_pk);
  __hex(__id_pk, 32, __id_pkhex);
  unsigned char dig[32];
  __sha256(__id_pk, 32, dig);
  char fh[17];
  __hex(dig, 8, fh);
  snprintf(__id_fp, sizeof __id_fp, "ola:%s", fh);
}
static void __fingerprint_of(const unsigned char *pk, size_t n,
                             char out[24]) {
  unsigned char dig[32];
  __sha256(pk, n, dig);
  char fh[17];
  __hex(dig, 8, fh);
  snprintf(out, 24, "ola:%s", fh);
}
static int __parse_hex(const char *s, unsigned char *out,
                       size_t maxn, size_t *outn) {
  size_t len = strlen(s);
  if (len % 2 || len / 2 > maxn) return 0;
  for (size_t i = 0; i < len / 2; i++) {
    int hi = __hexval(s[2 * i]), lo = __hexval(s[2 * i + 1]);
    if (hi < 0 || lo < 0) return 0;
    out[i] = (unsigned char)(hi * 16 + lo);
  }
  *outn = len / 2;
  return 1;
}
static void __fe_pow_bytes(fe r, const fe a,
                           const unsigned char exp[32]) {
  /* square-and-multiply over the exponent's bits, the shape of
     __fe_inv's own loop */
  fe acc = {1, 0, 0, 0, 0}, base;
  memcpy(base, a, sizeof base);
  int started = 0;
  for (int i = 254; i >= 0; i--) {
    int bit = (exp[i / 8] >> (i % 8)) & 1;
    if (!started && !bit) continue;
    if (started) __fe_sq(acc, acc);
    else { memcpy(acc, base, sizeof acc); started = 1; continue; }
    if (bit) __fe_mul(acc, acc, base);
  }
  memcpy(r, acc, sizeof acc);
}
static int __fe_is_zero(const fe a) {
  unsigned char b[32];
  __fe_tobytes(a, b);
  unsigned char acc = 0;
  for (int i = 0; i < 32; i++) acc |= b[i];
  return acc == 0;
}
static void __fe_neg(fe r, const fe a) {
  fe z = {0, 0, 0, 0, 0};
  __fe_sub(r, z, a);
}
static void __ed_decompress(fe x, fe y, const unsigned char enc[32]) {
  /* eriid._decodepoint, limb for limb: y from the low 255 bits,
     x recovered by _xrecover (the (q+3)/8 power, the sqrt(-1)
     correction, parity made even), then the sign bit judges */
  static const unsigned char EXP_P3_8[32] = {
    0xfe, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0x0f};
  static const unsigned char EXP_I[32] = {
    0xfb, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0x1f};
  __ed_init();
  unsigned char yb[32];
  memcpy(yb, enc, 32);
  int sign = (yb[31] >> 7) & 1;
  yb[31] &= 0x7F;
  __fe_frombytes(y, yb);
  fe y2, num, den, inv, xx, one = {1, 0, 0, 0, 0};
  __fe_sq(y2, y);
  __fe_sub(num, y2, one);
  __fe_mul(den, __ED_D, y2);
  __fe_add(den, den, one);
  __fe_inv(inv, den);
  __fe_mul(xx, num, inv);
  __fe_pow_bytes(x, xx, EXP_P3_8);
  fe x2, diff;
  __fe_sq(x2, x);
  __fe_sub(diff, x2, xx);
  if (!__fe_is_zero(diff)) {
    static fe SQRT_M1;
    static int sm1_ready = 0;
    if (!sm1_ready) {
      fe two = {2, 0, 0, 0, 0};
      __fe_pow_bytes(SQRT_M1, two, EXP_I);
      sm1_ready = 1;
    }
    __fe_mul(x, x, SQRT_M1);
  }
  unsigned char xb[32];
  __fe_tobytes(x, xb);
  if (xb[0] & 1) __fe_neg(x, x);
  __fe_tobytes(x, xb);
  if ((xb[0] & 1) != (unsigned)sign) __fe_neg(x, x);
}
static int __ed_checkvalid(const unsigned char sig[64],
                           const unsigned char *msg, size_t msglen,
                           const unsigned char pk[32]) {
  /* eriid.checkvalid: S < L judged, then [S]B == R + [H]A with
     H = SHA-512(R || A || M) taken at full 512 bits */
  static const unsigned char L[32] = {
    0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58,
    0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10};
  for (int i = 31; i >= 0; i--) {
    if (sig[32 + i] != L[i]) {
      if (sig[32 + i] > L[i]) return 0;
      break;
    }
    if (i == 0) return 0;  /* S == L */
  }
  fe ax, ay, rx, ry, kx, ky, sx, sy, bx, by;
  __ed_decompress(ax, ay, pk);
  __ed_decompress(rx, ry, sig);
  /* Degenerate guard, ported from eriid.degenerate_signature
     (CRYPTOGRAPHIC ASSURANCE 001 repair): refuse when A or R
     is a small-order point — [8]P == identity — before the
     equation runs. With A or R of small order the equation
     constrains to a handful of values and messages nobody
     signed can satisfy it (the identity pair satisfies it for
     every message). The all-zero pair is covered by the same
     check: its decoded points have order 4. */
  {
    static const unsigned char EIGHT[1] = {8};
    static const unsigned char IDENT[32] = {1};
    fe ox, oy;
    unsigned char enc[32];
    __scalarmult(ox, oy, ax, ay, EIGHT, 4);
    __encode_point(ox, oy, enc);
    if (memcmp(enc, IDENT, 32) == 0) return 0;
    __scalarmult(ox, oy, rx, ry, EIGHT, 4);
    __encode_point(ox, oy, enc);
    if (memcmp(enc, IDENT, 32) == 0) return 0;
  }
  unsigned char khash[64];
  __sha512_3(sig, 32, pk, 32, msg, msglen, khash);
  __scalarmult(kx, ky, ax, ay, khash, 512);
  __point_add(sx, sy, rx, ry, kx, ky);
  __scalarmult(bx, by, __ED_BX, __ED_BY, sig + 32, 256);
  unsigned char e1[32], e2[32];
  __encode_point(sx, sy, e1);
  __encode_point(bx, by, e2);
  return memcmp(e1, e2, 32) == 0;
}

/* ---- minimal JSON reading for the signed-record stores ---- */
static int __json_unescape(const char *p, char *out, size_t outcap) {
  size_t n = 0;
  while (*p && *p != '"') {
    unsigned char c = (unsigned char)*p;
    if (c == '\\') {
      p++;
      char e = *p;
      if (e == 'u') {
        unsigned cp = 0;
        for (int i = 0; i < 4; i++) {
          int hv = __hexval(p[1 + i]);
          if (hv < 0) return 0;
          cp = cp * 16 + (unsigned)hv;
        }
        p += 5;
        if (cp >= 0xD800 && cp <= 0xDBFF && p[0] == '\\' && p[1] == 'u') {
          unsigned lo = 0;
          int ok = 1;
          for (int i = 0; i < 4; i++) {
            int hv = __hexval(p[2 + i]);
            if (hv < 0) { ok = 0; break; }
            lo = lo * 16 + (unsigned)hv;
          }
          if (ok && lo >= 0xDC00 && lo <= 0xDFFF) {
            cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
            p += 6;
          }
        }
        if (cp < 0x80) { if (n + 1 < outcap) out[n++] = (char)cp; }
        else if (cp < 0x800) {
          if (n + 2 < outcap) {
            out[n++] = (char)(0xC0 | (cp >> 6));
            out[n++] = (char)(0x80 | (cp & 63));
          }
        } else if (cp < 0x10000) {
          if (n + 3 < outcap) {
            out[n++] = (char)(0xE0 | (cp >> 12));
            out[n++] = (char)(0x80 | ((cp >> 6) & 63));
            out[n++] = (char)(0x80 | (cp & 63));
          }
        } else {
          if (n + 4 < outcap) {
            out[n++] = (char)(0xF0 | (cp >> 18));
            out[n++] = (char)(0x80 | ((cp >> 12) & 63));
            out[n++] = (char)(0x80 | ((cp >> 6) & 63));
            out[n++] = (char)(0x80 | (cp & 63));
          }
        }
        continue;
      }
      char rep = e == 'n' ? '\n' : e == 't' ? '\t' : e == 'r' ? '\r'
               : e == 'b' ? '\b' : e == 'f' ? '\f' : e;
      if (n + 1 < outcap) out[n++] = rep;
      p++;
      continue;
    }
    if (n + 1 < outcap) out[n++] = (char)c;
    p++;
  }
  if (*p != '"') return 0;
  if (outcap) out[n < outcap ? n : outcap - 1] = 0;
  return 1;
}
static const char *__json_key_at(const char *text, const char *key) {
  char pat[80];
  snprintf(pat, sizeof pat, "\"%s\"", key);
  const char *p = strstr(text, pat);
  if (!p) return NULL;
  p += strlen(pat);
  while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
  if (*p != ':') return NULL;
  p++;
  while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
  return p;
}
static int __json_get_str(const char *text, const char *key,
                          char *out, size_t outcap) {
  const char *p = __json_key_at(text, key);
  if (!p || *p != '"') return 0;
  return __json_unescape(p + 1, out, outcap);
}
static int __json_get_raw(const char *text, const char *key,
                          char *out, size_t outcap) {
  const char *p = __json_key_at(text, key);
  if (!p) return 0;
  size_t n = 0;
  while (p[n] && strchr("-+0123456789.eE", p[n])) {
    if (n + 1 < outcap) out[n] = p[n];
    n++;
  }
  if (!n) return 0;
  out[n < outcap ? n : outcap - 1] = 0;
  return 1;
}
typedef struct { char **names; int n; } NameList;
static int __namecmp(const void *a, const void *b) {
  return strcmp(*(char *const *)a, *(char *const *)b);
}
static NameList __list_json(const char *dir) {
  NameList nl = {0};
  DIR *d = opendir(dir);
  if (!d) return nl;
  struct dirent *de;
  int cap = 0;
  while ((de = readdir(d)) != NULL) {
    size_t len = strlen(de->d_name);
    if (len > 5 && !strcmp(de->d_name + len - 5, ".json")) {
      if (nl.n == cap) {
        cap = cap ? cap * 2 : 16;
        nl.names = (char **)realloc(nl.names, (size_t)cap * sizeof(char *));
      }
      nl.names[nl.n++] = __dup(de->d_name);
    }
  }
  closedir(d);
  if (nl.n > 1) qsort(nl.names, (size_t)nl.n, sizeof(char *), __namecmp);
  return nl;
}

/* ---- pay: the one money verb with no store at all ---- */
static Val __b_pay(Val amt, Val to) {
  __need("money", "pay");
  double a = __checked_amount(amt, "PAY");
  __spend("money", a);
  char detail[4400];
  snprintf(detail, sizeof detail, "pay %s to %s", __fmt_num(a),
           __vtext(to));
  __decref(amt); __decref(to);
  __eri_receipt("power", detail);
  return mk_num(a);
}

/* ---- files ---- */
static Val __b_write_file(Val pathv, Val contentv) {
  __need("files", "write_file");
  char *pbuf = __dup(__vtext(pathv));
  char *tbuf = __dup(__vtext(contentv));
  __spend("files", 1);
  __decref(pathv); __decref(contentv);
  __atomic_note_file(pbuf);
  __write_text_file(pbuf, tbuf);
  char detail[4400];
  snprintf(detail, sizeof detail, "write_file %s (%zu chars)",
           pbuf, __ulen(tbuf));
  __eri_receipt_d("power", detail, tbuf);
  return mk_num((double)__ulen(tbuf));
}
static Val __b_read_file(Val pathv) {
  __need("files", "read_file");
  char *pbuf = __dup(__vtext(pathv));
  __spend("files", 1);
  __decref(pathv);
  size_t len;
  char *content = __read_all(pbuf, &len);
  if (!content) {
    char buf[4400];
    snprintf(buf, sizeof buf, "cannot read '%s': %s", pbuf,
             strerror(__read_errno));
    die(buf);
  }
  char detail[4400];
  snprintf(detail, sizeof detail, "read_file %s (%zu chars)",
           pbuf, __ulen(content));
  __eri_receipt_d("power", detail, content);
  Val r = __str_dupn(content, len);
  free(content);
  return r;
}
static Val __b_stat_file(Val pathv) {
  __need("files", "stat_file");
  if (__tag(pathv) != T_STR) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "stat_file expects a path (text), got %s", __fmt(pathv));
    __decref(pathv);
    die(buf);
  }
  char *pbuf = __dup(__str(pathv));
  __spend("files", 1);
  __decref(pathv);
  struct stat st;
  int ok = stat(pbuf, &st) == 0;
  double size = ok ? (double)st.st_size : 0;
  long long mod = ok ? (long long)st.st_mtime : 0;
  char detail[4400];
  snprintf(detail, sizeof detail, "stat_file %s -> %s bytes, "
           "modified %lld", pbuf, __fmt_num(size), mod);
  SB db = {0};
  sb_put(&db, "{\"exists\": ");
  sb_put(&db, ok ? "true" : "false");
  { char nb[48]; snprintf(nb, sizeof nb, ", \"modified\": %lld", mod);
    sb_put(&db, nb); }
  sb_put(&db, ", \"path\": ");
  __json_escape(&db, pbuf);
  sb_put(&db, ", \"size\": ");
  sb_put(&db, __fmt_num(size));
  sb_put(&db, "}");
  __eri_receipt_d("power", detail, db.buf);
  Val r = mk_rec();
  __rec_set_cstr(r, "path", __str_dupn(pbuf, strlen(pbuf)));
  __rec_set_cstr(r, "exists", mk_bool(ok));
  __rec_set_cstr(r, "size", mk_num(size));
  __rec_set_cstr(r, "modified", mk_num((double)mod));
  return r;
}

/* ---- identity verbs ---- */
static Val __b_my_key(void) {
  __id_ensure();
  return mk_str(__id_pkhex);
}
static Val __b_fingerprint(Val k) {
  const char *s = __vtext(k);
  unsigned char bytes[1024];
  size_t n = 0;
  if (!__parse_hex(s, bytes, sizeof bytes, &n)) {
    __decref(k);
    die("fingerprint expects a public key (hex)");
  }
  __decref(k);
  char fp[24];
  __fingerprint_of(bytes, n, fp);
  return mk_str(fp);
}
static Val __b_sign(Val tv) {
  __need("identity", "sign");
  char *text = __dup(__vtext(tv));
  __decref(tv);
  __id_ensure();
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)text,
            strlen(text), sig);
  char detail[4400];
  snprintf(detail, sizeof detail, "sign (%zu chars) by %s",
           __ulen(text), __id_fp);
  __eri_receipt("power", detail);
  char sighex[129];
  __hex(sig, 64, sighex);
  return mk_str(sighex);
}
static Val __b_verify_claim(Val tv, Val sv, Val kv) {
  char *text = __dup(__vtext(tv));
  char *sh = __dup(__vtext(sv));
  char *kh = __dup(__vtext(kv));
  __decref(tv); __decref(sv); __decref(kv);
  unsigned char sig[64], pk[32];
  size_t ns = 0, np = 0;
  if (!__parse_hex(sh, sig, 64, &ns) || ns != 64 ||
      !__parse_hex(kh, pk, 32, &np) || np != 32)
    return mk_bool(0);
  return mk_bool(__ed_checkvalid(sig, (const unsigned char *)text,
                                 strlen(text), pk));
}

/* ---- commons: claims in, verified claims out ---- */
static Val __b_claim(Val tv) {
  __need("identity", "claim");
  char *text = __dup(__vtext(tv));
  __decref(tv);
  __id_ensure();
  char first[512];
  { size_t n = 0, cps = 0;
    const unsigned char *p = (const unsigned char *)text;
    while (p[n] && cps < 48) {
      if ((p[n] & 0xC0) != 0x80) cps++;
      n++;
    }
    memcpy(first, text, n);
    first[n] = 0; }
  char detail[4400];
  snprintf(detail, sizeof detail, "claim published by %s: %s",
           __id_fp, first);
  size_t tlen = strlen(text);
  unsigned char *both = (unsigned char *)malloc(32 + tlen);
  memcpy(both, __id_pk, 32);
  memcpy(both + 32, text, tlen);
  unsigned char dig[32];
  __sha256(both, 32 + tlen, dig);
  free(both);
  char name[25];
  __hex(dig, 12, name);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)text, tlen, sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB jb = {0};
  sb_put(&jb, "{\n \"text\": ");
  __json_escape(&jb, text);
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  char path[4400];
  snprintf(path, sizeof path, "%s/%s.json", __commons_dir(), name);
  __write_text_file(path, jb.buf);
  __eri_receipt("power", detail);
  Val r = mk_rec();
  __rec_set_cstr(r, "text", __str_dupn(text, tlen));
  __rec_set_cstr(r, "by", mk_str(__id_fp));
  __rec_set_cstr(r, "id", mk_str(name));
  return r;
}
static Val __b_read_claims(void) {
  const char *dir = __commons_dir();
  NameList nl = __list_json(dir);
  Val out = mk_list();
  for (int i = 0; i < nl.n; i++) {
    char path[4400];
    snprintf(path, sizeof path, "%s/%s", dir, nl.names[i]);
    size_t len;
    char *text = __read_all(path, &len);
    if (!text) continue;
    size_t cap = strlen(text) + 2;
    char *ctext = __arena(cap), *pkhex = __arena(cap),
         *sigh = __arena(cap);
    int ok = __json_get_str(text, "text", ctext, cap) &&
             __json_get_str(text, "pubkey", pkhex, cap) &&
             __json_get_str(text, "sig", sigh, cap);
    free(text);
    if (!ok) continue;
    unsigned char pk[32], sig[64];
    size_t np = 0, ns = 0;
    if (!__parse_hex(pkhex, pk, 32, &np) || np != 32) continue;
    if (!__parse_hex(sigh, sig, 64, &ns) || ns != 64) continue;
    if (!__ed_checkvalid(sig, (const unsigned char *)ctext,
                         strlen(ctext), pk))
      continue;
    char fp[24];
    __fingerprint_of(pk, 32, fp);
    Val r = mk_rec();
    __rec_set_cstr(r, "text", __str_dupn(ctext, strlen(ctext)));
    __rec_set_cstr(r, "by", mk_str(fp));
    __rec_set_cstr(r, "id",
                   __str_dupn(nl.names[i], strlen(nl.names[i]) - 5));
    __push_o(out, r);
  }
  return out;
}

/* ---- discovery: signed listings, the derived directory ----
   The commons store's second record family (eri3's Discovery
   stone): a listing is a signed record in the same directory as
   claims; the directory is DERIVED from the verified records —
   highest sequence per identity wins, a withdrawal unlists —
   and every listing carries its trust standing (distinct
   verified verdict voices, the author's own excluded), derived
   from the commons' verdict records exactly as _standing_counts
   derives it. Verify-on-read throughout: a rewritten record
   has no voice. */
typedef struct {
  char *id, *pubkey, *name, *desc, *endpoint;
  char **offers; int noffers;
  long seq; int withdrawn;
} LRec;
#define MAX_LRECS 4096
static LRec __lrecs[MAX_LRECS];
static int __nlrecs = 0;
static int __json_get_strlist(const char *text, const char *key,
                               char ***out, int *nout) {
  const char *p = __json_key_at(text, key);
  if (!p || *p != '[') return 0;
  p++;
  int cap = 0;
  *out = NULL; *nout = 0;
  size_t bufcap = strlen(text) + 2;
  for (;;) {
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r'
           || *p == ',') p++;
    if (*p == ']') return 1;
    if (*p != '"') return 0;
    char *buf = __arena(bufcap);
    if (!__json_unescape(p + 1, buf, bufcap)) return 0;
    p++;
    while (*p && *p != '"') { if (*p == '\\') p++; p++; }
    if (*p != '"') return 0;
    p++;
    if (*nout == cap) {
      cap = cap ? cap * 2 : 8;
      *out = (char **)realloc(*out, (size_t)cap * sizeof(char *));
    }
    (*out)[(*nout)++] = buf;
  }
}
static int __json_get_bool(const char *text, const char *key,
                           int *out) {
  const char *p = __json_key_at(text, key);
  if (!p) return 0;
  if (!strncmp(p, "true", 4)) { *out = 1; return 1; }
  if (!strncmp(p, "false", 5)) { *out = 0; return 1; }
  return 0;
}
static void __load_verified_listings(void) {
  __nlrecs = 0;
  const char *dir = __commons_dir();
  NameList nl = __list_json(dir);
  for (int i = 0; i < nl.n && __nlrecs < MAX_LRECS; i++) {
    char path[4400];
    snprintf(path, sizeof path, "%s/%s", dir, nl.names[i]);
    size_t len;
    char *text = __read_all(path, &len);
    if (!text) continue;
    size_t cap = strlen(text) + 2;
    char *kind = __arena(64);
    if (!__json_get_str(text, "kind", kind, 64)
        || strcmp(kind, "listing")) { free(text); continue; }
    LRec *r = &__lrecs[__nlrecs];
    r->pubkey = __arena(cap); r->name = __arena(cap);
    r->desc = __arena(cap); r->endpoint = __arena(cap);
    r->id = __arena(cap);
    char *owner = __arena(cap), *sigh = __arena(cap),
         *seqraw = __arena(32);
    int ok = __json_get_str(text, "owner", owner, cap) &&
             __json_get_str(text, "name", r->name, cap) &&
             __json_get_str(text, "desc", r->desc, cap) &&
             __json_get_str(text, "endpoint", r->endpoint, cap) &&
             __json_get_str(text, "pubkey", r->pubkey, cap) &&
             __json_get_str(text, "sig", sigh, cap) &&
             __json_get_str(text, "id", r->id, cap) &&
             __json_get_raw(text, "seq", seqraw, 32) &&
             __json_get_bool(text, "withdrawn", &r->withdrawn) &&
             __json_get_strlist(text, "offers", &r->offers,
                                &r->noffers);
    free(text);
    if (!ok) continue;
    if (strcmp(owner, r->pubkey)) continue;
    /* seq must be a JSON int, 0 or more (Python: isinstance int,
       not bool) — its raw text is all digits */
    if (!*seqraw) continue;
    int digits = 1;
    for (const char *q = seqraw; *q; q++)
      if (*q < '0' || *q > '9') digits = 0;
    if (!digits) continue;
    r->seq = strtol(seqraw, NULL, 10);
    SB p = {0};
    sb_put(&p, "ola-listing-v1|");
    sb_put(&p, owner); sb_put(&p, "|");
    sb_put(&p, r->name); sb_put(&p, "|");
    for (int j = 0; j < r->noffers; j++) {
      if (j) sb_put(&p, ",");
      sb_put(&p, r->offers[j]);
    }
    sb_put(&p, "|");
    sb_put(&p, r->desc); sb_put(&p, "|");
    sb_put(&p, r->endpoint); sb_put(&p, "|");
    sb_put(&p, seqraw); sb_put(&p, "|");
    sb_put(&p, r->withdrawn ? "1" : "0");
    unsigned char dig[32];
    __sha256((const unsigned char *)p.buf, p.len, dig);
    char want[25];
    __hex(dig, 12, want);
    if (strcmp(r->id, want)) continue;
    unsigned char pk[32], sig[64];
    size_t np = 0, ns = 0;
    if (!__parse_hex(r->pubkey, pk, 32, &np) || np != 32) continue;
    if (!__parse_hex(sigh, sig, 64, &ns) || ns != 64) continue;
    if (!__ed_checkvalid(sig, (const unsigned char *)p.buf, p.len,
                         pk))
      continue;
    int dup = 0;
    for (int j = 0; j < __nlrecs; j++)
      if (!strcmp(__lrecs[j].id, r->id)) { dup = 1; break; }
    if (dup) continue;
    __nlrecs++;
  }
}
static void __standing_counts(const char *about,
                              const char *author_pkhex,
                              int *pend, int *pdisp) {
  const char *dir = __commons_dir();
  NameList nl = __list_json(dir);
  char **enders = NULL, **dispers = NULL;
  int nend = 0, ndisp = 0, cend = 0, cdisp = 0;
  *pend = 0; *pdisp = 0;
  for (int i = 0; i < nl.n; i++) {
    char path[4400];
    snprintf(path, sizeof path, "%s/%s", dir, nl.names[i]);
    size_t len;
    char *text = __read_all(path, &len);
    if (!text) continue;
    size_t cap = strlen(text) + 2;
    char *kind = __arena(64), *ab = __arena(cap),
         *note = __arena(cap), *pkhex = __arena(cap),
         *sigh = __arena(cap);
    int ok = __json_get_str(text, "kind", kind, 64) &&
             (!strcmp(kind, "endorse") || !strcmp(kind, "dispute")) &&
             __json_get_str(text, "about", ab, cap) &&
             !strcmp(ab, about) &&
             __json_get_str(text, "pubkey", pkhex, cap) &&
             __json_get_str(text, "sig", sigh, cap);
    if (ok && !__json_get_str(text, "note", note, cap))
      note[0] = 0;
    free(text);
    if (!ok) continue;
    SB p = {0};
    sb_put(&p, "ola-verdict-v1|");
    sb_put(&p, kind); sb_put(&p, "|");
    sb_put(&p, about); sb_put(&p, "|");
    sb_put(&p, note);
    unsigned char pk[32], sig[64];
    size_t np = 0, ns = 0;
    if (!__parse_hex(pkhex, pk, 32, &np) || np != 32) continue;
    if (!__parse_hex(sigh, sig, 64, &ns) || ns != 64) continue;
    if (!__ed_checkvalid(sig, (const unsigned char *)p.buf, p.len,
                         pk))
      continue;
    if (!strcmp(pkhex, author_pkhex)) continue;
    char ***set = !strcmp(kind, "endorse") ? &enders : &dispers;
    int *n = !strcmp(kind, "endorse") ? &nend : &ndisp;
    int *c = !strcmp(kind, "endorse") ? &cend : &cdisp;
    int seen = 0;
    for (int j = 0; j < *n; j++)
      if (!strcmp((*set)[j], pkhex)) { seen = 1; break; }
    if (seen) continue;
    if (*n == *c) {
      *c = *c ? *c * 2 : 8;
      *set = (char **)realloc(*set, (size_t)*c * sizeof(char *));
    }
    (*set)[(*n)++] = pkhex;
  }
  *pend = nend; *pdisp = ndisp;
}
typedef struct { LRec *r; int end, disp; } CurListing;
static int __current_listings(CurListing **out) {
  __load_verified_listings();
  CurListing *cur = NULL;
  int n = 0, cap = 0;
  for (int i = 0; i < __nlrecs; i++) {
    LRec *r = &__lrecs[i];
    int at = -1;
    for (int j = 0; j < n; j++)
      if (!strcmp(cur[j].r->pubkey, r->pubkey)) { at = j; break; }
    if (at < 0) {
      if (n == cap) {
        cap = cap ? cap * 2 : 8;
        cur = (CurListing *)realloc(cur,
                                    (size_t)cap * sizeof(CurListing));
      }
      cur[n].r = r; cur[n].end = 0; cur[n].disp = 0;
      n++;
    } else if (r->seq > cur[at].r->seq ||
               (r->seq == cur[at].r->seq
                && strcmp(r->id, cur[at].r->id) > 0)) {
      cur[at].r = r;
    }
  }
  int m = 0;
  for (int j = 0; j < n; j++) {
    if (cur[j].r->withdrawn) continue;
    __standing_counts(cur[j].r->id, cur[j].r->pubkey,
                      &cur[j].end, &cur[j].disp);
    cur[m++] = cur[j];
  }
  *out = cur;
  return m;
}
static Val __listing_val(LRec *r, int end, int disp) {
  unsigned char pk[32];
  size_t np = 0;
  __parse_hex(r->pubkey, pk, 32, &np);
  char fp[24];
  __fingerprint_of(pk, 32, fp);
  Val v = mk_rec();
  __rec_set_cstr(v, "id", mk_str(r->id));
  __rec_set_cstr(v, "key", mk_str(r->pubkey));
  __rec_set_cstr(v, "by", mk_str(fp));
  __rec_set_cstr(v, "name", mk_str(r->name));
  Val offers = mk_list();
  for (int j = 0; j < r->noffers; j++)
    __push_o(offers, mk_str(r->offers[j]));
  __rec_set_cstr(v, "offers", offers);
  __rec_set_cstr(v, "desc", mk_str(r->desc));
  __rec_set_cstr(v, "endpoint", mk_str(r->endpoint));
  __rec_set_cstr(v, "endorsements", mk_num(end));
  __rec_set_cstr(v, "disputes", mk_num(disp));
  __rec_set_cstr(v, "standing", mk_num(end - disp));
  return v;
}
static void __listing_json(SB *sb, LRec *r, int end, int disp) {
  unsigned char pk[32];
  size_t np = 0;
  __parse_hex(r->pubkey, pk, 32, &np);
  char fp[24];
  __fingerprint_of(pk, 32, fp);
  char nb[48];
  sb_put(sb, "{\"id\": ");
  __json_escape(sb, r->id);
  sb_put(sb, ", \"key\": ");
  __json_escape(sb, r->pubkey);
  sb_put(sb, ", \"by\": ");
  __json_escape(sb, fp);
  sb_put(sb, ", \"name\": ");
  __json_escape(sb, r->name);
  sb_put(sb, ", \"offers\": [");
  for (int j = 0; j < r->noffers; j++) {
    if (j) sb_put(sb, ", ");
    __json_escape(sb, r->offers[j]);
  }
  sb_put(sb, "], \"desc\": ");
  __json_escape(sb, r->desc);
  sb_put(sb, ", \"endpoint\": ");
  __json_escape(sb, r->endpoint);
  snprintf(nb, sizeof nb, ", \"endorsements\": %d", end);
  sb_put(sb, nb);
  snprintf(nb, sizeof nb, ", \"disputes\": %d", disp);
  sb_put(sb, nb);
  snprintf(nb, sizeof nb, ", \"standing\": %d}", end - disp);
  sb_put(sb, nb);
}
static char *__checked_field_text(char *s, const char *what) {
  if (strchr(s, '|')) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "LISTING REFUSED: %s may not contain '|' — a "
             "listing is one signed line of testimony, and the "
             "line must stay parseable", what);
    die(buf);
  }
  return s;
}
static char *__strip_ws(char *s) {
  while (*s == ' ' || *s == '\t' || *s == '\n' || *s == '\r'
         || *s == '\v' || *s == '\f') s++;
  size_t n = strlen(s);
  while (n && (s[n-1] == ' ' || s[n-1] == '\t' || s[n-1] == '\n'
               || s[n-1] == '\r' || s[n-1] == '\v'
               || s[n-1] == '\f'))
    s[--n] = 0;
  return s;
}
static LRec __publish_listing(const char *name, char **offers,
                              int noffers, const char *desc,
                              const char *endpoint, int withdrawn) {
  __id_ensure();
  __load_verified_listings();
  long seq = 0;
  for (int i = 0; i < __nlrecs; i++)
    if (!strcmp(__lrecs[i].pubkey, __id_pkhex)) seq++;
  SB p = {0};
  sb_put(&p, "ola-listing-v1|");
  sb_put(&p, __id_pkhex); sb_put(&p, "|");
  sb_put(&p, name); sb_put(&p, "|");
  for (int j = 0; j < noffers; j++) {
    if (j) sb_put(&p, ",");
    sb_put(&p, offers[j]);
  }
  sb_put(&p, "|");
  sb_put(&p, desc); sb_put(&p, "|");
  sb_put(&p, endpoint); sb_put(&p, "|");
  { char nb[32]; snprintf(nb, sizeof nb, "%ld", seq); sb_put(&p, nb); }
  sb_put(&p, "|");
  sb_put(&p, withdrawn ? "1" : "0");
  unsigned char dig[32];
  __sha256((const unsigned char *)p.buf, p.len, dig);
  char id[25];
  __hex(dig, 12, id);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)p.buf, p.len,
            sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB jb = {0};
  sb_put(&jb, "{\n \"kind\": \"listing\",\n \"owner\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"name\": ");
  __json_escape(&jb, name);
  sb_put(&jb, ",\n \"offers\": ");
  if (!noffers) sb_put(&jb, "[]");
  else {
    sb_put(&jb, "[\n");
    for (int j = 0; j < noffers; j++) {
      if (j) sb_put(&jb, ",\n");
      sb_put(&jb, "  ");
      __json_escape(&jb, offers[j]);
    }
    sb_put(&jb, "\n ]");
  }
  sb_put(&jb, ",\n \"desc\": ");
  __json_escape(&jb, desc);
  sb_put(&jb, ",\n \"endpoint\": ");
  __json_escape(&jb, endpoint);
  { char nb[48]; snprintf(nb, sizeof nb, ",\n \"seq\": %ld", seq);
    sb_put(&jb, nb); }
  sb_put(&jb, ",\n \"withdrawn\": ");
  sb_put(&jb, withdrawn ? "true" : "false");
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"id\": ");
  __json_escape(&jb, id);
  sb_put(&jb, ",\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  char path[4400];
  snprintf(path, sizeof path, "%s/%s.json", __commons_dir(), id);
  __write_text_file(path, jb.buf);
  LRec r;
  r.id = __dup(id); r.pubkey = __id_pkhex; r.name = __dup(name);
  r.desc = __dup(desc); r.endpoint = __dup(endpoint);
  r.offers = offers; r.noffers = noffers;
  r.seq = seq; r.withdrawn = withdrawn;
  return r;
}
static Val __b_list_service(Val namev, Val rawv, Val descv,
                            Val endv) {
  __need("identity", "list_service");
  char *name = __strip_ws(__checked_field_text(
      __dup(__vtext(namev)), "a listing name"));
  __decref(namev);
  char **tags = NULL;
  int ntags = 0, tagcap = 0;
  if (__is_seq(rawv)) rawv = __seq_materialize(rawv);
  if (__tag(rawv) == T_STR || __tag(rawv) == T_LIST) {
    int n = __tag(rawv) == T_STR ? 1 : (int)__list_len(rawv);
    for (int i = 0; i < n; i++) {
      Val item = __tag(rawv) == T_STR ? rawv
                                      : __list_items(rawv)[i];
      if (ntags == tagcap) {
        tagcap = tagcap ? tagcap * 2 : 8;
        tags = (char **)realloc(tags,
                                (size_t)tagcap * sizeof(char *));
      }
      tags[ntags++] = __dup(__vtext(item));
    }
  } else {
    __decref(rawv);
    die("list_service expects a list of offering tags (or a "
        "single tag)");
  }
  __decref(rawv);
  for (int i = 0; i < ntags; i++)
    tags[i] = __strip_ws(__checked_field_text(tags[i],
                                              "an offering tag"));
  for (int i = 0; i < ntags; i++)
    if (strchr(tags[i], ','))
      die("LISTING REFUSED: an offering tag may not contain "
          "',' — tags are how programs find each other, and "
          "the line must stay parseable");
  { int m = 0;
    for (int i = 0; i < ntags; i++)
      if (*tags[i]) tags[m++] = tags[i];
    ntags = m; }
  char *desc = __checked_field_text(__dup(__vtext(descv)),
                                    "a description");
  __decref(descv);
  char *endpoint = __checked_field_text(__dup(__vtext(endv)),
                                        "an endpoint");
  __decref(endv);
  if (!*name)
    die("LISTING REFUSED: a listing needs a name");
  if (!ntags)
    die("LISTING REFUSED: a listing needs at least one "
        "offering tag — it is how discovery finds it");
  if (!*endpoint)
    die("LISTING REFUSED: a listing needs an endpoint where "
        "the program can be reached");
  __id_ensure();
  SB detail = {0};
  sb_put(&detail, "listing published by ");
  sb_put(&detail, __id_fp);
  sb_put(&detail, ": ");
  sb_put(&detail, name);
  sb_put(&detail, " [");
  for (int i = 0; i < ntags; i++) {
    if (i) sb_put(&detail, ", ");
    sb_put(&detail, tags[i]);
  }
  sb_put(&detail, "]");
  LRec r = __publish_listing(name, tags, ntags, desc, endpoint, 0);
  int end = 0, disp = 0;
  __standing_counts(r.id, __id_pkhex, &end, &disp);
  SB data = {0};
  __listing_json(&data, &r, end, disp);
  __eri_receipt_d("power", detail.buf, data.buf);
  return __listing_val(&r, end, disp);
}
static Val __b_unlist(void) {
  __need("identity", "unlist");
  __id_ensure();
  SB detail = {0};
  sb_put(&detail, "listing withdrawn by ");
  sb_put(&detail, __id_fp);
  LRec r = __publish_listing("", NULL, 0, "", "", 1);
  SB data = {0};
  sb_put(&data, "{\"id\": ");
  __json_escape(&data, r.id);
  sb_put(&data, ", \"key\": ");
  __json_escape(&data, __id_pkhex);
  sb_put(&data, ", \"by\": ");
  __json_escape(&data, __id_fp);
  sb_put(&data, ", \"withdrawn\": true}");
  __eri_receipt_d("power", detail.buf, data.buf);
  Val v = mk_rec();
  __rec_set_cstr(v, "id", mk_str(r.id));
  __rec_set_cstr(v, "key", mk_str(__id_pkhex));
  __rec_set_cstr(v, "by", mk_str(__id_fp));
  __rec_set_cstr(v, "withdrawn", mk_bool(1));
  return v;
}
static int __cmp_discover(const void *a, const void *b) {
  const CurListing *x = (const CurListing *)a,
                   *y = (const CurListing *)b;
  int sx = x->end - x->disp, sy = y->end - y->disp;
  if (sx != sy) return sx > sy ? -1 : 1;
  int c = strcmp(x->r->name, y->r->name);
  if (c) return c;
  return strcmp(x->r->id, y->r->id);
}
static int __cmp_directory(const void *a, const void *b) {
  const CurListing *x = (const CurListing *)a,
                   *y = (const CurListing *)b;
  int c = strcmp(x->r->name, y->r->name);
  if (c) return c;
  return strcmp(x->r->id, y->r->id);
}
static Val __b_discover(Val tagv) {
  char *tag = __dup(__vtext(tagv));
  __decref(tagv);
  CurListing *cur = NULL;
  int n = __current_listings(&cur);
  CurListing *hits = NULL;
  int nh = 0, cap = 0;
  for (int i = 0; i < n; i++) {
    LRec *r = cur[i].r;
    int hit = !strcmp(tag, r->name);
    for (int j = 0; j < r->noffers && !hit; j++)
      if (!strcmp(tag, r->offers[j])) hit = 1;
    if (!hit) continue;
    if (nh == cap) {
      cap = cap ? cap * 2 : 8;
      hits = (CurListing *)realloc(hits,
                                   (size_t)cap * sizeof(CurListing));
    }
    hits[nh++] = cur[i];
  }
  if (nh > 1)
    qsort(hits, (size_t)nh, sizeof(CurListing), __cmp_discover);
  Val out = mk_list();
  for (int i = 0; i < nh; i++)
    __push_o(out, __listing_val(hits[i].r, hits[i].end,
                                hits[i].disp));
  return out;
}
static Val __b_directory(void) {
  CurListing *cur = NULL;
  int n = __current_listings(&cur);
  if (n > 1)
    qsort(cur, (size_t)n, sizeof(CurListing), __cmp_directory);
  Val out = mk_list();
  for (int i = 0; i < n; i++)
    __push_o(out, __listing_val(cur[i].r, cur[i].end, cur[i].disp));
  return out;
}

/* ---- genologos: scatter / assemble (eri3 + erigen) ----
   A program scattered into signed fragments plus a signed
   template, and reassembled from them. The cryptography is
   erigen's, carried operation for operation: HMAC-SHA256
   keystreams XORed over line fragments, decoys mixed in, the
   fragments doc signed over the canonical fragment set, the
   template signed over its manifest. The scatter's key and
   fragment ids are fresh randomness in every backend — what
   the receipts bind (paths, the source hash, the template's
   author and id) is a deterministic function of the source
   and the signer's identity, so the chains agree. */
static const char *__fragments_dir(void) {
  return __store_dir("OLA_FRAGMENTS", "__OLA_FRAGMENTS_DEFAULT__");
}
static void __rand_bytes(unsigned char *buf, size_t n) {
  FILE *f = fopen("/dev/urandom", "rb");
  if (f) {
    if (fread(buf, 1, n, f) != n) memset(buf, 0, n);
    fclose(f);
  } else memset(buf, 0, n);
}
static void __hmac_sha256(const unsigned char *key, size_t klen,
                          const unsigned char *msg, size_t mlen,
                          unsigned char out[32]) {
  unsigned char k[64];
  memset(k, 0, 64);
  if (klen > 64) __sha256(key, klen, k);
  else memcpy(k, key, klen);
  unsigned char *inner = (unsigned char *)malloc(64 + mlen);
  unsigned char ih[32];
  for (int i = 0; i < 64; i++) inner[i] = (unsigned char)(k[i] ^ 0x36);
  memcpy(inner + 64, msg, mlen);
  __sha256(inner, 64 + mlen, ih);
  free(inner);
  unsigned char outer[96];
  for (int i = 0; i < 64; i++) outer[i] = (unsigned char)(k[i] ^ 0x5c);
  memcpy(outer + 64, ih, 32);
  __sha256(outer, 96, out);
}
static void __keystream(const unsigned char key[32],
                        const char *fid, size_t n,
                        unsigned char *out) {
  size_t done = 0;
  uint32_t counter = 0;
  size_t flen = strlen(fid);
  while (done < n) {
    unsigned char *msg = (unsigned char *)malloc(flen + 4);
    memcpy(msg, fid, flen);
    msg[flen] = (unsigned char)(counter >> 24);
    msg[flen + 1] = (unsigned char)(counter >> 16);
    msg[flen + 2] = (unsigned char)(counter >> 8);
    msg[flen + 3] = (unsigned char)(counter);
    unsigned char block[32];
    __hmac_sha256(key, 32, msg, flen + 4, block);
    free(msg);
    size_t take = n - done < 32 ? n - done : 32;
    memcpy(out + done, block, take);
    done += take;
    counter++;
  }
}
static int __json_get_strmap(const char *text, const char *key,
                             char ***keys, char ***vals, int *nout) {
  const char *p = __json_key_at(text, key);
  if (!p || *p != '{') return 0;
  p++;
  int cap = 0;
  *keys = NULL; *vals = NULL; *nout = 0;
  size_t bufcap = strlen(text) + 2;
  for (;;) {
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r'
           || *p == ',') p++;
    if (*p == '}') return 1;
    if (*p != '"') return 0;
    char *kb = __arena(bufcap);
    if (!__json_unescape(p + 1, kb, bufcap)) return 0;
    p++;
    while (*p && *p != '"') { if (*p == '\\') p++; p++; }
    if (*p != '"') return 0;
    p++;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
    if (*p != ':') return 0;
    p++;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
    if (*p != '"') return 0;
    char *vb = __arena(bufcap);
    if (!__json_unescape(p + 1, vb, bufcap)) return 0;
    p++;
    while (*p && *p != '"') { if (*p == '\\') p++; p++; }
    if (*p != '"') return 0;
    p++;
    if (*nout == cap) {
      cap = cap ? cap * 2 : 16;
      *keys = (char **)realloc(*keys, (size_t)cap * sizeof(char *));
      *vals = (char **)realloc(*vals, (size_t)cap * sizeof(char *));
    }
    (*keys)[*nout] = kb;
    (*vals)[*nout] = vb;
    (*nout)++;
  }
}
static void __frag_canon(SB *sb, char **keys, char **vals, int n) {
  /* json.dumps(map, sort_keys=True) with default separators */
  int *ord = (int *)malloc((size_t)(n ? n : 1) * sizeof(int));
  for (int i = 0; i < n; i++) ord[i] = i;
  for (int i = 0; i < n; i++)
    for (int j = i + 1; j < n; j++)
      if (strcmp(keys[ord[j]], keys[ord[i]]) < 0) {
        int t = ord[i]; ord[i] = ord[j]; ord[j] = t;
      }
  sb_put(sb, "{");
  for (int i = 0; i < n; i++) {
    if (i) sb_put(sb, ", ");
    __json_escape(sb, keys[ord[i]]);
    sb_put(sb, ": ");
    __json_escape(sb, vals[ord[i]]);
  }
  sb_put(sb, "}");
  free(ord);
}
static void __fragments_name(char **keys, char **vals, int n,
                             char out[25]) {
  SB canon = {0};
  __frag_canon(&canon, keys, vals, n);
  unsigned char dig[32];
  __sha256((const unsigned char *)canon.buf, canon.len, dig);
  __hex(dig, 12, out);
}
/* The assemble core (erigen.assemble): verifies the fragments
   doc's own signature when it carries one, verifies the
   template's signature against the fragments' author key,
   unscrambles in the template's order and judges the rebuild
   against the signed source hash. On failure *err is the
   interpreter's exact word (a ValueError eri3 re-raises). */
typedef struct {
  char *author;        /* template author (default "unknown") */
  char tid[17];        /* template_id: sha256(sig)[:16] */
  int one_use;
} AsmInfo;
static unsigned char *__assemble_core(const char *fragtext,
                                      const char *tmpltext,
                                      size_t *outlen,
                                      AsmInfo *info,
                                      const char **err) {
  size_t fcap = strlen(fragtext) + 2, tcap = strlen(tmpltext) + 2;
  char **fkeys = NULL, **fvals = NULL;
  int nfrags = 0;
  char *fsig = __arena(fcap), *fsrc = __arena(fcap),
       *fpub = __arena(fcap);
  int has_sig = __json_get_str(fragtext, "sig", fsig, fcap);
  if (!__json_get_strmap(fragtext, "fragments", &fkeys, &fvals,
                         &nfrags)
      || !__json_get_str(fragtext, "source_sha256", fsrc, fcap)
      || !(__json_get_str(fragtext, "pubkey", fpub, fcap)
           || __json_get_str(fragtext, "public_key", fpub, fcap))) {
    *err = "a Genologos file is not valid JSON — it was "
           "rewritten or never scattered";
    return NULL;
  }
  unsigned char pk[32];
  size_t npk = 0;
  if (!__parse_hex(fpub, pk, 32, &npk) || npk != 32) {
    *err = "a Genologos file is not valid JSON — it was "
           "rewritten or never scattered";
    return NULL;
  }
  if (has_sig) {
    SB canon = {0};
    __frag_canon(&canon, fkeys, fvals, nfrags);
    unsigned char cdig[32];
    __sha256((const unsigned char *)canon.buf, canon.len, cdig);
    char chex[65];
    __hex(cdig, 32, chex);
    SB payload = {0};
    sb_put(&payload, "genologos-fragments|");
    sb_put(&payload, fsrc);
    sb_put(&payload, "|");
    sb_put(&payload, chex);
    unsigned char sig[64];
    size_t ns = 0;
    if (!__parse_hex(fsig, sig, 64, &ns) || ns != 64
        || !__ed_checkvalid(sig, (const unsigned char *)payload.buf,
                            payload.len, pk)) {
      *err = "ASSEMBLY REFUSED — the fragments doc's own "
             "signature does not hold; this published file was "
             "rewritten after scattering";
      return NULL;
    }
  }
  char *tkey = __arena(tcap), *tsrc = __arena(tcap),
       *tsig = __arena(tcap), *tauthor = __arena(tcap);
  char **order = NULL;
  int norder = 0;
  if (!__json_get_str(tmpltext, "key", tkey, tcap)
      || !__json_get_str(tmpltext, "source_sha256", tsrc, tcap)
      || !__json_get_str(tmpltext, "signature", tsig, tcap)
      || !__json_get_strlist(tmpltext, "order", &order, &norder)) {
    *err = "a Genologos file is not valid JSON — it was "
           "rewritten or never scattered";
    return NULL;
  }
  info->author = __json_get_str(tmpltext, "author", tauthor, tcap)
                     ? tauthor : "unknown";
  info->one_use = 0;
  __json_get_bool(tmpltext, "one_use", &info->one_use);
  unsigned char key[32];
  size_t nk = 0;
  if (!__parse_hex(tkey, key, sizeof key, &nk)) nk = 0;
  { unsigned char tsb[64];
    size_t nts = 0;
    if (__parse_hex(tsig, tsb, 64, &nts) && nts == 64) {
      unsigned char tdig[32];
      __sha256(tsb, 64, tdig);
      __hex(tdig, 8, info->tid);
    } else info->tid[0] = 0; }
  SB manifest = {0};
  sb_put(&manifest, "genologos|");
  sb_put(&manifest, tsrc);
  sb_put(&manifest, "|");
  { char nb[32]; snprintf(nb, sizeof nb, "%d", norder);
    sb_put(&manifest, nb); }
  unsigned char tsigb[64];
  size_t nts2 = 0;
  if (!__parse_hex(tsig, tsigb, 64, &nts2) || nts2 != 64
      || !__ed_checkvalid(tsigb,
                          (const unsigned char *)manifest.buf,
                          manifest.len, pk)) {
    *err = "TEMPLATE REFUSED — signature does not hold; this "
           "template was not signed by the author";
    return NULL;
  }
  unsigned char *out = NULL;
  size_t olen = 0, ocap = 0;
  for (int i = 0; i < norder; i++) {
    const char *cipher_hex = NULL;
    for (int j = 0; j < nfrags; j++)
      if (!strcmp(fkeys[j], order[i])) { cipher_hex = fvals[j]; break; }
    if (!cipher_hex) {
      SB m = {0};
      sb_put(&m, "ASSEMBLY FAILED — fragment ");
      sb_put(&m, order[i]);
      sb_put(&m, " is missing (the template may belong to a "
                 "different program)");
      *err = m.buf;
      return NULL;
    }
    size_t clen = strlen(cipher_hex) / 2;
    unsigned char *cipher = (unsigned char *)malloc(clen ? clen : 1);
    size_t nc = 0;
    __parse_hex(cipher_hex, cipher, clen, &nc);
    unsigned char *ks = (unsigned char *)malloc(clen ? clen : 1);
    __keystream(key, order[i], clen, ks);
    if (olen + clen > ocap) {
      ocap = (olen + clen) * 2 + 64;
      out = (unsigned char *)realloc(out, ocap);
    }
    for (size_t j = 0; j < clen; j++)
      out[olen + j] = (unsigned char)(cipher[j] ^ ks[j]);
    olen += clen;
    free(cipher); free(ks);
  }
  unsigned char sdig[32];
  __sha256(out, olen, sdig);
  char shex[65];
  __hex(sdig, 32, shex);
  if (strcmp(shex, tsrc)) {
    *err = "ASSEMBLY REFUSED — rebuilt program does not match "
           "the signed hash; a fragment was altered or the "
           "template belongs to another program";
    return NULL;
  }
  *outlen = olen;
  return out;
}
static Val __b_scatter(Val pathv) {
  __need("files", "scatter");
  char *path = __dup(__vtext(pathv));
  __decref(pathv);
  __spend("files", 1);
  size_t slen = 0;
  unsigned char *src = (unsigned char *)__read_all(path, &slen);
  if (!src) {
    char buf[4400];
    snprintf(buf, sizeof buf, "cannot read '%s': %s", path,
             strerror(__read_errno));
    die(buf);
  }
  unsigned char sdig[32];
  __sha256(src, slen, sdig);
  char digest[65];
  __hex(sdig, 32, digest);
  /* split into lines, Python splitlines(keepends=True): break
     at \n, \r (with \r\n one break), \v, \f, \x1c-\x1e, and
     the Unicode breaks U+0085 / U+2028 / U+2029 in UTF-8 */
  typedef struct { size_t at, len; } LineSpan;
  LineSpan *lines = NULL;
  int nlines = 0, lcap = 0;
  size_t i = 0, start = 0;
  while (i < slen) {
    size_t brk = 0;
    unsigned char c = src[i];
    if (c == '\n' || c == '\v' || c == '\f'
        || (c >= 0x1c && c <= 0x1e)) brk = 1;
    else if (c == '\r')
      brk = (i + 1 < slen && src[i + 1] == '\n') ? 2 : 1;
    else if (c == 0xC2 && i + 1 < slen && src[i + 1] == 0x85)
      brk = 2;
    else if (c == 0xE2 && i + 2 < slen && src[i + 1] == 0x80
             && (src[i + 2] == 0xA8 || src[i + 2] == 0xA9))
      brk = 3;
    if (brk) {
      if (nlines == lcap) {
        lcap = lcap ? lcap * 2 : 16;
        lines = (LineSpan *)realloc(lines,
                                    (size_t)lcap * sizeof(LineSpan));
      }
      lines[nlines].at = start;
      lines[nlines].len = i + brk - start;
      nlines++;
      i += brk;
      start = i;
    } else i++;
  }
  if (start < slen) {
    if (nlines == lcap) {
      lcap = lcap ? lcap * 2 : 16;
      lines = (LineSpan *)realloc(lines,
                                  (size_t)lcap * sizeof(LineSpan));
    }
    lines[nlines].at = start;
    lines[nlines].len = slen - start;
    nlines++;
  }
  unsigned char key[32];
  __rand_bytes(key, 32);
  int total = nlines + 12;
  char **fids = (char **)malloc((size_t)total * sizeof(char *));
  char **ciphers = (char **)malloc((size_t)total * sizeof(char *));
  char **order = (char **)malloc(
      (size_t)(nlines ? nlines : 1) * sizeof(char *));
  for (int j = 0; j < nlines; j++) {
    unsigned char rb[8];
    __rand_bytes(rb, 8);
    char fid[17];
    __hex(rb, 8, fid);
    fids[j] = __dup(fid);
    order[j] = fids[j];
    size_t ln = lines[j].len;
    unsigned char *ks = (unsigned char *)malloc(ln ? ln : 1);
    __keystream(key, fid, ln, ks);
    char *chex = (char *)malloc(ln * 2 + 1);
    for (size_t k = 0; k < ln; k++) {
      unsigned char x = (unsigned char)(src[lines[j].at + k] ^ ks[k]);
      chex[2 * k] = "0123456789abcdef"[x >> 4];
      chex[2 * k + 1] = "0123456789abcdef"[x & 15];
    }
    chex[ln * 2] = 0;
    ciphers[j] = chex;
    free(ks);
  }
  for (int j = 0; j < 12; j++) {
    unsigned char rb[8];
    __rand_bytes(rb, 8);
    char fid[17];
    __hex(rb, 8, fid);
    fids[nlines + j] = __dup(fid);
    unsigned char lb = 0;
    do { __rand_bytes(&lb, 1); } while (lb >= 240);
    size_t junklen = 8 + lb % 40;
    unsigned char *junk = (unsigned char *)malloc(junklen);
    __rand_bytes(junk, junklen);
    unsigned char *ks = (unsigned char *)malloc(junklen);
    __keystream(key, fid, junklen, ks);
    char *chex = (char *)malloc(junklen * 2 + 1);
    for (size_t k = 0; k < junklen; k++) {
      unsigned char x = (unsigned char)(junk[k] ^ ks[k]);
      chex[2 * k] = "0123456789abcdef"[x >> 4];
      chex[2 * k + 1] = "0123456789abcdef"[x & 15];
    }
    chex[junklen * 2] = 0;
    ciphers[nlines + j] = chex;
    free(junk); free(ks);
  }
  /* shuffle the published order (Fisher–Yates over rand bytes) */
  for (int j = total - 1; j > 0; j--) {
    unsigned char rb[2];
    __rand_bytes(rb, 2);
    int m = (rb[0] * 256 + rb[1]) % (j + 1);
    char *tf = fids[j]; fids[j] = fids[m]; fids[m] = tf;
    char *tc = ciphers[j]; ciphers[j] = ciphers[m]; ciphers[m] = tc;
  }
  __id_ensure();
  SB canon = {0};
  __frag_canon(&canon, fids, ciphers, total);
  unsigned char cdig[32];
  __sha256((const unsigned char *)canon.buf, canon.len, cdig);
  char chex[65];
  __hex(cdig, 32, chex);
  SB payload = {0};
  sb_put(&payload, "genologos-fragments|");
  sb_put(&payload, digest);
  sb_put(&payload, "|");
  sb_put(&payload, chex);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)payload.buf,
            payload.len, sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB manifest = {0};
  sb_put(&manifest, "genologos|");
  sb_put(&manifest, digest);
  sb_put(&manifest, "|");
  { char nb[32]; snprintf(nb, sizeof nb, "%d", nlines);
    sb_put(&manifest, nb); }
  unsigned char tsig[64];
  __ed_sign(__id_seed, __id_pk,
            (const unsigned char *)manifest.buf, manifest.len,
            tsig);
  char tsighex[129];
  __hex(tsig, 64, tsighex);
  char keyhex[65];
  __hex(key, 32, keyhex);
  /* paths: base is the source path less a trailing .ola */
  SB base = {0};
  sb_put(&base, path);
  size_t plen = strlen(path);
  if (plen > 4 && !strcmp(path + plen - 4, ".ola"))
    base.buf[plen - 4] = 0, base.len = plen - 4;
  SB fragpath = {0}, tmplpath = {0};
  sb_put(&fragpath, base.buf); sb_put(&fragpath, ".fragments.json");
  sb_put(&tmplpath, base.buf); sb_put(&tmplpath, ".template.json");
  /* the fragments doc, in json.dump(indent=1)'s shape */
  SB jb = {0};
  sb_put(&jb, "{\n \"kind\": \"ola-fragments\",\n \"version\": 1,"
              "\n \"author\": ");
  __json_escape(&jb, __id_fp);
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"source_sha256\": ");
  __json_escape(&jb, digest);
  { char nb[48]; snprintf(nb, sizeof nb, ",\n \"count\": %d",
                          nlines);
    sb_put(&jb, nb); }
  sb_put(&jb, ",\n \"fragments\": {");
  for (int j = 0; j < total; j++) {
    if (j) sb_put(&jb, ",");
    sb_put(&jb, "\n  ");
    __json_escape(&jb, fids[j]);
    sb_put(&jb, ": ");
    __json_escape(&jb, ciphers[j]);
  }
  sb_put(&jb, "\n },\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  SB tb = {0};
  sb_put(&tb, "{\n \"kind\": \"ola-template\",\n \"version\": 1,"
              "\n \"key\": ");
  __json_escape(&tb, keyhex);
  sb_put(&tb, ",\n \"order\": ");
  if (!nlines) sb_put(&tb, "[]");
  else {
    sb_put(&tb, "[\n");
    for (int j = 0; j < nlines; j++) {
      if (j) sb_put(&tb, ",\n");
      sb_put(&tb, "  ");
      __json_escape(&tb, order[j]);
    }
    sb_put(&tb, "\n ]");
  }
  sb_put(&tb, ",\n \"source_sha256\": ");
  __json_escape(&tb, digest);
  sb_put(&tb, ",\n \"signature\": ");
  __json_escape(&tb, tsighex);
  sb_put(&tb, ",\n \"author\": ");
  __json_escape(&tb, __id_fp);
  sb_put(&tb, ",\n \"one_use\": false\n}");
  __atomic_note_file(fragpath.buf);
  __atomic_note_file(tmplpath.buf);
  __write_text_file(fragpath.buf, jb.buf);
  __write_text_file(tmplpath.buf, tb.buf);
  char fname[25];
  __fragments_name(fids, ciphers, total, fname);
  char home[4400];
  snprintf(home, sizeof home, "%s/%s.json", __fragments_dir(),
           fname);
  FILE *hf = fopen(home, "r");
  if (!hf) __write_text_file(home, jb.buf);
  else fclose(hf);
  SB detail = {0};
  sb_put(&detail, "scatter ");
  sb_put(&detail, path);
  SB data = {0};
  sb_put(&data, "{\"fragments\": ");
  __json_escape(&data, fragpath.buf);
  sb_put(&data, ", \"template\": ");
  __json_escape(&data, tmplpath.buf);
  sb_put(&data, ", \"source_sha256\": ");
  __json_escape(&data, digest);
  sb_put(&data, "}");
  __eri_receipt_d("power", detail.buf, data.buf);
  Val r = mk_rec();
  __rec_set_cstr(r, "fragments",
                 __str_dupn(fragpath.buf, fragpath.len));
  __rec_set_cstr(r, "template",
                 __str_dupn(tmplpath.buf, tmplpath.len));
  __rec_set_cstr(r, "source_sha256", mk_str(digest));
  return r;
}
static Val __b_assemble(Val fragv, Val tmplv) {
  __need("files", "assemble");
  __need("identity", "assemble");
  char *fragpath = __dup(__vtext(fragv));
  char *tmplpath = __dup(__vtext(tmplv));
  __decref(fragv); __decref(tmplv);
  __spend("files", 1);
  size_t fl = 0, tl = 0;
  char *fragtext = __read_all(fragpath, &fl);
  if (!fragtext) {
    char buf[4400];
    snprintf(buf, sizeof buf, "cannot read a Genologos file: %s",
             strerror(__read_errno));
    die(buf);
  }
  char *tmpltext = __read_all(tmplpath, &tl);
  if (!tmpltext) {
    char buf[4400];
    snprintf(buf, sizeof buf, "cannot read a Genologos file: %s",
             strerror(__read_errno));
    die(buf);
  }
  AsmInfo info;
  const char *err = NULL;
  size_t olen = 0;
  unsigned char *source = __assemble_core(fragtext, tmpltext,
                                          &olen, &info, &err);
  if (!source) die(err);
  char *text = __dupn((const char *)source, olen);
  SB detail = {0};
  sb_put(&detail, "assemble ");
  sb_put(&detail, fragpath);
  sb_put(&detail, " via template ");
  sb_put(&detail, info.author);
  sb_put(&detail, "#");
  sb_put(&detail, info.tid);
  SB data = {0};
  sb_put(&data, "{\"template\": ");
  __json_escape(&data, info.tid);
  sb_put(&data, ", \"author\": ");
  __json_escape(&data, info.author);
  sb_put(&data, ", \"source\": ");
  __json_escape(&data, text);
  sb_put(&data, "}");
  __eri_receipt_d("power", detail.buf, data.buf);
  if (info.one_use) {
    __atomic_note_file(tmplpath);
    remove(tmplpath);
  }
  return __str_dupn(text, strlen(text));
}

static double __balance_of(const char *pkhex);  /* ledger section */
/* ---- the Deal: signed offers, derived state, escrow ----
   eri3's contract-as-testimony, carried whole: offers and
   acts are signed records in the ledger store; state is
   DERIVED from the verified record set (never stored), the
   Clock judges acts by their signed stamps, a template
   delivery settles by derivation from fragments, and balances
   hold standing escrow out of the offerer's spendable total.
   Payload versions v1/v2/v3, the id-is-the-payload-hash rule
   and verify-on-read are the interpreter's own. Numbers inside
   payloads and receipt data are Python's str()/json form of
   the stored number (__py_float_str), NOT the canonical Eri
   formatter — the interpreter builds those strings with
   f-strings and json.dumps over the parsed values. */
static long __now_secs(void) {
  const char *v = getenv("OLA_NOW");
  if (v && *v) {
    char *end = NULL;
    double d = strtod(v, &end);
    if (end != v) return (long)d;
  }
  return (long)time(NULL);
}
static void __py_float_str(double d, char *out, size_t cap) {
  /* CPython repr(float): shortest round-trip digits, fixed
     for 1e-4 <= |x| < 1e16, scientific outside, the exponent
     signed and padded to two digits, a trailing .0 on an
     integral value in fixed range */
  if (isnan(d)) { snprintf(out, cap, "nan"); return; }
  if (isinf(d)) { snprintf(out, cap, "%s", d > 0 ? "inf" : "-inf"); return; }
  if (d == 0) { snprintf(out, cap, "%s", signbit(d) ? "-0.0" : "0.0"); return; }
  char ebuf[64], digits[24];
  int nd = 0, exp10 = 0;
  for (int p = 1; p <= 17; p++) {
    snprintf(ebuf, sizeof ebuf, "%.*e", p - 1, d);
    if (strtod(ebuf, NULL) == d) break;
  }
  { const char *s = ebuf;
    if (*s == '-' || *s == '+') s++;
    for (; *s && *s != 'e' && *s != 'E'; s++)
      if (*s != '.') digits[nd++] = *s;
    digits[nd] = 0;
    exp10 = (int)strtol(strchr(ebuf, 'e') + 1, NULL, 10); }
  while (nd > 1 && digits[nd - 1] == '0') digits[--nd] = 0;
  int decpt = exp10 + 1;
  SB sb = {0};
  if (d < 0) sb_put(&sb, "-");
  if (decpt <= -4 || decpt > 16) {
    char first[2] = {digits[0], 0};
    sb_put(&sb, first);
    if (nd > 1) {
      sb_put(&sb, ".");
      char *rest = __dupn(digits + 1, (size_t)(nd - 1));
      sb_put(&sb, rest);
    }
    char eb[16];
    snprintf(eb, sizeof eb, "e%+03d", exp10);
    sb_put(&sb, eb);
  } else if (decpt <= 0) {
    sb_put(&sb, "0.");
    for (int i = 0; i < -decpt; i++) sb_put(&sb, "0");
    sb_put(&sb, digits);
  } else if (decpt >= nd) {
    sb_put(&sb, digits);
    for (int i = 0; i < decpt - nd; i++) sb_put(&sb, "0");
    sb_put(&sb, ".0");
  } else {
    char *head = __dupn(digits, (size_t)decpt);
    sb_put(&sb, head);
    sb_put(&sb, ".");
    sb_put(&sb, digits + decpt);
  }
  snprintf(out, cap, "%s", sb.buf ? sb.buf : "");
}
static void __py_num_str(const char *raw, char *out, size_t cap) {
  /* the stored number as Python str() of its parsed value:
     an int's raw text is already that; a float goes through
     repr */
  if (!strchr(raw, '.') && !strchr(raw, 'e') && !strchr(raw, 'E')) {
    snprintf(out, cap, "%s", raw);
    return;
  }
  __py_float_str(strtod(raw, NULL), out, cap);
}
static int __parse_expect(const char *expect, char *name,
                          char *digest) {
  /* 'genologos:<24 hex>:<64 hex>' or not an expect at all */
  if (strncmp(expect, "genologos:", 10)) return 0;
  const char *rest = expect + 10;
  const char *colon = strchr(rest, ':');
  if (!colon || colon - rest != 24) return 0;
  if (strlen(colon + 1) != 64) return 0;
  for (int i = 0; i < 24; i++)
    if (__hexval(rest[i]) < 0) return 0;
  for (int i = 0; i < 64; i++)
    if (__hexval(colon[1 + i]) < 0) return 0;
  memcpy(name, rest, 24); name[24] = 0;
  memcpy(digest, colon + 1, 65);
  return 1;
}
typedef struct {
  char *kind, *from, *to, *amount_raw, *seq_raw, *terms, *expect,
       *deadline_raw, *at_raw, *deal, *note, *pubkey, *id;
  double amount;
  int has_deadline, has_at;
} DRec;
#define MAX_DRECS 4096
static DRec __drecs[MAX_DRECS];
static int __ndrecs = 0;
static const char *const DEAL_KINDS_N[5] = {
  "deal_offer", "deal_accept", "deal_deliver", "deal_release",
  "deal_refund"};
static void __deal_payload(SB *p, DRec *r) {
  char nb[512];
  if (!strcmp(r->kind, "deal_offer")) {
    if (r->has_deadline) {
      __py_num_str(r->deadline_raw, nb, sizeof nb);
      char at[512];
      __py_num_str(r->at_raw, at, sizeof at);
      char amt[512];
      __py_num_str(r->amount_raw, amt, sizeof amt);
      sb_put(p, "ola-deal-v3|offer|");
      sb_put(p, r->from); sb_put(p, "|");
      sb_put(p, r->to); sb_put(p, "|");
      sb_put(p, amt); sb_put(p, "|");
      sb_put(p, r->seq_raw); sb_put(p, "|");
      sb_put(p, r->terms); sb_put(p, "|");
      sb_put(p, r->expect ? r->expect : ""); sb_put(p, "|");
      sb_put(p, nb); sb_put(p, "|");
      sb_put(p, at);
    } else if (r->expect && *r->expect) {
      char amt[512];
      __py_num_str(r->amount_raw, amt, sizeof amt);
      sb_put(p, "ola-deal-v2|offer|");
      sb_put(p, r->from); sb_put(p, "|");
      sb_put(p, r->to); sb_put(p, "|");
      sb_put(p, amt); sb_put(p, "|");
      sb_put(p, r->seq_raw); sb_put(p, "|");
      sb_put(p, r->terms); sb_put(p, "|");
      sb_put(p, r->expect);
    } else {
      char amt[512];
      __py_num_str(r->amount_raw, amt, sizeof amt);
      sb_put(p, "ola-deal-v1|offer|");
      sb_put(p, r->from); sb_put(p, "|");
      sb_put(p, r->to); sb_put(p, "|");
      sb_put(p, amt); sb_put(p, "|");
      sb_put(p, r->seq_raw); sb_put(p, "|");
      sb_put(p, r->terms);
    }
    return;
  }
  const char *act = r->kind + 5;
  if (r->has_at) {
    char at[512];
    __py_num_str(r->at_raw, at, sizeof at);
    sb_put(p, "ola-deal-v2|");
    sb_put(p, act); sb_put(p, "|");
    sb_put(p, r->deal); sb_put(p, "|");
    sb_put(p, r->from); sb_put(p, "|");
    sb_put(p, r->seq_raw); sb_put(p, "|");
    sb_put(p, r->note ? r->note : ""); sb_put(p, "|");
    sb_put(p, at);
  } else {
    sb_put(p, "ola-deal-v1|");
    sb_put(p, act); sb_put(p, "|");
    sb_put(p, r->deal); sb_put(p, "|");
    sb_put(p, r->from); sb_put(p, "|");
    sb_put(p, r->seq_raw); sb_put(p, "|");
    sb_put(p, r->note ? r->note : "");
  }
}
static int __raw_is_int(const char *raw) {
  if (!*raw) return 0;
  for (const char *q = raw; *q; q++)
    if (*q < '0' || *q > '9') return 0;
  return 1;
}
static int __raw_is_number(const char *text, const char *key,
                           char *out, size_t cap, int *present) {
  const char *p = __json_key_at(text, key);
  *present = p != NULL;
  if (!p) return 0;
  if (*p == 'n') { *present = 2; return 0; }  /* JSON null */
  size_t n = 0;
  while (p[n] && strchr("-+0123456789.eE", p[n])) {
    if (n + 1 < cap) out[n] = p[n];
    n++;
  }
  if (!n) return 0;
  out[n < cap ? n : cap - 1] = 0;
  return 1;
}
static void __load_deal_records(void) {
  __ndrecs = 0;
  const char *dir = __ledger_dir();
  NameList nl = __list_json(dir);
  for (int i = 0; i < nl.n && __ndrecs < MAX_DRECS; i++) {
    char path[4400];
    snprintf(path, sizeof path, "%s/%s", dir, nl.names[i]);
    size_t len;
    char *text = __read_all(path, &len);
    if (!text) continue;
    size_t cap = strlen(text) + 2;
    char *kind = __arena(64);
    if (!__json_get_str(text, "kind", kind, 64)) { free(text); continue; }
    if (!strcmp(kind, "deal_expire") || !strcmp(kind, "deal_dispute")
        || !strcmp(kind, "deal_resolve")) {
      /* The Deal's exit (SPEC §21) is not in the native
         kernel: a ledger holding exit records must refuse
         BY NAME here rather than derive the deal without
         its dispute — a native release over a frozen
         escrow is the one outcome this refusal exists to
         prevent. The interpreter and JS derive it whole. */
      free(text);
      die("DEAL REFUSED: the native deal book does not carry "
          "the Deal's exit (SPEC §21) — this ledger holds an "
          "exit record (deal_expire, deal_dispute or "
          "deal_resolve), and deriving the deal without its "
          "exit could move frozen escrow; the interpreter "
          "and the JS compiler carry the exit whole");
    }
    int is_deal = 0;
    for (int k = 0; k < 5; k++)
      if (!strcmp(kind, DEAL_KINDS_N[k])) is_deal = 1;
    if (!is_deal) { free(text); continue; }
    DRec *r = &__drecs[__ndrecs];
    memset(r, 0, sizeof *r);
    r->kind = kind;
    r->from = __arena(cap); r->pubkey = __arena(cap);
    r->id = __arena(cap); r->seq_raw = __arena(32);
    char *sigh = __arena(cap);
    int ok = __json_get_str(text, "from", r->from, cap) &&
             __json_get_str(text, "pubkey", r->pubkey, cap) &&
             __json_get_str(text, "sig", sigh, cap) &&
             __json_get_str(text, "id", r->id, cap) &&
             __json_get_raw(text, "seq", r->seq_raw, 32);
    if (!ok) { free(text); continue; }
    if (strcmp(r->from, r->pubkey)) { free(text); continue; }
    if (!__raw_is_int(r->seq_raw)) { free(text); continue; }
    int present = 0;
    if (!strcmp(kind, "deal_offer")) {
      if (__json_key_at(text, "resolve")) {
        /* A ruled offer (§21.2): the native kernel carries
           unruled offers whole and refuses the ruled form
           BY NAME, here at the book, so no native derivation
           can silently drop the rule. */
        free(text);
        die("DEAL REFUSED: the native deal book does not "
            "carry ruled offers (the resolve rule, SPEC "
            "§21) — this ledger holds an offer that names "
            "one; the interpreter and the JS compiler carry "
            "ruled offers whole");
      }
      r->to = __arena(cap); r->terms = __arena(cap);
      r->amount_raw = __arena(64);
      r->expect = __arena(cap); r->expect[0] = 0;
      r->deadline_raw = __arena(64); r->at_raw = __arena(64);
      ok = __json_get_str(text, "to", r->to, cap) &&
           __json_get_str(text, "terms", r->terms, cap) &&
           __json_get_raw(text, "amount", r->amount_raw, 64);
      if (!ok) { free(text); continue; }
      if (__json_key_at(text, "expect")
          && !__json_get_str(text, "expect", r->expect, cap)) {
        free(text); continue;
      }
      int dp = 0, ap = 0;
      int dnum = __raw_is_number(text, "deadline", r->deadline_raw,
                                  64, &dp);
      int anum = __raw_is_number(text, "at", r->at_raw, 64, &ap);
      if (dp == 1 && !dnum) { free(text); continue; }
      if (dp == 1) {
        /* a clocked offer must carry a sane deadline and the
           signing stamp its v3 payload signs over */
        if (strtod(r->deadline_raw, NULL) <= 0) { free(text); continue; }
        if (ap != 1 || !anum || strtod(r->at_raw, NULL) < 0) {
          free(text); continue;
        }
        r->has_deadline = 1; r->has_at = 1;
      }
      unsigned char to_pk[32];
      size_t nto = 0;
      if (!__parse_hex(r->to, to_pk, 32, &nto) || nto != 32) {
        free(text); continue;
      }
      if (!strcmp(r->to, r->from)) { free(text); continue; }
      r->amount = strtod(r->amount_raw, NULL);
      if (!(r->amount > 0)) { free(text); continue; }
      if (*r->expect) {
        char nm[25], dg[65];
        if (!__parse_expect(r->expect, nm, dg)) {
          free(text); continue;
        }
      }
    } else {
      r->deal = __arena(cap); r->note = __arena(cap);
      r->at_raw = __arena(64);
      ok = __json_get_str(text, "deal", r->deal, cap);
      if (!ok) { free(text); continue; }
      if (__json_key_at(text, "note")) {
        if (!__json_get_str(text, "note", r->note, cap)) {
          free(text); continue;
        }
      } else r->note[0] = 0;
      int ap = 0;
      int anum = __raw_is_number(text, "at", r->at_raw, 64, &ap);
      if (ap == 1) {
        if (!anum || strtod(r->at_raw, NULL) < 0) {
          free(text); continue;
        }
        r->has_at = 1;
      }
    }
    free(text);
    SB p = {0};
    __deal_payload(&p, r);
    unsigned char dig[32];
    __sha256((const unsigned char *)p.buf, p.len, dig);
    char want[25];
    __hex(dig, 12, want);
    if (strcmp(r->id, want)) continue;
    unsigned char pk[32], sig[64];
    size_t np = 0, ns = 0;
    if (!__parse_hex(r->pubkey, pk, 32, &np) || np != 32) continue;
    if (!__parse_hex(sigh, sig, 64, &ns) || ns != 64) continue;
    if (!__ed_checkvalid(sig, (const unsigned char *)p.buf, p.len,
                         pk))
      continue;
    int dup = 0;
    for (int j = 0; j < __ndrecs; j++)
      if (!strcmp(__drecs[j].id, r->id)) { dup = 1; break; }
    if (dup) continue;
    __ndrecs++;
  }
}
typedef struct {
  DRec *offer;
  DRec **deliveries; int ndel;
  char state[16];
  const char *note;
} DDeal;
#define MAX_DDEALS 1024
static DDeal __book[MAX_DDEALS];
static int __nbook = 0;
static int __template_settles(DRec *offer, DRec **deliveries,
                              int ndel) {
  char name[25], digest[65];
  if (!offer->expect || !__parse_expect(offer->expect, name,
                                        digest))
    return 0;
  if (!ndel) return 0;
  char path[4400];
  snprintf(path, sizeof path, "%s/%s.json", __fragments_dir(),
           name);
  size_t len = 0;
  char *fragtext = __read_all(path, &len);
  if (!fragtext) return 0;
  size_t cap = strlen(fragtext) + 2;
  char *fpub = __arena(cap);
  if (!__json_get_str(fragtext, "pubkey", fpub, cap)
      || strcmp(fpub, offer->to)) { free(fragtext); return 0; }
  char **fkeys = NULL, **fvals = NULL;
  int nf = 0;
  if (!__json_get_strmap(fragtext, "fragments", &fkeys, &fvals,
                         &nf)) { free(fragtext); return 0; }
  char fname[25];
  __fragments_name(fkeys, fvals, nf, fname);
  if (strcmp(fname, name)) { free(fragtext); return 0; }
  for (int i = 0; i < ndel; i++) {
    const char *note = deliveries[i]->note;
    if (!note || strncmp(note, "genologos-template:", 19)) continue;
    AsmInfo info;
    const char *err = NULL;
    size_t olen = 0;
    unsigned char *source = __assemble_core(fragtext, note + 19,
                                            &olen, &info, &err);
    if (!source) continue;
    unsigned char dig[32];
    __sha256(source, olen, dig);
    char shex[65];
    __hex(dig, 32, shex);
    free(source);
    if (!strcmp(shex, digest)) { free(fragtext); return 1; }
  }
  free(fragtext);
  return 0;
}
static void __deal_book(void) {
  __load_deal_records();
  __nbook = 0;
  long now = __now_secs();
  for (int i = 0; i < __ndrecs && __nbook < MAX_DDEALS; i++) {
    DRec *offer = &__drecs[i];
    if (strcmp(offer->kind, "deal_offer")) continue;
    DDeal *d = &__book[__nbook];
    d->offer = offer;
    d->deliveries = NULL; d->ndel = 0;
    int nacc = 0, ndel_all = 0, nrel = 0, nref = 0;
    DRec **del_all = NULL;
    int capd = 0;
    for (int j = 0; j < __ndrecs; j++) {
      DRec *a = &__drecs[j];
      if (!strcmp(a->kind, "deal_offer")) continue;
      if (strcmp(a->deal, offer->id)) continue;
      int in_time = a->has_at && offer->has_deadline
          ? strtod(a->at_raw, NULL) <= strtod(offer->deadline_raw,
                                              NULL)
          : 1;
      if (!strcmp(a->kind, "deal_accept")
          && !strcmp(a->from, offer->to)) {
        if (!offer->has_deadline || in_time) nacc++;
      } else if (!strcmp(a->kind, "deal_deliver")
                 && !strcmp(a->from, offer->to)) {
        if (ndel_all == capd) {
          capd = capd ? capd * 2 : 4;
          del_all = (DRec **)realloc(del_all,
                                     (size_t)capd * sizeof(DRec *));
        }
        del_all[ndel_all++] = a;
      } else if (!strcmp(a->kind, "deal_release")
                 && !strcmp(a->from, offer->from)) {
        nrel++;
      } else if (!strcmp(a->kind, "deal_refund")
                 && !strcmp(a->from, offer->from)) {
        nref++;
      }
    }
    int accepted = nacc > 0;
    /* deliveries count only once accepted, and — under a
       deadline — only when stamped in time */
    if (accepted) {
      for (int j = 0; j < ndel_all; j++) {
        DRec *a = del_all[j];
        if (offer->has_deadline
            && !(a->has_at
                 && strtod(a->at_raw, NULL)
                        <= strtod(offer->deadline_raw, NULL)))
          continue;
        d->deliveries = (DRec **)realloc(
            d->deliveries, (size_t)(d->ndel + 1) * sizeof(DRec *));
        d->deliveries[d->ndel++] = a;
      }
    }
    int released = (nrel > 0 && d->ndel > 0)
        || __template_settles(offer, d->deliveries, d->ndel);
    int refunded = nref > 0 && !accepted;
    int expired = offer->has_deadline
        && now > strtod(offer->deadline_raw, NULL)
        && !released && !refunded && d->ndel == 0;
    if (released) snprintf(d->state, 16, "released");
    else if (refunded) snprintf(d->state, 16, "refunded");
    else if (expired) snprintf(d->state, 16, "expired");
    else if (d->ndel) snprintf(d->state, 16, "delivered");
    else if (accepted) snprintf(d->state, 16, "accepted");
    else snprintf(d->state, 16, "offered");
    d->note = "";
    if (d->ndel) {
      DRec *first = d->deliveries[0];
      for (int j = 1; j < d->ndel; j++)
        if (strcmp(d->deliveries[j]->id, first->id) < 0)
          first = d->deliveries[j];
      d->note = first->note;
    }
    __nbook++;
  }
}
static DDeal *__book_find(const char *deal_id) {
  for (int i = 0; i < __nbook; i++)
    if (!strcmp(__book[i].offer->id, deal_id)) return &__book[i];
  return NULL;
}
static double __deal_escrow_delta(const char *pkhex) {
  __deal_book();
  double delta = 0;
  for (int i = 0; i < __nbook; i++) {
    DDeal *d = &__book[i];
    if (!strcmp(d->state, "refunded")
        || !strcmp(d->state, "expired"))
      continue;
    if (!strcmp(d->offer->from, pkhex)) delta -= d->offer->amount;
    if (!strcmp(d->state, "released")
        && !strcmp(d->offer->to, pkhex))
      delta += d->offer->amount;
  }
  return delta;
}
static void __deal_status_json(SB *sb, const char *deal_id,
                               DDeal *d) {
  DRec *o = d->offer;
  unsigned char pk[32];
  size_t np = 0;
  char fp_from[24], fp_to[24], amt[512];
  __parse_hex(o->from, pk, 32, &np);
  __fingerprint_of(pk, 32, fp_from);
  __parse_hex(o->to, pk, 32, &np);
  __fingerprint_of(pk, 32, fp_to);
  __py_num_str(o->amount_raw, amt, sizeof amt);
  sb_put(sb, "{\"id\": ");
  __json_escape(sb, deal_id);
  sb_put(sb, ", \"state\": ");
  __json_escape(sb, d->state);
  sb_put(sb, ", \"amount\": ");
  sb_put(sb, amt);
  sb_put(sb, ", \"terms\": ");
  __json_escape(sb, o->terms);
  sb_put(sb, ", \"from\": ");
  __json_escape(sb, fp_from);
  sb_put(sb, ", \"to\": ");
  __json_escape(sb, fp_to);
  sb_put(sb, ", \"expect\": ");
  __json_escape(sb, o->expect ? o->expect : "");
  sb_put(sb, ", \"note\": ");
  __json_escape(sb, d->note);
  if (o->has_deadline) {
    char dl[512];
    __py_num_str(o->deadline_raw, dl, sizeof dl);
    sb_put(sb, ", \"deadline\": ");
    sb_put(sb, dl);
  }
  sb_put(sb, "}");
}
static Val __deal_status_val(const char *deal_id, DDeal *d) {
  DRec *o = d->offer;
  unsigned char pk[32];
  size_t np = 0;
  char fp_from[24], fp_to[24];
  __parse_hex(o->from, pk, 32, &np);
  __fingerprint_of(pk, 32, fp_from);
  __parse_hex(o->to, pk, 32, &np);
  __fingerprint_of(pk, 32, fp_to);
  Val v = mk_rec();
  __rec_set_cstr(v, "id", mk_str(deal_id));
  __rec_set_cstr(v, "state", mk_str(d->state));
  __rec_set_cstr(v, "amount", mk_num(o->amount));
  __rec_set_cstr(v, "terms", mk_str(o->terms));
  __rec_set_cstr(v, "from", mk_str(fp_from));
  __rec_set_cstr(v, "to", mk_str(fp_to));
  __rec_set_cstr(v, "expect", mk_str(o->expect ? o->expect : ""));
  __rec_set_cstr(v, "note", mk_str(d->note));
  if (o->has_deadline)
    __rec_set_cstr(v, "deadline",
                   mk_num(strtod(o->deadline_raw, NULL)));
  return v;
}
static char *__first_cps(const char *s, int n) {
  /* the first n code points of s (Python's [:n] on a str) */
  size_t len = 0;
  int cps = 0;
  const unsigned char *p = (const unsigned char *)s;
  while (p[len] && cps < n) {
    if ((p[len] & 0xC0) != 0x80) cps++;
    len++;
  }
  return __dupn(s, len);
}
static void __write_deal_record(SB *jb, const char *id) {
  char path[4400];
  snprintf(path, sizeof path, "%s/%s.json", __ledger_dir(), id);
  __atomic_note_new(path);
  __write_text_file(path, jb->buf);
}
static Val __b_deal_offer(int nargs, Val tov, Val amtv, Val termsv,
                          Val expectv, Val deadv) {
  __need("money", "deal_offer");
  __need("identity", "deal_offer");
  char *tohex = __dup(__vtext(tov));
  __decref(tov);
  unsigned char to_pk[32];
  size_t nto = 0;
  if (!__parse_hex(tohex, to_pk, 32, &nto) || nto != 32) {
    __decref(amtv);
    die("deal_offer expects a public key (hex)");
  }
  double amount = __checked_amount(amtv, "DEAL");
  __decref(amtv);
  char *terms = nargs > 2 ? __dup(__vtext(termsv)) : __dup("");
  if (nargs > 2) __decref(termsv);
  char *expect = nargs > 3 ? __dup(__vtext(expectv)) : __dup("");
  if (nargs > 3) __decref(expectv);
  long deadline = 0;
  int has_deadline = 0;
  if (nargs > 4) {
    Val dv = __force_keep(deadv);
    if (__tag(dv) != T_NUM || __num(dv) <= 0
        || __num(dv) != floor(__num(dv))) {
      char buf[4400];
      snprintf(buf, sizeof buf,
               "DEAL REFUSED: a deadline must be a whole number "
               "of epoch seconds (see now()), got %s", __fmt(dv));
      __decref(deadv);
      die(buf);
    }
    deadline = (long)__num(dv);
    has_deadline = 1;
    __decref(deadv);
  }
  if (*expect) {
    char nm[25], dg[65];
    if (!__parse_expect(expect, nm, dg))
      die("DEAL REFUSED: expect must read "
          "'genologos:<fragments-name>:<source-sha256>' — the "
          "fragments name and program hash from the published "
          "fragments doc");
  }
  __id_ensure();
  if (!strcmp(tohex, __id_pkhex))
    die("DEAL REFUSED: a program cannot make a deal with "
        "itself — escrow needs a counterparty");
  char fp_to[24];
  __fingerprint_of(to_pk, 32, fp_to);
  SB detail = {0};
  sb_put(&detail, "deal_offer ");
  sb_put(&detail, __fmt_num(amount));
  sb_put(&detail, " to ");
  sb_put(&detail, fp_to);
  sb_put(&detail, " — ");
  sb_put(&detail, __first_cps(terms, 48));
  if (has_deadline) {
    char nb[48];
    snprintf(nb, sizeof nb, " — deadline %ld", deadline);
    sb_put(&detail, nb);
  }
  long now = __now_secs();
  if (has_deadline && deadline <= now) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: the deadline %ld is already past "
             "(it is now %ld) — an offer born expired escrows "
             "nothing and binds no one; name a time still to "
             "come", deadline, now);
    die(buf);
  }
  double bal = __balance_of(__id_pkhex);
  if (amount > bal) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: %s holds %s provably (escrowed "
             "funds are not spendable) but tried to escrow %s "
             "— a program cannot promise what it does not "
             "provably have", __id_fp, __fmt_num(bal),
             __fmt_num(amount));
    die(buf);
  }
  __spend("money", amount);
  /* publish the signed offer */
  __load_deal_records();
  long seq = 0;
  for (int i = 0; i < __ndrecs; i++)
    if (!strcmp(__drecs[i].from, __id_pkhex)) seq++;
  char amount_text[512];
  if (amount == floor(amount))
    snprintf(amount_text, sizeof amount_text, "%s",
             __fmt_num(amount));
  else
    __py_float_str(amount, amount_text, sizeof amount_text);
  DRec r;
  memset(&r, 0, sizeof r);
  r.kind = "deal_offer"; r.from = __id_pkhex; r.to = tohex;
  r.amount_raw = amount_text; r.terms = terms; r.expect = expect;
  r.has_deadline = has_deadline;
  char seqraw[32], dlraw[32], atraw[32];
  snprintf(seqraw, sizeof seqraw, "%ld", seq);
  r.seq_raw = seqraw;
  if (has_deadline) {
    snprintf(dlraw, sizeof dlraw, "%ld", deadline);
    snprintf(atraw, sizeof atraw, "%ld", now);
    r.deadline_raw = dlraw; r.at_raw = atraw; r.has_at = 1;
  }
  SB p = {0};
  __deal_payload(&p, &r);
  unsigned char dig[32];
  __sha256((const unsigned char *)p.buf, p.len, dig);
  char id[25];
  __hex(dig, 12, id);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)p.buf,
            p.len, sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB jb = {0};
  sb_put(&jb, "{\n \"kind\": \"deal_offer\",\n \"from\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"to\": ");
  __json_escape(&jb, tohex);
  sb_put(&jb, ",\n \"amount\": ");
  sb_put(&jb, amount_text);
  sb_put(&jb, ",\n \"terms\": ");
  __json_escape(&jb, terms);
  if (*expect) {
    sb_put(&jb, ",\n \"expect\": ");
    __json_escape(&jb, expect);
  }
  if (has_deadline) {
    char nb[64];
    snprintf(nb, sizeof nb, ",\n \"deadline\": %ld", deadline);
    sb_put(&jb, nb);
    snprintf(nb, sizeof nb, ",\n \"at\": %ld", now);
    sb_put(&jb, nb);
  }
  { char nb[64]; snprintf(nb, sizeof nb, ",\n \"seq\": %ld", seq);
    sb_put(&jb, nb); }
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"id\": ");
  __json_escape(&jb, id);
  sb_put(&jb, ",\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  __write_deal_record(&jb, id);
  __deal_book();
  DDeal *d = __book_find(id);
  SB data = {0};
  __deal_status_json(&data, id, d);
  __eri_receipt_d("power", detail.buf, data.buf);
  return __deal_status_val(id, d);
}
static void __publish_deal_act(const char *verb,
                               const char *deal_id,
                               const char *note, char out_id[25]) {
  __id_ensure();
  __load_deal_records();
  long seq = 0;
  for (int i = 0; i < __ndrecs; i++)
    if (!strcmp(__drecs[i].from, __id_pkhex)) seq++;
  long now = __now_secs();
  DRec r;
  memset(&r, 0, sizeof r);
  r.kind = (char *)verb; r.deal = (char *)deal_id;
  r.from = __id_pkhex; r.note = (char *)note;
  r.has_at = 1;
  char seqraw[32], atraw[32];
  snprintf(seqraw, sizeof seqraw, "%ld", seq);
  snprintf(atraw, sizeof atraw, "%ld", now);
  r.seq_raw = seqraw; r.at_raw = atraw;
  SB p = {0};
  __deal_payload(&p, &r);
  unsigned char dig[32];
  __sha256((const unsigned char *)p.buf, p.len, dig);
  __hex(dig, 12, out_id);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)p.buf,
            p.len, sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB jb = {0};
  sb_put(&jb, "{\n \"kind\": ");
  __json_escape(&jb, verb);
  sb_put(&jb, ",\n \"deal\": ");
  __json_escape(&jb, deal_id);
  sb_put(&jb, ",\n \"from\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"note\": ");
  __json_escape(&jb, note);
  { char nb[64]; snprintf(nb, sizeof nb, ",\n \"at\": %ld", now);
    sb_put(&jb, nb); }
  { char nb[64]; snprintf(nb, sizeof nb, ",\n \"seq\": %ld", seq);
    sb_put(&jb, nb); }
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"id\": ");
  __json_escape(&jb, out_id);
  sb_put(&jb, ",\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  __write_deal_record(&jb, out_id);
}
static Val __b_deal_act(const char *verb, Val idv, Val notev,
                        int has_note) {
  __need("money", verb);
  __need("identity", verb);
  char *deal_id = __dup(__vtext(idv));
  __decref(idv);
  char *note = has_note ? __dup(__vtext(notev)) : __dup("");
  if (has_note) __decref(notev);
  __id_ensure();
  __deal_book();
  DDeal *d = __book_find(deal_id);
  char buf[4400];
  if (!d) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: no standing deal with id %s — the "
             "offer does not verify, or was never made", deal_id);
    die(buf);
  }
  DRec *offer = d->offer;
  const char *state = d->state;
  if (!strcmp(state, "expired")) {
    char dl[512];
    __py_num_str(offer->deadline_raw, dl, sizeof dl);
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s expired at %s — the "
             "deadline passed with no delivery in time, so the "
             "escrow returned to the offerer by derivation; no "
             "act can settle it now", deal_id, dl);
    die(buf);
  }
  unsigned char pk[32];
  size_t np = 0;
  char fp_from[24], fp_to[24];
  __parse_hex(offer->from, pk, 32, &np);
  __fingerprint_of(pk, 32, fp_from);
  __parse_hex(offer->to, pk, 32, &np);
  __fingerprint_of(pk, 32, fp_to);
  int is_accept = !strcmp(verb, "deal_accept");
  int is_deliver = !strcmp(verb, "deal_deliver");
  if (is_accept || is_deliver) {
    if (strcmp(__id_pkhex, offer->to)) {
      snprintf(buf, sizeof buf,
               "DEAL REFUSED: only the counterparty (%s) can "
               "%s deal %s; you are %s", fp_to, verb + 5,
               deal_id, __id_fp);
      die(buf);
    }
  } else {
    if (strcmp(__id_pkhex, offer->from)) {
      snprintf(buf, sizeof buf,
               "DEAL REFUSED: only the offerer (%s) can %s "
               "deal %s; you are %s", fp_from, verb + 5, deal_id,
               __id_fp);
      die(buf);
    }
  }
  if (is_accept && strcmp(state, "offered")) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s is %s, not offered — only "
             "a standing offer can be accepted", deal_id, state);
    die(buf);
  }
  if (is_deliver && offer->expect && *offer->expect) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s escrows against a "
             "Genologos template — deliver it with "
             "deal_deliver_template(id, fragments, template), "
             "so the template and the payment move in one "
             "record", deal_id);
    die(buf);
  }
  if (is_deliver && strcmp(state, "accepted")) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s is %s, not accepted — "
             "delivery follows acceptance", deal_id, state);
    die(buf);
  }
  if (!strcmp(verb, "deal_release") && strcmp(state, "delivered")) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s is %s, not delivered — "
             "escrow releases only after the counterparty has "
             "accepted AND delivered", deal_id, state);
    die(buf);
  }
  if (!strcmp(verb, "deal_refund") && strcmp(state, "offered")) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s is %s, not offered — once "
             "accepted, the escrow is bound and can only "
             "release on delivery", deal_id, state);
    die(buf);
  }
  SB detail = {0};
  sb_put(&detail, verb);
  sb_put(&detail, " ");
  sb_put(&detail, deal_id);
  sb_put(&detail, " by ");
  sb_put(&detail, __id_fp);
  if (is_deliver && *note) {
    sb_put(&detail, " — ");
    sb_put(&detail, __first_cps(note, 48));
  }
  char act_id[25];
  __publish_deal_act(verb, deal_id, note, act_id);
  __deal_book();
  d = __book_find(deal_id);
  SB data = {0};
  __deal_status_json(&data, deal_id, d);
  __eri_receipt_d("power", detail.buf, data.buf);
  return __deal_status_val(deal_id, d);
}
static Val __b_deal_status(Val idv) {
  char *deal_id = __dup(__vtext(idv));
  __decref(idv);
  __deal_book();
  DDeal *d = __book_find(deal_id);
  if (!d) {
    char buf[4400];
    snprintf(buf, sizeof buf, "no standing deal with id %s",
             deal_id);
    die(buf);
  }
  return __deal_status_val(deal_id, d);
}
static int __cmp_deal_id(const void *a, const void *b) {
  return strcmp(((const DDeal *)a)->offer->id,
                ((const DDeal *)b)->offer->id);
}
static Val __b_read_deals(void) {
  __deal_book();
  if (__nbook > 1)
    qsort(__book, (size_t)__nbook, sizeof(DDeal), __cmp_deal_id);
  Val out = mk_list();
  for (int i = 0; i < __nbook; i++)
    __push_o(out, __deal_status_val(__book[i].offer->id,
                                    &__book[i]));
  return out;
}
/* A canonical JSON re-dump (json.dumps with sort_keys=True and
   tight separators, ensure_ascii): the form a template rides
   in, inside a deal_deliver note. A bounded recursive parser —
   objects, arrays, strings, numbers, literals — that re-emits
   the value in the one canonical shape. */
typedef struct { const char *p; int ok; int depth; } JParse;
static void __jcanon_skip(JParse *j) {
  while (*j->p == ' ' || *j->p == '\t' || *j->p == '\n'
         || *j->p == '\r') j->p++;
}
static void __jcanon_value(JParse *j, SB *out);
static void __jcanon_string(JParse *j, SB *out) {
  if (*j->p != '"') { j->ok = 0; return; }
  size_t cap = strlen(j->p) + 2;
  char *buf = __arena(cap);
  if (!__json_unescape(j->p + 1, buf, cap)) { j->ok = 0; return; }
  j->p++;
  while (*j->p && *j->p != '"') { if (*j->p == '\\') j->p++; j->p++; }
  if (*j->p != '"') { j->ok = 0; return; }
  j->p++;
  __json_escape(out, buf);
}
static void __jcanon_value(JParse *j, SB *out) {
  if (!j->ok || ++j->depth > 64) { j->ok = 0; return; }
  __jcanon_skip(j);
  char c = *j->p;
  if (c == '{') {
    j->p++;
    typedef struct { char *key; char *val; } JPair;
    JPair *pairs = NULL;
    int n = 0, cap = 0;
    __jcanon_skip(j);
    if (*j->p == '}') { j->p++; sb_put(out, "{}"); j->depth--; return; }
    for (;;) {
      __jcanon_skip(j);
      size_t kcap = strlen(j->p) + 2;
      char *kb = __arena(kcap);
      if (*j->p != '"'
          || !__json_unescape(j->p + 1, kb, kcap)) { j->ok = 0; return; }
      j->p++;
      while (*j->p && *j->p != '"') { if (*j->p == '\\') j->p++; j->p++; }
      if (*j->p != '"') { j->ok = 0; return; }
      j->p++;
      __jcanon_skip(j);
      if (*j->p != ':') { j->ok = 0; return; }
      j->p++;
      SB vb = {0};
      __jcanon_value(j, &vb);
      if (!j->ok) return;
      if (n == cap) {
        cap = cap ? cap * 2 : 8;
        pairs = (JPair *)realloc(pairs,
                                 (size_t)cap * sizeof(JPair));
      }
      pairs[n].key = kb;
      pairs[n].val = vb.buf ? vb.buf : __dup("");
      n++;
      __jcanon_skip(j);
      if (*j->p == ',') { j->p++; continue; }
      if (*j->p == '}') { j->p++; break; }
      j->ok = 0; return;
    }
    for (int a = 0; a < n; a++)
      for (int b = a + 1; b < n; b++)
        if (strcmp(pairs[b].key, pairs[a].key) < 0) {
          JPair t = pairs[a]; pairs[a] = pairs[b]; pairs[b] = t;
        }
    sb_put(out, "{");
    for (int a = 0; a < n; a++) {
      if (a) sb_put(out, ",");
      __json_escape(out, pairs[a].key);
      sb_put(out, ":");
      sb_put(out, pairs[a].val);
    }
    sb_put(out, "}");
  } else if (c == '[') {
    j->p++;
    sb_put(out, "[");
    __jcanon_skip(j);
    if (*j->p == ']') { j->p++; sb_put(out, "]"); j->depth--; return; }
    int first = 1;
    for (;;) {
      if (!first) sb_put(out, ",");
      first = 0;
      __jcanon_value(j, out);
      if (!j->ok) return;
      __jcanon_skip(j);
      if (*j->p == ',') { j->p++; continue; }
      if (*j->p == ']') { j->p++; break; }
      j->ok = 0; return;
    }
    sb_put(out, "]");
  } else if (c == '"') {
    __jcanon_string(j, out);
  } else if (!strncmp(j->p, "true", 4)) {
    j->p += 4; sb_put(out, "true");
  } else if (!strncmp(j->p, "false", 5)) {
    j->p += 5; sb_put(out, "false");
  } else if (!strncmp(j->p, "null", 4)) {
    j->p += 4; sb_put(out, "null");
  } else if (c == '-' || (c >= '0' && c <= '9')) {
    char raw[64];
    size_t n = 0;
    while (j->p[n] && strchr("-+0123456789.eE", j->p[n])
           && n < 63) { raw[n] = j->p[n]; n++; }
    raw[n] = 0;
    j->p += n;
    if (strchr(raw, '.') || strchr(raw, 'e') || strchr(raw, 'E')) {
      char nb[512];
      __py_num_str(raw, nb, sizeof nb);
      sb_put(out, nb);
    } else if (!strcmp(raw, "-0")) {
      sb_put(out, "0");
    } else sb_put(out, raw);
  } else {
    j->ok = 0; return;
  }
  j->depth--;
}
static char *__json_canon(const char *text) {
  JParse j = {text, 1, 0};
  SB out = {0};
  __jcanon_value(&j, &out);
  __jcanon_skip(&j);
  if (!j.ok || *j.p) return NULL;
  return out.buf ? out.buf : __dup("");
}
static Val __b_deal_deliver_template(Val idv, Val fragv,
                                     Val tmplv) {
  __need("money", "deal_deliver_template");
  __need("identity", "deal_deliver_template");
  __need("files", "deal_deliver_template");
  char *deal_id = __dup(__vtext(idv));
  __decref(idv);
  char *frag_path = __dup(__vtext(fragv));
  __decref(fragv);
  char *tmpl_path = __dup(__vtext(tmplv));
  __decref(tmplv);
  __id_ensure();
  __deal_book();
  DDeal *d = __book_find(deal_id);
  char buf[4400];
  if (!d) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: no standing deal with id %s — the "
             "offer does not verify, or was never made", deal_id);
    die(buf);
  }
  DRec *offer = d->offer;
  if (strcmp(__id_pkhex, offer->to)) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: only the counterparty can deliver "
             "the template for deal %s; you are %s", deal_id,
             __id_fp);
    die(buf);
  }
  char name[25], digest[65];
  if (!offer->expect || !__parse_expect(offer->expect, name,
                                        digest)) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s escrows against no "
             "template — deliver it with deal_deliver(id, note)",
             deal_id);
    die(buf);
  }
  if (!strcmp(d->state, "expired")) {
    char dl[512];
    __py_num_str(offer->deadline_raw, dl, sizeof dl);
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s expired at %s — a template "
             "delivered after the deadline pays nothing; "
             "derivation has already returned the escrow to "
             "the buyer", deal_id, dl);
    die(buf);
  }
  if (strcmp(d->state, "accepted")
      && strcmp(d->state, "delivered")) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: deal %s is %s — a template "
             "delivers only after acceptance, and a settled "
             "deal needs no second delivery", deal_id, d->state);
    die(buf);
  }
  size_t fl = 0, tl = 0;
  char *fragtext = __read_all(frag_path, &fl);
  if (!fragtext) {
    snprintf(buf, sizeof buf, "cannot read a Genologos file: %s",
             strerror(__read_errno));
    die(buf);
  }
  char *tmpltext = __read_all(tmpl_path, &tl);
  if (!tmpltext) {
    snprintf(buf, sizeof buf, "cannot read a Genologos file: %s",
             strerror(__read_errno));
    die(buf);
  }
  char *canon = __json_canon(tmpltext);
  size_t fcap = strlen(fragtext) + 2;
  char *fpub = __arena(fcap);
  char **fkeys = NULL, **fvals = NULL;
  int nf = 0;
  if (!canon || !__json_get_str(fragtext, "pubkey", fpub, fcap)
      || !__json_get_strmap(fragtext, "fragments", &fkeys,
                            &fvals, &nf))
    die("a Genologos file is not valid JSON — it was rewritten "
        "or never scattered");
  char fname[25];
  __fragments_name(fkeys, fvals, nf, fname);
  if (strcmp(fpub, offer->to) || strcmp(fname, name))
    die("DEAL REFUSED: these fragments are not the ones the "
        "buyer escrowed against (name or author differs) — "
        "nothing was delivered, nothing moved");
  AsmInfo info;
  const char *err = NULL;
  size_t olen = 0;
  unsigned char *source = __assemble_core(fragtext, tmpltext,
                                          &olen, &info, &err);
  if (!source) {
    snprintf(buf, sizeof buf,
             "DEAL REFUSED: %s — nothing was delivered, nothing "
             "moved", err);
    die(buf);
  }
  unsigned char sdig[32];
  __sha256(source, olen, sdig);
  char shex[65];
  __hex(sdig, 32, shex);
  if (strcmp(shex, digest))
    die("DEAL REFUSED: the template assembles a program, but "
        "not the one the buyer escrowed against — nothing was "
        "delivered, nothing moved");
  char home[4400];
  snprintf(home, sizeof home, "%s/%s.json", __fragments_dir(),
           name);
  FILE *hf = fopen(home, "r");
  if (!hf) {
    __atomic_note_file(home);
    __write_text_file(home, fragtext);
  } else fclose(hf);
  SB note = {0};
  sb_put(&note, "genologos-template:");
  sb_put(&note, canon);
  SB detail = {0};
  sb_put(&detail, "deal_deliver_template ");
  sb_put(&detail, deal_id);
  sb_put(&detail, " by ");
  sb_put(&detail, __id_fp);
  char act_id[25];
  __publish_deal_act("deal_deliver", deal_id, note.buf, act_id);
  __deal_book();
  d = __book_find(deal_id);
  SB data = {0};
  __deal_status_json(&data, deal_id, d);
  __eri_receipt_d("power", detail.buf, data.buf);
  return __deal_status_val(deal_id, d);
}

/* ---- halt: the owner's signed stop-word ---- */
static int __verified_halt_count_mine(void) {
  const char *dir = __commons_dir();
  NameList nl = __list_json(dir);
  __id_ensure();
  int count = 0;
  for (int i = 0; i < nl.n; i++) {
    char path[4400];
    snprintf(path, sizeof path, "%s/%s", dir, nl.names[i]);
    size_t len;
    char *text = __read_all(path, &len);
    if (!text) continue;
    char kind[64], owner[128], pkhex[128], id[128], sigh[256],
         seqraw[32];
    int ok = __json_get_str(text, "kind", kind, sizeof kind) &&
             !strcmp(kind, "halt") &&
             __json_get_str(text, "owner", owner, sizeof owner) &&
             __json_get_str(text, "pubkey", pkhex, sizeof pkhex) &&
             !strcmp(owner, pkhex) &&
             __json_get_str(text, "id", id, sizeof id) &&
             __json_get_str(text, "sig", sigh, sizeof sigh) &&
             __json_get_raw(text, "seq", seqraw, sizeof seqraw);
    free(text);
    if (!ok) continue;
    long seq = strtol(seqraw, NULL, 10);
    if (seq < 0) continue;
    char payload[512];
    snprintf(payload, sizeof payload, "ola-halt-v1|%s|%ld", owner, seq);
    unsigned char dig[32];
    __sha256((const unsigned char *)payload, strlen(payload), dig);
    char want[25];
    __hex(dig, 12, want);
    if (strcmp(id, want)) continue;
    unsigned char pk[32], sig[64];
    size_t np = 0, ns = 0;
    if (!__parse_hex(pkhex, pk, 32, &np) || np != 32) continue;
    if (!__parse_hex(sigh, sig, 64, &ns) || ns != 64) continue;
    if (!__ed_checkvalid(sig, (const unsigned char *)payload,
                         strlen(payload), pk))
      continue;
    if (!strcmp(pkhex, __id_pkhex)) count++;
  }
  return count;
}
static Val __b_halt(Val msg) {
  __need("identity", "halt");
  __decref(msg);
  __id_ensure();
  int seq = __verified_halt_count_mine();
  char payload[512];
  snprintf(payload, sizeof payload, "ola-halt-v1|%s|%d",
           __id_pkhex, seq);
  unsigned char dig[32];
  __sha256((const unsigned char *)payload, strlen(payload), dig);
  char id[25];
  __hex(dig, 12, id);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)payload,
            strlen(payload), sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB jb = {0};
  sb_put(&jb, "{\n \"kind\": \"halt\",\n \"owner\": ");
  __json_escape(&jb, __id_pkhex);
  { char nb[48]; snprintf(nb, sizeof nb, ",\n \"seq\": %d", seq);
    sb_put(&jb, nb); }
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"id\": ");
  __json_escape(&jb, id);
  sb_put(&jb, ",\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  char path[4400];
  snprintf(path, sizeof path, "%s/%s.json", __commons_dir(), id);
  __write_text_file(path, jb.buf);
  char detail[4400];
  snprintf(detail, sizeof detail,
           "halt published by %s — its resident stops when the "
           "word reaches it", __id_fp);
  char data[4400];
  snprintf(data, sizeof data,
           "{\"id\": \"%s\", \"by\": \"%s\", \"halted\": true}",
           id, __id_fp);
  __eri_receipt_d("power", detail, data);
  Val r = mk_rec();
  __rec_set_cstr(r, "id", mk_str(id));
  __rec_set_cstr(r, "by", mk_str(__id_fp));
  __rec_set_cstr(r, "halted", mk_bool(1));
  return r;
}

/* ---- the testified hand (SPEC §15; BUILDABLE item 3b) ----
   hand_run carried on the native backend. The policy machinery
   is the interpreter's, statement for statement (eri3
   _builtin_hand_run + the hand statement): declarations are
   runtime state, the host ceiling (ERI_HAND_ROOT /
   ERI_HAND_ALLOW) narrows only and refusals name the layer,
   every refusal lands before anything executes, each call
   charges 1 against `budget hand`, and the receipt (detail +
   replay data) is built byte-for-byte as eri3 builds it —
   argv/cwd/exit in the clear, stdout/stderr as SHA-256 hashes,
   an excerpt only when declared. The one spawn primitive is
   fork/exec with pipes (no shell), the native form of the
   stage-3 kernel's k_spawn. Replay and check mode do not
   exist in a compiled run, as for every other power.
   hand_spawn stays excluded by name, as everywhere. */
static char *__hand_root_decl = NULL;
static char *__hand_allows[64];
static int __hand_nallows = 0;
static double __hand_excerpt = 0;
static void __hand_declare(const char *sub, Val v) {
  if (!strcmp(sub, "root")) {
    if (__tag(v) != T_STR || __slen(v) == 0) {
      __decref(v);
      die("HAND REFUSED: 'hand root' must be a non-empty "
          "path (text)");
    }
    __hand_root_decl = __dup(__str(v));
  } else if (!strcmp(sub, "allow")) {
    const char *s = __tag(v) == T_STR ? __str(v) : "";
    if (__tag(v) != T_STR || !*s || strchr(s, '/')) {
      __decref(v);
      die("HAND REFUSED: 'hand allow' must be a command name "
          "(text, no path)");
    }
    int seen = 0;
    for (int i = 0; i < __hand_nallows; i++)
      if (!strcmp(__hand_allows[i], s)) seen = 1;
    if (!seen && __hand_nallows < 64)
      __hand_allows[__hand_nallows++] = __dup(s);
  } else if (!strcmp(sub, "timeout")) {
    __decref(v);
    die("HAND REFUSED: 'hand timeout' is not carried by the "
        "native backend — the native hand keeps the standing "
        "10-second ceiling (refused by name; SPEC §15)");
  } else {  /* excerpt */
    if (__tag(v) != T_NUM || __num(v) != floor(__num(v)) ||
        __num(v) < 0 || __num(v) > 200) {
      __decref(v);
      die("HAND REFUSED: 'hand excerpt' must be a whole "
          "number of characters, 0 to 200");
    }
    __hand_excerpt = __num(v);
  }
  __decref(v);
}
/* Python's os.path.realpath: the OS realpath when the path
   resolves; for a path whose tail does not exist, realpath(3)
   fails where Python still answers — absolutize against the
   cwd and normalize "." / ".." lexically. */
static char *__py_realpath(const char *path) {
  char buf[PATH_MAX];
  if (path[0] && realpath(path, buf)) return __dup(buf);
  SB sb = {0};
  if (path[0] != '/') {
    char cwd[PATH_MAX];
    if (!getcwd(cwd, sizeof cwd)) strcpy(cwd, "/");
    sb_put(&sb, cwd);
    sb_put(&sb, "/");
  }
  sb_put(&sb, path);
  char *abs = sb.buf ? sb.buf : __dup("/");
  /* component stack normalization (absolute by construction) */
  char *copy = __dup(abs);
  char *comps[1024];
  int n = 0;
  char *save = NULL;
  for (char *tok = strtok_r(copy, "/", &save); tok && n < 1024;
       tok = strtok_r(NULL, "/", &save)) {
    if (!strcmp(tok, ".")) continue;
    if (!strcmp(tok, "..")) { if (n > 0) n--; continue; }
    comps[n++] = tok;
  }
  SB out = {0};
  if (n == 0) sb_put(&out, "/");
  for (int i = 0; i < n; i++) {
    sb_put(&out, "/");
    sb_put(&out, comps[i]);
  }
  return out.buf ? out.buf : __dup("/");
}
/* eri3._hand_inside over canonical paths, via _hand_prefix:
   root "/" contains every absolute path; "/a/b" does not
   contain "/a/bc". */
static int __hand_inside_c(const char *path, const char *root) {
  if (!strcmp(path, root)) return 1;
  size_t n = strlen(root);
  while (n > 0 && root[n - 1] == '/') n--;
  if (n == 0) return path[0] == '/';
  return strncmp(path, root, n) == 0 && path[n] == '/';
}
static void __json_dump_str(SB *sb, const char *s, size_t len) {
  /* json.dumps(ensure_ascii=True) for one string */
  sb_put(sb, "\"");
  size_t i = 0;
  while (i < len) {
    unsigned char c = (unsigned char)s[i];
    uint32_t cp;
    size_t adv;
    if (c < 0x80) { cp = c; adv = 1; }
    else if ((c & 0xE0) == 0xC0 && i + 1 < len) {
      cp = ((c & 0x1F) << 6) | ((unsigned char)s[i + 1] & 0x3F);
      adv = 2;
    } else if ((c & 0xF0) == 0xE0 && i + 2 < len) {
      cp = ((c & 0x0F) << 12) |
           (((unsigned char)s[i + 1] & 0x3F) << 6) |
           ((unsigned char)s[i + 2] & 0x3F);
      adv = 3;
    } else if ((c & 0xF8) == 0xF0 && i + 3 < len) {
      cp = ((c & 0x07) << 18) |
           (((unsigned char)s[i + 1] & 0x3F) << 12) |
           (((unsigned char)s[i + 2] & 0x3F) << 6) |
           ((unsigned char)s[i + 3] & 0x3F);
      adv = 4;
    } else { cp = c; adv = 1; }
    i += adv;
    char tmp[16];
    switch (cp) {
      case '"': sb_put(sb, "\\\""); continue;
      case '\\': sb_put(sb, "\\\\"); continue;
      case '\n': sb_put(sb, "\\n"); continue;
      case '\r': sb_put(sb, "\\r"); continue;
      case '\t': sb_put(sb, "\\t"); continue;
      case '\b': sb_put(sb, "\\b"); continue;
      case '\f': sb_put(sb, "\\f"); continue;
    }
    if (cp >= 0x20 && cp <= 0x7E) {
      tmp[0] = (char)cp; tmp[1] = 0;
      sb_put(sb, tmp);
    } else if (cp <= 0xFFFF) {
      snprintf(tmp, sizeof tmp, "\\u%04x", cp);
      sb_put(sb, tmp);
    } else {
      uint32_t v = cp - 0x10000;
      snprintf(tmp, sizeof tmp, "\\u%04x\\u%04x",
               0xD800 + (v >> 10), 0xDC00 + (v & 0x3FF));
      sb_put(sb, tmp);
    }
  }
  sb_put(sb, "\"");
}
static void __hand_join(SB *sb, char *const *items, int n) {
  /* ", ".join(items) — the interpreter's fault-text lists */
  for (int i = 0; i < n; i++) {
    if (i) sb_put(sb, ", ");
    sb_put(sb, items[i]);
  }
}
static int __hand_ceil_allow(char ***out) {
  /* ERI_HAND_ALLOW: absent (NULL env or blank) -> 0; else the
     trimmed comma list (possibly empty) -> 1, *out the names */
  const char *raw = getenv("ERI_HAND_ALLOW");
  if (!raw) return 0;
  int blank = 1;
  for (const char *p = raw; *p; p++)
    if (*p != ' ' && *p != '\t' && *p != '\n' && *p != '\r')
      blank = 0;
  if (blank) return 0;
  char *copy = __dup(raw);
  int cap = 8, n = 0;
  char **items = __arena((size_t)cap * sizeof(char *));
  char *save = NULL;
  for (char *tok = strtok_r(copy, ",", &save); tok;
       tok = strtok_r(NULL, ",", &save)) {
    while (*tok == ' ' || *tok == '\t') tok++;
    char *e = tok + strlen(tok);
    while (e > tok && (e[-1] == ' ' || e[-1] == '\t')) *--e = 0;
    if (!*tok) continue;
    if (n == cap) {
      char **ni = __arena((size_t)cap * 2 * sizeof(char *));
      memcpy(ni, items, (size_t)n * sizeof(char *));
      items = ni; cap *= 2;
    }
    items[n++] = tok;
  }
  *out = items;
  /* count rides in items[-1] is unsafe; caller re-counts via
     the returned length written through a static */
  extern int __hand_ceil_n;
  __hand_ceil_n = n;
  return 1;
}
int __hand_ceil_n = 0;
static char *__hand_which(const char *cmd) {
  const char *path = getenv("PATH");
  if (!path) path = "/usr/bin:/bin";
  char *copy = __dup(path);
  char *save = NULL;
  for (char *dir = strtok_r(copy, ":", &save); dir;
       dir = strtok_r(NULL, ":", &save)) {
    SB cand = {0};
    sb_put(&cand, *dir ? dir : ".");
    sb_put(&cand, "/");
    sb_put(&cand, cmd);
    struct stat st;
    if (access(cand.buf, X_OK) == 0 &&
        stat(cand.buf, &st) == 0 && !S_ISDIR(st.st_mode))
      return cand.buf;
  }
  return NULL;
}
/* universal-newline translation, as Python text mode does */
static void __hand_universal(SB *sb) {
  if (!sb->buf) { sb_put(sb, ""); return; }
  char *r = sb->buf, *w = sb->buf;
  size_t left = sb->len;
  while (left > 0) {
    if (*r == '\r') {
      *w++ = '\n';
      r++;
      left--;
      if (left > 0 && *r == '\n') { r++; left--; }
    } else {
      *w++ = *r++;
      left--;
    }
  }
  sb->len = (size_t)(w - sb->buf);
  sb->buf[sb->len] = 0;
}
static Val __b_hand_spawn(void) {
  die("HAND REFUSED: hand_spawn is excluded by name "
      "(SPEC §15) — detached/async spawn has no completion "
      "moment at which its exit and output can be testified, "
      "so the hand offers only synchronous hand_run, whose "
      "whole result is sealed");
  return VAL_NOTHING;
}
static Val __b_hand_run(int argc, Val argvv, Val cwdv) {
  if (__par_active)
    die("PARALLEL REFUSED: 'hand_run' cannot run inside a "
        "branch — a live command is the world — its output "
        "depends on when the branch happens to run, not on "
        "the program (SPEC §15)");
  if (argc == 3)
    die("HAND REFUSED: hand_run's stdin argument is not carried "
        "by the native backend — the native hand offers no stdin "
        "channel (refused by name; SPEC §15)");
  if (argc != 1 && argc != 2)
    die("HAND REFUSED: hand_run takes an argv list and an "
        "optional working directory — "
        "hand_run([\"echo\", \"hi\"])");
  __need("hand", "hand_run");
  if (__tag(argvv) != T_LIST)
    die("HAND REFUSED: hand_run's argv must be a non-empty "
        "list of text — the exact argv is testified, so it "
        "must be data");
  List *av = __as_list(argvv);
  if (av->len == 0)
    die("HAND REFUSED: hand_run's argv must be a non-empty "
        "list of text — the exact argv is testified, so it "
        "must be data");
  for (size_t i = 0; i < av->len; i++)
    if (__tag(av->items[i]) != T_STR)
      die("HAND REFUSED: hand_run's argv must be a non-empty "
          "list of text — the exact argv is testified, so it "
          "must be data");
  int has_cwd = argc == 2;
  if (has_cwd && __tag(cwdv) != T_STR)
    die("HAND REFUSED: hand_run's working directory must "
        "be text");
  if (!__hand_root_decl)
    die("HAND REFUSED: hand_run but the program declares no "
        "'hand root \"<path>\"' — the hand has no root to be "
        "bounded by (refused by program policy)");
  if (__hand_nallows == 0)
    die("HAND REFUSED: hand_run but the program declares no "
        "'hand allow \"<command>\"' — no command is allowed "
        "(refused by program policy)");
  /* effective root: program root ∩ host-ceiling root */
  char *eff_root;
  {
    char *pr = __py_realpath(__hand_root_decl);
    const char *ceil = getenv("ERI_HAND_ROOT");
    if (!ceil || !*ceil) {
      eff_root = pr;
    } else {
      char *cr = __py_realpath(ceil);
      if (__hand_inside_c(pr, cr)) eff_root = pr;
      else if (__hand_inside_c(cr, pr)) eff_root = cr;
      else {
        SB m = {0};
        sb_put(&m, "HAND REFUSED: hand root '");
        sb_put(&m, __hand_root_decl);
        sb_put(&m, "' and the host ceiling root '");
        sb_put(&m, ceil);
        sb_put(&m, "' do not overlap — the effective policy "
                   "is their intersection, which is empty "
                   "(refused by host ceiling)");
        die(m.buf);
      }
    }
  }
  const char *cmd = __str(av->items[0]);
  if (strchr(cmd, '/') || strchr(cmd, '\\')) {
    SB m = {0};
    sb_put(&m, "HAND REFUSED: hand command '");
    sb_put(&m, cmd);
    sb_put(&m, "' is not a command name — commands are named, "
               "never pathed (refused by program policy)");
    die(m.buf);
  }
  int allowed = 0;
  for (int i = 0; i < __hand_nallows; i++)
    if (!strcmp(__hand_allows[i], cmd)) allowed = 1;
  if (!allowed) {
    SB m = {0};
    sb_put(&m, "HAND REFUSED: hand_run '");
    sb_put(&m, cmd);
    sb_put(&m, "' is not allowed — the program policy "
               "allows: ");
    __hand_join(&m, __hand_allows, __hand_nallows);
    sb_put(&m, " (refused by program policy; nothing executed)");
    die(m.buf);
  }
  char **ceil_items = NULL;
  if (__hand_ceil_allow(&ceil_items)) {
    int ok = 0;
    for (int i = 0; i < __hand_ceil_n; i++)
      if (!strcmp(ceil_items[i], cmd)) ok = 1;
    if (!ok) {
      SB m = {0};
      sb_put(&m, "HAND REFUSED: hand_run '");
      sb_put(&m, cmd);
      sb_put(&m, "' is allowed by the program but not by the "
                 "host ceiling ERI_HAND_ALLOW (");
      if (__hand_ceil_n == 0) sb_put(&m, "(none)");
      else __hand_join(&m, ceil_items, __hand_ceil_n);
      sb_put(&m, ") — a ceiling may only narrow (refused by "
                 "host ceiling; nothing executed)");
      die(m.buf);
    }
  }
  /* working directory */
  char *cwd_res;
  if (!has_cwd) {
    cwd_res = eff_root;
  } else {
    const char *ca = __str(cwdv);
    char *cand;
    if (ca[0] == '/') {
      cand = __py_realpath(ca);
    } else {
      SB j = {0};
      sb_put(&j, __hand_root_decl);
      sb_put(&j, "/");
      sb_put(&j, ca);
      cand = __py_realpath(j.buf);
    }
    cwd_res = cand;
    if (!__hand_inside_c(cwd_res, eff_root)) {
      SB m = {0};
      sb_put(&m, "HAND REFUSED: hand working directory '");
      sb_put(&m, ca);
      sb_put(&m, "' resolves to ");
      sb_put(&m, cwd_res);
      sb_put(&m, ", outside the hand root ");
      sb_put(&m, eff_root);
      sb_put(&m, " (refused by program policy; nothing executed)");
      die(m.buf);
    }
  }
  /* argv tokens that name paths are filesystem action: judged
     by resolution, not spelling (credibility program item 2) —
     a bare filename that exists at its resolution (a symlink
     out of the root is the case that bit) is judged exactly
     like a slash-spelled path; a token naming nothing on disk
     is data and passes unjudged */
  for (size_t i = 1; i < av->len; i++) {
    const char *tok = __str(av->items[i]);
    int judged = strchr(tok, '/') || !strcmp(tok, ".") ||
        !strcmp(tok, "..");
    if (!judged) {
      SB j0 = {0};
      if (tok[0] == '/') sb_put(&j0, tok);
      else {
        sb_put(&j0, cwd_res);
        sb_put(&j0, "/");
        sb_put(&j0, tok);
      }
      struct stat _st;
      judged = (lstat(j0.buf, &_st) == 0);
    }
    if (judged) {
      char *cand;
      if (tok[0] == '/') {
        cand = __py_realpath(tok);
      } else {
        SB j = {0};
        sb_put(&j, cwd_res);
        sb_put(&j, "/");
        sb_put(&j, tok);
        cand = __py_realpath(j.buf);
      }
      if (!__hand_inside_c(cand, eff_root)) {
        SB m = {0};
        sb_put(&m, "HAND REFUSED: hand argument '");
        sb_put(&m, tok);
        sb_put(&m, "' resolves outside the hand root ");
        sb_put(&m, eff_root);
        sb_put(&m, " (refused by program policy; nothing executed)");
        die(m.buf);
      }
    }
  }
  __spend("hand", 1);
  char *exe = __hand_which(cmd);
  if (!exe) {
    SB m = {0};
    sb_put(&m, "HAND REFUSED: hand command '");
    sb_put(&m, cmd);
    sb_put(&m, "' was not found on this host (nothing executed)");
    die(m.buf);
  }
  {
    struct stat st;
    if (stat(cwd_res, &st) != 0 || !S_ISDIR(st.st_mode)) {
      SB m = {0};
      sb_put(&m, "HAND REFUSED: hand_run '");
      sb_put(&m, cmd);
      sb_put(&m, "' failed to run: [Errno 2] No such file or "
                 "directory: '");
      sb_put(&m, cwd_res);
      sb_put(&m, "'");
      die(m.buf);
    }
  }
  /* spawn-and-wait: fork/exec, pipes, the 10 s bound */
  int nargs = (int)av->len;
  char **cargv = __arena(sizeof(char *) * (size_t)(nargs + 2));
  cargv[0] = exe;
  for (int i = 1; i < nargs; i++)
    cargv[i] = __dup(__str(av->items[i]));
  cargv[nargs] = NULL;
  int op[2], ep[2];
  if (pipe(op) != 0 || pipe(ep) != 0)
    die("HAND REFUSED: hand_run could not open its pipes");
  pid_t pid = fork();
  if (pid == 0) {
    if (chdir(cwd_res) != 0) _exit(127);
    dup2(op[1], 1);
    dup2(ep[1], 2);
    close(op[0]); close(op[1]); close(ep[0]); close(ep[1]);
    execv(exe, cargv);
    _exit(127);
  }
  close(op[1]); close(ep[1]);
  SB outb = {0}, errb = {0};
  {
    int fds[2] = {op[0], ep[0]};
    int open_n = 2;
    long deadline = (long)time(NULL) + 10;
    int timed_out = 0;
    while (open_n > 0) {
      if (!timed_out && (long)time(NULL) >= deadline) {
        kill(pid, SIGKILL);
        timed_out = 1;
      }
      struct pollfd pf[2];
      int np = 0;
      for (int i = 0; i < 2; i++)
        if (fds[i] >= 0) {
          pf[np].fd = fds[i];
          pf[np].events = POLLIN;
          pf[np].revents = 0;
          np++;
        }
      int pr = poll(pf, (nfds_t)np, 100);
      if (pr < 0) {
        if (errno == EINTR) continue;
        break;
      }
      if (pr == 0) continue;
      for (int i = 0; i < np; i++) {
        if (!(pf[i].revents & (POLLIN | POLLHUP | POLLERR)))
          continue;
        char chunk[8192];
        ssize_t r = read(pf[i].fd, chunk, sizeof chunk);
        int which = pf[i].fd == op[0] ? 0 : 1;
        if (r > 0) {
          sb_putn(which ? &errb : &outb, chunk, (size_t)r);
        } else {
          close(pf[i].fd);
          fds[which] = -1;
          open_n--;
        }
      }
    }
    for (int i = 0; i < 2; i++)
      if (fds[i] >= 0) close(fds[i]);
    int status = 0;
    waitpid(pid, &status, 0);
    if (timed_out) {
      /* the interpreter's TimeoutExpired words, with the
         command list Python ran: [exe] + argv[1:] */
      SB m = {0};
      sb_put(&m, "HAND REFUSED: hand_run '");
      sb_put(&m, cmd);
      sb_put(&m, "' failed to run: Command '[");
      for (int i = 0; i < nargs; i++) {
        if (i) sb_put(&m, ", ");
        sb_put(&m, "'");
        for (const char *p = cargv[i]; *p; p++) {
          if (*p == '\\' || *p == '\'') sb_put(&m, "\\");
          char one[2] = {*p, 0};
          sb_put(&m, one);
        }
        sb_put(&m, "'");
      }
      sb_put(&m, "]' timed out after 10 seconds");
      die(m.buf);
    }
    int exit_code = WIFEXITED(status) ? WEXITSTATUS(status)
                                      : -WTERMSIG(status);
    __hand_universal(&outb);
    __hand_universal(&errb);
    if (!outb.buf) sb_put(&outb, "");
    if (!errb.buf) sb_put(&errb, "");
    unsigned char oh[32], eh[32];
    __sha256(outb.buf, outb.len, oh);
    __sha256(errb.buf, errb.len, eh);
    char ohex[65], ehex[65];
    __hex(oh, 32, ohex);
    __hex(eh, 32, ehex);
    int excerpt_declared = __hand_excerpt > 0;
    int excerpt_n = excerpt_declared ? (int)__hand_excerpt : 0;
    /* detail */
    SB detail = {0};
    sb_put(&detail, "hand run argv=[");
    for (int i = 0; i < nargs; i++) {
      if (i) sb_put(&detail, ", ");
      const char *s = __str(av->items[i]);
      __json_dump_str(&detail, s, strlen(s));
    }
    sb_put(&detail, "] cwd=");
    sb_put(&detail, cwd_res);
    { char nb[32];
      snprintf(nb, sizeof nb, " exit=%d", exit_code);
      sb_put(&detail, nb); }
    sb_put(&detail, " stdout=sha256:");
    sb_put(&detail, ohex);
    sb_put(&detail, " stderr=sha256:");
    sb_put(&detail, ehex);
    if (excerpt_declared) {
      char nb[40];
      snprintf(nb, sizeof nb, " excerpt declared %d: ",
               excerpt_n);
      sb_put(&detail, nb);
      /* first excerpt_n codepoints of stdout */
      size_t bytes = 0, cps = 0;
      while (bytes < outb.len && cps < (size_t)excerpt_n) {
        unsigned char c = (unsigned char)outb.buf[bytes];
        size_t adv = c < 0x80 ? 1 : (c & 0xE0) == 0xC0 ? 2
                     : (c & 0xF0) == 0xE0 ? 3
                     : (c & 0xF8) == 0xF0 ? 4 : 1;
        if (bytes + adv > outb.len) adv = 1;
        bytes += adv;
        cps++;
      }
      __json_dump_str(&detail, outb.buf, bytes);
    } else {
      sb_put(&detail, " excerpt none");
    }
    /* data: json.dumps(record, sort_keys=True) */
    SB data = {0};
    sb_put(&data, "{\"argv\": [");
    for (int i = 0; i < nargs; i++) {
      if (i) sb_put(&data, ", ");
      const char *s = __str(av->items[i]);
      __json_dump_str(&data, s, strlen(s));
    }
    sb_put(&data, "], \"cwd\": ");
    __json_dump_str(&data, cwd_res, strlen(cwd_res));
    { char nb[48];
      snprintf(nb, sizeof nb, ", \"excerpt_chars\": %d",
               excerpt_n);
      sb_put(&data, nb); }
    sb_put(&data, ", \"excerpt_declared\": ");
    sb_put(&data, excerpt_declared ? "true" : "false");
    { char nb[32];
      snprintf(nb, sizeof nb, ", \"exit\": %d", exit_code);
      sb_put(&data, nb); }
    sb_put(&data, ", \"stderr\": ");
    __json_dump_str(&data, errb.buf, errb.len);
    sb_put(&data, ", \"stderr_sha256\": ");
    __json_dump_str(&data, ehex, strlen(ehex));
    sb_put(&data, ", \"stdout\": ");
    __json_dump_str(&data, outb.buf, outb.len);
    sb_put(&data, ", \"stdout_sha256\": ");
    __json_dump_str(&data, ohex, strlen(ohex));
    sb_put(&data, "}");
    __eri_receipt_d("power", detail.buf, data.buf);
    Val r = mk_rec();
    __rec_set_cstr(r, "exit", mk_num((double)exit_code));
    __rec_set_cstr(r, "stdout",
                   __str_dupn(outb.buf, outb.len));
    __rec_set_cstr(r, "stderr",
                   __str_dupn(errb.buf, errb.len));
    __rec_set_cstr(r, "ok", mk_bool(exit_code == 0));
    __decref(argvv);
    if (has_cwd) __decref(cwdv);
    return r;
  }
}

/* ============================================================
   serve + WebSocket channels (SPEC §9; BUILDABLE item 3a).
   The last two native refusals, carried over the stage-3
   kernel primitives (raw sockets are the floor, KERNEL row
   #20). The interpreter (eri3) is normative: every judgement
   below is made in its words, in its order, and the receipts
   seal the same detail and data, so a native serve/channel
   chain is the interpreter's chain.

   Two named positions, stated in SPEC §9/§12:
   - the interpreter serves on threads (ThreadingHTTPServer);
     the native server accepts sequentially. Receipt order
     under concurrent load is timing-shaped in BOTH worlds;
     the compiled discipline is the deterministic one (the
     parallel statement's own rule).
   - the interpreter's HTTP furniture (Server/Date headers)
     is library furniture, not testimony (KERNEL row #20's
     named difference, inherited): the native response carries
     status line, Content-Type and Content-Length — the three
     the handler's answer decides. */

/* mid-flight flush: the interpreter flushes the chain after
   "serve listening" and after every request, so a reader can
   watch testimony land while the server is still up. The
   native writer is incremental already; a mid flush writes
   the entries so far plus the closing bracket and refreshes
   the signature sidecar, WITHOUT the end-of-run banner and
   without sealing the run shut. */
static void __receipts_flush_mid(void) {
  if (!__rc_on || __rc_done) return;
  FILE *f = fopen(__rc_out, "w");
  if (!f) return;
  if (__rc_json.buf) fwrite(__rc_json.buf, 1, __rc_json.len, f);
  fputs("\n]", f);
  fclose(f);
  unsigned char seed[32], pk[32];
  __load_identity(seed, pk);
  unsigned char sig[64];
  __ed_sign(seed, pk, (const unsigned char *)__rc_chain,
            strlen(__rc_chain), sig);
  char pkhex[65], sighex[129];
  __hex(pk, 32, pkhex);
  __hex(sig, 64, sighex);
  char sigpath[4200];
  snprintf(sigpath, sizeof sigpath, "%s", __rc_out);
  char *suffix = strstr(sigpath, ".receipts.json");
  if (suffix) strcpy(suffix, ".receipts.sig.json");
  f = fopen(sigpath, "w");
  if (f) {
    fprintf(f, "{\n \"pubkey\": \"%s\",\n \"head\": \"%s\",\n"
               " \"signature\": \"%s\"\n}", pkhex, __rc_chain,
            sighex);
    fclose(f);
  }
}

/* ---------- small encodings (SHA-1 + base64, for the
   WebSocket handshake's Sec-WebSocket-Accept proof) -------- */
typedef struct { uint32_t h[5]; uint64_t len; unsigned char buf[64]; size_t n; } Sha1;
static void __sha1_block(Sha1 *s, const unsigned char *p) {
  uint32_t w[80];
  for (int i = 0; i < 16; i++)
    w[i] = ((uint32_t)p[i * 4] << 24) | ((uint32_t)p[i * 4 + 1] << 16)
         | ((uint32_t)p[i * 4 + 2] << 8) | (uint32_t)p[i * 4 + 3];
  for (int i = 16; i < 80; i++) {
    uint32_t x = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16];
    w[i] = (x << 1) | (x >> 31);
  }
  uint32_t a = s->h[0], b = s->h[1], c = s->h[2], d = s->h[3], e = s->h[4];
  for (int i = 0; i < 80; i++) {
    uint32_t f, k;
    if (i < 20)      { f = (b & c) | ((~b) & d);          k = 0x5A827999; }
    else if (i < 40) { f = b ^ c ^ d;                     k = 0x6ED9EBA1; }
    else if (i < 60) { f = (b & c) | (b & d) | (c & d);   k = 0x8F1BBCDC; }
    else             { f = b ^ c ^ d;                     k = 0xCA62C1D6; }
    uint32_t t = ((a << 5) | (a >> 27)) + f + e + k + w[i];
    e = d; d = c; c = (b << 30) | (b >> 2); b = a; a = t;
  }
  s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d; s->h[4] += e;
}
static void __sha1(const unsigned char *data, size_t n, unsigned char out[20]) {
  Sha1 s = {{0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0}, 0, {0}, 0};
  s.len = n;
  while (n >= 64) { __sha1_block(&s, data); data += 64; n -= 64; }
  unsigned char tail[128];
  size_t t = n;
  memcpy(tail, data, n);
  tail[t++] = 0x80;
  size_t end = (t <= 56) ? 64 : 128;
  memset(tail + t, 0, end - t);
  uint64_t bits = s.len * 8;
  for (int i = 0; i < 8; i++) tail[end - 1 - i] = (unsigned char)(bits >> (8 * i));
  __sha1_block(&s, tail);
  if (end == 128) __sha1_block(&s, tail + 64);
  for (int i = 0; i < 5; i++) {
    out[i * 4] = (unsigned char)(s.h[i] >> 24);
    out[i * 4 + 1] = (unsigned char)(s.h[i] >> 16);
    out[i * 4 + 2] = (unsigned char)(s.h[i] >> 8);
    out[i * 4 + 3] = (unsigned char)s.h[i];
  }
}
static void __b64(const unsigned char *data, size_t n, char *out) {
  static const char T[] =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  size_t o = 0;
  for (size_t i = 0; i < n; i += 3) {
    uint32_t v = (uint32_t)data[i] << 16;
    int rem = (int)(n - i);
    if (rem > 1) v |= (uint32_t)data[i + 1] << 8;
    if (rem > 2) v |= data[i + 2];
    out[o++] = T[(v >> 18) & 63];
    out[o++] = T[(v >> 12) & 63];
    out[o++] = rem > 1 ? T[(v >> 6) & 63] : '=';
    out[o++] = rem > 2 ? T[v & 63] : '=';
  }
  out[o] = 0;
}
/* Python's OSError text: "[Errno N] <strerror>" when an errno
   stands behind the failure, the bare words when not. */
static void __os_err(char *buf, size_t cap, int e, const char *bare) {
  if (bare) { snprintf(buf, cap, "%s", bare); return; }
  snprintf(buf, cap, "[Errno %d] %s", e, strerror(e));
}

/* ------------------------- serve ------------------------- */
static volatile sig_atomic_t __serve_stop = 0;
static void __serve_sig(int sig) { (void)sig; __serve_stop = 1; }
#define SERVE_MAX_BODY 1000000

static const char *__reason_phrase(int code) {
  switch (code) {
    case 100: return "Continue"; case 101: return "Switching Protocols";
    case 200: return "OK"; case 201: return "Created";
    case 202: return "Accepted"; case 204: return "No Content";
    case 301: return "Moved Permanently"; case 302: return "Found";
    case 303: return "See Other"; case 304: return "Not Modified";
    case 307: return "Temporary Redirect"; case 308: return "Permanent Redirect";
    case 400: return "Bad Request"; case 401: return "Unauthorized";
    case 403: return "Forbidden"; case 404: return "Not Found";
    case 405: return "Method Not Allowed"; case 409: return "Conflict";
    case 410: return "Gone"; case 413: return "Content Too Large";
    case 414: return "URI Too Long"; case 500: return "Internal Server Error";
    case 501: return "Not Implemented"; case 502: return "Bad Gateway";
    case 503: return "Service Unavailable"; default: return "???";
  }
}

static void __send_all_fd(int fd, const char *buf, size_t n) {
  size_t off = 0;
  while (off < n) {
    ssize_t w = send(fd, buf + off, n - off, MSG_NOSIGNAL);
    if (w <= 0) return;
    off += (size_t)w;
  }
}

/* one request on an accepted socket; returns 1 when a request
   was answered (the serve receipt is sealed), 0 when the
   connection carried no answerable request */
static long __serve_one(int cfd, Val handler, long port) {
  SB raw = {0};
  char chunk[16384];
  size_t need_body_from = 0;
  /* read until the header block ends (or the peer gives up) */
  while (!raw.buf || !strstr(raw.buf, "\r\n\r\n")) {
    if (raw.len > (size_t)1 << 20) break;
    ssize_t r = recv(cfd, chunk, sizeof chunk, 0);
    if (r <= 0) { /* arena: raw.buf */ return 0; }
    sb_putn(&raw, chunk, (size_t)r);
    (void)need_body_from;
  }
  char *hend = raw.buf ? strstr(raw.buf, "\r\n\r\n") : NULL;
  if (!hend) { /* arena: raw.buf */ return 0; }
  size_t head_len = (size_t)(hend - raw.buf);
  /* request line */
  char *line_end = strstr(raw.buf, "\r\n");
  if (!line_end) { /* arena: raw.buf */ return 0; }
  char rline[8192];
  size_t rl = (size_t)(line_end - raw.buf);
  if (rl >= sizeof rline) { /* arena: raw.buf */ return 0; }
  memcpy(rline, raw.buf, rl); rline[rl] = 0;
  char method[64] = {0}, pathraw[4096] = {0};
  {
    char *sp1 = strchr(rline, ' ');
    if (!sp1) { /* arena: raw.buf */ return 0; }
    size_t ml = (size_t)(sp1 - rline);
    if (ml >= sizeof method) { /* arena: raw.buf */ return 0; }
    memcpy(method, rline, ml); method[ml] = 0;
    char *sp2 = strchr(sp1 + 1, ' ');
    size_t pl = sp2 ? (size_t)(sp2 - (sp1 + 1)) : strlen(sp1 + 1);
    if (pl >= sizeof pathraw) { /* arena: raw.buf */ return 0; }
    memcpy(pathraw, sp1 + 1, pl); pathraw[pl] = 0;
  }
  int known = !strcmp(method, "GET") || !strcmp(method, "POST")
    || !strcmp(method, "PUT") || !strcmp(method, "PATCH")
    || !strcmp(method, "DELETE") || !strcmp(method, "HEAD")
    || !strcmp(method, "OPTIONS");
  if (!known) {
    /* BaseHTTPRequestHandler answers an unknown verb with a
       501 error page and seals nothing (the handler never
       runs). The page and its furniture are the library's
       fixed text, reproduced (Python 3.12's format; the
       Server line names the host Python erin ran under —
       __ERI_PYVER__ is substituted at compile time; the Date
       is the moment, as it is for the interpreter). */
    SB esc = {0};
    for (const char *p = method; *p; p++) {
      if (*p == '&') sb_put(&esc, "&amp;");
      else if (*p == '<') sb_put(&esc, "&lt;");
      else if (*p == '>') sb_put(&esc, "&gt;");
      else sb_putn(&esc, p, 1);
    }
    SB page = {0};
    sb_put(&page, "<!DOCTYPE HTML>\n<html lang=\"en\">\n"
      "    <head>\n        <meta charset=\"utf-8\">\n"
      "        <title>Error response</title>\n    </head>\n"
      "    <body>\n        <h1>Error response</h1>\n"
      "        <p>Error code: 501</p>\n        <p>Message: "
      "Unsupported method ('");
    sb_put(&page, esc.buf ? esc.buf : "");
    sb_put(&page, "').</p>\n        <p>Error code "
      "explanation: 501 - Server does not support this "
      "operation.</p>\n    </body>\n</html>\n");
    char datebuf[64];
    {
      time_t now = time(NULL);
      struct tm tmv;
      gmtime_r(&now, &tmv);
      strftime(datebuf, sizeof datebuf,
               "%a, %d %b %Y %H:%M:%S GMT", &tmv);
    }
    SB resp = {0};
    sb_put(&resp, "HTTP/1.0 501 Unsupported method ('");
    sb_put(&resp, esc.buf ? esc.buf : "");
    sb_put(&resp, "')\r\nServer: BaseHTTP/0.6 Python/"
                  "__ERI_PYVER__\r\nDate: ");
    sb_put(&resp, datebuf);
    sb_put(&resp, "\r\nConnection: close\r\nContent-Type: "
                  "text/html;charset=utf-8\r\n"
                  "Content-Length: ");
    char nb[32];
    snprintf(nb, sizeof nb, "%zu", page.len);
    sb_put(&resp, nb);
    sb_put(&resp, "\r\n\r\n");
    sb_putn(&resp, page.buf, page.len);
    __send_all_fd(cfd, resp.buf, resp.len);
    /* arena: page.buf */ /* arena: resp.buf */ /* arena: raw.buf */
    return 0;
  }
  /* headers (lowercased keys, last wins) + content length */
  Val headers = mk_rec();
  long clength = 0;
  {
    char *p = line_end + 2;
    char *head_end = raw.buf + head_len;
    while (p < head_end) {
      char *e = strstr(p, "\r\n");
      if (!e || e > head_end) e = head_end;
      size_t ll = (size_t)(e - p);
      if (ll == 0) break;
      char *colon = memchr(p, ':', ll);
      if (colon) {
        size_t kl = (size_t)(colon - p);
        char key[1024];
        if (kl >= sizeof key) kl = sizeof key - 1;
        for (size_t i = 0; i < kl; i++)
          key[i] = (char)tolower((unsigned char)p[i]);
        key[kl] = 0;
        const char *vs = colon + 1;
        size_t vl = ll - (size_t)(colon - p) - 1;
        while (vl && (*vs == ' ' || *vs == '\t')) { vs++; vl--; }
        while (vl && (vs[vl - 1] == ' ' || vs[vl - 1] == '\t')) vl--;
        if (!strcmp(key, "content-length")) {
          char tmp[64];
          size_t tl = vl < sizeof tmp - 1 ? vl : sizeof tmp - 1;
          memcpy(tmp, vs, tl); tmp[tl] = 0;
          char *endp = NULL;
          long v = strtol(tmp, &endp, 10);
          clength = (endp && *endp == 0 && endp != tmp) ? v : 0;
        }
        __rec_set_cstr(headers, key, __str_dupn(vs, vl));
      }
      p = e + 2;
    }
  }
  /* body: bytes already past the header block, then the rest */
  SB body = {0};
  size_t have = raw.len - (head_len + 4);
  long want = clength > 0 ? clength : 0;
  if (want > SERVE_MAX_BODY) want = SERVE_MAX_BODY;
  if (have > 0) {
    size_t take = have < (size_t)want ? have : (size_t)want;
    sb_putn(&body, raw.buf + head_len + 4, take);
  }
  while ((long)body.len < want) {
    size_t room = (size_t)(want - (long)body.len);
    if (room > sizeof chunk) room = sizeof chunk;
    ssize_t r = recv(cfd, chunk, room, 0);
    if (r <= 0) break;
    sb_putn(&body, chunk, (size_t)r);
  }
  /* arena: raw.buf */
  /* the request record, in the interpreter's field order */
  char pathbuf[4096];
  snprintf(pathbuf, sizeof pathbuf, "%s", pathraw);
  char querybuf[4096] = {0};
  char *q = strchr(pathbuf, '?');
  if (q) { snprintf(querybuf, sizeof querybuf, "%s", q + 1); *q = 0; }
  Val req = mk_rec();
  __rec_set_cstr(req, "method", mk_str(method));
  __rec_set_cstr(req, "path", mk_str(pathbuf));
  __rec_set_cstr(req, "query", mk_str(querybuf));
  __rec_set_cstr(req, "body",
                 __str_dupn(body.buf ? body.buf : "", body.len));
  __rec_set_cstr(req, "headers", headers);
  /* arena: body.buf */
  /* the handler answers; a fault inside it is a 500 fact,
     exactly as the interpreter's answer() judges it — and the
     handler's own receipts seal before the serve receipt */
  int status = 200;
  const char *ctype_fixed = "text/html; charset=utf-8";
  char *ctype_dyn = NULL;
  SB ans = {0};
  Val hv = __own(handler);
  Val args[1] = { req };
  Val res = VAL_NOTHING;
  int faulted = 0;
  __catch_n++;
  if (setjmp(__catch[__catch_n - 1]) == 0) {
    res = __callv(hv, 1, args);
    __catch_n--;
  } else {
    __catch_n--;
    faulted = 1;
  }
  if (faulted) {
    status = 500;
    ctype_fixed = "text/plain; charset=utf-8";
    sb_put(&ans, "the handler faulted: ");
    /* a host-shaped fault (the division family) is answered
       in its raw words — the interpreter translates host
       faults only at its run boundary, never inside a
       handler (eri3's answer()); a language fault already
       carries its own words in __fault_msg */
    sb_put(&ans, __fault_raw ? __fault_raw : __fault_msg);
    __fault_raw = NULL;
  } else if (__tag(res) == T_STR) {
    status = 200;
    sb_putn(&ans, __str(res), __slen(res));
    __decref(res);
  } else if (__tag(res) == T_REC && !__is_chan(res)) {
    Val sv = VAL_NOTHING, bv = VAL_NOTHING, tv = VAL_NOTHING;
    int has_s = __rec_get(__as_rec(res), "status", &sv);
    int has_b = __rec_get(__as_rec(res), "body", &bv);
    int has_t = __rec_get(__as_rec(res), "type", &tv);
    double snum = has_s ? __num(sv) : 200;
    int ok = (!has_s || (__tag(sv) == T_NUM && snum == (double)(long)snum
                         && snum >= 100 && snum <= 599))
          && (!has_b || __tag(bv) == T_STR)
          && (!has_t || __tag(tv) == T_STR);
    if (ok) {
      status = has_s ? (int)snum : 200;
      if (has_t) ctype_dyn = __dup(__str(tv));
      if (has_b) sb_putn(&ans, __str(bv), __slen(bv));
    } else {
      status = 500;
      ctype_fixed = "text/plain; charset=utf-8";
      sb_put(&ans, "the handler returned a record that is not "
                   "an answer: {status, body, type?} needs a "
                   "whole status between 100 and 599 and a "
                   "text body");
    }
    __decref(res);
  } else {
    status = 500;
    ctype_fixed = "text/plain; charset=utf-8";
    sb_put(&ans, "the handler returned ");
    sb_put(&ans, __type_name_c(res));
    sb_put(&ans, " — a handler returns text, or a record "
                 "{status, body, type?}");
    __decref(res);
  }
  const char *ctype = ctype_dyn ? ctype_dyn : ctype_fixed;
  /* the receipt seals before the response is written (the
     interpreter's order), then the mid-flight flush */
  {
    SB detail = {0};
    sb_put(&detail, "serve ");
    sb_put(&detail, method);
    sb_put(&detail, " ");
    sb_put(&detail, pathbuf);
    char tail[64];
    snprintf(tail, sizeof tail, " -> %d (%zu bytes)", status,
             ans.len);
    sb_put(&detail, tail);
    __eri_receipt("power", detail.buf);
    /* arena: detail.buf */
  }
  __receipts_flush_mid();
  SB resp = {0};
  char head2[4400];
  snprintf(head2, sizeof head2,
           "HTTP/1.0 %d %s\r\nContent-Type: %s\r\n"
           "Content-Length: %zu\r\n\r\n",
           status, __reason_phrase(status), ctype, ans.len);
  sb_put(&resp, head2);
  if (strcmp(method, "HEAD") != 0)
    sb_putn(&resp, ans.buf ? ans.buf : "", ans.len);
  __send_all_fd(cfd, resp.buf, resp.len);
  /* arena: resp.buf */
  /* arena: ans.buf */
  /* arena: ctype_dyn */
  (void)port;
  return 1;
}

static Val __b_serve(int argc, Val portv, Val handv, Val limitv) {
  if (__par_active)
    die("PARALLEL REFUSED: 'serve' cannot run inside a "
        "branch — a server is a socket held open in the "
        "present tense");
  __need("serve", "serve");
  if (argc != 2 && argc != 3)
    die("serve takes a port and a handler — serve(8791, "
        "on_request), with an optional request limit as a "
        "third argument");
  if (__tag(portv) != T_NUM || __num(portv) != (double)(long)__num(portv)
      || __num(portv) < 1 || __num(portv) > 65535) {
    SB m = {0};
    sb_put(&m, "serve port must be a whole number between 1 "
               "and 65535, got ");
    sb_put(&m, __fmt(portv));
    die(m.buf);
  }
  long port = (long)__num(portv);
  if (__tag(handv) != T_FUNC) {
    SB m = {0};
    sb_put(&m, "serve handler must be a function — "
               "serve(port, on_request), got ");
    sb_put(&m, __type_name_c(handv));
    die(m.buf);
  }
  FnObj *fo = (FnObj *)__ptr(handv);
  if (fo->arity != 1) {
    char b[4400];
    snprintf(b, sizeof b, "serve handler %s() takes %d "
             "arguments — a handler takes exactly one, the "
             "request record", fo->name, (int)fo->arity);
    die(b);
  }
  long limit = 0;
  int has_limit = 0;
  if (argc == 3) {
    if (__tag(limitv) != T_NUM
        || __num(limitv) != (double)(long)__num(limitv)
        || __num(limitv) < 0) {
      SB m = {0};
      sb_put(&m, "serve limit must be a whole number of "
                 "requests, 0 or more, got ");
      sb_put(&m, __fmt(limitv));
      die(m.buf);
    }
    limit = (long)__num(limitv);
    has_limit = 1;
  }
  /* a declared serve budget caps the run (the interpreter's
     min() over the remaining budget; not a BUDGET fault) */
  if (__retain_declared)
    die("serve with a 'retain' rule in force is refused by "
        "name on the native backend — testimony segmentation "
        "is a serving-run discipline the native backend does "
        "not carry (SPEC §12, D-native-completeness-3); the "
        "interpreter carries it");
  PBudget *bud = __budget_find("serve", 0);
  if (bud && bud->has_limit) {
    long remaining = bud->limit - bud->spent;
    if (remaining < 0) remaining = 0;
    limit = has_limit ? (limit < remaining ? limit : remaining)
                      : remaining;
    has_limit = 1;
  }
  int lfd = socket(AF_INET, SOCK_STREAM, 0);
  if (lfd < 0) {
    char b[4400];
    snprintf(b, sizeof b, "serve could not bind port %ld: %s",
             port, strerror(errno));
    die(b);
  }
  int one = 1;
  setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  struct sockaddr_in addr;
  memset(&addr, 0, sizeof addr);
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = INADDR_ANY;
  addr.sin_port = htons((uint16_t)port);
  if (bind(lfd, (struct sockaddr *)&addr, sizeof addr) < 0
      || listen(lfd, 128) < 0) {
    char b[4400];
    snprintf(b, sizeof b, "serve could not bind port %ld: %s",
             port, strerror(errno));
    close(lfd);
    die(b);
  }
  signal(SIGPIPE, SIG_IGN);
  struct sigaction sa, old_term, old_int;
  memset(&sa, 0, sizeof sa);
  sa.sa_handler = __serve_sig;
  sigemptyset(&sa.sa_mask);
  sigaction(SIGTERM, &sa, &old_term);
  sigaction(SIGINT, &sa, &old_int);
  __serve_stop = 0;
  {
    char b[128];
    snprintf(b, sizeof b, "serve listening on port %ld", port);
    __eri_receipt("power", b);
  }
  __receipts_flush_mid();
  long count = 0;
  while (!__serve_stop) {
    /* a limit of 0 is no limit (the interpreter's `if limit`
       is falsy at 0 — serve(8799, h, 0) serves until stopped) */
    if (has_limit && limit > 0 && count >= limit) break;
    struct pollfd pfd = { lfd, POLLIN, 0 };
    int pr = poll(&pfd, 1, 100);
    if (pr < 0) { if (errno == EINTR) continue; break; }
    if (pr == 0) continue;
    if (!(pfd.revents & POLLIN)) continue;
    int cfd = accept(lfd, NULL, NULL);
    if (cfd < 0) continue;
    struct timeval tv = { 30, 0 };
    setsockopt(cfd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    if (__serve_one(cfd, handv, port)) {
      count++;
      PBudget *b2 = __budget_find("serve", 1);
      if (b2) b2->spent += 1;
    }
    close(cfd);
  }
  close(lfd);
  sigaction(SIGTERM, &old_term, NULL);
  sigaction(SIGINT, &old_int, NULL);
  {
    char b[256];
    snprintf(b, sizeof b, "serve stopped on port %ld — %ld "
             "request(s) served", port, count);
    __eri_receipt("power", b);
  }
  __receipts_flush_mid();
  return mk_num((double)count);
}

/* --------------------- channels -------------------------- */
typedef struct {
  void *owner;         /* the channel record's Rec pointer */
  long id;
  char *url;
  int sock;            /* -1 when the transport is TLS (ssl) */
  void *ssl;           /* SSL* under __OLA_SSL, else NULL */
  int closed;
  double timeout_ms;
  char timeout_fmt[64];
  char tls[24];        /* "system" | "insecure_UNSAFE" */
  unsigned char *rbuf; /* handshake overrun: frame bytes read */
  size_t rlen, roff;   /* with the handshake answer (repair) */
} ChanObj;
#define MAX_CHANS 4096
static ChanObj __chans[MAX_CHANS];
static long __nchans = 0;

static char *__chan_fmt(Val v) {
  Rec *r = __as_rec(v);
  for (long i = 0; i < __nchans; i++) {
    if (__chans[i].owner == (void *)r) {
      SB sb = {0};
      char head[64];
      snprintf(head, sizeof head, "<channel #%ld ", __chans[i].id);
      sb_put(&sb, head);
      sb_put(&sb, __chans[i].url);
      sb_put(&sb, __chans[i].closed ? " (closed)>" : " (open)>");
      return sb.buf;
    }
  }
  return __dup("<channel>");
}

static ChanObj *__chan_of(Val v, const char *who) {
  if (!__is_chan(v)) {
    SB m = {0};
    sb_put(&m, who);
    sb_put(&m, " needs a channel — a value from ws_connect() "
               "— got ");
    sb_put(&m, __type_name_c(v));
    sb_put(&m, "; a channel is a live handle, not data that "
               "can be built by hand");
    die(m.buf);
  }
  Rec *r = __as_rec(v);
  for (long i = 0; i < __nchans; i++)
    if (__chans[i].owner == (void *)r) return &__chans[i];
  die("internal: channel without a table row");
  return NULL;
}

static void __chan_close_sock(ChanObj *c) {
#ifdef __OLA_SSL
  if (c->ssl) { SSL_free((SSL *)c->ssl); c->ssl = NULL; }
#endif
  if (c->sock >= 0) { close(c->sock); c->sock = -1; }
}

/* the transport: one socket, optionally wrapped in TLS */
static int __ws_write(ChanObj *c, const char *buf, size_t n,
                      char *err, size_t errcap) {
  size_t off = 0;
  while (off < n) {
#ifdef __OLA_SSL
    if (c->ssl) {
      int w = SSL_write((SSL *)c->ssl, buf + off, (int)(n - off));
      if (w <= 0) {
        unsigned long e = ERR_get_error();
        if (e) { ERR_error_string_n(e, err, errcap); return -1; }
        __os_err(err, errcap, errno, NULL);
        return -1;
      }
      off += (size_t)w;
      continue;
    }
#endif
    ssize_t w = send(c->sock, buf + off, n - off, MSG_NOSIGNAL);
    if (w < 0) {
      if (errno == EAGAIN || errno == EWOULDBLOCK) {
        snprintf(err, errcap, "timed out");
        return -1;
      }
      __os_err(err, errcap, errno, NULL);
      return -1;
    }
    off += (size_t)w;
  }
  return 0;
}

/* read exactly n bytes: 0 ok, 1 peer-closed, -1 error (err) */
static int __ws_read_exact(ChanObj *c, unsigned char *buf,
                           size_t n, char *err, size_t errcap) {
  size_t off = 0;
  /* Frame bytes the handshake read overran into are served
     first — a peer may send its first frame in the same
     segment as the handshake answer; discarding them lost
     whole messages depending on packet timing. */
  while (off < n && c->rbuf && c->roff < c->rlen) {
    size_t m = c->rlen - c->roff;
    if (m > n - off) m = n - off;
    memcpy(buf + off, c->rbuf + c->roff, m);
    c->roff += m; off += m;
  }
  while (off < n) {
#ifdef __OLA_SSL
    if (c->ssl) {
      int r = SSL_read((SSL *)c->ssl, buf + off, (int)(n - off));
      if (r <= 0) {
        int se = SSL_get_error((SSL *)c->ssl, r);
        if (se == SSL_ERROR_ZERO_RETURN) return 1;
        unsigned long e = ERR_get_error();
        if (e) { ERR_error_string_n(e, err, errcap); return -1; }
        snprintf(err, errcap, "timed out");
        return -1;
      }
      off += (size_t)r;
      continue;
    }
#endif
    ssize_t r = recv(c->sock, buf + off, n - off, 0);
    if (r == 0) return 1;
    if (r < 0) {
      if (errno == EAGAIN || errno == EWOULDBLOCK) {
        snprintf(err, errcap, "timed out");
        return -1;
      }
      __os_err(err, errcap, errno, NULL);
      return -1;
    }
    off += (size_t)r;
  }
  return 0;
}

static int __ws_send_frame(ChanObj *c, int opcode,
                           const unsigned char *payload,
                           size_t n, char *err, size_t errcap) {
  unsigned char mask[4];
  __rand_bytes(mask, 4);
  unsigned char head[14];
  size_t hl = 0;
  head[hl++] = (unsigned char)(0x80 | opcode);
  if (n < 126) {
    head[hl++] = (unsigned char)(0x80 | n);
  } else if (n < 65536) {
    head[hl++] = 0x80 | 126;
    head[hl++] = (unsigned char)(n >> 8);
    head[hl++] = (unsigned char)n;
  } else {
    head[hl++] = 0x80 | 127;
    for (int i = 7; i >= 0; i--)
      head[hl++] = (unsigned char)((uint64_t)n >> (8 * i));
  }
  memcpy(head + hl, mask, 4);
  hl += 4;
  if (__ws_write(c, (const char *)head, hl, err, errcap) < 0)
    return -1;
  size_t off = 0;
  unsigned char buf[8192];
  while (off < n) {
    size_t m = n - off;
    if (m > sizeof buf) m = sizeof buf;
    for (size_t i = 0; i < m; i++)
      buf[i] = payload[off + i] ^ mask[(off + i) % 4];
    if (__ws_write(c, (const char *)buf, m, err, errcap) < 0)
      return -1;
    off += m;
  }
  return 0;
}

/* read one frame: 0 ok, 1 peer-closed, -1 error (err holds
   the interpreter's words for the failure) */
static int __ws_read_frame(ChanObj *c, int *fin, int *opcode,
                           SB *payload, char *err,
                           size_t errcap) {
  unsigned char h[2];
  int rc = __ws_read_exact(c, h, 2, err, errcap);
  if (rc == 1) {
    snprintf(err, errcap, "the peer closed the channel");
    return -1;
  }
  if (rc < 0) return -1;
  *fin = (h[0] & 0x80) != 0;
  *opcode = h[0] & 0x0F;
  uint64_t n = h[1] & 0x7F;
  int masked = (h[1] & 0x80) != 0;
  if (n == 126) {
    unsigned char e[2];
    rc = __ws_read_exact(c, e, 2, err, errcap);
    if (rc == 1) { snprintf(err, errcap, "the peer closed the channel"); return -1; }
    if (rc < 0) return -1;
    n = ((uint64_t)e[0] << 8) | e[1];
  } else if (n == 127) {
    unsigned char e[8];
    rc = __ws_read_exact(c, e, 8, err, errcap);
    if (rc == 1) { snprintf(err, errcap, "the peer closed the channel"); return -1; }
    if (rc < 0) return -1;
    n = 0;
    for (int i = 0; i < 8; i++) n = (n << 8) | e[i];
  }
  unsigned char mask[4] = {0, 0, 0, 0};
  if (masked) {
    rc = __ws_read_exact(c, mask, 4, err, errcap);
    if (rc == 1) { snprintf(err, errcap, "the peer closed the channel"); return -1; }
    if (rc < 0) return -1;
  }
  size_t base = payload->len;
  size_t got = 0;
  unsigned char buf[8192];
  while (got < n) {
    size_t want = (size_t)(n - got);
    if (want > sizeof buf) want = sizeof buf;
    rc = __ws_read_exact(c, buf, want, err, errcap);
    if (rc == 1) { snprintf(err, errcap, "the peer closed the channel"); return -1; }
    if (rc < 0) return -1;
    for (size_t i = 0; i < want; i++)
      buf[i] ^= mask[(got + i) % 4];
    sb_putn(payload, (const char *)buf, want);
    got += want;
  }
  (void)base;
  return 0;
}

/* open a WebSocket transport + handshake. On failure returns
   NULL and err holds the reason (the caller wraps it in
   CHANNEL REFUSED); a non-ws scheme dies directly, in the
   interpreter's unwrapped words. */
static ChanObj *__ws_open(const char *url, double timeout_ms,
                          const char *tls_trust, char *err,
                          size_t errcap) {
  const char *scheme_end = strstr(url, "://");
  char scheme[8] = {0};
  if (scheme_end && (size_t)(scheme_end - url) < sizeof scheme) {
    memcpy(scheme, url, (size_t)(scheme_end - url));
  }
  int secure = !strcmp(scheme, "wss");
  if (strcmp(scheme, "ws") && !secure) {
    SB m = {0};
    sb_put(&m, "a WebSocket channel only speaks ws and wss, "
               "got '");
    sb_put(&m, url);
    sb_put(&m, "'");
    die(m.buf);
  }
  const char *auth = scheme_end + 3;
  const char *aend = auth;
  while (*aend && *aend != '/' && *aend != '?' && *aend != '#')
    aend++;
  char authority[1024];
  size_t al = (size_t)(aend - auth);
  if (al >= sizeof authority) al = sizeof authority - 1;
  memcpy(authority, auth, al);
  authority[al] = 0;
  char *at = strrchr(authority, '@');
  char *hostport = at ? at + 1 : authority;
  char host[1024];
  long port = 0;
  int has_port = 0;
  if (hostport[0] == '[') {
    char *rb = strchr(hostport, ']');
    size_t hl = rb ? (size_t)(rb - hostport - 1) : strlen(hostport);
    if (hl >= sizeof host) hl = sizeof host - 1;
    memcpy(host, hostport + 1, hl);
    host[hl] = 0;
    if (rb && rb[1] == ':') {
      port = strtol(rb + 2, NULL, 10);
      has_port = 1;
    }
  } else {
    char *colon = strrchr(hostport, ':');
    if (colon) {
      size_t hl = (size_t)(colon - hostport);
      if (hl >= sizeof host) hl = sizeof host - 1;
      memcpy(host, hostport, hl);
      host[hl] = 0;
      port = strtol(colon + 1, NULL, 10);
      has_port = 1;
    } else {
      snprintf(host, sizeof host, "%s", hostport);
    }
  }
  for (char *p = host; *p; p++) *p = (char)tolower((unsigned char)*p);
  if (!has_port) port = secure ? 443 : 80;
  char target[4400];
  {
    const char *rest = aend;
    const char *hash = strchr(rest, '#');
    size_t rl = hash ? (size_t)(hash - rest) : strlen(rest);
    if (rl == 0) {
      snprintf(target, sizeof target, "/");
    } else if (rest[0] == '?') {
      snprintf(target, sizeof target, "/%.*s", (int)rl, rest);
    } else {
      snprintf(target, sizeof target, "%.*s", (int)rl, rest);
    }
  }
  /* connect, with the declared timeout on every operation */
  char portstr[16];
  snprintf(portstr, sizeof portstr, "%ld", port);
  struct addrinfo hints, *res = NULL, *ai;
  memset(&hints, 0, sizeof hints);
  hints.ai_family = AF_UNSPEC;
  hints.ai_socktype = SOCK_STREAM;
  int gai = getaddrinfo(host, portstr, &hints, &res);
  if (gai != 0 || !res) {
    snprintf(err, errcap, "[Errno %d] %s", gai, gai_strerror(gai));
    if (res) freeaddrinfo(res);
    return NULL;
  }
  int sock = -1;
  int last_err = ECONNREFUSED;
  long tms = (long)timeout_ms;
  if (tms < 1) tms = 1;
  for (ai = res; ai; ai = ai->ai_next) {
    sock = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
    if (sock < 0) { last_err = errno; continue; }
    int flags = fcntl(sock, F_GETFL, 0);
    fcntl(sock, F_SETFL, flags | O_NONBLOCK);
    int cr = connect(sock, ai->ai_addr, ai->ai_addrlen);
    if (cr < 0 && errno == EINPROGRESS) {
      struct pollfd pfd = { sock, POLLOUT, 0 };
      int pr = poll(&pfd, 1, (int)tms);
      if (pr > 0) {
        int soerr = 0;
        socklen_t sl = sizeof soerr;
        getsockopt(sock, SOL_SOCKET, SO_ERROR, &soerr, &sl);
        if (soerr == 0) cr = 0;
        else { errno = soerr; cr = -1; }
      } else if (pr == 0) {
        errno = ETIMEDOUT;
        cr = -1;
      }
    }
    if (cr == 0) break;
    last_err = errno;
    close(sock);
    sock = -1;
  }
  freeaddrinfo(res);
  if (sock < 0) {
    if (last_err == ETIMEDOUT)
      snprintf(err, errcap, "timed out");
    else
      __os_err(err, errcap, last_err, NULL);
    return NULL;
  }
  {
    int flags = fcntl(sock, F_GETFL, 0);
    fcntl(sock, F_SETFL, flags & ~O_NONBLOCK);
    struct timeval tv;
    tv.tv_sec = tms / 1000;
    tv.tv_usec = (tms % 1000) * 1000;
    if (tv.tv_sec == 0 && tv.tv_usec == 0) tv.tv_usec = 1000;
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
  }
  signal(SIGPIPE, SIG_IGN);
  ChanObj *c = calloc(1, sizeof(ChanObj));
  c->sock = sock;
  c->ssl = NULL;
  c->timeout_ms = timeout_ms;
  snprintf(c->tls, sizeof c->tls, "%s", tls_trust);
#ifdef __OLA_SSL
  if (secure) {
    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());
    if (!ctx) {
      snprintf(err, errcap, "TLS is unavailable in this build");
      close(sock); free(c);
      return NULL;
    }
    if (strcmp(tls_trust, "insecure_UNSAFE") != 0) {
      SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
      SSL_CTX_set_default_verify_paths(ctx);
    }
    SSL *ssl = SSL_new(ctx);
    SSL_set_fd(ssl, sock);
    SSL_set_tlsext_host_name(ssl, host);
    if (strcmp(tls_trust, "insecure_UNSAFE") != 0) {
      X509_VERIFY_PARAM *prm = SSL_get0_param(ssl);
      X509_VERIFY_PARAM_set_hostflags(prm,
          X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
      X509_VERIFY_PARAM_set1_host(prm, host, 0);
    }
    if (SSL_connect(ssl) != 1) {
      unsigned long e = ERR_get_error();
      if (e) ERR_error_string_n(e, err, errcap);
      else snprintf(err, errcap, "the TLS handshake failed");
      SSL_free(ssl);
      SSL_CTX_free(ctx);
      close(sock); free(c);
      return NULL;
    }
    c->ssl = ssl;
    /* the context is intentionally left allocated with the
       connection (one context per channel; the process is
       the channel's lifetime) */
    (void)ctx;
  }
#else
  if (secure) {
    snprintf(err, errcap, "wss needs TLS, and this native "
             "build was compiled without OpenSSL");
    close(sock); free(c);
    return NULL;
  }
#endif
  /* the handshake */
  unsigned char key_raw[16];
  __rand_bytes(key_raw, 16);
  char key[32];
  __b64(key_raw, 16, key);
  SB hs = {0};
  sb_put(&hs, "GET ");
  sb_put(&hs, target);
  sb_put(&hs, " HTTP/1.1\r\nHost: ");
  sb_put(&hs, host);
  if (has_port) {
    char pb[24];
    snprintf(pb, sizeof pb, ":%ld", port);
    sb_put(&hs, pb);
  }
  sb_put(&hs, "\r\nUpgrade: websocket\r\nConnection: "
              "Upgrade\r\nSec-WebSocket-Key: ");
  sb_put(&hs, key);
  sb_put(&hs, "\r\nSec-WebSocket-Version: 13\r\n\r\n");
  if (__ws_write(c, hs.buf, hs.len, err, errcap) < 0) {
    /* arena: hs.buf */
    __chan_close_sock(c);
    free(c);
    return NULL;
  }
  /* arena: hs.buf */
  SB head = {0};
  int failed = 0;
  while (!head.buf || !strstr(head.buf, "\r\n\r\n")) {
    unsigned char chb[4096];
    int rc;
#ifdef __OLA_SSL
    if (c->ssl) {
      int r = SSL_read((SSL *)c->ssl, chb, sizeof chb);
      rc = r > 0 ? 0 : 1;
      if (r > 0) sb_putn(&head, (const char *)chb, (size_t)r);
    } else
#endif
    {
      ssize_t r = recv(sock, chb, sizeof chb, 0);
      rc = r > 0 ? 0 : 1;
      if (r > 0) sb_putn(&head, (const char *)chb, (size_t)r);
    }
    if (rc == 1) {
      snprintf(err, errcap, "the peer closed during the "
                            "handshake");
      failed = 1;
      break;
    }
    if (head.len > 65536) {
      snprintf(err, errcap, "the handshake answer was "
                            "unreasonably large");
      failed = 1;
      break;
    }
  }
  if (failed) {
    /* arena: head.buf */
    __chan_close_sock(c);
    free(c);
    return NULL;
  }
  char *hend = strstr(head.buf, "\r\n\r\n");
  if (hend) {
    size_t hoff = (size_t)(hend - head.buf) + 4;
    if (head.len > hoff) {
      c->rlen = head.len - hoff;
      c->rbuf = malloc(c->rlen);
      if (c->rbuf) memcpy(c->rbuf, head.buf + hoff, c->rlen);
      else c->rlen = 0;
      c->roff = 0;
    }
  }
  *hend = 0;
  char *nl = strstr(head.buf, "\r\n");
  char status_line[1024];
  size_t sll = nl ? (size_t)(nl - head.buf) : strlen(head.buf);
  if (sll >= sizeof status_line) sll = sizeof status_line - 1;
  memcpy(status_line, head.buf, sll);
  status_line[sll] = 0;
  if (!strstr(status_line, " 101")) {
    snprintf(err, errcap, "the peer refused the handshake: %s",
             status_line);
    /* arena: head.buf */
    __chan_close_sock(c);
    free(c);
    return NULL;
  }
  unsigned char digest[20];
  {
    SB kb = {0};
    sb_put(&kb, key);
    sb_put(&kb, "258EAFA5-E914-47DA-95CA-C5AB0DC85B11");
    __sha1((const unsigned char *)kb.buf, kb.len, digest);
    /* arena: kb.buf */
  }
  char expect[32];
  __b64(digest, 20, expect);
  int proven = 0;
  {
    /* the interpreter searches the whole head, case-blind */
    SB low = {0};
    for (size_t i = 0; i < head.len && head.buf[i]; i++)
      sb_putn(&low, (const char[]){(char)tolower(
          (unsigned char)head.buf[i])}, 1);
    SB needle = {0};
    sb_put(&needle, "sec-websocket-accept: ");
    sb_put(&needle, expect);
    SB nlow = {0};
    for (size_t i = 0; i < needle.len; i++)
      sb_putn(&nlow, (const char[]){(char)tolower(
          (unsigned char)needle.buf[i])}, 1);
    proven = low.buf && nlow.buf && strstr(low.buf, nlow.buf) != NULL;
    /* arena: low.buf */
    /* arena: needle.buf */
    /* arena: nlow.buf */
  }
  /* arena: head.buf */
  if (!proven) {
    snprintf(err, errcap, "the peer's handshake answer did "
             "not prove it speaks WebSocket (bad "
             "Sec-WebSocket-Accept)");
    __chan_close_sock(c);
    free(c);
    return NULL;
  }
  return c;
}

/* the options record (ws_connect): only timeout_ms and
   tls_trust may appear — judged in the interpreter's words */
static void __ws_opts(Val opts, const char *who, double *tms,
                      char *tms_fmt, size_t fmtcap,
                      const char **trust) {
  *tms = 15000;
  snprintf(tms_fmt, fmtcap, "15000");
  *trust = "system";
  if (__tag(opts) == T_NOTHING) return;
  if (__tag(opts) != T_REC || __is_chan(opts)) {
    SB m = {0};
    sb_put(&m, who);
    sb_put(&m, " options must be a record — {timeout_ms: "
               "5000, tls_trust: \"system\"} — got ");
    sb_put(&m, __type_name_c(opts));
    die(m.buf);
  }
  Rec *r = __as_rec(opts);
  for (size_t i = 0; i < r->len; i++) {
    const char *k = r->keys[i];
    if (strcmp(k, "timeout_ms") && strcmp(k, "tls_trust")) {
      SB m = {0};
      sb_put(&m, who);
      sb_put(&m, " has no option called '");
      sb_put(&m, k);
      sb_put(&m, "' — the options are timeout_ms and "
                 "tls_trust");
      die(m.buf);
    }
  }
  for (size_t i = 0; i < r->len; i++) {
    const char *k = r->keys[i];
    Val v = r->vals[i];
    if (!strcmp(k, "timeout_ms")) {
      if (__tag(v) != T_NUM || __num(v) <= 0) {
        SB m = {0};
        sb_put(&m, who);
        sb_put(&m, " timeout_ms must be a positive number "
                   "of milliseconds, got ");
        sb_put(&m, __fmt(v));
        die(m.buf);
      }
      *tms = __num(v);
      snprintf(tms_fmt, fmtcap, "%s", __fmt(v));
    } else if (!strcmp(k, "tls_trust")) {
      const char *t = __tag(v) == T_STR ? __str(v) : NULL;
      if (!t || (strcmp(t, "system") && strcmp(t, "insecure_UNSAFE"))) {
        SB m = {0};
        sb_put(&m, who);
        sb_put(&m, " tls_trust must be \"system\" (verify, "
                   "the default) or \"insecure_UNSAFE\" (do "
                   "not verify — unsafe, and named so), got ");
        sb_put(&m, __fmt(v));
        die(m.buf);
      }
      *trust = t;
    }
  }
}

static Val __b_ws_connect(int argc, Val urlv, Val optsv) {
  if (__par_active)
    die("PARALLEL REFUSED: 'ws_connect' cannot run inside a "
        "branch — a live channel's testimony depends on when "
        "it runs");
  __need("net", "ws_connect");
  if (argc != 1 && argc != 2)
    die("ws_connect takes a URL — ws_connect(url), with an "
        "optional options record as a second argument");
  if (__tag(urlv) != T_STR) {
    SB m = {0};
    sb_put(&m, "ws_connect expects a URL (text), got ");
    sb_put(&m, __fmt(urlv));
    die(m.buf);
  }
  double tms;
  char tms_fmt[64];
  const char *trust;
  __ws_opts(argc == 2 ? optsv : VAL_NOTHING, "ws_connect",
            &tms, tms_fmt, sizeof tms_fmt, &trust);
  __spend("net", 1);
  char err[1200];
  err[0] = 0;
  ChanObj *c = __ws_open(__str(urlv), tms, trust, err,
                         sizeof err);
  if (!c) {
    SB m = {0};
    sb_put(&m, "CHANNEL REFUSED: ws_connect could not open ");
    sb_put(&m, __str(urlv));
    sb_put(&m, ": ");
    sb_put(&m, err);
    die(m.buf);
  }
  if (__nchans >= MAX_CHANS) die("internal: channel table full");
  long id = __nchans + 1;
  Val chv = mk_rec();
  __as_rec(chv)->shape = CHAN_SHAPE;
  ChanObj *row = &__chans[__nchans++];
  *row = *c;
  free(c);
  row->owner = __ptr(chv);
  row->id = id;
  row->url = __dup(__str(urlv));
  row->closed = 0;
  snprintf(row->timeout_fmt, sizeof row->timeout_fmt, "%s",
           tms_fmt);
  /* the receipt: detail names the channel; data seals the
     url, the id and the declared terms — the interpreter's
     record exactly */
  SB detail = {0};
  sb_put(&detail, "ws_connect ");
  sb_put(&detail, __str(urlv));
  char tail[64];
  snprintf(tail, sizeof tail, " -> channel #%ld", id);
  sb_put(&detail, tail);
  if (!strcmp(trust, "insecure_UNSAFE")
      && strstr(__str(urlv), "wss://") == __str(urlv))
    sb_put(&detail, " [TLS INSECURE_UNSAFE: certificate NOT "
                    "verified]");
  SB data = {0};
  sb_put(&data, "{\"channel\": ");
  char nb[32];
  snprintf(nb, sizeof nb, "%ld", id);
  sb_put(&data, nb);
  sb_put(&data, ", \"timeout_ms\": ");
  sb_put(&data, tms_fmt);
  sb_put(&data, ", \"tls_trust\": ");
  {
    SB one = {0};
    __json_dump_str(&one, trust, strlen(trust));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, ", \"url\": ");
  {
    SB one = {0};
    __json_dump_str(&one, __str(urlv), __slen(urlv));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, "}");
  __eri_receipt_d("power", detail.buf, data.buf);
  /* arena: detail.buf */
  /* arena: data.buf */
  __decref(urlv);
  if (argc == 2) __decref(optsv);
  return chv;
}

static Val __b_ws_send(int argc, Val chv, Val msgv) {
  if (__par_active)
    die("PARALLEL REFUSED: 'ws_send' cannot run inside a "
        "branch — a live channel's testimony depends on when "
        "it runs");
  __need("net", "ws_send");
  if (argc != 2)
    die("ws_send takes a channel and a message — "
        "ws_send(channel, text)");
  ChanObj *c = __chan_of(chv, "ws_send");
  if (__tag(msgv) != T_STR) {
    SB m = {0};
    sb_put(&m, "ws_send message must be text, got ");
    sb_put(&m, __fmt(msgv));
    die(m.buf);
  }
  if (c->closed) {
    char b[4400];
    snprintf(b, sizeof b, "CHANNEL CLOSED: channel #%ld to "
             "%s is closed — ws_send cannot send on it",
             c->id, c->url);
    die(b);
  }
  __spend("net", 1);
  size_t n = __slen(msgv);
  unsigned char dig[32];
  __sha256((const unsigned char *)__str(msgv), n, dig);
  char hex[65];
  __hex(dig, 32, hex);
  char err[1200];
  err[0] = 0;
  int ok = __ws_send_frame(c, 1,
             (const unsigned char *)__str(msgv), n, err,
             sizeof err) == 0;
  const char *errtxt = "";
  if (!ok) {
    c->closed = 1;
    __chan_close_sock(c);
    errtxt = err;
  }
  SB detail = {0};
  char head[96];
  if (ok) {
    snprintf(head, sizeof head, "ws_send channel #%ld -> %zu "
             "bytes sent", c->id, n);
  } else {
    snprintf(head, sizeof head, "ws_send channel #%ld -> "
             "failed (peer gone)", c->id);
  }
  sb_put(&detail, head);
  SB data = {0};
  sb_put(&data, "{\"channel\": ");
  char nb[32];
  snprintf(nb, sizeof nb, "%ld", c->id);
  sb_put(&data, nb);
  sb_put(&data, ", \"error\": ");
  {
    SB one = {0};
    __json_dump_str(&one, errtxt, strlen(errtxt));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, ok ? ", \"ok\": true" : ", \"ok\": false");
  sb_put(&data, ", \"sent_bytes\": ");
  snprintf(nb, sizeof nb, "%zu", n);
  sb_put(&data, nb);
  sb_put(&data, ", \"sent_sha256\": \"");
  sb_put(&data, hex);
  sb_put(&data, "\", \"url\": ");
  {
    SB one = {0};
    __json_dump_str(&one, c->url, strlen(c->url));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, "}");
  __eri_receipt_d("power", detail.buf, data.buf);
  /* arena: detail.buf */
  /* arena: data.buf */
  __decref(chv);
  __decref(msgv);
  return mk_bool(ok);
}

static Val __b_ws_receive(int argc, Val chv) {
  if (__par_active)
    die("PARALLEL REFUSED: 'ws_receive' cannot run inside a "
        "branch — a live channel's testimony depends on when "
        "it runs");
  __need("net", "ws_receive");
  if (argc != 1)
    die("ws_receive takes one channel — ws_receive(channel)");
  ChanObj *c = __chan_of(chv, "ws_receive");
  if (c->closed) {
    Val r = mk_rec();
    __rec_set_cstr(r, "ok", mk_bool(0));
    __rec_set_cstr(r, "received", mk_str(""));
    __rec_set_cstr(r, "error", mk_str("the channel is closed"));
    __rec_set_cstr(r, "closed", mk_bool(1));
    __decref(chv);
    return r;
  }
  __spend("net", 1);
  SB received = {0};
  int started = 0, closed = 0, ok = 0;
  char err[1200];
  err[0] = 0;
  for (;;) {
    int fin = 0, opcode = 0;
    SB payload = {0};
    char ferr[1200];
    ferr[0] = 0;
    int rc = __ws_read_frame(c, &fin, &opcode, &payload, ferr,
                             sizeof ferr);
    if (rc < 0) {
      snprintf(err, sizeof err, "%s", ferr);
      closed = strcmp(err, "timed out") != 0;
      /* arena: payload.buf */
      break;
    }
    if (opcode == 8) {
      closed = 1;
      snprintf(err, sizeof err, "%s",
               started ? "the peer closed the channel "
                         "mid-message"
                       : "the peer closed the channel");
      /* arena: payload.buf */
      break;
    }
    if (opcode == 9) {
      char perr[1200];
      if (__ws_send_frame(c, 10,
              (const unsigned char *)(payload.buf
                  ? payload.buf : ""), payload.len, perr,
              sizeof perr) < 0) {
        snprintf(err, sizeof err, "%s", perr);
        closed = strcmp(err, "timed out") != 0;
        /* arena: payload.buf */
        break;
      }
      /* arena: payload.buf */
      continue;
    }
    if (opcode == 0 || opcode == 1 || opcode == 2) {
      started = 1;
      if (payload.buf) sb_putn(&received, payload.buf, payload.len);
      /* arena: payload.buf */
      if (fin) { ok = 1; err[0] = 0; break; }
      continue;
    }
    /* arena: payload.buf */
  }
  if (closed) {
    c->closed = 1;
    __chan_close_sock(c);
  }
  size_t nbytes = received.len;
  unsigned char dig[32];
  __sha256((const unsigned char *)(received.buf
             ? received.buf : ""), nbytes, dig);
  char hex[65];
  __hex(dig, 32, hex);
  Val received_v = __str_dupn(received.buf ? received.buf : "",
                              nbytes);
  size_t nchars = 0;
  for (size_t ci = 0; ci < nbytes; ci++)
    if (((unsigned char)(received.buf ? received.buf : "")[ci] & 0xC0) != 0x80) nchars++;
  SB detail = {0};
  char head[128];
  if (ok) {
    snprintf(head, sizeof head, "ws_receive channel #%ld -> "
             "%zu chars received", c->id, nchars);
  } else if (closed) {
    snprintf(head, sizeof head, "ws_receive channel #%ld -> "
             "closed", c->id);
  } else {
    snprintf(head, sizeof head, "ws_receive channel #%ld -> "
             "no message (%s)", c->id, err);
  }
  sb_put(&detail, head);
  SB data = {0};
  sb_put(&data, "{\"channel\": ");
  char nb[32];
  snprintf(nb, sizeof nb, "%ld", c->id);
  sb_put(&data, nb);
  sb_put(&data, closed ? ", \"closed\": true"
                       : ", \"closed\": false");
  sb_put(&data, ", \"error\": ");
  {
    SB one = {0};
    __json_dump_str(&one, err, strlen(err));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, ok ? ", \"ok\": true" : ", \"ok\": false");
  sb_put(&data, ", \"received\": ");
  {
    SB one = {0};
    __json_dump_str(&one, __str(received_v), __slen(received_v));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, ", \"recv_bytes\": ");
  snprintf(nb, sizeof nb, "%zu", nbytes);
  sb_put(&data, nb);
  sb_put(&data, ", \"recv_sha256\": \"");
  sb_put(&data, hex);
  sb_put(&data, "\", \"url\": ");
  {
    SB one = {0};
    __json_dump_str(&one, c->url, strlen(c->url));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, "}");
  __eri_receipt_d("power", detail.buf, data.buf);
  /* arena: detail.buf */
  /* arena: data.buf */
  /* arena: received.buf */
  Val r = mk_rec();
  __rec_set_cstr(r, "ok", mk_bool(ok));
  __rec_set_cstr(r, "received", received_v);
  __rec_set_cstr(r, "error", mk_str(err));
  __rec_set_cstr(r, "closed", mk_bool(closed));
  __decref(chv);
  return r;
}

static Val __b_ws_close(int argc, Val chv) {
  if (__par_active)
    die("PARALLEL REFUSED: 'ws_close' cannot run inside a "
        "branch — a live channel's testimony depends on when "
        "it runs");
  __need("net", "ws_close");
  if (argc != 1)
    die("ws_close takes one channel — ws_close(channel)");
  ChanObj *c = __chan_of(chv, "ws_close");
  if (c->closed) {
    __decref(chv);
    return mk_bool(0);
  }
  c->closed = 1;
  {
    char err[256];
    __ws_send_frame(c, 8, (const unsigned char *)"", 0, err,
                    sizeof err);
  }
  __chan_close_sock(c);
  SB detail = {0};
  char head[96];
  snprintf(head, sizeof head, "ws_close channel #%ld -> "
           "closed", c->id);
  sb_put(&detail, head);
  SB data = {0};
  sb_put(&data, "{\"channel\": ");
  char nb[32];
  snprintf(nb, sizeof nb, "%ld", c->id);
  sb_put(&data, nb);
  sb_put(&data, ", \"url\": ");
  {
    SB one = {0};
    __json_dump_str(&one, c->url, strlen(c->url));
    sb_putn(&data, one.buf, one.len);
    /* arena: one.buf */
  }
  sb_put(&data, "}");
  __eri_receipt_d("power", detail.buf, data.buf);
  /* arena: detail.buf */
  /* arena: data.buf */
  __decref(chv);
  return mk_bool(1);
}

/* The deal book's escrow adjustment to a balance (defined
   with the deal family below): money standing in an open deal
   is held out of the offerer's spendable balance and lands
   with the counterparty on release. Declared here because
   balance derivation is the ledger's, and the deal book —
   records, derivation, template settlement — is its own
   section further down. */
static double __deal_escrow_delta(const char *pkhex);

/* ---- the money ledger: signed records, derived balances ---- */
typedef struct {
  char *kind, *from, *to, *amount_raw, *seq_raw, *memo, *pubkey, *id;
  double amount;
} VRec;
#define MAX_VRECS 8192
static VRec __vrecs[MAX_VRECS];
static int __nvrecs = 0, __ledger_deals = 0;
static void __load_verified_transfers(void) {
  __nvrecs = 0;
  __ledger_deals = 0;
  const char *dir = __ledger_dir();
  NameList nl = __list_json(dir);
  for (int i = 0; i < nl.n && __nvrecs < MAX_VRECS; i++) {
    char path[4400];
    snprintf(path, sizeof path, "%s/%s", dir, nl.names[i]);
    size_t len;
    char *text = __read_all(path, &len);
    if (!text) continue;
    size_t cap = strlen(text) + 2;
    char *kind = __arena(64);
    if (!__json_get_str(text, "kind", kind, 64)) { free(text); continue; }
    if (!strncmp(kind, "deal_", 5) || !strcmp(kind, "escrow") ||
        !strcmp(kind, "release") || !strcmp(kind, "refund"))
      __ledger_deals = 1;
    if (strcmp(kind, "transfer") && strcmp(kind, "issue") &&
        strcmp(kind, "escrow") && strcmp(kind, "release") &&
        strcmp(kind, "refund")) { free(text); continue; }
    VRec *r = &__vrecs[__nvrecs];
    r->kind = kind;
    r->from = __arena(cap); r->to = __arena(cap);
    r->memo = __arena(cap); r->pubkey = __arena(cap);
    r->id = __arena(cap); r->amount_raw = __arena(64);
    r->seq_raw = __arena(32);
    char *sigh = __arena(cap);
    int ok = __json_get_str(text, "from", r->from, cap) &&
             __json_get_str(text, "to", r->to, cap) &&
             __json_get_str(text, "memo", r->memo, cap) &&
             __json_get_str(text, "pubkey", r->pubkey, cap) &&
             __json_get_str(text, "sig", sigh, cap) &&
             __json_get_str(text, "id", r->id, cap) &&
             __json_get_raw(text, "amount", r->amount_raw, 64) &&
             __json_get_raw(text, "seq", r->seq_raw, 32);
    free(text);
    if (!ok) continue;
    SB p = {0};
    sb_put(&p, r->kind); sb_put(&p, "|");
    sb_put(&p, r->from); sb_put(&p, "|");
    sb_put(&p, r->to); sb_put(&p, "|");
    sb_put(&p, r->amount_raw); sb_put(&p, "|");
    sb_put(&p, r->seq_raw); sb_put(&p, "|");
    sb_put(&p, r->memo);
    unsigned char pk[32], sig[64];
    size_t np = 0, ns = 0;
    if (!__parse_hex(r->pubkey, pk, 32, &np) || np != 32) continue;
    if (!__parse_hex(sigh, sig, 64, &ns) || ns != 64) continue;
    if (!__ed_checkvalid(sig, (const unsigned char *)p.buf, p.len, pk))
      continue;
    int dup = 0;
    for (int j = 0; j < __nvrecs; j++)
      if (!strcmp(__vrecs[j].id, r->id)) { dup = 1; break; }
    if (dup) continue;
    r->amount = strtod(r->amount_raw, NULL);
    __nvrecs++;
  }
}
static double __balance_of(const char *pkhex) {
  __load_verified_transfers();
  double bal = 0;
  for (int i = 0; i < __nvrecs; i++) {
    VRec *r = &__vrecs[i];
    if (!strcmp(r->kind, "issue")) {
      if (!strcmp(r->to, pkhex)) bal += r->amount;
    } else {
      if (!strcmp(r->to, pkhex)) bal += r->amount;
      if (!strcmp(r->from, pkhex)) bal -= r->amount;
    }
  }
  /* escrow: money promised in a deal is not spendable money
     (eri3._balance_of, the deal adjustment GAP G7 named and
     BETTER W1a carries): held out of the offerer while the
     deal stands, landed with the counterparty on release,
     never gone on refund or expiry. */
  bal += __deal_escrow_delta(pkhex);
  return bal;
}
static Val __b_balance(void) {
  __id_ensure();
  return mk_num(__balance_of(__id_pkhex));
}
static Val __b_balance_of(Val k) {
  char *kh = __dup(__vtext(k));
  __decref(k);
  return mk_num(__balance_of(kh));
}
static void __publish_transfer(const char *kind, const char *to_hex,
                               double amount, const char *memo,
                               char out_id[25]) {
  __id_ensure();
  __load_verified_transfers();
  int seq = 0;
  for (int i = 0; i < __nvrecs; i++)
    if (!strcmp(__vrecs[i].from, __id_pkhex)) seq++;
  char amt[64];
  snprintf(amt, sizeof amt, "%s", __fmt_num(amount));
  SB p = {0};
  sb_put(&p, kind); sb_put(&p, "|");
  sb_put(&p, __id_pkhex); sb_put(&p, "|");
  sb_put(&p, to_hex); sb_put(&p, "|");
  sb_put(&p, amt); sb_put(&p, "|");
  { char nb[32]; snprintf(nb, sizeof nb, "%d", seq); sb_put(&p, nb); }
  sb_put(&p, "|"); sb_put(&p, memo);
  unsigned char dig[32];
  __sha256((const unsigned char *)p.buf, p.len, dig);
  __hex(dig, 12, out_id);
  unsigned char sig[64];
  __ed_sign(__id_seed, __id_pk, (const unsigned char *)p.buf, p.len, sig);
  char sighex[129];
  __hex(sig, 64, sighex);
  SB jb = {0};
  sb_put(&jb, "{\n \"kind\": ");
  __json_escape(&jb, kind);
  sb_put(&jb, ",\n \"from\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"to\": ");
  __json_escape(&jb, to_hex);
  sb_put(&jb, ",\n \"amount\": ");
  sb_put(&jb, amt);
  { char nb[48]; snprintf(nb, sizeof nb, ",\n \"seq\": %d", seq);
    sb_put(&jb, nb); }
  sb_put(&jb, ",\n \"memo\": ");
  __json_escape(&jb, memo);
  sb_put(&jb, ",\n \"pubkey\": ");
  __json_escape(&jb, __id_pkhex);
  sb_put(&jb, ",\n \"id\": ");
  __json_escape(&jb, out_id);
  sb_put(&jb, ",\n \"sig\": ");
  __json_escape(&jb, sighex);
  sb_put(&jb, "\n}");
  char path[4400];
  snprintf(path, sizeof path, "%s/%s.json", __ledger_dir(), out_id);
  __atomic_note_new(path);
  __write_text_file(path, jb.buf);
}
static void __checked_key(Val kv, const char *who,
                          unsigned char out[32], char out_hex[65]) {
  const char *s = __vtext(kv);
  size_t n = 0;
  if (!__parse_hex(s, out, 32, &n) || n != 32) {
    char buf[512];
    snprintf(buf, sizeof buf, "%s expects a public key (hex)", who);
    die(buf);
  }
  __hex(out, 32, out_hex);
}
static Val __b_issue_go(Val av, Val kv, int has_to) {
  __need("issue", "issue");
  __need("identity", "issue");
  double a = __checked_amount(av, "ISSUANCE");
  __id_ensure();
  char tohex[65];
  unsigned char tob[32];
  if (has_to) {
    __checked_key(kv, "issue", tob, tohex);
  } else {
    memcpy(tob, __id_pk, 32);
    snprintf(tohex, sizeof tohex, "%s", __id_pkhex);
  }
  __decref(av);
  if (has_to) __decref(kv);
  char fp[24];
  __fingerprint_of(tob, 32, fp);
  char detail[4400];
  snprintf(detail, sizeof detail, "issue %s to %s", __fmt_num(a), fp);
  char id[25];
  __publish_transfer("issue", tohex, a, "", id);
  __eri_receipt("power", detail);
  Val r = mk_rec();
  __rec_set_cstr(r, "id", mk_str(id));
  __rec_set_cstr(r, "to", mk_str(fp));
  __rec_set_cstr(r, "amount", mk_num(a));
  return r;
}
static Val __b_issue1(Val a) { return __b_issue_go(a, mk_nothing(), 0); }
static Val __b_issue2(Val a, Val k) { return __b_issue_go(a, k, 1); }
static Val __b_transfer_go(Val kv, Val av, Val mv, int has_memo) {
  __need("money", "transfer");
  __need("identity", "transfer");
  unsigned char tob[32];
  char tohex[65];
  __checked_key(kv, "transfer", tob, tohex);
  double a = __checked_amount(av, "TRANSFER");
  char *memo = __dup(has_memo ? __vtext(mv) : "");
  __decref(kv); __decref(av);
  if (has_memo) __decref(mv);
  __id_ensure();
  double bal = __balance_of(__id_pkhex);
  if (a > bal) {
    char buf[4400];
    snprintf(buf, sizeof buf,
             "INSUFFICIENT FUNDS: %s holds %s but tried to send "
             "%s — a program cannot pay what it does not provably "
             "have", __id_fp, __fmt_num(bal), __fmt_num(a));
    die(buf);
  }
  __spend("money", a);
  char fpto[20];
  __fingerprint_of(tob, 32, fpto);
  char detail[4400];
  if (*memo)
    snprintf(detail, sizeof detail, "transfer %s to %s — %s",
             __fmt_num(a), fpto, memo);
  else
    snprintf(detail, sizeof detail, "transfer %s to %s",
             __fmt_num(a), fpto);
  char id[25];
  __publish_transfer("transfer", tohex, a, memo, id);
  __eri_receipt("power", detail);
  Val r = mk_rec();
  __rec_set_cstr(r, "id", mk_str(id));
  __rec_set_cstr(r, "from", mk_str(__id_fp));
  __rec_set_cstr(r, "to", mk_str(fpto));
  __rec_set_cstr(r, "amount", mk_num(a));
  return r;
}
static Val __b_transfer2(Val k, Val a) {
  return __b_transfer_go(k, a, mk_nothing(), 0);
}
static Val __b_transfer3(Val k, Val a, Val m) {
  return __b_transfer_go(k, a, m, 1);
}

/* ---- the CAPABILITY DENIED judgement for net powers ----
   Compiled only into a program that grants the cap nowhere
   (the code generator checks the program's static grant set):
   in such a program the interpreter's builtin can do exactly
   one thing — judge the missing grant after its arguments are
   evaluated — so that is what this does. The granted form is
   refused at compile time, by name, in the code generator. */
static Val __power_nogrant(const char *cap, const char *fname,
                           int n, Val a, Val b, Val c) {
  if (n > 0) __decref(a);
  if (n > 1) __decref(b);
  if (n > 2) __decref(c);
  __need(cap, fname);
  return mk_nothing();
}

/* ---- lazy: scalar render-on-observation over global captures ---- */
static Val __lazy_new(Val (*thunk)(void), const char *src) {
  if (__par_active)
    /* a lazy REACHED through a function called from a branch:
       the interpreter judges the creation itself (SPEC §13) */
    die("PARALLEL REFUSED: 'lazy' cannot run inside a "
        "branch — deferred observation fires at its "
        "observation point, which a branch cannot order "
        "against its siblings");
  LazyObj *o = (LazyObj *)__alloc(sizeof(LazyObj));
  o->rc = 1;
  o->state = 0;
  o->value = VAL_NOTHING;
  o->thunk = thunk;
  o->src = src;
  return mk_ptr(TG_LAZY, o);
}
static Val __lazy_force(Val v) {
  LazyObj *o = (LazyObj *)__ptr(v);
  if (o->state == 2) return o->value;
  if (o->state == 1)
    die("LAZY LOOP: a lazy value was observed while it was "
        "rendering — a value cannot observe itself");
  o->state = 1;
  if (__catch_n >= CATCH_MAX)
    die("lazy nested too deep for the native backend");
  __catch_n++;
  if (setjmp(__catch[__catch_n - 1]) == 0) {
    Val r = o->thunk();
    while (__tag(r) == T_LAZY) {
      Val m = __lazy_force(r);
      __own(m);
      __decref(r);
      r = m;
    }
    o->value = r;
    o->state = 2;
    __catch_n--;
    { char detail[4400];
      snprintf(detail, sizeof detail, "lazy rendered: %s", o->src);
      __eri_receipt("render", detail); }
    return r;
  }
  /* the render faulted: the value stays a promise, as the
     interpreter leaves it, and the fault travels on */
  o->state = 0;
  __catch_n--;
  die(__fault_msg);
  return mk_nothing();
}
static Val __force_o(Val v) {
  if (__tag(v) != T_LAZY) return v;
  Val m = __lazy_force(v);
  __own(m);
  __decref(v);
  return m;
}

/* ---- lazy sequences: tabulate's render-on-observation ----
   The interpreter's LazySeq, statement for statement: the
   prefix renders one element at a time on first observation,
   the began/fully-rendered receipts seal from here, an
   element render runs under the same catch as a scalar
   lazy's (a fault leaves the cache at its prefix and the
   sequence unrendered past it), and a render demand from
   inside an element is the LAZY LOOP. */
static void __seq_render_next(Val v) {
  LazySeqObj *o = __seq_obj(v);
  if (o->rendering)
    die("LAZY LOOP: a lazy sequence was observed from "
        "inside its own element — an element cannot be "
        "its own input");
  List *c = __as_list(o->cache);
  int64_t i = (int64_t)c->len;
  if (!o->began) {
    char detail[128];
    o->began = 1;
    snprintf(detail, sizeof detail,
             "lazy sequence began rendering: %lld elements, "
             "one at a time", (long long)o->count);
    __eri_receipt("render", detail);
  }
  o->rendering = 1;
  if (__catch_n >= CATCH_MAX)
    die("lazy nested too deep for the native backend");
  __catch_n++;
  if (setjmp(__catch[__catch_n - 1]) == 0) {
    Val arg = mk_num((double)i);
    Val r = __callv(o->fn, 1, &arg);
    __catch_n--;
    o->rendering = 0;
    __list_store(c, r);
    if ((int64_t)c->len == o->count) {
      char detail[128];
      snprintf(detail, sizeof detail,
               "lazy sequence fully rendered: %lld elements",
               (long long)o->count);
      __eri_receipt("render", detail);
    }
    return;
  }
  /* the render faulted: the cache keeps its prefix, the
     sequence stays unrendered past it, and the fault travels
     on — the interpreter leaves the same state */
  o->rendering = 0;
  __catch_n--;
  die(__fault_msg);
}

static Val __seq_materialize(Val v) {
  LazySeqObj *o = __seq_obj(v);
  List *c = __as_list(o->cache);
  while ((int64_t)c->len < o->count) __seq_render_next(v);
  if (!o->began) {
    /* an empty sequence: nothing began, and being asked
       for everything is its whole render */
    char detail[128];
    o->began = 1;
    snprintf(detail, sizeof detail,
             "lazy sequence fully rendered: %lld elements",
             (long long)o->count);
    __eri_receipt("render", detail);
  }
  return o->cache;
}

static Val __seq_elem_b(Val v, int64_t i) {
  LazySeqObj *o = __seq_obj(v);
  List *c = __as_list(o->cache);
  while ((int64_t)c->len <= i) __seq_render_next(v);
  return c->items[i];
}

static Val __b_tabulate(Val countv, Val fnv) {
  if (__par_active) {
    char msg[512];
    snprintf(msg, sizeof msg,
             "PARALLEL REFUSED: 'tabulate' cannot run inside "
             "branch %d of a parallel block — deferred "
             "observation — a lazy render fires at its "
             "observation point, which a branch cannot order "
             "against its siblings", __par_index);
    die(msg);
  }
  if (__tag(countv) != T_NUM
      || __num(countv) != floor(__num(countv))
      || __num(countv) < 0) {
    char msg[4400];
    snprintf(msg, sizeof msg,
             "tabulate expects a whole count of elements, "
             "got %s", __fmt(countv));
    die(msg);
  }
  if (__num(countv) > 4611686018427387904.0)  /* 2^62 */
    die("tabulate: a count beyond the native backend's "
        "sequence limit — the interpreter carries it as an "
        "exact integer, the native count is a machine word");
  if (__tag(fnv) != T_FUNC)
    die("tabulate expects a function that computes an "
        "element from its index");
  LazySeqObj *o = (LazySeqObj *)__alloc(sizeof(LazySeqObj));
  o->rc = 1; o->len = 0; o->cap = 0;
  o->gmark = 0; o->gtrial = 0; o->gcyc = 0;
  o->count = (int64_t)__num(countv);
  o->fn = fnv;
  o->cache = mk_list();
  o->began = 0; o->rendering = 0;
  return mk_ptr(TG_LIST, o) | SEQ_BIT;
}

/* ================= the tensor (v1.13) =================
   Dense doubles packed contiguously, shape in the value — the
   interpreter's Tensor block carried statement for statement:
   whole-tensor operations, the shape vow judged at the
   operation in the interpreter's exact words, `budget tensor`
   judged BEFORE the allocation, and receipts sealing shape +
   the versioned digest of the packed little-endian doubles
   (v2: XXH64 since stone #26 — see __tensor_digest2_hex; NaN
   canonicalized on store, summation in the fixed order), so a
   native tensor program's chain head matches the interpreter's
   and the JS compiler's entry for entry. The build adds
   -ffp-contract=off: a fused multiply-add would round matmul
   differently here than in Python/JS and break that parity. */
#define TENSOR_MAX_ELEMENTS 268435456ULL
static double __tensor_budget = 0;
static int __tensor_budget_set = 0;
static uint64_t __tensor_spent = 0;
static void __tensor_set_budget(Val v) {
  if (__tag(v) != T_NUM)
    die("budget tensor needs a number of elements");
  __tensor_budget = __num(v);
  __tensor_budget_set = 1;
  __decref(v);
}
static double __canon(double x) {
  if (x == x) return x;
  uint64_t bits = 0x7FF8000000000000ULL;
  double d; memcpy(&d, &bits, 8); return d;
}
/* Element-wise kernels (stone #26). The arithmetic is
   per-element — the one place wide lanes can never change a
   bit: each output lane is the same IEEE operation on the
   same two inputs, and NaN canonicalization becomes a
   compare-with-self + blend that reproduces __canon exactly
   (a lane is NaN iff it compares unordered with itself).
   The op is chosen ONCE, outside the loop, instead of by a
   per-element ternary. Dispatch is compile-time: the native
   build always compiles on the machine it runs on
   (-march=native), so __AVX2__ is defined exactly when the
   target has AVX2; where it doesn't, the same kernels exist
   in scalar form and nothing changes but speed. NOT here,
   by design: reductions (tsum/tmean/dot/matmul) stay scalar
   — vectorizing them would reassociate the sum and change
   the last bits, the one trade this project never makes —
   and the broadcast walk stays scalar (its cost is index
   arithmetic, not math). */
static double __ew_apply(char op, double x, double y) {
  return __canon(op == '+' ? x + y : op == '-' ? x - y
                 : op == '*' ? x * y : x / y);
}
#if defined(__AVX2__)
#include <immintrin.h>
static double __canon_nan_d(void) {
  uint64_t bits = 0x7FF8000000000000ULL;
  double d;
  memcpy(&d, &bits, 8);
  return d;
}
#define __EW_TT(NAME, VOP, SOP)                                       \
  static void NAME(const double *__restrict__ x,                      \
                   const double *__restrict__ y,                      \
                   double *__restrict__ o, uint64_t n) {                                      \
    const __m256d cn = _mm256_set1_pd(__canon_nan_d());               \
    uint64_t i = 0;                                                   \
    for (; i + 4 <= n; i += 4) {                                      \
      __m256d r = VOP(_mm256_loadu_pd(x + i),                         \
                      _mm256_loadu_pd(y + i));                        \
      __m256d bad = _mm256_cmp_pd(r, r, _CMP_UNORD_Q);                \
      _mm256_storeu_pd(o + i, _mm256_blendv_pd(r, cn, bad));          \
    }                                                                 \
    for (; i < n; i++) o[i] = __canon(x[i] SOP y[i]);                  \
  }
__EW_TT(__ew_add_tt, _mm256_add_pd, +)
__EW_TT(__ew_sub_tt, _mm256_sub_pd, -)
__EW_TT(__ew_mul_tt, _mm256_mul_pd, *)
__EW_TT(__ew_div_tt, _mm256_div_pd, /)
#undef __EW_TT
#else
#define __EW_TT(NAME, SOP)                                            \
  static void NAME(const double *__restrict__ x,                      \
                   const double *__restrict__ y,                      \
                   double *__restrict__ o, uint64_t n) {                                      \
    for (uint64_t i = 0; i < n; i++)                                  \
      o[i] = __ew_apply(SOP, x[i], y[i]);                             \
  }
__EW_TT(__ew_add_tt, '+')
__EW_TT(__ew_sub_tt, '-')
__EW_TT(__ew_mul_tt, '*')
__EW_TT(__ew_div_tt, '/')
#undef __EW_TT
#endif
static void __ew_tt(char op, const double *__restrict__ x,
                    const double *__restrict__ y,
                    double *__restrict__ o, uint64_t n) {
  switch (op) {
    case '+': __ew_add_tt(x, y, o, n); break;
    case '-': __ew_sub_tt(x, y, o, n); break;
    case '*': __ew_mul_tt(x, y, o, n); break;
    default:  __ew_div_tt(x, y, o, n); break;
  }
}
static void __ew_ts(char op, const double *__restrict__ x,
                    double sv, double *__restrict__ o,
                    uint64_t n, int scalar_first) {
#if defined(__AVX2__)
  const __m256d cn = _mm256_set1_pd(__canon_nan_d());
  const __m256d s = _mm256_set1_pd(sv);
  uint64_t i = 0;
  for (; i + 4 <= n; i += 4) {
    __m256d xv = _mm256_loadu_pd(x + i);
    __m256d r;
    switch (op) {
      case '+': r = _mm256_add_pd(xv, s); break;
      case '-': r = scalar_first ? _mm256_sub_pd(s, xv)
                                 : _mm256_sub_pd(xv, s);
        break;
      case '*': r = _mm256_mul_pd(xv, s); break;
      default:  r = scalar_first ? _mm256_div_pd(s, xv)
                                 : _mm256_div_pd(xv, s);
        break;
    }
    __m256d bad = _mm256_cmp_pd(r, r, _CMP_UNORD_Q);
    _mm256_storeu_pd(o + i, _mm256_blendv_pd(r, cn, bad));
  }
  for (; i < n; i++)
    o[i] = scalar_first ? __ew_apply(op, sv, x[i])
                        : __ew_apply(op, x[i], sv);
#else
  for (uint64_t i = 0; i < n; i++)
    o[i] = scalar_first ? __ew_apply(op, sv, x[i])
                        : __ew_apply(op, x[i], sv);
#endif
}
static void __ew_neg(const double *__restrict__ x,
                     double *__restrict__ o, uint64_t n) {
#if defined(__AVX2__)
  const __m256d cn = _mm256_set1_pd(__canon_nan_d());
  const __m256d sign = _mm256_set1_pd(-0.0);
  uint64_t i = 0;
  for (; i + 4 <= n; i += 4) {
    __m256d r = _mm256_xor_pd(_mm256_loadu_pd(x + i), sign);
    __m256d bad = _mm256_cmp_pd(r, r, _CMP_UNORD_Q);
    _mm256_storeu_pd(o + i, _mm256_blendv_pd(r, cn, bad));
  }
  for (; i < n; i++) o[i] = __canon(-x[i]);
#else
  for (uint64_t i = 0; i < n; i++) o[i] = __canon(-x[i]);
#endif
}
static char *__dims_str(const uint64_t *dims, uint32_t ndim) {
  SB sb = {0};
  sb_put(&sb, "[");
  for (uint32_t i = 0; i < ndim; i++) {
    char b[32];
    if (i) sb_put(&sb, ", ");
    snprintf(b, sizeof b, "%llu", (unsigned long long)dims[i]);
    sb_put(&sb, b);
  }
  sb_put(&sb, "]");
  return sb.buf;
}
static char *__tensor_shape_str(Val v) {
  Tensor *t = __as_tensor(v);
  return __dims_str(t->dims, t->ndim);
}
static char *__type_name_c(Val v) {
  switch (__tag(v)) {
    case T_TENSOR: {
      SB sb = {0};
      sb_put(&sb, "tensor ");
      sb_put(&sb, __tensor_shape_str(v));
      return sb.buf;
    }
    case T_NUM: return __dup("number");
    case T_BOOL: return __dup("bool");
    case T_STR: return __dup("text");
    case T_LIST: return __dup("list");
    case T_LAZYSEQ: return __dup("list");
    case T_REC: return __is_chan(v) ? __dup("channel")
                                    : __dup("record");
    default: return __dup("nothing");
  }
}
static uint64_t __dims_size(const uint64_t *dims, uint32_t ndim) {
  __uint128_t n = 1;
  for (uint32_t i = 0; i < ndim; i++) n *= dims[i];
  return n > ( (__uint128_t)1 << 62) ? (1ULL << 62) : (uint64_t)n;
}
static uint64_t __tensor_charge(const uint64_t *dims, uint32_t ndim) {
  uint64_t size = __dims_size(dims, ndim);
  if (size > TENSOR_MAX_ELEMENTS) {
    SB sb = {0};
    char b[96];
    sb_put(&sb, "TENSOR TOO LARGE: ");
    sb_put(&sb, __dims_str(dims, ndim));
    snprintf(b, sizeof b,
             " is %llu elements — the limit is %llu elements "
             "in one tensor",
             (unsigned long long)size,
             (unsigned long long)TENSOR_MAX_ELEMENTS);
    sb_put(&sb, b);
    die(sb.buf);
  }
  if (__par_active) {
    /* A tensor charge inside a branch judges against the
       branch's partition (SPEC §13, eri3._tensor_charge): a
       refused charge does not land. */
    if (__par_has_tensor_share
        && (double)(__par_tensor_spent + size) > __par_tensor_share) {
      SB sb = {0};
      sb_put(&sb, "BUDGET EXCEEDED: branch ");
      { char nb[32]; snprintf(nb, sizeof nb, "%d", __par_index);
        sb_put(&sb, nb); }
      sb_put(&sb, " of a parallel block tried to reach ");
      sb_put(&sb, __fmt_num((double)(__par_tensor_spent + size)));
      sb_put(&sb, " against 'budget tensor ");
      sb_put(&sb, __fmt_num(__par_tensor_limit));
      sb_put(&sb, "' — its partition of the remaining budget is ");
      sb_put(&sb, __fmt_num(__par_tensor_share));
      sb_put(&sb, ", and an unspent partition does not flow to "
                  "sibling branches");
      die(sb.buf);
    }
    __par_tensor_spent += size;
    return size;
  }
  if (__tensor_budget_set
      && (double)(__tensor_spent + size) > __tensor_budget) {
    SB sb = {0};
    sb_put(&sb, "BUDGET EXCEEDED: the program declared "
                "'budget tensor ");
    sb_put(&sb, __fmt_num(__tensor_budget));
    sb_put(&sb, "' but tried to reach ");
    sb_put(&sb, __fmt_num((double)(__tensor_spent + size)));
    die(sb.buf);
  }
  __tensor_spent += size;
  return size;
}
/* XXH64 (digest version 2, stone #26): the published
   algorithm (Yann Collet), seed 0 — the same function the
   interpreter computes (pure Python or the system libxxhash)
   and the JS runtime computes in 32-bit limbs, over the same
   canonical bytes, so all three backends seal the same
   digest. The streaming context mirrors the SHA-256 port's
   shape. The v1 tensor digest (SHA-256 over the same stream)
   is retired HERE — the native runtime seals v2 only; the
   v1 rule lives on in eri3.py, where verification and replay
   happen, and every v1 chain ever sealed still verifies
   there byte-identically. (The SHA-256 port above stays:
   chain links and identity hashes are unchanged.) */
#define __XXH_P1 11400714785074694791ULL
#define __XXH_P2 14029467366897019727ULL
#define __XXH_P3 1609587929392839161ULL
#define __XXH_P4 9650029242287828579ULL
#define __XXH_P5 2870177450012600261ULL
typedef struct {
  uint64_t v1, v2, v3, v4, total;
  unsigned char buf[32];
  size_t n;
} XxhCtx;
static uint64_t __xxh_rotl(uint64_t x, int r) {
  return (x << r) | (x >> (64 - r));
}
static uint64_t __xxh_round(uint64_t acc, uint64_t lane) {
  acc += lane * __XXH_P2;
  return __xxh_rotl(acc, 31) * __XXH_P1;
}
static uint64_t __xxh_merge(uint64_t h, uint64_t v) {
  h ^= __xxh_round(0, v);
  return h * __XXH_P1 + __XXH_P4;
}
static uint64_t __xxh_le64(const unsigned char *p) {
  uint64_t v;
  memcpy(&v, p, 8);
  return v;
}
static void __xxh_init(XxhCtx *s) {
  s->v1 = __XXH_P1 + __XXH_P2;
  s->v2 = __XXH_P2;
  s->v3 = 0;
  s->v4 = 0 - __XXH_P1;
  s->total = 0;
  s->n = 0;
}
static void __xxh_stripe(XxhCtx *s, const unsigned char *p) {
  s->v1 = __xxh_round(s->v1, __xxh_le64(p));
  s->v2 = __xxh_round(s->v2, __xxh_le64(p + 8));
  s->v3 = __xxh_round(s->v3, __xxh_le64(p + 16));
  s->v4 = __xxh_round(s->v4, __xxh_le64(p + 24));
}
static void __xxh_update(XxhCtx *s, const void *data, size_t len) {
  const unsigned char *p = (const unsigned char *)data;
  s->total += len;
  if (s->n + len < 32) {
    memcpy(s->buf + s->n, p, len);
    s->n += len;
    return;
  }
  if (s->n) {
    size_t take = 32 - s->n;
    memcpy(s->buf + s->n, p, take);
    __xxh_stripe(s, s->buf);
    s->n = 0;
    p += take;
    len -= take;
  }
  while (len >= 32) {
    __xxh_stripe(s, p);
    p += 32;
    len -= 32;
  }
  if (len) {
    memcpy(s->buf, p, len);
    s->n = len;
  }
}
static uint64_t __xxh_final(XxhCtx *s) {
  uint64_t h;
  if (s->total >= 32) {
    h = __xxh_rotl(s->v1, 1) + __xxh_rotl(s->v2, 7)
      + __xxh_rotl(s->v3, 12) + __xxh_rotl(s->v4, 18);
    h = __xxh_merge(h, s->v1);
    h = __xxh_merge(h, s->v2);
    h = __xxh_merge(h, s->v3);
    h = __xxh_merge(h, s->v4);
  } else {
    h = __XXH_P5;
  }
  h += s->total;
  const unsigned char *p = s->buf;
  size_t left = s->n;
  while (left >= 8) {
    h ^= __xxh_round(0, __xxh_le64(p));
    h = __xxh_rotl(h, 27) * __XXH_P1 + __XXH_P4;
    p += 8;
    left -= 8;
  }
  if (left >= 4) {
    uint32_t l32;
    memcpy(&l32, p, 4);
    h ^= (uint64_t)l32 * __XXH_P1;
    h = __xxh_rotl(h, 23) * __XXH_P2 + __XXH_P3;
    p += 4;
    left -= 4;
  }
  while (left) {
    h ^= (uint64_t)(*p) * __XXH_P5;
    h = __xxh_rotl(h, 11) * __XXH_P1;
    p++;
    left--;
  }
  h ^= h >> 33;
  h *= __XXH_P2;
  h ^= h >> 29;
  h *= __XXH_P3;
  h ^= h >> 32;
  return h;
}
static void __tensor_digest2_hex(
    const uint64_t *dims1, uint32_t ndim1, const double *data1,
    uint64_t size1,
    const uint64_t *dims2, uint32_t ndim2, const double *data2,
    uint64_t size2, char out[17]) {
  XxhCtx s;
  __xxh_init(&s);
  const char *sh = __dims_str(dims1, ndim1);
  __xxh_update(&s, sh, strlen(sh));
  __xxh_update(&s, "|", 1);
  __xxh_update(&s, data1, (size_t)size1 * sizeof(double));
  if (dims2) {
    sh = __dims_str(dims2, ndim2);
    __xxh_update(&s, sh, strlen(sh));
    __xxh_update(&s, "|", 1);
    __xxh_update(&s, data2, (size_t)size2 * sizeof(double));
  }
  uint64_t h = __xxh_final(&s);
  static const char *H = "0123456789abcdef";
  for (int i = 0; i < 16; i++)
    out[i] = H[(h >> (60 - 4 * i)) & 15];
  out[16] = 0;
}
static void __tensor_receipt1(const char *detail,
                              const uint64_t *dims, uint32_t ndim,
                              const double *data, uint64_t size) {
  if (!__rc_on) return;
  char dig[17];
  __tensor_digest2_hex(dims, ndim, data, size, NULL, 0, NULL, 0,
                       dig);
  SB sb = {0};
  sb_put(&sb, detail);
  sb_put(&sb, " digest2:xxh64:");
  sb_put(&sb, dig);
  __eri_receipt("tensor", sb.buf);
}
static Val __mk_tensor(const uint64_t *dims, uint32_t ndim,
                       double *data, uint64_t size) {
  Tensor *t = __alloc(sizeof(Tensor));
  t->rc = 1;
  t->ndim = ndim;
  t->size = size;
  for (uint32_t i = 0; i < 8; i++)
    t->dims[i] = i < ndim ? dims[i] : 0;
  t->data = data;
  t->gop = NULL;
  return mk_ptr(TG_TENSOR, t);
}
/* Attach a graph node to a fresh result (stone #36): the node
   takes a count on each tagged input; the caller's own counts
   on the arguments are released by the builtin as usual, so
   the graph's counts are exactly the extra ones taken here.
   Call BEFORE decref'ing the arguments. */
static void __gop_attach(Val r, const char *op, Val in0, Val in1,
                         int64_t a0, int64_t a1, int64_t a2) {
  Tensor *t = __as_tensor(r);
  Gop *g = __alloc(sizeof(Gop));
  size_t n = strlen(op);
  if (n > 23) n = 23;
  memcpy(g->op, op, n);
  g->op[n] = 0;
  g->in[0] = in0;
  g->in[1] = in1;
  g->aux[0] = a0; g->aux[1] = a1; g->aux[2] = a2;
  __incref(in0);
  __incref(in1);
  t->gop = g;
}
static void __gop1(Val r, const char *op, Val in0) {
  __gop_attach(r, op, in0, VAL_NOTHING, 0, 0, 0);
}
static void __gop2(Val r, const char *op, Val in0, Val in1) {
  __gop_attach(r, op, in0, in1, 0, 0, 0);
}
/* A hand write retires the graph (stone #28): differentiating
   through a value overwritten in place would testify to a
   computation that did not happen. */
static void __gop_clear(Tensor *t) {
  if (!t->gop) return;
  Gop *g = t->gop;
  t->gop = NULL;
  __decref(g->in[0]);
  __decref(g->in[1]);
  __free_block(g, sizeof(Gop));
}
static double *__tensor_data_alloc(uint64_t size) {
  return __alloc((size_t)size * sizeof(double));
}
static char *__tensor_fmt(Val v) {
  Tensor *t = __as_tensor(v);
  SB sb = {0};
  sb_put(&sb, "tensor ");
  sb_put(&sb, __tensor_shape_str(v));
  sb_put(&sb, " ");
  if (t->size > 24) {
    sb_put(&sb, "[");
    for (int i = 0; i < 24; i++) {
      if (i) sb_put(&sb, ", ");
      sb_put(&sb, __fmt_num(t->data[i]));
    }
    sb_put(&sb, ", …]");
    return sb.buf;
  }
  /* nested render, the interpreter's algorithm */
  uint64_t strides[8];
  uint64_t acc = 1;
  for (int ax = (int)t->ndim - 1; ax >= 0; ax--) {
    strides[ax] = acc;
    acc *= t->dims[ax];
  }
  /* iterative bracket walk over the flat data */
  if (t->ndim == 1) {
    sb_put(&sb, "[");
    for (uint64_t i = 0; i < t->dims[0]; i++) {
      if (i) sb_put(&sb, ", ");
      sb_put(&sb, __fmt_num(t->data[i]));
    }
    sb_put(&sb, "]");
    return sb.buf;
  }
  uint64_t coords[8] = {0};
  for (int ax = 0; ax < (int)t->ndim; ax++) sb_put(&sb, "[");
  for (uint64_t flat = 0; flat < t->size; flat++) {
    if (flat) {
      /* close/open brackets where coordinates roll over */
      uint64_t rem = flat;
      int first_change = (int)t->ndim;
      for (int ax = 0; ax < (int)t->ndim; ax++) {
        uint64_t c = strides[ax] ? rem / strides[ax] : 0;
        if (c != coords[ax] && ax < first_change)
          first_change = ax;
        coords[ax] = c;
        rem %= strides[ax] ? strides[ax] : 1;
      }
      if (first_change == (int)t->ndim - 1) {
        sb_put(&sb, ", ");
      } else {
        for (int ax = (int)t->ndim - 1; ax > first_change; ax--)
          sb_put(&sb, "]");
        sb_put(&sb, ", ");
        for (int ax = first_change + 1; ax < (int)t->ndim; ax++)
          sb_put(&sb, "[");
      }
    }
    sb_put(&sb, __fmt_num(t->data[flat]));
  }
  if (t->size == 0) {
    /* empty at some axis: [[], []] and kin, built directly */
    SB sb2 = {0};
    sb_put(&sb2, "tensor ");
    sb_put(&sb2, __tensor_shape_str(v));
    sb_put(&sb2, " ");
    /* render recursively by shape alone */
    /* (a tiny recursive helper via a stack of frames) */
    typedef struct { uint32_t ax; uint64_t i; } Frame;
    Frame stack[16];
    int sp = 0;
    stack[sp++] = (Frame){0, 0};
    sb_put(&sb2, "[");
    while (sp) {
      Frame *fr = &stack[sp - 1];
      if (fr->ax == t->ndim - 1) {
        sb_put(&sb2, "]");
        sp--;
        continue;
      }
      if (fr->i < t->dims[fr->ax]) {
        if (fr->i) sb_put(&sb2, ", ");
        fr->i++;
        sb_put(&sb2, "[");
        stack[sp++] = (Frame){fr->ax + 1, 0};
      } else {
        sb_put(&sb2, "]");
        sp--;
      }
    }
    return sb2.buf;
  }
  for (int ax = 0; ax < (int)t->ndim; ax++) sb_put(&sb, "]");
  return sb.buf;
}
static Val __for_seq(Val v) {
  /* Iterating text walks its code points (REPAIR-001, P0-B):
     a string sequence materializes as the list of its
     one-character strings and the (list-shaped) loop
     machinery walks that — the interpreter iterates the
     string itself, to the same elements in the same order.
     Any other value passes through untouched, ownership
     unchanged; a string is consumed and the list returned
     in its place. */
  if (__tag(v) != T_STR) return v;
  Val r = mk_list();
  const unsigned char *s = (const unsigned char *)__str(v);
  size_t n = __slen(v), i = 0;
  while (i < n) {
    int used;
    __u8_decode(s + i, n - i, &used);
    __push_o(r, __str_dupn((const char *)s + i, (size_t)used));
    i += (size_t)used;
  }
  __decref(v);
  return r;
}
static void __for_check(Val v) {
  v = __force_keep(v);  /* iterating is an observation */
  if (__tag(v) == T_TENSOR)
    die("for loop needs a list — tensors move whole (index a "
        "row with a[i], or reduce with tsum/tmean)");
  if (!__is_list(v) && !__is_seq(v)) die("for loop needs a list");
}
/* One element of a for loop's sequence, borrowed: a plain
   list reads its array; a lazy sequence renders its prefix
   through the index and reads the cache — iteration is
   consumption in order, so an early exit leaves the rest
   unrendered, exactly as the interpreter's LazySeq.__iter__
   leaves it. */
static __attribute__((always_inline)) inline Val __for_item(Val v, size_t i) {
  if (__is_seq(v)) return __seq_elem_b(v, (int64_t)i);
  return __list_items(v)[i];
}
static Tensor *__need_tensor(Val v, const char *who) {
  if (__tag(v) != T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs a tensor, got ");
    sb_put(&sb, __type_name_c(v));
    die(sb.buf);
  }
  return __as_tensor(v);
}
/* Parse a shape argument into dims[]; dies in the interpreter's
   words. Returns ndim. allow_infer keeps one -1 as UINT64_MAX. */
#define TENSOR_INFER UINT64_MAX
static uint32_t __parse_shape(Val v, const char *who,
                              int allow_infer, uint64_t *dims) {
  Val items[64];
  uint32_t n = 0;
  if (__is_seq(v)) v = __seq_materialize(v);
  if (__tag(v) == T_NUM) {
    items[n++] = v;
  } else if (__tag(v) == T_LIST) {
    List *l = __as_list(v);
    if (l->len > 64) {
      SB sb = {0};
      sb_put(&sb, who);
      sb_put(&sb, " shape ");
      sb_put(&sb, __fmt(v));
      char b[64];
      snprintf(b, sizeof b,
               " has %u dimensions — the limit is 8", l->len);
      sb_put(&sb, b);
      die(sb.buf);
    }
    for (uint32_t i = 0; i < l->len; i++) items[n++] = l->items[i];
  } else {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs a shape — a list of whole numbers "
                "like [2, 3] — got ");
    sb_put(&sb, __fmt(v));
    die(sb.buf);
  }
  if (n == 0) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs at least one dimension — a shape like "
                "[3] or [2, 3], got []");
    die(sb.buf);
  }
  if (n > 8) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " shape ");
    sb_put(&sb, __fmt(v));
    char b[64];
    snprintf(b, sizeof b, " has %u dimensions — the limit is 8",
             n);
    sb_put(&sb, b);
    die(sb.buf);
  }
  int infers = 0;
  for (uint32_t i = 0; i < n; i++) {
    Val d = items[i];
    if (__tag(d) != T_NUM || __num(d) != floor(__num(d))) {
      SB sb = {0};
      sb_put(&sb, who);
      sb_put(&sb, " shape dimensions must be whole numbers, "
                  "got ");
      sb_put(&sb, __fmt(d));
      sb_put(&sb, " in ");
      sb_put(&sb, __fmt(v));
      die(sb.buf);
    }
    double dv = __num(d);
    if (allow_infer && dv == -1) {
      dims[i] = TENSOR_INFER;
      infers++;
    } else if (dv < 0) {
      SB sb = {0};
      sb_put(&sb, who);
      sb_put(&sb, " shape dimensions cannot be negative, got ");
      sb_put(&sb, __fmt_num(dv));
      sb_put(&sb, " in ");
      sb_put(&sb, __fmt(v));
      die(sb.buf);
    } else {
      dims[i] = (uint64_t)dv;
    }
  }
  if (infers > 1) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " can infer at most one dimension (-1), got ");
    sb_put(&sb, __fmt(v));
    die(sb.buf);
  }
  return n;
}
/* Infer the shape of nested lists of numbers; returns ndim and
   the element count. Ragged data dies. */
static uint32_t __nested_shape(Val v, uint64_t *dims,
                               uint64_t *count) {
  if (__is_seq(v)) v = __seq_materialize(v);  /* tensor data
    renders its sequences (the interpreter's walk does) */
  if (__tag(v) == T_NUM) {
    *count = 1;
    return 0;
  }
  if (__tag(v) != T_LIST) {
    SB sb = {0};
    sb_put(&sb, "tensor elements must be numbers, got ");
    sb_put(&sb, __fmt(v));
    die(sb.buf);
  }
  List *l = __as_list(v);
  if (l->len == 0) {
    dims[0] = 0;
    *count = 0;
    return 1;
  }
  uint64_t sub_dims[8];
  uint64_t sub_count = 0;
  uint32_t sub_ndim = __nested_shape(l->items[0], sub_dims,
                                     &sub_count);
  for (uint32_t i = 1; i < l->len; i++) {
    uint64_t d2[8], c2 = 0;
    uint32_t nd2 = __nested_shape(l->items[i], d2, &c2);
    int same = nd2 == sub_ndim;
    if (same)
      for (uint32_t ax = 0; ax < nd2; ax++)
        if (d2[ax] != sub_dims[ax]) same = 0;
    if (!same)
      die("tensor data is ragged — every sub-list at the same "
          "depth must have the same length");
  }
  dims[0] = l->len;
  for (uint32_t ax = 0; ax < sub_ndim; ax++)
    dims[ax + 1] = sub_dims[ax];
  *count = sub_count * l->len;
  return sub_ndim + 1;
}
static void __nested_fill(Val v, double *out, uint64_t *pos) {
  if (__is_seq(v)) v = __seq_materialize(v);
  if (__tag(v) == T_NUM) {
    out[(*pos)++] = __canon(__num(v));
    return;
  }
  List *l = __as_list(v);
  for (uint32_t i = 0; i < l->len; i++)
    __nested_fill(l->items[i], out, pos);
}
static void __tensor_from_nested(Val v, const char *who,
                                 uint64_t *dims, uint32_t *ndim,
                                 double **flat, uint64_t *count,
                                 int charge) {
  if (__is_seq(v)) v = __seq_materialize(v);
  if (__tag(v) == T_NUM) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs a list of numbers (or nested lists), "
                "got the number ");
    sb_put(&sb, __fmt(v));
    sb_put(&sb, " — a tensor has at least one dimension");
    die(sb.buf);
  }
  if (__tag(v) == T_TENSOR) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " data must be numbers in lists, not a "
                "tensor — tensor(t) copies a tensor");
    die(sb.buf);
  }
  if (__tag(v) != T_LIST) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs a list of numbers, got ");
    sb_put(&sb, __fmt(v));
    die(sb.buf);
  }
  *ndim = __nested_shape(v, dims, count);
  if (*ndim > 8) {
    char b[96];
    snprintf(b, sizeof b,
             "tensor data nests %u deep — the limit is 8 "
             "dimensions", *ndim);
    die(b);
  }
  if (charge) __tensor_charge(dims, *ndim);
  *flat = __tensor_data_alloc(*count);
  uint64_t pos = 0;
  __nested_fill(v, *flat, &pos);
}
static const char *__tensor_verb(char op) {
  return op == '+' ? "add" : op == '-' ? "sub"
         : op == '*' ? "mul" : "div";
}
static Val __tensor_binop_go(char op, Val a, Val b, int consume) {
  int aT = __tag(a) == T_TENSOR, bT = __tag(b) == T_TENSOR;
  const char *verb = __tensor_verb(op);
  uint64_t dims[8];
  uint32_t ndim;
  double *out;
  uint64_t size;
  SB detail = {0};
  if (aT && bT) {
    Tensor *ta = __as_tensor(a), *tb = __as_tensor(b);
    int same = ta->ndim == tb->ndim;
    if (same)
      for (uint32_t i = 0; i < ta->ndim; i++)
        if (ta->dims[i] != tb->dims[i]) same = 0;
    if (!same) {
      /* stone #25: the stated broadcast rule — trailing-axis
         alignment, a pair is compatible when equal or one is 1,
         a missing leading dimension counts as 1 */
      uint32_t nd = ta->ndim > tb->ndim ? ta->ndim : tb->ndim;
      uint64_t rdims[8];
      int bad_axis = -1;
      uint64_t bx = 0, by = 0;
      for (uint32_t k = 0; k < nd; k++) {
        uint32_t i = nd - 1 - k;
        int64_t ai = (int64_t)i - ((int64_t)nd - (int64_t)ta->ndim);
        int64_t bi = (int64_t)i - ((int64_t)nd - (int64_t)tb->ndim);
        uint64_t da = ai >= 0 ? ta->dims[ai] : 1;
        uint64_t db = bi >= 0 ? tb->dims[bi] : 1;
        if (da != db && da != 1 && db != 1) {
          bad_axis = (int)i; bx = da; by = db;
          break;
        }
        rdims[i] = da > db ? da : db;
      }
      if (bad_axis >= 0) {
        SB sb = {0};
        char nb[128];
        sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot ");
        sb_put(&sb, verb);
        sb_put(&sb, " ");
        sb_put(&sb, __tensor_shape_str(a));
        sb_put(&sb, " and ");
        sb_put(&sb, __tensor_shape_str(b));
        sb_put(&sb, " — the shapes do not broadcast (dimension ");
        snprintf(nb, sizeof nb, "%d: %llu against %llu",
                 bad_axis, (unsigned long long)bx,
                 (unsigned long long)by);
        sb_put(&sb, nb);
        sb_put(&sb, "; broadcasting needs equal dimensions "
                    "or a 1)");
        die(sb.buf);
      }
      ndim = nd;
      for (uint32_t i = 0; i < ndim; i++) dims[i] = rdims[i];
      size = __tensor_charge(dims, ndim);
      out = __tensor_data_alloc(size);
      uint64_t astr[8], bstr[8], rstr[8];
      {
        uint64_t acc = 1;
        for (int i = (int)ndim - 1; i >= 0; i--) {
          rstr[i] = acc; acc *= dims[i];
        }
        acc = 1;
        for (int i = (int)ta->ndim - 1; i >= 0; i--) {
          uint32_t ri = (uint32_t)((int)i + ((int)ndim - (int)ta->ndim));
          astr[ri] = ta->dims[i] == 1 ? 0 : acc; acc *= ta->dims[i];
        }
        for (uint32_t i = 0; i < ndim; i++)
          if ((int)i < (int)ndim - (int)ta->ndim) astr[i] = 0;
        acc = 1;
        for (int i = (int)tb->ndim - 1; i >= 0; i--) {
          uint32_t ri = (uint32_t)((int)i + ((int)ndim - (int)tb->ndim));
          bstr[ri] = tb->dims[i] == 1 ? 0 : acc; acc *= tb->dims[i];
        }
        for (uint32_t i = 0; i < ndim; i++)
          if ((int)i < (int)ndim - (int)tb->ndim) bstr[i] = 0;
      }
      for (uint64_t flat = 0; flat < size; flat++) {
        uint64_t rem = flat, ao = 0, bo = 0;
        for (uint32_t i = 0; i < ndim; i++) {
          uint64_t coord = rstr[i] ? rem / rstr[i] : 0;
          rem -= coord * rstr[i];
          ao += coord * astr[i];
          bo += coord * bstr[i];
        }
        double x = ta->data[ao], y = tb->data[bo];
        out[flat] = __ew_apply(op, x, y);
      }
      sb_put(&detail, "tensor ");
      sb_put(&detail, verb);
      sb_put(&detail, " ");
      sb_put(&detail, __tensor_shape_str(a));
      char ob[4] = {' ', op, ' ', 0};
      sb_put(&detail, ob);
      sb_put(&detail, __tensor_shape_str(b));
      sb_put(&detail, " -> ");
      sb_put(&detail, __dims_str(dims, ndim));
      __tensor_receipt1(detail.buf, dims, ndim, out, size);
      Val r = __mk_tensor(dims, ndim, out, size);
      { char gop[8] = {'b','i','n','o','p',op,0};
        __gop_attach(r, gop, a, b, 0, 0, 0); }
      if (consume) { __decref(a); __decref(b); }
      return r;
    }
    ndim = ta->ndim;
    for (uint32_t i = 0; i < ndim; i++) dims[i] = ta->dims[i];
    size = __tensor_charge(dims, ndim);
    out = __tensor_data_alloc(size);
    /* stone #26: the element-wise kernel (AVX2 where the
       target has it, scalar otherwise — bit-identical either
       way; see __ew_tt above __dims_str) */
    __ew_tt(op, ta->data, tb->data, out, size);
    sb_put(&detail, "tensor ");
    sb_put(&detail, verb);
    sb_put(&detail, " ");
    sb_put(&detail, __dims_str(dims, ndim));
    char ob[4] = {' ', op, ' ', 0};
    sb_put(&detail, ob);
    sb_put(&detail, __dims_str(dims, ndim));
    sb_put(&detail, " -> ");
    sb_put(&detail, __dims_str(dims, ndim));
  } else {
    Tensor *t = __as_tensor(aT ? a : b);
    Val s = aT ? b : a;
    if (__tag(s) != T_NUM) {
      SB sb = {0};
      sb_put(&sb, "cannot ");
      sb_put(&sb, verb);
      sb_put(&sb, " ");
      sb_put(&sb, __type_name_c(a));
      sb_put(&sb, " and ");
      sb_put(&sb, __type_name_c(b));
      sb_put(&sb, " — a tensor combines only with a tensor of "
                  "the same shape or a scalar");
      die(sb.buf);
    }
    double sv = __num(s);
    ndim = t->ndim;
    for (uint32_t i = 0; i < ndim; i++) dims[i] = t->dims[i];
    size = __tensor_charge(dims, ndim);
    out = __tensor_data_alloc(size);
    __ew_ts(op, t->data, sv, out, size, aT ? 0 : 1);
    sb_put(&detail, "tensor ");
    sb_put(&detail, verb);
    sb_put(&detail, " ");
    sb_put(&detail, aT ? __dims_str(dims, ndim) : "scalar");
    char ob[4] = {' ', op, ' ', 0};
    sb_put(&detail, ob);
    sb_put(&detail, bT ? __dims_str(dims, ndim) : "scalar");
    sb_put(&detail, " -> ");
    sb_put(&detail, __dims_str(dims, ndim));
  }
  __tensor_receipt1(detail.buf, dims, ndim, out, size);
  Val r = __mk_tensor(dims, ndim, out, size);
  { char gop[8] = {'b','i','n','o','p',op,0};
    __gop_attach(r, gop, a, b, 0, 0, 0); }
  if (consume) { __decref(a); __decref(b); }
  return r;
}
static Val __tensor_neg_go(Val a, int consume) {
  Tensor *t = __as_tensor(a);
  uint64_t size = __tensor_charge(t->dims, t->ndim);
  double *out = __tensor_data_alloc(size);
  __ew_neg(t->data, out, size);
  SB detail = {0};
  sb_put(&detail, "tensor neg ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __tensor_shape_str(a));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, out, size);
  Val r = __mk_tensor(t->dims, t->ndim, out, size);
  __gop1(r, "neg", a);
  if (consume) __decref(a);
  return r;
}
static int __tensor_eq(Val a, Val b) {
  if (__tag(a) != T_TENSOR || __tag(b) != T_TENSOR) return 0;
  Tensor *ta = __as_tensor(a), *tb = __as_tensor(b);
  if (ta->ndim != tb->ndim) return 0;
  for (uint32_t i = 0; i < ta->ndim; i++)
    if (ta->dims[i] != tb->dims[i]) return 0;
  for (uint64_t i = 0; i < ta->size; i++)
    if (ta->data[i] != tb->data[i]) return 0;
  return 1;
}
static Val __tensor_index_go(Val obj, Val idx, int consume) {
  Tensor *t = __as_tensor(obj);
  if (__tag(idx) != T_NUM || __num(idx) != floor(__num(idx))) {
    SB sb = {0};
    sb_put(&sb, "cannot read index ");
    sb_put(&sb, __fmt(idx));
    sb_put(&sb, " here");
    die(sb.buf);
  }
  int64_t i = (int64_t)__num(idx);
  if (i < 0) i += (int64_t)t->dims[0];
  if (i < 0 || (uint64_t)i >= t->dims[0]) {
    SB sb = {0};
    sb_put(&sb, "cannot read index ");
    sb_put(&sb, __fmt(idx));
    sb_put(&sb, " here");
    die(sb.buf);
  }
  Val r;
  if (t->ndim == 1) {
    r = mk_num(t->data[i]);
  } else {
    uint64_t sub[8];
    uint32_t ndim = t->ndim - 1;
    for (uint32_t ax = 0; ax < ndim; ax++) sub[ax] = t->dims[ax + 1];
    uint64_t step = __tensor_charge(sub, ndim);
    double *out = __tensor_data_alloc(step);
    memcpy(out, t->data + (uint64_t)i * step,
           (size_t)step * sizeof(double));
    r = __mk_tensor(sub, ndim, out, step);
  }
  if (consume) { __decref(obj); __decref(idx); }
  return r;
}
static void __tensor_setindex_go(Val obj, Val idx, Val v,
                                 int consume) {
  Tensor *t = __as_tensor(obj);
  if (__tag(idx) != T_NUM || __num(idx) != floor(__num(idx))) {
    SB sb = {0};
    sb_put(&sb, "cannot write index ");
    sb_put(&sb, __fmt(idx));
    sb_put(&sb, " here");
    die(sb.buf);
  }
  int64_t i = (int64_t)__num(idx);
  if (i < 0) i += (int64_t)t->dims[0];
  if (i < 0 || (uint64_t)i >= t->dims[0]) {
    SB sb = {0};
    sb_put(&sb, "cannot write index ");
    sb_put(&sb, __fmt(idx));
    sb_put(&sb, " here");
    die(sb.buf);
  }
  __gop_clear(t);  /* a hand write retires the graph */
  if (t->ndim == 1) {
    if (__tag(v) != T_NUM) {
      SB sb = {0};
      sb_put(&sb, "a tensor element must be a number, got ");
      sb_put(&sb, __fmt(v));
      die(sb.buf);
    }
    t->data[i] = __canon(__num(v));
  } else {
    uint64_t sub[8];
    uint32_t ndim = t->ndim - 1;
    for (uint32_t ax = 0; ax < ndim; ax++) sub[ax] = t->dims[ax + 1];
    uint64_t step = __dims_size(sub, ndim);
    double *base = t->data + (uint64_t)i * step;
    if (__tag(v) == T_NUM) {
      for (uint64_t j = 0; j < step; j++)
        base[j] = __canon(__num(v));
    } else if (__tag(v) == T_TENSOR) {
      Tensor *tv = __as_tensor(v);
      int same = tv->ndim == ndim;
      if (same)
        for (uint32_t ax = 0; ax < ndim; ax++)
          if (tv->dims[ax] != sub[ax]) same = 0;
      if (!same) {
        SB sb = {0};
        sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot write ");
        sb_put(&sb, __tensor_shape_str(v));
        sb_put(&sb, " into a row of ");
        sb_put(&sb, __tensor_shape_str(obj));
        sb_put(&sb, " — the row shape is ");
        sb_put(&sb, __dims_str(sub, ndim));
        die(sb.buf);
      }
      memcpy(base, tv->data, (size_t)step * sizeof(double));
    } else if (__tag(v) == T_LIST) {
      uint64_t vdims[8], vcount;
      uint32_t vndim;
      double *flat;
      __tensor_from_nested(v, "tensor", vdims, &vndim, &flat,
                           &vcount, 0);
      int same = vndim == ndim;
      if (same)
        for (uint32_t ax = 0; ax < ndim; ax++)
          if (vdims[ax] != sub[ax]) same = 0;
      if (!same) {
        SB sb = {0};
        sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot write ");
        sb_put(&sb, __dims_str(vdims, vndim));
        sb_put(&sb, " into a row of ");
        sb_put(&sb, __tensor_shape_str(obj));
        sb_put(&sb, " — the row shape is ");
        sb_put(&sb, __dims_str(sub, ndim));
        die(sb.buf);
      }
      memcpy(base, flat, (size_t)step * sizeof(double));
      __free_block(flat, (size_t)vcount * sizeof(double));
    } else {
      SB sb = {0};
      sb_put(&sb, "cannot write ");
      sb_put(&sb, __fmt(v));
      sb_put(&sb, " into a tensor row of shape ");
      sb_put(&sb, __dims_str(sub, ndim));
      die(sb.buf);
    }
  }
  if (consume) { __decref(obj); __decref(idx); }
  __decref(v);
}
/* ---- tensor builtins: consume their arguments, like every
   other helper the generated code calls ---- */
static Val __b_tensor1(Val a) {
  if (__tag(a) == T_TENSOR) {
    Tensor *t = __as_tensor(a);
    uint64_t size = __tensor_charge(t->dims, t->ndim);
    double *out = __tensor_data_alloc(size);
    memcpy(out, t->data, (size_t)size * sizeof(double));
    SB detail = {0};
    sb_put(&detail, "tensor made ");
    sb_put(&detail, __tensor_shape_str(a));
    __tensor_receipt1(detail.buf, t->dims, t->ndim, out, size);
    Val r = __mk_tensor(t->dims, t->ndim, out, size);
    __decref(a);
    return r;
  }
  uint64_t dims[8], count;
  uint32_t ndim;
  double *flat;
  __tensor_from_nested(a, "tensor", dims, &ndim, &flat, &count,
                       1);
  SB detail = {0};
  sb_put(&detail, "tensor made ");
  sb_put(&detail, __dims_str(dims, ndim));
  __tensor_receipt1(detail.buf, dims, ndim, flat, count);
  Val r = __mk_tensor(dims, ndim, flat, count);
  __decref(a);
  return r;
}
static Val __b_tensor2(Val a, Val b) {
  uint64_t dims[8];
  uint32_t ndim = __parse_shape(b, "tensor", 0, dims);
  uint64_t vdims[8], count;
  uint32_t vndim;
  double *flat;
  __tensor_from_nested(a, "tensor", vdims, &vndim, &flat,
                       &count, 0);
  uint64_t want = __dims_size(dims, ndim);
  if (count != want) {
    SB sb = {0};
    char buf[96];
    snprintf(buf, sizeof buf,
             "TENSOR SHAPE MISMATCH: tensor data has %llu "
             "element(s) but shape ",
             (unsigned long long)count);
    sb_put(&sb, buf);
    sb_put(&sb, __dims_str(dims, ndim));
    snprintf(buf, sizeof buf, " needs %llu",
             (unsigned long long)want);
    sb_put(&sb, buf);
    die(sb.buf);
  }
  __tensor_charge(dims, ndim);
  SB detail = {0};
  sb_put(&detail, "tensor made ");
  sb_put(&detail, __dims_str(dims, ndim));
  __tensor_receipt1(detail.buf, dims, ndim, flat, count);
  Val r = __mk_tensor(dims, ndim, flat, count);
  __decref(a);
  __decref(b);
  return r;
}
static Val __tensor_filled(Val shape_arg, const char *who,
                           double value) {
  uint64_t dims[8];
  uint32_t ndim = __parse_shape(shape_arg, who, 0, dims);
  uint64_t size = __tensor_charge(dims, ndim);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < size; i++) out[i] = value;
  SB detail = {0};
  sb_put(&detail, "tensor ");
  sb_put(&detail, who);
  sb_put(&detail, " ");
  sb_put(&detail, __dims_str(dims, ndim));
  __tensor_receipt1(detail.buf, dims, ndim, out, size);
  Val r = __mk_tensor(dims, ndim, out, size);
  __decref(shape_arg);
  return r;
}
static Val __b_zeros(Val a) { return __tensor_filled(a, "zeros", 0); }
static Val __b_ones(Val a) { return __tensor_filled(a, "ones", 1); }
static Val __b_eye(Val a) {
  if (__tag(a) != T_NUM || __num(a) != floor(__num(a))
      || __num(a) < 0) {
    SB sb = {0};
    sb_put(&sb, "eye takes a whole size — eye(3) — got ");
    sb_put(&sb, __fmt(a));
    die(sb.buf);
  }
  uint64_t n = (uint64_t)__num(a);
  uint64_t dims[2] = {n, n};
  uint64_t size = __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < size; i++) out[i] = 0;
  for (uint64_t i = 0; i < n; i++) out[i * n + i] = 1;
  SB detail = {0};
  sb_put(&detail, "tensor eye ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, size);
  Val r = __mk_tensor(dims, 2, out, size);
  __decref(a);
  return r;
}
static Val __b_tensor_range(Val a) {
  if (__tag(a) != T_NUM || __num(a) != floor(__num(a))
      || __num(a) < 0)
    die("tensor_range takes a whole count — tensor_range(5) "
        "is [0, 1, 2, 3, 4]");
  uint64_t n = (uint64_t)__num(a);
  uint64_t dims[1] = {n};
  uint64_t size = __tensor_charge(dims, 1);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < n; i++) out[i] = (double)i;
  SB detail = {0};
  sb_put(&detail, "tensor range ");
  sb_put(&detail, __dims_str(dims, 1));
  __tensor_receipt1(detail.buf, dims, 1, out, size);
  Val r = __mk_tensor(dims, 1, out, size);
  __decref(a);
  return r;
}
static Val __b_dot(Val a, Val b) {
  Tensor *ta = __need_tensor(a, "dot");
  Tensor *tb = __need_tensor(b, "dot");
  if (ta->ndim != 1 || tb->ndim != 1) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot dot ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " with ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — dot needs two 1-D tensors (use matmul "
                "for matrices)");
    die(sb.buf);
  }
  if (ta->dims[0] != tb->dims[0]) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot dot ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " with ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — dot needs two vectors of the same length");
    die(sb.buf);
  }
  double total = 0;
  for (uint64_t i = 0; i < ta->size; i++)
    total = __canon(total + ta->data[i] * tb->data[i]);
  if (__rc_on) {
    char dig[17];
    __tensor_digest2_hex(ta->dims, ta->ndim, ta->data, ta->size,
                         tb->dims, tb->ndim, tb->data, tb->size,
                         dig);
    SB detail = {0};
    sb_put(&detail, "tensor dot ");
    sb_put(&detail, __tensor_shape_str(a));
    sb_put(&detail, " . ");
    sb_put(&detail, __tensor_shape_str(b));
    sb_put(&detail, " -> ");
    sb_put(&detail, __fmt_num(total));
    sb_put(&detail, " digest2:xxh64:");
    sb_put(&detail, dig);
    __eri_receipt("tensor", detail.buf);
  }
  __decref(a);
  __decref(b);
  return mk_num(total);
}
static Val __b_matmul(Val a, Val b) {
  Tensor *ta = __need_tensor(a, "matmul");
  Tensor *tb = __need_tensor(b, "matmul");
  if (ta->ndim != 2 || tb->ndim != 2) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matmul ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " by ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — matmul needs two 2-D tensors (use dot "
                "for vectors, reshape to make a matrix)");
    die(sb.buf);
  }
  uint64_t m = ta->dims[0], k = ta->dims[1];
  uint64_t k2 = tb->dims[0], n = tb->dims[1];
  if (k != k2) {
    SB sb = {0};
    char buf[96];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matmul ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " by ");
    sb_put(&sb, __tensor_shape_str(b));
    snprintf(buf, sizeof buf,
             " — the inner dimensions must agree (%llu "
             "against %llu)",
             (unsigned long long)k, (unsigned long long)k2);
    sb_put(&sb, buf);
    die(sb.buf);
  }
  uint64_t dims[2] = {m, n};
  uint64_t size = __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < size; i++) out[i] = 0;
  for (uint64_t i = 0; i < m; i++) {
    uint64_t a_row = i * k, o_row = i * n;
    for (uint64_t kk = 0; kk < k; kk++) {
      double aik = ta->data[a_row + kk];
      uint64_t b_row = kk * n;
      for (uint64_t j = 0; j < n; j++)
        out[o_row + j] =
            __canon(out[o_row + j] + aik * tb->data[b_row + j]);
    }
  }
  SB detail = {0};
  sb_put(&detail, "tensor matmul ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, size);
  Val r = __mk_tensor(dims, 2, out, size);
  __gop2(r, "matmul", a, b);
  __decref(a);
  __decref(b);
  return r;
}
/* ---- stone #30: matmul_fast, the NAMED fast path. Under
   __OLA_BLAS — defined by erin.py when its build-time probe
   links a system BLAS — the product is computed by dgemm_:
   its summation order is BLAS's own, so the result's last
   bits may differ from matmul's, and the receipt SAYS SO
   ('path blas'). Without BLAS the reference loop runs and
   the receipt says 'path reference' — in which case the
   result IS the reference result, bits and all. matmul
   itself is untouched above and stays bit-identical across
   backends; parity is scoped by name, and the receipt is
   the testimony of which scope a given product lives in. */
#ifdef __OLA_BLAS
extern void dgemm_(const char *, const char *,
                   const int *, const int *, const int *,
                   const double *, const double *, const int *,
                   const double *, const int *,
                   const double *, double *, const int *);
#endif
static Val __b_matmul_fast(Val a, Val b) {
  Tensor *ta = __need_tensor(a, "matmul_fast");
  Tensor *tb = __need_tensor(b, "matmul_fast");
  if (ta->ndim != 2 || tb->ndim != 2) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matmul_fast ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " by ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — matmul_fast needs two 2-D tensors (use "
                "dot for vectors, reshape to make a matrix)");
    die(sb.buf);
  }
  uint64_t m = ta->dims[0], k = ta->dims[1];
  uint64_t k2 = tb->dims[0], n = tb->dims[1];
  if (k != k2) {
    SB sb = {0};
    char buf[96];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matmul_fast ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " by ");
    sb_put(&sb, __tensor_shape_str(b));
    snprintf(buf, sizeof buf,
             " — the inner dimensions must agree (%llu "
             "against %llu)",
             (unsigned long long)k,
             (unsigned long long)k2);
    sb_put(&sb, buf);
    die(sb.buf);
  }
  uint64_t dims[2] = {m, n};
  uint64_t size = __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(size);
#ifdef __OLA_BLAS
  {
    /* row-major C = A·B through column-major dgemm:
       C^T = B^T·A^T, so dgemm('N','N', n, m, k, 1, B, n,
       A, k, 0, C, n) writes C in row-major order */
    int mm = (int)m, nn = (int)n, kk = (int)k;
    double alpha = 1.0, beta = 0.0;
    dgemm_("N", "N", &nn, &mm, &kk, &alpha,
           tb->data, &nn, ta->data, &kk, &beta, out, &nn);
    for (uint64_t i = 0; i < size; i++)
      out[i] = __canon(out[i]);
  }
#else
  for (uint64_t i = 0; i < size; i++) out[i] = 0;
  for (uint64_t i = 0; i < m; i++) {
    uint64_t a_row = i * k, o_row = i * n;
    for (uint64_t k3 = 0; k3 < k; k3++) {
      double aik = ta->data[a_row + k3];
      uint64_t b_row = k3 * n;
      for (uint64_t j = 0; j < n; j++)
        out[o_row + j] =
            __canon(out[o_row + j] + aik * tb->data[b_row + j]);
    }
  }
#endif
  SB detail = {0};
  sb_put(&detail, "tensor matmul_fast ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
#ifdef __OLA_BLAS
  sb_put(&detail, " path blas");
#else
  sb_put(&detail, " path reference");
#endif
  __tensor_receipt1(detail.buf, dims, 2, out, size);
  Val r = __mk_tensor(dims, 2, out, size);
  __decref(a);
  __decref(b);
  return r;
}
/* ---- operations (v1.14, stone #24): convolution and the FFT.
   The interpreter's operations block carried statement for
   statement: true convolution (kernel flipped), full mode;
   radix-2 FFT over complex values interleaved in an [n, 2]
   tensor; the shape vow in the interpreter's exact words,
   `budget tensor` judged before the allocation, the fixed
   operation order (convolution sums j ascending; the FFT's
   per-stage twiddle is seeded once from libm cos/sin and
   advanced by complex multiplication), NaN canonicalized on
   store — so the digests agree with the other backends. */
static Val __b_conv1d(Val a, Val b) {
  Tensor *ta = __need_tensor(a, "conv1d");
  Tensor *tb = __need_tensor(b, "conv1d");
  if (ta->ndim != 1 || tb->ndim != 1) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot conv1d ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " with ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — conv1d needs two 1-D tensors (a signal "
                "and a kernel)");
    die(sb.buf);
  }
  uint64_t n = ta->dims[0], m = tb->dims[0];
  if (n == 0 || m == 0) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot conv1d ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " with ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — the signal and kernel must both be "
                "non-empty");
    die(sb.buf);
  }
  uint64_t dims[1] = {n + m - 1};
  uint64_t size = __tensor_charge(dims, 1);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < size; i++) {
    int64_t lo = (int64_t)i - (int64_t)(m - 1);
    if (lo < 0) lo = 0;
    int64_t hi = (int64_t)i;
    if (hi > (int64_t)n - 1) hi = (int64_t)n - 1;
    double acc = 0.0;
    for (int64_t j = lo; j <= hi; j++)
      acc = __canon(acc + ta->data[j] * tb->data[i - j]);
    out[i] = acc;
  }
  SB detail = {0};
  sb_put(&detail, "tensor conv1d ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 1));
  __tensor_receipt1(detail.buf, dims, 1, out, size);
  Val r = __mk_tensor(dims, 1, out, size);
  __gop2(r, "barrier:conv1d", a, b);
  __decref(a);
  __decref(b);
  return r;
}
static Val __b_conv2d(Val a, Val b) {
  Tensor *ta = __need_tensor(a, "conv2d");
  Tensor *tb = __need_tensor(b, "conv2d");
  if (ta->ndim != 2 || tb->ndim != 2) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot conv2d ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " with ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — conv2d needs two 2-D tensors (an image "
                "and a kernel)");
    die(sb.buf);
  }
  uint64_t h = ta->dims[0], w = ta->dims[1];
  uint64_t kh = tb->dims[0], kw = tb->dims[1];
  if (h == 0 || w == 0 || kh == 0 || kw == 0) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot conv2d ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " with ");
    sb_put(&sb, __tensor_shape_str(b));
    sb_put(&sb, " — the image and kernel must be non-empty "
                "in every dimension");
    die(sb.buf);
  }
  uint64_t dims[2] = {h + kh - 1, w + kw - 1};
  uint64_t size = __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(size);
  uint64_t oh = dims[0], ow = dims[1];
  for (uint64_t y = 0; y < oh; y++) {
    int64_t ulo = (int64_t)y - (int64_t)(kh - 1);
    if (ulo < 0) ulo = 0;
    int64_t uhi = (int64_t)y;
    if (uhi > (int64_t)h - 1) uhi = (int64_t)h - 1;
    for (uint64_t x = 0; x < ow; x++) {
      int64_t vlo = (int64_t)x - (int64_t)(kw - 1);
      if (vlo < 0) vlo = 0;
      int64_t vhi = (int64_t)x;
      if (vhi > (int64_t)w - 1) vhi = (int64_t)w - 1;
      double acc = 0.0;
      for (int64_t u = ulo; u <= uhi; u++) {
        uint64_t a_row = (uint64_t)u * w;
        uint64_t k_row = (uint64_t)((int64_t)y - u) * kw;
        for (int64_t v = vlo; v <= vhi; v++)
          acc = __canon(acc + ta->data[a_row + (uint64_t)v]
                        * tb->data[k_row + (uint64_t)
                                   ((int64_t)x - v)]);
      }
      out[y * ow + x] = acc;
    }
  }
  SB detail = {0};
  sb_put(&detail, "tensor conv2d ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, size);
  Val r = __mk_tensor(dims, 2, out, size);
  __gop2(r, "barrier:conv2d", a, b);
  __decref(a);
  __decref(b);
  return r;
}
static int __is_pow2(uint64_t n) {
  return n >= 1 && (n & (n - 1)) == 0;
}
/* ---- stone #36: the small-FFT attack — twiddle tables are
   a pure function of (n, invert), so for n <= 65536 they are
   built ONCE and cached (four slots; a fifth distinct pair
   takes the old per-call path). Every cached entry is built
   by the same recurrence from the same cos/sin seed as the
   per-call build, so a cached table is bit-identical to a
   fresh one — the cache removes setup work, never arithmetic.
   Small stages that miss the cache build into a stack buffer
   instead of the arena, and the length-2 stage's only twiddle
   is the seed (1, 0) itself, which needs no table at all. */
typedef struct {
  uint64_t n;
  int invert;
  double **tw;
  uint64_t nstages;
} FftCache;
static FftCache __fft_cache[4];
static double **__fft_tables(uint64_t n, int invert) {
  if (n < 2 || n > 65536) return NULL;
  for (int i = 0; i < 4; i++)
    if (__fft_cache[i].n == n
        && __fft_cache[i].invert == invert)
      return __fft_cache[i].tw;
  int slot = -1;
  for (int i = 0; i < 4; i++)
    if (__fft_cache[i].n == 0) { slot = i; break; }
  if (slot < 0) return NULL;
  uint64_t nstages = 0;
  for (uint64_t l = 2; l <= n; l <<= 1) nstages++;
  double **tw = (double **)__alloc(
      (size_t)nstages * sizeof(double *));
  uint64_t s = 0;
  for (uint64_t length = 2; length <= n; length <<= 1, s++) {
    double ang = 2.0 * 3.141592653589793 / (double)length;
    if (!invert) ang = -ang;
    double wlen_r = cos(ang), wlen_i = sin(ang);
    uint64_t half = length / 2;
    double *t = (double *)__alloc(
        (size_t)(2 * half) * sizeof(double));
    double wr = 1.0, wi = 0.0;
    for (uint64_t off = 0; off < half; off++) {
      t[2 * off] = wr;
      t[2 * off + 1] = wi;
      double nwr = __canon(wr * wlen_r - wi * wlen_i);
      wi = __canon(wr * wlen_i + wi * wlen_r);
      wr = nwr;
    }
    tw[s] = t;
  }
  __fft_cache[slot].n = n;
  __fft_cache[slot].invert = invert;
  __fft_cache[slot].tw = tw;
  __fft_cache[slot].nstages = nstages;
  return tw;
}
static void __fft_go(double *data, uint64_t n, int invert) {
  /* iterative radix-2 Cooley–Tukey over interleaved doubles,
     in place; the interpreter's operation order exactly */
  uint64_t j = 0;
  for (uint64_t i = 1; i < n; i++) {
    uint64_t bit = n >> 1;
    while (j & bit) { j ^= bit; bit >>= 1; }
    j |= bit;
    if (i < j) {
      for (int c = 0; c < 2; c++) {
        double tmp = data[2 * i + c];
        data[2 * i + c] = data[2 * j + c];
        data[2 * j + c] = tmp;
      }
    }
  }
  double **cache_tw = __fft_tables(n, invert);
  uint64_t stage_idx = 0;
  for (uint64_t length = 2; length <= n; length <<= 1) {
    /* on a cache hit the stage's seed is not needed at all —
       the table already holds its values */
    double wlen_r = 0.0, wlen_i = 0.0;
    if (!cache_tw) {
      double ang = 2.0 * 3.141592653589793 / (double)length;
      if (!invert) ang = -ang;
      wlen_r = cos(ang); wlen_i = sin(ang);
    }
    uint64_t half = length / 2;
    /* stone #25: per-stage twiddle table, built by the SAME
       recurrence from the SAME seed, so every table entry is
       bit-identical to the value the old in-loop advance
       produced — results and digests do not change; butterflies
       just load instead of advancing. Stone #36: the table
       comes from the (n, invert) cache when it can, from a
       stack buffer for small stages, and the length-2 stage
       uses the seed directly — same entries, less setup. */
    static const double tw_one[2] = {1.0, 0.0};
    double tw_stack[512];
    double *tw_alloc = NULL;
    const double *tw;
    if (cache_tw) {
      tw = cache_tw[stage_idx];
    } else if (half == 1) {
      tw = tw_one;
    } else if (half <= 256) {
      tw = tw_stack;
      double wr = 1.0, wi = 0.0;
      for (uint64_t off = 0; off < half; off++) {
        tw_stack[2 * off] = wr;
        tw_stack[2 * off + 1] = wi;
        double nwr = __canon(wr * wlen_r - wi * wlen_i);
        wi = __canon(wr * wlen_i + wi * wlen_r);
        wr = nwr;
      }
    } else {
      tw_alloc = __alloc((size_t)(2 * half) * sizeof(double));
      tw = tw_alloc;
      double wr = 1.0, wi = 0.0;
      for (uint64_t off = 0; off < half; off++) {
        tw_alloc[2 * off] = wr;
        tw_alloc[2 * off + 1] = wi;
        double nwr = __canon(wr * wlen_r - wi * wlen_i);
        wi = __canon(wr * wlen_i + wi * wlen_r);
        wr = nwr;
      }
    }
    stage_idx++;
    for (uint64_t base = 0; base < n; base += length) {
      uint64_t off = 0;
#if defined(__AVX2__)
      /* stone #30: two butterflies per __m256d — the pairs
         (off, off+1) are adjacent complex values in both the
         data and the twiddle table, so one load brings both.
         Every lane is the scalar butterfly's own IEEE
         operation on the same two inputs (the complex
         multiply is hsub/hadd of the same two products, the
         canon is the stone #26 compare-and-blend), so the
         results are bit-identical to the scalar loop below;
         the proof is the digest, which does not move. The
         scalar tail runs the odd last butterfly of a stage
         and every stage too small to pair. */
      {
        const __m256d cn = _mm256_set1_pd(__canon_nan_d());
        for (; off + 2 <= half; off += 2) {
          uint64_t u = base + off, v = u + half;
          __m256d W = _mm256_loadu_pd(tw + 2 * off);
          __m256d Ws = _mm256_permute_pd(W, 0x5);
          __m256d V = _mm256_loadu_pd(data + 2 * v);
          __m256d P1 = _mm256_mul_pd(V, W);
          __m256d P2 = _mm256_mul_pd(V, Ws);
          __m256d T = _mm256_unpacklo_pd(
              _mm256_hsub_pd(P1, P2),
              _mm256_hadd_pd(P2, P1));
          T = _mm256_blendv_pd(
              T, cn, _mm256_cmp_pd(T, T, _CMP_UNORD_Q));
          __m256d U = _mm256_loadu_pd(data + 2 * u);
          __m256d up = _mm256_add_pd(U, T);
          __m256d dn = _mm256_sub_pd(U, T);
          _mm256_storeu_pd(data + 2 * u, _mm256_blendv_pd(
              up, cn, _mm256_cmp_pd(up, up, _CMP_UNORD_Q)));
          _mm256_storeu_pd(data + 2 * v, _mm256_blendv_pd(
              dn, cn, _mm256_cmp_pd(dn, dn, _CMP_UNORD_Q)));
        }
      }
#endif
      for (; off < half; off++) {
        uint64_t u = base + off, v = u + half;
        double wr = tw[2 * off], wi = tw[2 * off + 1];
        double ur = data[2 * u], ui = data[2 * u + 1];
        double vr = __canon(data[2 * v] * wr
                            - data[2 * v + 1] * wi);
        double vi = __canon(data[2 * v] * wi
                            + data[2 * v + 1] * wr);
        data[2 * v] = __canon(ur - vr);
        data[2 * v + 1] = __canon(ui - vi);
        data[2 * u] = __canon(ur + vr);
        data[2 * u + 1] = __canon(ui + vi);
      }
    }
    if (tw_alloc)
      __free_block(tw_alloc, (size_t)(2 * half) * sizeof(double));
  }
  if (invert)
    for (uint64_t i = 0; i < 2 * n; i++)
      data[i] = __canon(data[i] / (double)n);
}
static Val __b_fft(Val a) {
  Tensor *t = __need_tensor(a, "fft");
  uint64_t n;
  int complex_in;
  if (t->ndim == 1) { n = t->dims[0]; complex_in = 0; }
  else if (t->ndim == 2 && t->dims[1] == 2) {
    n = t->dims[0]; complex_in = 1;
  } else {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: fft needs a real "
                "[n] or complex [n, 2] tensor, got ");
    sb_put(&sb, __tensor_shape_str(a));
    die(sb.buf);
  }
  if (!__is_pow2(n)) {
    SB sb = {0};
    char buf[192];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: fft needs a "
                "power-of-two length, got ");
    snprintf(buf, sizeof buf, "%llu in ",
             (unsigned long long)n);
    sb_put(&sb, buf);
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " — fft is radix-2 and pads nothing; pad "
                "the signal yourself to the next power of "
                "two");
    die(sb.buf);
  }
  uint64_t dims[2] = {n, 2};
  __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(2 * n);
  for (uint64_t i = 0; i < 2 * n; i++) out[i] = 0.0;
  if (complex_in)
    memcpy(out, t->data, (size_t)(2 * n) * sizeof(double));
  else
    for (uint64_t i = 0; i < n; i++) out[2 * i] = t->data[i];
  __fft_go(out, n, 0);
  SB detail = {0};
  sb_put(&detail, "tensor fft ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, 2 * n);
  Val r = __mk_tensor(dims, 2, out, 2 * n);
  __gop1(r, "barrier:fft", a);
  __decref(a);
  return r;
}
static Val __b_ifft(Val a) {
  Tensor *t = __need_tensor(a, "ifft");
  if (t->ndim != 2 || t->dims[1] != 2) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: ifft needs a complex "
                "[n, 2] tensor, got ");
    sb_put(&sb, __tensor_shape_str(a));
    die(sb.buf);
  }
  uint64_t n = t->dims[0];
  if (!__is_pow2(n)) {
    SB sb = {0};
    char buf[192];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: ifft needs a "
                "power-of-two length, got ");
    snprintf(buf, sizeof buf, "%llu in ",
             (unsigned long long)n);
    sb_put(&sb, buf);
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " — ifft is radix-2 and pads nothing");
    die(sb.buf);
  }
  uint64_t dims[2] = {n, 2};
  __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(2 * n);
  memcpy(out, t->data, (size_t)(2 * n) * sizeof(double));
  __fft_go(out, n, 1);
  SB detail = {0};
  sb_put(&detail, "tensor ifft ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, 2 * n);
  Val r = __mk_tensor(dims, 2, out, 2 * n);
  __gop1(r, "barrier:ifft", a);
  __decref(a);
  return r;
}
/* ---- stone #25: the parity surface (tslice, tstack, trand,
   rfft, tsolve, tdet, tinv). tsave/tload are NOT here: file
   powers live in the interpreter and the JS compiler, and the
   native backend refuses them by name like every other power. */
static int64_t __whole_arg(Val v, const char *what) {
  if (__tag(v) != T_NUM || __num(v) != floor(__num(v))) {
    SB sb = {0};
    sb_put(&sb, what);
    sb_put(&sb, " must be a whole number, got ");
    sb_put(&sb, __fmt(v));
    die(sb.buf);
  }
  return (int64_t)__num(v);
}
static Val __b_tslice(Val t_v, Val ax_v, Val st_v, Val en_v) {
  Tensor *t = __need_tensor(t_v, "tslice");
  int64_t axis = __whole_arg(ax_v, "tslice axis");
  int64_t start = __whole_arg(st_v, "tslice start");
  int64_t stop = __whole_arg(en_v, "tslice stop");
  int64_t ax = axis;
  if (ax < 0) ax += (int64_t)t->ndim;
  if (ax < 0 || ax >= (int64_t)t->ndim) {
    SB sb = {0};
    char nb[64];
    sb_put(&sb, "TENSOR INDEX: tslice axis ");
    snprintf(nb, sizeof nb, "%lld", (long long)axis);
    sb_put(&sb, nb);
    sb_put(&sb, " does not exist in shape ");
    sb_put(&sb, __tensor_shape_str(t_v));
    die(sb.buf);
  }
  int64_t dim = (int64_t)t->dims[ax];
  int64_t lo = start < 0 ? start + dim : start;
  int64_t hi = stop < 0 ? stop + dim : stop;
  if (lo < 0 || hi < lo || hi > dim) {
    SB sb = {0};
    char nb[192];
    sb_put(&sb, "TENSOR INDEX: tslice range [");
    snprintf(nb, sizeof nb, "%lld, %lld) is outside axis %lld "
             "of length %lld in shape ",
             (long long)lo, (long long)hi, (long long)ax,
             (long long)dim);
    sb_put(&sb, nb);
    sb_put(&sb, __tensor_shape_str(t_v));
    die(sb.buf);
  }
  uint64_t dims[8];
  for (uint32_t i = 0; i < t->ndim; i++) dims[i] = t->dims[i];
  dims[ax] = (uint64_t)(hi - lo);
  uint64_t size = __tensor_charge(dims, t->ndim);
  double *out = __tensor_data_alloc(size);
  uint64_t inner = 1, pre = 1;
  for (uint32_t i = (uint32_t)ax + 1; i < t->ndim; i++)
    inner *= t->dims[i];
  for (uint32_t i = 0; i < (uint32_t)ax; i++) pre *= t->dims[i];
  uint64_t slab = inner * (uint64_t)(hi - lo);
  for (uint64_t o = 0; o < pre; o++) {
    const double *src = t->data
        + (o * (uint64_t)dim + (uint64_t)lo) * inner;
    memcpy(out + o * slab, src, (size_t)slab * sizeof(double));
  }
  SB detail = {0};
  char nb[128];
  sb_put(&detail, "tensor tslice ");
  sb_put(&detail, __tensor_shape_str(t_v));
  snprintf(nb, sizeof nb, " axis %lld [%lld, %lld) -> ",
           (long long)ax, (long long)lo, (long long)hi);
  sb_put(&detail, nb);
  sb_put(&detail, __dims_str(dims, t->ndim));
  __tensor_receipt1(detail.buf, dims, t->ndim, out, size);
  Val r = __mk_tensor(dims, t->ndim, out, size);
  __gop_attach(r, "tslice", t_v, VAL_NOTHING, ax, lo, hi);
  __decref(t_v); __decref(ax_v); __decref(st_v); __decref(en_v);
  return r;
}
static Val __b_tstack(Val a, Val b, Val ax_v) {
  Tensor *ta = __need_tensor(a, "tstack");
  Tensor *tb = __need_tensor(b, "tstack");
  int64_t axis = __whole_arg(ax_v, "tstack axis");
  if (ta->ndim != tb->ndim) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: tstack needs two "
                "tensors with the same number of dimensions, "
                "got ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " and ");
    sb_put(&sb, __tensor_shape_str(b));
    die(sb.buf);
  }
  int64_t ax = axis;
  if (ax < 0) ax += (int64_t)ta->ndim;
  if (ax < 0 || ax >= (int64_t)ta->ndim) {
    SB sb = {0};
    char nb[64];
    sb_put(&sb, "TENSOR INDEX: tstack axis ");
    snprintf(nb, sizeof nb, "%lld", (long long)axis);
    sb_put(&sb, nb);
    sb_put(&sb, " does not exist for shape ");
    sb_put(&sb, __tensor_shape_str(a));
    die(sb.buf);
  }
  for (uint32_t i = 0; i < ta->ndim; i++) {
    if (i == (uint32_t)ax) continue;
    if (ta->dims[i] != tb->dims[i]) {
      SB sb = {0};
      char nb[192];
      sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot stack ");
      sb_put(&sb, __tensor_shape_str(a));
      sb_put(&sb, " and ");
      sb_put(&sb, __tensor_shape_str(b));
      snprintf(nb, sizeof nb, " along axis %lld — every "
               "dimension but the stacking axis must agree "
               "(dimension %u: %llu against %llu)",
               (long long)ax, i,
               (unsigned long long)ta->dims[i],
               (unsigned long long)tb->dims[i]);
      sb_put(&sb, nb);
      die(sb.buf);
    }
  }
  uint64_t dims[8];
  for (uint32_t i = 0; i < ta->ndim; i++) dims[i] = ta->dims[i];
  dims[ax] = ta->dims[ax] + tb->dims[ax];
  uint64_t size = __tensor_charge(dims, ta->ndim);
  double *out = __tensor_data_alloc(size);
  uint64_t inner = 1, pre = 1;
  for (uint32_t i = (uint32_t)ax + 1; i < ta->ndim; i++)
    inner *= ta->dims[i];
  for (uint32_t i = 0; i < (uint32_t)ax; i++) pre *= ta->dims[i];
  uint64_t aslab = inner * ta->dims[ax], bslab = inner * tb->dims[ax];
  for (uint64_t o = 0; o < pre; o++) {
    memcpy(out + o * (aslab + bslab), ta->data + o * aslab,
           (size_t)aslab * sizeof(double));
    memcpy(out + o * (aslab + bslab) + aslab, tb->data + o * bslab,
           (size_t)bslab * sizeof(double));
  }
  SB detail = {0};
  char nb[64];
  sb_put(&detail, "tensor tstack ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " + ");
  sb_put(&detail, __tensor_shape_str(b));
  snprintf(nb, sizeof nb, " axis %lld -> ", (long long)ax);
  sb_put(&detail, nb);
  sb_put(&detail, __dims_str(dims, ta->ndim));
  __tensor_receipt1(detail.buf, dims, ta->ndim, out, size);
  Val r = __mk_tensor(dims, ta->ndim, out, size);
  __gop_attach(r, "tstack", a, b, ax, 0, 0);
  __decref(a); __decref(b); __decref(ax_v);
  return r;
}
static Val __b_trand(Val shape_arg, Val seed_v) {
  uint64_t dims[8];
  uint32_t ndim = __parse_shape(shape_arg, "trand", 0, dims);
  int64_t seed = __whole_arg(seed_v, "trand seed");
  uint32_t state = (uint32_t)((uint64_t)(
      ((seed % 4294967296LL) + 4294967296LL) % 4294967296LL));
  if (state == 0) {
    SB sb = {0};
    sb_put(&sb, "TENSOR VALUE: trand seed ");
    sb_put(&sb, __fmt_num((double)seed));
    sb_put(&sb, " gives the xorshift32 state 0, which never "
                "changes — pick any other seed");
    die(sb.buf);
  }
  uint64_t size = __tensor_charge(dims, ndim);
  double *out = __tensor_data_alloc(size);
  uint32_t s = state;
  for (uint64_t i = 0; i < size; i++) {
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    out[i] = (double)s / 4294967296.0;
  }
  SB detail = {0};
  sb_put(&detail, "tensor trand ");
  sb_put(&detail, __dims_str(dims, ndim));
  sb_put(&detail, " seed ");
  sb_put(&detail, __fmt_num((double)seed));
  __tensor_receipt1(detail.buf, dims, ndim, out, size);
  Val r = __mk_tensor(dims, ndim, out, size);
  __decref(shape_arg); __decref(seed_v);
  return r;
}
static Val __b_rfft(Val a) {
  Tensor *t = __need_tensor(a, "rfft");
  if (t->ndim != 1) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: rfft needs a real "
                "[n] tensor, got ");
    sb_put(&sb, __tensor_shape_str(a));
    die(sb.buf);
  }
  uint64_t n = t->dims[0];
  if (!__is_pow2(n)) {
    SB sb = {0};
    char buf[192];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: rfft needs a "
                "power-of-two length, got ");
    snprintf(buf, sizeof buf, "%llu in ",
             (unsigned long long)n);
    sb_put(&sb, buf);
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " — rfft is radix-2 and pads nothing; pad "
                "the signal yourself to the next power of "
                "two");
    die(sb.buf);
  }
  uint64_t dims[2] = {n / 2 + 1, 2};
  __tensor_charge(dims, 2);
  double *out = __tensor_data_alloc(2 * (n / 2 + 1));
  if (n == 1) {
    out[0] = t->data[0];
    out[1] = 0.0;
  } else {
    uint64_t m = n / 2;
    double *z = __tensor_data_alloc(2 * m);
    for (uint64_t i = 0; i < m; i++) {
      z[2 * i] = t->data[2 * i];
      z[2 * i + 1] = t->data[2 * i + 1];
    }
    __fft_go(z, m, 0);
    /* twiddles by recurrence from the stage seed — the seed
       angle is one of fft's own stage angles, and the
       recurrence is the same arithmetic in every backend, so
       the values are bit-identical across backends */
    double ang = -2.0 * 3.141592653589793 / (double)n;
    double sr = cos(ang), si = sin(ang);
    double wr = 1.0, wi = 0.0;
    for (uint64_t k = 0; k <= m; k++) {
      uint64_t k2 = (m - k) % m;
      /* at k == m the packed spectrum wraps: Z[m] is read as
         Z[0], which makes the Nyquist bin come out as
         re(Z[0]) - im(Z[0]), the alternating sum */
      uint64_t kk = k % m;
      double zkr = z[2 * kk], zki = z[2 * kk + 1];
      double zmr = z[2 * k2], zmi = z[2 * k2 + 1];
      double er = (zkr + zmr) / 2.0, ei = (zki - zmi) / 2.0;
      double orr = (zki + zmi) / 2.0, oi = (zmr - zkr) / 2.0;
      out[2 * k] = __canon(er + __canon(wr * orr - wi * oi));
      out[2 * k + 1] = __canon(ei + __canon(wr * oi + wi * orr));
      double nwr = __canon(wr * sr - wi * si);
      wi = __canon(wr * si + wi * sr);
      wr = nwr;
    }
    __free_block(z, (size_t)(2 * m) * sizeof(double));
  }
  SB detail = {0};
  sb_put(&detail, "tensor rfft ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, 2 * (n / 2 + 1));
  Val r = __mk_tensor(dims, 2, out, 2 * (n / 2 + 1));
  __gop1(r, "barrier:rfft", a);
  __decref(a);
  return r;
}
/* one LU factorization with partial pivoting drives tsolve,
   tdet and tinv in every backend; the pivot rule (first row at
   or below the diagonal holding the strictly largest |value|)
   and the operation order are part of the contract, so all
   backends produce identical numbers */
static void __lu_factor(double *lu, uint64_t n, uint64_t *perm) {
  for (uint64_t i = 0; i < n; i++) perm[i] = i;
  for (uint64_t col = 0; col < n; col++) {
    uint64_t piv = col;
    double best = fabs(lu[col * n + col]);
    for (uint64_t r = col + 1; r < n; r++) {
      double v = fabs(lu[r * n + col]);
      if (v > best) { best = v; piv = r; }
    }
    if (best == 0.0) {
      SB sb = {0};
      char nb[64];
      sb_put(&sb, "TENSOR SINGULAR: the matrix is singular "
                  "(a zero pivot at step ");
      snprintf(nb, sizeof nb, "%llu", (unsigned long long)col);
      sb_put(&sb, nb);
      sb_put(&sb, ") — it has no inverse, so this operation "
                  "has no answer");
      die(sb.buf);
    }
    if (piv != col) {
      for (uint64_t cix = 0; cix < n; cix++) {
        double tmp = lu[col * n + cix];
        lu[col * n + cix] = lu[piv * n + cix];
        lu[piv * n + cix] = tmp;
      }
      uint64_t tp = perm[col]; perm[col] = perm[piv];
      perm[piv] = tp;
    }
    for (uint64_t r = col + 1; r < n; r++) {
      double factor = __canon(lu[r * n + col] / lu[col * n + col]);
      lu[r * n + col] = factor;
      for (uint64_t cix = col + 1; cix < n; cix++)
        lu[r * n + cix] = __canon(lu[r * n + cix]
            - __canon(factor * lu[col * n + cix]));
    }
  }
}
static void __lu_solve(const double *lu, uint64_t n,
                       const uint64_t *perm, double *x,
                       uint64_t k) {
  /* x enters holding b's rows; permute, forward, back */
  double *tmp = __alloc((size_t)(n * k) * sizeof(double));
  for (uint64_t i = 0; i < n; i++)
    memcpy(tmp + i * k, x + perm[i] * k,
           (size_t)k * sizeof(double));
  memcpy(x, tmp, (size_t)(n * k) * sizeof(double));
  __free_block(tmp, (size_t)(n * k) * sizeof(double));
  for (uint64_t i = 1; i < n; i++)
    for (uint64_t j = 0; j < i; j++) {
      double f = lu[i * n + j];
      for (uint64_t cix = 0; cix < k; cix++)
        x[i * k + cix] = __canon(x[i * k + cix]
            - __canon(f * x[j * k + cix]));
    }
  for (int64_t i = (int64_t)n - 1; i >= 0; i--) {
    for (uint64_t j = (uint64_t)i + 1; j < n; j++) {
      double f = lu[i * n + j];
      for (uint64_t cix = 0; cix < k; cix++)
        x[i * k + cix] = __canon(x[i * k + cix]
            - __canon(f * x[j * k + cix]));
    }
    double dv = lu[i * n + i];
    for (uint64_t cix = 0; cix < k; cix++)
      x[i * k + cix] = __canon(x[i * k + cix] / dv);
  }
}
static void __need_square(Tensor *t, Val v, const char *who) {
  if (t->ndim != 2 || t->dims[0] != t->dims[1]) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: ");
    sb_put(&sb, who);
    sb_put(&sb, " needs a square [n, n] matrix, got ");
    sb_put(&sb, __tensor_shape_str(v));
    die(sb.buf);
  }
}
static Val __b_tsolve(Val a, Val b) {
  Tensor *ta = __need_tensor(a, "tsolve");
  Tensor *tb = __need_tensor(b, "tsolve");
  __need_square(ta, a, "tsolve");
  uint64_t n = ta->dims[0];
  uint64_t k;
  if (tb->ndim == 1 && tb->dims[0] == n) k = 1;
  else if (tb->ndim == 2 && tb->dims[0] == n) k = tb->dims[1];
  else {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: tsolve needs the "
                "right side to be [n] or [n, k] with the same "
                "n as the matrix ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, ", got ");
    sb_put(&sb, __tensor_shape_str(b));
    die(sb.buf);
  }
  uint64_t dims[8];
  uint32_t ndim = tb->ndim;
  for (uint32_t i = 0; i < ndim; i++) dims[i] = tb->dims[i];
  uint64_t size = __tensor_charge(dims, ndim);
  double *lu = __alloc((size_t)(n * n) * sizeof(double));
  memcpy(lu, ta->data, (size_t)(n * n) * sizeof(double));
  uint64_t *perm = __alloc((size_t)n * sizeof(uint64_t));
  __lu_factor(lu, n, perm);
  double *out = __tensor_data_alloc(size);
  memcpy(out, tb->data, (size_t)size * sizeof(double));
  __lu_solve(lu, n, perm, out, k);
  __free_block(lu, (size_t)(n * n) * sizeof(double));
  __free_block(perm, (size_t)n * sizeof(uint64_t));
  SB detail = {0};
  sb_put(&detail, "tensor tsolve ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, ndim));
  __tensor_receipt1(detail.buf, dims, ndim, out, size);
  Val r = __mk_tensor(dims, ndim, out, size);
  __gop2(r, "barrier:tsolve", a, b);
  __decref(a); __decref(b);
  return r;
}
static Val __b_tdet(Val a) {
  Tensor *t = __need_tensor(a, "tdet");
  __need_square(t, a, "tdet");
  uint64_t n = t->dims[0];
  double *lu = __alloc((size_t)(n * n) * sizeof(double));
  memcpy(lu, t->data, (size_t)(n * n) * sizeof(double));
  uint64_t *perm = __alloc((size_t)n * sizeof(uint64_t));
  /* swap count = parity of the permutation */
  __lu_factor(lu, n, perm);
  uint64_t moved = 0;
  for (uint64_t i = 0; i < n; i++) if (perm[i] != i) moved++;
  /* parity via cycle decomposition */
  int odd = 0;
  {
    char *seen = __alloc((size_t)n);
    memset(seen, 0, (size_t)n);
    for (uint64_t i = 0; i < n; i++) {
      if (seen[i]) continue;
      uint64_t len = 0, j = i;
      while (!seen[j]) { seen[j] = 1; j = perm[j]; len++; }
      if (len > 1) odd ^= (int)((len - 1) & 1);
    }
    __free_block(seen, (size_t)n);
  }
  (void)moved;
  double det = odd ? -1.0 : 1.0;
  for (uint64_t i = 0; i < n; i++)
    det = __canon(det * lu[i * n + i]);
  __free_block(lu, (size_t)(n * n) * sizeof(double));
  __free_block(perm, (size_t)n * sizeof(uint64_t));
  SB detail = {0};
  sb_put(&detail, "tensor tdet ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __fmt_num(det));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, t->data,
                    t->size);
  __decref(a);
  return mk_num(det);
}
static Val __b_tinv(Val a) {
  Tensor *t = __need_tensor(a, "tinv");
  __need_square(t, a, "tinv");
  uint64_t n = t->dims[0];
  uint64_t dims[2] = {n, n};
  uint64_t size = __tensor_charge(dims, 2);
  double *lu = __alloc((size_t)(n * n) * sizeof(double));
  memcpy(lu, t->data, (size_t)(n * n) * sizeof(double));
  uint64_t *perm = __alloc((size_t)n * sizeof(uint64_t));
  __lu_factor(lu, n, perm);
  double *out = __tensor_data_alloc(size);
  double *col = __alloc((size_t)n * sizeof(double));
  for (uint64_t cix = 0; cix < n; cix++) {
    for (uint64_t i = 0; i < n; i++) col[i] = i == cix ? 1.0 : 0.0;
    __lu_solve(lu, n, perm, col, 1);
    for (uint64_t i = 0; i < n; i++) out[i * n + cix] = col[i];
  }
  __free_block(col, (size_t)n * sizeof(double));
  __free_block(lu, (size_t)(n * n) * sizeof(double));
  __free_block(perm, (size_t)n * sizeof(uint64_t));
  SB detail = {0};
  sb_put(&detail, "tensor tinv ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 2));
  __tensor_receipt1(detail.buf, dims, 2, out, size);
  Val r = __mk_tensor(dims, 2, out, size);
  __gop1(r, "barrier:tinv", a);
  __decref(a);
  return r;
}
/* ---- stone #27: the ML layer (matvec, relu, sigmoid, tanh,
   softmax). The portable exp kernel is the interpreter's,
   statement for statement — libm exp is deliberately NOT
   used: its bits are this machine's, not V8's, and a receipt
   digest hashes the bits (the two disagree on about 7.5% of
   inputs, ~1 ulp each — small, and fatal to a chain). The
   build's -ffp-contract=off keeps every operation in the
   written order, so the kernel's bits are the kernel's bits
   on every backend. Softmax subtracts each slice's max
   before exp, per the contract; the receipt names the
   resolved axis. */
static uint32_t __ml_hi(double x) {
  uint32_t w[2];
  memcpy(w, &x, 8);
  return w[1];
}
static double __ml_pow2(int k) {
  uint32_t w[2] = {0, (uint32_t)(k + 1023) << 20};
  double d;
  memcpy(&d, w, 8);
  return d;
}
static double __ml_scalbn(double y, int k) {
  if (k >= -1022 && k <= 1023) return y * __ml_pow2(k);
  if (k < -1022) return (y * __ml_pow2(k + 1000)) * __ml_pow2(-1000);
  return (y * __ml_pow2(1000)) * __ml_pow2(k - 1000);
}
static double __ml_exp(double x) {
  if (x != x) return x + x;
  uint32_t hi = __ml_hi(x);
  if ((hi & 0x7fffffffu) >= 0x7ff00000u)
    return (hi >> 31) == 0 ? INFINITY : 0.0;
  if (x > 709.782712893384) return INFINITY;
  if (x < -745.1332191019411) return 0.0;
  int k;
  double hpart, lpart;
  if (fabs(x) <= 0.2079441541679836) {
    k = 0; hpart = x; lpart = 0.0;
  } else {
    k = (int)(1.4426950408889634 * x + (x > 0 ? 0.5 : -0.5));
    double t = (double)k;
    hpart = x - t * 0.6931471803691238;
    lpart = t * 1.9082149292705877e-10;
  }
  double r = hpart - lpart;
  double t2 = r * r;
  double c = r - t2 * (0.16666666666666666 + t2 * (-0.002777777777777778
    + t2 * (6.613756613756614e-05 + t2 * (-1.6534391534391535e-06
    + t2 * (4.17535139757362e-08 + t2 * (-1.0568380277374986e-09
    + t2 * 2.6765073061369358e-11))))));
  if (k == 0) return 1.0 - ((r * c) / (c - 2.0) - r);
  double y = 1.0 - ((lpart - (r * c) / (2.0 - c)) - hpart);
  return __ml_scalbn(y, k);
}
static double __ml_sigmoid(double x) {
  if (x != x) return x + x;
  if (x >= 0.0) return 1.0 / (1.0 + __ml_exp(-x));
  double e = __ml_exp(x);
  return e / (1.0 + e);
}
static const double __ML_TANH_C[12] = {
  -0.3333333333333333, 0.13333333333333333,
  -0.05396825396825397, 0.021869488536155203,
  -0.008863235529902197, 0.003592128036572481,
  -0.0014558343870513183, 0.000590027440945586,
  -0.00023912911424355248, 9.691537956929451e-05,
  -3.927832388331683e-05, 1.5918905069328964e-05};
static double __ml_tanh(double x) {
  if (x != x) return x + x;
  if (x == 0.0) return x;
  double ax = fabs(x);
  if (ax >= 22.0) return x > 0 ? 1.0 : -1.0;
  if (ax < 0.25) {
    double u = x * x;
    double p = __ML_TANH_C[11];
    for (int i = 10; i >= 0; i--) p = __ML_TANH_C[i] + u * p;
    return x * (1.0 + u * p);
  }
  double t = __ml_exp(2.0 * ax);
  double s = (t - 1.0) / (t + 1.0);
  return x > 0 ? s : -s;
}
static double __ml_relu(double x) {
  if (x != x) return x;
  return x > 0.0 ? x : 0.0;
}
typedef double (*__MlFn)(double);
static Val __ml_activation(Val a, const char *who, __MlFn fn) {
  Tensor *t = __need_tensor(a, who);
  uint64_t size = __tensor_charge(t->dims, t->ndim);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < size; i++)
    out[i] = __canon(fn(t->data[i]));
  SB detail = {0};
  sb_put(&detail, "tensor ");
  sb_put(&detail, who);
  sb_put(&detail, " ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(t->dims, t->ndim));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, out, size);
  Val r = __mk_tensor(t->dims, t->ndim, out, size);
  __gop1(r, who, a);
  __decref(a);
  return r;
}
static Val __b_relu(Val a) {
  return __ml_activation(a, "relu", __ml_relu);
}
static Val __b_sigmoid(Val a) {
  return __ml_activation(a, "sigmoid", __ml_sigmoid);
}
static Val __b_tanh(Val a) {
  return __ml_activation(a, "tanh", __ml_tanh);
}
static Val __b_softmax_go(Val t_v, int64_t axis, int has_axis) {
  Tensor *t = __need_tensor(t_v, "softmax");
  int64_t nd = (int64_t)t->ndim;
  int64_t ax = has_axis ? axis : nd - 1;
  if (has_axis) {
    if (ax < 0) ax += nd;
    if (ax < 0 || ax >= nd) {
      SB sb = {0};
      char nb[64];
      sb_put(&sb, "TENSOR INDEX: softmax axis ");
      snprintf(nb, sizeof nb, "%lld", (long long)axis);
      sb_put(&sb, nb);
      sb_put(&sb, " does not exist in shape ");
      sb_put(&sb, __tensor_shape_str(t_v));
      die(sb.buf);
    }
  }
  uint64_t size = __tensor_charge(t->dims, t->ndim);
  double *out = __tensor_data_alloc(size);
  uint64_t n = t->dims[ax];
  uint64_t stride = 1;
  for (uint32_t d = (uint32_t)ax + 1; d < t->ndim; d++)
    stride *= t->dims[d];
  uint64_t block = n * stride;
  if (size > 0) {
    for (uint64_t base = 0; base < size; base += block) {
      for (uint64_t off = 0; off < stride; off++) {
        double m = 0.0;
        int have = 0, nan = 0;
        for (uint64_t j = 0; j < n; j++) {
          double v = t->data[base + off + j * stride];
          if (v != v) nan = 1;
          else if (!have || v > m) { m = v; have = 1; }
        }
        if (nan) m = NAN;
        double total = 0.0;
        for (uint64_t j = 0; j < n; j++) {
          uint64_t idx = base + off + j * stride;
          double e = __ml_exp(t->data[idx] - m);
          out[idx] = e;
          total += e;
        }
        for (uint64_t j = 0; j < n; j++) {
          uint64_t idx = base + off + j * stride;
          out[idx] = __canon(out[idx] / total);
        }
      }
    }
  }
  SB detail = {0};
  char nb[64];
  sb_put(&detail, "tensor softmax ");
  sb_put(&detail, __tensor_shape_str(t_v));
  snprintf(nb, sizeof nb, " axis %lld -> ", (long long)ax);
  sb_put(&detail, nb);
  sb_put(&detail, __dims_str(t->dims, t->ndim));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, out, size);
  Val r = __mk_tensor(t->dims, t->ndim, out, size);
  __gop_attach(r, "softmax", t_v, VAL_NOTHING, ax, 0, 0);
  __decref(t_v);
  return r;
}
static Val __b_softmax1(Val t) { return __b_softmax_go(t, 0, 0); }
static Val __b_softmax2(Val t, Val ax_v) {
  __need_tensor(t, "softmax");
  int64_t axis = __whole_arg(ax_v, "softmax axis");
  return __b_softmax_go(t, axis, 1);
}
static Val __b_matvec(Val a, Val v) {
  Tensor *ta = __need_tensor(a, "matvec");
  Tensor *tv = __need_tensor(v, "matvec");
  if (ta->ndim != 2 || tv->ndim != 1) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matvec ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " by ");
    sb_put(&sb, __tensor_shape_str(v));
    sb_put(&sb, " — matvec needs a 2-D tensor and a 1-D "
                "tensor (a matrix and a vector; use matmul "
                "for two matrices, dot for two vectors)");
    die(sb.buf);
  }
  uint64_t m = ta->dims[0], n = ta->dims[1];
  if (tv->dims[0] != n) {
    SB sb = {0};
    char buf[96];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot matvec ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " by ");
    sb_put(&sb, __tensor_shape_str(v));
    snprintf(buf, sizeof buf,
             " — the inner dimensions must agree (%llu "
             "against %llu)",
             (unsigned long long)n,
             (unsigned long long)tv->dims[0]);
    sb_put(&sb, buf);
    die(sb.buf);
  }
  uint64_t dims[1] = {m};
  uint64_t size = __tensor_charge(dims, 1);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < m; i++) {
    uint64_t base = i * n;
    double acc = 0.0;
    for (uint64_t k = 0; k < n; k++)
      acc += ta->data[base + k] * tv->data[k];
    out[i] = __canon(acc);
  }
  SB detail = {0};
  sb_put(&detail, "tensor matvec ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(v));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, 1));
  __tensor_receipt1(detail.buf, dims, 1, out, size);
  Val r = __mk_tensor(dims, 1, out, size);
  __gop2(r, "matvec", a, v);
  __decref(a);
  __decref(v);
  return r;
}
/* ---- stone #28: the autograd stone's forward verbs (tlog,
   cross_entropy, tmse). The native backend carries the
   FORWARD verbs — the portable log kernel below is the
   interpreter's, statement for statement, so the losses seal
   the same chains in every home. The training verbs were
   refused by name here in stone #28 and are carried since
   stone #36 (the graph node on the Tensor struct, and the
   backward engine after __b_tmse below). */
static const double __ML_LOG_C[17] = {
  0.030303030303030304, 0.03225806451612903, 0.034482758620689655,
  0.037037037037037035, 0.04, 0.043478260869565216,
  0.047619047619047616, 0.05263157894736842, 0.058823529411764705,
  0.06666666666666667, 0.07692307692307693, 0.09090909090909091,
  0.1111111111111111, 0.14285714285714285, 0.2,
  0.3333333333333333, 1.0};
static double __ml_log(double x) {
  if (x != x) return x + x;
  if (x == INFINITY) return INFINITY;
  if (x == 1.0) return 0.0;
  uint32_t w[2];
  memcpy(w, &x, 8);
  uint32_t field = (w[1] >> 20) & 0x7FFu;
  int e;
  if (field == 0) {
    x = x * __ml_pow2(64);
    memcpy(w, &x, 8);
    field = (w[1] >> 20) & 0x7FFu;
    e = (int)field - 1023 - 64;
  } else {
    e = (int)field - 1023;
  }
  w[1] = (1023u << 20) | (w[1] & 0xFFFFFu);
  double m;
  memcpy(&m, w, 8);
  if (m > 1.4142135623730951) { m = m * 0.5; e = e + 1; }
  double s = (m - 1.0) / (m + 1.0);
  double s2 = s * s;
  double p = __ML_LOG_C[0];
  for (int i = 1; i < 17; i++) p = __ML_LOG_C[i] + s2 * p;
  double logm = 2.0 * s * p;
  return (e * 0.6931471803691238 + logm)
         + e * 1.9082149292705877e-10;
}
static Val __b_tlog(Val a) {
  Tensor *t = __need_tensor(a, "tlog");
  for (uint64_t i = 0; i < t->size; i++) {
    double v = t->data[i];
    if (v != v || v <= 0.0) {
      SB sb = {0};
      sb_put(&sb, "TENSOR VALUE: tlog needs positive numbers, "
                  "got ");
      sb_put(&sb, __fmt_num(v));
      sb_put(&sb, " in ");
      sb_put(&sb, __tensor_shape_str(a));
      sb_put(&sb, " — the log of zero or a negative has no "
                  "real answer, and Ola faults rather than "
                  "return -inf or NaN");
      die(sb.buf);
    }
  }
  uint64_t size = __tensor_charge(t->dims, t->ndim);
  double *out = __tensor_data_alloc(size);
  for (uint64_t i = 0; i < size; i++)
    out[i] = __canon(__ml_log(t->data[i]));
  SB detail = {0};
  sb_put(&detail, "tensor tlog ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(t->dims, t->ndim));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, out, size);
  Val r = __mk_tensor(t->dims, t->ndim, out, size);
  __gop1(r, "tlog", a);
  __decref(a);
  return r;
}
static void __ce_shape_die(Val z, Val y) {
  SB sb = {0};
  sb_put(&sb, "TENSOR SHAPE MISMATCH: cross_entropy needs "
              "logits and targets of the same 2-D shape "
              "[batch, classes], got ");
  sb_put(&sb, __tensor_shape_str(z));
  sb_put(&sb, " and ");
  sb_put(&sb, __tensor_shape_str(y));
  die(sb.buf);
}
static Val __b_cross_entropy(Val a, Val b) {
  Tensor *z = __need_tensor(a, "cross_entropy");
  Tensor *y = __need_tensor(b, "cross_entropy");
  if (z->ndim != 2 || y->ndim != 2 || z->dims[0] != y->dims[0]
      || z->dims[1] != y->dims[1])
    __ce_shape_die(a, b);
  uint64_t batch = z->dims[0], classes = z->dims[1];
  if (batch == 0 || classes == 0) {
    SB sb = {0};
    sb_put(&sb, "TENSOR VALUE: cross_entropy needs a "
                "non-empty [batch, classes], got ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " — there is no loss of nothing");
    die(sb.buf);
  }
  uint64_t one[1] = {1};
  __tensor_charge(one, 1);
  double total = 0.0;
  for (uint64_t i = 0; i < batch; i++) {
    uint64_t base = i * classes;
    double m = 0.0;
    int have = 0, nan = 0;
    for (uint64_t c = 0; c < classes; c++) {
      double v = z->data[base + c];
      if (v != v) nan = 1;
      else if (!have || v > m) { m = v; have = 1; }
    }
    if (nan) m = NAN;
    double s = 0.0;
    for (uint64_t c = 0; c < classes; c++)
      s += __ml_exp(z->data[base + c] - m);
    double lse = m + __ml_log(s);
    for (uint64_t c = 0; c < classes; c++)
      total += y->data[base + c] * (z->data[base + c] - lse);
  }
  double *out = __tensor_data_alloc(1);
  out[0] = __canon(-total / (double)batch);
  SB detail = {0};
  sb_put(&detail, "tensor cross_entropy ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> [1]");
  __tensor_receipt1(detail.buf, one, 1, out, 1);
  Val r = __mk_tensor(one, 1, out, 1);
  __gop2(r, "cross_entropy", a, b);
  __decref(a);
  __decref(b);
  return r;
}
static Val __b_tmse(Val a, Val b) {
  Tensor *p = __need_tensor(a, "tmse");
  Tensor *t = __need_tensor(b, "tmse");
  int same = p->ndim == t->ndim;
  if (same)
    for (uint32_t i = 0; i < p->ndim; i++)
      if (p->dims[i] != t->dims[i]) same = 0;
  if (!same) {
    SB sb = {0};
    sb_put(&sb, "TENSOR SHAPE MISMATCH: tmse needs a "
                "prediction and a target of the same shape, "
                "got ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " and ");
    sb_put(&sb, __tensor_shape_str(b));
    die(sb.buf);
  }
  if (p->size == 0) {
    SB sb = {0};
    sb_put(&sb, "TENSOR VALUE: tmse of an empty tensor ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " — there is nothing to average");
    die(sb.buf);
  }
  uint64_t one[1] = {1};
  __tensor_charge(one, 1);
  double acc = 0.0;
  for (uint64_t i = 0; i < p->size; i++) {
    double d = p->data[i] - t->data[i];
    acc += d * d;
  }
  double *out = __tensor_data_alloc(1);
  out[0] = __canon(acc / (double)p->size);
  SB detail = {0};
  sb_put(&detail, "tensor tmse ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " x ");
  sb_put(&detail, __tensor_shape_str(b));
  sb_put(&detail, " -> [1]");
  __tensor_receipt1(detail.buf, one, 1, out, 1);
  Val r = __mk_tensor(one, 1, out, 1);
  __gop2(r, "tmse", a, b);
  __decref(a);
  __decref(b);
  return r;
}
/* ---- stone #36: the training verbs, carried natively —
   gradients, sgd_step, adam_state, adam_step. Stone #28
   refused these by name here because the graph rides on the
   values and the native tensors were plain packed data; the
   Tensor struct now carries the same (op, inputs, aux) node
   the interpreter's Tensor.gop carries, so the backward
   engine below is eri3's, statement for statement: the same
   walk order (post-order over the values' own nodes, rules
   in reverse), the same per-rule loop orders, the same
   canonicalization points, the same receipt details — so a
   native training run seals the interpreter's chain head,
   bit for bit. The backward pass's internal arithmetic seals
   nothing and charges nothing, as in every home. Scratch
   arrays are plain malloc: machinery, like the checker. */
static double __fdiv(double x, double y) {
  /* IEEE division: C's / is already the interpreter's _fdiv
     (Python needs the special case because its / raises on a
     zero denominator; the hardware result, canonicalized, is
     the same value, signs and NaN included) */
  return __canon(x / y);
}
static int __same_shape(Tensor *a, Tensor *b) {
  if (a->ndim != b->ndim) return 0;
  for (uint32_t i = 0; i < a->ndim; i++)
    if (a->dims[i] != b->dims[i]) return 0;
  return 1;
}
static void __bw_bcast_shape(const uint64_t *xs, uint32_t xnd,
                             const uint64_t *ys, uint32_t ynd,
                             uint64_t *out, uint32_t *ond) {
  uint32_t nd = xnd > ynd ? xnd : ynd;
  *ond = nd;
  for (uint32_t i = 0; i < nd; i++) {
    int64_t ai = (int64_t)i - ((int64_t)nd - (int64_t)xnd);
    int64_t bi = (int64_t)i - ((int64_t)nd - (int64_t)ynd);
    uint64_t da = ai >= 0 ? xs[ai] : 1;
    uint64_t db = bi >= 0 ? ys[bi] : 1;
    out[i] = da > db ? da : db;
  }
}
static void __bw_bcast_strides(const uint64_t *shape, uint32_t nd,
                               const uint64_t *rshape,
                               uint32_t rnd, uint64_t *strides) {
  for (uint32_t i = 0; i < rnd; i++) strides[i] = 0;
  uint64_t acc = 1;
  for (int64_t i = (int64_t)nd - 1; i >= 0; i--) {
    uint32_t ri = (uint32_t)(i + ((int64_t)rnd - (int64_t)nd));
    strides[ri] = shape[i] == 1 ? 0 : acc;
    acc *= shape[i];
  }
}
static double *__bw_bcast_apply(char op, const double *xd,
                                const uint64_t *xshape,
                                uint32_t xnd, const double *yd,
                                const uint64_t *yshape,
                                uint32_t ynd, uint64_t *oshape,
                                uint32_t *ond) {
  __bw_bcast_shape(xshape, xnd, yshape, ynd, oshape, ond);
  uint64_t osize = __dims_size(oshape, *ond);
  double *out = (double *)malloc(
      (size_t)(osize ? osize : 1) * sizeof(double));
  int xsame = xnd == *ond, ysame = ynd == *ond;
  if (xsame)
    for (uint32_t i = 0; i < xnd; i++)
      if (xshape[i] != oshape[i]) xsame = 0;
  if (ysame)
    for (uint32_t i = 0; i < ynd; i++)
      if (yshape[i] != oshape[i]) ysame = 0;
  if (xsame && ysame) {
    for (uint64_t i = 0; i < osize; i++) {
      double x = xd[i], y = yd[i];
      out[i] = op == '+' ? __canon(x + y)
             : op == '-' ? __canon(x - y)
             : op == '*' ? __canon(x * y) : __fdiv(x, y);
    }
    return out;
  }
  uint64_t xstr[8], ystr[8], rstr[8];
  __bw_bcast_strides(xshape, xnd, oshape, *ond, xstr);
  __bw_bcast_strides(yshape, ynd, oshape, *ond, ystr);
  uint64_t acc = 1;
  for (int64_t i = (int64_t)(*ond) - 1; i >= 0; i--) {
    rstr[i] = acc; acc *= oshape[i];
  }
  for (uint64_t flat = 0; flat < osize; flat++) {
    uint64_t rem = flat, xo = 0, yo = 0;
    for (uint32_t i = 0; i < *ond; i++) {
      uint64_t coord = rstr[i] ? rem / rstr[i] : 0;
      rem -= coord * rstr[i];
      xo += coord * xstr[i];
      yo += coord * ystr[i];
    }
    double x = xd[xo], y = yd[yo];
    out[flat] = op == '+' ? __canon(x + y)
              : op == '-' ? __canon(x - y)
              : op == '*' ? __canon(x * y) : __fdiv(x, y);
  }
  return out;
}
static double *__bw_unbroadcast(const double *gd,
                                const uint64_t *gshape,
                                uint32_t gnd, Tensor *t) {
  int same = t->ndim == gnd;
  if (same)
    for (uint32_t i = 0; i < gnd; i++)
      if (gshape[i] != t->dims[i]) same = 0;
  if (same) {
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    memcpy(out, gd, (size_t)t->size * sizeof(double));
    return out;
  }
  double *out = (double *)calloc(
      (size_t)(t->size ? t->size : 1), sizeof(double));
  uint64_t tstr[8], rstr[8];
  __bw_bcast_strides(t->dims, t->ndim, gshape, gnd, tstr);
  uint64_t acc = 1;
  for (int64_t i = (int64_t)gnd - 1; i >= 0; i--) {
    rstr[i] = acc; acc *= gshape[i];
  }
  uint64_t gsize = __dims_size(gshape, gnd);
  for (uint64_t flat = 0; flat < gsize; flat++) {
    uint64_t rem = flat, off = 0;
    for (uint32_t i = 0; i < gnd; i++) {
      uint64_t coord = rstr[i] ? rem / rstr[i] : 0;
      rem -= coord * rstr[i];
      off += coord * tstr[i];
    }
    out[off] = __canon(out[off] + gd[flat]);
  }
  return out;
}
static double *__bw_raw_matmul(const double *ad,
                               const uint64_t *ashape,
                               const double *bd,
                               const uint64_t *bshape) {
  uint64_t m = ashape[0], k = ashape[1], n = bshape[1];
  double *out = (double *)calloc(
      (size_t)(m * n ? m * n : 1), sizeof(double));
  for (uint64_t i = 0; i < m; i++) {
    uint64_t a_row = i * k, o_row = i * n;
    for (uint64_t kk = 0; kk < k; kk++) {
      double aik = ad[a_row + kk];
      uint64_t b_row = kk * n;
      for (uint64_t j = 0; j < n; j++)
        out[o_row + j] = __canon(out[o_row + j]
                                 + aik * bd[b_row + j]);
    }
  }
  return out;
}
static double *__bw_raw_transpose(const double *data,
                                  const uint64_t *shape,
                                  uint32_t nd) {
  uint64_t size = __dims_size(shape, nd);
  double *out = (double *)malloc(
      (size_t)(size ? size : 1) * sizeof(double));
  if (nd == 1) {
    memcpy(out, data, (size_t)size * sizeof(double));
    return out;
  }
  if (nd == 2) {
    uint64_t rows = shape[0], cols = shape[1];
    for (uint64_t i = 0; i < rows; i++)
      for (uint64_t j = 0; j < cols; j++)
        out[j * rows + i] = data[i * cols + j];
    return out;
  }
  uint64_t strides[8];
  uint64_t acc = 1;
  for (int64_t ax = (int64_t)nd - 1; ax >= 0; ax--) {
    strides[ax] = acc; acc *= shape[ax];
  }
  for (uint64_t flat = 0; flat < size; flat++) {
    uint64_t rem = flat, coords[8];
    for (uint32_t ax = 0; ax < nd; ax++) {
      coords[ax] = strides[ax] ? rem / strides[ax] : 0;
      rem %= strides[ax] ? strides[ax] : 1;
    }
    uint64_t dest = 0;
    for (int64_t ax = (int64_t)nd - 1; ax >= 0; ax--)
      dest = dest * shape[ax] + coords[ax];
    out[dest] = data[flat];
  }
  return out;
}
static void __bw_softmax_raw(Tensor *t, int64_t ax, double *out) {
  uint64_t n = t->dims[ax];
  uint64_t stride = 1;
  for (uint32_t d = (uint32_t)ax + 1; d < t->ndim; d++)
    stride *= t->dims[d];
  uint64_t block = n * stride;
  if (t->size == 0) return;
  for (uint64_t base = 0; base < t->size; base += block) {
    for (uint64_t off = 0; off < stride; off++) {
      double m = 0.0;
      int have = 0, nan = 0;
      for (uint64_t j = 0; j < n; j++) {
        double v = t->data[base + off + j * stride];
        if (v != v) nan = 1;
        else if (!have || v > m) { m = v; have = 1; }
      }
      if (nan) m = NAN;
      double total = 0.0;
      for (uint64_t j = 0; j < n; j++) {
        uint64_t idx = base + off + j * stride;
        double e = __ml_exp(t->data[idx] - m);
        out[idx] = e;
        total += e;
      }
      for (uint64_t j = 0; j < n; j++) {
        uint64_t idx = base + off + j * stride;
        out[idx] = __canon(out[idx] / total);
      }
    }
  }
}
typedef struct { Tensor *inp; double *gd; } BwOut;
static double *__bw_opnd(Val v, Tensor *node, int *is_alloc,
                         const uint64_t **shape, uint32_t *nd) {
  if (__tag(v) == T_TENSOR) {
    Tensor *t = __as_tensor(v);
    *is_alloc = 0; *shape = t->dims; *nd = t->ndim;
    return t->data;
  }
  *is_alloc = 1; *shape = node->dims; *nd = node->ndim;
  double *out = (double *)malloc(
      (size_t)(node->size ? node->size : 1) * sizeof(double));
  for (uint64_t i = 0; i < node->size; i++) out[i] = __num(v);
  return out;
}
static int __bw_rule(Tensor *node, double *g, BwOut *outs) {
  const char *op = node->gop->op;
  Val a = node->gop->in[0], b = node->gop->in[1];
  if (strncmp(op, "binop", 5) == 0) {
    char opc = op[5];
    int aT = __tag(a) == T_TENSOR, bT = __tag(b) == T_TENSOR;
    int nout = 0;
    if (opc == '+') {
      if (aT) { outs[nout].inp = __as_tensor(a);
        outs[nout].gd = __bw_unbroadcast(g, node->dims,
                                         node->ndim,
                                         __as_tensor(a));
        nout++; }
      if (bT) { outs[nout].inp = __as_tensor(b);
        outs[nout].gd = __bw_unbroadcast(g, node->dims,
                                         node->ndim,
                                         __as_tensor(b));
        nout++; }
    } else if (opc == '-') {
      if (aT) { outs[nout].inp = __as_tensor(a);
        outs[nout].gd = __bw_unbroadcast(g, node->dims,
                                         node->ndim,
                                         __as_tensor(a));
        nout++; }
      if (bT) {
        double *neg = (double *)malloc(
            (size_t)(node->size ? node->size : 1)
            * sizeof(double));
        for (uint64_t i = 0; i < node->size; i++)
          neg[i] = __canon(-g[i]);
        outs[nout].inp = __as_tensor(b);
        outs[nout].gd = __bw_unbroadcast(neg, node->dims,
                                         node->ndim,
                                         __as_tensor(b));
        free(neg);
        nout++; }
    } else if (opc == '*') {
      if (aT) {
        int al; const uint64_t *bs; uint32_t bnd;
        double *bd = __bw_opnd(b, node, &al, &bs, &bnd);
        uint64_t fs[8]; uint32_t fnd;
        double *full = __bw_bcast_apply('*', g, node->dims,
                                        node->ndim, bd, bs,
                                        bnd, fs, &fnd);
        if (al) free(bd);
        outs[nout].inp = __as_tensor(a);
        outs[nout].gd = __bw_unbroadcast(full, fs, fnd,
                                         __as_tensor(a));
        free(full);
        nout++; }
      if (bT) {
        int al; const uint64_t *as; uint32_t and_;
        double *ad = __bw_opnd(a, node, &al, &as, &and_);
        uint64_t fs[8]; uint32_t fnd;
        double *full = __bw_bcast_apply('*', g, node->dims,
                                        node->ndim, ad, as,
                                        and_, fs, &fnd);
        if (al) free(ad);
        outs[nout].inp = __as_tensor(b);
        outs[nout].gd = __bw_unbroadcast(full, fs, fnd,
                                         __as_tensor(b));
        free(full);
        nout++; }
    } else { /* "/" */
      if (aT) {
        int al; const uint64_t *bs; uint32_t bnd;
        double *bd = __bw_opnd(b, node, &al, &bs, &bnd);
        uint64_t fs[8]; uint32_t fnd;
        double *full = __bw_bcast_apply('/', g, node->dims,
                                        node->ndim, bd, bs,
                                        bnd, fs, &fnd);
        if (al) free(bd);
        outs[nout].inp = __as_tensor(a);
        outs[nout].gd = __bw_unbroadcast(full, fs, fnd,
                                         __as_tensor(a));
        free(full);
        nout++; }
      if (bT) {
        Tensor *bt = __as_tensor(b);
        int al; const uint64_t *as; uint32_t and_;
        double *ad = __bw_opnd(a, node, &al, &as, &and_);
        uint64_t ns[8]; uint32_t nnd;
        double *num = __bw_bcast_apply('*', g, node->dims,
                                       node->ndim, ad, as,
                                       and_, ns, &nnd);
        if (al) free(ad);
        uint64_t ds[8]; uint32_t dnd;
        double *den = __bw_bcast_apply('*', bt->data, bt->dims,
                                       bt->ndim, bt->data,
                                       bt->dims, bt->ndim,
                                       ds, &dnd);
        uint64_t qs[8]; uint32_t qnd;
        double *quo = __bw_bcast_apply('/', num, ns, nnd, den,
                                       ds, dnd, qs, &qnd);
        free(num); free(den);
        double *neg = (double *)malloc(
            (size_t)(node->size ? node->size : 1)
            * sizeof(double));
        uint64_t qsize = __dims_size(qs, qnd);
        for (uint64_t i = 0; i < qsize; i++)
          neg[i] = __canon(-quo[i]);
        free(quo);
        outs[nout].inp = bt;
        outs[nout].gd = __bw_unbroadcast(neg, qs, qnd, bt);
        free(neg);
        nout++; }
    }
    return nout;
  }
  if (strcmp(op, "neg") == 0) {
    Tensor *t = __as_tensor(a);
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < t->size; i++)
      out[i] = __canon(-g[i]);
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "matmul") == 0) {
    Tensor *ta = __as_tensor(a), *tb = __as_tensor(b);
    double *bt = __bw_raw_transpose(tb->data, tb->dims,
                                    tb->ndim);
    double *at = __bw_raw_transpose(ta->data, ta->dims,
                                    ta->ndim);
    uint64_t bts[2] = {tb->dims[1], tb->dims[0]};
    uint64_t ats[2] = {ta->dims[1], ta->dims[0]};
    outs[0].inp = ta;
    outs[0].gd = __bw_raw_matmul(g, node->dims, bt, bts);
    outs[1].inp = tb;
    outs[1].gd = __bw_raw_matmul(at, ats, g, node->dims);
    free(bt); free(at);
    return 2;
  }
  if (strcmp(op, "matvec") == 0) {
    Tensor *ta = __as_tensor(a), *tv = __as_tensor(b);
    uint64_t m = ta->dims[0], n = ta->dims[1];
    double *da = (double *)malloc(
        (size_t)(m * n ? m * n : 1) * sizeof(double));
    for (uint64_t i = 0; i < m; i++)
      for (uint64_t j = 0; j < n; j++)
        da[i * n + j] = __canon(g[i] * tv->data[j]);
    double *dv = (double *)malloc(
        (size_t)(n ? n : 1) * sizeof(double));
    for (uint64_t j = 0; j < n; j++) {
      double acc = 0.0;
      for (uint64_t i = 0; i < m; i++)
        acc += ta->data[i * n + j] * g[i];
      dv[j] = __canon(acc);
    }
    outs[0].inp = ta; outs[0].gd = da;
    outs[1].inp = tv; outs[1].gd = dv;
    return 2;
  }
  if (strcmp(op, "transpose") == 0) {
    Tensor *t = __as_tensor(a);
    outs[0].inp = t;
    outs[0].gd = __bw_raw_transpose(g, node->dims, node->ndim);
    return 1;
  }
  if (strcmp(op, "reshape") == 0) {
    Tensor *t = __as_tensor(a);
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    memcpy(out, g, (size_t)t->size * sizeof(double));
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "tslice") == 0) {
    Tensor *t = __as_tensor(a);
    int64_t ax = node->gop->aux[0], lo = node->gop->aux[1],
            hi = node->gop->aux[2];
    double *out = (double *)calloc(
        (size_t)(t->size ? t->size : 1), sizeof(double));
    uint64_t inner = 1, pre = 1;
    for (uint32_t i = (uint32_t)ax + 1; i < t->ndim; i++)
      inner *= t->dims[i];
    for (uint32_t i = 0; i < (uint32_t)ax; i++)
      pre *= t->dims[i];
    uint64_t slab = inner * (uint64_t)(hi - lo);
    for (uint64_t o = 0; o < pre; o++) {
      double *dst = out + (o * t->dims[ax] + (uint64_t)lo)
                    * inner;
      memcpy(dst, g + o * slab, (size_t)slab * sizeof(double));
    }
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "tstack") == 0) {
    Tensor *ta = __as_tensor(a), *tb = __as_tensor(b);
    int64_t ax = node->gop->aux[0];
    uint64_t inner = 1, pre = 1;
    for (uint32_t i = (uint32_t)ax + 1; i < ta->ndim; i++)
      inner *= ta->dims[i];
    for (uint32_t i = 0; i < (uint32_t)ax; i++)
      pre *= ta->dims[i];
    uint64_t aslab = inner * ta->dims[ax];
    uint64_t bslab = inner * tb->dims[ax];
    double *da = (double *)calloc(
        (size_t)(ta->size ? ta->size : 1), sizeof(double));
    double *db = (double *)calloc(
        (size_t)(tb->size ? tb->size : 1), sizeof(double));
    for (uint64_t o = 0; o < pre; o++) {
      memcpy(da + o * aslab, g + o * (aslab + bslab),
             (size_t)aslab * sizeof(double));
      memcpy(db + o * bslab,
             g + o * (aslab + bslab) + aslab,
             (size_t)bslab * sizeof(double));
    }
    outs[0].inp = ta; outs[0].gd = da;
    outs[1].inp = tb; outs[1].gd = db;
    return 2;
  }
  if (strcmp(op, "relu") == 0) {
    Tensor *t = __as_tensor(a);
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < t->size; i++)
      out[i] = __canon(g[i] * (t->data[i] > 0.0 ? 1.0 : 0.0));
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "sigmoid") == 0) {
    Tensor *t = __as_tensor(a);
    double *y = node->data;
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < t->size; i++)
      out[i] = __canon(g[i] * __canon(y[i]
                                      * __canon(1.0 - y[i])));
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "tanh") == 0) {
    Tensor *t = __as_tensor(a);
    double *y = node->data;
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < t->size; i++)
      out[i] = __canon(g[i] * __canon(1.0
                                      - __canon(y[i] * y[i])));
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "softmax") == 0) {
    Tensor *t = __as_tensor(a);
    int64_t ax = node->gop->aux[0];
    double *y = node->data;
    uint64_t n = node->dims[ax];
    uint64_t stride = 1;
    for (uint32_t d = (uint32_t)ax + 1; d < node->ndim; d++)
      stride *= node->dims[d];
    uint64_t block = n * stride;
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    for (uint64_t base = 0; base < t->size; base += block) {
      for (uint64_t off = 0; off < stride; off++) {
        double dot = 0.0;
        for (uint64_t j = 0; j < n; j++) {
          uint64_t idx = base + off + j * stride;
          dot += g[idx] * y[idx];
        }
        for (uint64_t j = 0; j < n; j++) {
          uint64_t idx = base + off + j * stride;
          out[idx] = __canon(y[idx] * (g[idx] - dot));
        }
      }
    }
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "tlog") == 0) {
    Tensor *t = __as_tensor(a);
    double *out = (double *)malloc(
        (size_t)(t->size ? t->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < t->size; i++)
      out[i] = __fdiv(g[i], t->data[i]);
    outs[0].inp = t; outs[0].gd = out;
    return 1;
  }
  if (strcmp(op, "cross_entropy") == 0) {
    Tensor *z = __as_tensor(a), *y = __as_tensor(b);
    uint64_t batch = z->dims[0], classes = z->dims[1];
    double scale = g[0];
    double *probs = (double *)malloc(
        (size_t)(z->size ? z->size : 1) * sizeof(double));
    __bw_softmax_raw(z, (int64_t)z->ndim - 1, probs);
    double *dl = (double *)malloc(
        (size_t)(z->size ? z->size : 1) * sizeof(double));
    for (uint64_t idx = 0; idx < z->size; idx++) {
      double v = __canon(probs[idx] - y->data[idx]);
      v = __canon(v / (double)batch);
      dl[idx] = __canon(v * scale);
    }
    free(probs);
    double *dy = (double *)malloc(
        (size_t)(z->size ? z->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < batch; i++) {
      uint64_t base = i * classes;
      double m = 0.0;
      int have = 0, nan = 0;
      for (uint64_t c = 0; c < classes; c++) {
        double v = z->data[base + c];
        if (v != v) nan = 1;
        else if (!have || v > m) { m = v; have = 1; }
      }
      if (nan) m = NAN;
      double s = 0.0;
      for (uint64_t c = 0; c < classes; c++)
        s += __ml_exp(z->data[base + c] - m);
      double lse = m + __ml_log(s);
      for (uint64_t c = 0; c < classes; c++) {
        uint64_t idx = base + c;
        double v = __canon(-(z->data[idx] - lse)
                           / (double)batch);
        dy[idx] = __canon(v * scale);
      }
    }
    outs[0].inp = z; outs[0].gd = dl;
    outs[1].inp = y; outs[1].gd = dy;
    return 2;
  }
  if (strcmp(op, "tmse") == 0) {
    Tensor *p = __as_tensor(a), *t = __as_tensor(b);
    double factor = __canon(__canon(2.0 * g[0])
                            / (double)p->size);
    double *dp = (double *)malloc(
        (size_t)(p->size ? p->size : 1) * sizeof(double));
    double *dt = (double *)malloc(
        (size_t)(p->size ? p->size : 1) * sizeof(double));
    for (uint64_t i = 0; i < p->size; i++) {
      dp[i] = __canon(factor * (p->data[i] - t->data[i]));
      dt[i] = __canon(factor * (t->data[i] - p->data[i]));
    }
    outs[0].inp = p; outs[0].gd = dp;
    outs[1].inp = t; outs[1].gd = dt;
    return 2;
  }
  return -1;
}
static const char *__GRADIENT_OPS =
    "the element-wise operations, matmul, matvec, transpose, "
    "reshape, tslice, tstack, relu, sigmoid, tanh, softmax, "
    "tlog, cross_entropy and tmse";
static int __bw_known(const char *op) {
  static const char *names[] = {
      "neg", "matmul", "matvec", "transpose", "reshape",
      "tslice", "tstack", "relu", "sigmoid", "tanh", "softmax",
      "tlog", "cross_entropy", "tmse"};
  if (strncmp(op, "binop", 5) == 0 && op[5]
      && strchr("+-*/", op[5]) && !op[6]) return 1;
  for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++)
    if (strcmp(op, names[i]) == 0) return 1;
  return 0;
}
typedef struct { Tensor *t; int done; } WalkEnt;
static Val __b_gradients(Val loss_v, Val leaves_v) {
  Tensor *loss = __need_tensor(loss_v, "gradients");
  if (loss->size != 1) {
    SB sb = {0};
    char nb[256];
    sb_put(&sb, "GRADIENT: gradients needs a one-element "
                "tensor as its loss, got ");
    sb_put(&sb, __tensor_shape_str(loss_v));
    snprintf(nb, sizeof nb, " (%llu elements) — build the "
             "loss with cross_entropy or tmse, or reduce the "
             "output to one element first",
             (unsigned long long)loss->size);
    sb_put(&sb, nb);
    die(sb.buf);
  }
  if (__tag(leaves_v) != T_LIST) {
    die("gradients needs a list of tensors to differentiate "
        "against — gradients(loss, [w, b])");
  }
  List *leaves = __as_list(leaves_v);
  for (uint32_t i = 0; i < leaves->len; i++)
    if (__tag(leaves->items[i]) != T_TENSOR) {
      die("gradients needs a list of tensors to differentiate "
          "against — gradients(loss, [w, b])");
    }
  /* the graph walk, the interpreter's exactly: post-order
     over the values' own nodes via an explicit stack */
  WalkEnt *stack = NULL;
  size_t sn = 0, scap = 0;
  Tensor **seen = NULL;
  size_t seen_n = 0, seen_cap = 0;
  Tensor **order = NULL;
  size_t on = 0, ocap = 0;
#define BW_PUSH(arr, n, cap, v) do { \
    if ((n) == (cap)) { \
      (cap) = (cap) ? (cap) * 2 : 16; \
      (arr) = realloc((arr), (cap) * sizeof(*(arr))); \
    } \
    (arr)[(n)++] = (v); } while (0)
  {
    WalkEnt e = {loss, 0};
    BW_PUSH(stack, sn, scap, e);
  }
  while (sn) {
    WalkEnt e = stack[--sn];
    Tensor *t = e.t;
    if (e.done) { BW_PUSH(order, on, ocap, t); continue; }
    int dup = 0;
    for (size_t i = 0; i < seen_n; i++)
      if (seen[i] == t) dup = 1;
    if (dup) continue;
    BW_PUSH(seen, seen_n, seen_cap, t);
    { WalkEnt e2 = {t, 1}; BW_PUSH(stack, sn, scap, e2); }
    if (t->gop) {
      for (int gi = 0; gi < 2; gi++) {
        Val inp = t->gop->in[gi];
        if (__tag(inp) == T_TENSOR) {
          WalkEnt e3 = {__as_tensor(inp), 0};
          BW_PUSH(stack, sn, scap, e3);
        }
      }
    }
  }
  /* the gradient map: tensor -> accumulated gradient data */
  Tensor **gkeys = NULL;
  double **gvals = NULL;
  size_t gn = 0, gcap = 0;
  {
    double *one = (double *)malloc(sizeof(double));
    one[0] = 1.0;
    BW_PUSH(gkeys, gn, gcap, loss);
    /* gvals grows in step with gkeys */
    gvals = realloc(gvals, gcap * sizeof(double *));
    gvals[gn - 1] = one;
  }
  for (size_t oi = on; oi-- > 0; ) {
    Tensor *node = order[oi];
    double *g = NULL;
    for (size_t i = 0; i < gn; i++)
      if (gkeys[i] == node) g = gvals[i];
    if (!g || !node->gop) continue;
    const char *op = node->gop->op;
    if (strncmp(op, "barrier:", 8) == 0) {
      SB sb = {0};
      sb_put(&sb, "GRADIENT REFUSED: the loss depends on ");
      sb_put(&sb, op + 8);
      sb_put(&sb, ", which has no backward rule — the "
                  "gradient does not flow through it (the "
                  "rules cover ");
      sb_put(&sb, __GRADIENT_OPS);
      sb_put(&sb, ")");
      die(sb.buf);
    }
    if (!__bw_known(op)) {
      SB sb = {0};
      sb_put(&sb, "GRADIENT REFUSED: no backward rule for ");
      sb_put(&sb, op);
      sb_put(&sb, " — the rules cover ");
      sb_put(&sb, __GRADIENT_OPS);
      die(sb.buf);
    }
    BwOut outs[2];
    int nout = __bw_rule(node, g, outs);
    for (int k = 0; k < nout; k++) {
      double *acc = NULL;
      size_t ai = 0;
      for (size_t i = 0; i < gn; i++)
        if (gkeys[i] == outs[k].inp) { acc = gvals[i]; ai = i; }
      if (acc) {
        for (uint64_t i = 0; i < outs[k].inp->size; i++)
          acc[i] = __canon(acc[i] + outs[k].gd[i]);
        free(outs[k].gd);
      } else {
        if (gn == gcap) {
          gcap = gcap ? gcap * 2 : 16;
          gkeys = realloc(gkeys, gcap * sizeof(Tensor *));
          gvals = realloc(gvals, gcap * sizeof(double *));
        }
        gkeys[gn] = outs[k].inp;
        gvals[gn] = outs[k].gd;
        gn++;
      }
    }
  }
  Val result = mk_list();
  for (uint32_t n = 0; n < leaves->len; n++) {
    Tensor *leaf = __as_tensor(leaves->items[n]);
    double *gd = NULL;
    for (size_t i = 0; i < gn; i++)
      if (gkeys[i] == leaf) gd = gvals[i];
    if (!gd) {
      SB sb = {0};
      char nb[64];
      sb_put(&sb, "GRADIENT: the loss does not depend on "
                  "argument ");
      snprintf(nb, sizeof nb, "%u (", n + 1);
      sb_put(&sb, nb);
      sb_put(&sb, __dims_str(leaf->dims, leaf->ndim));
      sb_put(&sb, ") — no recorded operation connects it to "
                  "the loss");
      die(sb.buf);
    }
    uint64_t size = __tensor_charge(leaf->dims, leaf->ndim);
    SB detail = {0};
    sb_put(&detail, "tensor grad ");
    sb_put(&detail, __dims_str(leaf->dims, leaf->ndim));
    sb_put(&detail, " from loss ");
    sb_put(&detail, __dims_str(loss->dims, loss->ndim));
    __tensor_receipt1(detail.buf, leaf->dims, leaf->ndim, gd,
                      size);
    double *copy = __tensor_data_alloc(size);
    memcpy(copy, gd, (size_t)size * sizeof(double));
    __push_o(result, __mk_tensor(leaf->dims, leaf->ndim, copy,
                                 size));
  }
  for (size_t i = 0; i < gn; i++) free(gvals[i]);
  free(gkeys); free(gvals);
  free(stack); free(seen); free(order);
#undef BW_PUSH
  __decref(loss_v);
  __decref(leaves_v);
  return result;
}
static void __checked_step_args(Val params_v, Val grads_v,
                                Val lr_v, const char *who,
                                List **pl, List **gl,
                                double *lr) {
  if (__tag(params_v) != T_LIST || __tag(grads_v) != T_LIST) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs two lists of tensors of the same "
                "length — the parameters and their gradients");
    die(sb.buf);
  }
  *pl = __as_list(params_v);
  *gl = __as_list(grads_v);
  if ((*pl)->len != (*gl)->len) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs two lists of tensors of the same "
                "length — the parameters and their gradients");
    die(sb.buf);
  }
  for (uint32_t i = 0; i < (*pl)->len; i++)
    if (__tag((*pl)->items[i]) != T_TENSOR
        || __tag((*gl)->items[i]) != T_TENSOR) {
      SB sb = {0};
      sb_put(&sb, who);
      sb_put(&sb, " needs two lists of tensors of the same "
                  "length — the parameters and their "
                  "gradients");
      die(sb.buf);
    }
  for (uint32_t i = 0; i < (*pl)->len; i++) {
    Tensor *p = __as_tensor((*pl)->items[i]);
    Tensor *g = __as_tensor((*gl)->items[i]);
    if (!__same_shape(p, g)) {
      SB sb = {0};
      char nb[64];
      sb_put(&sb, "GRADIENT SHAPE MISMATCH: ");
      sb_put(&sb, who);
      snprintf(nb, sizeof nb, " parameter %u is ", i + 1);
      sb_put(&sb, nb);
      sb_put(&sb, __dims_str(p->dims, p->ndim));
      sb_put(&sb, " but its gradient is ");
      sb_put(&sb, __dims_str(g->dims, g->ndim));
      sb_put(&sb, " — a step needs the pair to agree");
      die(sb.buf);
    }
  }
  if (__tag(lr_v) != T_NUM) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs a numeric learning rate, got ");
    sb_put(&sb, __fmt(lr_v));
    die(sb.buf);
  }
  *lr = __num(lr_v);
}
static Val __b_sgd_step(Val params_v, Val grads_v, Val lr_v) {
  List *pl, *gl;
  double lr;
  __checked_step_args(params_v, grads_v, lr_v, "sgd_step",
                      &pl, &gl, &lr);
  Val result = mk_list();
  for (uint32_t i = 0; i < pl->len; i++) {
    Tensor *p = __as_tensor(pl->items[i]);
    Tensor *g = __as_tensor(gl->items[i]);
    uint64_t size = __tensor_charge(p->dims, p->ndim);
    double *data = __tensor_data_alloc(size);
    for (uint64_t j = 0; j < size; j++)
      data[j] = __canon(p->data[j] - lr * g->data[j]);
    SB detail = {0};
    sb_put(&detail, "tensor sgd ");
    sb_put(&detail, __dims_str(p->dims, p->ndim));
    sb_put(&detail, " lr ");
    sb_put(&detail, __fmt_num(lr));
    sb_put(&detail, " -> ");
    sb_put(&detail, __dims_str(p->dims, p->ndim));
    __tensor_receipt1(detail.buf, p->dims, p->ndim, data, size);
    __push_o(result, __mk_tensor(p->dims, p->ndim, data, size));
  }
  __decref(params_v);
  __decref(grads_v);
  __decref(lr_v);
  return result;
}
static Val __b_adam_state(Val params_v) {
  if (__tag(params_v) != T_LIST) {
    die("adam_state takes a list of parameter tensors — "
        "adam_state(params)");
  }
  List *pl = __as_list(params_v);
  for (uint32_t i = 0; i < pl->len; i++)
    if (__tag(pl->items[i]) != T_TENSOR) {
      die("adam_state takes a list of parameter tensors — "
          "adam_state(params)");
    }
  Val ms = mk_list(), vs = mk_list();
  for (uint32_t i = 0; i < pl->len; i++) {
    Tensor *p = __as_tensor(pl->items[i]);
    for (int half = 0; half < 2; half++) {
      Val shape = mk_list();
      for (uint32_t d = 0; d < p->ndim; d++)
        __push_o(shape, mk_num((double)p->dims[d]));
      __push_o(half ? vs : ms,
               __tensor_filled(shape, "zeros", 0));
    }
  }
  Val rec = mk_rec();
  __rec_set_cstr(rec, "m", ms);
  __rec_set_cstr(rec, "v", vs);
  __rec_set_cstr(rec, "t", mk_num(0));
  __decref(params_v);
  return rec;
}
static void __adam_bad(const char *why) {
  SB sb = {0};
  sb_put(&sb, "adam_step's state is not an adam_state record "
              "— ");
  sb_put(&sb, why);
  sb_put(&sb, "; build it with adam_state(params) and carry "
              "the record adam_step returns");
  die(sb.buf);
}
static Val __b_adam_step(Val params_v, Val grads_v, Val state_v,
                         Val lr_v) {
  List *pl, *gl;
  double lr;
  __checked_step_args(params_v, grads_v, lr_v, "adam_step",
                      &pl, &gl, &lr);
  if (__tag(state_v) != T_REC) {
    SB why = {0};
    sb_put(&why, "got ");
    sb_put(&why, __type_name_c(state_v));
    __adam_bad(why.buf);
  }
  Rec *rec = __as_rec(state_v);
  Val mv, vv, tv;
  int has_m = __rec_get(rec, "m", &mv);
  int has_v = __rec_get(rec, "v", &vv);
  int has_t = __rec_get(rec, "t", &tv);
  if (!has_m || !has_v || __tag(mv) != T_LIST
      || __tag(vv) != T_LIST
      || __as_list(mv)->len != pl->len
      || __as_list(vv)->len != pl->len) {
    __adam_bad("its m and v must be lists of tensors, one "
               "per parameter");
  }
  List *ml = __as_list(mv), *vl = __as_list(vv);
  for (uint32_t i = 0; i < pl->len; i++)
    if (__tag(ml->items[i]) != T_TENSOR
        || __tag(vl->items[i]) != T_TENSOR) {
      __adam_bad("its m and v must be lists of tensors, one "
                 "per parameter");
    }
  for (uint32_t i = 0; i < pl->len; i++) {
    Tensor *p = __as_tensor(pl->items[i]);
    Tensor *mm = __as_tensor(ml->items[i]);
    Tensor *vm = __as_tensor(vl->items[i]);
    if (!__same_shape(mm, p) || !__same_shape(vm, p)) {
      SB why = {0};
      char nb[96];
      snprintf(nb, sizeof nb, "state tensor %u does not "
               "match parameter %u's shape ", i + 1, i + 1);
      sb_put(&why, nb);
      sb_put(&why, __dims_str(p->dims, p->ndim));
      __adam_bad(why.buf);
    }
  }
  if (!has_t || __tag(tv) != T_NUM || __num(tv) != floor(__num(tv))
      || __num(tv) < 0) {
    __adam_bad("its t must be a whole step count, 0 or more");
  }
  int64_t t = (int64_t)__num(tv) + 1;
  /* the bias corrections: beta^t by repeated multiplication —
     the same products in the same order in every home */
  double p1 = 1.0, p2 = 1.0;
  for (int64_t i = 0; i < t; i++) p1 *= 0.9;
  for (int64_t i = 0; i < t; i++) p2 *= 0.999;
  double corr1 = 1.0 - p1, corr2 = 1.0 - p2;
  Val new_params = mk_list(), new_ms = mk_list(),
      new_vs = mk_list();
  for (uint32_t i = 0; i < pl->len; i++) {
    Tensor *p = __as_tensor(pl->items[i]);
    Tensor *g = __as_tensor(gl->items[i]);
    Tensor *mo = __as_tensor(ml->items[i]);
    Tensor *vo = __as_tensor(vl->items[i]);
    uint64_t size = __tensor_charge(p->dims, p->ndim);
    double *m_new = __tensor_data_alloc(size);
    double *v_new = __tensor_data_alloc(size);
    double *data = __tensor_data_alloc(size);
    for (uint64_t j = 0; j < size; j++) {
      double mn = __canon(0.9 * mo->data[j]
                          + (1.0 - 0.9) * g->data[j]);
      double vn = __canon(0.999 * vo->data[j]
                          + (1.0 - 0.999)
                            * (g->data[j] * g->data[j]));
      m_new[j] = mn;
      v_new[j] = vn;
      double mhat = mn / corr1;
      double vhat = vn / corr2;
      double step = mhat / (sqrt(vhat) + 1e-8);
      data[j] = __canon(p->data[j] - lr * step);
    }
    SB detail = {0};
    char nb[64];
    sb_put(&detail, "tensor adam ");
    sb_put(&detail, __dims_str(p->dims, p->ndim));
    snprintf(nb, sizeof nb, " step %lld lr ", (long long)t);
    sb_put(&detail, nb);
    sb_put(&detail, __fmt_num(lr));
    sb_put(&detail, " -> ");
    sb_put(&detail, __dims_str(p->dims, p->ndim));
    __tensor_receipt1(detail.buf, p->dims, p->ndim, data, size);
    __push_o(new_params, __mk_tensor(p->dims, p->ndim, data,
                                     size));
    __push_o(new_ms, __mk_tensor(p->dims, p->ndim, m_new,
                                 size));
    __push_o(new_vs, __mk_tensor(p->dims, p->ndim, v_new,
                                 size));
  }
  Val new_state = mk_rec();
  __rec_set_cstr(new_state, "m", new_ms);
  __rec_set_cstr(new_state, "v", new_vs);
  __rec_set_cstr(new_state, "t", mk_num((double)t));
  Val result = mk_rec();
  __rec_set_cstr(result, "params", new_params);
  __rec_set_cstr(result, "state", new_state);
  __decref(params_v);
  __decref(grads_v);
  __decref(state_v);
  __decref(lr_v);
  return result;
}
static Val __b_transpose(Val a) {
  Tensor *t = __need_tensor(a, "transpose");
  uint64_t dims[8];
  for (uint32_t i = 0; i < t->ndim; i++)
    dims[i] = t->dims[t->ndim - 1 - i];
  uint64_t size = __tensor_charge(dims, t->ndim);
  double *out = __tensor_data_alloc(size);
  if (t->ndim == 1) {
    memcpy(out, t->data, (size_t)size * sizeof(double));
  } else if (t->ndim == 2) {
    uint64_t rows = t->dims[0], cols = t->dims[1];
    for (uint64_t i = 0; i < rows; i++)
      for (uint64_t j = 0; j < cols; j++)
        out[j * rows + i] = t->data[i * cols + j];
  } else {
    uint64_t strides[8];
    uint64_t acc = 1;
    for (int ax = (int)t->ndim - 1; ax >= 0; ax--) {
      strides[ax] = acc;
      acc *= t->dims[ax];
    }
    for (uint64_t flat = 0; flat < t->size; flat++) {
      uint64_t rem = flat, coords[8];
      for (uint32_t ax = 0; ax < t->ndim; ax++) {
        coords[ax] = rem / strides[ax];
        rem %= strides[ax];
      }
      uint64_t dest = 0;
      for (int ax = (int)t->ndim - 1; ax >= 0; ax--)
        dest = dest * t->dims[ax] + coords[ax];
      out[dest] = t->data[flat];
    }
  }
  SB detail = {0};
  sb_put(&detail, "tensor transpose ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, t->ndim));
  __tensor_receipt1(detail.buf, dims, t->ndim, out, size);
  Val r = __mk_tensor(dims, t->ndim, out, size);
  __gop1(r, "transpose", a);
  __decref(a);
  return r;
}
static Val __b_reshape(Val a, Val b) {
  Tensor *t = __need_tensor(a, "reshape");
  uint64_t dims[8];
  uint32_t ndim = __parse_shape(b, "reshape", 1, dims);
  int has_infer = 0;
  for (uint32_t i = 0; i < ndim; i++)
    if (dims[i] == TENSOR_INFER) has_infer = 1;
  if (has_infer) {
    uint64_t known = 1;
    for (uint32_t i = 0; i < ndim; i++)
      if (dims[i] != TENSOR_INFER) known *= dims[i];
    if (known == 0 || t->size % known != 0) {
      SB sb = {0};
      char buf[128];
      sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot reshape ");
      sb_put(&sb, __tensor_shape_str(a));
      snprintf(buf, sizeof buf, " (%llu elements) to ",
               (unsigned long long)t->size);
      sb_put(&sb, buf);
      /* the shape as written, -1 and all */
      sb_put(&sb, "[");
      for (uint32_t i = 0; i < ndim; i++) {
        if (i) sb_put(&sb, ", ");
        if (dims[i] == TENSOR_INFER) sb_put(&sb, "-1");
        else {
          snprintf(buf, sizeof buf, "%llu",
                   (unsigned long long)dims[i]);
          sb_put(&sb, buf);
        }
      }
      snprintf(buf, sizeof buf,
               "] — %llu does not divide by %llu",
               (unsigned long long)t->size,
               (unsigned long long)known);
      sb_put(&sb, buf);
      die(sb.buf);
    }
    for (uint32_t i = 0; i < ndim; i++)
      if (dims[i] == TENSOR_INFER) dims[i] = t->size / known;
  }
  uint64_t want = __dims_size(dims, ndim);
  if (want != t->size) {
    SB sb = {0};
    char buf[128];
    sb_put(&sb, "TENSOR SHAPE MISMATCH: cannot reshape ");
    sb_put(&sb, __tensor_shape_str(a));
    snprintf(buf, sizeof buf, " (%llu elements) to ",
             (unsigned long long)t->size);
    sb_put(&sb, buf);
    sb_put(&sb, __dims_str(dims, ndim));
    snprintf(buf, sizeof buf,
             " (%llu elements) — reshape keeps every element",
             (unsigned long long)want);
    sb_put(&sb, buf);
    die(sb.buf);
  }
  uint64_t size = __tensor_charge(dims, ndim);
  double *out = __tensor_data_alloc(size);
  memcpy(out, t->data, (size_t)size * sizeof(double));
  SB detail = {0};
  sb_put(&detail, "tensor reshape ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __dims_str(dims, ndim));
  __tensor_receipt1(detail.buf, dims, ndim, out, size);
  Val r = __mk_tensor(dims, ndim, out, size);
  __gop1(r, "reshape", a);
  __decref(a);
  __decref(b);
  return r;
}
static Val __b_tsum(Val a) {
  Tensor *t = __need_tensor(a, "tsum");
  double total = 0;
  for (uint64_t i = 0; i < t->size; i++)
    total = __canon(total + t->data[i]);
  SB detail = {0};
  sb_put(&detail, "tensor sum ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __fmt_num(total));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, t->data,
                    t->size);
  __decref(a);
  return mk_num(total);
}
static Val __b_tmean(Val a) {
  Tensor *t = __need_tensor(a, "tmean");
  if (t->size == 0) {
    SB sb = {0};
    sb_put(&sb, "tmean of an empty tensor ");
    sb_put(&sb, __tensor_shape_str(a));
    sb_put(&sb, " — there is nothing to average");
    die(sb.buf);
  }
  double total = 0;
  for (uint64_t i = 0; i < t->size; i++)
    total = __canon(total + t->data[i]);
  double mean = __canon(total / (double)t->size);
  SB detail = {0};
  sb_put(&detail, "tensor mean ");
  sb_put(&detail, __tensor_shape_str(a));
  sb_put(&detail, " -> ");
  sb_put(&detail, __fmt_num(mean));
  __tensor_receipt1(detail.buf, t->dims, t->ndim, t->data,
                    t->size);
  __decref(a);
  return mk_num(mean);
}
static Val __b_tshape(Val a) {
  Tensor *t = __need_tensor(a, "tshape");
  Val r = mk_list();
  for (uint32_t i = 0; i < t->ndim; i++)
    __push_o(r, mk_num((double)t->dims[i]));
  __decref(a);
  return r;
}
static Val __b_tsize(Val a) {
  Tensor *t = __need_tensor(a, "tsize");
  uint64_t size = t->size;
  __decref(a);
  return mk_num((double)size);
}
static uint64_t __tensor_offset(Tensor *t, Val idx,
                                const char *who) {
  if (__tag(idx) != T_LIST) {
    SB sb = {0};
    sb_put(&sb, who);
    sb_put(&sb, " needs an index list like [1, 2], got ");
    sb_put(&sb, __fmt(idx));
    die(sb.buf);
  }
  List *l = __as_list(idx);
  if (l->len != t->ndim) {
    SB sb = {0};
    char buf[96];
    snprintf(buf, sizeof buf, "%s needs %u index(es) for shape ",
             who, t->ndim);
    sb_put(&sb, buf);
    sb_put(&sb, __dims_str(t->dims, t->ndim));
    snprintf(buf, sizeof buf, ", got %u", l->len);
    sb_put(&sb, buf);
    die(sb.buf);
  }
  uint64_t offset = 0, stride = 1;
  for (int ax = (int)t->ndim - 1; ax >= 0; ax--) {
    Val iv = l->items[ax];
    if (__tag(iv) != T_NUM || __num(iv) != floor(__num(iv))) {
      SB sb = {0};
      sb_put(&sb, who);
      sb_put(&sb, " indexes must be whole numbers, got ");
      sb_put(&sb, __fmt(iv));
      die(sb.buf);
    }
    int64_t i = (int64_t)__num(iv);
    if (i < 0) i += (int64_t)t->dims[ax];
    if (i < 0 || (uint64_t)i >= t->dims[ax]) {
      SB sb = {0};
      sb_put(&sb, who);
      sb_put(&sb, " index ");
      sb_put(&sb, __fmt(idx));
      sb_put(&sb, " is outside shape ");
      sb_put(&sb, __dims_str(t->dims, t->ndim));
      die(sb.buf);
    }
    offset += (uint64_t)i * stride;
    stride *= t->dims[ax];
  }
  return offset;
}
static Val __b_tat(Val a, Val idx) {
  Tensor *t = __need_tensor(a, "tat");
  double v = t->data[__tensor_offset(t, idx, "tat")];
  __decref(a);
  __decref(idx);
  return mk_num(v);
}
static Val __b_tset(Val a, Val idx, Val value) {
  Tensor *t = __need_tensor(a, "tset");
  if (__tag(value) != T_NUM) {
    SB sb = {0};
    sb_put(&sb, "tset value must be a number, got ");
    sb_put(&sb, __fmt(value));
    die(sb.buf);
  }
  __gop_clear(t);  /* a hand write retires the graph */
  t->data[__tensor_offset(t, idx, "tset")] =
      __canon(__num(value));
  __decref(idx);
  __decref(value);
  return a;  /* the caller's count on the tensor stands */
}
static Val __tlist_build(Tensor *t, uint32_t ax, uint64_t offset) {
  Val r = mk_list();
  if (ax == t->ndim - 1) {
    for (uint64_t i = 0; i < t->dims[ax]; i++)
      __push_o(r, mk_num(t->data[offset + i]));
    return r;
  }
  uint64_t step = 1;
  for (uint32_t k = ax + 1; k < t->ndim; k++) step *= t->dims[k];
  for (uint64_t i = 0; i < t->dims[ax]; i++)
    __push_o(r, __tlist_build(t, ax + 1, offset + i * step));
  return r;
}
static Val __b_tlist(Val a) {
  Tensor *t = __need_tensor(a, "tlist");
  Val r = __tlist_build(t, 0, 0);
  __decref(a);
  return r;
}
static Val __type_of_go(Val v, int consume) {
  const char *name;
  switch (__tag(v)) {
    case T_NUM: name = "number"; break;
    case T_BOOL: name = "bool"; break;
    case T_STR: name = "text"; break;
    case T_LIST: name = "list"; break;
    case T_LAZYSEQ: name = "list"; break;
    case T_REC: name = __is_chan(v) ? "channel" : "record"; break;
    case T_TENSOR: name = "tensor"; break;
    case T_FUNC: name = "function"; break;
    default: name = "nothing"; break;
  }
  Val r = mk_str(name);
  if (consume) __decref(v);
  return r;
}
static Val __b_chr(Val v) {
  /* chr (adoption G10), carried by REPAIR-001: std/json's
     strict \u decoding calls it, and a backend that refuses
     it refuses every program importing std/json. The
     interpreter's semantics and fault words, exactly. */
  if (__tag(v) != T_NUM)
    die("chr needs a whole character code, 0 to 1114111");
  double d = __asnum(v);
  if (d < 0 || d > 1114111.0 || d != (double)(int64_t)d)
    die("chr needs a whole character code, 0 to 1114111");
  uint32_t cp = (uint32_t)d;
  char buf[4]; int n;
  if (cp < 0x80) { buf[0] = (char)cp; n = 1; }
  else if (cp < 0x800) {
    buf[0] = (char)(0xC0 | (cp >> 6));
    buf[1] = (char)(0x80 | (cp & 0x3F)); n = 2;
  } else if (cp < 0x10000) {
    buf[0] = (char)(0xE0 | (cp >> 12));
    buf[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
    buf[2] = (char)(0x80 | (cp & 0x3F)); n = 3;
  } else {
    buf[0] = (char)(0xF0 | (cp >> 18));
    buf[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    buf[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
    buf[3] = (char)(0x80 | (cp & 0x3F)); n = 4;
  }
  __decref(v);
  return __str_dupn(buf, (size_t)n);
}
static Val __b_ord(Val v) {
  /* ord, chr's pair (G10): exactly one code point, counted
     the P0-B way — a supplementary-plane character is one
     character, as the interpreter counts it */
  if (__tag(v) != T_STR)
    die("ord needs exactly one character of text");
  size_t n = __slen(v);
  if (n == 0) die("ord needs exactly one character of text");
  int used;
  uint32_t cp = __u8_decode((const unsigned char *)__str(v), n,
                            &used);
  if ((size_t)used != n)
    die("ord needs exactly one character of text");
  __decref(v);
  return mk_num((double)cp);
}
static Val __b_type_of(Val v) { return __type_of_go(v, 1); }
static Val __b_type_of_b(Val v) { return __type_of_go(v, 0); }

'''

# builtins supported natively: name -> (C helper, arity)
BUILTINS_C = {
    "len": ("__len", 1), "push": ("__list_push", 2), "keys": ("__keys", 1),
    "range": ("__range", 1), "upper": ("__upper", 1), "lower": ("__lower", 1),
    "split": ("__split", 2), "join": ("__join", 2),
    "contains": ("__contains", 2), "type_of": ("__b_type_of", 1),
    "chr": ("__b_chr", 1), "ord": ("__b_ord", 1),
    # the deterministic powers (GAP G7): each helper judges its
    # grants, charges its budget and seals the interpreter's own
    # receipt — see the powers block in the runtime. issue and
    # transfer take a variable argument count and are
    # special-cased in the call codegen below, like tensor().
    "pay": ("__b_pay", 2),
    "write_file": ("__b_write_file", 2),
    "read_file": ("__b_read_file", 1),
    "stat_file": ("__b_stat_file", 1),
    "my_key": ("__b_my_key", 0), "fingerprint": ("__b_fingerprint", 1),
    "sign": ("__b_sign", 1), "verify_claim": ("__b_verify_claim", 3),
    "claim": ("__b_claim", 1), "read_claims": ("__b_read_claims", 0),
    "scatter": ("__b_scatter", 1), "assemble": ("__b_assemble", 2),
    "list_service": ("__b_list_service", 4),
    "unlist": ("__b_unlist", 0), "discover": ("__b_discover", 1),
    "directory": ("__b_directory", 0),
    "deal_status": ("__b_deal_status", 1),
    "read_deals": ("__b_read_deals", 0),
    "halt": ("__b_halt", 1),
    "balance": ("__b_balance", 0), "balance_of": ("__b_balance_of", 1),
    # the tensor (v1.13): packed doubles, whole-tensor verbs;
    # tensor() itself takes 1 or 2 arguments and is special-cased
    # in the call codegen below
    "zeros": ("__b_zeros", 1), "ones": ("__b_ones", 1),
    "eye": ("__b_eye", 1), "tensor_range": ("__b_tensor_range", 1),
    "dot": ("__b_dot", 2), "matmul": ("__b_matmul", 2),
    "matmul_fast": ("__b_matmul_fast", 2),
    "conv1d": ("__b_conv1d", 2), "conv2d": ("__b_conv2d", 2),
    "fft": ("__b_fft", 1), "ifft": ("__b_ifft", 1),
    # stone #25: the parity surface (tsave/tload stay refused
    # by name here — file powers are interpreter/JS only)
    "rfft": ("__b_rfft", 1),
    "tslice": ("__b_tslice", 4), "tstack": ("__b_tstack", 3),
    "trand": ("__b_trand", 2),
    "tsolve": ("__b_tsolve", 2), "tdet": ("__b_tdet", 1),
    "tinv": ("__b_tinv", 1),
    # stone #27: the ML layer (softmax takes 1 or 2 arguments
    # and is special-cased in the call codegen, like tensor)
    "relu": ("__b_relu", 1), "sigmoid": ("__b_sigmoid", 1),
    "tanh": ("__b_tanh", 1), "matvec": ("__b_matvec", 2),
    # stone #28: the autograd stone's forward verbs
    "tlog": ("__b_tlog", 1),
    "cross_entropy": ("__b_cross_entropy", 2),
    "tmse": ("__b_tmse", 2),
    # stone #36: the training verbs, carried — the graph
    # rides on the native tensors now (see __b_gradients)
    "gradients": ("__b_gradients", 2),
    "sgd_step": ("__b_sgd_step", 3),
    "adam_state": ("__b_adam_state", 1),
    "adam_step": ("__b_adam_step", 4),
    "transpose": ("__b_transpose", 1), "reshape": ("__b_reshape", 2),
    "tsum": ("__b_tsum", 1), "tmean": ("__b_tmean", 1),
    "tshape": ("__b_tshape", 1), "tsize": ("__b_tsize", 1),
    "tat": ("__b_tat", 2), "tset": ("__b_tset", 3),
    "tlist": ("__b_tlist", 1),
}

# borrowed-operand forms of the same builtins: identical bodies
# with the argument counts left standing (see __*_go in the
# runtime). Used only when every argument is borrowable.
BUILTINS_C_B = {
    "len": "__len_b", "keys": "__keys_b",
    "type_of": "__b_type_of_b",
    "upper": "__upper_b", "lower": "__lower_b",
    "split": "__split_b", "join": "__join_b",
    "contains": "__contains_b",
}

REFUSED_STMTS = {"import"}

# POLISH WS1 (2026-12-23): the std/text + std/regex native ports.
# (module spec, Eri fn name) -> (C symbol, per-parameter guards).
# A guard names the argument shapes the C port is a byte-for-byte
# route for: "s" a string, "n" any number, "i0"/"i" an integral
# number in the exact-integer double range (>= 0 for "i0").
# Anything outside the guard falls through to the compiled Eri
# body, which stays in the binary as the fallback.
STD_NATIVE_PORTS = {
    ("std/text", "text__is_space"): ("__std_text_is_space", ("s",)),
    ("std/text", "text__slice"): ("__std_text_slice", ("s", "i0", "i")),
    ("std/text", "text__trim"): ("__std_text_trim", ("s",)),
    ("std/text", "text__trim_left"): ("__std_text_trim_left", ("s",)),
    ("std/text", "text__trim_right"): ("__std_text_trim_right", ("s",)),
    ("std/text", "text__shout"): ("__std_text_shout", ("s",)),
    ("std/text", "text__whisper"): ("__std_text_whisper", ("s",)),
    ("std/text", "text__starts_with"): ("__std_text_starts_with",
                                        ("s", "s")),
    ("std/text", "text__ends_with"): ("__std_text_ends_with",
                                      ("s", "s")),
    ("std/text", "text__replace"): ("__std_text_replace",
                                    ("s", "s", "s")),
    ("std/text", "text__repeat"): ("__std_text_repeat", ("s", "n")),
    ("std/text", "text__pad_left"): ("__std_text_pad_left",
                                     ("s", "n", "s")),
    ("std/text", "text__pad_right"): ("__std_text_pad_right",
                                      ("s", "n", "s")),
    ("std/text", "text__index_of"): ("__std_text_index_of", ("s", "s")),
    ("std/text", "text__contains"): ("__std_text_contains", ("s", "s")),
    ("std/text", "text__count"): ("__std_text_count", ("s", "s")),
    ("std/text", "text__lines"): ("__std_text_lines", ("s",)),
    ("std/text", "text__words"): ("__std_text_words", ("s",)),
    ("std/text", "text___is_slug_char"): ("__std_text_is_slug_char",
                                          ("s",)),
    ("std/text", "text__slug"): ("__std_text_slug", ("s",)),
    ("std/text", "text__title"): ("__std_text_title", ("s",)),
    ("std/regex", "regex__search"): ("__std_regex_search", ("s", "s")),
    ("std/regex", "regex__test"): ("__std_regex_test", ("s", "s")),
    ("std/regex", "regex__match"): ("__std_regex_match", ("s", "s")),
    ("std/regex", "regex__full_match"): ("__std_regex_full_match",
                                         ("s", "s")),
    ("std/regex", "regex__find_all"): ("__std_regex_find_all",
                                       ("s", "s")),
    ("std/regex", "regex__split"): ("__std_regex_split", ("s", "s")),
    ("std/regex", "regex__replace"): ("__std_regex_replace",
                                      ("s", "s", "s")),
    # CLOSE-THE-FOUR Step 2 (2026-12-25), re-transcribed by
    # the resumed Step 2 (2026-12-26) against the current
    # strict stdlib: the std/json ports — parse and
    # parse_lenient (a string in, the value out), try_parse (a
    # string in, the body's result record out) and emit (any
    # value in, guard "a": the port itself walks every tag the
    # Eri body walks, forcing lazy values exactly where the
    # body's type_of call forces them). The C is STD_JSON_C
    # below. See the admission gate immediately below — these
    # entries fire only against the std/json.ola they
    # transcribe.
    ("std/json", "json__parse"): ("__std_json_parse", ("s",)),
    ("std/json", "json__parse_lenient"):
        ("__std_json_parse_lenient", ("s",)),
    ("std/json", "json__try_parse"): ("__std_json_try_parse",
                                      ("s",)),
    ("std/json", "json__emit"): ("__std_json_emit", ("a",)),
}

# The std/json ports above transcribe ONE specific
# std/json.ola: the REPAIR-001 strict-ingestion source,
# sha256 7a445bbb… below. The gate's history is the lesson it
# encodes: the first transcription (CLOSE-THE-FOUR Step 2,
# 2026-12-25) was keyed only on the module's name, and when
# REPAIR-001 replaced the stdlib's semantics the same day
# (strict ingestion: full \u decoding, duplicate-key refusal,
# strict numbers — where the old source substituted '?' above
# code 126 and accepted what the new one refuses), the port
# would have silently served the OLD semantics. REPAIR-001
# parked it behind this source-identity gate before any
# native binary shipped it. The resumed CLOSE-THE-FOUR
# Step 2 (2026-12-26) re-transcribed the port against the
# current source and re-proved it (proofs/prove_native_json.py);
# the gate stays, so any future stdlib change parks the port
# again automatically and the compiled Eri body — the current
# semantics — is the only route until a new transcription is
# proven against it.
STD_JSON_PORT_SOURCE_SHA256 = \
    "7a445bbbbb9af6146ef7d3c21eadbe1b620438cda0b7807e7c8cee47235c1136"
_std_json_port_ok = None


def _std_json_port_admitted():
    global _std_json_port_ok
    if _std_json_port_ok is None:
        try:
            with open(os.path.join(_ERI3_STDLIB_DIR, "json.ola"),
                      "rb") as f:
                _std_json_port_ok = hashlib.sha256(
                    f.read()).hexdigest() \
                    == STD_JSON_PORT_SOURCE_SHA256
        except OSError:
            _std_json_port_ok = False
    return _std_json_port_ok

STD_NATIVE_C = r'''/* ================= std/text + std/regex: native engines =====
   POLISH WS1 (2026-12-23). The Eri bodies of these two stdlib
   modules are the specification; what follows is a byte-for-byte
   C port of std/text.ola and std/regex.ola, emitted only into
   programs that import those modules. The codegen reaches a
   port through a tag guard at the head of the compiled Eri
   body of the SAME function (provenance: the function's own
   module node names std/text or std/regex — see the override
   table in erin.py). Any input outside the guard falls through
   to the compiled Eri body, which remains in the binary as the
   fallback, so a port can only ever be a faster route to the
   identical value. Ports borrow their arguments and return
   owned values, exactly like the compiled bodies they precede.
   Admission is the parity law: byte-identical stdout and
   identical sealed chain heads, or the port does not ship. */

typedef struct { char *buf; size_t len, cap; } XBuf;
static void __xb_put(XBuf *b, const char *p, size_t n) {
  if (n == 0) return;
  if (b->len + n > b->cap) {
    size_t nc = (b->len + n) * 2 + 64;
    char *nb = (char *)__alloc(nc);
    if (b->buf) { memcpy(nb, b->buf, b->len); __free_block(b->buf, b->cap); }
    b->buf = nb; b->cap = nc;
  }
  memcpy(b->buf + b->len, p, n);
  b->len += n;
}
static void __xb_putc(XBuf *b, char c) { __xb_put(b, &c, 1); }
static Val __xb_val(XBuf *b) {
  Val r = __str_dupn(b->buf ? b->buf : "", b->len);
  if (b->buf) __free_block(b->buf, b->cap);
  b->buf = NULL; b->len = 0; b->cap = 0;
  return r;
}

/* --- std/text --- */
static int __std_sp(unsigned char c) {
  return c == ' ' || c == '\t' || c == '\n';
}
static Val __std_text_is_space(Val c) {
  return mk_bool(__slen(c) == 1 &&
                 __std_sp((unsigned char)__str(c)[0]));
}
static Val __std_text_slice(Val s, Val va, Val vb) {
  /* the indices are code points (REPAIR-001, P0-B — the body
     walks len()/index, which count code points); the byte
     range is derived from them. For ASCII text the offsets
     equal the indices, so the proven route is unchanged. */
  int64_t a = (int64_t)__asnum(va), b = (int64_t)__asnum(vb);
  int64_t n = (int64_t)__str_cpcount(s);
  XBuf out = {NULL, 0, 0};
  if (a < n && b > a) {
    int64_t lo = a < 0 ? 0 : a;
    int64_t hi = b < n ? b : n;
    if (hi > lo) {
      size_t o1 = __str_cp_offset(s, (size_t)lo);
      size_t o2 = __str_cp_offset(s, (size_t)hi);
      __xb_put(&out, __str(s) + o1, o2 - o1);
    }
  }
  return __xb_val(&out);
}
static Val __std_text_trim(Val s) {
  const char *p = __str(s); size_t n = __slen(s);
  size_t a = 0, b = n;
  while (a < b && __std_sp((unsigned char)p[a])) a++;
  while (b > a && __std_sp((unsigned char)p[b - 1])) b--;
  return __str_dupn(p + a, b - a);
}
static Val __std_text_trim_left(Val s) {
  const char *p = __str(s); size_t n = __slen(s);
  size_t a = 0;
  while (a < n && __std_sp((unsigned char)p[a])) a++;
  return __str_dupn(p + a, n - a);
}
static Val __std_text_trim_right(Val s) {
  const char *p = __str(s); size_t n = __slen(s);
  size_t b = n;
  while (b > 0 && __std_sp((unsigned char)p[b - 1])) b--;
  return __str_dupn(p, b);
}
static Val __std_text_shout(Val s) {
  Val u = __upper_b(s);
  XBuf out = {NULL, 0, 0};
  __xb_put(&out, __str(u), __slen(u));
  __xb_putc(&out, '!');
  __decref(u);
  return __xb_val(&out);
}
static Val __std_text_whisper(Val s) { return __lower_b(s); }
static Val __std_text_starts_with(Val s, Val p) {
  size_t n = __slen(s), m = __slen(p);
  if (m > n) return mk_bool(0);
  return mk_bool(memcmp(__str(s), __str(p), m) == 0);
}
static Val __std_text_ends_with(Val s, Val p) {
  size_t n = __slen(s), m = __slen(p);
  if (m > n) return mk_bool(0);
  return mk_bool(memcmp(__str(s) + (n - m), __str(p), m) == 0);
}
static Val __std_text_replace(Val s, Val old, Val repl) {
  if (__slen(old) == 0) return __own(s);
  Val parts = __split_b(s, old);
  Val r = __join_b(parts, repl);
  __decref(parts);
  return r;
}
static Val __std_text_repeat(Val s, Val vn) {
  double dn = __asnum(vn);
  const char *p = __str(s); size_t n = __slen(s);
  XBuf out = {NULL, 0, 0};
  for (double i = 0; i < dn; i += 1) __xb_put(&out, p, n);
  return __xb_val(&out);
}
static Val __std_text_pad_left(Val s, Val vw, Val ch) {
  /* widths count code points (the body's len — REPAIR-001,
     P0-B), so the running length does too; the pad string's
     bytes are copied whole each step, as the body
     concatenates the string itself */
  double w = __asnum(vw);
  const char *cp = __str(ch); size_t cn = __slen(ch);
  const char *sp = __str(s); size_t sn = __slen(s);
  XBuf out = {NULL, 0, 0};
  size_t cur = __str_cpcount(s), step = __str_cpcount(ch);
  while ((double)cur < w) { __xb_put(&out, cp, cn); cur += step; }
  __xb_put(&out, sp, sn);
  return __xb_val(&out);
}
static Val __std_text_pad_right(Val s, Val vw, Val ch) {
  double w = __asnum(vw);
  const char *cp = __str(ch); size_t cn = __slen(ch);
  const char *sp = __str(s); size_t sn = __slen(s);
  XBuf out = {NULL, 0, 0};
  __xb_put(&out, sp, sn);
  size_t cur = __str_cpcount(s), step = __str_cpcount(ch);
  while ((double)cur < w) { __xb_put(&out, cp, cn); cur += step; }
  return __xb_val(&out);
}
static int64_t __std_index_of_cp(Val s, Val sub) {
  /* the first occurrence of sub in s as a CODE-POINT index,
     or -1 (REPAIR-001, P0-B): the body steps code point by
     code point and compares slices, so the walk steps code
     points too — a byte match straddling a code-point
     boundary is not a match, and positions count code
     points, never bytes */
  const char *p = __str(s); size_t n = __slen(s);
  const char *q = __str(sub); size_t m = __slen(sub);
  if (m == 0) return 0;
  if (m > n) return -1;
  size_t i = 0; int64_t cpi = 0;
  while (i + m <= n) {
    if (memcmp(p + i, q, m) == 0) return cpi;
    int used;
    __u8_decode((const unsigned char *)p + i, n - i, &used);
    i += (size_t)used; cpi++;
  }
  return -1;
}
static Val __std_text_index_of(Val s, Val sub) {
  return mk_num((double)__std_index_of_cp(s, sub));
}
static Val __std_text_contains(Val s, Val sub) {
  return mk_bool(__std_index_of_cp(s, sub) >= 0);
}
static Val __std_text_count(Val s, Val sub) {
  /* the body's walk: code-point steps, and a match consumes
     the needle's code points (non-overlapping) */
  const char *p = __str(s); size_t n = __slen(s);
  const char *q = __str(sub); size_t m = __slen(sub);
  if (m == 0) return mk_num(0);
  size_t mcp = __str_cpcount(sub);
  size_t cnt = 0, i = 0;
  while (i + m <= n) {
    if (memcmp(p + i, q, m) == 0) {
      cnt++;
      for (size_t k = 0; k < mcp && i < n; k++) {
        int used;
        __u8_decode((const unsigned char *)p + i, n - i, &used);
        i += (size_t)used;
      }
    } else {
      int used;
      __u8_decode((const unsigned char *)p + i, n - i, &used);
      i += (size_t)used;
    }
  }
  return mk_num((double)cnt);
}
static Val __std_text_lines(Val s) {
  Val nl = mk_str("\n");
  Val r = __split_b(s, nl);
  __decref(nl);
  return r;
}
static Val __std_text_words(Val s) {
  const char *p = __str(s); size_t n = __slen(s);
  Val out = mk_list();
  XBuf cur = {NULL, 0, 0};
  for (size_t i = 0; i < n; i++) {
    unsigned char c = (unsigned char)p[i];
    if (__std_sp(c)) {
      if (cur.len > 0) __push_o(out, __xb_val(&cur));
    } else __xb_putc(&cur, (char)c);
  }
  if (cur.len > 0) __push_o(out, __xb_val(&cur));
  else if (cur.buf) __free_block(cur.buf, cur.cap);
  return out;
}
static int __std_slug_byte(unsigned char c) {
  return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
}
static Val __std_text_is_slug_char(Val c) {
  return mk_bool(__slen(c) == 1 &&
                 __std_slug_byte((unsigned char)__str(c)[0]));
}
static Val __std_text_slug(Val s) {
  Val low = __lower_b(s);
  const char *p = __str(low); size_t n = __slen(low);
  XBuf out = {NULL, 0, 0};
  int pending = 0;
  for (size_t i = 0; i < n; i++) {
    unsigned char c = (unsigned char)p[i];
    if (__std_slug_byte(c)) {
      if (pending && out.len > 0) __xb_putc(&out, '-');
      pending = 0;
      __xb_putc(&out, (char)c);
    } else pending = 1;
  }
  __decref(low);
  return __xb_val(&out);
}
static Val __std_text_title(Val s) {
  Val sp = mk_str(" ");
  Val parts = __split_b(s, sp);
  __decref(sp);
  Val out = mk_list();
  size_t np = __list_len(parts);
  Val *items = __list_items(parts);
  for (size_t k = 0; k < np; k++) {
    Val w = items[k];
    size_t wn = __slen(w);
    if (wn == 0) { __push_o(out, __own(w)); continue; }
    Val first = __str_dupn(__str(w), 1);
    Val up = __upper_b(first); __decref(first);
    Val rest = __str_dupn(__str(w) + 1, wn - 1);
    Val lo = __lower_b(rest); __decref(rest);
    XBuf b = {NULL, 0, 0};
    __xb_put(&b, __str(up), __slen(up));
    __xb_put(&b, __str(lo), __slen(lo));
    __push_o(out, __xb_val(&b));
    __decref(up); __decref(lo);
  }
  Val sp2 = mk_str(" ");
  Val r = __join_b(out, sp2);
  __decref(sp2); __decref(out); __decref(parts);
  return r;
}

/* --- std/regex: a byte-for-byte C port of std/regex.ola ---
   The parser is the Eri parser transcribed (same descent, same
   quantifier fallback, same five failure messages — a malformed
   pattern dies with the interpreter's own VOW BROKEN text, the
   one _fail composes); the matcher is _match_seq/_match_atom
   transcribed (outcome enumeration, greediest count first, so
   rs[0] is the answer, exactly as in Eri). Captures are slices
   of the subject, materialized only when a record is built. */
typedef struct { int lo, hi; } RxRange;
typedef struct RxAtom RxAtom;
typedef struct { RxAtom *atom; int lo, hi; } RxTerm;
typedef struct { RxTerm *v; int n, cap; } RxTerms;
typedef struct { RxTerms *v; int n, cap; } RxAlts;
struct RxAtom {
  int t;                 /* 0 lit, 1 any, 2 class, 3 grp, 4 bol, 5 eol */
  int c;                 /* lit byte */
  int neg;               /* class */
  RxRange *items; int nitems, capitems;
  int idx;               /* grp */
  RxAlts alts;           /* grp */
};
typedef struct { RxAlts alts; int n; } RxPat;
typedef struct { const unsigned char *p; int len; int i; int n; } RxSt;

static void __rx_fail(const char *msg) {
  char buf[1024];
  snprintf(buf, sizeof buf,
           "VOW BROKEN in regex___fail(): requires failed "
           "\xe2\x80\x94 (false) with msg=%s", msg);
  die(buf);
}
static RxAtom *__rx_atom_new(int t) {
  RxAtom *a = (RxAtom *)calloc(1, sizeof(RxAtom));
  a->t = t;
  return a;
}
static void __rx_free_atom(RxAtom *a);
static void __rx_free_terms(RxTerms *l) {
  int i;
  for (i = 0; i < l->n; i++) __rx_free_atom(l->v[i].atom);
  free(l->v);
}
static void __rx_free_atom(RxAtom *a) {
  int i;
  if (!a) return;
  free(a->items);
  for (i = 0; i < a->alts.n; i++) __rx_free_terms(&a->alts.v[i]);
  free(a->alts.v);
  free(a);
}
static void __rx_free_pat(RxPat *p) {
  int i;
  for (i = 0; i < p->alts.n; i++) __rx_free_terms(&p->alts.v[i]);
  free(p->alts.v);
  free(p);
}
static void __rx_push_range(RxAtom *a, int lo, int hi) {
  if (a->nitems == a->capitems) {
    a->capitems = a->capitems ? a->capitems * 2 : 8;
    a->items = (RxRange *)realloc(a->items,
                                  sizeof(RxRange) * (size_t)a->capitems);
  }
  a->items[a->nitems].lo = lo;
  a->items[a->nitems].hi = hi;
  a->nitems++;
}
static void __rx_class_items(RxAtom *a, int kind) {
  if (kind == 'd') { __rx_push_range(a, '0', '9'); }
  else if (kind == 'w') {
    __rx_push_range(a, 'a', 'z'); __rx_push_range(a, 'A', 'Z');
    __rx_push_range(a, '0', '9'); __rx_push_range(a, '_', '_');
  } else { /* 's' */
    __rx_push_range(a, ' ', ' '); __rx_push_range(a, '\t', '\t');
    __rx_push_range(a, '\n', '\n');
  }
}
static int __rx_peek(RxSt *st) {
  return st->i < st->len ? st->p[st->i] : -1;
}
static int __rx_digit(int c) { return c >= '0' && c <= '9'; }
static RxAtom *__rx_escape_atom(RxSt *st) {
  int c = __rx_peek(st);
  RxAtom *a;
  if (c < 0) __rx_fail("pattern ends with a bare backslash");
  st->i++;
  if (c == 'd' || c == 'w' || c == 's' ||
      c == 'D' || c == 'W' || c == 'S') {
    a = __rx_atom_new(2);
    a->neg = (c == 'D' || c == 'W' || c == 'S');
    __rx_class_items(a, (c >= 'A' && c <= 'Z') ? c + 32 : c);
    return a;
  }
  a = __rx_atom_new(0);
  if (c == 'n') a->c = '\n';
  else if (c == 't') a->c = '\t';
  else a->c = c;
  return a;
}
static int __rx_class_char(RxSt *st) {
  int c, e;
  if (st->i >= st->len) return -1;
  c = st->p[st->i]; st->i++;
  if (c == '\\') {
    if (st->i >= st->len)
      __rx_fail("pattern ends with a bare backslash in a class");
    e = st->p[st->i]; st->i++;
    if (e == 'n') return '\n';
    if (e == 't') return '\t';
    return e;
  }
  return c;
}
static RxAtom *__rx_parse_class(RxSt *st) {
  RxAtom *a = __rx_atom_new(2);
  int first = 1;
  if (__rx_peek(st) == '^') { a->neg = 1; st->i++; }
  for (;;) {
    int c, k, lo, hi;
    if (st->i >= st->len)
      __rx_fail("unterminated character class in pattern");
    c = st->p[st->i];
    if (c == ']' && !first) { st->i++; return a; }
    first = 0;
    if (c == '\\' && st->i + 1 < st->len) {
      k = st->p[st->i + 1];
      if (k == 'd' || k == 'w' || k == 's') {
        __rx_class_items(a, k);
        st->i += 2;
        continue;
      }
    }
    lo = __rx_class_char(st);
    if (__rx_peek(st) == '-' && st->i + 1 < st->len &&
        st->p[st->i + 1] != ']') {
      st->i++;
      hi = __rx_class_char(st);
      __rx_push_range(a, lo, hi);
    } else __rx_push_range(a, lo, lo);
  }
}
static int __rx_parse_number(RxSt *st) {
  double v = 0;
  while (st->i < st->len && __rx_digit(st->p[st->i])) {
    v = v * 10 + (st->p[st->i] - '0');
    st->i++;
  }
  if (v > 2000000000.0) v = 2000000000.0;
  return (int)v;
}
static void __rx_push_term(RxTerms *l, RxTerm t) {
  if (l->n == l->cap) {
    l->cap = l->cap ? l->cap * 2 : 8;
    l->v = (RxTerm *)realloc(l->v, sizeof(RxTerm) * (size_t)l->cap);
  }
  l->v[l->n++] = t;
}
static void __rx_push_alt(RxAlts *l, RxTerms t) {
  if (l->n == l->cap) {
    l->cap = l->cap ? l->cap * 2 : 4;
    l->v = (RxTerms *)realloc(l->v, sizeof(RxTerms) * (size_t)l->cap);
  }
  l->v[l->n++] = t;
}
static void __rx_quantifier(RxSt *st, RxAtom *atom, RxTerm *term) {
  int c = __rx_peek(st);
  term->atom = atom;
  if (c == '*') { st->i++; term->lo = 0; term->hi = -1; return; }
  if (c == '+') { st->i++; term->lo = 1; term->hi = -1; return; }
  if (c == '?') { st->i++; term->lo = 0; term->hi = 1; return; }
  if (c == '{') {
    int save = st->i;
    st->i++;
    if (st->i < st->len && __rx_digit(st->p[st->i])) {
      int lo = __rx_parse_number(st);
      if (__rx_peek(st) == '}') {
        st->i++; term->lo = lo; term->hi = lo; return;
      }
      if (__rx_peek(st) == ',') {
        st->i++;
        if (__rx_peek(st) == '}') {
          st->i++; term->lo = lo; term->hi = -1; return;
        }
        {
          int hi = __rx_parse_number(st);
          if (__rx_peek(st) == '}') {
            st->i++; term->lo = lo; term->hi = hi; return;
          }
        }
      }
    }
    st->i = save;
  }
  term->lo = 1; term->hi = 1;
}
static RxAtom *__rx_parse_atom(RxSt *st);
static void __rx_parse_alt(RxSt *st, RxAlts *out);
static void __rx_parse_seq(RxSt *st, RxTerms *out) {
  for (;;) {
    int c;
    RxAtom *a;
    RxTerm t;
    if (st->i >= st->len) return;
    c = st->p[st->i];
    if (c == '|' || c == ')') return;
    a = __rx_parse_atom(st);
    __rx_quantifier(st, a, &t);
    __rx_push_term(out, t);
  }
}
static void __rx_parse_alt(RxSt *st, RxAlts *out) {
  RxTerms first = {NULL, 0, 0};
  __rx_parse_seq(st, &first);
  __rx_push_alt(out, first);
  while (__rx_peek(st) == '|') {
    RxTerms nx = {NULL, 0, 0};
    st->i++;
    __rx_parse_seq(st, &nx);
    __rx_push_alt(out, nx);
  }
}
static RxAtom *__rx_parse_atom(RxSt *st) {
  int c = st->p[st->i];
  RxAtom *a;
  if (c == '(') {
    st->i++; st->n++;
    a = __rx_atom_new(3);
    a->idx = st->n;
    __rx_parse_alt(st, &a->alts);
    if (__rx_peek(st) != ')')
      __rx_fail("unterminated group in pattern");
    st->i++;
    return a;
  }
  if (c == '[') { st->i++; return __rx_parse_class(st); }
  if (c == '.') { st->i++; return __rx_atom_new(1); }
  if (c == '^') { st->i++; return __rx_atom_new(4); }
  if (c == '$') { st->i++; return __rx_atom_new(5); }
  if (c == '\\') { st->i++; return __rx_escape_atom(st); }
  st->i++;
  a = __rx_atom_new(0);
  a->c = c;
  return a;
}
static RxPat *__rx_parse_str(Val patv) {
  RxSt st;
  RxPat *p;
  st.p = (const unsigned char *)__str(patv);
  st.len = (int)__slen(patv);
  st.i = 0; st.n = 0;
  p = (RxPat *)calloc(1, sizeof(RxPat));
  __rx_parse_alt(&st, &p->alts);
  if (st.i < st.len) __rx_fail("unmatched ')' in pattern");
  p->n = st.n;
  return p;
}

/* --- the matcher: outcome enumeration, greediest first --- */
typedef struct { int none; int a; int b; } RxCap;
typedef struct RxCaps RxCaps;
struct RxCaps { uint32_t rc; int n; RxCap v[1]; };
static RxCaps *__rx_caps_new(int n) {
  RxCaps *c = (RxCaps *)malloc(sizeof(RxCaps) +
                                sizeof(RxCap) * (size_t)n);
  int i;
  c->rc = 1; c->n = n;
  for (i = 0; i <= n; i++) {
    c->v[i].none = 1; c->v[i].a = 0; c->v[i].b = 0;
  }
  return c;
}
static RxCaps *__rx_caps_copy(RxCaps *c) {
  RxCaps *r = __rx_caps_new(c->n);
  memcpy(r->v, c->v, sizeof(RxCap) * (size_t)(c->n + 1));
  return r;
}
static void __rx_caps_decref(RxCaps *c) {
  if (c && --c->rc == 0) free(c);
}
typedef struct { int pos; RxCaps *caps; } RxState;
typedef struct { RxState *v; int n, cap; } RxStates;
static void __rx_states_push(RxStates *l, int pos, RxCaps *caps) {
  if (l->n == l->cap) {
    l->cap = l->cap ? l->cap * 2 : 8;
    l->v = (RxState *)realloc(l->v, sizeof(RxState) * (size_t)l->cap);
  }
  if (caps) caps->rc++;
  l->v[l->n].pos = pos;
  l->v[l->n].caps = caps;
  l->n++;
}
static void __rx_states_free(RxStates *l) {
  int i;
  for (i = 0; i < l->n; i++) __rx_caps_decref(l->v[i].caps);
  free(l->v);
  l->v = NULL; l->n = 0; l->cap = 0;
}
static void __rx_match_seq(RxTerms *terms, int t0,
                           const unsigned char *s, int slen,
                           int pos, RxCaps *caps, RxStates *out);
static int __rx_in_class(RxAtom *a, int c) {
  int inside = 0, i;
  for (i = 0; i < a->nitems; i++)
    if (c >= a->items[i].lo && c <= a->items[i].hi) inside = 1;
  return a->neg ? !inside : inside;
}
static void __rx_match_atom(RxAtom *at, const unsigned char *s,
                            int slen, int pos, RxCaps *caps,
                            RxStates *out) {
  switch (at->t) {
    case 0:
      if (pos < slen && s[pos] == at->c)
        __rx_states_push(out, pos + 1, caps);
      break;
    case 1:
      if (pos < slen && s[pos] != '\n')
        __rx_states_push(out, pos + 1, caps);
      break;
    case 2:
      if (pos < slen && __rx_in_class(at, s[pos]))
        __rx_states_push(out, pos + 1, caps);
      break;
    case 4:
      if (pos == 0) __rx_states_push(out, pos, caps);
      break;
    case 5:
      if (pos == slen) __rx_states_push(out, pos, caps);
      break;
    case 3: {
      int ai, i;
      for (ai = 0; ai < at->alts.n; ai++) {
        RxStates rs = {NULL, 0, 0};
        __rx_match_seq(&at->alts.v[ai], 0, s, slen, pos, caps, &rs);
        for (i = 0; i < rs.n; i++) {
          RxCaps *c2 = __rx_caps_copy(rs.v[i].caps);
          c2->v[at->idx].none = 0;
          c2->v[at->idx].a = pos;
          c2->v[at->idx].b = rs.v[i].pos;
          __rx_states_push(out, rs.v[i].pos, c2);
          __rx_caps_decref(c2);
        }
        __rx_states_free(&rs);
      }
      break;
    }
  }
}
static void __rx_match_seq(RxTerms *terms, int t0,
                           const unsigned char *s, int slen,
                           int pos, RxCaps *caps, RxStates *out) {
  RxTerm *term;
  RxStates *bc;
  int nbc = 0, capbc = 0, cap, reps = 0, count, i;
  if (terms->n - t0 == 0) {
    __rx_states_push(out, pos, caps);
    return;
  }
  term = &terms->v[t0];
  bc = (RxStates *)malloc(sizeof(RxStates));
  capbc = 1;
  bc[0].v = NULL; bc[0].n = 0; bc[0].cap = 0;
  __rx_states_push(&bc[0], pos, caps);
  nbc = 1;
  cap = term->hi == -1 ? (slen - pos + 2) : term->hi;
  while (reps < cap) {
    RxStates next = {NULL, 0, 0};
    RxStates *frontier = &bc[nbc - 1];
    for (i = 0; i < frontier->n; i++)
      __rx_match_atom(term->atom, s, slen, frontier->v[i].pos,
                      frontier->v[i].caps, &next);
    if (next.n == 0) { __rx_states_free(&next); break; }
    reps++;
    if (nbc == capbc) {
      capbc *= 2;
      bc = (RxStates *)realloc(bc, sizeof(RxStates) * (size_t)capbc);
    }
    bc[nbc++] = next;
  }
  for (count = nbc - 1; count >= term->lo; count--) {
    RxStates *lst = &bc[count];
    for (i = 0; i < lst->n; i++)
      __rx_match_seq(terms, t0 + 1, s, slen, lst->v[i].pos,
                     lst->v[i].caps, out);
  }
  for (i = 0; i < nbc; i++) __rx_states_free(&bc[i]);
  free(bc);
}
typedef struct { int matched; int start; int end; RxCaps *caps; } RxHit;
static int __rx_search_from(RxPat *pat, const unsigned char *s,
                            int slen, int from, RxHit *hit) {
  int start, ai;
  for (start = from; start <= slen; start++) {
    for (ai = 0; ai < pat->alts.n; ai++) {
      RxCaps *fresh = __rx_caps_new(pat->n);
      RxStates rs = {NULL, 0, 0};
      __rx_match_seq(&pat->alts.v[ai], 0, s, slen, start, fresh, &rs);
      __rx_caps_decref(fresh);
      if (rs.n > 0) {
        hit->matched = 1;
        hit->start = start;
        hit->end = rs.v[0].pos;
        hit->caps = rs.v[0].caps;
        hit->caps->rc++;
        hit->caps->v[0].none = 0;
        hit->caps->v[0].a = start;
        hit->caps->v[0].b = hit->end;
        __rx_states_free(&rs);
        return 1;
      }
      __rx_states_free(&rs);
    }
  }
  hit->matched = 0;
  hit->caps = NULL;
  return 0;
}
static Val __rx_record(RxHit *h, const unsigned char *s, int n) {
  Val r = mk_rec();
  Val groups = mk_list();
  int i;
  if (h->matched) {
    for (i = 1; i <= n; i++) {
      RxCap *cp = &h->caps->v[i];
      if (cp->none) __push_o(groups, VAL_NOTHING);
      else __push_o(groups, __str_dupn((const char *)s + cp->a,
                                       (size_t)(cp->b - cp->a)));
    }
  }
  __rec_set_cstr(r, "matched", mk_bool(h->matched));
  __rec_set_cstr(r, "start", mk_num(h->matched ? h->start : -1));
  __rec_set_cstr(r, "end", mk_num(h->matched ? h->end : -1));
  __rec_set_cstr(r, "text", h->matched
      ? __str_dupn((const char *)s + h->start,
                   (size_t)(h->end - h->start))
      : mk_str(""));
  __rec_set_cstr(r, "groups", groups);
  return r;
}
static Val __std_regex_search(Val s, Val pat) {
  RxPat *p = __rx_parse_str(pat);
  const unsigned char *sp = (const unsigned char *)__str(s);
  int sl = (int)__slen(s);
  RxHit h;
  Val r;
  __rx_search_from(p, sp, sl, 0, &h);
  r = __rx_record(&h, sp, p->n);
  if (h.caps) __rx_caps_decref(h.caps);
  __rx_free_pat(p);
  return r;
}
static Val __std_regex_test(Val s, Val pat) {
  RxPat *p = __rx_parse_str(pat);
  RxHit h;
  int m = __rx_search_from(p, (const unsigned char *)__str(s),
                           (int)__slen(s), 0, &h);
  if (h.caps) __rx_caps_decref(h.caps);
  __rx_free_pat(p);
  return mk_bool(m);
}
static Val __std_regex_match(Val s, Val pat) {
  RxPat *p = __rx_parse_str(pat);
  const unsigned char *sp = (const unsigned char *)__str(s);
  int sl = (int)__slen(s);
  RxHit h;
  Val r;
  int ai;
  h.matched = 0; h.caps = NULL; h.start = 0; h.end = 0;
  for (ai = 0; ai < p->alts.n && !h.matched; ai++) {
    RxCaps *fresh = __rx_caps_new(p->n);
    RxStates rs = {NULL, 0, 0};
    __rx_match_seq(&p->alts.v[ai], 0, sp, sl, 0, fresh, &rs);
    __rx_caps_decref(fresh);
    if (rs.n > 0) {
      h.matched = 1;
      h.start = 0;
      h.end = rs.v[0].pos;
      h.caps = rs.v[0].caps;
      h.caps->rc++;
      h.caps->v[0].none = 0;
      h.caps->v[0].a = 0;
      h.caps->v[0].b = h.end;
    }
    __rx_states_free(&rs);
  }
  r = __rx_record(&h, sp, p->n);
  if (h.caps) __rx_caps_decref(h.caps);
  __rx_free_pat(p);
  return r;
}
static Val __std_regex_full_match(Val s, Val pat) {
  RxPat *p = __rx_parse_str(pat);
  const unsigned char *sp = (const unsigned char *)__str(s);
  int sl = (int)__slen(s);
  int ok = 0, ai, i;
  for (ai = 0; ai < p->alts.n && !ok; ai++) {
    RxCaps *fresh = __rx_caps_new(p->n);
    RxStates rs = {NULL, 0, 0};
    __rx_match_seq(&p->alts.v[ai], 0, sp, sl, 0, fresh, &rs);
    __rx_caps_decref(fresh);
    for (i = 0; i < rs.n; i++) if (rs.v[i].pos == sl) ok = 1;
    __rx_states_free(&rs);
  }
  __rx_free_pat(p);
  return mk_bool(ok);
}
static Val __std_regex_find_all(Val s, Val pat) {
  RxPat *p = __rx_parse_str(pat);
  const unsigned char *sp = (const unsigned char *)__str(s);
  int sl = (int)__slen(s);
  Val out = mk_list();
  int from = 0;
  while (from <= sl) {
    RxHit h;
    if (!__rx_search_from(p, sp, sl, from, &h)) break;
    __push_o(out, __rx_record(&h, sp, p->n));
    if (h.caps) __rx_caps_decref(h.caps);
    from = h.end > h.start ? h.end : h.end + 1;
  }
  __rx_free_pat(p);
  return out;
}
static Val __std_regex_split(Val s, Val pat) {
  RxPat *p = __rx_parse_str(pat);
  const unsigned char *sp = (const unsigned char *)__str(s);
  int sl = (int)__slen(s);
  Val out = mk_list();
  int last = 0, from = 0;
  for (;;) {
    RxHit h;
    if (from > sl) {
      __push_o(out, __str_dupn((const char *)sp + last,
                               (size_t)(sl - last)));
      break;
    }
    if (!__rx_search_from(p, sp, sl, from, &h)) {
      __push_o(out, __str_dupn((const char *)sp + last,
                               (size_t)(sl - last)));
      break;
    }
    if (h.end == h.start) {
      from = h.end + 1;
    } else {
      __push_o(out, __str_dupn((const char *)sp + last,
                               (size_t)(h.start - last)));
      last = h.end;
      from = h.end;
    }
    if (h.caps) __rx_caps_decref(h.caps);
  }
  __rx_free_pat(p);
  return out;
}
static void __rx_expand(XBuf *out, const unsigned char *repl,
                        int rlen, RxHit *h, const unsigned char *sp) {
  int i = 0;
  while (i < rlen) {
    int c = repl[i];
    if (c == '$' && i + 1 < rlen) {
      int d = repl[i + 1];
      if (d == '$') { __xb_putc(out, '$'); i += 2; continue; }
      if (d >= '0' && d <= '9') {
        int g = d - '0';
        int ngroups = h->caps ? h->caps->n : 0;
        if (g >= 1 && g <= ngroups) {
          RxCap *cp = &h->caps->v[g];
          if (!cp->none)
            __xb_put(out, (const char *)sp + cp->a,
                     (size_t)(cp->b - cp->a));
          i += 2;
          continue;
        }
      }
      __xb_putc(out, (char)c);
      i += 1;
      continue;
    }
    __xb_putc(out, (char)c);
    i += 1;
  }
}
static Val __std_regex_replace(Val s, Val pat, Val repl) {
  RxPat *p = __rx_parse_str(pat);
  const unsigned char *sp = (const unsigned char *)__str(s);
  int sl = (int)__slen(s);
  const unsigned char *rp = (const unsigned char *)__str(repl);
  int rl = (int)__slen(repl);
  XBuf out = {NULL, 0, 0};
  int last = 0, from = 0;
  Val result;
  for (;;) {
    RxHit h;
    if (from > sl) {
      __xb_put(&out, (const char *)sp + last, (size_t)(sl - last));
      result = __xb_val(&out);
      break;
    }
    if (!__rx_search_from(p, sp, sl, from, &h)) {
      __xb_put(&out, (const char *)sp + last, (size_t)(sl - last));
      result = __xb_val(&out);
      break;
    }
    __xb_put(&out, (const char *)sp + last, (size_t)(h.start - last));
    __rx_expand(&out, rp, rl, &h, sp);
    last = h.end;
    if (h.end == h.start) {
      if (h.end < sl) {
        __xb_putc(&out, (char)sp[h.end]);
        last = h.end + 1;
      }
      from = h.end + 1;
    } else from = h.end;
    if (h.caps) __rx_caps_decref(h.caps);
  }
  __rx_free_pat(p);
  return result;
}
'''

STD_JSON_C = r'''/* ================= std/json: native engine =================
   CLOSE-THE-FOUR Step 2 (2026-12-25), RE-TRANSCRIBED by the
   resumed Step 2 (2026-12-26) against the CURRENT std/json.ola
   (sha256 7a445bbb… — REPAIR-001's strict-ingestion stdlib).
   The first transcription (of the pre-repair source, sha256
   e57b0a0f…) was parked by REPAIR-001 the day it was built,
   its differential proof never completed, and it stood
   UNADMITTED; this transcription replaces it. Admission is
   the parity law under the restated parity contract
   (REPAIR-001): byte-identical stdout and identical
   post-genesis testimony (kind + detail — a bound genesis
   names its backend, so whole-head identity across backends
   is no longer the claim), proven by
   proofs/prove_native_json.py, or the port does not ship.
   The fast path admits these ports only when the std/json.ola
   being compiled is byte-identical to the source transcribed
   here (see _std_json_port_admitted in erin.py); against any
   other stdlib the compiled Eri body — the specification —
   is the only route.

   The Eri body of std/json is the specification; what follows
   is a byte-for-byte C port of its parse surface — parse,
   parse_lenient and try_parse, all three over the body's one
   _parse_mode core — and of its emit. The codegen reaches a
   port through the STD_NATIVE_PORTS fast path at the head of
   the compiled Eri body of the SAME function (provenance by
   fn-tuple identity); the parse guards admit strings only,
   emit's admits any value (the port walks every tag the body
   walks). Any argument outside a guard falls through to the
   compiled Eri body, which remains in the binary as the
   fallback, so a port can only ever be a faster route to the
   identical value.

   The transcription walks the text by CODE POINT, as the
   body does (the interpreter's strings are code-point
   sequences, and REPAIR-001 conformed the native text
   operations): the cursor carries a byte offset and a
   code-point index in lockstep, decoding with the runtime's
   own __u8_decode, so try_parse's position counts code
   points exactly as the body's st.i does. \u escapes decode
   in full — a code point is UTF-8-encoded into the output,
   surrogate pairs combine, lone surrogates and bad escapes
   are the body's named errors; there is no '?' substitution.
   Numbers accumulate in doubles in the body's own order
   (digits into one double, divided by a power of ten built
   by repeated multiplication; exponents applied by repeated
   multiplication/division — never pow), so parsed values are
   bit-identical.

   The body carries an error STATE (st.err / st.epos) instead
   of faulting mid-parse: the first error wins and the parse
   unwinds with dummy values. The port mirrors the state
   exactly. parse and parse_lenient then die with
   json___fail's own composed VOW BROKEN text naming that
   first error — the body's unwind seals no receipts, so
   dying at the first error seals the same chain — and
   try_parse returns the body's own result record, {ok:
   false, error, position} or {ok: true, value}, with
   position the code-point index the body recorded.
   Recursion is the C stack's, as with the text/regex ports
   (SPEC SS12 D-native-stdports, named residue (i)): the
   interpreter and the compiled body fault STACK BROKEN at
   the language's 160-deep call limit on pathologically
   nested documents, the port does not — a depth difference,
   not a value difference, recorded there. */

typedef struct { char *buf; size_t len, cap; } JBuf;
static void __jb_put(JBuf *b, const char *p, size_t n) {
  if (n == 0) return;
  if (b->len + n > b->cap) {
    size_t nc = (b->len + n) * 2 + 64;
    char *nb = (char *)__alloc(nc);
    if (b->buf) { memcpy(nb, b->buf, b->len); __free_block(b->buf, b->cap); }
    b->buf = nb; b->cap = nc;
  }
  memcpy(b->buf + b->len, p, n);
  b->len += n;
}
static void __jb_putc(JBuf *b, char c) { __jb_put(b, &c, 1); }
static void __jb_puts(JBuf *b, const char *s) { __jb_put(b, s, strlen(s)); }
static void __jb_putcp(JBuf *b, uint32_t cp) {
  char tmp[4];
  int n = 0;
  if (cp < 0x80) { tmp[n++] = (char)cp; }
  else if (cp < 0x800) {
    tmp[n++] = (char)(0xC0 | (cp >> 6));
    tmp[n++] = (char)(0x80 | (cp & 0x3F));
  } else if (cp < 0x10000) {
    tmp[n++] = (char)(0xE0 | (cp >> 12));
    tmp[n++] = (char)(0x80 | ((cp >> 6) & 0x3F));
    tmp[n++] = (char)(0x80 | (cp & 0x3F));
  } else {
    tmp[n++] = (char)(0xF0 | (cp >> 18));
    tmp[n++] = (char)(0x80 | ((cp >> 12) & 0x3F));
    tmp[n++] = (char)(0x80 | ((cp >> 6) & 0x3F));
    tmp[n++] = (char)(0x80 | (cp & 0x3F));
  }
  __jb_put(b, tmp, (size_t)n);
}

static void __json_fail(const char *msg) {
  JBuf b = {0};
  __jb_puts(&b, "VOW BROKEN in json___fail(): requires failed "
                "\xe2\x80\x94 (false) with msg=");
  __jb_puts(&b, msg);
  __jb_putc(&b, '\0');
  die(b.buf);
}

/* ---- parse: the body's state record {s, i, err, epos,
   lenient} as a C cursor walking code points ---- */
typedef struct {
  const unsigned char *s;  /* the text's UTF-8 bytes */
  size_t len;              /* byte length */
  size_t ncps;             /* code-point length: the body's len(st.s) */
  size_t b;                /* byte cursor */
  size_t i;                /* code-point cursor: the body's st.i */
  const char *err;         /* the first error: the body's st.err */
  char *errdyn;            /* owned storage when err is composed */
  size_t epos;             /* the body's st.epos */
  int lenient;             /* the body's st.lenient */
} JSt;

static void __j_err(JSt *st, const char *msg) {
  if (!st->err) { st->err = msg; st->epos = st->i; }
}
static void __j_err_dup(JSt *st, Val key) {
  JBuf b = {0};
  if (st->err) return;
  __jb_puts(&b, "duplicate key '");
  __jb_put(&b, __str(key), __slen(key));
  __jb_puts(&b, "' in JSON object");
  __jb_putc(&b, '\0');
  st->errdyn = b.buf;
  st->err = b.buf;
  st->epos = st->i;
}
static uint32_t __j_cur(JSt *st) {
  int used;
  if (st->b >= st->len) return 0;
  return __u8_decode(st->s + st->b, st->len - st->b, &used);
}
static uint32_t __j_ahead(JSt *st, size_t k) {
  size_t b = st->b;
  int used;
  while (k > 0) {
    if (b >= st->len) return 0;
    __u8_decode(st->s + b, st->len - b, &used);
    b += (size_t)used;
    k--;
  }
  if (b >= st->len) return 0;
  return __u8_decode(st->s + b, st->len - b, &used);
}
static void __j_adv(JSt *st) {
  int used;
  if (st->b < st->len) {
    __u8_decode(st->s + st->b, st->len - st->b, &used);
    st->b += (size_t)used;
  }
  st->i++;
}
static long __j_peek(JSt *st) {
  if (st->i >= st->ncps) return -1;
  return (long)__j_cur(st);
}
static void __j_ws(JSt *st) {
  /* the body's fourth comparison is st.s[st.i] == _CTRL[13] —
     and _CTRL[13] in the settled stdlib file holds U+000A, not
     U+000D (the literal's CR byte was lost to a translating
     write long ago; the same byte stands in 2.8.2's shipped
     stdlib). The comparison is therefore a second LF check:
     carriage returns are NOT JSON whitespace to the body,
     and the port transcribes the body as it stands. */
  while (st->i < st->ncps) {
    uint32_t c = __j_cur(st);
    if (c == ' ' || c == '\t' || c == '\n') __j_adv(st);
    else break;
  }
}
static int __j_digit(uint32_t c) {
  return (c >= '0' && c <= '9') ? (int)(c - '0') : -1;
}
static int __j_hexval(uint32_t c) {
  if (c >= '0' && c <= '9') return (int)(c - '0');
  if (c >= 'a' && c <= 'f') return (int)(c - 'a') + 10;
  if (c >= 'A' && c <= 'F') return (int)(c - 'A') + 10;
  return -1;
}
static uint32_t __j_unicode(JSt *st) {
  long code = 0;
  int k, q;
  for (k = 1; k <= 4; k++) {
    int hv = -1;
    if (st->i + (size_t)k < st->ncps)
      hv = __j_hexval(__j_ahead(st, (size_t)k));
    if (hv < 0) {
      __j_err(st, "bad \\u escape in JSON string");
      return 0;
    }
    code = code * 16 + hv;
  }
  for (q = 0; q < 4; q++) __j_adv(st);  /* st.i += 4 */
  if (code >= 55296 && code <= 56319) {
    if (st->i + 2 < st->ncps && __j_ahead(st, 1) == '\\'
        && __j_ahead(st, 2) == 'u') {
      long lo = 0;
      int bad = 0, k2;
      for (k2 = 3; k2 <= 6; k2++) {
        int hv2 = -1;
        if (st->i + (size_t)k2 < st->ncps)
          hv2 = __j_hexval(__j_ahead(st, (size_t)k2));
        if (hv2 < 0) bad = 1;
        else lo = lo * 16 + hv2;
      }
      if (bad) {
        __j_err(st, "bad \\u escape in JSON string");
        return 0;
      }
      if (lo < 56320 || lo > 57343) {
        __j_err(st, "lone high surrogate in JSON \\u escape");
        return 0;
      }
      for (q = 0; q < 6; q++) __j_adv(st);  /* st.i += 6 */
      return (uint32_t)(65536 + (code - 55296) * 1024
                        + (lo - 56320));
    }
    __j_err(st, "lone high surrogate in JSON \\u escape");
    return 0;
  }
  if (code >= 56320 && code <= 57343) {
    __j_err(st, "lone low surrogate in JSON \\u escape");
    return 0;
  }
  return (uint32_t)code;
}
static Val __j_string(JSt *st) {
  JBuf out = {0};
  Val r;
  __j_adv(st);  /* the opening quote */
  while (st->i < st->ncps) {
    uint32_t ch = __j_cur(st);
    if (ch == '"') {
      __j_adv(st);
      r = __str_dupn(out.buf ? out.buf : "", out.len);
      if (out.buf) __free_block(out.buf, out.cap);
      return r;
    }
    if (ch < 32 && ch != 13) {
      /* _is_ctrl scans _CTRL, whose settled bytes hold no
         U+000D (see __j_ws): a raw carriage return inside a
         string is DATA to the body, not a control character */
      __j_err(st, "unescaped control character in JSON string");
      break;
    }
    if (ch == '\\') {
      uint32_t e;
      __j_adv(st);
      if (st->i >= st->ncps) {
        __j_err(st, "unterminated JSON string");
        break;
      }
      e = __j_cur(st);
      if (e == 'n') __jb_putc(&out, '\n');
      else if (e == 't') __jb_putc(&out, '\t');
      else if (e == 'r') __jb_putc(&out, 10);
      /* the body appends _CTRL[13] for \r — U+000A as the
         settled table stands (see __j_ws), so the JSON \r
         escape decodes to a line feed in the body; the port
         transcribes the body as it stands */
      else if (e == 'b') __jb_putc(&out, 8);
      else if (e == 'f') __jb_putc(&out, 12);
      else if (e == '"' || e == '\\' || e == '/')
        __jb_putc(&out, (char)e);
      else if (e == 'u') {
        uint32_t cp = __j_unicode(st);
        if (st->err) break;
        __jb_putcp(&out, cp);
      }
      else {
        __j_err(st, "bad escape in JSON string");
        break;
      }
      __j_adv(st);
    } else {
      int used;
      __u8_decode(st->s + st->b, st->len - st->b, &used);
      __jb_put(&out, (const char *)st->s + st->b, (size_t)used);
      __j_adv(st);
    }
  }
  if (!st->err) __j_err(st, "unterminated JSON string");
  r = __str_dupn(out.buf ? out.buf : "", out.len);
  if (out.buf) __free_block(out.buf, out.cap);
  return r;
}
static Val __j_number(JSt *st) {
  int neg = 0;
  double v = 0, div, e, k;
  long fdig = 0, edig = 0;
  if (__j_cur(st) == '-') { neg = 1; __j_adv(st); }
  if (st->i >= st->ncps || __j_digit(__j_cur(st)) < 0) {
    __j_err(st, "bad JSON number");
    return mk_num(0);
  }
  if (__j_cur(st) == '0') {
    __j_adv(st);
    if (st->i < st->ncps && __j_digit(__j_cur(st)) >= 0) {
      __j_err(st, "leading zero in JSON number");
      return mk_num(0);
    }
  } else {
    while (st->i < st->ncps && __j_digit(__j_cur(st)) >= 0) {
      v = v * 10 + __j_digit(__j_cur(st));
      __j_adv(st);
    }
  }
  if (st->i < st->ncps && __j_cur(st) == '.') {
    __j_adv(st);
    div = 1;
    while (st->i < st->ncps && __j_digit(__j_cur(st)) >= 0) {
      v = v * 10 + __j_digit(__j_cur(st));
      div = div * 10;
      __j_adv(st);
      fdig++;
    }
    if (fdig == 0) {
      __j_err(st, "bad JSON number");
      return mk_num(0);
    }
    v = v / div;
  }
  if (st->i < st->ncps
      && (__j_cur(st) == 'e' || __j_cur(st) == 'E')) {
    int eneg = 0;
    __j_adv(st);
    if (__j_peek(st) == '-') { eneg = 1; __j_adv(st); }
    if (__j_peek(st) == '+') { __j_adv(st); }
    e = 0;
    while (st->i < st->ncps && __j_digit(__j_cur(st)) >= 0) {
      e = e * 10 + __j_digit(__j_cur(st));
      __j_adv(st);
      edig++;
    }
    if (edig == 0) {
      __j_err(st, "bad JSON exponent");
      return mk_num(0);
    }
    k = 0;
    while (k < e) {
      v = eneg ? v / 10 : v * 10;
      k = k + 1;
    }
  }
  if (neg) return mk_num(0.0 - v);
  return mk_num(v);
}
static Val __j_value(JSt *st);
static Val __j_object(JSt *st) {
  Val rec = mk_rec();
  __j_adv(st);  /* the '{' */
  __j_ws(st);
  if (__j_peek(st) == '}') { __j_adv(st); return rec; }
  for (;;) {
    Val key, val;
    long c;
    __j_ws(st);
    if (__j_peek(st) != '"') {
      __j_err(st, "expected a key in JSON object");
      return rec;
    }
    key = __j_string(st);
    if (st->err) { __decref(key); return rec; }
    __j_ws(st);
    if (__j_peek(st) != ':') {
      __j_err(st, "expected ':' in JSON object");
      __decref(key);
      return rec;
    }
    __j_adv(st);
    val = __j_value(st);
    if (st->err) { __decref(key); return rec; }
    if (!st->lenient) {
      Rec *r = __as_rec(rec);
      size_t q;
      int dup = 0;
      for (q = 0; q < r->len; q++)
        if (strcmp(r->keys[q], __str(key)) == 0) dup = 1;
      if (dup) {
        __j_err_dup(st, key);
        __decref(key);
        return rec;
      }
    }
    __rec_set_cstr(rec, __str(key), val);
    __decref(key);
    __j_ws(st);
    c = __j_peek(st);
    if (c == ',') __j_adv(st);
    if (c == '}') { __j_adv(st); return rec; }
    if (c != ',' && c != '}')
      __j_err(st, "expected ',' or '}' in JSON object");
    if (st->err) return rec;
  }
}
static Val __j_array(JSt *st) {
  Val out = mk_list();
  __j_adv(st);  /* the '[' */
  __j_ws(st);
  if (__j_peek(st) == ']') { __j_adv(st); return out; }
  for (;;) {
    Val v = __j_value(st);
    long c;
    if (st->err) return out;
    __list_store(__as_list(out), v);
    __j_ws(st);
    c = __j_peek(st);
    if (c == ',') __j_adv(st);
    if (c == ']') { __j_adv(st); return out; }
    if (c != ',' && c != ']')
      __j_err(st, "expected ',' or ']' in JSON array");
    if (st->err) return out;
  }
}
static Val __j_value(JSt *st) {
  long ch;
  __j_ws(st);
  ch = __j_peek(st);
  if (ch == '{') return __j_object(st);
  if (ch == '[') return __j_array(st);
  if (ch == '"') return __j_string(st);
  if (ch == 't') {
    if (st->len - st->b >= 4
        && memcmp(st->s + st->b, "true", 4) == 0) {
      int q;
      for (q = 0; q < 4; q++) __j_adv(st);
      return mk_bool(1);
    }
    __j_err(st, "bad JSON literal");
    return mk_nothing();
  }
  if (ch == 'f') {
    if (st->len - st->b >= 5
        && memcmp(st->s + st->b, "false", 5) == 0) {
      int q;
      for (q = 0; q < 5; q++) __j_adv(st);
      return mk_bool(0);
    }
    __j_err(st, "bad JSON literal");
    return mk_nothing();
  }
  if (ch == 'n') {
    if (st->len - st->b >= 4
        && memcmp(st->s + st->b, "null", 4) == 0) {
      int q;
      for (q = 0; q < 4; q++) __j_adv(st);
      return mk_nothing();
    }
    __j_err(st, "bad JSON literal");
    return mk_nothing();
  }
  if (ch == '-' || __j_digit((uint32_t)ch) >= 0)
    return __j_number(st);
  __j_err(st, "unexpected character in JSON");
  return mk_nothing();
}
typedef struct { int ok; Val value; const char *err;
                 size_t epos; } JRes;
static JRes __j_parse_mode(Val s, int lenient) {
  JSt st;
  JRes r;
  st.s = (const unsigned char *)__str(s);
  st.len = __slen(s);
  st.ncps = __str_cpcount(s);
  st.b = 0;
  st.i = 0;
  st.err = NULL;
  st.errdyn = NULL;
  st.epos = 0;
  st.lenient = lenient;
  r.value = __j_value(&st);
  r.err = NULL;
  r.epos = st.i;
  if (st.err) {
    r.ok = 0;
    r.err = st.err;
    r.epos = st.epos;
    return r;
  }
  __j_ws(&st);
  if (st.i != st.ncps) {
    r.ok = 0;
    r.err = "trailing characters after the JSON value";
    r.epos = st.i;
    return r;
  }
  r.ok = 1;
  return r;
}
static Val __std_json_parse(Val s) {
  JRes r = __j_parse_mode(s, 0);
  if (!r.ok) __json_fail(r.err);
  return r.value;
}
static Val __std_json_parse_lenient(Val s) {
  JRes r = __j_parse_mode(s, 1);
  if (!r.ok) __json_fail(r.err);
  return r.value;
}
static Val __std_json_try_parse(Val s) {
  JRes r = __j_parse_mode(s, 0);
  Val rec = mk_rec();
  if (!r.ok) {
    __rec_set_cstr(rec, "ok", mk_bool(0));
    __rec_set_cstr(rec, "error",
                   __str_dupn(r.err, strlen(r.err)));
    __rec_set_cstr(rec, "position", mk_num((double)r.epos));
    return rec;
  }
  __rec_set_cstr(rec, "ok", mk_bool(1));
  __rec_set_cstr(rec, "value", r.value);
  return rec;
}

/* ---- emit: the body's type_of walk, tag by tag ---- */
static void __j_emit_into(JBuf *b, Val w);
static void __j_emit_text_into(JBuf *b, const char *s, size_t n) {
  size_t i;
  __jb_putc(b, '"');
  for (i = 0; i < n; i++) {
    unsigned char ch = (unsigned char)s[i];
    if (ch == '"') __jb_puts(b, "\\\"");
    else if (ch == '\\') __jb_puts(b, "\\\\");
    else if (ch == '\n') __jb_puts(b, "\\n");
    else if (ch == '\t') __jb_puts(b, "\\t");
    else if (ch == '\r') __jb_putc(b, (char)ch);
    /* a real CR in a value: the body's _escape compares
       against _CTRL[13] (U+000A as settled — see __j_ws),
       misses, and _ctrl_code finds no CR in the table, so
       the body returns the character itself, raw */
    else if (ch == 8) __jb_puts(b, "\\b");
    else if (ch == 12) __jb_puts(b, "\\f");
    else if (ch < 32) {
      /* the body's _escape composes these as
         _HEX[(code - code % 16) / 16] — a FLOAT index, which
         the interpreter refuses by name (int-only indices):
         "cannot read index 0 here" below U+0010, "...index 1
         here" at U+0010..U+001F. The compiled BODY converts
         the float leniently and emits — a pre-existing
         interpreter-vs-body divergence (the same _escape line
         ships in 2.8.2's stdlib). The port is judged against
         the interpreter, so it carries the normative fault. */
      die2("cannot read index", ch < 16 ? "0" : "1", "here");
    }
    else __jb_putc(b, (char)ch);
  }
  __jb_putc(b, '"');
}
static void __j_emit_into(JBuf *b, Val w) {
  /* the body's first act is type_of(v), and a builtin renders
     a lazy argument on its way in: force, borrowed, exactly
     where the body forces */
  w = __force_keep(w);
  switch (__tag(w)) {
    case T_NOTHING: __jb_puts(b, "null"); return;
    case T_BOOL:
      __jb_puts(b, ((w >> 3) & 1) ? "true" : "false");
      return;
    case T_NUM: {
      char *f = __fmt_num(__num(w));
      __jb_puts(b, f);
      return;
    }
    case T_STR:
      __j_emit_text_into(b, __str(w), __slen(w));
      return;
    case T_LIST: {
      List *l = __as_list(w);
      size_t i;
      __jb_putc(b, '[');
      for (i = 0; i < l->len; i++) {
        if (i) __jb_putc(b, ',');
        __j_emit_into(b, l->items[i]);
      }
      __jb_putc(b, ']');
      return;
    }
    case T_REC: {
      Rec *r = __as_rec(w);
      size_t i;
      __jb_putc(b, '{');
      for (i = 0; i < r->len; i++) {
        if (i) __jb_putc(b, ',');
        __j_emit_text_into(b, r->keys[i], strlen(r->keys[i]));
        __jb_putc(b, ':');
        __j_emit_into(b, r->vals[i]);
      }
      __jb_putc(b, '}');
      return;
    }
    default:
      /* a function, a tensor, anything else the body's
         type_of walk falls past: _fail's own words */
      __json_fail("a function cannot be written as JSON");
  }
}
static Val __std_json_emit(Val v) {
  JBuf b = {0};
  Val r;
  __j_emit_into(&b, v);
  r = __str_dupn(b.buf ? b.buf : "", b.len);
  if (b.buf) __free_block(b.buf, b.cap);
  return r;
}
'''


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
            # octal, always three digits: a \x escape absorbs
            # any following hex digit into itself (REPAIR-001
            # caught "\xb9b" silently eating the 'b' of a
            # literal); \NNN can absorb nothing
            out.append(f"\\{ord(ch):03o}")
        elif ord(ch) > 0x7E:
            for b in ch.encode("utf-8"):
                out.append(f"\\{b:03o}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


# ---- provable integer-range refusal (credibility item 1) ----
_EXACT_INT_MAX = 9007199254740991  # 2^53 - 1


def _double_exact(v):
    """True when the integer v is exactly representable as an
    IEEE double — the native backend carries it without loss.
    (10^21 is; 2^53+1 is not.)"""
    try:
        return int(float(v)) == v
    except OverflowError:
        return False


def _int_interval(e, env):
    """(lo, hi) when e is provably integer-valued with both
    bounds statically known, else None. Deliberately
    conservative: anything unmodelled is None (unknown), and
    unknown is never refused — only a PROVABLE excursion
    beyond the exact range is."""
    if not isinstance(e, tuple) or not e:
        return None
    k = e[0]
    if k == "num":
        v = e[1]
        return (v, v) if isinstance(v, int) else None
    if k == "var":
        return env.get(e[1])
    if k == "neg":
        iv = _int_interval(e[1], env)
        return (-iv[1], -iv[0]) if iv else None
    if k == "binop" and len(e) == 4:
        op = e[1]
        if op == "/":
            return None
        a = _int_interval(e[2], env)
        b = _int_interval(e[3], env)
        if a is None or b is None:
            return None
        if op == "+":
            return (a[0] + b[0], a[1] + b[1])
        if op == "-":
            return (a[0] - b[1], a[1] - b[0])
        if op == "*":
            ps = (a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1])
            return (min(ps), max(ps))
        if op == "%":
            if b[0] == b[1] and b[0] != 0:
                m = abs(b[0])
                return (-(m - 1), m - 1)
            return None
    return None


def _range_check_expr(e, env):
    """Descend an expression; refuse by name at any +, - or *
    node whose value is PROVABLY outside the exact integer
    range (the native backend's doubles would round it
    silently — the interpreter computes it exactly)."""
    if isinstance(e, list):
        for x in e:
            _range_check_expr(x, env)
        return
    if not isinstance(e, tuple) or not e:
        return
    if e[0] == "binop" and len(e) == 4 and e[1] in ("+", "-", "*"):
        iv = _int_interval(e, env)
        if iv is not None and iv[0] == iv[1]:
            iv = iv if not _double_exact(iv[0]) else None
        if iv is not None and (iv[0] < -_EXACT_INT_MAX
                               or iv[1] > _EXACT_INT_MAX):
            raise NativeError(
                f"integer arithmetic here provably leaves the "
                f"native backend's exact integer range "
                f"(doubles are exact for integers only to 2^53, "
                f"9007199254740991): the value lies in "
                f"[{iv[0]}, {iv[1]}] — refused by name rather "
                f"than rounded silently; the interpreter "
                f"carries arbitrary-precision integers")
    for x in e[1:]:
        _range_check_expr(x, env)


def _assigned_names(stmts, acc):
    for st in stmts or []:
        if isinstance(st, tuple) and st:
            if st[0] in ("let", "set") and len(st) > 1 \
                    and isinstance(st[1], str):
                acc.add(st[1])
            for x in st[1:]:
                if isinstance(x, list):
                    _assigned_names(x, acc)


def _range_check_block(stmts, env):
    for st in stmts or []:
        if not isinstance(st, tuple) or not st:
            if isinstance(st, list):
                _range_check_block(st, dict(env))
            continue
        k = st[0]
        if k in ("let", "set") and len(st) >= 3:
            _range_check_expr(st[2], env)
            env[st[1]] = _int_interval(st[2], env)
        elif k == "if" and len(st) >= 4:
            _range_check_expr(st[1], env)
            e1, e2 = dict(env), dict(env)
            _range_check_block(st[2], e1)
            _range_check_block(st[3], e2)
            for name in set(e1) | set(e2):
                a, b = e1.get(name), e2.get(name)
                env[name] = ((min(a[0], b[0]), max(a[1], b[1]))
                             if a and b else None)
        elif k == "while" and len(st) >= 3:
            names = set()
            _assigned_names(st[2], names)
            for n in names:
                env[n] = None
            _range_check_expr(st[1], env)
            _range_check_block(st[2], dict(env))
        elif k == "for" and len(st) >= 4:
            names = set()
            _assigned_names(st[3], names)
            for n in names:
                env[n] = None
            env[st[1]] = None
            _range_check_expr(st[2], env)
            _range_check_block(st[3], dict(env))
        elif k == "fn" and len(st) >= 6:
            fenv = {p: None for p in st[2]}
            if st[3] is not None:
                _range_check_expr(st[3], fenv)
            if st[4] is not None:
                _range_check_expr(st[4], fenv)
            _range_check_block(st[5], fenv)
        else:
            for x in st[1:]:
                if isinstance(x, list):
                    _range_check_block(x, dict(env))
                else:
                    _range_check_expr(x, env)


def _bigint_range_check(program):
    """Compile-time named refusal for integer arithmetic that
    PROVABLY exceeds the native backend's exact range. The
    data-dependent residue (a value that only at run time
    grows past 2^53) stays the backend's disclosed double
    semantics — D-17's standing position; what this closes is
    every case a static reading can prove."""
    _range_check_block(program, {})


class CGen:
    def __init__(self, program):
        self.program = program
        self.fns = {}          # name -> fn stmt
        self.globals = set()   # top-level let / assigned names
        self.shapes = {}       # name -> [(fname, rule, where), ...]
        # The program's static grant set: caps granted by
        # top-level grant statements. Used for exactly one
        # judgement — a net power in a program that grants `net`
        # nowhere can only ever fault CAPABILITY DENIED, so that
        # judgement is compiled in (see the http_fetch branch);
        # the granted form stays refused by name.
        self.static_grants = set()
        for s in program:
            if s[0] == "grant":
                self.static_grants.update(s[1])
        self._atomic_depth = 0  # atomic blocks enclosing the
                                # statement being emitted
        self._par_seq = 0       # generated parallel functions
        self._par_fns = []      # their C text (phase-2 emission)
        self._par_branch = None  # (label, scope) while a branch
                                # body is being emitted
        self._thunks = []       # generated lazy thunks (C lines)
        self._lazy_seq = 0
        self._collect_toplevel(program)
        # POLISH WS1: which module each function was defined by
        # (by tuple identity — a user module shadowing a stdlib
        # name can never inherit a native port), and which ports
        # this program's codegen actually emitted.
        self._std_origin = {}
        self._collect_std_origin(program)
        self._std_used = set()
        self._fn_index = {n: i for i, n in enumerate(self.fns)}
        self._collect_shapes(program)
        self._analyze_numeric()
        self._seq = 0
        self._lits = {}        # string literal -> const Val name
        self._lit_seq = 0
        self._cur_fn = None    # fn stmt whose body is being emitted
        self._temps = None     # for-loop sequence temps of the
                               # function (or main) being emitted;
                               # declared at its head, released at
                               # its epilogue / loop end

    def _collect_shapes(self, stmts, top=True):
        """Shape declarations are hoisted from the top level, like
        functions. A shape declared inside a block or function is
        refused loudly — the interpreter registers it only when the
        declaration executes, and silently re-timing that would
        change what the program means."""
        for s in stmts:
            k = s[0]
            if k == "shape":
                if not top:
                    raise NativeError(
                        f"shape '{s[1]}' is declared inside a block; "
                        f"the native backend hoists shapes, so "
                        f"declare it at the top level")
                self.shapes[s[1]] = s[2]
            elif k == "if":
                self._collect_shapes(s[2], False)
                if s[3]:
                    self._collect_shapes(s[3], False)
            elif k == "while":
                self._collect_shapes(s[2], False)
            elif k == "for":
                self._collect_shapes(s[3], False)
            elif k == "atomic":
                self._collect_shapes(s[1], False)
            elif k == "fn":
                self._collect_shapes(s[5], False)
            elif k == "example":
                self._collect_shapes(s[2], False)
            elif k == "module":
                self._collect_shapes(s[3], top)

    # ---------- symbol collection ----------
    def _collect_toplevel(self, stmts):
        for s in stmts:
            k = s[0]
            if k == "fn":
                self.fns[s[1]] = s
            elif k == "let":
                self.globals.add(s[1])
            elif k == "settarget" and s[1][0] == "var":
                self.globals.add(s[1][1])
            elif k == "if":
                self._collect_toplevel(s[2])
                if s[3]:
                    self._collect_toplevel(s[3])
            elif k == "while":
                self._collect_toplevel(s[2])
            elif k == "for":
                self.globals.add(s[1])
                self._collect_toplevel(s[3])
            elif k == "module":
                # an imported module's definitions are top-level
                # names of the program; its examples RUN at import,
                # so the names they bind are globals too
                self._collect_toplevel(s[3])
                self._collect_names_deep(s[4])
            # example bodies are skipped: inert in a native build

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
        params, body = fn[2], fn[5]
        locals_ = set(params)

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

        scan(body)
        return locals_

    def _fresh(self, prefix):
        self._seq += 1
        return f"__{prefix}{self._seq}"

    def _target(self, name, scope, fn_ctx):
        """The C lvalue for an Ola variable: a function local when the
        name is in the function's scope, otherwise the global."""
        if fn_ctx is not None and name in scope:
            return f"v_{name}"
        if name in self.globals:
            return f"g_{name}"
        if fn_ctx is not None:
            return f"v_{name}"
        raise NativeError(f"undefined name '{name}'")

    # ---------- numeric provenance (SPEED bench7) ----------
    # A variable is PROVABLY NUMERIC when every definition of it
    # in its scope is a numeric expression (below) and at least
    # one definition is a straight-line `let` of its scope (the
    # grounding rule: after that let runs, the slot can only ever
    # hold numbers/bools, because no other definition can put
    # anything else there). An expression is numeric when it is
    # built only from number/bool literals, numeric variables,
    # unary minus, the arithmetic/comparison operators over
    # numeric operands, and len(...) (which returns a number or
    # faults — never another kind of value). Function parameters
    # are never numeric (their values arrive from callers), and
    # a for-loop variable is never numeric (its sequence's
    # element kind is not proven). Programs that never trigger
    # the analysis compile exactly as before; where it fires,
    # the emitted code computes on raw doubles through __divn /
    # __modn, whose fault words are the generic helpers' own.
    def _defs_walk(self, stmts, straight, out, local_names):
        """Collect definitions: name -> [(expr or None, straight)].
        None marks a definition whose value is not even a
        candidate (a parameter, a for-loop binding)."""
        for s in stmts:
            if not isinstance(s, tuple) or not s:
                continue
            k = s[0]
            if k == "let" and len(s) > 2 and isinstance(s[1], str):
                out.setdefault(s[1], []).append((s[2], straight))
            elif k == "settarget" and len(s) > 2 \
                    and isinstance(s[1], tuple) and s[1] \
                    and s[1][0] == "var":
                out.setdefault(s[1][1], []).append((s[2], straight))
            elif k == "for" and len(s) > 3 and isinstance(s[1], str):
                out.setdefault(s[1], []).append((None, False))
                self._defs_walk(s[3], False, out, local_names)
            elif k == "module" and len(s) > 3:
                # an imported module's body executes at the top
                # level, in place: its direct lets keep the
                # caller's straightness; its examples do not
                self._defs_walk(s[3], straight, out, local_names)
                if len(s) > 4 and isinstance(s[4], list):
                    self._defs_walk(s[4], False, out, local_names)
            elif k in ("if", "while", "atomic", "example"):
                for ch in s[1:]:
                    if isinstance(ch, list):
                        self._defs_walk(ch, False, out, local_names)
            elif isinstance(s, list):
                self._defs_walk(s, False, out, local_names)

    def _is_num_expr(self, e, names, len_ok):
        if not isinstance(e, tuple) or not e:
            return False
        k = e[0]
        if k in ("num", "bool"):
            return True
        if k == "var":
            return len(e) > 1 and e[1] in names
        if k == "neg":
            return self._is_num_expr(e[1], names, len_ok)
        if k == "binop" and len(e) > 3:
            if e[1] in ("+", "-", "*", "/", "%",
                        "==", "!=", "<", "<=", ">", ">="):
                return (self._is_num_expr(e[2], names, len_ok)
                        and self._is_num_expr(e[3], names, len_ok))
            return False
        if k == "call" and len(e) > 2:
            callee = e[1]
            return (len_ok and isinstance(callee, tuple)
                    and callee and callee[0] == "var"
                    and callee[1] == "len" and len(e[2]) == 1)
        return False

    def _analyze_numeric(self):
        gdefs = {}
        self._defs_walk(self.program, True, gdefs, None)
        fndefs = {}
        for name, fn in self.fns.items():
            locals_ = self._fn_locals(fn)
            d = {}
            for p in fn[2]:
                d.setdefault(p, []).append((None, False))
            self._defs_walk(fn[5], True, d, locals_)
            d = {nm: defs for nm, defs in d.items() if nm in locals_}
            fndefs[name] = (locals_, d)
            # assignments to globals from inside this function
            # are global definitions too (never straight-line)
            gd = {}
            self._defs_walk(fn[5], False, gd, locals_)
            for nm, defs in gd.items():
                if nm in self.globals and nm not in locals_:
                    gdefs.setdefault(nm, []).extend(defs)
        gnum = set()
        fnum = {n: set() for n in self.fns}
        changed = True
        while changed:
            changed = False
            for nm, defs in gdefs.items():
                if nm in gnum or not defs:
                    continue
                if all(e is not None
                       and self._is_num_expr(e, gnum, True)
                       for e, _ in defs) and \
                        any(st and e is not None
                            and self._is_num_expr(e, gnum, True)
                            for e, st in defs):
                    gnum.add(nm)
                    changed = True
            for name, (locals_, d) in fndefs.items():
                names = fnum[name] | (gnum - locals_)
                len_ok = "len" not in locals_ \
                    and "len" not in self.fns \
                    and "len" not in self.globals
                for nm, defs in d.items():
                    if nm in fnum[name] or not defs:
                        continue
                    if all(e is not None
                           and self._is_num_expr(e, names, len_ok)
                           for e, _ in defs) and \
                            any(st and e is not None
                                and self._is_num_expr(e, names, len_ok)
                                for e, st in defs):
                        fnum[name].add(nm)
                        changed = True
        self._num_globals = gnum
        self._fn_num = fnum

    def _num_names(self, scope):
        """The provably-numeric names readable in the scope being
        emitted: the current function's numeric locals plus the
        numeric globals it does not shadow; at the top level (and
        in generated validators), the numeric globals."""
        if self._cur_fn is not None:
            name = self._cur_fn[1]
            locals_ = self._fn_locals(self._cur_fn)
            return self._fn_num.get(name, set()) \
                | (self._num_globals - locals_)
        return self._num_globals

    def _len_ok(self, scope):
        if self._cur_fn is not None:
            locals_ = self._fn_locals(self._cur_fn)
            return "len" not in locals_ and "len" not in self.fns \
                and "len" not in self.globals
        return "len" not in self.fns and "len" not in self.globals

    def _is_num(self, e, scope):
        return self._is_num_expr(e, self._num_names(scope),
                                 self._len_ok(scope))

    def _dexpr(self, e, scope):
        """The raw-double C form of a provably numeric expression.
        Variables read through __asnum (a bool slot counts as
        0/1, exactly as the generic helpers read it); len() goes
        through its ordinary Val code and unboxes the result."""
        k = e[0]
        if k == "num":
            v = e[1]
            if isinstance(v, int) and not _double_exact(v):
                raise NativeError(
                    f"integer literal {v} is not exactly "
                    f"representable as an IEEE double (doubles "
                    f"carry integers exactly only to 2^53, "
                    f"9007199254740991, and sparsely beyond) — "
                    f"refused by name rather than rounded "
                    f"silently; the interpreter carries "
                    f"arbitrary-precision integers")
            return f"({v!r})" if isinstance(v, float) else f"({v}.0)"
        if k == "bool":
            return "(1.0)" if e[1] else "(0.0)"
        if k == "var":
            return f"__asnum({self.expr_b(e, scope)})"
        if k == "neg":
            return f"(-{self._dexpr(e[1], scope)})"
        if k == "call":
            return f"__num({self.expr(e, scope)})"
        if k == "binop":
            op = e[1]
            l = self._dexpr(e[2], scope)
            r = self._dexpr(e[3], scope)
            if op == "/":
                return f"__divn({l}, {r})"
            if op == "%":
                return f"__modn({l}, {r})"
            if op in ("+", "-", "*"):
                return f"({l} {op} {r})"
            return f"(({l} {op} {r}) ? 1.0 : 0.0)"
        raise NativeError("internal: _dexpr on non-numeric expr")

    _NUM_OPS = ("+", "-", "*", "/", "%",
                "==", "!=", "<", "<=", ">", ">=")

    def _num_binop(self, e, scope, op):
        """A binop whose operands are both provably numeric.
        Borrowable operands compute straight from their slots;
        anything else is sequenced into owned temps first (the
        _sequenced discipline, counts released after the raw
        computation) so effect order is the interpreter's."""
        if self._borrowable(e[2]) and self._borrowable(e[3]):
            dl = self._dexpr(e[2], scope)
            dr = self._dexpr(e[3], scope)
            if op in ("==", "!=", "<", "<=", ">", ">="):
                return f"mk_bool(({dl} {op} {dr}))"
            if op == "/":
                return f"mk_num(__divn({dl}, {dr}))"
            if op == "%":
                return f"mk_num(__modn({dl}, {dr}))"
            return f"mk_num({dl} {op} {dr})"
        decls, codes = [], []
        for x in (e[2], e[3]):
            t = self._fresh("s")
            code = (f"__own({self.expr_b(x, scope)})"
                    if self._borrowable(x)
                    else self.expr(x, scope))
            decls.append(f"Val {t} = {code};")
            codes.append(t)
        l, r = codes
        dl, dr = f"__asnum({l})", f"__asnum({r})"
        if op in ("==", "!=", "<", "<=", ">", ">="):
            body = (f"int __c = ({dl} {op} {dr}); "
                    f"__decref({l}); __decref({r}); mk_bool(__c);")
        else:
            if op == "/":
                core = f"__divn({dl}, {dr})"
            elif op == "%":
                core = f"__modn({dl}, {dr})"
            else:
                core = f"({dl} {op} {dr})"
            body = (f"double __d = {core}; "
                    f"__decref({l}); __decref({r}); mk_num(__d);")
        return "({ " + " ".join(decls) + " " + body + " })"

    # ---------- borrowed operands (memory-gap 2) ----------
    def _literal(self, s):
        """A string literal's const Val: built once at startup,
        pinned by a saturated count — immortal, and every count
        operation on it a no-op."""
        if s not in self._lits:
            self._lit_seq += 1
            self._lits[s] = f"__lit{self._lit_seq}"
        return self._lits[s]

    def _borrowable(self, e):
        """True when a runtime helper may BORROW this expression's
        value — read it without consuming a count — because a
        count the caller keeps stands behind it for the whole
        call, so only the helper's own incref/decref pair is
        elided: a variable (its slot keeps its count; helpers
        never store a borrowed operand and never run program code
        — the one re-entrant path, shaped-record setindex, falls
        back to the counted form at runtime), a number or bool
        (no count exists), or a string literal (a saturated
        const). Anything else yields a fresh owned value and
        keeps the consuming protocol."""
        return e[0] in ("var", "num", "bool", "str")

    def _sequenced(self, exprs, scope, build):
        """Evaluate exprs left to right, as the interpreter
        does, then build(owned_codes) combines them. C leaves
        argument evaluation order unspecified, and the tensor
        stone made that observable: dot(tensor(...),
        tensor(...)) sealed its two construction receipts in
        whichever order the C compiler chose, breaking chain
        parity. When two or more operands stand together and
        any of them can act (a call, a construction, an
        operation), each lands in a temp in program order —
        borrowed operands take their own count at their turn,
        so a later operand that rebinds a variable cannot
        change what an earlier one read. A lone operand, and
        operands that are all borrowable (no effects to order),
        compile exactly as before."""
        if len(exprs) < 2 or all(self._borrowable(e)
                                 for e in exprs):
            return build([self.expr(e, scope) for e in exprs])
        decls, codes = [], []
        for e in exprs:
            t = self._fresh("s")
            code = (f"__own({self.expr_b(e, scope)})"
                    if self._borrowable(e)
                    else self.expr(e, scope))
            decls.append(f"Val {t} = {code};")
            codes.append(t)
        return "({ " + " ".join(decls) + " " + build(codes) + "; })"

    def expr_b(self, e, scope):
        """The borrowed form of a borrowable expression: the
        slot itself for a variable, the value itself otherwise."""
        if e[0] == "var":
            name = e[1]
            if name in scope:
                return scope[name]
            if name in self.globals:
                return f"g_{name}"
            if name in self.fns:
                return f"__fn_value({self._fn_index[name]})"
            # WRITABILITY-006 item 6: the borrowed form of the
            # absence literal is the value itself (compare the
            # owned form in expr()).
            if name == "nothing":
                return "mk_nothing()"
            # borrowed form of the undefined-name poison: the
            # call dies at the read, so no count protocol is
            # ever reached
            return f"__undef({cstr(name)})"
        return self.expr(e, scope)

    def _cond(self, e, scope):
        """A condition's C form: __truthy on a borrowed operand,
        __truthyc (consume, then test) on an owned one."""
        if self._borrowable(e):
            return f"__truthy({self.expr_b(e, scope)})"
        return f"__truthyc({self.expr(e, scope)})"

    def _var_uses(self, node, name, skip=None):
        """(reads, writes) of variable `name` in an AST subtree.
        A write is a let/for binding or a var assignment target;
        `skip` excludes one subtree by identity. Conservative by
        construction: anything it cannot classify is walked as
        potential reads."""
        if node is skip:
            return (0, 0)
        reads = writes = 0
        if isinstance(node, tuple):
            if node and node[0] == "var" and len(node) == 2 \
                    and node[1] == name:
                return (1, 0)
            if node and node[0] in ("let", "for") and len(node) > 1 \
                    and node[1] == name:
                writes += 1
            if node and node[0] == "settarget" and len(node) > 1 \
                    and isinstance(node[1], tuple) and node[1] \
                    and node[1][0] == "var" and node[1][1] == name:
                writes += 1
                # the target itself is the write; only the value
                # expression can read the variable
                return (self._var_uses(node[2], name, skip)[0]
                        if len(node) > 2 else 0, writes)
            for ch in node:
                r, w = self._var_uses(ch, name, skip)
                reads += r
                writes += w
            return (reads, writes)
        if isinstance(node, list):
            for ch in node:
                r, w = self._var_uses(ch, name, skip)
                reads += r
                writes += w
        return (reads, writes)

    def _has_return(self, node):
        if isinstance(node, tuple):
            if node and node[0] == "return":
                return True
            return any(self._has_return(ch) for ch in node)
        if isinstance(node, list):
            return any(self._has_return(ch) for ch in node)
        return False

    def _has_user_call(self, node):
        """Any call into program code (a user function, or a
        shape construction, whose where-rules call program
        functions) in an AST subtree."""
        if isinstance(node, tuple):
            if node and node[0] == "shape_make":
                return True
            if node and node[0] == "call" and len(node) > 1 \
                    and isinstance(node[1], tuple) and node[1] \
                    and node[1][0] == "var" \
                    and node[1][1] in self.fns:
                return True
            return any(self._has_user_call(ch) for ch in node)
        if isinstance(node, list):
            return any(self._has_user_call(ch) for ch in node)
        return False

    def _lazy_local_capture(self, node, scope):
        """The first name a lazy expression would capture from
        the enclosing function's locals (its parameters count),
        or None. A call's callee name is not a capture — it
        resolves to a function or a builtin, never to a slot.
        Anything unclassifiable is walked as a potential read,
        as _var_uses does."""
        if isinstance(node, tuple):
            if node and node[0] == "call" and len(node) > 2:
                for a in node[2]:
                    bad = self._lazy_local_capture(a, scope)
                    if bad is not None:
                        return bad
                return None
            if node and node[0] == "var" and len(node) == 2:
                return node[1] if node[1] in scope else None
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

    # ---------- expressions ----------
    def expr(self, e, scope):
        kind = e[0]
        if kind == "num":
            v = e[1]
            if isinstance(v, int) and not _double_exact(v):
                raise NativeError(
                    f"integer literal {v} is not exactly "
                    f"representable as an IEEE double (doubles "
                    f"carry integers exactly only to 2^53, "
                    f"9007199254740991, and sparsely beyond) — "
                    f"refused by name rather than rounded "
                    f"silently; the interpreter carries "
                    f"arbitrary-precision integers")
            return f"mk_num({v!r})" if isinstance(v, float) else f"mk_num({v}.0)"
        if kind == "str":
            return self._literal(e[1])
        if kind == "bool":
            return "mk_bool(1)" if e[1] else "mk_bool(0)"
        if kind == "var":
            name = e[1]
            # A read takes its own count on the value (the variable
            # keeps its count): every expression result is owned by
            # its consumer under the refcount discipline.
            if name in scope:
                return f"__own({scope[name]})"
            if name in self.globals:
                return f"__own(g_{name})"
            if name in self.fns:
                # a function read as a VALUE: the interpreter's
                # Function object, one immortal object per
                # function (saturated count, so no __own)
                return f"__fn_value({self._fn_index[name]})"
            # WRITABILITY-006 item 6: an unbound `nothing` IS
            # the absence literal — the interpreter resolves the
            # name first and an unbound use means the value (see
            # eri3.eval_expr), so the native form is the value
            # itself. A bound `nothing` never reaches here: it
            # was found in scope / globals / fns above, exactly
            # the contextual rule. (`null` stays refused: it
            # falls through to the poison below.)
            if name == "nothing":
                return "mk_nothing()"
            # Note: any OTHER bare name here is not a literal in
            # Ola — the interpreter rejects it as an undefined
            # name. The interpreter resolves names DYNAMICALLY: the fault
            # lands at the read, at run time, with the chain holding
            # what the run sealed before it. The poison call carries
            # exactly that judgement (BETTER W1a): compiled code dies
            # in the interpreter's words at the read's own position,
            # and a read on a path never taken never faults, as in
            # the interpreter.
            return f"__undef({cstr(name)})"
        if kind == "list":
            if not e[1]:
                return "mk_list()"
            return self._sequenced(
                e[1], scope,
                lambda codes: f"__list_make({len(codes)}, "
                              + ", ".join(codes) + ")")
        if kind == "record":
            if not e[1]:
                return "mk_rec()"
            keys = [k for k, _ in e[1]]
            return self._sequenced(
                [v for _, v in e[1]], scope,
                lambda codes: f"__rec_make({len(codes)}, "
                              + ", ".join(
                                  f"{cstr(k)}, {c}"
                                  for k, c in zip(keys, codes))
                              + ")")
        if kind == "index":
            obj, idx = e[1], e[2]
            if idx[0] != "str" and self._borrowable(obj) \
                    and self._borrowable(idx) and self._is_num(idx, scope):
                # proven-numeric index into a borrowed container:
                # the direct list/string path, generic fallback
                return (f"__lindex_b({self.expr_b(obj, scope)}, "
                        f"{self._dexpr(idx, scope)}, "
                        f"{self.expr_b(idx, scope)})")
            if idx[0] == "str":
                # Field access with a compile-time key: no counted
                # key string is ever materialized.
                if self._borrowable(obj):
                    return (f"__index_key_b("
                            f"{self.expr_b(obj, scope)}, "
                            f"{cstr(idx[1])})")
                return (f"__index_key({self.expr(obj, scope)}, "
                        f"{cstr(idx[1])})")
            if self._borrowable(obj) and self._borrowable(idx):
                return (f"__index_b({self.expr_b(obj, scope)}, "
                        f"{self.expr_b(idx, scope)})")
            return self._sequenced(
                [obj, idx], scope,
                lambda codes: f"__index({codes[0]}, {codes[1]})")
        if kind == "neg":
            if self._is_num(e[1], scope) and self._borrowable(e[1]):
                return f"mk_num(-{self._dexpr(e[1], scope)})"
            if self._borrowable(e[1]):
                return f"__neg_b({self.expr_b(e[1], scope)})"
            return f"__neg({self.expr(e[1], scope)})"
        if kind == "not":
            return f"mk_bool(!{self._cond(e[1], scope)})"
        if kind == "binop":
            op = e[1]
            if op in ("and", "or"):
                joiner = "&&" if op == "and" else "||"
                return (f"mk_bool({self._cond(e[2], scope)} {joiner} "
                        f"{self._cond(e[3], scope)})")
            if op in self._NUM_OPS and self._is_num(e[2], scope) \
                    and self._is_num(e[3], scope):
                return self._num_binop(e, scope, op)
            if self._borrowable(e[2]) and self._borrowable(e[3]):
                l = self.expr_b(e[2], scope)
                r = self.expr_b(e[3], scope)
                if op == "+":
                    return f"__add_b({l}, {r})"
                if op in ("-", "*", "/"):
                    return f"__arith_b('{op}', {l}, {r})"
                if op == "%":
                    return f"__mod_b({l}, {r})"
                if op == "==":
                    return f"mk_bool(__eq_binop_b({l}, {r}))"
                if op == "!=":
                    return f"mk_bool(!__eq_binop_b({l}, {r}))"
                if op in ("<", "<=", ">", ">="):
                    rel = {"<": "< 0", "<=": "<= 0",
                           ">": "> 0", ">=": ">= 0"}[op]
                    return f"mk_bool(__cmp({l}, {r}) {rel})"
                raise NativeError(f"unsupported operator '{op}'")
            def combine(codes, op=op):
                l, r = codes
                if op == "+":
                    return f"__add({l}, {r})"
                if op in ("-", "*", "/"):
                    return f"__arith('{op}', {l}, {r})"
                if op == "%":
                    return f"__mod({l}, {r})"
                if op == "==":
                    return f"mk_bool(__eqc_binop({l}, {r}))"
                if op == "!=":
                    return f"mk_bool(!__eqc_binop({l}, {r}))"
                if op in ("<", "<=", ">", ">="):
                    rel = {"<": "< 0", "<=": "<= 0",
                           ">": "> 0", ">=": ">= 0"}[op]
                    return f"mk_bool(__cmpc({l}, {r}) {rel})"
                raise NativeError(f"unsupported operator '{op}'")
            return self._sequenced([e[2], e[3]], scope, combine)
        if kind == "call":
            callee, args = e[1], e[2]
            if callee[0] != "var":
                # calling through a computed value: dispatched
                # dynamically, as the interpreter dispatches it
                return self._dyn_call(callee, args, scope)
            name = callee[1]
            if name in scope:
                # a local variable shadows any function or
                # builtin of the same name (the interpreter's
                # env.has rule): the call goes through the value
                return self._dyn_call(callee, args, scope)
            # user functions shadow builtins, exactly as the
            # interpreter resolves them (the tipsplit rule)
            if name in self.fns:
                fn = self.fns[name]
                if len(args) != len(fn[2]):
                    raise NativeError(
                        f"'{name}' takes {len(fn[2])} argument(s), "
                        f"got {len(args)}")
                return self._sequenced(
                    args, scope,
                    lambda codes: f"fn_{name}("
                                  + ", ".join(codes) + ")")
            if name in self.globals:
                # a global variable shadows any builtin of the
                # same name, as in the interpreter: dynamic call
                return self._dyn_call(callee, args, scope)
            if name == "host_call":
                # The declared host bridge (SPEC §14) is a
                # bridge to a living host; the native subset
                # has no host to bridge to. Refused by name,
                # never carried.
                raise NativeError(
                    "'host_call' (the declared host bridge, "
                    "SPEC §14) is not supported by the native "
                    "backend — refused by name; the interpreter "
                    "and the JS compiler carry it")
            if name in ("session_open", "session_send",
                        "session_close"):
                # Testified sessions (SPEC §20): the native
                # hand carries the one-shot spawn primitive
                # (§15); a held process with a collection rule
                # is not in the native kernel. Refused by name,
                # never carried.
                raise NativeError(
                    f"'{name}' (testified sessions, SPEC §20) "
                    f"is not supported by the native backend "
                    f"— refused by name; the interpreter "
                    f"carries sessions")
            if name == "hand_spawn":
                # Excluded by name in every backend (SPEC §15):
                # the interpreter raises HAND REFUSED whenever
                # the call is reached, so the call compiles to
                # the runtime refusal at its own position.
                def spawn_build(cs, nargs=len(args)):
                    dec = "".join(f"__decref({c});" for c in cs)
                    return ("({ " + dec
                            + " __b_hand_spawn(); })")
                if not args:
                    return "__b_hand_spawn()"
                return self._sequenced(args, scope, spawn_build)
            if name == "hand_run":
                # The testified hand (SPEC §15), carried by
                # BUILDABLE item 3b: policy declarations are
                # runtime state (__hand_declare) and the verb
                # itself is __b_hand_run — see the runtime.
                def hand_build(cs, nargs=len(args)):
                    a0 = (f"__force_o({cs[0]})" if nargs >= 1
                          else "mk_nothing()")
                    a1 = (f"__force_o({cs[1]})" if nargs >= 2
                          else "mk_nothing()")
                    extra = "".join(f"__decref({c});"
                                    for c in cs[2:])
                    return ("({ " + extra
                            + f"__b_hand_run({nargs}, {a0}, "
                              f"{a1}); }})")
                if not args:
                    return "__b_hand_run(0, mk_nothing(), " \
                           "mk_nothing())"
                return self._sequenced(args, scope, hand_build)
            if name == "tabulate":
                # render-on-observation (v1.10), carried since
                # CLOSE-THE-FOUR Step 3: the sequence is a
                # runtime object (LazySeqObj) whose prefix
                # renders on observation, exactly as the
                # interpreter's LazySeq — see __b_tabulate and
                # proofs/prove_render_native.py
                if len(args) != 2:
                    raise NativeError(
                        f"'tabulate' takes 2 argument(s), "
                        f"got {len(args)}")
                return self._sequenced(
                    args, scope,
                    lambda codes: f"__b_tabulate("
                                  f"__force_o({codes[0]}), "
                                  f"__force_o({codes[1]}))")
            if name == "tensor":
                # construction (v1.13): tensor(data) or
                # tensor(flat, shape). Builtin arguments are
                # forced (the interpreter's dispatch renders a
                # scalar lazy on its way into any builtin).
                if len(args) == 1:
                    return (f"__b_tensor1(__force_o("
                            f"{self.expr(args[0], scope)}))")
                if len(args) == 2:
                    return self._sequenced(
                        args, scope,
                        lambda codes: f"__b_tensor2(__force_o({codes[0]}), "
                                      f"__force_o({codes[1]}))")
                raise NativeError(
                    f"'tensor' takes 1 or 2 argument(s), "
                    f"got {len(args)}")
            if name == "softmax":
                # the ML layer (v1.17): softmax(t) over the
                # last axis, or softmax(t, axis)
                if len(args) == 1:
                    return (f"__b_softmax1(__force_o("
                            f"{self.expr(args[0], scope)}))")
                if len(args) == 2:
                    return self._sequenced(
                        args, scope,
                        lambda codes: f"__b_softmax2(__force_o({codes[0]}), "
                                      f"__force_o({codes[1]}))")
                raise NativeError(
                    f"'softmax' takes 1 or 2 argument(s), "
                    f"got {len(args)}")
            if name in ("http_fetch", "fetch") \
                    and "net" not in self.static_grants:
                # The CAPABILITY DENIED judgement (GAP G7): in
                # a program that grants `net` nowhere, the
                # interpreter's builtin evaluates its arguments
                # and then faults on the missing grant — that
                # judgement is the call's whole observable
                # behaviour, so it is compiled in as a runtime
                # call in place. (The granted form is refused
                # by name in the branch below.)
                # (arity is judged after the grant in the
                # interpreter too — __need dies first — so any
                # argument count takes this path)
                def nogrant_build(cs, name=name, nargs=len(args)):
                    extra = list(cs[3:])
                    cs = list(cs[:3]) + ["mk_nothing()"] * (3 - len(cs[:3]))
                    call = (f"__power_nogrant(\"net\", \"{name}\", "
                            f"{min(nargs, 3)}, " + ", ".join(cs) + ")")
                    if extra:
                        return ("({ " + " ".join(
                            f"__decref({c});" for c in extra)
                            + f" {call}; }})")
                    return call
                if not args:
                    return nogrant_build([])
                return self._sequenced(args, scope, nogrant_build)
            if name in ("http_fetch", "ws_exchange", "fetch"):
                # stone #32 (v1.22): networking is a power;
                # the native subset carries no powers. Refused
                # by name, not faked — the interpreter carries
                # the stone, as it carries the Watch.
                raise NativeError(
                    f"'{name}' (networking, v1.22) is not "
                    f"supported by the native backend — it is "
                    f"a net power, and powers live in the "
                    f"interpreter; run it interpreted")
            if name == "serve":
                # serve (SPEC §9), carried by BUILDABLE item
                # 3a over raw sockets: __b_serve in the
                # runtime makes the interpreter's judgements
                # in its order (parallel, grant, port, handler,
                # limit, budget cap) and seals its receipts.
                def serve_build(cs, nargs=len(args)):
                    a0 = (f"__force_o({cs[0]})" if nargs >= 1
                          else "mk_nothing()")
                    a1 = (f"__force_o({cs[1]})" if nargs >= 2
                          else "mk_nothing()")
                    a2 = (f"__force_o({cs[2]})" if nargs >= 3
                          else "mk_nothing()")
                    extra = "".join(f"__decref({c});"
                                    for c in cs[3:])
                    return ("({ " + extra
                            + f"__b_serve({nargs}, {a0}, {a1}, "
                              f"{a2}); }})")
                if not args:
                    return "__b_serve(0, mk_nothing(), " \
                           "mk_nothing(), mk_nothing())"
                return self._sequenced(args, scope, serve_build)
            if name in ("ws_connect", "ws_send", "ws_receive",
                        "ws_close"):
                # stone #35 (v1.25) channels, carried by
                # BUILDABLE item 3a: the channel is a live
                # handle in the runtime's channel table and
                # the verbs are __b_ws_* — same judgements,
                # same receipts as the interpreter. (The
                # one-shot ws_exchange stays refused by name
                # in the branch above: its receipt data seals
                # wall-clock milliseconds, so no run — compiled
                # or interpreted — can reproduce another's
                # chain; http_fetch stands on the same line.)
                def ws_build(cs, nargs=len(args), name=name):
                    a0 = (f"__force_o({cs[0]})" if nargs >= 1
                          else "mk_nothing()")
                    a1 = (f"__force_o({cs[1]})" if nargs >= 2
                          else "mk_nothing()")
                    extra = "".join(f"__decref({c});"
                                    for c in cs[2:])
                    return ("({ " + extra
                            + f"__b_{name}({nargs}, {a0}, {a1});"
                              " })")
                def ws_build1(cs, nargs=len(args), name=name):
                    a0 = (f"__force_o({cs[0]})" if nargs >= 1
                          else "mk_nothing()")
                    extra = "".join(f"__decref({c});"
                                    for c in cs[1:])
                    return ("({ " + extra
                            + f"__b_{name}({nargs}, {a0}); }})")
                if name == "ws_connect":
                    if not args:
                        return "__b_ws_connect(0, mk_nothing()," \
                               " mk_nothing())"
                    return self._sequenced(args, scope, ws_build)
                if name == "ws_send":
                    if not args:
                        return "__b_ws_send(0, mk_nothing(), " \
                               "mk_nothing())"
                    return self._sequenced(args, scope, ws_build)
                if not args:
                    return f"__b_{name}(0, mk_nothing())"
                return self._sequenced(args, scope, ws_build1)
            if name in ("dom_declare", "dom_on", "dom_fire",
                        "dom_text", "dom_set_text", "dom_value",
                        "dom_set_value", "dom_show", "dom_hide",
                        "dom_add_class", "dom_remove_class",
                        "dom_has_class", "to_number"):
                # stone #31 (v1.21): the frontend lives in a
                # page; the native subset is a pure program
                # with no document to bind. Refused by name,
                # not faked with a stub — the interpreter's
                # stub and the JS bridge are the stone's homes.
                raise NativeError(
                    f"'{name}' (the frontend, v1.21) is not "
                    f"supported by the native backend — a "
                    f"frontend program binds a document, and "
                    f"the native subset has no document; run "
                    f"it interpreted (stub) or compiled to JS "
                    f"(the bridge)")
            if name in ("issue", "transfer"):
                # the ledger verbs (GAP G7) take an optional
                # trailing argument — issue(amount[, to]),
                # transfer(to, amount[, memo])
                lo, hi = (1, 2) if name == "issue" else (2, 3)
                if not lo <= len(args) <= hi:
                    raise NativeError(
                        f"'{name}' takes {lo} or {hi} argument(s), "
                        f"got {len(args)}")
                helper = f"__b_{name}{len(args)}"
                return self._sequenced(
                    args, scope,
                    lambda codes: f"{helper}("
                                  + ", ".join(f"__force_o({c})"
                                              for c in codes) + ")")
            if name in ("deal_expire", "deal_dispute",
                        "deal_resolve"):
                # The Deal's exit (SPEC §21): the native deal
                # book carries the plain deal whole; the exit
                # family is not in the native kernel. Refused
                # by name, never carried — and the native book
                # likewise refuses a ledger holding exit
                # records rather than mis-derive it.
                raise NativeError(
                    f"'{name}' (the Deal's exit, SPEC §21) "
                    f"is not supported by the native backend "
                    f"— refused by name; the interpreter and "
                    f"the JS compiler carry the exit whole")
            if name in ("succession_grant", "succession_claim",
                        "succession_revoke", "succession_contest",
                        "succession_withdraw",
                        "succession_reaffirm",
                        "succession_recover",
                        "succession_status"):
                # Attested succession (SPEC §22): an
                # interpreter-carried family — identity
                # derivation over the whole ledger is not in
                # the native kernel. Refused by name.
                raise NativeError(
                    f"'{name}' (attested succession, SPEC §22) "
                    f"is not supported by the native backend "
                    f"— refused by name; the interpreter "
                    f"carries succession")
            if name in ("identity_revoke", "identity_revoked"):
                # Identity revocation (SPEC §23): an
                # interpreter-carried verb — revocation is
                # judged by derivation over the whole ledger,
                # which is not in the native kernel. Refused
                # by name.
                raise NativeError(
                    f"'{name}' (identity revocation, SPEC §23) "
                    f"is not supported by the native backend "
                    f"— refused by name; the interpreter "
                    f"carries revocation")
            if name == "deal_offer":
                # deal_offer(to, amount[, terms[, expect[,
                # deadline]]]) — the trailing arguments are
                # optional, so the C verb takes the count. A
                # sixth argument is the §21 resolve rule: the
                # native kernel refuses the ruled offer by
                # name rather than drop the rule silently.
                if len(args) == 6:
                    raise NativeError(
                        "'deal_offer' with a resolve rule (the "
                        "sixth argument, SPEC §21) is not "
                        "supported by the native backend — "
                        "refused by name; the interpreter and "
                        "the JS compiler carry ruled offers")
                if not 2 <= len(args) <= 5:
                    raise NativeError(
                        f"'deal_offer' takes 2 to 5 argument(s), "
                        f"got {len(args)}")
                pad = ["mk_nothing()"] * (5 - len(args))
                return self._sequenced(
                    args, scope,
                    lambda codes: "__b_deal_offer("
                    + str(len(args)) + ", "
                    + ", ".join(f"__force_o({c})"
                                for c in codes + pad) + ")")
            if name in ("deal_accept", "deal_deliver",
                        "deal_release", "deal_refund"):
                # the acts take (id[, note])
                if not 1 <= len(args) <= 2:
                    raise NativeError(
                        f"'{name}' takes 1 or 2 argument(s), "
                        f"got {len(args)}")
                pad = ["mk_nothing()"] * (2 - len(args))
                return self._sequenced(
                    args, scope,
                    lambda codes: f"__b_deal_act({cstr(name)}, "
                    + ", ".join(f"__force_o({c})"
                                for c in codes + pad)
                    + f", {1 if len(args) == 2 else 0})")
            if name == "deal_deliver_template":
                if len(args) != 3:
                    raise NativeError(
                        f"'deal_deliver_template' takes 3 "
                        f"argument(s), got {len(args)}")
                return self._sequenced(
                    args, scope,
                    lambda codes: "__b_deal_deliver_template("
                    + ", ".join(f"__force_o({c})"
                                for c in codes) + ")")
            if name in BUILTINS_C:
                helper, arity = BUILTINS_C[name]
                if len(args) != arity:
                    raise NativeError(f"'{name}' takes {arity} "
                                      f"argument(s), got {len(args)}")
                if name == "push" and self._borrowable(args[0]) \
                        and self._borrowable(args[1]):
                    # Borrowed list: __list_push hands the
                    # list's own count back untouched, so the
                    # result takes a fresh one with __own.
                    # Both operands are forced first — a builtin
                    # receives rendered values, never promises.
                    return (f"__own(__list_push("
                            f"__force_keep({self.expr_b(args[0], scope)}), "
                            f"__force_o({self.expr(args[1], scope)})))")
                if name in BUILTINS_C_B and \
                        all(self._borrowable(a) for a in args):
                    arg_s = ", ".join(
                        f"__force_keep({self.expr_b(a, scope)})"
                        for a in args)
                    return f"{BUILTINS_C_B[name]}({arg_s})"
                return self._sequenced(
                    args, scope,
                    lambda codes: f"{helper}("
                                  + ", ".join(f"__force_o({c})"
                                              for c in codes) + ")")
            if name == "nothing":
                # WRITABILITY-006 item 6: calling the absence
                # literal. The interpreter evaluates the callee
                # (the value), then the arguments, then faults
                # 'nothing is not callable' — the value-call
                # machinery carries exactly that, in that order.
                return self._dyn_call(("var", "nothing"), args,
                                      scope)
            if name not in _ERI3_BUILTINS:
                # not a function, not a variable, not any
                # builtin the interpreter knows: the interpreter
                # evaluates the callee name and faults there,
                # before the arguments — the poison carries it
                return f"__undef({cstr(name)})"
            raise NativeError(
                f"call to '{name}' is not supported by the native "
                f"backend (powers, identity, money and commons "
                f"builtins live in the interpreter / JS compiler)")
        if kind == "lazy":
            # Render-on-observation (v1.10), carried by GAP G7
            # for scalar lazy: the deferred expression compiles
            # to a C thunk, and the value helpers force it at
            # the interpreter's observation points. The thunk
            # reads its captures through the global slots, so
            # every name it captures must be a global — a lazy
            # capturing a function local is refused by name,
            # because a native frame's slots die with the frame
            # while a promise may travel past it.
            bad = self._lazy_local_capture(e[1], scope)
            if bad is not None:
                raise NativeError(
                    f"'lazy' capturing the local '{bad}' is not "
                    f"supported by the native backend — a native "
                    f"lazy carries global captures only (a frame's "
                    f"slots die with the frame, a promise may "
                    f"outlive it); run it interpreted")
            self._lazy_seq += 1
            nm = f"__thunk{self._lazy_seq}"
            code = self.expr(e[1], {})
            self._thunks.append(
                f"static Val {nm}(void) {{ return {code}; }}")
            return (f"__lazy_new({nm}, "
                    f"{cstr(unparse(e[1]))})")
        if kind == "shape_make":
            name = e[1]
            if name not in self.shapes:
                raise NativeError(
                    f"shape '{name}' is not declared at the top "
                    f"level of this program")
            if not e[2]:
                return f"__shape_make({cstr(name)}, mk_rec())"
            keys = [k for k, _ in e[2]]
            return self._sequenced(
                [v for _, v in e[2]], scope,
                lambda codes: f"__shape_make({cstr(name)}, "
                              f"__rec_make({len(codes)}, "
                              + ", ".join(
                                  f"{cstr(k)}, {c}"
                                  for k, c in zip(keys, codes))
                              + "))")
        if kind == "parallel":
            return self._parallel_expr(e, scope)
        raise NativeError(f"unsupported expression '{kind}' in the "
                          f"native backend")

    def _dyn_call(self, callee, args, scope):
        """A call whose callee is a VALUE (a variable, an index,
        any computed expression): the interpreter evaluates the
        callee, then the arguments (unforced — a promise may be
        passed as a promise), then dispatches if the value is a
        function and faults '{value} is not callable' if not.
        The generated __callv carries the dispatch."""
        exprs = [callee] + list(args)
        def build(codes):
            if len(codes) > 1:
                return (f"__callv({codes[0]}, {len(codes) - 1}, "
                        f"(Val[]){{" + ", ".join(codes[1:]) + "})")
            return f"__callv({codes[0]}, 0, NULL)"
        return self._sequenced(exprs, scope, build)

    # ---------- parallel (SPEC §13) ----------
    def _parallel_expr(self, e, scope):
        """Compile a parallel block to its own C function, on the
        lazy-thunk pattern: branches ride in a generated function
        over the global slots, under the runtime's buffering and
        partition discipline (__par_begin / __par_branch_* /
        __par_finish in the runtime C). The interpreter itself
        runs branches sequentially in declared order, so
        sequential native codegen IS the semantics — what the
        codegen must reproduce is the merge discipline, not a
        schedule.

        The offence scan comes first and is emitted as a RUNTIME
        judgement at the block's own position (never a compile
        refusal): eri3._parallel_branch_offence names the first
        refused construct in each branch, and the generated code
        dies with the interpreter's exact words before the entry
        receipt seals — case 50's expected head is the bare
        entry-0 hash. Verb classes native cannot compile at all
        (serve, the ws_* family, ...) are exactly the classes the
        scan names, so they take this path; a compilable verb
        reached only through a function called from a branch is
        judged by the runtime guards (__lazy_new, the generated
        function's own nesting guard)."""
        branches = e[1]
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
                    msg = (f"PARALLEL REFUSED: '{name}' cannot run "
                           f"inside branch {i} of a parallel block "
                           f"— {reason}")
                return f"__par_offence({cstr(msg)})"

        def collect_bound(stmts, acc):
            def walk(node):
                if isinstance(node, tuple):
                    if node and node[0] in ("let", "for") \
                            and len(node) > 1 \
                            and isinstance(node[1], str):
                        acc.add(node[1])
                    for x in node:
                        walk(x)
                elif isinstance(node, list):
                    for x in node:
                        walk(x)
            for s in stmts:
                walk(s)

        def collect_vars(node, reads, callees):
            if isinstance(node, tuple):
                if node and node[0] == "call" and len(node) > 1 \
                        and isinstance(node[1], tuple) \
                        and node[1] and node[1][0] == "var":
                    callees.add(node[1][1])
                    for x in node[2:]:
                        collect_vars(x, reads, callees)
                    return
                if node and node[0] == "var" and len(node) == 2:
                    reads.add(node[1])
                    return
                for x in node:
                    collect_vars(x, reads, callees)
            elif isinstance(node, list):
                for x in node:
                    collect_vars(x, reads, callees)

        self._par_seq += 1
        seq = self._par_seq
        nm = f"__par{seq}"
        saved = (self._temps, self._cur_fn, self._atomic_depth,
                 self._par_branch)
        temps_all, blocks = [], []
        try:
            for i, b in enumerate(branches, 1):
                bound = set()
                collect_bound(b, bound)
                reads, callees = set(), set()
                collect_vars(b, reads, callees)
                free = reads - bound - callees - set(self.fns)
                for name in sorted(free):
                    if name not in self.globals:
                        raise NativeError(
                            f"'parallel' branch {i} reads "
                            f"'{name}', which is not a global — "
                            f"native parallel branches carry "
                            f"global captures only (an enclosing "
                            f"function's locals are its frame's, "
                            f"and a branch outlives no frame to "
                            f"read them through); run it "
                            f"interpreted")
                bscope = {n: f"v_{n}" for n in bound}
                label = f"__bend{seq}_{i}"
                self._temps, self._cur_fn = [], None
                self._atomic_depth = 0
                self._par_branch = (label, bscope)
                body = []
                for x in b:
                    body += self.stmt(x, 3, bscope, ("__par", None))
                self._par_branch = None
                temps_all += self._temps
                blk = [f"  {{ /* branch {i} */"]
                for lv in sorted(bound):
                    blk.append(f"    Val v_{lv} = VAL_NOTHING;")
                blk.append("    Val __bres = VAL_NOTHING;")
                blk.append(f"    __par_branch_start({i});")
                blk.append("    __catch_n++;")
                blk.append("    if (setjmp(__catch[__catch_n - 1])"
                           " == 0) {")
                blk += body
                blk.append(f"      {label}: ;")
                blk.append("      __catch_n--;")
                blk.append("      __par_branch_merge();")
                blk.append("      __par_collect(__bres);")
                blk.append("    } else {")
                blk.append("      __catch_n--;")
                blk.append(f"      __par_fault({i});")
                blk.append("    }")
                for lv in sorted(bound):
                    blk.append(f"    __decref(v_{lv});")
                blk.append("  }")
                blocks.append(blk)
        finally:
            (self._temps, self._cur_fn, self._atomic_depth,
             self._par_branch) = saved
        lines = [f"static Val {nm}(void) {{"]
        for t in temps_all:
            lines.append(f"  Val {t} = VAL_NOTHING;")
        lines.append(
            "  if (__par_active) die(\"PARALLEL REFUSED: "
            "'parallel' cannot run inside a branch of a parallel "
            "block — parallel blocks do not nest (the partition "
            "rule is defined one level deep)\");")
        lines.append(f"  __par_begin({len(branches)});")
        for blk in blocks:
            lines += blk
        lines.append(f"  return __par_finish({len(branches)});")
        lines.append("}")
        self._par_fns.append("\n".join(lines))
        return f"{nm}()"

    # ---------- shapes ----------
    def _shape_validator(self, name):
        """One C validator per declared shape, mirroring
        eri3._check_shape statement for statement: extra fields
        first (in the record's insertion order), then per declared
        field — missing, rule, where — with the interpreter's exact
        SHAPE BROKEN messages. A nested shape field re-validates
        and re-tags a plain (or differently-shaped) record, and is
        trusted untouched when it already carries the right tag —
        again the interpreter's rule."""
        fields = self.shapes[name]
        out = [f"static const char *__validate_{name}(Val v) {{",
               "  Rec *r = __as_rec(v);"]
        if fields:
            conds = " && ".join(
                f"strcmp(k, {cstr(f)}) != 0" for f, _, _ in fields)
            out.append("  for (uint32_t i = 0; i < r->len; i++) {")
            out.append("    const char *k = r->keys[i];")
            out.append(f"    if ({conds}) {{")
            out.append("      snprintf(__shape_err, sizeof __shape_err, "
                       + cstr(f"SHAPE BROKEN: {name} has no field "
                              f"called '%s'") + ", k);")
            out.append("      return __shape_err;")
            out.append("    }")
            out.append("  }")
        simple = {"text": "__tag(fv) == T_STR",
                  "number": "__tag(fv) == T_NUM",
                  "cents": "__tag(fv) == T_NUM && __num(fv) >= 0",
                  "count": ("__tag(fv) == T_NUM && "
                            "__num(fv) == floor(__num(fv)) && "
                            "__num(fv) >= 0"),
                  "bool": "__tag(fv) == T_BOOL",
                  "tensor": "__tag(fv) == T_TENSOR",
                  "anything": "1"}
        for fname, rule, where in fields:
            out.append("  { Val fv;")
            out.append(f"    if (!__rec_get(r, {cstr(fname)}, &fv)) {{")
            out.append("      snprintf(__shape_err, sizeof __shape_err, "
                       + cstr(f"SHAPE BROKEN: {name} is missing its "
                              f"'{fname}' field") + ");")
            out.append("      return __shape_err; }")
            if rule != "anything":
                # validation observes a typed field: a lazy
                # value renders here and the record keeps what
                # was rendered (the interpreter's _check_shape)
                out.append(f"    __rec_force_field(r, {cstr(fname)});")
                out.append(f"    __rec_get(r, {cstr(fname)}, &fv);")
            if rule in simple:
                out.append(f"    if (!({simple[rule]})) {{")
                out.append("      snprintf(__shape_err, sizeof "
                           "__shape_err, "
                           + cstr(f"SHAPE BROKEN: {name}.{fname} must "
                                  f"be {rule}, got %s") + ", __fmt(fv));")
                out.append("      return __shape_err; }")
            elif rule in self.shapes:
                out.append("    if (__tag(fv) != T_REC) {")
                out.append("      snprintf(__shape_err, sizeof "
                           "__shape_err, "
                           + cstr(f"SHAPE BROKEN: {name}.{fname} must "
                                  f"be {rule}, got %s") + ", __fmt(fv));")
                out.append("      return __shape_err; }")
                out.append("    { Rec *fr = __as_rec(fv);")
                out.append(f"      if (!(fr->shape && strcmp(fr->shape, "
                           f"{cstr(rule)}) == 0)) {{")
                out.append(f"        const char *e2 = "
                           f"__validate_{rule}(fv);")
                out.append("        if (e2) return e2;")
                out.append(f"        fr->shape = __intern({cstr(rule)});")
                out.append("      } }")
            else:
                out.append("    snprintf(__shape_err, sizeof "
                           "__shape_err, "
                           + cstr(f"SHAPE BROKEN: unknown rule '{rule}' "
                                  f"for {name}.{fname}") + ");")
                out.append("    return __shape_err;")
            if where is not None:
                w = self.expr(where, {fname: "fv"})
                out.append(f"    if (!__truthyc({w})) {{")
                out.append("      snprintf(__shape_err, sizeof "
                           "__shape_err, "
                           + cstr(f"SHAPE BROKEN: {name}.{fname} "
                                  f"failed its where rule, got %s")
                           + ", __fmt(fv));")
                out.append("      return __shape_err; }")
            out.append("  }")
        out.append("  return NULL;")
        out.append("}")
        return out

    def _shape_runtime(self):
        lines = []
        for name in self.shapes:
            lines.append(f"static const char *__validate_{name}(Val v);")
        lines.append("")
        for name in self.shapes:
            lines += self._shape_validator(name)
            lines.append("")
        lines.append("static const char *__validate_by_name"
                     "(const char *name, Val v) {")
        for name in self.shapes:
            lines.append(f"  if (strcmp(name, {cstr(name)}) == 0) "
                         f"return __validate_{name}(v);")
        lines.append("  snprintf(__shape_err, sizeof __shape_err, "
                     "\"SHAPE BROKEN: '%s' is not a declared shape\", "
                     "name);")
        lines.append("  return __shape_err;")
        lines.append("}")
        lines.append("static void __eri_init_shapes(void) "
                     "{ __validate_hook = __validate_by_name; }")
        return lines

    # ---------- vow helpers ----------
    def _vow_fail_lines(self, ind, fn_name, which, vow_expr, scope,
                        result_expr=None):
        pad = "  " * ind
        params = self.fns[fn_name][2] if fn_name else []
        lines = []
        if which == "requires":
            # snprintf the interpreter's exact message into a buffer
            fmt_parts = []
            arg_parts = []
            msg = (f"VOW BROKEN in {fn_name}(): requires failed — "
                   f"({unparse(vow_expr)}) with ")
            fmt_parts.append(msg + ", ".join(f"{p}=%s" for p in params))
            for p in params:
                arg_parts.append(f"__fmt(v_{p})")
            lines.append(f"{pad}{{ char __m[4096];")
            lines.append(f"{pad}  snprintf(__m, sizeof __m, "
                         f"{cstr(''.join(fmt_parts))}"
                         + (", " + ", ".join(arg_parts) if arg_parts else "")
                         + ");")
            lines.append(f"{pad}  die(__m); }}")
        else:  # ensures
            msg = (f"VOW BROKEN in {fn_name}(): ensures failed — "
                   f"({unparse(vow_expr)}) with result=%s")
            lines.append(f"{pad}{{ char __m[4096];")
            lines.append(f"{pad}  snprintf(__m, sizeof __m, "
                         f"{cstr(msg)}, __fmt({result_expr}));")
            lines.append(f"{pad}  die(__m); }}")
        return lines

    # ---------- statements ----------
    def stmt(self, s, ind, scope, fn_ctx):
        pad = "  " * ind
        kind = s[0]
        out = []
        if kind == "let":
            target = self._target(s[1], scope, fn_ctx)
            tmp = self._fresh("a")
            # Evaluate the new value fully, THEN release the old
            # one: `x = f(x)` must read the old x before its count
            # is dropped.
            out.append(f"{pad}{{ Val {tmp} = {self.expr(s[2], scope)}; "
                       f"__decref({target}); {target} = {tmp}; }}")
        elif kind == "settarget":
            t = s[1]
            if t[0] == "var" and self._par_branch is not None \
                    and t[1] not in scope:
                # BranchEnv.assign, the interpreter's rule: a
                # branch may assign only names it bound itself;
                # assigning to an enclosing name faults at the
                # assignment, after the value is evaluated.
                tmp = self._fresh("a")
                msg = (f"PARALLEL REFUSED: a branch assigns to "
                       f"'{t[1]}', which belongs to the enclosing "
                       f"scope — branches are isolated: keep "
                       f"writes branch-local with 'let' and return "
                       f"the result (results are collected in "
                       f"declared branch order)")
                out.append(f"{pad}{{ Val {tmp} = "
                           f"{self.expr(s[2], scope)}; "
                           f"__decref({tmp}); die({cstr(msg)}); }}")
                return out
            if t[0] == "var":
                target = self._target(t[1], scope, fn_ctx)
                tmp = self._fresh("a")
                out.append(f"{pad}{{ Val {tmp} = {self.expr(s[2], scope)}; "
                           f"__decref({target}); {target} = {tmp}; }}")
            elif t[0] == "index":
                if self._borrowable(t[1]) \
                        and self._borrowable(t[2]) \
                        and self._borrowable(s[2]) \
                        and self._is_num(t[2], scope):
                    out.append(
                        f"{pad}__lsetindex_b("
                        f"{self.expr_b(t[1], scope)}, "
                        f"{self._dexpr(t[2], scope)}, "
                        f"{self.expr_b(t[2], scope)}, "
                        f"{self.expr(s[2], scope)});")
                elif self._borrowable(t[1]) \
                        and self._borrowable(t[2]) \
                        and self._borrowable(s[2]):
                    out.append(
                        f"{pad}__setindex_b("
                        f"{self.expr_b(t[1], scope)}, "
                        f"{self.expr_b(t[2], scope)}, "
                        f"{self.expr(s[2], scope)});")
                else:
                    # the interpreter evaluates the value first,
                    # then the container, then the index — the
                    # temps land in that order
                    code = self._sequenced(
                        [s[2], t[1], t[2]], scope,
                        lambda codes: f"__setindex({codes[1]}, "
                                      f"{codes[2]}, {codes[0]})")
                    out.append(f"{pad}{code};")
            else:
                raise NativeError(f"unsupported assignment target "
                                  f"'{t[0]}'")
        elif kind == "print":
            if self._borrowable(s[1]):
                out.append(f"{pad}__print_b("
                           f"{self.expr_b(s[1], scope)});")
            else:
                out.append(f"{pad}__print({self.expr(s[1], scope)});")
        elif kind == "check":
            out.append(f"{pad}if (!{self._cond(s[1], scope)}) "
                       f"die({cstr('CHECK FAILED: (' + unparse(s[1]) + ')')});")
        elif kind == "example":
            pass  # inert in a normal run; native v1 has no check mode
        elif kind == "grant":
            # Grants are runtime state (GAP G7): a top-level
            # grant registers its caps where it stands; a grant
            # anywhere else — a function, a block, an example —
            # faults GRANT BROKEN when reached, the interpreter's
            # depth rule in its own words. (Example bodies are
            # never emitted, as in a normal interpreter run.)
            if fn_ctx is None and ind == 1:
                for cap in s[1]:
                    out.append(f"{pad}__grant_add({cstr(cap)});")
            else:
                out.append(
                    f"{pad}die({cstr("GRANT BROKEN: 'grant' belongs at the top level of the program — a grant buried in a function, a block or an example grants nothing (the checker faults this before the run)")});")
        elif kind == "return":
            if self._par_branch is not None:
                # A branch's return is the branch's VALUE (the
                # interpreter's _eval_parallel catches the
                # ReturnSignal itself): store it and jump to the
                # branch's merge point, dropping any atomic catch
                # frames the branch opened, as a function return
                # drops them.
                label, _bs = self._par_branch
                v = (self.expr(s[1], scope) if s[1] is not None
                     else "mk_nothing()")
                drop = ""
                if self._atomic_depth:
                    drop = (f" __catch_n -= {self._atomic_depth};"
                            f" __atomic_drop({self._atomic_depth});")
                out.append(f"{pad}{{ __bres = {v};{drop} "
                           f"goto {label}; }}")
                return out
            if fn_ctx is None:
                raise NativeError("return at the top level is not "
                                  "supported by the native backend")
            name, ens = fn_ctx
            # Move on return: a plain local returned by name hands
            # its slot's count to __result directly — the epilogue
            # would release that count on the very next step, so
            # the own/decref pair around it is pure waste. Sound
            # unconditionally (nothing after a return reads the
            # slot but the epilogue), except when the ensures
            # expression still reads the variable by name: then
            # the slot must keep its value until the vow is
            # checked, and the counted path stands.
            slot = None
            if s[1] is not None and s[1][0] == "var" \
                    and s[1][1] in scope \
                    and (ens is None
                         or self._var_uses(ens, s[1][1])[0] == 0):
                slot = scope[s[1][1]]
            v = slot if slot is not None else (
                self.expr(s[1], scope) if s[1] is not None
                else "mk_nothing()")
            zero = f" {slot} = VAL_NOTHING;" if slot else ""
            # A return leaving atomic blocks drops their catch
            # and snapshot frames first — no rollback, no
            # receipt, the interpreter's rule — so no later
            # fault can land in a frame whose block is gone.
            drop = ""
            if self._atomic_depth:
                drop = (f" __catch_n -= {self._atomic_depth};"
                        f" __atomic_drop({self._atomic_depth});")
            # Every return funnels through the function's single
            # epilogue, which releases the frame's counts; __result
            # carries the one count that leaves with the caller.
            if ens is None:
                out.append(f"{pad}{{ __result = {v};{zero}{drop} "
                           f"goto __epi; }}")
            else:
                out.append(f"{pad}{{ __result = {v};{zero}{drop}")
                ens_js = self.expr(ens, {**scope, "result": "__result"})
                out.append(f"{pad}  if (!__truthyc({ens_js}))")
                out += self._vow_fail_lines(ind + 2, name, "ensures", ens,
                                            scope, "__result")
                out.append(f"{pad}  __eri_receipt(\"vow\", "
                           f"{cstr(name + ' ensures held')});")
                out.append(f"{pad}  goto __epi; }}")
        elif kind == "if":
            out.append(f"{pad}if ({self._cond(s[1], scope)}) {{")
            for x in s[2]:
                out += self.stmt(x, ind + 1, scope, fn_ctx)
            if s[3] is not None:
                out.append(f"{pad}}} else {{")
                for x in s[3]:
                    out += self.stmt(x, ind + 1, scope, fn_ctx)
            out.append(f"{pad}}}")
        elif kind == "break":
            # WRITABILITY-006 item 1: the native loops are C
            # loops (while / for with the advance in the header),
            # so loop control is the C statement itself — a
            # continue in the for form still runs the header's
            # advance, the interpreter's next turn.
            out.append(f"{pad}break;")
        elif kind == "continue":
            out.append(f"{pad}continue;")
        elif kind == "while":
            out.append(f"{pad}while ({self._cond(s[1], scope)}) {{")
            for x in s[2]:
                out += self.stmt(x, ind + 1, scope, fn_ctx)
            out.append(f"{pad}}}")
        elif kind == "for":
            seq = self._fresh("seq")
            idx = self._fresh("i")
            target = self._target(s[1], scope, fn_ctx)
            # Borrowed element binding (memory-gap 2). The owned
            # binding pays an incref/decref pair on the element per
            # iteration; the borrowed binding pays none — the
            # element's slot in its container is assigned straight
            # into the loop variable. That is sound only under a
            # static proof, every clause checked over the AST:
            #   * the variable is a true function local (callees
            #     cannot name it, so nothing else can release or
            #     rebind the slot mid-body);
            #   * it is never assigned inside the body — a nested
            #     loop over the same name counts as an assignment;
            #   * the body contains no return (a return runs the
            #     epilogue, which would release the borrowed
            #     element as if the slot owned it);
            #   * the variable is neither read nor written anywhere
            #     else in the function — not in this loop's own
            #     sequence expression, not in the vows, not after
            #     the loop — so the nothing the slot holds before
            #     the loop and after it is unobservable.
            # During the body the element is kept alive by its
            # container, whose count the sequence temp (or the
            # sequence variable's own slot) holds for the loop's
            # whole life; every read of the variable inside the
            # body takes its own __own count exactly as before.
            borrow_elem = False
            if fn_ctx is not None and s[1] in scope \
                    and self._cur_fn is not None:
                fn = self._cur_fn
                _, body_writes = self._var_uses(s[3], s[1])
                seq_reads, _ = self._var_uses(s[2], s[1])
                o_reads = o_writes = 0
                for part in (fn[3], fn[4], fn[5]):
                    r, w = self._var_uses(part, s[1], skip=s)
                    o_reads += r
                    o_writes += w
                borrow_elem = (body_writes == 0 and seq_reads == 0
                               and o_reads == 0 and o_writes == 0
                               and not self._has_return(s[3]))
            # A borrowed sequence: iterate the variable's slot
            # directly instead of capturing it into a temp. Sound
            # when the body never assigns that variable — and,
            # for a global (whose slot program calls CAN assign),
            # when the body makes no program calls at all: a
            # callee rebinding the global would otherwise change
            # what the loop iterates, where the captured temp
            # observes the original object, as the interpreter
            # does.
            borrow_seq = False
            seqref = seq
            if s[2][0] == "var" and s[2][1] != s[1] \
                    and self._var_uses(s[3], s[2][1])[1] == 0 \
                    and (s[2][1] in scope
                         or not self._has_user_call(s[3])):
                borrow_seq = True
                seqref = self.expr_b(s[2], scope)
            if borrow_elem:
                out.append(f"{pad}__decref({target}); "
                           f"{target} = VAL_NOTHING;")
            if borrow_seq:
                # Iterating is an observation: the sequence is
                # rendered into a forced temp the loop reads —
                # a no-op pair of counts for any non-lazy value.
                seqf = self._fresh("seqf")
                if self._temps is not None:
                    self._temps.append(seqf)
                out.append(f"{pad}{seqf} = "
                           f"__force_o(__own({seqref}));")
                out.append(f"{pad}{seqf} = __for_seq({seqf});")
                out.append(f"{pad}__for_check({seqf});")
                seqref = seqf
            else:
                if self._temps is not None:
                    self._temps.append(seq)
                # The sequence temp is declared at the function's
                # head (registered in _temps): the loop releases
                # it when it ends and resets it to nothing, and
                # the epilogue releases it again — a no-op by
                # then — so a return from inside the body cannot
                # strand the list's count.
                out.append(f"{pad}{seq} = {self.expr(s[2], scope)};")
                out.append(f"{pad}{seq} = __force_o({seq});")
                out.append(f"{pad}{seq} = __for_seq({seq});")
                out.append(f"{pad}__for_check({seq});")
            out.append(f"{pad}for (size_t {idx} = 0; "
                       f"{idx} < __list_len({seqref}); {idx}++) {{")
            if borrow_elem:
                out.append(f"{pad}  {target} = "
                           f"__for_item({seqref}, {idx});")
            else:
                out.append(f"{pad}  {{ Val __e = "
                           f"__own(__for_item({seqref}, {idx})); "
                           f"__decref({target}); {target} = __e; }}")
            for x in s[3]:
                out += self.stmt(x, ind + 2, scope, fn_ctx)
            out.append(f"{pad}}}")
            if borrow_elem:
                out.append(f"{pad}{target} = VAL_NOTHING;")
            if borrow_seq:
                out.append(f"{pad}__decref({seqref}); "
                           f"{seqref} = VAL_NOTHING;")
            else:
                out.append(f"{pad}__decref({seq}); "
                           f"{seq} = VAL_NOTHING;")
        elif kind == "expr":
            e1 = s[1]
            if e1[0] == "call" and e1[1][0] == "var" \
                    and e1[1][1] == "push" and "push" not in self.fns \
                    and len(e1[2]) == 2 \
                    and self._borrowable(e1[2][0]) \
                    and self._borrowable(e1[2][1]):
                # Statement-position push on a borrowed list: the
                # result (the list itself) is discarded, so the
                # own/decref pair around the call is pure waste.
                # (A value that can act goes through the general
                # path, which sequences the list read before it.)
                out.append(f"{pad}__list_push_s("
                           f"__force_keep({self.expr_b(e1[2][0], scope)}), "
                           f"__force_o({self.expr(e1[2][1], scope)}));")
            else:
                # A discarded result releases its count here.
                out.append(f"{pad}__decref({self.expr(s[1], scope)});")
        elif kind == "fn":
            pass  # hoisted: emitted as C functions, not inline
        elif kind == "shape":
            pass  # hoisted: validators are generated, not inline
        elif kind == "retain":
            # Testimony retention (the Rollback stone, v1.23):
            # segmentation is born only in a SERVING run (eri3
            # _dump_receipts: "a run that never serves keeps the
            # legacy form byte-for-byte, rule or no rule"). The
            # rule JUDGEMENT is compiled in whole — literal or
            # computed — at the statement's exact position, in
            # the shared words (eri3._retain_rule via
            # __b_retain); a serve reached with a rule in force
            # is refused by name in __b_serve (item 3a).
            code = self._sequenced(
                [s[1], s[2]], scope,
                lambda codes: f"__b_retain({codes[0]}, {codes[1]})")
            out.append(f"{pad}{code};")
        elif kind == "atomic":
            # All-or-nothing over the state native powers can
            # touch (GAP G7): the block runs under a catch
            # frame; a fault inside rolls the frame back (budget
            # charges restored, written files restored, ledger /
            # commons publications un-written), seals the
            # rollback receipt and re-raises; clean completion
            # seals 'committed'. A `return` leaving the block
            # seals nothing and undoes nothing — the return
            # codegen drops the frames (see 'return').
            out.append(f"{pad}__atomic_begin();")
            out.append(f"{pad}if (setjmp(__catch[__catch_n - 1]) == 0) {{")
            self._atomic_depth += 1
            for x in s[1]:
                out += self.stmt(x, ind + 1, scope, fn_ctx)
            self._atomic_depth -= 1
            out.append(f"{pad}  __atomic_commit();")
            out.append(f"{pad}}} else {{")
            out.append(f"{pad}  __atomic_rollback();")
            out.append(f"{pad}  die(__fault_msg);")
            out.append(f"{pad}}}")
        elif kind == "budget":
            # `budget tensor` (v1.13) bounds tensor elements,
            # charged before each allocation, by its own path.
            # Budgets on powers (GAP G7) are the interpreter's
            # _spend, declared here and charged by the powers.
            if s[1] == "tensor":
                out.append(f"{pad}__tensor_set_budget("
                           f"{self.expr(s[2], scope)});")
            else:
                out.append(f"{pad}__budget_declare({cstr(s[1])}, "
                           f"{self.expr(s[2], scope)});")
        elif kind == "module":
            # An imported module (BETTER W1a; eri3's expansion
            # has already renamed and inlined it): its
            # definitions enter at the import point — fn/shape
            # defs are hoisted like the program's own — and its
            # examples RUN there, unconditionally, exactly as in
            # the interpreter and the JS compiler, so the vow
            # receipts they seal agree entry for entry. An
            # example fault is wrapped in MODULE REFUSED, in the
            # interpreter's words, by a catch frame.
            for d in s[3]:
                if d[0] not in ("fn", "shape"):
                    out += self.stmt(d, ind, scope, fn_ctx)
            if s[4]:
                _mod_detail = (
                    f"module '{s[2]}' imported: its {len(s[4])} "
                    f"example(s) execute at import under the "
                    f"importing program's grants")
                out.append(f"{pad}__eri_receipt(\"module\", "
                           f"{cstr(_mod_detail)});")
            for e in s[4]:
                out.append(f"{pad}__catch_n++;")
                out.append(f"{pad}if (setjmp(__catch[__catch_n - 1])"
                           f" == 0) {{")
                for x in e[2]:
                    out += self.stmt(x, ind + 1, scope, fn_ctx)
                out.append(f"{pad}  __catch_n--;")
                out.append(f"{pad}}} else {{")
                out.append(f"{pad}  __catch_n--;")
                out.append(f"{pad}  __module_fail({cstr(s[2])}, "
                           f"{cstr(e[1])});")
                out.append(f"{pad}}}")
        elif kind == "hand":
            # The testified hand's policy declarations (SPEC
            # §15; carried by BUILDABLE item 3b): runtime state
            # at the top level, judged exactly as eri3 judges
            # them — a declaration inside a parallel branch is
            # PARALLEL REFUSED, a buried one HAND REFUSED, both
            # at the statement's own position.
            if self._par_branch is not None:
                out.append(
                    f"{pad}die({cstr("PARALLEL REFUSED: 'hand' policy cannot be declared inside a branch")});")
            elif fn_ctx is None and ind == 1:
                out.append(f"{pad}__hand_declare({cstr(s[1])}, "
                           f"{self.expr(s[2], scope)});")
            else:
                out.append(
                    f"{pad}die({cstr("HAND REFUSED: a 'hand' policy declaration belongs at the top level of the program — a policy buried in a function, a block or an example declares nothing")});")
        elif kind == "session":
            # Testified sessions (SPEC §20) are not carried by
            # the native backend: the declaration dies by name
            # at its own position, whatever its position is.
            out.append(
                f"{pad}die({cstr("SESSION REFUSED: 'session' policy declarations (testified sessions, SPEC §20) are not carried by the native backend — the native kernel holds the one-shot spawn primitive only; the interpreter carries sessions")});")
        elif kind in REFUSED_STMTS:
            raise NativeError(f"'{kind}' is not supported by the "
                              f"native backend in v1")
        else:
            raise NativeError(f"unsupported statement '{kind}' in the "
                              f"native backend")
        return out

    # ---------- whole program ----------
    def _collect_std_origin(self, stmts):
        """Record, for every function defined by a module node,
        the module's spec, keyed by the fn tuple's identity. The
        native ports (STD_NATIVE_PORTS) apply only when the fn
        being emitted IS the stdlib's own tuple."""
        for s in stmts or []:
            if not isinstance(s, tuple) or not s:
                continue
            if s[0] == "module":
                for d in s[3]:
                    if isinstance(d, tuple) and d and d[0] == "fn":
                        self._std_origin[id(d)] = s[2]
                self._collect_std_origin(s[3])
                self._collect_std_origin(s[4])
            else:
                for part in s[1:]:
                    if (isinstance(part, list) and part
                            and isinstance(part[0], tuple)):
                        self._collect_std_origin(part)

    def _std_fastpath(self, name, fn, params, ens):
        """The std/text + std/regex native ports (POLISH WS1). If
        this function is a stdlib function with a port and it has
        no ensures block (a port returns through the epilogue
        directly, so ensures must stay the compiled body's),
        emit a tag-guarded jump to the C port at the head of the
        body — after the requires check, which stays the Eri one.
        Any argument outside its guard falls through to the
        compiled Eri body emitted below it."""
        if ens is not None:
            return None
        spec = self._std_origin.get(id(fn))
        if spec is None:
            return None
        ent = STD_NATIVE_PORTS.get((spec, name))
        if ent is None:
            return None
        if spec == "std/json" and not _std_json_port_admitted():
            # The port transcribes one exact std/json.ola
            # (see the gate above); the source being compiled
            # is not that source, so the compiled Eri body —
            # the current semantics — is the only route
            return None
        csym, guards = ent
        if len(guards) != len(params):
            return None
        conds = []
        for p, g in zip(params, guards):
            v = f"v_{p}"
            if g == "a":
                # any value: the port walks every tag itself
                # (std/json's emit) — no condition to add
                continue
            if g == "s":
                conds.append(f"__tag({v}) == T_STR")
            elif g == "n":
                conds.append(f"__isnum({v})")
            elif g == "i0":
                conds.append(
                    f"__isnum({v}) && __asnum({v}) >= 0 && "
                    f"__asnum({v}) <= 9007199254740991.0 && "
                    f"__asnum({v}) == (double)(int64_t)__asnum({v})")
            elif g == "i":
                conds.append(
                    f"__isnum({v}) && "
                    f"__asnum({v}) >= -9007199254740991.0 && "
                    f"__asnum({v}) <= 9007199254740991.0 && "
                    f"__asnum({v}) == (double)(int64_t)__asnum({v})")
        args = ", ".join(f"v_{p}" for p in params)
        self._std_used.add(csym)
        if not conds:
            # every guard was "a" (any value): the jump is
            # unconditional — the port walks all tags itself
            return [f"  {{ __result = {csym}({args}); "
                    f"goto __epi; }}"]
        return [f"  if ({' && '.join(conds)}) "
                f"{{ __result = {csym}({args}); goto __epi; }}"]

    def compile(self):
        _bigint_range_check(self.program)
        # Phase 1 — emit every body into buffers. Code generation
        # discovers the program's string literals as it goes (each
        # becomes a const value that must be declared before the
        # functions), so the file is assembled only once every
        # body exists.
        fn_defs = {}
        for name, fn in self.fns.items():
            _, _, params, req, ens, body = fn
            locals_ = self._fn_locals(fn)
            scope = {n: f"v_{n}" for n in locals_}
            sig = ", ".join(f"Val v_{p}" for p in params) or "void"
            self._temps = []
            self._cur_fn = fn
            buf = []
            if req is not None:
                req_c = self.expr(req, scope)
                buf.append(f"  if (!__truthyc({req_c}))")
                buf += self._vow_fail_lines(2, name, "requires", req,
                                            scope)
                buf.append(f"  __eri_receipt(\"vow\", "
                           f"{cstr(name + ' requires held')});")
            fast = self._std_fastpath(name, fn, params, ens)
            if fast:
                buf += fast
            for x in body:
                buf += self.stmt(x, 1, scope, (name, ens))
            if ens is not None:
                ens_c = self.expr(ens, {**scope, "result": "__result"})
                buf.append(f"  if (!__truthyc({ens_c}))")
                buf += self._vow_fail_lines(2, name, "ensures", ens,
                                            scope, "__result")
                buf.append(f"  __eri_receipt(\"vow\", "
                           f"{cstr(name + ' ensures held')});")
            temps, self._temps = self._temps, None
            self._cur_fn = None
            fl = [f"static Val fn_{name}({sig}) {{"]
            declared = sorted(locals_ - set(params))
            for lv in declared:
                fl.append(f"  Val v_{lv} = mk_nothing();")
            fl.append("  Val __result = mk_nothing();")
            for t in temps:
                fl.append(f"  Val {t} = VAL_NOTHING;")
            fl.append("  __enter_call();")
            fl += buf
            fl.append("__epi:")
            fl.append("  __exit_call();")
            for lv in sorted(locals_):
                fl.append(f"  __decref(v_{lv});")
            for t in temps:
                fl.append(f"  __decref({t});")
            fl.append("  return __result;")
            fl.append("}")
            fl.append("")
            fn_defs[name] = fl
        # Shape validators are generated code too (their where
        # rules can name string literals): emit them in phase 1.
        shape_lines = self._shape_runtime() if self.shapes else []
        # main — same buffering, for the sequence temps; globals
        # are never released (the process ends with them).
        self._temps = []
        buf = []
        top_scope = {}
        for s in self.program:
            if s[0] == "fn":
                continue
            buf += self.stmt(s, 1, top_scope, None)
        main_temps, self._temps = self._temps, None
        # Phase 2 — assemble the file. (__ERI_PYVER__: the
        # native serve's 501 page carries the host library's
        # Server line, which names the Python erin runs under
        # — the same line the interpreter's server sends.)
        lines = [RUNTIME_C.replace(
            "__ERI_PYVER__", sys.version.split()[0])]
        # variadic makers used by list/record literals
        lines.append(r'''
#include <stdarg.h>
static Val __list_make(int n, ...) {
  Val r = mk_list();
  va_list ap; va_start(ap, n);
  for (int i = 0; i < n; i++) __push_o(r, va_arg(ap, Val));
  va_end(ap);
  return r;
}
static Val __rec_make(int n, ...) {
  Val r = __rec_with_cap((uint32_t)n);
  va_list ap; va_start(ap, n);
  for (int i = 0; i < n; i++) {
    const char *k = va_arg(ap, const char *);
    Val v = va_arg(ap, Val);
    __rec_set_cstr(r, k, v);
  }
  va_end(ap);
  return r;
}
''')
        if self._std_used:
            lines.append(STD_NATIVE_C)
        if "__std_json_parse" in self._std_used or \
                "__std_json_parse_lenient" in self._std_used or \
                "__std_json_try_parse" in self._std_used or \
                "__std_json_emit" in self._std_used:
            lines.append(STD_JSON_C)
        for g in sorted(self.globals):
            lines.append(f"static Val g_{g} = VAL_NOTHING;")
        if self._lits:
            for nm in self._lits.values():
                lines.append(f"static Val {nm};")
            lines.append("static void __eri_init_literals(void) {")
            for s, nm in self._lits.items():
                lines.append(f"  {nm} = __str_const({cstr(s)}, "
                             f"{len(s.encode('utf-8'))});")
            lines.append("}")
        # prototypes
        for name, fn in self.fns.items():
            params = ", ".join(f"Val v_{p}" for p in fn[2]) or "void"
            lines.append(f"static Val fn_{name}({params});")
        lines.append("")
        # lazy thunks (GAP G7): plain functions over the global
        # slots, registered while the bodies were emitted
        lines += self._thunks
        if self._thunks:
            lines.append("")
        if self.shapes:
            # After the globals and function prototypes: a where
            # rule may read a global or call a program function.
            lines += shape_lines
            lines.append("")
        for name in self.fns:
            lines += fn_defs[name]
        # first-class function values (BETTER W1a): the immortal
        # FnObj table and the dynamic-call dispatcher. The
        # forward declarations stand with the runtime; the
        # definitions land here, after the functions they call
        # (whose prototypes stand above every body anyway).
        lines.append("static FnObj __fnobjs[] = {")
        for name, idx in self._fn_index.items():
            lines.append(
                f"  {{RC_SATURATED, {idx}, {cstr(name)}, "
                f"{len(self.fns[name][2])}}},")
        lines.append("};")
        lines.append("static Val __fn_value(int idx) {")
        lines.append("  return mk_ptr(TG_FUNC, &__fnobjs[idx]);")
        lines.append("}")
        lines.append("static Val __callv(Val f, int argc, "
                     "Val *argv) {")
        lines.append("  if (__tag(f) != T_FUNC) {")
        lines.append("    SB __m = {0};")
        lines.append("    sb_put(&__m, __fmt(f));")
        lines.append("    sb_put(&__m, \" is not callable\");")
        lines.append("    die(__m.buf);")
        lines.append("  }")
        lines.append("  FnObj *__o = (FnObj *)__ptr(f);")
        lines.append("  Val __r = VAL_NOTHING;")
        lines.append("  switch (__o->idx) {")
        for name, fn in self.fns.items():
            idx = self._fn_index[name]
            arity = len(fn[2])
            call = (f"fn_{name}("
                    + ", ".join(f"argv[{j}]" for j in range(arity))
                    + ")")
            lines.append(f"    case {idx}:")
            lines.append(
                f"      if (argc != {arity}) {{ char __b[4400]; "
                f"snprintf(__b, sizeof __b, "
                f"{cstr(name + '() takes ' + str(arity) + ' arguments, got %d')}, "
                f"argc); die(__b); }}")
            lines.append(f"      __r = {call}; break;")
        lines.append("    default: die(\"internal: bad function "
                     "value\");")
        lines.append("  }")
        lines.append("  __decref(f);")
        lines.append("  return __r;")
        lines.append("}")
        lines.append("")
        # generated parallel functions (SPEC §13): emitted after
        # the program's own functions, whose prototypes and the
        # globals they read stand above
        for pf in self._par_fns:
            lines.append(pf)
            lines.append("")
        _tpl = ""
        if getattr(self, "src", None) is not None:
            # REPAIR-001 bindings: dependency digests are
            # compile-time facts and seal here; the argument
            # commitment seals uncommitted (live=False) — the
            # native backend refuses program_args by name, so
            # a native invocation carries no program-argument
            # channel to commit to — and the runtime string is
            # static. Native chains stand PARTIALLY BOUND,
            # naming arguments as the uncommitted component;
            # the output entry IS sealed (see __seal_output).
            _tpl = _authority_leg_template(
                self.src, self.program,
                getattr(self, "base_dir", "."), "native",
                live=False)
        lines.append("static const char *__genesis_template(void) "
                     "{ return " + cstr(_tpl) + "; }")
        lines.append("int main(int argc, char **argv) {")
        if self._lits:
            lines.append("  __eri_init_literals();")
        lines.append("  __receipts_init(argc, argv);")
        if self.shapes:
            lines.append("  __eri_init_shapes();")
        for t in main_temps:
            lines.append(f"  Val {t} = VAL_NOTHING;")
        lines += buf
        lines.append("  __receipts_finish();")
        lines.append("  return 0;")
        lines.append("}")
        return "\n".join(lines) + "\n"


def main():
    args = sys.argv[1:]
    out_path = None
    cc = os.environ.get("CC", "cc")
    if "-o" in args:
        i = args.index("-o")
        out_path = args[i + 1]
        args = args[:i] + args[i + 2:]
    if "--cc" in args:
        i = args.index("--cc")
        cc = args[i + 1]
        args = args[:i] + args[i + 2:]
    if not args:
        print("usage: erin.py <file.ola> [-o <out>] [--cc <compiler>]")
        return 1
    src_path = args[0]
    try:
        with open(src_path) as f:
            src = f.read()
    except OSError as e:
        print(f"erin: cannot read {src_path}: {e.strerror or e}",
              file=sys.stderr)
        return 1
    try:
        # the interpreter's own parse: module shapes collected,
        # imports expanded (renamed, dependencies first, loaded
        # once) before codegen ever sees the program
        program = parse_program_source(
            src, os.path.dirname(os.path.abspath(src_path)))
        gen = CGen(program)
        gen.src = src
        gen.base_dir = os.path.dirname(os.path.abspath(src_path))
        c_src = gen.compile()
    except NativeError as e:
        print(f"erin: REFUSED: {e}", file=sys.stderr)
        return 1
    except OlaError as e:
        # a syntax fault from the shared parser: refused by name
        # at compile time, never a host traceback (SPEC SS3)
        print(f"erin: REFUSED: {e}", file=sys.stderr)
        return 1
    # Bake this installation's identity path (eriid's location) as
    # the native binary's default; OLA_IDENTITY overrides at runtime.
    id_default = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        ".ola", "identity.json")
    c_src = c_src.replace("__OLA_IDENTITY_DEFAULT__", id_default)
    # The signed-record stores likewise default to the
    # interpreter's own directories; OLA_COMMONS / OLA_LEDGER
    # override at runtime.
    here = os.path.dirname(os.path.abspath(__file__))
    c_src = c_src.replace("__OLA_COMMONS_DEFAULT__",
                          os.path.join(here, "commons"))
    c_src = c_src.replace("__OLA_LEDGER_DEFAULT__",
                          os.path.join(here, "ledger"))
    c_src = c_src.replace("__OLA_FRAGMENTS_DEFAULT__",
                          os.path.join(here, "fragments"))
    if out_path is None:
        out_path = (src_path[:-4] if src_path.endswith(".ola")
                    else src_path + ".native")
    c_path = out_path + ".c"
    with open(c_path, "w") as f:
        f.write(c_src)
    # -ffp-contract=off (tensor stone, v1.13): a fused
    # multiply-add rounds matmul/dot differently than the
    # interpreter and JS do, which would break receipt-digest
    # parity across backends. The flag costs the scalar tasks
    # nothing measurable and keeps every backend's arithmetic
    # bit-identical.
    # matmul_fast's BLAS path (stone #30): probe once, here at
    # build time, for a linkable system BLAS — first the dev
    # symlink name (-lblas), then the versioned runtime
    # library. The probe program CALLS dgemm_, so a library
    # that exists but does not export the symbol does not
    # pass. A program that never calls matmul_fast skips the
    # probe and builds exactly as before; a probe that finds
    # nothing leaves __OLA_BLAS undefined and the native
    # matmul_fast runs the reference loop, its receipt saying
    # 'path reference'.
    blas_link = []
    if "matmul_fast" in src:
        import tempfile
        probe_src = (
            "extern void dgemm_(const char *, const char *, "
            "const int *, const int *, const int *, "
            "const double *, const double *, const int *, "
            "const double *, const int *, const double *, "
            "double *, const int *);\n"
            "int main(void) { char n = 'N'; int one = 1; "
            "double a = 1.0, z = 0.0, out = 0.0; "
            "dgemm_(&n, &n, &one, &one, &one, &a, &a, &one, "
            "&a, &one, &z, &out, &one); "
            "return (int)out - 1; }\n")
        with tempfile.TemporaryDirectory() as td:
            pc = os.path.join(td, "probe.c")
            po = os.path.join(td, "probe")
            with open(pc, "w") as f:
                f.write(probe_src)
            for cand in (["-lblas"],
                         ["/lib/x86_64-linux-gnu/libblas.so.3"]):
                pr = subprocess.run([cc, pc, "-o", po] + cand,
                                    capture_output=True, text=True)
                if pr.returncode == 0:
                    blas_link = cand
                    break
    # TLS for wss channels (item 3a): probe OpenSSL the way
    # BLAS is probed — a build WITH it carries wss; a build
    # without it still compiles everything else and refuses
    # wss at connect time, by name (see __ws_open).
    ssl_link = []
    if True:
        import tempfile as _tf
        _probe = ("#include <openssl/ssl.h>\n"
                  "int main(void) { SSL_CTX *c = "
                  "SSL_CTX_new(TLS_client_method()); "
                  "return c ? 0 : 1; }\n")
        with _tf.TemporaryDirectory() as td:
            pc = os.path.join(td, "probe.c")
            po = os.path.join(td, "probe")
            with open(pc, "w") as f:
                f.write(_probe)
            pr = subprocess.run([cc, pc, "-o", po,
                                 "-lssl", "-lcrypto"],
                                capture_output=True, text=True)
            if pr.returncode == 0:
                ssl_link = ["-lssl", "-lcrypto"]
    p = None
    for flags in (["-O3", "-march=native", "-ffp-contract=off"],
                  ["-O3", "-ffp-contract=off"],
                  ["-O3", "-march=native"],
                  ["-O3"]):
        cmd = [cc] + flags \
            + (["-D__OLA_BLAS"] if blas_link else []) \
            + (["-D__OLA_SSL"] if ssl_link else []) \
            + ["-o", out_path, c_path, "-lm"] + blas_link \
            + ssl_link
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode == 0:
            break
    if p.returncode != 0:
        print(f"erin: C build failed:\n{p.stderr[-2000:]}", file=sys.stderr)
        return 1
    print(f"compiled {src_path} → {out_path} (native, {cc} -O3; "
          f"C source at {c_path})")
    print("note: run the binary with --receipts and it testifies "
          "like the interpreter — same chain, same signature "
          "(<binary>.receipts.json beside the binary)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
