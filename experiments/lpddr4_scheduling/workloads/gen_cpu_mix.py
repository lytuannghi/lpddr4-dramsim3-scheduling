#!/usr/bin/env python3
"""Synthetic DRAM trace of a general-purpose CPU (milestone M5, approved design).

usage: gen_cpu_mix.py --out FILE [--seed S] [--n N] [--load L] ...

The trace is what reaches DRAM below the last-level cache: line fills (READ)
and write-backs of dirty lines (WRITE), 64 bytes each.

Line fills come from three sources, chosen per request:
  random   (--p-random, 0.4)  uniform over a footprint of --footprint bytes
           (256 MiB): pointer chasing, hash tables;
  streams  (--p-stream, 0.4)  4 concurrent array walks: two sequential (64 B
           step), one with a 256 B stride, one with a 4 KiB stride; each walk
           runs for a random length (64 KiB to 1 MiB of address range), then
           restarts at a random 4 KiB-aligned place of the footprint;
  hot      (--p-hot, 0.2)     uniform over a 4 MiB hot region that keeps
           missing (capacity misses of a working set just above the cache).

Write-backs: a filled line becomes dirty with probability
--write-ratio / (1 - --write-ratio), so that WRITEs are --write-ratio (0.3)
of all requests; its write-back is issued after a random delay of 100 to
5 000 further requests (the time it stays in the cache).

Timing (ON/OFF bursts): requests come in bursts of geometrically distributed
length (mean --burst, 32), with exponential gaps of mean --gap-in (4 cycles)
inside a burst and an exponential pause between bursts, chosen so that the
average offered load is --load (0.4) of the peak, i.e. one request every
8 / load DRAM cycles on average (64 B per 8 cycles = 8.533 GB/s peak).
Inside a burst the offered rate is above the peak, which builds queues and
gives a latency tail.

Addresses lie in [--base, --base + --footprint) (default 256 MiB to 512 MiB of
the 1 GiB target).
"""
import argparse
import heapq
import json
import random
import sys

LINE = 64


class Stream:
    def __init__(self, rnd, stride, footprint):
        self.rnd, self.stride, self.footprint = rnd, stride, footprint
        self.restart()

    def restart(self):
        self.pos = self.rnd.randrange(self.footprint // 4096) * 4096
        self.left = self.rnd.randrange(64 << 10, (1 << 20) + 1, 4096)

    def next(self):
        if self.left <= 0:
            self.restart()
        addr = self.pos % self.footprint
        self.pos += self.stride
        self.left -= self.stride
        return addr


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n", type=int, default=1000000, help="requests (reads + writes)")
    ap.add_argument("--load", type=float, default=0.4, help="average offered load / peak")
    ap.add_argument("--burst", type=float, default=32.0, help="mean requests per burst")
    ap.add_argument("--gap-in", type=float, default=4.0, help="mean cycles between requests in a burst")
    ap.add_argument("--write-ratio", type=float, default=0.3)
    ap.add_argument("--p-random", type=float, default=0.4)
    ap.add_argument("--p-stream", type=float, default=0.4)
    ap.add_argument("--p-hot", type=float, default=0.2)
    ap.add_argument("--footprint", type=int, default=256 << 20)
    ap.add_argument("--hot", type=int, default=4 << 20)
    ap.add_argument("--base", type=int, default=256 << 20)
    ap.add_argument("--stats", action="store_true", help="print a JSON summary on stderr")
    args = ap.parse_args()
    if abs(args.p_random + args.p_stream + args.p_hot - 1.0) > 1e-9:
        sys.exit("--p-random + --p-stream + --p-hot must be 1")
    rnd = random.Random(args.seed)
    fp = args.footprint
    streams = [Stream(rnd, 64, fp), Stream(rnd, 64, fp), Stream(rnd, 256, fp), Stream(rnd, 4096, fp)]
    hot_base = rnd.randrange((fp - args.hot) // 4096) * 4096
    p_dirty = args.write_ratio / (1.0 - args.write_ratio)
    mean_gap = 8.0 / args.load                       # cycles per request on average
    # pause between bursts so that the mean gap per request is mean_gap
    pause = max(0.0, args.burst * (mean_gap - args.gap_in))
    pending = []                                     # (due request index, address)
    cycle = 0.0
    left_in_burst = 0
    counts = {"READ": 0, "WRITE": 0, "random": 0, "stream": 0, "hot": 0}
    with open(args.out, "w") as f:
        for i in range(args.n):
            if left_in_burst <= 0:
                cycle += rnd.expovariate(1.0 / pause) if pause > 0 else 0.0
                left_in_burst = 1 + int(rnd.expovariate(1.0 / (args.burst - 1))) if args.burst > 1 else 1
            else:
                cycle += rnd.expovariate(1.0 / args.gap_in)
            left_in_burst -= 1
            if pending and pending[0][0] <= i:
                _, addr = heapq.heappop(pending)
                op = "WRITE"
            else:
                u = rnd.random()
                if u < args.p_random:
                    addr = rnd.randrange(fp // LINE) * LINE
                    counts["random"] += 1
                elif u < args.p_random + args.p_stream:
                    addr = streams[rnd.randrange(4)].next()
                    counts["stream"] += 1
                else:
                    addr = hot_base + rnd.randrange(args.hot // LINE) * LINE
                    counts["hot"] += 1
                op = "READ"
                if rnd.random() < p_dirty:
                    heapq.heappush(pending, (i + rnd.randint(100, 5000), addr))
            counts[op] += 1
            f.write("0x%X %s %d\n" % (args.base + addr, op, int(cycle)))
    if args.stats:
        n = counts["READ"] + counts["WRITE"]
        print(json.dumps({
            "requests": n, "reads": counts["READ"], "writes": counts["WRITE"],
            "write_pct": 100.0 * counts["WRITE"] / n,
            "fills_random_stream_hot_pct": [round(100.0 * counts[k] / counts["READ"], 2)
                                            for k in ("random", "stream", "hot")],
            "last_cycle": int(cycle),
            "offered_gbps": n * 64 / (cycle * 0.9375) if cycle else None,
            "offered_load_pct": 100.0 * n * 8 / cycle if cycle else None,
        }, indent=1), file=sys.stderr)


if __name__ == "__main__":
    main()
