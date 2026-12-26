#!/usr/bin/env python3
"""Bridge engine artifact: the LOCAL conductor for the GPU training
exhibit (SPEC §16, remote-engine case).

Under the bridge, THIS file is the engine: its SHA-256 is the
engine identity sealed in the bridge receipt. What it does, in
order, with no step hidden from the record:

  1. hashes the dataset (the bridge-declared input, in cwd) and the
     remote engine script (gpu_train_engine.py, beside this file)
     BEFORE anything is uploaded;
  2. opens an interactive session to the RunPod pod through the
     RunPod SSH gateway (the pod's exposed-TCP endpoint never
     answered; the gateway route is the one that lands — see
     EXPANSION-BRIDGE-REPORT.md, Exhibit 1-GPU addendum);
  3. uploads dataset + remote engine as base64, then verifies the
     pod-side SHA-256 of both against the sealed local hashes —
     a mismatch aborts BEFORE any training runs;
  4. runs the remote engine on the pod (it asserts CUDA itself and
     refuses to fall back to CPU);
  5. downloads the model + metrics artifacts and writes them to
     the argv output paths in cwd, where the bridge hashes and
     seals them as this run's outputs;
  6. asserts the metrics artifact's device record names the pod's
     GPU (device_type "cuda") — otherwise exits nonzero.

Transport is the gateway's interactive PTY only (stdlib pty driver;
the gateway refuses non-PTY exec channels). Nothing else from the
local tree is uploaded — dataset + remote engine only.

Usage (argv from the bridge): run_gpu_engine.py <dataset.csv>
<model.json> <metrics.json> <seed> <epochs>
Exit codes: 0 ok; 2 transport/session failure; 3 pod-side hash
mismatch (aborted pre-run); 4 remote training failed; 5 device
assertion failed on the returned metrics.
"""
import base64
import hashlib
import json
import os
import pty
import re
import select
import subprocess
import sys
import time

POD_USER = "8hzeleyayajjtv-64411665@ssh.runpod.io"
POD_DIR = "/root/eri-gpu-exhibit"
PROXY = "python3 /home/hatch/workspace/tools/proxy_connect.py %h %p"
KEY = os.path.expanduser("~/.ssh/id_ed25519")
DEADLINE_S = 105  # the bridge kills engines at 120 s; stay inside

ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07"
                  r"|\x1b[()][0-9A-B]|\x1b[=>]")
PROMPT0 = re.compile(r"root@[0-9a-f]+:[^\n]*# $")
PROMPT = "ERIPROMPT> "


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class Pod:
    def __init__(self, deadline):
        self.deadline = deadline
        master, slave = pty.openpty()
        self.master = master
        cmd = ["ssh", "-tt",
               "-o", f"ProxyCommand={PROXY}",
               "-o", "ConnectTimeout=25",
               "-o", "StrictHostKeyChecking=accept-new",
               "-i", KEY, POD_USER]
        self.p = subprocess.Popen(cmd, stdin=slave, stdout=slave,
                                  stderr=slave, close_fds=True)
        os.close(slave)
        os.set_blocking(master, False)
        self.raw = b""
        self._pump_until(lambda t: PROMPT0.search(t))
        self.cmd("export PS1='ERIPROMPT> '")
        self.cmd("stty -echo; stty cols 4096")

    def _clean(self):
        return ANSI.sub("", self.raw.decode("utf-8", "replace"))

    def _pump_until(self, pred):
        while time.time() < self.deadline:
            if pred(self._clean()):
                return
            r, _, _ = select.select([self.master], [], [], 0.25)
            if r:
                try:
                    chunk = os.read(self.master, 65536)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                self.raw += chunk
        raise TimeoutError("pod session: deadline or EOF waiting for output")

    def cmd(self, line, check_rc=True):
        """Run one command line; return (rc, output-before-prompt)."""
        start = len(self._clean())
        full = line + ("; echo ERIRC=$?" if check_rc else "")
        os.write(self.master, (full + "\n").encode())
        self._pump_until(lambda t: t[start:].rstrip().endswith(PROMPT)
                         or (start < len(t) and PROMPT in t[start:]))
        text = self._clean()[start:]
        idx = text.rfind(PROMPT)
        body = text[:idx] if idx >= 0 else text
        rc = None
        m = re.search(r"ERIRC=(\d+)", body)
        if m:
            rc = int(m.group(1))
            body = body[:m.start()] + body[m.end():]
        # drop the echoed command line itself (echo was on for cmd #1)
        nl = body.find("\n")
        if nl >= 0 and line.split(";")[0][:20] in body[:nl + 1]:
            body = body[nl + 1:]
        return rc, body

    def upload(self, local_bytes, remote_name):
        b64 = base64.b64encode(local_bytes).decode()
        rc, _ = self.cmd(f": > {POD_DIR}/{remote_name}.b64")
        if rc != 0:
            raise RuntimeError(f"upload init failed rc={rc}")
        for i in range(0, len(b64), 1200):
            rc, _ = self.cmd(
                f"printf '%s' '{b64[i:i + 1200]}' >> {POD_DIR}/{remote_name}.b64")
            if rc != 0:
                raise RuntimeError(f"upload chunk failed rc={rc}")
        rc, _ = self.cmd(f"base64 -d {POD_DIR}/{remote_name}.b64 > "
                         f"{POD_DIR}/{remote_name}")
        if rc != 0:
            raise RuntimeError(f"upload decode failed rc={rc}")

    def remote_sha(self, remote_name):
        rc, out = self.cmd(f"sha256sum {POD_DIR}/{remote_name}")
        m = re.search(r"\b([0-9a-f]{64})\b", out)
        if rc != 0 or not m:
            raise RuntimeError(f"remote sha failed rc={rc}: {out!r}")
        return m.group(1)

    def download(self, remote_name):
        rc, out = self.cmd(f"echo DLB64BEGIN; base64 -w0 "
                           f"{POD_DIR}/{remote_name}; echo; echo DLB64END")
        m = re.search(r"DLB64BEGIN\s*([A-Za-z0-9+/=\s]+?)\s*DLB64END", out)
        if rc != 0 or not m:
            raise RuntimeError(f"download failed rc={rc}")
        return base64.b64decode(re.sub(r"\s+", "", m.group(1)))

    def close(self):
        try:
            os.write(self.master, b"exit\n")
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()


