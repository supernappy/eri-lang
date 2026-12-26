# Eri — Syntax Quick Reference

Compact card extracted from `SPEC.md` (v1.31 + conformance fixes).
Snippets follow the spec's grammar (§2) and its own code blocks (§15, §16, §20). Anything undefined is marked **not in spec**.

## SOURCES

- §1 lexical/comments/strings/numbers/keywords · §2 grammar & precedence
- §3 values, truthiness, Unicode text · §4 vows (proof fragments §10.1–10.2)
- §5 grants, budgets, `atomic` · §6 shapes · §8 fault names / error model
- §9 verb families · §10 checker, modules, examples · §11 number formatting
- §13 `parallel`/`branch` · §14 host bridge · §15 hand · §16 bridge · §20 sessions

## Lexical basics (§1)

- Comments: `#` to end of line. Statement separators: newline or `;`.
- Identifiers: `[A-Za-z_][A-Za-z0-9_]*`. Blocks are `{ … }`.

## Literals (§1, §2, §3)

```eri
12            # integer
3.5           # float — ints and floats are DISTINCT values
"hello"       # text (double-quoted only)
true  false   # bool
nothing       # the null value (type name "nothing")
[1, 2, 3]     # list literal
{name: expr, other: expr}   # record literal (bare NAME keys)
```

- String escapes: `\n \t \" \\` — any other escaped char is itself.
  Unterminated string = syntax fault naming the line.
- Text is a sequence of Unicode code points (§3): `len`, indexing and
  slicing step by code points; `ord`/`chr` speak code points.
- Truthiness (§3): `false`, `nothing`, `0`, `""`, `[]` are falsy.
- String interpolation: **not in spec** — concatenate with `+`
  (numbers format via the canonical formatter, §11). No negative
  literal syntax; use unary `-`.

## Variables & assignment (§2)

```eri
let x = expr        # declaration
x = expr            # plain assignment
xs[i] = expr        # index assignment (lvalue: expr[expr])
o.field = expr      # field assignment (lvalue: expr.NAME)
```

- Access: `o.field` and `o["field"]` are the same AST node (§2);
  indexing is `expr[expr]`.

## Operators (§2)

