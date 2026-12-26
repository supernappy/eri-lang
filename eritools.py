#!/usr/bin/env python3
"""eritools — Eri's agent tool interface: the foundation layer.

A tool server any AI can call to author in Ola, speaking the Model
Context Protocol (MCP) over stdio — JSON-RPC 2.0, one message per
line, standard library only, no dependencies. It exposes the loop
the language was designed for:

    draft → eri_check (structured faults, nothing runs)
          → repair from the fault JSON alone
          → eri_run (receipts testify) → eri_verify / eri_replay
          → eri_forge (the same loop, driven to a verdict)
          → eri_scatter / eri_assemble (Genologos)

Every tool returns machine-readable JSON. Every failure is a
structured fault ({kind, message}) — never a traceback, on either
side of the protocol. Domain outcomes ride in the payload's "ok"
field; JSON-RPC errors are reserved for protocol misuse.

SAFETY: checking and running must never touch the caller's real
world by accident. Unless a call passes an explicit `workspace`
directory, all ledger / commons / fragments state lands in a
throwaway sandbox this server creates at startup, and receipts are
signed under a sandbox identity kept there too. Passing `workspace`
is the caller's explicit decision to work in a real place.

Usage:  python3 eritools.py [--home DIR]
        (the sandbox home can also be set with OLA_TOOLS_HOME)
"""
import sys, os, json, hashlib, tempfile, subprocess, uuid

# The tool server signs testimony under its own sandbox identity
# unless the operator already named one — decide before eriid is
# imported, because it reads OLA_IDENTITY once, at import time.
_argv0 = sys.argv[1:]
if "--home" in _argv0:
    _TOOLS_HOME = _argv0[_argv0.index("--home") + 1]
else:
    _TOOLS_HOME = os.environ.get("OLA_TOOLS_HOME") or \
        tempfile.mkdtemp(prefix="ola-tools-")
for _sub in ("ledger", "commons", "fragments", "work"):
    os.makedirs(os.path.join(_TOOLS_HOME, _sub), exist_ok=True)
if "OLA_IDENTITY" not in os.environ:
    os.environ["OLA_IDENTITY"] = os.path.join(_TOOLS_HOME,
                                              "identity.json")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eri3            # noqa: E402  (chain hashing, interpreter core)
import eri4            # noqa: F401,E402  (the checker — same process)
import eriid           # noqa: E402
import erigen          # noqa: E402
import eriforge        # noqa: E402  (the vow gate — one mechanism, both drivers)

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
SERVER_NAME = "ola-tools"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
RUN_TIMEOUT = 60
CHECK_TIMEOUT = 30

# ---------------------------------------------------------------- sandbox
def _state_dirs(workspace=None):
    """The (ledger, commons, fragments) a call may touch: the
    caller's named workspace, or this server's sandbox."""
    base = workspace or _TOOLS_HOME
    dirs = {}
    for key, sub in (("OLA_LEDGER", "ledger"),
                     ("OLA_COMMONS", "commons"),
                     ("OLA_FRAGMENTS", "fragments")):
        d = os.path.join(base, sub)
        os.makedirs(d, exist_ok=True)
        dirs[key] = d
    return dirs

def _child_env(workspace=None):
    env = dict(os.environ)
    env.update(_state_dirs(workspace))
    env["OLA_IDENTITY"] = os.environ["OLA_IDENTITY"]
    return env

_counter = [0]

def _work_file(tag, suffix):
    _counter[0] += 1
    d = os.path.join(_TOOLS_HOME, "work")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{tag}-{_counter[0]}{suffix}")

def _fault(kind, message):
    return {"ok": False, "fault": {"kind": kind, "message": message}}

