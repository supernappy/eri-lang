# Eri — Standard Library Function Index

Source of truth surveyed: `STDLIB.md` (327 lines) and the module sources in
`std/` — `csv.ola`, `http.ola`, `json.ola`, `lists.ola`, `math.ola`,
`path.ola`, `records.ola`, `regex.ola`, `stats.ola`, `text.ola`, `time.ola`.
Signatures below are as written in the source `fn` definitions; purposes are
from `STDLIB.md` or the module's own header comments/examples only.
Functions prefixed `_` in a source are private helpers and are not listed.
**Totals: 11 modules, 140 public functions, plus 2 constants (`math.PI`, `math.E`).**

## Conventions (from STDLIB.md)

- Import: `import "std/text"`; access is module-qualified (`text.shout(...)`).
  A module's name is its file name, non-letter/digit/`_` folded to `_`.
- A module holds only definitions (`fn` / `shape` / `let` / `example`) and its
  own imports — never a main program, never grants. Its `example` blocks run
  at import (checker, interpreter, compiled); a module whose examples fail is
  refused: `MODULE REFUSED: '<module>' failed its own example "…"`.
- A module's shapes keep plain (global) names; its functions/constants arrive
  as `module.name`. Unknown modules/members are checker faults before running.
- Core word shipped with the library: `type_of(v)` →
  `"number" / "text" / "bool" / "list" / "record" / "function" / "nothing"`.

## std/text — text work (`std/text.ola`, 20 fns)

| Signature | Purpose |
|---|---|
| `shout(s)` | Uppercase + `"!"`. |
| `whisper(s)` | Lowercase. |
| `trim(s)` | Trim whitespace both ends. |
| `trim_left(s)` / `trim_right(s)` | Trim one side only. |
| `slice(s, a, b)` | Substring slice. |
| `starts_with(s, p)` / `ends_with(s, p)` | Prefix / suffix test. |
| `contains(s, sub)` | Whether `sub` occurs in `s`. |
| `index_of(s, sub)` | First index of `sub`, or -1; empty `sub` is found at 0. |
| `count(s, sub)` | Non-overlapping occurrences; empty `sub` counts 0. |
| `replace(s, old, repl)` | Replace via split/join. |
| `repeat(s, n)` | Repeat `s` `n` times (vow: `n >= 0`). |
| `pad_left(s, width, ch)` / `pad_right(s, width, ch)` | Pad to `width` with `ch`. |
| `title(s)` | Title-case. |
| `is_space(c)` | Whether `c` is a space character. |
| `lines(s)` | Split on `"\n"`; trailing newline leaves a final empty line; `lines("")` is one empty line (same answers as the `split` builtin). |
| `words(s)` | Split on runs of space/tab/newline; no empty words. |
| `slug(s)` | Lowercased; every run outside `a–z 0–9` becomes one `-`, no leading/trailing `-`; apostrophe is a separator (`slug("don't stop")` = `"don-t-stop"`). |

## std/lists — list work, functions are arguments (`std/lists.ola`, 29 fns)

| Signature | Purpose |
|---|---|
| `map(xs, f)` / `filter(xs, f)` / `fold(xs, start, f)` | Apply / keep-by / reduce with function `f`. |
| `find(xs, f)` | First match, or nothing. |
| `has(xs, v)` | Whether `v` is in `xs` (compared with `==`). |
| `sum(xs)` | Sum of the list. |
| `reversed(xs)` / `unique(xs)` | Reversed copy / duplicates removed. |
| `sort(xs)` | Ascending; numbers or text, homogeneous. |
| `sort_by(xs, f)` | Stable; keys homogeneous numbers or text, compared with `<`. |
| `sort_with(xs, cmp)` | Stable; `cmp(a, b)` answers whether `a` belongs before `b`. |
| `take(xs, n)` / `drop(xs, n)` | First `n` / all but first `n`. |
| `take_while(xs, f)` / `drop_while(xs, f)` | Prefix while `f` holds / drop that prefix. |
| `zip(a, b)` | Pairs `[x, y]`, as long as the shorter list. |
| `enumerate(xs)` | Pairs `[i, x]`, `i` from 0. |
| `chunk(xs, n)` | Chunks of `n` (vow: `n >= 1`); last chunk may be short. |
| `flatten(xs)` | Flatten one level. |
| `flatten_deep(xs)` | Flatten recursively. |
| `partition(xs, f)` | `[matches, rest]`, each in original order. |
| `index_by(xs, f)` | Record keyed by `f(x)`; a later item wins a key tie. |
| `group_by(xs, f)` | Record keyed by `f(x)`; each value the items with that key, in original order. |
| `frequencies(xs)` | Record of counts, keyed by the same text rule as `index_by`. |
| `count_if(xs, f)` | How many items satisfy `f`. |
| `any(xs, f)` | Whether any item satisfies `f`. |
| `sum_by(xs, f)` | Sum of `f(x)` over the list. |
| `max_by(xs, f)` | Item whose `f(x)` is greatest (vow: non-empty); first item wins a tie. |
| `index_of(xs, v)` | First index of `v`, or -1; `==` comparison (number/text/bool values, not list/record values). |

