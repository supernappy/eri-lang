#!/usr/bin/env python3
"""Bridge exhibit engine: TRAINING (SPEC §16).

Trains a logistic-regression model in numpy (fixed seed, full-batch
gradient descent — deterministic) on a CSV dataset and writes a JSON
model artifact + a JSON metrics artifact. This file IS the engine
artifact: its SHA-256 is the engine identity the bridge seals.

Usage: train_engine.py <dataset.csv> <model.json> <metrics.json> <seed> <epochs>
CPU engine on this VM (numpy 1.26.4). The bridge is engine-agnostic:
a GPU engine is the same bridge, different engine.
"""
import json, sys
import numpy as np

def main():
    dataset, model_out, metrics_out = sys.argv[1], sys.argv[2], sys.argv[3]
    seed, epochs = int(sys.argv[4]), int(sys.argv[5])
    data = np.genfromtxt(dataset, delimiter=",", skip_header=1)
    X, y = data[:, :2], data[:, 2]
    rng = np.random.default_rng(seed)
    w = rng.normal(0, 0.01, size=2)
    b = 0.0
    lr = 0.5
    n = len(y)
    for _ in range(epochs):
        z = X @ w + b
        p = 1.0 / (1.0 + np.exp(-z))
        gw = X.T @ (p - y) / n
        gb = float(np.mean(p - y))
        w = w - lr * gw
        b = b - lr * gb
    z = X @ w + b
    p = 1.0 / (1.0 + np.exp(-z))
    pred = (p >= 0.5).astype(float)
    acc = float(np.mean(pred == y))
    model = {"weights": [float(w[0]), float(w[1])], "bias": float(b),
             "seed": seed, "epochs": epochs}
    metrics = {"accuracy": acc, "n": int(n)}
    with open(model_out, "w") as f:
        json.dump(model, f, indent=1, sort_keys=True)
    with open(metrics_out, "w") as f:
        json.dump(metrics, f, indent=1, sort_keys=True)
    print(f"trained epochs={epochs} accuracy={acc}")

if __name__ == "__main__":
    main()
