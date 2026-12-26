#!/usr/bin/env python3
"""Bridge exhibit engine: DETERMINISTIC parity engine (SPEC §16).

Fixed content in, fixed content out — no clock, no randomness — so
the interpreter and the JS backend seal the same testimony for the
same program (modulo wall_ms, which lives only in receipt data).

Usage: parity_engine.py <out.txt>
"""
import sys

def main():
    with open(sys.argv[1], "w") as f:
        f.write("deterministic bridge output\n")
    print("parity engine done")

if __name__ == "__main__":
    main()
