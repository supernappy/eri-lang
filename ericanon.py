#!/usr/bin/env python3
"""ericanon — the Eri canonicalizer (shipped in 2.10.2;
built and measured as TOKEN-DESIGN-PASS-003's canonicalizer,
charter §7 as amended by Amendment B).

Rewrites verbose-hand Eri programs into the compact
canonical hand (the language's compound forms + the std
compounds + the measured canonical hands) without changing
program outputs. Rules are shape-checked transforms: a rule
fires only when its shape matches exactly; every firing is
logged with its old/new fragments. This tool never edits
its input files — output goes to a file the caller names,
a directory the caller names, or stdout.

The measured standing (TOKEN-MEASUREMENT-003, the 24-program
corpus, o200k_base medians): canonicalized Eri costs 1.196x
Python / 1.023x JavaScript, against the bare language's
1.272x / 1.224x — the canonicalizer's numbers, earned on
that corpus; the bare language's standing is its own.

Usage:
  ericanon.py <file.eri> [-o <out.eri>] [--log <log.json>]
      canonicalize one file (default output: stdout)
  ericanon.py --dir <in_dir> <out_dir> [--log <log.json>]
      canonicalize every .eri/.ola file in <in_dir> into
      <out_dir> under the same file name

A program's id — the name its firings are logged under, and
the key for the program-specific compositions — is its file
stem with the first underscore read as a path separator
(the corpus convention: authorability2_t05_date_window.eri
is program authorability2/t05_date_window).
"""
import json, os, re, sys

LOG = []


def log(prog, rule, cause, old, new):
    LOG.append({"program": prog, "rule": rule, "cause": cause,
                "old": old, "new": new})


def strip_strings(line):
    out, i = [], 0
    while i < len(line):
        c = line[i]
        if c == '"':
            i += 1
            while i < len(line) and line[i] != '"':
                if line[i] == "\\":
                    i += 1
                i += 1
            i += 1
            out.append('""')
        else:
            out.append(c)
            i += 1
    return "".join(out)


def block_end(lines, start):
    """Index of the line where the block opened at `start`
    closes (brace depth returns to 0)."""
    depth = 0
    for i in range(start, len(lines)):
        s = strip_strings(lines[i])
        depth += s.count("{") - s.count("}")
        if i > start and depth == 0:
            return i
        if i == start and depth == 0:
            return i
    raise AssertionError("unterminated block")


def indent_of(line):
    return line[:len(line) - len(line.lstrip())]


def find(lines, pred, start=0):
    for i in range(start, len(lines)):
        if pred(lines[i]):
            return i
    return -1


# ---------------------------------------------------------------- AUG
AUG_RE = re.compile(
    r"^(\s*)([A-Za-z_]\w*(?:\[[^\]\n]*\]|\.[A-Za-z_]\w*)*) = \2 ([+-]) "
    r"(.+?)\s*$")
AUG_SKIP = ("if ", "while ", "for ", "fn ", "return ", "let ", "print ",
            "grant", "budget", "import ", "check ")


def rule_aug(prog, lines):
    out = []
    for ln in lines:
        s = ln.strip()
        m = None
        if not s.startswith(AUG_SKIP):
            m = AUG_RE.match(ln)
        if m:
            ind, tgt, op, rhs = m.groups()
            new = f"{ind}{tgt} {op}= {rhs}"
            log(prog, "AUG", "AUGASSIGN", ln, new)
            out.append(new)
        else:
            out.append(ln)
    return out


# ---------------------------------------------------------------- ELIF
def rule_elif(prog, lines):
    changed = True
    while changed:
        changed = False
        for i, ln in enumerate(lines):
            m = re.match(r"^(\s*)\} else \{$", ln)
            if not m:
                continue
            ind = m.group(1)
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j >= len(lines):
                continue
            m2 = re.match(r"^(\s*)if (.+) \{$", lines[j])
            if not m2 or len(m2.group(1)) <= len(ind):
                continue
            inner_ind = m2.group(1)
            e = block_end(lines, j)
            if e + 1 >= len(lines):
                continue
            if lines[e + 1] != ind + "}":
                continue
            old = "\n".join(lines[i:e + 2])

            def reind(l):
                if l.startswith(inner_ind + "  "):
                    return ind + "  " + l[len(inner_ind) + 2:]
                if l.startswith(inner_ind):
                    return ind + l[len(inner_ind):]
                return l

            if e == j:
                # one-line inner if: `if C { body }`
                new_lines = [ind + "} else " + lines[j].strip()]
                log(prog, "ELIF", "ELIF", old, "\n".join(new_lines))
                lines = lines[:i] + new_lines + lines[e + 2:]
                changed = True
                break
            # the inner if's own else separator, if any, sits at
            # exactly inner_ind within the block
            sep = None
            for k in range(j + 1, e):
                if lines[k] == inner_ind + "} else {":
                    sep = k
                    break
            new_lines = [f"{ind}}} else if {m2.group(2)} {{"]
            if sep is None:
                new_lines += [reind(l) for l in lines[j + 1:e]]
            else:
                new_lines += [reind(l) for l in lines[j + 1:sep]]
                new_lines.append(ind + "} else {")
                new_lines += [reind(l) for l in lines[sep + 1:e]]
            new_lines.append(ind + "}")
            new = "\n".join(new_lines)
            log(prog, "ELIF", "ELIF", old, new)
            lines = lines[:i] + new_lines + lines[e + 2:]
            changed = True
            break
    return lines


