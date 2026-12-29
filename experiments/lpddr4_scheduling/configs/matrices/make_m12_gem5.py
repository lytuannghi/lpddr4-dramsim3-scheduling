#!/usr/bin/env python3
"""Write m12_gem5.json: the gem5 runs of milestone M12 (extension work).

Same system and workloads as M10 (4 cores, L1 32 KiB, shared L2 1 MiB,
AI-gemv and CPU-mix), DRAMsim3 of commit 2a219a2 inside gem5.

G1 recommended configuration in the closed loop (in-order cores): REF and
   CLOSE again (the commit changed; results must equal M10), REC16, REC32.
G2 timeout page policy (in-order cores): row_idle_timeout 50 ... 800 cycles.
G3 out-of-order cores with a stride prefetcher on the L2 (--cpu-type o3
   --prefetcher stride): the full 16 configurations of M10 (row policy x
   mapping x scheduler), plus REC16 and the timeout policy; and, to separate
   the two changes, REF and CLOSE with o3 alone and with the prefetcher alone.
G5 bank XOR with row bits 1..3 (XOR1), in-order and out-of-order; XOR with
   row bits 0..2 is the OPEN_RoBaCo-XOR_FRFCFS case of G3 for out-of-order
   cores, and is run again for in-order cores (same as M10).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "m10.json")) as f:
    M10 = json.load(f)

MAPS = {"RoBaCo": {"system.address_mapping": "rochrababgco"},
        "RoBaCo-XOR": {"system.address_mapping": "rochrababgco", "system.bank_xor": "true"},
        "RoCoBa": {"system.address_mapping": "rochrocobabgra"},
        "BaRoCo": {"system.address_mapping": "rochbabgrorao"}}
# take the mapping strings from M10 so they are exactly the same
for c in M10["cases"]:
    m = c["tags"]["mapping"]
    MAPS[m] = {k: v for k, v in c["overrides"].items() if k in ("system.address_mapping", "system.bank_xor")}


def cfg(row="OPEN_PAGE", mapping="RoBaCo", sched="FRFCFS", **extra):
    d = {"system.row_buf_policy": row, "system.scheduler": sched}
    d.update(MAPS[mapping])
    d.update(extra)
    return d


REF = cfg()
CLOSE = cfg("CLOSE_PAGE")
REC16 = cfg(mapping="RoBaCo-XOR", **{"system.refresh_policy": "BANK_LEVEL_STAGGERED",
                                     "system.cmd_queue_size": 16})
REC32 = dict(REC16, **{"system.cmd_queue_size": 32})
XOR1 = cfg(mapping="RoBaCo-XOR", **{"system.bank_xor_row_shift": 1})
TIMEOUTS = (50, 100, 200, 400, 800)
CPUS = {"minor": [], "o3pf": ["--cpu-type", "o3", "--prefetcher", "stride"],
        "o3": ["--cpu-type", "o3"], "minorpf": ["--prefetcher", "stride"]}

cases = {}


def add(group, cpu, name, overrides, tags=None):
    for wl in ("AI-gemv", "CPU-mix"):
        cid = "%s__%s__%s" % (wl, cpu, name)
        if cid in cases:
            cases[cid]["tags"]["groups"].append(group)
            continue
        t = {"groups": [group], "cpu": cpu, "config": name}
        t.update(tags or {})
        cases[cid] = {"id": cid, "workload": wl, "tags": t, "overrides": overrides,
                      "options": CPUS[cpu]}


for name, ov in (("REF", REF), ("CLOSE", CLOSE), ("REC16", REC16), ("REC32", REC32)):
    add("G1", "minor", name, ov)
for t in TIMEOUTS:
    add("G2", "minor", "T%d" % t, dict(REF, **{"system.row_idle_timeout": t}))
for row in ("OPEN_PAGE", "CLOSE_PAGE"):
    for m in ("RoBaCo", "RoBaCo-XOR", "RoCoBa", "BaRoCo"):
        for s in ("FRFCFS", "FCFS"):
            name = "REF" if (row, m, s) == ("OPEN_PAGE", "RoBaCo", "FRFCFS") else \
                "CLOSE" if (row, m, s) == ("CLOSE_PAGE", "RoBaCo", "FRFCFS") else \
                "%s_%s_%s" % (row.split("_")[0], m, s)
            add("G3", "o3pf", name, cfg(row, m, s), {"row_policy": row, "mapping": m, "scheduler": s})
add("G3", "o3pf", "REC16", REC16)
for t in (100, 400):
    add("G3", "o3pf", "T%d" % t, dict(REF, **{"system.row_idle_timeout": t}))
for cpu in ("o3", "minorpf"):
    for name, ov in (("REF", REF), ("CLOSE", CLOSE)):
        add("G3", cpu, name, ov)
for cpu in ("minor", "o3pf"):
    add("G5", cpu, "XOR1", XOR1)
add("G5", "minor", "XOR", cfg(mapping="RoBaCo-XOR"))

matrix = {"milestone": "m12_gem5", "base_config": M10["base_config"],
          "workloads": M10["workloads"], "options": M10.get("options", []),
          # longest runs first (out-of-order cores), so the pool ends together
          "cases": sorted(cases.values(),
                          key=lambda c: ["o3pf", "o3", "minorpf", "minor"].index(c["tags"]["cpu"]))}
with open(os.path.join(HERE, "m12_gem5.json"), "w") as f:
    json.dump(matrix, f, indent=1)
n = {}
for c in matrix["cases"]:
    n[c["tags"]["cpu"]] = n.get(c["tags"]["cpu"], 0) + 1
print("m12_gem5.json: %d cases %s" % (len(matrix["cases"]), n))