Record-key rule (lists): record keys are text; `index_by` / `group_by`
stringify a non-text key in its `fmt()` dress (`"" + k`) — e.g. grouping
`[1..7]` by `x % 3` gives keys `"0"`, `"1"`, `"2"`. A key function returning
nothing or a function is outside the rule.

## std/records — record work (`std/records.ola`, 8 fns)

| Signature | Purpose |
|---|---|
| `has_key(rec, k)` | Whether the record has key `k` (scans `keys(rec)`). |
| `get_or(rec, k, dflt)` | Safe read: value at `k`, else `dflt`. Exists because reading a missing record key **faults** in Eri; it reads only after `has_key` proves presence. |
| `keys_sorted(rec)` | The record's keys, sorted. |
| `values(rec)` | Values in `keys_sorted` order (a record's own iteration order is not a promise). |
| `merge(a, b)` | Merge; `b`'s keys win. |
| `merge_deep(a, b)` | Like `merge`, but where both sides hold a record at the same key the two merge recursively instead of the right replacing the left whole. |
| `pick(rec, ks)` | Only keys in `ks` that the record has; missing keys are skipped, not invented. |
| `omit(rec, ks)` | The record without the keys in `ks`. |

## std/math — the small arithmetic shelf (`std/math.ola`, 23 fns + 2 constants)

| Signature | Purpose |
|---|---|
| `min(a, b)` / `max(a, b)` | Smaller / larger of two. |
| `clamp(x, lo, hi)` | Clamp into range (vow: `lo <= hi`). |
| `abs(x)` / `sign(x)` | Absolute value / sign. |
| `pow_int(base, n)` | Integer power (vow: `n >= 0`). |
| `pow(x, y)` | General power (vow: `x > 0`). |
| `floor(x)` | Floor (vow: `x >= 0` — the epoch-seconds world). |
| `ceil(x)` | General ceiling (no such vow). |
| `round(x)` | **Half away from zero** (2.5 → 3, -2.5 → -3), named because languages disagree. |
| `avg(xs)` | Average (vow: non-empty); stands on std/lists. |
| `sqrt(x)` | Square root (vow: `x >= 0`); Newton iteration. |
| `gcd(a, b)` / `lcm(a, b)` | Greatest common divisor / least common multiple. |
| `sin(x)` / `cos(x)` / `tan(x)` | Trigonometry — Eri arithmetic (Taylor series with range reduction), not libm; ~1e-12 in the ranges the module examples probe; libm last-bit guarantees not claimed. |
| `exp(x)` | Exponential (same series basis as above). |
| `ln(x)` | Natural log (vow: `x > 0`); atanh series. |
| `log10(x)` | Base-10 log. |
| `rand_new(seed)` | → a generator state. |
| `rand_next(state)` | → `[new_state, fraction in [0, 1))`. |
| `rand_int(state, n)` | → `[new_state, integer in [0, n))`. |
| `PI`, `E` (constants) | The usual constants. |

Random shelf: **Park–Miller MINSTD** (modulus 2³¹ − 1, multiplier 48271;
every product stays under 2⁵³, so the sequence is bit-identical across
backends). Deterministic and simulation-grade — **not** cryptographic, and
deliberately named `rand_*`, never `random`: Eri has no unseeded chance,
because a run must replay.

## std/json — JSON, written in Eri (`std/json.ola`, 8 fns)

| Signature | Purpose |
|---|---|
| `parse(s)` | JSON text → value (records, lists, text, numbers, bools; null becomes nothing). Malformed JSON stops the program with the problem named. Numbers print the way `fmt()` prints them. |
| `parse_lenient(s)` | `parse` with duplicate keys resolved last-wins; every other strictness still applies. Explicit opt-in, never the default. |
| `try_parse(s)` | Never stops the program: `{ok: true, value: …}` or `{ok: false, error: "<named reason>", position: <0-based character index>}`. |
| `emit(v)` | Compact JSON text; shaped records emit like records. |
| `emit_pretty(v)` | `emit` with two-space indentation; empty containers stay compact (`[]`, `{}`). |
| `get_path(v, path)` | Dot-separated record keys and list indices (`"a.b.1"`); a missing step answers **nothing**, never a fault. |
| `has_path(v, path)` | The walk succeeds and lands on a value (a JSON null parses to nothing, so a null leaf reads as absent — stated, not hidden). |
| `set_path(v, path, val)` | **Mutates** the value and returns it, creating intermediate records where a step is missing; a list index must already exist (never invents padding); a step through a scalar is a named fault; an empty path is a named fault (source). |

### std/json strict semantics (REPAIR-001 P1-A — docs and source agree)

- `parse` is strict by the JSON grammar, with **no silent substitution
  anywhere**.
- `\uXXXX` escapes decode in full — **including surrogate pairs**, which
  decode to the one supplementary-plane character (source `_unicode`:
  `chr(65536 + (hi - 55296) * 1024 + (lo - 56320))`). A **lone or invalid
  surrogate is a named refusal** (`"lone high surrogate in JSON \u escape"` /
  `"lone low surrogate in JSON \u escape"`), never a `?`.
- Numbers follow the grammar exactly: a leading zero (`01`), a bare `-`,
  `1.`, `.5`, a leading `+`, and the `NaN` / `Infinity` literals are all
  **refused by name** (source: `"leading zero in JSON number"`,
  `"bad JSON number"`).
- An unescaped control character (below U+0020) inside a string is refused
  (`"unescaped control character in JSON string"`).
- A **duplicate object key is refused by name** in `parse`
  (`"duplicate key '<k>' in JSON object"`; source checks `keys(rec)` unless
  `st.lenient`). The only leniency is the named opt-in `parse_lenient`.
- Trailing characters after the value are refused
  (`"trailing characters after the JSON value"` — source `_parse_mode`).

## std/regex — a small pattern engine, written in Eri (`std/regex.ola`, 7 fns)

| Signature | Purpose |
|---|---|
| `search(s, pat)` | → `{matched, start, end, text, groups}`: the leftmost match; no match is that record with `matched: false` (source header: `start: -1, end: -1, text: "", groups: []`), never a fault. `end` is one past the last matched character. |
| `match(s, pat)` | Like `search`, anchored at the start. |
| `full_match(s, pat)` | Match must cover the whole text. |
| `test(s, pat)` | Whether the pattern matches. |
| `find_all(s, pat)` | All matches. |
| `split(s, pat)` | Split the text on the pattern. |
| `replace(s, pat, repl)` | Replace matches; in `repl`, `$1`..`$9` name groups and `$$` is a literal dollar. |

Pattern language: literals, `.` (any char except newline), classes `[...]`
with ranges and `^` negation, escapes `\d \D \w \W \s \S` plus `\n` `\t` and
escaped punctuation, anchors `^` `$`, greedy quantifiers `* + ? {n} {n,}
{n,m}`, capturing groups `(...)`, alternation `|`. Group numbers follow
opening-parenthesis order; a group that did not take part reads as nothing.
**Limits, named:** no backreferences, no lazy quantifiers, no
lookahead/lookbehind, no word-boundary anchor, no flags; classes are ASCII
only (`\d` is 0–9, `\w` is `[A-Za-z0-9_]`, `\s` is space/tab/newline). The
matcher is a plain backtracker — **no catastrophic-backtracking protection**,
and none is claimed. A malformed pattern stops the program with the problem
named.

## std/path — file paths as pure text (`std/path.ola`, 8 fns)

Text in, text out — no grants, no filesystem; the module knows a path's
shape, never whether anything lives there. Separator is `/`.

| Signature | Purpose |
|---|---|
| `split(p)` | Segments of `p`; empty segments dropped (`"a//b"` → `["a", "b"]`, `"/"` → `[]`). |
| `join(parts)` | Re-join with single slashes; a leading `/` iff the first part had one. |
| `dirname(p)` / `basename(p)` | Directory / final segment; a trailing slash is decoration. |
| `extname(p)` | Last dot of the basename onward; a leading dot is not an extension, so `extname(".ola")` is `""`. |
| `stem(p)` | Basename without its extension. |
| `is_abs(p)` | Whether `p` is absolute. |
| `normalize(p)` | Resolves `.` and `..` **textually**: `..` at an absolute root is dropped, leading `..` of a relative path is kept, no symlink is ever consulted. |

## std/http — HTTP client wrappers (`std/http.ola`, 9 fns)

Wrappers over the `http_fetch` power — no new power, no hidden retry, no
swallowed status. Each wrapper returns `http_fetch`'s fact record
`{url, ok, status, ms, error, body, json, headers}` untouched, except the
`*_json` pair noted below. The importing program holds `grant net` (a module
holds no grants). **Interpreter-side:** the JS compiler refuses the net
power by name, so a program importing std/http does not compile.

| Signature | Purpose |
|---|---|
| `get(url)` | `http_fetch("GET", url)`. |
| `get_with(url, headers)` | GET with `{headers: headers}`. |
| `post(url, body, headers)` | POST with `{body: body, headers: headers}`. |
| `post_json(url, value)` | POST with `{json: value}`; returns the fact record untouched. |
| `send_json(method, url, value)` | `http_fetch(method, url, {json: value})`; fact record untouched. |
| `get_json(url)` | → `{status, ok, error, value}` with `value` the parsed body (`http_fetch`'s own `json` field — nothing when the body was not JSON). |
| `post_json_for(url, value)` | POST-as-JSON counterpart of `get_json`; same `{status, ok, error, value}` shape. |
| `encode_component(s)` | Percent-encoding; printable ASCII only — anything else is a named fault. Unreserved chars (`A–Z a–z 0–9 - _ . ~`, source) pass through. |
| `build_query(params)` | Query text: keys sorted, both sides encoded. (STDLIB.md writes the parameter as `rec`; see FINDINGS.) |

Proof state, named (docs + source header): std/http cannot check standalone;
it is proven by the checker in a consumer program holding `grant net`, and
its pure helpers by ordinary examples. The fetch wrappers are **not**
exercised against a live server in the module examples.

## std/csv — comma-separated values (`std/csv.ola`, 3 fns)

| Signature | Purpose |
|---|---|
| `parse(s)` | → a list of records: the first row is the header and keys every record; **every value is text** (CSV carries no types). |
| `try_parse(s)` | Never stops the program: `{ok: true, value: …}` or `{ok: false, error: "<named reason with row and column>"}`. Note: unlike `json.try_parse`, there is **no `position` field**. |
| `emit(recs, fields)` | Text: header from `fields`, then one row per record in that field order; every row (including the last) ends in `"\n"`. A missing key or a nothing value emits as the empty field; numbers and bools in their `fmt()` dress. |

### std/csv strict semantics (REPAIR-001 P1-A — docs and source agree, one exception in FINDINGS)

- Quoted fields may hold commas, doubled quotes (`""` is one literal quote)
  and embedded newlines; CRLF and LF row endings both parse.
- A data row whose field count differs from the header's stops the program
  with the problem named (source error names both counts), rather than being
  quietly misread.
- **Duplicate header names are refused by name** — two columns with one name
  no longer collapse into one record key with the later value silently
  winning (source: `"CSV row 1, column <b+1>: duplicate header '<name>'"`).
- **Post-quote rule:** after a quoted field's closing quote, only a comma, a
  line end, or whitespace followed by one of those may follow; anything else
  (the `"10"999` shape) is a **named refusal**, never a silent concatenation
  (source: `"unexpected character after closing quote"`; in the source only
  space and tab count as the whitespace here).
- An unterminated quoted field is likewise a named refusal (source).
- **Every** parse refusal names the row and the column (both 1-based; the
  column is the field's position within its row) in its message.
- Source-only detail: `parse("")` (no rows at all) returns `[]`, not a refusal.

## std/time — epoch seconds, human answers, all UTC (`std/time.ola`, 16 fns)

| Signature | Purpose |
|---|---|
| `parts(ts)` | → `{year, month, day, hour, minute, second, weekday}` (weekday 0 = Sunday; vow: `ts >= 0`). Fields come out of division, so they are float-typed numbers. |
| `format(ts)` | → `"2025-12-20 00:00:00"` shape. |
| `parse(s)` | Inverse of `format`: exactly `"YYYY-MM-DD HH:MM:SS"`, validated field by field (month 13, February 30 stop the program with the problem named); `format(parse(x))` round-trips. |
| `add(ts, secs)` / `diff(a, b)` | Add seconds / difference. |
| `add_minutes(ts, n)` / `add_hours(ts, n)` / `add_days(ts, n)` | `add` with the unit folded in; `n` may be negative. |
| `add_months(ts, n)` / `add_years(ts, n)` | **Calendar** arithmetic, not fixed seconds: the day clamps to the target month's length (Jan 31 + 1 month = Feb 28, or Feb 29 in a leap year), time of day kept, `n` may be negative. |
| `start_of_day(ts)` | Start of the UTC day (vow: `ts >= 0`). |
| `is_weekend(ts)` | Weekday 0 or 6. |
| `day_name(ts)` / `month_name(ts)` | English names. |
| `human(secs)` | → `"2h 3m 4s"` shape. |
| `parse_duration(s)` | Inverse of `human`: space-separated `<count><unit>` tokens, unit `h`/`m`/`s` (`"2h 3m 4s"` → 7384); empty text is 0; a malformed token stops the program with the problem named. |

## std/stats — descriptive statistics (`std/stats.ola`, 9 fns)

Authored through olaforge from a plain-English spec (see
`forge/stdlib-stats/FORGE-REPORT.md`). Per the source header, every function
refuses an empty list by vow rather than inventing a number.

| Signature | Purpose |
|---|---|
| `mean(xs)` | Arithmetic mean. |
| `median(xs)` | Median (sorted; even count averages the two middle values, per source examples). |
| `min_of(xs)` / `max_of(xs)` | Smallest / largest value. |
| `range_of(xs)` | Max minus min. |
| `variance(xs)` | **Population** variance. |
| `stddev(xs)` | **Population** standard deviation, the square root of `variance(xs)`, by an in-module Newton iteration (`_sqrt`). |
| `percentile(xs, p)` | **Nearest-rank rule**: sort ascending; answer is the element at rank `ceil(p / 100 × n)` (1-based), with `p = 0` answering the minimum (vow: non-empty, `0 <= p <= 100`). |
| `mode(xs)` | Most frequent value; **tie rule**: among values tied for the highest count, the smallest value wins (vow: non-empty). |

## FINDINGS — doc-vs-source disagreements

1. **csv `emit` quoting rule (real disagreement).** STDLIB.md and the
   `csv.ola` header both say a field "is quoted exactly when it contains a
   comma, a quote or a newline". The source (`_emit_field`) also quotes when
   the field contains a **carriage return** (`contains(s, _CR)`). The docs'
   "exactly" is therefore incomplete against the implementation.
2. **Parameter names differ (cosmetic only).** Signatures in this index use
   the source's parameter names. STDLIB.md writes them differently in a few
   places: `json.parse(text)` vs source `parse(s)`; `csv.parse(text)` /
   `emit(records, fields)` vs source `parse(s)` / `emit(recs, fields)`;
   `http.build_query(rec)` vs source `build_query(params)`. No arity or
   behaviour difference.
3. **stats `stddev` wording (loose, not contradictory).** STDLIB.md calls
   `_sqrt` "100 halvings from the value itself"; the source runs 100 Newton
   iterations `g = (g + x / g) / 2`, starting from `g = x` (or `1` if
   `x < 1`). The count (100) and starting value match; "halvings" is the
   docs' shorthand for the Newton step.
4. **No other disagreements found.** Every public function named in
   STDLIB.md exists in its module source with matching arity, and no public
   (non-`_`) function exists in a source that STDLIB.md omits. The strict
   json and csv semantics in §"Strict ingestion (REPAIR-001 P1-A)" of
   STDLIB.md match the implementations as detailed in the std/json and
   std/csv sections above (duplicate-key/header refusal, surrogate-pair
   decoding with lone-surrogate refusal, `parse_lenient` last-wins opt-in,
   post-quote refusal), with the single exception in finding 1.
