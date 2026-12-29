#!/usr/bin/env python3
"""Micro-benchmark traces for the measurement checks (M2) and small tests.

usage: gen_micro.py PATTERN --out FILE [--n N] [--seed S] [options]

Patterns (64-byte requests, addresses inside --footprint starting at --base):
    seq_read      reads of consecutive 64-byte lines
    seq_write     writes of consecutive lines
    seq_mixed     consecutive lines, each a write with probability --write-ratio
    rand_read     reads of uniformly random lines
    rand_mixed    random lines, writes with probability --write-ratio
    stride_read   reads with a fixed --stride (bytes), wrapping in the footprint
    pingpong      reads alternating between two rows of the same bank(s):
                  request i goes to row (i mod 2) at --row-stride bytes apart,
                  spread over --banks banks --bank-stride bytes apart, and
                  walks the columns of those rows (with the RoBaCo mapping of
                  LPDDR4_2133_x32: row stride 32768, bank stride 4096)

Timing: request i is issued at cycle floor(i * --gap) (DRAM cycles). --gap 0
puts every request at cycle 0: the frontend then offers one request per cycle
as long as the memory accepts it, i.e. a saturating load. A positive gap
gives an offered load of 64 B / (gap x tCK).

The trace is deterministic for a given set of arguments (seeded PRNG).
"""
import argparse
import random
import sys

LINE = 64


def generate(args):
    rnd = random.Random(args.seed)
    lines = args.footprint // LINE
    for i in range(args.n):
        p = args.pattern
        if p.startswith("seq"):
            line = i % lines
        elif p.startswith("rand"):
            line = rnd.randrange(lines)
        elif p == "stride_read":
            line = (i * (args.stride // LINE)) % lines
        elif p == "pingpong":
            pair = i // 2
            addr = ((i % 2) * args.row_stride
                    + (pair % args.banks) * args.bank_stride
                    + ((pair // args.banks) % (args.bank_stride // LINE)) * LINE)
            line = (addr // LINE) % lines
        else:
            raise ValueError(p)
        if p in ("seq_read", "rand_read", "stride_read", "pingpong"):
            op = "READ"
        elif p == "seq_write":
            op = "WRITE"
        else:
            op = "WRITE" if rnd.random() < args.write_ratio else "READ"
        cycle = int(i * args.gap)
        yield "0x%X %s %d" % (args.base + line * LINE, op, cycle)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pattern", choices=["seq_read", "seq_write", "seq_mixed",
                                        "rand_read", "rand_mixed", "stride_read",
                                        "pingpong"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=1000000, help="requests")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--footprint", type=int, default=1 << 30,
                    help="bytes covered (default 1 GiB)")
    ap.add_argument("--base", type=int, default=0, help="first byte address")
    ap.add_argument("--gap", type=float, default=0.0,
                    help="DRAM cycles between requests (0: saturating)")
    ap.add_argument("--write-ratio", type=float, default=0.3)
    ap.add_argument("--stride", type=int, default=4096)
    ap.add_argument("--row-stride", type=int, default=32768)
    ap.add_argument("--bank-stride", type=int, default=4096)
    ap.add_argument("--banks", type=int, default=1)
    args = ap.parse_args()
    if args.footprint % LINE or args.base % LINE or args.stride % LINE:
        sys.exit("footprint, base and stride must be multiples of 64")
    with open(args.out, "w") as f:
        for line in generate(args):
            f.write(line + "\n")


if __name__ == "__main__":
    main()
