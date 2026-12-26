#!/usr/bin/env python3
"""Exhibit 1-GPU runner (SPEC §16, remote-engine case): the CPU
training exhibit's check-shape, conducted against a live RunPod
GPU pod through run_gpu_engine.py. Deliberately NOT part of
prove_bridge.py — the hermetic suite must never depend on a live
pod. Run manually when the pod is up; it prints PASS/FAIL per
check and exits nonzero on any failure.

Checks (mirroring prove_bridge's (train) section):
  run succeeds under the bridge; one bridge receipt sealed;
  engine identity = the wrapper artifact's SHA-256; the dataset
  hash sealed BEFORE upload == the CPU exhibit's dataset
  (93cfb76e...); argv sealed; model + metrics hashes sealed and
  true; the accuracy Eri printed == the sealed metrics artifact;
  the metrics artifact's own device record names the pod's GPU
  (device_type cuda, "RTX 4090"); verify VALID; tampered model
  artifact's re-hash mismatches the sealed hash; replay proven
  with the engine artifact physically absent under a hostile
  ceiling, chain head identical.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "proofs", "bridge")
EXH = os.path.join(SRC, "exhibits")
PY = sys.executable
FAIL = []
CPU_DATASET_SHA = ("93cfb76e31b5faeab8a2c334d583960ff6e663daee79727805893af3c9145562")


def run(cmd, cwd, env_extra=None, timeout=300):
    env = dict(os.environ)
    for k in list(env):
        if k.startswith(("ERI_BRIDGE", "ERI_HAND")) or k == "OLA_IDENTITY":
            del env[k]
    if env_extra:
        env.update(env_extra)
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                       text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def check(label, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + label +
          (f" - {extra}" if extra and not cond else ""))
    if not cond:
        FAIL.append(label)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def stage_exhibit(name):
    d = tempfile.mkdtemp(prefix="eri-bridge-gpu-")
    src = os.path.join(EXH, name)
    for f in os.listdir(src):
        shutil.copy(os.path.join(src, f), os.path.join(d, f))
    return d


def bridge_entries(receipts_path):
    rec = json.load(open(receipts_path))
    return rec, [e for e in rec
                 if e["detail"].startswith("bridge run ")]


def main():
    t0 = time.time()
    print(f"pod-clock window opens (local): "
          f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t0))}")
    d = stage_exhibit("train-gpu")
    prog = os.path.join(d, "train_gpu.ola")
    rc, out, err = run([PY, os.path.join(ROOT, "eri3.py"), prog,
                        "--receipts"], d)
    check("(gpu) testified GPU training run succeeds", rc == 0,
          err + out[-500:])
    if rc != 0:
        print("FAILURES:", FAIL)
        return 1
    wall = time.time() - t0
    print(f"conducted run wall (local, incl. interpreter): {wall:.1f}s")
    rec, bent = bridge_entries(prog + ".receipts.json")
    check("(gpu) one bridge receipt sealed", len(bent) == 1)
    data = json.loads(bent[0]["data"])
    check("(gpu) engine identity = the wrapper artifact's SHA-256",
          data["engine"] == "train-gpu"
          and data["engine_sha256"] == sha(os.path.join(
              d, "run_gpu_engine.py"))
          and data["engine_sha256"] in bent[0]["detail"],
          bent[0]["detail"])
    check("(gpu) dataset hash sealed == CPU exhibit dataset "
          "(93cfb76e...)",
          data["inputs"] == [{"path": "data.csv",
                              "sha256": CPU_DATASET_SHA}]
          and data["inputs"][0]["sha256"] == sha(
              os.path.join(d, "data.csv"))
          and data["argv"] == ["data.csv", "model.json",
                               "metrics.json", "7", "200"]
          and data["exit"] == 0 and "wall_ms" in data
          and "wall_ms" not in bent[0]["detail"], str(data))
    print(f"bridge-sealed engine wall_ms: {data['wall_ms']}")
    outs = {o["path"]: o["sha256"] for o in data["outputs"]}
    check("(gpu) model + metrics artifact hashes sealed and true",
          outs.get("model.json") == sha(os.path.join(d, "model.json"))
          and outs.get("metrics.json") == sha(
              os.path.join(d, "metrics.json")), str(outs))
    metrics = json.load(open(os.path.join(d, "metrics.json")))
    check("(gpu) quality figure printed by Eri == metrics artifact",
          f'"accuracy": {metrics["accuracy"]}' in out
          or str(metrics["accuracy"]) in out, out)
    check("(gpu) metrics artifact records the pod GPU by name "
          "(device_type cuda)",
          metrics.get("device_type") == "cuda"
          and "RTX 4090" in metrics.get("device", "")
          and metrics.get("n") == 60, str(metrics))
    print(f"GPU metrics: accuracy={metrics['accuracy']} "
          f"device={metrics['device']} torch={metrics['torch_version']}")
    model_sha = outs["model.json"]
    metrics_sha = outs["metrics.json"]
    print(f"sealed model sha256: {model_sha}")
    print(f"sealed metrics sha256: {metrics_sha}")
    head = rec[-1]["hash"]
    rc, out_v, err_v = run([PY, os.path.join(ROOT, "eri3.py"),
                            "verify", prog + ".receipts.json"], d)
    check("(gpu) verify VALID", rc == 0 and "VALID" in out_v,
          out_v + err_v)
    with open(os.path.join(d, "model.json"), "a") as f:
        f.write(" ")
    check("(gpu) tampered model artifact: re-hash mismatches the "
          "sealed output hash (named)",
          sha(os.path.join(d, "model.json")) != model_sha,
          "model.json re-hash still equals the sealed hash")
    os.remove(os.path.join(d, "run_gpu_engine.py"))
    rc, out_r, err_r = run([PY, os.path.join(ROOT, "eri3.py"),
                            "replay", prog, prog + ".receipts.json"], d,
                           {"ERI_BRIDGE_ROOT": "/nonexistent-nowhere",
                            "ERI_BRIDGE_ALLOW": "no-such-engine"})
    check("(gpu) replay proven with the engine absent, ceiling hostile",
          rc == 0 and "REPLAY PROVEN" in out_r, out_r + err_r)
    check("(gpu) replay head identical",
          f"chain head {head[:16]}" in out_r, out_r)
    print(f"pod-clock window closes (local): "
          f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")
    print(f"staged exhibit dir (kept for inspection): {d}")
    if FAIL:
        print("FAILURES:", FAIL)
        return 1
    print("GPU EXHIBIT: ALL CHECKS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