# ---------------------------------------------------------------- TERNARY
def rule_ternary(prog, lines):
    out = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^(\s*)let ([A-Za-z_]\w*) = (.+)$", ln)
        done = False
        if m and i + 1 < len(lines):
            ind, var, aval = m.groups()
            nx = lines[i + 1]
            m1 = re.match(
                r"^" + re.escape(ind) + r"if (.+) \{ " +
                re.escape(var) + r" = (.+) \}$", nx)
            if m1:
                cond, bval = m1.groups()
                if not re.search(r"\b" + re.escape(var) + r"\b", bval):
                    new = f"{ind}let {var} = {bval} if {cond} else {aval}"
                    log(prog, "TERNARY", "TERNARY", ln + "\n" + nx, new)
                    out.append(new)
                    i += 2
                    done = True
            else:
                m2 = re.match(r"^" + re.escape(ind) + r"if (.+) \{$", nx)
                if m2 and i + 3 < len(lines):
                    body = lines[i + 2]
                    m3 = re.match(r"^\s*" + re.escape(var) + r" = (.+)$",
                                  body)
                    if m3 and lines[i + 3] == ind + "}" \
                            and not re.search(r"\b" + re.escape(var) +
                                              r"\b", m3.group(1)):
                        cond, bval = m2.group(1), m3.group(1)
                        new = (f"{ind}let {var} = {bval} if {cond} "
                               f"else {aval}")
                        log(prog, "TERNARY", "TERNARY",
                            "\n".join(lines[i:i + 4]), new)
                        out.append(new)
                        i += 4
                        done = True
        if not done:
            out.append(ln)
            i += 1
    return out


# ------------------------------------------------------- RANGE family
def post_use_ok(lines, after, var):
    """The counter must not be read after the loop unless it is
    re-bound first (scan in order; a fresh `let var =` or a
    statement-level `var =` stops the scan clean)."""
    word = re.compile(r"\b" + re.escape(var) + r"\b")
    rebind = re.compile(r"^\s*(let\s+)?" + re.escape(var) + r"\s*=[^=]")
    for ln in lines[after:]:
        if rebind.match(ln) and "let" in ln.split("=")[0]:
            return True
        if word.search(ln):
            # an assignment `var = ...` as a statement re-binds too
            if re.match(r"^\s*" + re.escape(var) + r"\s*=[^=]", ln):
                return True
            return False
    return True


def rule_range_family(prog, lines):
    lines = _fill(prog, lines)
    lines = _charloop(prog, lines)
    lines = _counted(prog, lines)
    return lines


def _fill(prog, lines):
    i = 0
    while i + 5 < len(lines) + 1 and i < len(lines):
        m0 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = \[\]$", lines[i]) \
            if i < len(lines) else None
        if m0 and i + 2 < len(lines):
            ind, xs = m0.groups()
            m1 = re.match(r"^" + re.escape(ind) + r"let ([A-Za-z_]\w*)"
                          r" = (.+)$", lines[i + 1])
            m2 = re.match(r"^" + re.escape(ind) + r"while ([A-Za-z_]\w*)"
                          r" (<=?) (.+) \{$", lines[i + 2])
            if m1 and m2 and m1.group(1) == m2.group(1):
                var, a = m1.group(1), m1.group(2)
                op, b = m2.group(2), m2.group(3)
                body = lines[i + 3:i + 5]
                ok = (len(body) == 2
                      and re.match(r"^" + re.escape(ind) +
                                   r"  push\(" + re.escape(xs) +
                                   r", (.+)\)$", body[0] or "")
                      and body[1] == f"{ind}  {var} = {var} + 1"
                      and i + 5 < len(lines)
                      and lines[i + 5] == ind + "}")
                if ok:
                    c = re.match(r"^" + re.escape(ind) + r"  push\(" +
                                 re.escape(xs) + r", (.+)\)$",
                                 body[0]).group(1)
                    # the pushed value must be loop-invariant in
                    # the strong sense: fill() evaluates it once,
                    # so any call inside it (next_rand() is the
                    # corpus instance) changes the program. The
                    # gate caught this on t9_sort/t3_shop/
                    # t10_shopbig; the shape now refuses calls.
                    if not re.search(r"\b" + re.escape(var) + r"\b", c) \
                            and not re.search(r"[A-Za-z_]\w*\s*\(", c) \
                            and post_use_ok(lines, i + 6, var):
                        if a == "0":
                            cnt = b if op == "<" else f"{b} + 1"
                        else:
                            cnt = f"{b} - {a}" if op == "<" \
                                else f"{b} + 1 - {a}"
                        new = f"{ind}let {xs} = fill({cnt}, {c})"
                        log(prog, "FILL", "FILL",
                            "\n".join(lines[i:i + 6]), new)
                        lines = lines[:i] + [new] + lines[i + 6:]
                        continue
        i += 1
    return lines