Precedence, loosest → tightest (exactly the spec's chain):

```
or  >  and  >  == !=  >  < <= > >=  >  + -  >  * / %
    >  unary (-, not, lazy)  >  postfix (call, index, .field)  >  primary
```

- Arithmetic: `+ - * / %` (unary `-` too). `/` or `%` by zero →
  `ARITHMETIC FAULT` (§8). `%` is the host (Python) remainder: for
  `k > 0`, `L % k` ∈ `0 … k-1` even for negative `L` (§10.2).
- Comparison: `== != < <= > >=`. Logical: `and`, `or`, `not`
  (keywords, not symbols).
- String: `+` concatenates text (canonical formatting of the other
  operand, §11); `+` also concatenates lists and adds numbers (§3).
  No `&&`/`||`/`!`, no ternary, no `++`: **not in spec**.

## Control flow (§2)

```eri
if expr { … } else { … }     # else optional
while expr { … }
for name in expr { … }
return expr
print expr
check expr                   # assertion statement (used in examples)
```

- `else` is optional. No `elif`, no `match`, no `break`/`continue`:
  **not in spec**.
- `parallel` (§13) is an expression, not a loop — see below.

## Functions & vows (§2, §4)

```eri
fn withdraw(balance, amount)
  requires amount > 0 and amount <= balance
  ensures result == balance - amount
{
  return balance - amount
}
```

Grammar form: `fn NAME(params) [requires expr] [ensures expr] block`.

- Functions are values; calls are postfix: `withdraw(100, 30)`.
- `requires` is judged on entry; `ensures` on exit with the return
  value bound as `result` — on EVERY call, in every backend (§4).
- Vow failure: `VOW BROKEN in <fn>(): requires failed — (<vow>) with
  <values>` (or `ensures failed`), exit 1; the run still seals (§4).
- Recursion bound: 160 Eri calls, then `STACK BROKEN` (§12 D-depth).
- The checker proves vows statically only inside two fragments —
  `linear-integer-arithmetic-v1` (§10.1), `presburger-modulo-v1`
  (§10.2); outside them a vow is `NOT_JUDGED`, never discharged.

## Shapes (§2, §6)

```eri
shape Order {
  item: text
  price: cents
  qty: count where qty > 0
}

let o = Order { item: "Mug", price: 50, qty: 1 }
```

Grammar form: `shape NAME { field: rule [where expr], ... }`.

- Rules: `text`, `number`, `cents` (≥0), `count` (whole ≥0),
  `bool`, `anything`, or another shape's name.
- Construction `ShapeName { NAME: expr, ... }` validates at birth:
  missing field, unknown field, wrong kind, or a failed `where` rule
  all fault `SHAPE BROKEN: …` before the value exists. Nested records
  coerce to the nested shape; EVERY later mutation re-validates (§6).

## Grants (§2, §5)

```eri
grant money identity
```

- Top level only, in effect; a `grant` inside a block faults
  `GRANT BROKEN` at runtime and is a checker fault pre-run.
- Powers: `money`, `net`, `files`, `identity`, `issue`, `serve`,
  `alert`, `host` (§14), `hand` (§15), `bridge` (§16), `strata` (§9).
  Derived needs exist (e.g. `transfer` needs money AND identity).
- A builtin whose grant is absent faults before touching the world:
  `CAPABILITY DENIED: <fn>() needs 'grant <cap>' at the top of the program`.

## Budgets (§2, §5)

```eri
budget money 500
budget tensor 1000000
```

Grammar form: `budget NAME expr`.

- Judged at declaration (non-number → `BUDGET BROKEN`) and at every
  charge; crossing faults `BUDGET EXCEEDED: the program declared
  'budget <cap> <limit>' and tried to reach <total>`.
- Charges must be positive (`BUDGET BROKEN` / `PAY REFUSED` class).
  Budgets bound only what they declare; an undeclared cap leaves a
  power uncharged but still receipted (§14/§15 standing rule).

## Atomic blocks (§2, §5)

```eri
atomic {
  # …
}
```

- All-or-nothing across money AND files: any failure inside reverses
  payments, restores files, seals a rollback receipt, and re-raises
  the original fault. A `return` leaving the block is NOT a failure:
  no rollback, no rollback receipt.

## Modules / imports (§2, §10)

```eri
import "std/text"
```

Grammar form: `import STRING` (a statement).

- Modules hold definitions only: `fn` / `shape` / `let` / `example` /
  `import` — anything else is `MODULE REFUSED`.
- A module's `example` blocks EXECUTE at import time under the
  IMPORTING program's grants; a failing one is `MODULE REFUSED` at
  import in every mode (§10). Under `check` they are judged on shaped
  dummies and disclosed (`import_time_examples`).

## Examples (§2, §10)

```eri
example "withdraw keeps its vow" {
  check withdraw(100, 30) == 70
}
```

- A program's OWN examples are judged by the checker only; plain
  `eri run` skips them by design. `eri run --checked` runs the full
  check gate first; any fault → the program does not run
  (`CHECKED RUN REFUSED`).

## Parallel (§13)

```eri
let results = parallel {
  branch { return expr }
  branch { return expr }
}
```

- Expression form (§2 primary): `parallel { branch block … }`,
  one or more branches; parallel blocks do not nest.
- Value = list of branch results in DECLARED branch order; a branch's
  value is its `return` (falling off the end = nothing).
- Branch `let`s are private; assigning to an enclosing-scope name
  faults `PARALLEL REFUSED`. No `spawn`/`join` surface exists.
- Budgets: each declared budget's remaining amount at block entry is
  split equally (floor division) across branches; unspent shares do
  not flow to siblings (§13).
- Refused in branches, by name: `serve`, `ws_*`, `http_fetch`/`fetch`/
  `probe`/`sync`, `now`, `halt`, `alert`, `lazy`, `tabulate`, `atomic`,
  `retain`, `budget`, nested `parallel`, `grant`, `host_call`,
  `hand_run`, `bridge_run`, session verbs.

## Lazy (§2, §9)

```eri
let v = lazy expr
```

- `lazy` is a prefix operator binding like `not`, to the one expression
  at its right (§2). The value renders on FIRST observation, once; an
  unobserved lazy power never fires; self-observation faults
  `LAZY LOOP`. `tabulate(n, f)` is the other lazy producer (§9).

## Retain (§2, §7)

```eri
retain segment 100 window 1000
```

Grammar form: `retain segment expr window expr` — segment whole ≥1,
window ≥ segment and a whole multiple of it, else `RETAIN BROKEN`;
the rule cannot change mid-run.

## Hand policy (§15) — quoted from the spec

```eri
grant hand
budget hand 10
hand root "root"          # exactly the subtree the hand may touch
hand allow "echo"         # repeatable: command NAMES, never paths
hand allow "cat"
hand excerpt 5            # optional, whole 0..200, default 0
hand timeout 10           # optional, whole seconds 1..600, default 10
let r = hand_run(["cat", "data.txt"])
```

- `hand_run(argv[, cwd[, stdin_path]])` → `{exit, stdout, stderr, ok}`;
  synchronous, no shell; a non-zero exit is a FACT, not a fault.
  `hand_spawn` is excluded by name (`HAND REFUSED`). `hand`
  declarations are top-level only; a buried one faults.

## Sessions (§20) — declaration block from the spec

```eri
grant hand
hand root "root"
hand allow "python3"
session max 40          # optional: max interactions per session
session lifetime 300    # optional: max session age, whole seconds 1..86400
session idle 200        # optional: collection gap, whole ms 10..60000, default 200
```

- Verbs: `session_open(argv[, cwd])` → handle; `session_send(session,
  input)` → `{output, stderr, exited, exit, ok}`; `session_close(session)`
  → `{exit, how, interactions}`. Policy refusals: `SESSION REFUSED`.

## Bridge policy (§16) — quoted from the spec

```eri
grant bridge
budget bridge 5
bridge root "."                       # the subtree inputs/outputs/cwd live in
bridge engine "train" "train_engine.py"   # repeatable; name -> artifact
bridge excerpt 5                      # optional, whole 0..200, default 0
let r = bridge_run("train", ["data.csv", "model.json"],
                   ["data.csv"], ["model.json"])
```

- `bridge_run(engine, argv, inputs, outputs)` — exactly four arguments;
  returns `{exit, stdout, stderr, ok, wall_ms, engine_sha256, inputs,
  outputs}`. Undeclared engine or missing input/output →
  `BRIDGE REFUSED`. Declarations top-level only.

## Host bridge (§14)

```eri
grant host
let r = host_call("double", 21)
```

- Host functions are declared in a sidecar JSON manifest
  (`<program>.host.json`), never in source:
  `{"double": {"args": ["number"], "returns": "number"}}` — shapes:
  `number`, `text`, `bool`, `list`, `record`, `anything`, `nothing`.
- The name (first argument) MUST be a literal; a computed name is
  refused (`HOST REFUSED`) by checker and runtime alike. Each call
  charges 1 against `budget host` when declared.

## Error / fault handling (§8)

- There is NO `try`/`catch`/`throw` syntax: **not in spec**. Errors
  are named faults that halt the run (exit 1; the run's chain is still
  sealed when receipts were requested). Exit 0 = clean.
- A fault's NAME (leading ALL-CAPS phrase) is normative; conformance
  compares faults by name. Principal names: `VOW BROKEN` ·
  `SHAPE BROKEN` · `BUDGET EXCEEDED` · `BUDGET BROKEN` ·
  `CAPABILITY DENIED` · `GRANT BROKEN` · `PARALLEL REFUSED` ·
  `HOST REFUSED` · `HAND REFUSED` · `BRIDGE REFUSED` ·
  `SESSION REFUSED` · `RESIDENT REFUSED` · `PAY REFUSED` ·
  `TRANSFER REFUSED` · `DEAL REFUSED` · `LISTING REFUSED` ·
  `CHANNEL REFUSED` · `GRADIENT REFUSED` · `ARITHMETIC FAULT` ·
  `RETAIN BROKEN` · `LAZY LOOP` · `STACK BROKEN` · `TENSOR TOO LARGE` ·
  `MODULE REFUSED` · `RECEIPT CHAIN BROKEN` · `TESTIMONY BROKEN` ·
  `GRAPH SEAL BROKEN` · `DOM FAULT` · `FAULT` (residue).
- Host errors are never exposed raw (§3); the only recovery construct is `atomic` (rollback + re-raise, §5).

## Distinctive keywords — one line each (§1 keyword list + statements)

- `let` declare a binding · `fn` define a function (a value; may carry
  vows) · `return` return from a function/branch · `if`/`else`
  conditional · `while` loop while truthy · `for … in …` iterate a
  value's elements · `true`/`false` bool literals · `and`/`or`/`not`
  logical operators (words, not symbols)
- `print` write to stdout (canonical formatting) · `check` assertion
  statement, the currency of examples · `grant` declare a power
  (capability) · `requires` entry vow (judged every call) · `ensures`
  exit vow, result bound as `result` · `example` named test block of
  `check`s, judged by the checker
- `atomic` all-or-nothing block (money + files) · `budget` spending cap
  for a power · `shape` validated record type · `where` extra predicate
  on a shape field · `import` load a module by string path · `lazy`
  defer until first observation · `retain` testimony segmentation
  (`segment`/`window`)
- `parallel` structured-concurrency expression (§13) · `branch` one
  branch block inside it · `hand`/`bridge`/`session` policy declaration
  families (§15/§16/§20) · `nothing` the null value / type name (§3)

Core pure builtins (§9, no grant, no receipt): `len`, `push`, `keys`,
`range`, `type_of`, `upper`, `lower`, `split`, `join`, `contains`,
`to_number`, `sha256`, `ord`, `chr`, `program_args()`, `program_name()`.
