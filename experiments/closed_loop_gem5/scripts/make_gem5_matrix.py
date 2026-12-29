#!/usr/bin/env python3
"""Generate experiments/closed_loop_gem5 gem5 MinorCPU and O3CPU+StridePrefetcher matrices."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAT_DIR = ROOT / "configs" / "matrices"
MAT_DIR.mkdir(parents=True, exist_ok=True)

BASE_CFG = "experiments/lpddr4_scheduling/configs/LPDDR4_2133_x32.ini"

MAPS = {
    "RoBaCo": {"system.address_mapping": "rochrababgco"},
    "RoCoBa": {"system.address_mapping": "rochrabgcoba"},
    "BaRoCo": {"system.address_mapping": "chrabgbaroco"},
    "RoBaCo-XOR": {"system.address_mapping": "rochrababgco", "system.bank_xor": "true"},
}


def cfg(row="OPEN_PAGE", mapping="RoBaCo", sched="FRFCFS", **extra):
    d = {"system.row_buf_policy": row, "system.scheduler": sched}
    d.update(MAPS[mapping])
    d.update(extra)
    return d


REF = cfg()
FCFS = cfg(sched="FCFS")
CLOSE = cfg(row="CLOSE_PAGE")
XOR = cfg(mapping="RoBaCo-XOR")
XOR_FCFS = cfg(mapping="RoBaCo-XOR", sched="FCFS")
ROCOBA = cfg(mapping="RoCoBa")
BAROCO = cfg(mapping="BaRoCo")
REC16 = cfg(mapping="RoBaCo-XOR", **{"system.refresh_policy": "BANK_LEVEL_STAGGERED", "system.cmd_queue_size": 16})
XOR1 = cfg(mapping="RoBaCo-XOR", **{"system.bank_xor_row_shift": 1})

WORKLOADS = {
    "CPU-mix": {"cmd": ["ptrchase", "hashtable", "qsort", "stream"], "args": ["", "", "", ""]},
    "AI-gemv": {"cmd": ["gemv_int8"] * 4, "args": ["4096 4096 1 1", "4096 4096 1 2", "4096 4096 1 3", "4096 4096 1 4"]},
}

CPUS = {
    "minor": [],
    "o3pf": ["--cpu-type", "o3", "--prefetcher", "stride"],
}

cases = []

def add(cpu, name, ov, tags=None):
    for wl in ("AI-gemv", "CPU-mix"):
        t = {"cpu": cpu, "config": name, "workload": wl}
        if tags:
            t.update(tags)
        cases.append({
            "id": f"{wl}__{cpu}__{name}",
            "workload": wl,
            "tags": t,
            "overrides": ov,
            "options": CPUS[cpu],
        })

# 1. MinorCPU cases (13 configs x 2 = 26 cases)
for name, ov in (
    ("REF", REF), ("FCFS", FCFS), ("CLOSE", CLOSE), ("XOR", XOR),
    ("RoCoBa", ROCOBA), ("BaRoCo", BAROCO), ("REC16", REC16), ("XOR1", XOR1),
    ("T50", {**REF, "system.row_idle_timeout": 50}),
    ("T100", {**REF, "system.row_idle_timeout": 100}),
    ("T200", {**REF, "system.row_idle_timeout": 200}),
    ("T400", {**REF, "system.row_idle_timeout": 400}),
    ("T800", {**REF, "system.row_idle_timeout": 800}),
):
    add("minor", name, ov)

# 2. O3CPU + StridePrefetcher core matrix (10 configs x 2 = 20 cases)
for name, ov in (
    ("REF", REF), ("FCFS", FCFS), ("CLOSE", CLOSE), ("XOR", XOR), ("XOR_FCFS", XOR_FCFS),
    ("RoCoBa", ROCOBA), ("XOR1", XOR1), ("REC16", REC16),
    ("T100", {**REF, "system.row_idle_timeout": 100}),
    ("T400", {**REF, "system.row_idle_timeout": 400}),
):
    add("o3pf", name, ov)

out = {
    "milestone": "gem5_closed_loop",
    "base_config": BASE_CFG,
    "workloads": WORKLOADS,
    "options": [],
    "cases": cases,
}
p = MAT_DIR / "gem5_closed_loop.json"
p.write_text(json.dumps(out, indent=1), encoding="utf-8")
print(f"{p.name}: {len(cases)} cases")