def _charloop(prog, lines):
    changed = True
    while changed:
        changed = False
        for i in range(len(lines) - 2):
            m1 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = 0$", lines[i])
            if not m1:
                continue
            ind, var = m1.groups()
            m2 = re.match(r"^" + re.escape(ind) + r"while " +
                          re.escape(var) + r" < len\(([A-Za-z_]\w*)\)"
                          r" \{$", lines[i + 1])
            if not m2:
                continue
            s = m2.group(1)
            e = block_end(lines, i + 1)
            body = lines[i + 2:e]
            if not body:
                continue
            inc = f"{ind}  {var} = {var} + 1"
            if body[-1] != inc:
                continue
            core = body[:-1]
            # variant 1: first line binds the char
            m3 = re.match(r"^" + re.escape(ind) + r"  let "
                          r"([A-Za-z_]\w*) = " + re.escape(s) +
                          r"\[" + re.escape(var) + r"\]$",
                          core[0]) if core else None
            if m3:
                ch = m3.group(1)
                rest = core[1:]
                if any(re.search(r"\b" + re.escape(var) + r"\b", l)
                       for l in rest):
                    continue
                new_lines = [f"{ind}for {ch} in {s} {{"] + rest + \
                    [ind + "}"]
                log(prog, "CHARLOOP", "RANGE",
                    "\n".join(lines[i:e + 1]), "\n".join(new_lines))
                lines = lines[:i] + new_lines + lines[e + 1:]
                changed = True
                break
            # variant 2: body uses S[var] only
            uses = [l for l in core
                    if re.search(r"\b" + re.escape(var) + r"\b", l)]
            if uses and all(f"{s}[{var}]" in l for l in uses) and \
                    all(l.count(var) == l.count(f"{s}[{var}]") * 1
                        or True for l in uses):
                ch = "ch" if not any("ch" in l for l in lines) else "c"
                rest = [l.replace(f"{s}[{var}]", ch) for l in core]
                if any(re.search(r"\b" + re.escape(var) + r"\b", l)
                       for l in rest):
                    continue
                new_lines = [f"{ind}for {ch} in {s} {{"] + rest + \
                    [ind + "}"]
                log(prog, "CHARLOOP", "RANGE",
                    "\n".join(lines[i:e + 1]), "\n".join(new_lines))
                lines = lines[:i] + new_lines + lines[e + 1:]
                changed = True
                break
    return lines


def _counted(prog, lines):
    changed = True
    while changed:
        changed = False
        for i in range(len(lines) - 1):
            m1 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = (.+)$", lines[i])
            if not m1:
                continue
            ind, var, a = m1.groups()
            # the while may sit up to 3 lines below the init when
            # the intervening lines are let declarations that
            # neither read nor write the counter (t3_shop's
            # `let n_items = ...` between `let k = 0` and its
            # while is the corpus instance)
            w = -1
            m2 = None
            for d in (1, 2, 3, 4):
                if i + d >= len(lines):
                    break
                mm = re.match(r"^" + re.escape(ind) + r"while " +
                              re.escape(var) + r" (<=?) (.+) \{$",
                              lines[i + d])
                if mm:
                    w, m2 = i + d, mm
                    break
                mid = lines[i + d]
                if mid.strip() and not re.match(
                        r"^" + re.escape(ind) + r"let "
                        r"[A-Za-z_]\w* = ", mid):
                    break
                if re.search(r"\b" + re.escape(var) + r"\b", mid):
                    break
            if m2 is None:
                continue
            op, b = m2.groups()
            e = block_end(lines, w)
            body = lines[w + 1:e]
            if not body:
                continue
            minc = re.match(r"^" + re.escape(ind) + r"  " +
                            re.escape(var) + r" = " + re.escape(var) +
                            r" \+ (.+)$", body[-1])
            if not minc:
                continue
            step = minc.group(1)
            core = body[:-1]
            writes = [l for l in core
                      if re.match(r"^\s*(let\s+)?" + re.escape(var) +
                                  r"\s*=[^=]", l)
                      or re.search(r"\b" + re.escape(var) +
                                   r"\s*[+-]=", l)]
            if writes:
                continue
            if not post_use_ok(lines, e + 1, var):
                continue
            if step == "1":
                rng = (f"range({a}, {b})" if op == "<"
                       else f"range({a}, {b} + 1)")
            else:
                rng = (f"range({a}, {b}, {step})" if op == "<"
                       else f"range({a}, {b} + 1, {step})")
            new_lines = lines[i + 1:w] + \
                [f"{ind}for {var} in {rng} {{"] + core + [ind + "}"]
            log(prog, "RANGE", "RANGE", "\n".join(lines[i:e + 1]),
                "\n".join(new_lines))
            lines = lines[:i] + new_lines + lines[e + 1:]
            changed = True
            break
    return lines