def main():
    dataset, model_out, metrics_out = sys.argv[1], sys.argv[2], sys.argv[3]
    seed, epochs = sys.argv[4], sys.argv[5]
    here = os.path.dirname(os.path.abspath(__file__))
    remote_engine = os.path.join(here, "gpu_train_engine.py")
    ds_bytes = open(dataset, "rb").read()
    eng_bytes = open(remote_engine, "rb").read()
    ds_sha = sha_bytes(ds_bytes)
    eng_sha = sha_bytes(eng_bytes)
    deadline = time.time() + DEADLINE_S
    pod = Pod(deadline)
    try:
        rc, _ = pod.cmd(f"mkdir -p {POD_DIR}")
        if rc != 0:
            print(f"mkdir on pod failed rc={rc}", file=sys.stderr)
            return 2
        pod.upload(ds_bytes, "data.csv")
        pod.upload(eng_bytes, "gpu_train_engine.py")
        # hash-and-seal BEFORE the run: pod-side bytes must equal
        # the sealed local bytes, or nothing executes.
        if pod.remote_sha("data.csv") != ds_sha:
            print("pod-side dataset hash != sealed dataset hash; "
                  "aborting before any run", file=sys.stderr)
            return 3
        if pod.remote_sha("gpu_train_engine.py") != eng_sha:
            print("pod-side engine hash != sealed engine hash; "
                  "aborting before any run", file=sys.stderr)
            return 3
        rc, out = pod.cmd(
            f"cd {POD_DIR} && python3 gpu_train_engine.py data.csv "
            f"model.json metrics.json {seed} {epochs}")
        if rc != 0:
            print(f"remote training failed rc={rc}: {out.strip()[-400:]}",
                  file=sys.stderr)
            return 4
        model_b = pod.download("model.json")
        metrics_b = pod.download("metrics.json")
    finally:
        pod.close()
    metrics = json.loads(metrics_b.decode())
    if metrics.get("device_type") != "cuda" or "RTX 4090" not in \
            metrics.get("device", ""):
        print(f"device assertion failed on returned metrics: {metrics}",
              file=sys.stderr)
        return 5
    with open(model_out, "wb") as f:
        f.write(model_b)
    with open(metrics_out, "wb") as f:
        f.write(metrics_b)
    print(f"gpu-trained device={metrics['device']} "
          f"accuracy={metrics['accuracy']} "
          f"remote_engine_sha256={eng_sha} dataset_sha256={ds_sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
