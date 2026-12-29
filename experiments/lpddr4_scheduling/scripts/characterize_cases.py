#!/usr/bin/env python3
"""Characterize the traces of a case matrix (the exact files the runs use).

usage: characterize_cases.py MATRIX.json OUT.csv

Generates the traces through run_cases.get_trace (same cache, same files)
and writes one row of workloads/characterize.py per distinct trace.
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "workloads"))
import resources  # noqa: E402
import run_cases  # noqa: E402
from characterize import characterize  # noqa: E402


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    mx = json.load(open(sys.argv[1]))
    lim = resources.limits("dramsim3")
    prefix = resources.prefix(dict(lim, jobs=1, cpu_quota_pct=100))
    cfg = run_cases.study_path(mx["base_config"])
    seen, rows = set(), []
    for case in mx["cases"]:
        for seed in case.get("seeds", mx.get("seeds", [1])):
            path, meta = run_cases.get_trace(case, seed, prefix)
            if path in seen:
                continue
            seen.add(path)
            c = characterize(path, cfg)
            row = {"workload": case.get("tags", {}).get("workload", case["id"]), "seed": seed,
                   "trace_sha256": meta.get("sha256", "")}
            for k, v in c.items():
                if isinstance(v, dict):
                    for kk, vv in v.items():
                        row["%s_%s" % (k, kk)] = vv
                elif k != "trace":
                    row[k] = v
            rows.append(row)
            print(row["workload"], seed, "done", file=sys.stderr)
    keys = list(rows[0])
    with open(sys.argv[2], "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