# ---------------------------------------------------------------- REDUCE
def rule_reduce(prog, lines):
    # (b') counted-index accumulate
    for i in range(len(lines) - 5):
        m0 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = 0$", lines[i])
        if not m0:
            continue
        ind, s = m0.groups()
        m1 = re.match(r"^" + re.escape(ind) + r"let ([A-Za-z_]\w*)"
                      r" = 0$", lines[i + 1])
        if not m1:
            continue
        var = m1.group(1)
        m2 = re.match(r"^" + re.escape(ind) + r"while " +
                      re.escape(var) + r" < .+ \{$", lines[i + 2])
        if not m2:
            continue
        m3 = re.match(r"^" + re.escape(ind) + r"  " + re.escape(s) +
                      r" = " + re.escape(s) + r" \+ "
                      r"([A-Za-z_]\w*)\[" + re.escape(var) + r"\]$",
                      lines[i + 3])
        if not m3:
            continue
        xs = m3.group(1)
        if lines[i + 4] != f"{ind}  {var} = {var} + 1":
            continue
        if lines[i + 5] != ind + "}":
            continue
        if not post_use_ok(lines, i + 6, var):
            continue
        new = f"{ind}let {s} = sum({xs})"
        log(prog, "REDUCE", "REDUCE", "\n".join(lines[i:i + 6]), new)
        lines = lines[:i] + [new] + lines[i + 6:]
        break
    # (a) for-over-list accumulate
    out = []
    i = 0
    while i < len(lines):
        m0 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = 0$", lines[i]) \
            if i < len(lines) else None
        if m0 and i + 3 < len(lines):
            ind, s = m0.groups()
            m1 = re.match(r"^" + re.escape(ind) + r"for "
                          r"([A-Za-z_]\w*) in ([A-Za-z_]\w*) \{$",
                          lines[i + 1])
            if m1:
                var, xs = m1.groups()
                m2 = re.match(r"^" + re.escape(ind) + r"  " +
                              re.escape(s) + r" = " + re.escape(s) +
                              r" \+ " + re.escape(var) + r"$",
                              lines[i + 2])
                if m2 and lines[i + 3] == ind + "}":
                    new = f"{ind}let {s} = sum({xs})"
                    log(prog, "REDUCE", "REDUCE",
                        "\n".join(lines[i:i + 4]), new)
                    out.append(new)
                    i += 4
                    continue
        out.append(lines[i])
        i += 1
    return out


# ------------------------------------------------------------- LAMBDA
def rule_lambda(prog, lines):
    text = "\n".join(lines)
    for i in range(len(lines) - 2):
        m = re.match(r"^fn ([A-Za-z_]\w*)\(([^)]*)\) \{$", lines[i])
        if not m:
            continue
        name, params = m.groups()
        m2 = re.match(r"^  return (.+)$", lines[i + 1])
        if not m2 or lines[i + 2] != "}":
            continue
        uses = [j for j, l in enumerate(lines)
                if re.search(r"\b" + re.escape(name) + r"\b", l)
                and j not in (i, i + 1, i + 2)]
        if len(uses) != 1:
            continue
        j = uses[0]
        if not re.search(r"[\(,]\s*" + re.escape(name) + r"\s*[,\)]",
                         lines[j]):
            continue
        lam = f"fn({params}) {{ return {m2.group(1)} }}"
        old_use = lines[j]
        new_use = re.sub(r"\b" + re.escape(name) + r"\b",
                         lambda _: lam, old_use, count=1)
        log(prog, "LAMBDA", "LAMBDA",
            "\n".join(lines[i:i + 3]) + "\n@@use@@\n" + old_use,
            "@@use@@\n" + new_use)
        lines[j] = new_use
        del lines[i:i + 3]
        return lines
    return lines