# ---------------------------------------------------------------- eri_check
def tool_check(args):
    src = args.get("source")
    if not isinstance(src, str):
        return _fault("input", "eri_check needs a 'source' string")
    path = _work_file("check", ".ola")
    with open(path, "w") as f:
        f.write(src)
    try:
        r = subprocess.run(
            [PY, os.path.join(ROOT, "eri4.py"), "check", path,
             "--json"],
            capture_output=True, text=True,
            env=_child_env(args.get("workspace")),
            timeout=CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        return _fault("timeout",
                      f"the checker did not finish in "
                      f"{CHECK_TIMEOUT}s")
    try:
        result = json.loads(r.stdout)
    except json.JSONDecodeError:
        return _fault("driver",
                      "the checker produced no structured verdict: "
                      + (r.stdout + r.stderr).strip()[:400])
    return result

# ---------------------------------------------------------------- eri_run
def _clean_stdout(text):
    """The CLI announces its receipt bookkeeping on stdout; a tool
    caller wants the program's own output, so those two lines go."""
    keep = []
    for line in text.splitlines():
        if line.startswith("⛓ ") or line.startswith("✍ "):
            continue
        keep.append(line)
    return "\n".join(keep) + ("\n" if keep else "")

def _run_program(source, workspace=None, tag="run"):
    """Run one program in a state sandbox via the proven CLI path.
    Returns the eri_run-shaped payload (also used by eri_forge's
    ship step)."""
    path = _work_file(tag, ".ola")
    with open(path, "w") as f:
        f.write(source)
    try:
        r = subprocess.run(
            [PY, os.path.join(ROOT, "eri3.py"), path, "--receipts"],
            capture_output=True, text=True,
            env=_child_env(workspace), timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return _fault("timeout",
                      f"the program did not finish in "
                      f"{RUN_TIMEOUT}s (the interpreter's own loop "
                      f"cap still applies inside that window)")
    payload = {"ok": r.returncode == 0,
               "stdout": _clean_stdout(r.stdout),
               "exit_code": r.returncode}
    receipts_path = path + ".receipts.json"
    if os.path.exists(receipts_path):
        with open(receipts_path) as f:
            receipts = json.load(f)
        payload["receipts"] = receipts
        payload["chain_head"] = receipts[-1]["hash"] if receipts \
            else "GENESIS"
    sig_path = receipts_path.replace(".receipts.json",
                                     ".receipts.sig.json")
    if "receipts" in payload and os.path.exists(sig_path):
        with open(sig_path) as f:
            payload["signature"] = json.load(f)
    if r.returncode != 0:
        lines = [l for l in r.stderr.splitlines() if l.strip()]
        msg = lines[0] if lines else "the program failed"
        if msg.startswith("ola: "):
            msg = msg[len("ola: "):]
        payload["fault"] = {"kind": "runtime", "message": msg}
    return payload

def tool_run(args):
    src = args.get("source")
    if not isinstance(src, str):
        return _fault("input", "eri_run needs a 'source' string")
    return _run_program(src, args.get("workspace"))

# ---------------------------------------------------------------- eri_verify
def tool_verify(args):
    receipts = args.get("receipts")
    if not isinstance(receipts, list):
        return _fault("input",
                      "eri_verify needs 'receipts' (the array a run "
                      "returned)")
    prev = "GENESIS"
    try:
        for i, e in enumerate(receipts):
            h = eri3._chain_hash(e["i"], e["kind"], e["detail"],
                                 e["prev"], e.get("data"))
            if e["prev"] != prev or e["hash"] != h:
                return {"ok": False, "valid": False,
                        "broken_at": i, "entries": len(receipts),
                        "fault": {"kind": "chain",
                                  "message":
                                  f"receipt chain broken at entry "
                                  f"{i} ({e.get('kind')}: "
                                  f"{e.get('detail')}) — the record "
                                  f"was rewritten"}}
            prev = h
    except (KeyError, TypeError, AttributeError) as e:
        return _fault("input",
                      f"a receipt entry is malformed ({e})")
    out = {"ok": True, "valid": True, "entries": len(receipts),
           "head": prev, "signed_by": None, "signature_ok": None}
    sig = args.get("signature")
    if sig:
        try:
            pk = bytes.fromhex(sig["pubkey"])
            s = bytes.fromhex(sig["signature"])
            ok = sig.get("head") == prev and \
                eriid.checkvalid(s, prev.encode(), pk)
        except (ValueError, KeyError, TypeError):
            ok = False
        try:
            out["signed_by"] = eriid.fingerprint(
                bytes.fromhex(sig["pubkey"]))
        except Exception:
            out["signed_by"] = None
        out["signature_ok"] = ok
        if not ok:
            out["ok"] = False
            out["fault"] = {"kind": "signature",
                            "message": "the named author did not "
                                       "sign this chain head"}
    return out

# ---------------------------------------------------------------- eri_replay
def tool_replay(args):
    src = args.get("source")
    receipts = args.get("receipts")
    if not isinstance(src, str) or not isinstance(receipts, list):
        return _fault("input",
                      "eri_replay needs 'source' and 'receipts'")
    path = _work_file("replay", ".ola")
    with open(path, "w") as f:
        f.write(src)
    rpath = path + ".receipts.json"
    with open(rpath, "w") as f:
        json.dump(receipts, f, indent=1)
    sig = args.get("signature")
    if sig:
        with open(path + ".receipts.sig.json", "w") as f:
            json.dump(sig, f, indent=1)
    try:
        r = subprocess.run(
            [PY, os.path.join(ROOT, "eri3.py"), "replay", path,
             rpath],
            capture_output=True, text=True,
            env=_child_env(args.get("workspace")),
            timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return _fault("timeout",
                      f"the replay did not finish in {RUN_TIMEOUT}s")
    text = (r.stdout + r.stderr).strip()
    first = text.splitlines()[0] if text else ""
    if "REPLAY PROVEN" in text:
        outcome = "proven"
    elif "REPLAY DIVERGED" in text:
        outcome = "diverged"
    elif "REPLAY REFUSED" in text:
        outcome = "refused"
    else:
        outcome = "error"
    return {"ok": outcome == "proven", "proven": outcome == "proven",
            "outcome": outcome, "message": first,
            "detail": text}

# ---------------------------------------------------------------- eri_forge
FORGE_MAX_ROUNDS = 6
_forge_sessions = {}

def _forge_packet(name, spec, round_no, result, code):
    """The repair packet — eriforge's format, verbatim in spirit:
    spec, faults JSON, current program, rules of engagement. The
    packet is the interface; any model can sit in the seat."""
    return f"""# REPAIR PACKET — {name}, round {round_no}

## Spec (the intent — do not change it)
{spec}

## Faults (from the Ola checker — repair exactly these)
```json
{json.dumps(result, indent=1)}
```

## Current program
```ola
{code}```

## Instructions for the model in the seat
Return the COMPLETE repaired program. Fix only what the faults name.
Keep the vows and examples intact unless a fault names them — they are
the spec in machine-checkable form. Do not weaken a vow or delete an
example to make a fault go away; that is cheating the spec — and it
no longer works: the driver's vow gate mechanically compares every
repair against the seated program, and REFUSES one that removes a
vow, relaxes a vow's terms, or deletes an example.
"""

def tool_forge(args):
    spec = args.get("spec")
    src = args.get("source")
    if not isinstance(spec, str) or not isinstance(src, str):
        return _fault("input",
                      "eri_forge needs 'spec' and 'source' (the "
                      "current draft or repair)")
    max_rounds = args.get("max_rounds") or FORGE_MAX_ROUNDS
    fid = args.get("forge_id")
    if fid and fid in _forge_sessions:
        sess = _forge_sessions[fid]
        if sess["spec"] != spec:
            return _fault("input",
                          "this forge session's spec is fixed — "
                          "start a new session to change the intent")
    else:
        fid = uuid.uuid4().hex[:12]
        sess = {"spec": spec, "round": 0, "history": []}
        _forge_sessions[fid] = sess
    # THE VOW GATE (eriforge.vow_problems — the same mechanism as
    # the CLI driver): a repair that weakens a vow against the
    # session's seated program is refused before it is seated,
    # checked, or counted as a round.
    if "source" in sess:
        problems = eriforge.vow_problems(sess["source"], src)
        if problems:
            return _fault(
                "vow", "the repair weakens a vow and is refused: "
                + "; ".join(problems))
    sess["source"] = src
    sess["round"] += 1
    d = os.path.join(_TOOLS_HOME, "work", f"forge-{fid}")
    os.makedirs(d, exist_ok=True)
    program = os.path.join(d, "program.ola")
    with open(program, "w") as f:
        f.write(src)
    try:
        r = subprocess.run(
            [PY, os.path.join(ROOT, "eri4.py"), "check", program,
             "--json"],
            capture_output=True, text=True, cwd=d,
            env=_child_env(args.get("workspace")),
            timeout=CHECK_TIMEOUT)
        result = json.loads(r.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return _fault("driver", "the checker produced no structured "
                                "verdict for the forge")
    if result.get("ok"):
        sess["history"].append({"round": sess["round"], "faults": []})
        run = _run_program(src, args.get("workspace"),
                           tag=f"forge-{fid}")
        return {"ok": True, "status": "verified", "forge_id": fid,
                "round": sess["round"], "program": src,
                "checks_passed": result.get("checks_passed"),
                "powers": result.get("powers"),
                "history": sess["history"],
                "run": {"stdout": run.get("stdout"),
                        "chain_head": run.get("chain_head"),
                        "ok": run.get("ok")}}
    faults = result.get("faults", [])
    sess["history"].append(
        {"round": sess["round"],
         "faults": [f["kind"] for f in faults]})
    if sess["round"] >= max_rounds:
        return {"ok": False, "status": "stuck", "forge_id": fid,
                "round": sess["round"], "faults": faults,
                "history": sess["history"]}
    packet = _forge_packet(fid, spec, sess["round"], result, src)
    with open(os.path.join(d, "packet.md"), "w") as f:
        f.write(packet)
    return {"ok": False, "status": "needs_repair", "forge_id": fid,
            "round": sess["round"], "faults": faults,
            "packet": packet, "history": sess["history"]}

# ------------------------------------------------------- eri_scatter/assemble
def tool_scatter(args):
    src = args.get("source")
    if not isinstance(src, str):
        return _fault("input", "eri_scatter needs a 'source' string")
    try:
        frags, template = erigen.scatter(
            src.encode(),
            decoys=int(args.get("decoys", 12)),
            one_use=bool(args.get("one_use", False)))
    except Exception as e:
        return _fault(type(e).__name__, str(e)[:400])
    return {"ok": True, "fragments": frags, "template": template,
            "source_sha256": frags["source_sha256"],
            "fragments_name": erigen.fragments_name(frags),
            "template_id": erigen.template_id(template),
            "warning": "the template is the asset — whoever holds "
                       "it can rebuild the program. The fragments "
                       "are safe to publish; the template is not."}

def tool_assemble(args):
    frags = args.get("fragments")
    template = args.get("template")
    if not isinstance(frags, dict) or not isinstance(template, dict):
        return _fault("input",
                      "eri_assemble needs 'fragments' and "
                      "'template' documents (from eri_scatter)")
    try:
        source = erigen.assemble(frags, template)
    except ValueError as e:
        return _fault("assembly", str(e))
    except Exception as e:
        return _fault(type(e).__name__, str(e)[:400])
    return {"ok": True, "source": source.decode(),
            "source_sha256":
                hashlib.sha256(source).hexdigest()}

# ---------------------------------------------------------------- tool table
def _schema(properties, required):
    return {"type": "object", "properties": properties,
            "required": required}

TOOLS = [
    {"name": "eri_check",
     "description": "Run Ola's checker over a program WITHOUT "
                    "running it: grant coverage, undefined names "
                    "(with did-you-mean), arity, vow scope, shape "
                    "completeness — then definitions + examples "
                    "only. Returns {ok, faults:[{kind, message}]} "
                    "or {ok, powers, checks_passed, examples}. "
                    "Repair from the fault JSON alone.",
     "inputSchema": _schema(
         {"source": {"type": "string",
                     "description": "the Ola program text"},
          "workspace": {"type": "string",
                        "description": "optional state directory; "
                                       "default is the server "
                                       "sandbox"}},
         ["source"]),
     "handler": tool_check},
    {"name": "eri_run",
     "description": "Run an Ola program in a state sandbox and "
                    "return its stdout plus its signed receipt "
                    "chain. A runtime failure returns ok:false "
                    "with a structured fault and the failed run's "
                    "receipts (failed testimony is sealed too).",
     "inputSchema": _schema(
         {"source": {"type": "string"},
          "workspace": {"type": "string",
                        "description": "optional state directory; "
                                       "default is the server "
                                       "sandbox"}},
         ["source"]),
     "handler": tool_run},
    {"name": "eri_verify",
     "description": "Verify a receipt chain returned by eri_run: "
                    "recompute every hash link and, when a "
                    "signature record is supplied, check the "
                    "author's signature over the chain head.",
     "inputSchema": _schema(
         {"receipts": {"type": "array",
                       "description": "the receipts array"},
          "signature": {"type": "object",
                        "description": "optional signature record "
                                       "from the same run"}},
         ["receipts"]),
     "handler": tool_verify},
    {"name": "eri_replay",
     "description": "Re-execute a program from its receipts "
                    "alone: powers answer from testimony, nothing "
                    "touches the world twice, and the replay only "
                    "proves if the regenerated chain is "
                    "byte-identical.",
     "inputSchema": _schema(
         {"source": {"type": "string"},
          "receipts": {"type": "array"},
          "signature": {"type": "object"},
          "workspace": {"type": "string"}},
         ["source", "receipts"]),
     "handler": tool_replay},
    {"name": "eri_forge",
     "description": "One seat in the Forge loop: give a spec and "
                    "a draft (or a repair, with the forge_id from "
                    "the previous reply). Returns verified (with "
                    "the program and its run testimony), "
                    "needs_repair (with the repair packet: spec + "
                    "faults JSON + program + rules), or stuck "
                    "after the round cap — honestly, with the "
                    "final faults.",
     "inputSchema": _schema(
         {"spec": {"type": "string"},
          "source": {"type": "string"},
          "forge_id": {"type": "string",
                       "description": "session id from the "
                                      "previous eri_forge reply"},
          "max_rounds": {"type": "integer",
                         "description": "round cap (default 6)"},
          "workspace": {"type": "string"}},
         ["spec", "source"]),
     "handler": tool_forge},
    {"name": "eri_scatter",
     "description": "Genologos: scatter a program into encrypted, "
                    "shuffled fragments mixed with decoys (safe "
                    "to publish) plus the signed template that "
                    "alone can rebuild it. The template is the "
                    "asset — treat it like a private key.",
     "inputSchema": _schema(
         {"source": {"type": "string"},
          "decoys": {"type": "integer"},
          "one_use": {"type": "boolean"}},
         ["source"]),
     "handler": tool_scatter},
    {"name": "eri_assemble",
     "description": "Genologos: rebuild a program from a "
                    "fragments document and its template. Refuses "
                    "(structured fault) if a fragment was altered, "
                    "the template was forged, or the rebuild does "
                    "not match the signed source hash.",
     "inputSchema": _schema(
         {"fragments": {"type": "object"},
          "template": {"type": "object"}},
         ["fragments", "template"]),
     "handler": tool_assemble},
]
_HANDLERS = {t["name"]: t["handler"] for t in TOOLS}

# ---------------------------------------------------------------- MCP stdio
def _public_tool(t):
    return {"name": t["name"], "description": t["description"],
            "inputSchema": t["inputSchema"]}

def dispatch(msg):
    """One parsed JSON-RPC message -> response dict, or None for
    notifications. Never raises."""
    method = msg.get("method")
    mid = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        offered = params.get("protocolVersion")
        version = offered if offered in PROTOCOL_VERSIONS \
            else PROTOCOL_VERSIONS[0]
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME,
                           "version": SERVER_VERSION}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "tools": [_public_tool(t) for t in TOOLS]}}
    if method == "tools/call":
        name = params.get("name")
        handler = _HANDLERS.get(name)
        if handler is None:
            return {"jsonrpc": "2.0", "id": mid, "error": {
                "code": -32602,
                "message": f"unknown tool '{name}' — tools/list "
                           f"names what exists"}}
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return {"jsonrpc": "2.0", "id": mid, "error": {
                "code": -32602,
                "message": "tool arguments must be an object"}}
        try:
            payload = handler(args)
        except Exception as e:  # the server never dies on a call
            payload = _fault("internal",
                             f"{type(e).__name__}: "
                             f"{str(e)[:300]}")
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text",
                         "text": json.dumps(payload)}],
            "isError": False}}
    if mid is None:
        return None  # a notification we do not act on
    return {"jsonrpc": "2.0", "id": mid, "error": {
        "code": -32601,
        "message": f"method '{method}' not found — this server "
                   f"speaks initialize, ping, tools/list, "
                   f"tools/call"}}

def main():
    _, pk = eriid.load_identity()
    print(f"{SERVER_NAME} {SERVER_VERSION} — sandbox "
          f"{_TOOLS_HOME}, signing as {eriid.fingerprint(pk)}",
          file=sys.stderr)
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32700,
                "message": "parse error — messages are one JSON "
                           "object per line"}}
            out.write(json.dumps(resp) + "\n")
            out.flush()
            continue
        try:
            resp = dispatch(msg)
        except Exception as e:  # belt and braces: never a traceback
            resp = {"jsonrpc": "2.0", "id": msg.get("id"),
                    "error": {"code": -32603,
                              "message": f"internal error "
                                         f"({type(e).__name__})"}}
        if resp is not None:
            out.write(json.dumps(resp) + "\n")
            out.flush()
    return 0

if __name__ == "__main__":
    sys.exit(main())
