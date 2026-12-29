#!/usr/bin/env python3
"""Traces placed on chosen banks, rows and columns of a config (milestone M4).

usage: gen_mapped.py PATTERN --config INI [--set SECTION.KEY=VALUE ...]
                     --out FILE [--n N] [--gap G] [--bank B] [--row R]
                     [--row2 R2] [--seed S]

The addresses come from scripts/addrmap.py, i.e. from the same address
mapping as the config (and its --set overrides, e.g. the address_mapping or
bank_xor of the case), so the trace hits exactly the intended DRAM locations.

Patterns (reads):
    same_row    N requests to bank B, row R, consecutive columns
    each_bank   one request to row R of every bank (N is ignored)
    alt_rows    N requests alternating between rows R and R2 of bank B
Request i is issued at cycle floor(i * gap).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from addrmap import AddrMap, parse_sets  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pattern", choices=["same_row", "each_bank", "alt_rows"])
    ap.add_argument("--config", required=True)
    ap.add_argument("--set", action="append", metavar="SECTION.KEY=VALUE")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=64)
    ap.add_argument("--gap", type=float, default=0.0)
    ap.add_argument("--bank", type=int, default=3)
    ap.add_argument("--row", type=int, default=100)
    ap.add_argument("--row2", type=int, default=101)
    ap.add_argument("--seed", type=int, default=1, help="unused (deterministic)")
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = args.config if os.path.isabs(args.config) else os.path.join(here, "..", args.config)
    m = AddrMap(cfg, parse_sets(args.set))
    cols = 1 << m.width["co"]
    if args.pattern == "same_row":
        locs = [(args.bank, args.row, i % cols) for i in range(args.n)]
    elif args.pattern == "each_bank":
        locs = [(b, args.row, 0) for b in range(m.banks)]
    else:
        locs = [(args.bank, (args.row, args.row2)[i % 2], (i // 2) % cols) for i in range(args.n)]
    with open(args.out, "w") as f:
        for i, (b, r, c) in enumerate(locs):
            f.write("0x%X READ %d\n" % (m.encode(b, r, c), int(i * args.gap)))


if __name__ == "__main__":
    main()