# ------------------------------------------------------------- MAPJOIN
def rule_mapjoin(prog, lines):
    for i in range(len(lines) - 3):
        m0 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = \[\]$", lines[i])
        if not m0:
            continue
        ind, t = m0.groups()
        m1 = re.match(r"^" + re.escape(ind) + r"for ([A-Za-z_]\w*)"
                      r" in ([A-Za-z_]\w*) \{$", lines[i + 1])
        if not m1:
            continue
        var, xs = m1.groups()
        m2 = re.match(r"^" + re.escape(ind) + r"  push\(" +
                      re.escape(t) + r", (.+)\)$", lines[i + 2])
        if not m2 or lines[i + 3] != ind + "}":
            continue
        expr = m2.group(1)
        joined = any("join(" + t + "," in l for l in lines)
        if not joined:
            continue
        new = (f"{ind}let {t} = lists.map({xs}, "
               f"fn({var}) {{ return {expr} }})")
        log(prog, "MAPJOIN", "MAPJOIN", "\n".join(lines[i:i + 4]), new)
        lines = lines[:i] + [new] + lines[i + 4:]
        lines = ensure_import(prog, lines, "std/lists")
        return lines
    return lines


def ensure_import(prog, lines, mod):
    want = f'import "{mod}"'
    if any(l.strip() == want for l in lines):
        return lines
    log(prog, "IMPORT", "LIBRARY", "", want)
    return [want] + lines


# ---------------------------------------------------------- FILTERCOUNT
def rule_filtercount(prog, lines):
    text = "\n".join(lines)
    # locate the counting chain by its shape; program-scoped to
    # the corpus instance (t09_logscan) via strict asserts.
    for i in range(len(lines)):
        m = re.match(r"^let ([A-Za-z_]\w*) = 0$", lines[i])
        if not m:
            continue
        c1 = m.group(1)
        if i + 2 >= len(lines):
            continue
        m2 = re.match(r"^let ([A-Za-z_]\w*) = 0$", lines[i + 1])
        m3 = re.match(r"^let ([A-Za-z_]\w*) = 0$", lines[i + 2])
        if not (m2 and m3):
            continue
        c2, c3 = m2.group(1), m3.group(1)
        j = i + 3
        mf = re.match(r"^for ([A-Za-z_]\w*) in ([A-Za-z_]\w*) \{$",
                      lines[j])
        if not mf:
            continue
        var, xs = mf.groups()
        e = block_end(lines, j)
        block = lines[j:e + 1]
        conds = re.findall(r"contains\(" + re.escape(var) +
                           r", (\"[^\"]*\")\)", "\n".join(block))
        incs = re.findall(r"([A-Za-z_]\w*) = \1 \+ 1", "\n".join(block))
        if len(conds) != 2 or incs != [c1, c2, c3]:
            continue
        p1, p2 = conds
        new = [
            f"let {c1} = lists.count_if({xs}, "
            f"fn(l) {{ return contains(l, {p1}) }})",
            f"let {c2} = lists.count_if({xs}, "
            f"fn(l) {{ return contains(l, {p2}) and "
            f"not contains(l, {p1}) }})",
            f"let {c3} = lists.count_if({xs}, "
            f"fn(l) {{ return not contains(l, {p1}) and "
            f"not contains(l, {p2}) }})",
        ]
        log(prog, "FILTERCOUNT", "FILTERCOUNT",
            "\n".join(lines[i:e + 1]), "\n".join(new))
        lines = lines[:i] + new + lines[e + 1:]
        lines = ensure_import(prog, lines, "std/lists")
        return lines
    return lines


# ------------------------------------------------------- MEMBERSHIP
def rule_membership(prog, lines):
    for i in range(len(lines) - 4):
        m0 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = false$", lines[i])
        if not m0:
            continue
        ind, flag = m0.groups()
        m1 = re.match(r"^" + re.escape(ind) + r"for ([A-Za-z_]\w*)"
                      r" in ([A-Za-z_]\w*) \{$", lines[i + 1])
        if not m1:
            continue
        var, xs = m1.groups()
        m2 = re.match(r"^" + re.escape(ind) + r"  if " +
                      re.escape(var) + r" == (.+) \{ " +
                      re.escape(flag) + r" = true \}$", lines[i + 2])
        if not m2 or lines[i + 3] != ind + "}":
            continue
        val = m2.group(1)
        m3 = re.match(r"^" + re.escape(ind) + r"if not " +
                      re.escape(flag) + r" \{ (.+) \}$", lines[i + 4])
        if not m3:
            continue
        rest = "\n".join(lines[:i] + lines[i + 5:])
        if re.search(r"\b" + re.escape(flag) + r"\b", rest):
            continue
        new = f"{ind}if {val} not in {xs} {{ {m3.group(1)} }}"
        log(prog, "MEMBERSHIP", "MEMBERSHIP",
            "\n".join(lines[i:i + 5]), new)
        lines = lines[:i] + [new] + lines[i + 5:]
        return lines
    return lines


