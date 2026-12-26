#!/usr/bin/env python3
"""Bridge exhibit engine: TRAINING ON GPU (SPEC §16, remote-engine case).

PyTorch logistic regression on CUDA — the same dataset and the same
algorithm shape as the CPU exhibit engine (full-batch gradient
descent, lr 0.5, seed/epochs from argv), executed on the pod's GPU.
This file is uploaded to the pod and run there; the local wrapper
(run_gpu_engine.py) seals its SHA-256 before upload and records it
as the remote engine identity, alongside the host facts (pod GPU
name as reported by the pod itself).

The engine ASSERTS CUDA: if no CUDA device is present it exits
nonzero rather than silently training on CPU — a CPU fallback
would falsify the exhibit. The device name string reported by
torch.cuda.get_device_name(0) is written into the metrics artifact,
so the claim "trained on this GPU" is inside the sealed record,
not in anyone's say-so.

Usage: gpu_train_engine.py <dataset.csv> <model.json> <metrics.json> <seed> <epochs>
Deterministic: fixed generator seed, full-batch GD (no sampling).
"""
import json
import sys

import numpy as np
import torch


def main():
    dataset, model_out, metrics_out = sys.argv[1], sys.argv[2], sys.argv[3]
    seed, epochs = int(sys.argv[4]), int(sys.argv[5])
    if not torch.cuda.is_available():
        print("CUDA UNAVAILABLE - refusing to train on CPU", file=sys.stderr)
        return 3
    dev = torch.device("cuda")
    devname = torch.cuda.get_device_name(0)
    data = np.genfromtxt(dataset, delimiter=",", skip_header=1)
    X = torch.tensor(data[:, :2], dtype=torch.float64, device=dev)
    y = torch.tensor(data[:, 2], dtype=torch.float64, device=dev)
    g = torch.Generator(device=dev).manual_seed(seed)
    w = torch.randn(2, generator=g, dtype=torch.float64, device=dev) * 0.01
    b = torch.zeros((), dtype=torch.float64, device=dev)
    lr = 0.5
    n = len(y)
    for _ in range(epochs):
        p = torch.sigmoid(X @ w + b)
        gw = X.T @ (p - y) / n
        gb = (p - y).mean()
        w = w - lr * gw
        b = b - lr * gb
    p = torch.sigmoid(X @ w + b)
    pred = (p >= 0.5).to(torch.float64)
    acc = float((pred == y).to(torch.float64).mean().item())
    model = {"weights": [float(w[0].item()), float(w[1].item())],
             "bias": float(b.item()), "seed": seed, "epochs": epochs}
    metrics = {"accuracy": acc, "n": int(n), "device": devname,
               "device_type": "cuda", "torch_version": torch.__version__}
    with open(model_out, "w") as f:
        json.dump(model, f, indent=1, sort_keys=True)
    with open(metrics_out, "w") as f:
        json.dump(metrics, f, indent=1, sort_keys=True)
    print(f"trained epochs={epochs} accuracy={acc} device={devname}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
