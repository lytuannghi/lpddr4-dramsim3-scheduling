#!/usr/bin/env python3
"""Write m08.json: the main matrix of M6 on workloads closer to real ones.

AI-real: one full decode step of Qwen2.5-0.5B (published shapes, int8
weights, all 24 layers and the lm_head, KV fp16 paged, batch 8, context
2048): 10.9 M requests, the whole model in the 1 GiB target.
CPU-real: DRAM traces of real programs recorded with DynamoRIO and filtered
by a cache model (workloads/real/, params/real_traces.json); one case per
program found in that file.

Same 16 configurations as M6 (2 row policies x 4 mappings x 2 schedulers).
Seeds: 2 for AI-real (KV block placement); 0 for the real traces (one file).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.path.dirname(os.path.dirname(HERE))
MAPS = {"RoBaCo": {"system.address_mapping": "rochrababgco"},
        "RoCoBa": {"system.address_mapping": "rochrabgcoba"},
        "BaRoCo": {"system.address_mapping": "chrabgbaroco"},
        "RoBaCo-XOR": {"system.address_mapping": "rochrababgco", "system.bank_xor": "true"}}
workloads = {"AI-Qwen0.5B": ({"gen": "workloads/gen_ai_decode.py",
                              "args": ["--model", "qwen05", "--full"]}, [1, 2])}
params = os.path.join(STUDY, "workloads", "real", "params", "real_traces.json")
if os.path.isfile(params):
    with open(params) as f:
        real = json.load(f)
    if isinstance(real, dict) and "traces" in real:
        real = real["traces"]
    items = real.items() if isinstance(real, dict) else [(r["name"], r) for r in real]
    for name, info in items:
        path = info.get("path") or info.get("trace")
        if path:
            rel = os.path.relpath(path if os.path.isabs(path) else os.path.join(STUDY, path), STUDY)
            workloads["CPU-" + name] = ({"trace_file": rel}, [0])
cases = []
for w, (src, seeds) in workloads.items():
    for pol in ("OPEN_PAGE", "CLOSE_PAGE"):
        for m, mov in MAPS.items():
            for s in ("FRFCFS", "FCFS"):
                c = {"id": "%s__%s__%s__%s" % (w, pol, m, s), "seeds": seeds,
                     "tags": {"workload": w, "row_policy": pol, "mapping": m, "scheduler": s},
                     "overrides": dict(mov, **{"system.row_buf_policy": pol, "system.scheduler": s})}
                if "trace_file" in src:
                    c["trace_file"] = src["trace_file"]
                else:
                    c["trace"] = src
                cases.append(c)
m = {"milestone": "m08_real", "base_config": "configs/LPDDR4_2133_x32.ini", "cycles": 0,
     "seeds": [1], "cases": cases}
with open(os.path.join(HERE, "m08.json"), "w") as f:
    json.dump(m, f, indent=1)
print("%d cases (%s), %d runs" % (len(cases), ", ".join(workloads), sum(len(c["seeds"]) for c in cases)))