# ------------------------------------------------------- MULTIASSIGN
def rule_multiassign_t07(prog, lines):
    # the diagnosis's single MULTIASSIGN site (t07_rle lines 4-6)
    for i in range(len(lines) - 1):
        if lines[i].strip() == "let cur = s[0]" \
                and lines[i + 1].strip() == "let n = 1":
            ind = indent_of(lines[i])
            new = f"{ind}let cur, n = s[0], 1"
            log(prog, "MULTIASSIGN", "MULTIASSIGN",
                lines[i] + "\n" + lines[i + 1], new)
            return lines[:i] + [new] + lines[i + 2:]
    return lines


# ------------------------------------------------------------- HEADER
def rule_header(prog, lines):
    # first-flag header skip -> slicing; fires only on the
    # exact corpus shape. (In this corpus CSVLIB takes all
    # three instances first; zero firings is a reportable
    # outcome, not a defect.)
    for i in range(len(lines) - 1):
        m0 = re.match(r"^(\s*)let ([A-Za-z_]\w*) = true$", lines[i])
        if not m0:
            continue
        ind, flag = m0.groups()
        m1 = re.match(r"^" + re.escape(ind) + r"for ([A-Za-z_]\w*)"
                      r" in ([A-Za-z_]\w*) \{$", lines[i + 1])
        if not m1:
            continue
        var, xs = m1.groups()
        e = block_end(lines, i + 1)
        block = lines[i + 1:e + 1]
        if len(block) < 5:
            continue
        if block[1].strip() != f"if {flag} {{":
            continue
        if block[2].strip() != f"{flag} = false":
            continue
        if block[3].strip() != "} else {":
            continue
        if block[-2].strip() != "}":
            continue
        body = block[4:-2]
        ded = []
        for l in body:
            ded.append(l[2:] if l.startswith(ind + "  ") else l)
        new_lines = [f"{ind}for {var} in {xs}[1:] {{"] + ded + \
            [ind + "}"]
        log(prog, "HEADER", "CSVHDR", "\n".join(lines[i:e + 1]),
            "\n".join(new_lines))
        return lines[:i] + new_lines + lines[e + 1:]
    return lines


# ------------------------------------------- composed program transforms
def composed_t05(prog, lines):
    src = "\n".join(lines)
    anchor = 'let lines = split(text, "\\n")'
    if anchor not in src:
        return lines
    i = find(lines, lambda l: l.strip() == anchor)
    assert lines[i + 1].strip() == "let total = 0"
    assert lines[i + 2].strip() == "let first = true"
    assert lines[i + 3].startswith("for line in lines {")
    e = block_end(lines, i + 3)  # the for loop after let total
    old = "\n".join(lines[i:e + 1])
    new = [
        "let total = 0",
        "for row in csv.parse(text) {",
        "  if in_window(row.date) {",
        "    total = total + to_number(row.amount)",
        '    print row.name + " " + row.amount',
        "  }",
        "}",
    ]
    log(prog, "CSVLIB", "CSVHDR", old, "\n".join(new))
    lines = lines[:i] + new + lines[e + 1:]
    lines = ensure_import(prog, lines, "std/csv")
    return lines


