# Eri — the standard library

Programs grow by importing modules:

```ola
import "std/text"          # the standard library
import "helpers/util"      # a local file: util.ola beside the program

print text.shout("the shelf is open")
```

One import form, module-qualified access (`text.shout`). `"std/…"`
names the library shelf in the Eri directory; any other path is a
file beside the importing program (no `.ola` — the loader adds it).
The module's name is its file's name, with anything that isn't a
letter, digit or `_` folded to `_` (`broken-module` imports as
`broken_module`). Imports belong at the top level; a module is
loaded once per program however many paths reach it.

**A module proves itself at import.** A module is an `.ola` file
holding only definitions (`fn` / `shape` / `let` / `example`) and
its own imports — never a main program, never grants (the importing
program grants; a library asks for nothing). When a module is
imported, its own `example` blocks run — in the checker, in the
interpreter, and in compiled code, at the same point in the
program, so receipt chains stay identical across implementations.
A module whose examples fail is **refused**: the import stops with
`MODULE REFUSED: '<module>' failed its own example "…"`, naming the
module and the failure, before the program goes any further.
Unknown modules and unknown members are checker faults (`import` /
`name` kinds) before anything runs.

A module's shapes keep their plain names (shape names are global —
two modules exporting the same shape name is a load fault); its
functions and constants arrive as `module.name`. One cosmetic
limit: checker fault messages speak in the renamed form
(`text__nope`), because the audit runs on the expanded program.

Module examples must mean the same thing in every implementation:
compare lists and records through a text projection (`join(...)`),
never with `==` — the interpreter compares them by value, compiled
JS by identity.

One core word arrived with the library: `type_of(v)` returns
`"number" / "text" / "bool" / "list" / "record" / "function" /
"nothing"`. JSON cannot be emitted honestly without it.

## std/text — text work

`shout(s)` upper + "!" · `whisper(s)` lower · `trim(s)` ·
`slice(s, a, b)` · `starts_with(s, p)` · `ends_with(s, p)` ·
`replace(s, old, repl)` (via split/join) · `repeat(s, n)` (vow:
n >= 0) · `pad_left(s, width, ch)` · `title(s)` · `is_space(c)`

Grown in v2.1: `index_of(s, sub)` (first index, or -1; an empty
`sub` is found at 0) · `contains(s, sub)` · `count(s, sub)`
(non-overlapping occurrences; an empty `sub` counts 0) ·
`pad_right(s, width, ch)` · `trim_left(s)` · `trim_right(s)` ·
`lines(s)` (split on `"\n"` — a trailing newline leaves a final
empty line, and `lines("")` is one empty line, exactly the
`split` builtin's answers) · `split(s, sep)` (WRITABILITY-006
candidate: the separator split as a module function — literal
separator, empty fields kept, an empty separator refused by
its `requires len(sep) > 0` vow) · `words(s)` (split on runs of
space/tab/newline, no empty words) · `slug(s)` (lowercased;
every run of characters outside `a–z 0–9` becomes one `-`, with
no leading or trailing `-` — an apostrophe is a separator, so
`slug("don't stop")` is `"don-t-stop"`)

## std/lists — list work (functions are arguments)

`map(xs, f)` · `filter(xs, f)` · `fold(xs, start, f)` ·
`find(xs, f)` (first match, or nothing) · `has(xs, v)` ·
`sum(xs)` · `reversed(xs)` · `unique(xs)` · `sort(xs)` (ascending,
numbers or text, homogeneous) · `take(xs, n)` · `drop(xs, n)`

