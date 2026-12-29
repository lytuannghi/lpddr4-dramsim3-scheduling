#!/usr/bin/env python3
"""Write m10.json: the M6 configurations under gem5 RISC-V (closed loop).

Workloads (one process per core, 4 MinorCPU at 1 GHz, shared 1 MiB L2):
  CPU-mix  ptrchase, hashtable, qsort and stream on cores 0-3 (default
           sizes): a multi-programmed general-purpose mix;
  AI-gemv  int8 matrix-vector products (4096 x 4096, the kernel of LLM
           decode) on all four cores, each with its own matrix (seeds 1-4).
Same 16 DRAM configurations as M6. gem5 is deterministic: one run each.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MAPS = {"RoBaCo": {"system.address_mapping": "rochrababgco"},
        "RoCoBa": {"system.address_mapping": "rochrabgcoba"},
        "BaRoCo": {"system.address_mapping": "chrabgbaroco"},
        "RoBaCo-XOR": {"system.address_mapping": "rochrababgco", "system.bank_xor": "true"}}
workloads = {
    "CPU-mix": {"cmd": ["ptrchase", "hashtable", "qsort", "stream"], "args": ["", "", "", ""]},
    "AI-gemv": {"cmd": ["gemv_int8"] * 4, "args": ["4096 4096 1 %d" % s for s in (1, 2, 3, 4)]},
}
cases = []
for w in workloads:
    for pol in ("OPEN_PAGE", "CLOSE_PAGE"):
        for m, mov in MAPS.items():
            for s in ("FRFCFS", "FCFS"):
                cases.append({"id": "%s__%s__%s__%s" % (w, pol, m, s), "workload": w,
                              "tags": {"row_policy": pol, "mapping": m, "scheduler": s},
                              "overrides": dict(mov, **{"system.row_buf_policy": pol, "system.scheduler": s})})
m = {"milestone": "m10_gem5", "base_config": "configs/LPDDR4_2133_x32.ini",
     "workloads": workloads, "options": [], "cases": cases}
with open(os.path.join(HERE, "m10.json"), "w") as f:
    json.dump(m, f, indent=1)
print("%d cases" % len(cases))