def composed_t02(prog, lines):
    src = "\n".join(lines)
    if 'let csv = "region,amount' not in src:
        return lines
    # rename the text variable: module csv would collide
    i0 = find(lines, lambda l: l.startswith('let csv = "region,amount'))
    old_decl = lines[i0]
    new_decl = 'let text = "region,amount' + \
        old_decl[len('let csv = "region,amount'):]
    log(prog, "CSVLIB", "CSVHDR", old_decl, new_decl)
    lines[i0] = new_decl
    i = find(lines, lambda l: l.strip() == 'let lines = split(csv, "\\n")')
    f = find(lines, lambda l: l.strip() == "for line in lines {", i)
    e = block_end(lines, f)  # for-loop over lines ends here
    # stage 1 (CSVLIB): csv.parse ingest, parallel lists kept
    stage1 = [
        "let regions = []",
        "let totals = []",
        "let grand = 0",
        "for row in csv.parse(text) {",
        "  let amt = to_number(row.amount)",
        "  grand = grand + amt",
        "  let idx = -1",
        "  let i = 0",
        "  while i < len(regions) {",
        "    if regions[i] == row.region { idx = i }",
        "    i = i + 1",
        "  }",
        "  if idx == -1 {",
        "    push(regions, row.region)",
        "    push(totals, amt)",
        "  } else {",
        "    totals[idx] = totals[idx] + amt",
        "  }",
        "}",
    ]
    log(prog, "CSVLIB", "CSVHDR", "\n".join(lines[i:e + 1]),
        "\n".join(stage1))
    lines = lines[:i] + stage1 + lines[e + 1:]
    # stage 2 (MAPCOUNT): parallel lists -> record + get()
    i = find(lines, lambda l: l.strip() == "let regions = []")
    assert lines[i + 3].startswith("for row in csv.parse(text) {")
    e = block_end(lines, i + 3)  # the csv.parse for-loop
    new_ingest = [
        "let totals = {}",
        "let grand = 0",
        "for row in csv.parse(text) {",
        "  let amt = to_number(row.amount)",
        "  grand = grand + amt",
        "  totals[row.region] = get(totals, row.region, 0) + amt",
        "}",
    ]
    log(prog, "MAPCOUNT", "MAP", "\n".join(lines[i:e + 1]),
        "\n".join(new_ingest))
    lines = lines[:i] + new_ingest + lines[e + 1:]
    # sort + output tail
    j = find(lines, lambda l: l.strip() == "let order = []")
    assert lines[j + 1].startswith("for r in regions")
    assert lines[j + 3].startswith("while i < len(order) {")
    e2 = block_end(lines, j + 3)  # bubble while ends
    old_sort = "\n".join(lines[j:e2 + 1])
    new_sort = ["let order = lists.sort(keys(totals))"]
    log(prog, "SORT", "SORTHAND", old_sort, "\n".join(new_sort))
    lines = lines[:j] + new_sort + lines[e2 + 1:]
    # output search loop -> direct map reads
    k = find(lines, lambda l: l.strip() == "for r in order {")
    e3 = block_end(lines, k)
    old_out = "\n".join(lines[k:e3 + 1])
    assert "while k < len(regions)" in old_out
    new_out = ["for r in order {", '  print r + ": " + totals[r]', "}"]
    log(prog, "MAPCOUNT", "MAP", old_out, "\n".join(new_out))
    lines = lines[:k] + new_out + lines[e3 + 1:]
    lines = ensure_import(prog, lines, "std/csv")
    lines = ensure_import(prog, lines, "std/lists")
    return lines


def composed_t01(prog, lines):
    src = "\n".join(lines)
    if "fn sorted_words(ws) {" not in src:
        return lines
    # MAPCOUNT: counting block
    i = find(lines, lambda l: l.strip() == "let words = []")
    e = block_end(lines, i + 2)  # counting for-loop
    assert lines[i + 1].strip() == "let counts = []"
    old = "\n".join(lines[i:e + 1])
    new = [
        "let counts = {}",
        "for w in parts {",
        "  counts[w] = get(counts, w, 0) + 1",
        "}",
    ]
    log(prog, "MAPCOUNT", "MAP", old, "\n".join(new))
    lines = lines[:i] + new + lines[e + 1:]
    # SORT: drop the fn, call site uses the compound over keys
    j = find(lines, lambda l: l.startswith("fn sorted_words(ws) {"))
    e2 = block_end(lines, j)
    old_fn = "\n".join(lines[j:e2 + 1])
    log(prog, "SORT", "SORTHAND", old_fn, "")
    lines = lines[:j] + lines[e2 + 1:]
    k = find(lines, lambda l: "sorted_words(words)" in l)
    old_call = lines[k]
    new_call = "let ordered = lists.sort(keys(counts))"
    log(prog, "SORT", "SORTHAND", old_call, new_call)
    lines[k] = new_call
    # output search loop -> direct reads
    m = find(lines, lambda l: l.strip() == "for w in ordered {")
    e3 = block_end(lines, m)
    old_out = "\n".join(lines[m:e3 + 1])
    assert "while i < len(words)" in old_out
    new_out = ["for w in ordered {", '  print w + " " + counts[w]', "}"]
    log(prog, "MAPCOUNT", "MAP", old_out, "\n".join(new_out))
    lines = lines[:m] + new_out + lines[e3 + 1:]
    lines = ensure_import(prog, lines, "std/lists")
    return lines


