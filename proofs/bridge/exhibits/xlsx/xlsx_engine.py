#!/usr/bin/env python3
"""Bridge exhibit engine: LIBRARY (SPEC §16).

Uses openpyxl (a host library Eri lacks natively) to generate a real
.xlsx workbook from a CSV input. This file IS the engine artifact:
its SHA-256 is the engine identity the bridge seals.

Usage: xlsx_engine.py <input.csv> <out.xlsx>
"""
import csv, sys
from openpyxl import Workbook

def main():
    src, out = sys.argv[1], sys.argv[2]
    wb = Workbook()
    ws = wb.active
    ws.title = "data"
    with open(src, newline="") as f:
        for row in csv.reader(f):
            ws.append(row)
    wb.save(out)
    print(f"wrote {out}")

if __name__ == "__main__":
    main()