Grown in v2.1: `zip(a, b)` (pairs `[x, y]`, as long as the
shorter list) · `enumerate(xs)` (pairs `[i, x]`, i from 0) ·
`chunk(xs, n)` (vow: n >= 1; the last chunk may be short) ·
`flatten(xs)` (one level) · `partition(xs, f)` → `[matches,
rest]`, each in original order · `take_while(xs, f)` ·
`drop_while(xs, f)` · `sort_by(xs, f)` (stable; keys homogeneous
numbers or text, compared with `<`) · `index_by(xs, f)` → a
record keyed by `f(x)`; a later item wins over an earlier one
with the same key · `group_by(xs, f)` → a record keyed by
`f(x)`, each value the items with that key in original order.
Grown in v2.2 (demand-driven, item 6 — every function below is
one the fleet's own programs hand-rolled repeatedly; see
`improvements-item6/demand.md`): `count_if(xs, f)` (how many
items satisfy `f` — the AUTHOR programs' `count_with` loop) ·
`any(xs, f)` · `sum_by(xs, f)` (the sum of `f(x)` — the ledger
programs' `sum_amounts` field sum) · `max_by(xs, f)` (the item
whose `f(x)` is greatest; vow: non-empty; the **first** item
wins a tie — the fleet status page's slowest-target scan) ·
`index_of(xs, v)` (first index of `v`, or -1 — `text.index_of`'s
contract for lists; like `has`, it compares with `==`, so it is
for number/text/bool values, not list or record values).

Grown in v2.2 (breadth): `flatten_deep(xs)` (recursive) ·
`sort_with(xs, cmp)` (stable; `cmp(a, b)` answers whether `a`
belongs before `b`) · `frequencies(xs)` → a record of counts,
keyed by the same text rule as `index_by`.

**Record-key rule:** record keys are text. `index_by` and
`group_by` stringify a non-text key in its `fmt()` dress
(`"" + k`), so grouping `[1..7]` by `x % 3` gives the keys
`"0"`, `"1"`, `"2"`. A key function returning nothing or a
function has no honest text dress and is outside the rule.

## std/records — record work (new in v2.1)

`has_key(rec, k)` · `get_or(rec, k, dflt)` · `keys_sorted(rec)`
· `merge(a, b)` (b's keys win) · `pick(rec, ks)` (keys in `ks`
that the record has; missing keys are skipped, not invented) ·
`omit(rec, ks)`. Why `get_or` exists in this shape: reading a
missing record key **faults** in Eri, so a safe read must prove
the key present first — `has_key` scans `keys(rec)`, and
`get_or` reads only after that proof.

Grown in v2.2: `values(rec)` (the values in `keys_sorted`
order — a record's own iteration order is not a promise, so
the sorted order is the stated one) · `merge_deep(a, b)`
(like `merge`, but where both sides hold a record at the same
key the two merge recursively instead of the right replacing
the left whole).

## std/math — the small arithmetic shelf

`min(a, b)` · `max(a, b)` · `clamp(x, lo, hi)` (vow: lo <= hi) ·
`abs(x)` · `sign(x)` · `pow_int(base, n)` (vow: n >= 0) ·
`floor(x)` (vow: x >= 0 — the epoch-seconds world) ·
`avg(xs)` (vow: non-empty; stands on std/lists)

Grown in v2.2 (breadth, item 6): the constants `PI` and `E` ·
`sqrt(x)` (vow: x >= 0; Newton iteration) · `gcd(a, b)` ·
`lcm(a, b)` · `round(x)` — **half away from zero** (2.5 → 3,
-2.5 → -3), named because languages disagree · `ceil(x)` (the
general ceiling; `floor` above keeps its epoch-world vow) ·
`sin(x)` · `cos(x)` · `tan(x)` · `exp(x)` · `ln(x)` (vow:
x > 0) · `log10(x)` · `pow(x, y)` (vow: x > 0). Eri has no
scalar transcendental builtins, so these are Eri arithmetic —
Taylor series with range reduction, the atanh series for `ln`,
a fixed operation count in a fixed order, landing on the same
double in the interpreter and compiled JS. Accuracy is the
series' own (~1e-12 in the ranges the module examples probe);
libm's last-bit guarantees are **not** claimed.
The seeded random shelf: `rand_new(seed)` → a state ·
`rand_next(state)` → `[new_state, fraction in [0, 1))` ·
`rand_int(state, n)` → `[new_state, integer in [0, n))`. The
generator is **Park–Miller MINSTD** (modulus 2³¹ − 1,
multiplier 48271; every product stays under 2⁵³, so the
sequence is bit-identical across backends). It is
deterministic and simulation-grade — **not** cryptographic,
and deliberately named `rand_*`, never `random`: Eri has no
unseeded chance, because a run must replay.

## std/json — JSON, written in Eri

`parse(text)` → value (records, lists, text, numbers, bools; null
becomes nothing) · `emit(value)` → compact JSON text (shaped
records emit like records). Malformed JSON stops the program with
the problem named. Numbers print the way `fmt()` prints them.

**Strict ingestion (REPAIR-001 P1-A):** `parse` is strict by the
JSON grammar, with no silent substitution anywhere. `\uXXXX`
escapes decode in full — including surrogate pairs, which decode
to the one supplementary-plane character — and a lone or invalid
surrogate is a named refusal, never a `?`. Numbers follow the
grammar exactly: a leading zero (`01`), a bare `-`, `1.`, `.5`, a
leading `+`, and the `NaN` / `Infinity` literals are all refused
by name. An unescaped control character (below U+0020) inside a
string is refused. A duplicate object key is **refused by name**
in `parse`. The one leniency is a separate, explicitly named
opt-in: `parse_lenient(text)` — `parse` with duplicate keys
resolved last-wins (every other strictness still applies); it is
never the default. `try_parse(text)` never stops the program: it
returns `{ok: true, value: …}` or `{ok: false, error: "<named
reason>", position: <0-based character index>}`, so ingestion
code can handle bad input without exceptions.

Grown in v2.2: `get_path(v, path)` — dot-separated record keys
and list indices (`"a.b.1"`); a missing step answers **nothing**,
never a fault · `has_path(v, path)` — the walk succeeds and lands
on a value (a JSON null parses to nothing, so a null leaf reads
as absent — stated, not hidden) · `set_path(v, path, val)` —
**mutates** the value and returns it, creating intermediate
records where a step is missing; a list index must already exist
(set_path never invents padding) and a step through a scalar is
a named fault · `emit_pretty(v)` — `emit` with two-space
indentation; empty containers stay compact (`[]`, `{}`).

## std/regex — a small pattern engine, written in Eri (new in v2.2)

`search(s, pat)` → `{matched, start, end, text, groups}` (the
leftmost match; no match is that record with `matched: false`,
never a fault) · `match(s, pat)` (anchored at the start) ·
`full_match(s, pat)` · `test(s, pat)` · `find_all(s, pat)` ·
`split(s, pat)` · `replace(s, pat, repl)` — in `repl`, `$1`..`$9`
name the groups and `$$` is a literal dollar. A malformed
pattern stops the program with the problem named.

The language: literals, `.` (any character except newline),
classes `[...]` with ranges and `^` negation, the escapes
`\d \D \w \W \s \S` plus `\n` `\t` and escaped punctuation,
anchors `^` and `$`, greedy quantifiers `* + ? {n} {n,} {n,m}`,
capturing groups `(...)`, alternation `|`. **The limits, named:**
no backreferences, no lazy quantifiers, no lookahead/lookbehind,
no word-boundary anchor, no flags; the classes are ASCII only
(`\d` is 0–9, `\w` is `[A-Za-z0-9_]`, `\s` is space/tab/newline).
The matcher is a plain backtracker — a hostile pattern against a
hostile text can take exponential time; there is **no
catastrophic-backtracking protection**, and none is claimed.

## std/path — file paths as pure text (new in v2.2)

Text in, text out — no grants, no filesystem; the module knows a
path's shape, never whether anything lives there. The separator
is `/`. `split(p)` (empty segments dropped) · `join(parts)`
(single slashes; a leading `/` iff the first part had one) ·
`dirname(p)` · `basename(p)` (a trailing slash is decoration) ·
`extname(p)` (the last dot of the basename onward; a leading dot
is not an extension, so `extname(".ola")` is `""`) · `stem(p)` ·
`is_abs(p)` · `normalize(p)` — resolves `.` and `..` **textually**
(`..` at an absolute root is dropped, leading `..` of a relative
path is kept, no symlink is ever consulted).

## std/http — HTTP client wrappers (new in v2.2)

Wrappers over the `http_fetch` power — no new power, no hidden
retry, no swallowed status. `get(url)` · `get_with(url, headers)`
· `post(url, body, headers)` · `post_json(url, value)` ·
`send_json(method, url, value)` — each returns `http_fetch`'s
fact record untouched · `get_json(url)` / `post_json_for(url,
value)` → `{status, ok, error, value}` with `value` the parsed
body. Pure helpers: `encode_component(s)` (percent-encoding;
printable ASCII only — anything else is a named fault) ·
`build_query(rec)` (keys sorted, both sides encoded).
**Proof state, named:** a module holds no grants, so std/http
cannot check standalone — it is proven by the checker in a
consumer program holding `grant net`, and its pure helpers by
ordinary examples. It is also **interpreter-side**: the JS
compiler refuses the net power by name, so a program importing
std/http does not compile — the same standing position as every
program that names `http_fetch` itself. **BUILDABLE item 1e
(2026-12-22) re-filed this gap smaller, on proof:** a compiled
program needing a reach can take it today as a §14 host
contract (manifest-declared `http_fetch`-shaped function,
`grant host`, host-supplied synchronous implementation,
host receipts, replay-from-record — proofs/
prove_host_net_route.py); what remains unbuilt is eric
carrying the `net` builtin itself, whose interpreter
testimony (a live reach's timing and answers) has no
byte-identical compiled counterpart. See
BUILDABLE-ITEM1-REPORT.md §(e).

## std/csv — comma-separated values (new in v2.1)

`parse(text)` → a list of records: the first row is the header
and keys every record; **every value is text** (CSV carries no
types). Quoted fields may hold commas, doubled quotes (`""` is
one literal quote) and embedded newlines; CRLF and LF row
endings both parse. A data row whose field count differs from
the header's stops the program with the problem named, rather
than being quietly misread. **Strict ingestion (REPAIR-001
P1-A):** duplicate header names are **refused by name** — two
columns with one name no longer collapse into one record key
with the later value silently winning. After a quoted field's
closing quote, only a comma, a line end, or whitespace followed
by one of those may follow; anything else (the `"10"999` shape)
is a named refusal, never a silent concatenation. **Every**
parse refusal names the row and the column (both 1-based; the
column is the field's position within its row) in its message.
`try_parse(text)` never stops the program: it returns
`{ok: true, value: …}` or `{ok: false, error: "<named reason
with row and column>"}`. `emit(records, fields)` → text:
the header from `fields`, then one row per record in that
field order, every row (including the last) ending in `"\n"`;
a field is quoted exactly when it contains a comma, a quote or
a newline; a missing key or a nothing value emits as the empty
field, numbers and bools in their `fmt()` dress.

## std/time — epoch seconds, human answers (all UTC)

`parts(ts)` → `{year, month, day, hour, minute, second, weekday}`
(weekday 0 = Sunday; vow: ts >= 0) · `format(ts)` →
`"2025-12-20 00:00:00"` · `add(ts, secs)` · `diff(a, b)` ·
`human(secs)` → `"2h 3m 4s"`

Grown in v2.1: `add_minutes(ts, n)` · `add_hours(ts, n)` ·
`add_days(ts, n)` (n may be negative — these are `add` with the
unit folded in) · `start_of_day(ts)` (vow: ts >= 0) ·
`is_weekend(ts)` (weekday 0 or 6) · `day_name(ts)` ·
`month_name(ts)` (English names) · `parse_duration(s)` → the
inverse of `human`: space-separated `<count><unit>` tokens
with unit `h`, `m` or `s` (`"2h 3m 4s"` → 7384); the empty
text is 0, and a malformed token stops the program with the
problem named. One implementation note the module stands on:
`parts()` fields come out of division, so they are float-typed
numbers (weekday prints as `4` but is not an int-typed index)
— `day_name` / `month_name` pick by loop comparison, the same
device std/stats' `_at` uses, rather than indexing by a field.

Grown in v2.2: `parse(s)` — the inverse of `format`: exactly
`"YYYY-MM-DD HH:MM:SS"`, validated field by field (month 13 and
February 30 stop the program with the problem named), so
`format(parse(x))` round-trips · `add_months(ts, n)` /
`add_years(ts, n)` — **calendar** arithmetic, not fixed seconds:
the day clamps to the target month's length (Jan 31 + 1 month
is Feb 28, or Feb 29 in a leap year), the time of day is kept,
and `n` may be negative.

## std/stats — grown through the Forge

`mean(xs)` · `median(xs)` · `min_of(xs)` · `max_of(xs)` ·
`range_of(xs)` · `variance(xs)` (population variance).
This module was authored through olaforge from a plain-English
spec — see `forge/stdlib-stats/FORGE-REPORT.md`. The shelf grows
the way it was designed to: an AI writes the module, its examples
are its proof, and the forge ships only what verifies.

Grown in v2.1: `percentile(xs, p)` — **nearest-rank rule**:
sort ascending; the answer is the element at rank
`ceil(p / 100 × n)` (1-based) of the sorted list, with `p = 0`
answering the minimum (vow: non-empty, 0 <= p <= 100) ·
`mode(xs)` — the most frequent value; **tie rule**: among
values tied for the highest count, the smallest value wins
(vow: non-empty) · `stddev(xs)` — **population** standard
deviation, the square root of `variance(xs)`, by an in-module
Newton iteration (`_sqrt`, 100 halvings from the value itself;
no builtin sqrt exists to borrow) (vow: non-empty).