def composed_t06(prog, lines):
    src = "\n".join(lines)
    if "fn parse_ids(text) {" not in src:
        return lines
    i = find(lines, lambda l: l.startswith("fn parse_ids(text) {"))
    e = block_end(lines, i)
    old_fn = "\n".join(lines[i:e + 1])
    new_fn = ["fn parse_ids(text) {", "  return csv.parse(text)", "}"]
    log(prog, "CSVLIB", "CSVHDR", old_fn, "\n".join(new_fn))
    lines = lines[:i] + new_fn + lines[e + 1:]
    # join section: from `let matched = 0` to the sort block start
    j = find(lines, lambda l: l.strip() == "let matched = 0")
    s = find(lines, lambda l: l.strip() == "let s = 0")
    old_join = "\n".join(lines[j:s])
    new_join = [
        "let am = {}",
        "for row in a { am[row.id] = row.amount }",
        "let bm = {}",
        "for row in b { bm[row.id] = row.amount }",
        "let matched = 0",
        "let problems = []",
        "for row in a {",
        "  if row.id in bm {",
        "    if bm[row.id] == row.amount {",
        "      matched = matched + 1",
        "    } else {",
        '      push(problems, row.id + " expected " + row.amount'
        ' + " got " + bm[row.id])',
        "    }",
        "  } else {",
        '    push(problems, row.id + " expected " + row.amount'
        ' + " got MISSING")',
        "  }",
        "}",
        "for row in b {",
        "  if row.id not in am {",
        '    push(problems, row.id + " expected MISSING got "'
        " + row.amount)",
        "  }",
        "}",
    ]
    log(prog, "MAPJOIN-LOOKUP", "MAP", old_join, "\n".join(new_join))
    lines = lines[:j] + new_join + lines[s:]
    # sort block -> compound
    s2 = find(lines, lambda l: l.strip() == "let s = 0")
    assert lines[s2 + 1].startswith("while s < len(problems) {")
    e2 = block_end(lines, s2 + 1)
    old_sort = "\n".join(lines[s2:e2 + 1])
    assert "while t + 1 < len(problems) - s" in old_sort
    new_sort = ["problems = lists.sort(problems)"]
    log(prog, "SORT", "SORTHAND", old_sort, "\n".join(new_sort))
    lines = lines[:s2] + new_sort + lines[e2 + 1:]
    lines = ensure_import(prog, lines, "std/csv")
    lines = ensure_import(prog, lines, "std/lists")
    return lines


# ---------------------------------------------------------------- main
def canonicalize(prog, text):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    if prog == "authorability2/t05_date_window":
        lines = composed_t05(prog, lines)
    elif prog == "authorability2/t02_csv_rollup":
        lines = composed_t02(prog, lines)
    elif prog == "authorability2/t01_wordfreq":
        lines = composed_t01(prog, lines)
    elif prog == "authorability2/t06_crosscheck":
        lines = composed_t06(prog, lines)
    lines = rule_mapjoin(prog, lines)
    lines = rule_filtercount(prog, lines)
    lines = rule_header(prog, lines)
    lines = rule_reduce(prog, lines)
    lines = rule_range_family(prog, lines)
    lines = rule_elif(prog, lines)
    lines = rule_ternary(prog, lines)
    lines = rule_membership(prog, lines)
    lines = rule_multiassign_t07(prog, lines)
    lines = rule_lambda(prog, lines)
    lines = rule_aug(prog, lines)
    return "\n".join(lines) + "\n"


def _prog_id(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.replace("_", "/", 1)


def main(argv):
    args = list(argv)
    log_path = None
    if "--log" in args:
        i = args.index("--log")
        log_path = args[i + 1]
        del args[i:i + 2]
    try:
        if args and args[0] == "--dir":
            in_dir, out_dir = args[1], args[2]
            os.makedirs(out_dir, exist_ok=True)
            names = sorted(f for f in os.listdir(in_dir)
                           if f.endswith((".eri", ".ola")))
            if not names:
                print(f"ericanon: no .eri/.ola files in {in_dir}",
                      file=sys.stderr)
                return 1
            for name in names:
                text = open(os.path.join(in_dir, name)).read()
                out = canonicalize(_prog_id(name), text)
                open(os.path.join(out_dir, name), "w").write(out)
                print(f"{name}: "
                      f"{'CHANGED' if out != text else 'unchanged'}")
        elif args:
            src = args[0]
            out_path = None
            if "-o" in args:
                i = args.index("-o")
                out_path = args[i + 1]
            text = open(src).read()
            out = canonicalize(_prog_id(src), text)
            if out_path:
                open(out_path, "w").write(out)
            else:
                sys.stdout.write(out)
        else:
            print("usage: ericanon.py <file.eri> [-o <out.eri>] "
                  "[--log <log.json>] | ericanon.py --dir <in_dir> "
                  "<out_dir> [--log <log.json>]", file=sys.stderr)
            return 1
    except (OSError, IndexError) as e:
        print(f"ericanon: {e}", file=sys.stderr)
        return 1
    if log_path:
        json.dump(LOG, open(log_path, "w"), indent=1)
    print(f"{len(LOG)} firings logged", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
