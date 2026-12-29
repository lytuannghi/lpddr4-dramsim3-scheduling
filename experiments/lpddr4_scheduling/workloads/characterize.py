#!/usr/bin/env python3
"""Workload properties of a DRAMsim3 trace, independent of the simulator.

usage: characterize.py TRACE [--config INI] [--json]

Reports:
  requests, read/write split, footprint (distinct 64 B lines and 4 KiB pages);
  offered load: requests / last cycle, as GB/s and % of the 8.533 GB/s peak
  (n/a when every request is at cycle 0, i.e. a saturating trace);
  burstiness: coefficient of variation of the gaps between requests;
  sequentiality: share of requests whose line follows (+64 B) one of the 32
  previous requests;
  row locality per address mapping: share of requests that go to the row last
  used in their bank, in trace order (an open-page, in-order upper bound
  of the row-hit rate that FCFS can reach; FR-FCFS can go above it by
  reordering), and the share of requests per bank.
"""
import argparse
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
from addrmap import AddrMap  # noqa: E402

MAPS = {"RoBaCo": {"system.address_mapping": "rochrababgco"},
        "RoCoBa": {"system.address_mapping": "rochrabgcoba"},
        "BaRoCo": {"system.address_mapping": "chrabgbaroco"},
        "RoBaCo-XOR": {"system.address_mapping": "rochrababgco", "system.bank_xor": "true"}}


def characterize(path, cfg):
    maps = {k: AddrMap(cfg, v) for k, v in MAPS.items()}
    n = reads = 0
    lines, pages = set(), set()
    last_cycle = prev_cycle = None
    gaps_n = gaps_sum = gaps_sq = 0.0
    recent = collections.deque(maxlen=32)
    recent_set = collections.Counter()
    seq = 0
    open_row = {k: {} for k in maps}
    hits = dict.fromkeys(maps, 0)
    bank_count = {k: collections.Counter() for k in maps}
    with open(path) as f:
        for raw in f:
            raw = raw.strip()
            if not raw or raw[0] == "#":
                continue
            a, op, c = raw.split()
            addr, cyc = int(a, 16), int(c)
            n += 1
            reads += op.upper() == "READ"
            line = addr >> 6
            lines.add(line)
            pages.add(addr >> 12)
            if prev_cycle is not None:
                g = cyc - prev_cycle
                gaps_n += 1
                gaps_sum += g
                gaps_sq += g * g
            prev_cycle = cyc
            last_cycle = cyc
            if recent_set[line - 1] > 0:
                seq += 1
            if len(recent) == recent.maxlen:
                old = recent[0]
                recent_set[old] -= 1
            recent.append(line)
            recent_set[line] += 1
            for k, m in maps.items():
                fd = m.decode(addr)
                b, r = fd["bank"], fd["ro"]
                if open_row[k].get(b) == r:
                    hits[k] += 1
                open_row[k][b] = r
                bank_count[k][b] += 1
    mean = gaps_sum / gaps_n if gaps_n else 0.0
    var = gaps_sq / gaps_n - mean * mean if gaps_n else 0.0
    out = {
        "trace": os.path.basename(path), "requests": n,
        "read_pct": 100.0 * reads / n, "write_pct": 100.0 * (n - reads) / n,
        "footprint_mib": len(lines) * 64 / 2**20, "pages_4k": len(pages),
        "offered_gbps": (n * 64 / (last_cycle * 0.9375)) if last_cycle else None,
        "offered_load_pct": (100.0 * n * 8 / last_cycle) if last_cycle else None,
        "gap_cv": (math.sqrt(max(var, 0.0)) / mean) if mean > 0 else None,
        "sequential_pct": 100.0 * seq / n,
        "row_locality_pct": {k: 100.0 * hits[k] / n for k in maps},
        "bank_share_pct_max": {k: 100.0 * max(bank_count[k].values()) / n for k in maps},
    }
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trace")
    ap.add_argument("--config", default=os.path.join(HERE, "..", "configs", "LPDDR4_2133_x32.ini"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    out = characterize(args.trace, args.config)
    if args.json:
        print(json.dumps(out, indent=1))
    else:
        for k, v in out.items():
            print("%-20s %s" % (k, v))


if __name__ == "__main__":
    main()
