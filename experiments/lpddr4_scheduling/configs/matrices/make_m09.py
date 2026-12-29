#!/usr/bin/env python3
"""Write m09.json: the extension surveys of milestone M9 (parts A and B).

Every survey changes one thing against a base configuration and keeps the
rest fixed. Base: OPEN_PAGE, RoBaCo, FR-FCFS, read/write buffers 32,
command queues 8 per bank (PER_BANK), write drain threshold 8, drain when
idle, refresh RANK_LEVEL_STAGGERED, self-refresh off. 3 seeds per point.

A (config): A1 buffer depth, A2 command queue depth, A3 queue structure,
A4 write drain policy, A5 refresh policy and temperature, A6 self-refresh.
B (trace): B1 CPU offered load, B2 CPU read/write ratio, B3 CPU access mix,
B4 AI batch, B5 AI context length, B6 AI KV cache layout.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = "configs/LPDDR4_2133_x32.ini"
AI = "workloads/gen_ai_decode.py"
CPU = "workloads/gen_cpu_mix.py"
SEEDS = [1, 2, 3]
BASE = {"system.row_buf_policy": "OPEN_PAGE", "system.address_mapping": "rochrababgco",
        "system.scheduler": "FRFCFS"}
cases = []


def add(survey, point, workload, overrides=None, gen_args=None, tags=None, seeds=SEEDS):
    gen = AI if workload == "AI" else CPU
    t = {"survey": survey, "point": str(point), "workload": workload}
    t.update(tags or {})
    cases.append({"id": "%s__%s__%s" % (survey, workload, str(point).replace(" ", "_")),
                  "seeds": seeds, "tags": t,
                  "overrides": dict(BASE, **(overrides or {})),
                  "trace": {"gen": gen, "args": list(gen_args or [])}})


for w in ("AI", "CPU"):
    # A1: read and write buffer entries (both), command queues stay 8 per bank
    for n in (8, 16, 32, 64):
        add("A1_buffers", n, w, {"system.read_buffer_size": n, "system.write_buffer_size": n},
            tags={"total_entries": 2 * n})
    # A2: command queue entries per bank (8 banks), buffers stay 32
    for n in (4, 8, 16, 32):
        add("A2_cmdq", n, w, {"system.cmd_queue_size": n}, tags={"total_entries": 8 * n})
    # A3: queue structure, with the same depth and with the same total entries
    for qs, n, sched in (("PER_BANK", 8, "FRFCFS"), ("PER_RANK", 8, "FRFCFS"), ("PER_RANK", 64, "FRFCFS"),
                         ("PER_BANK", 8, "FCFS"), ("PER_RANK", 8, "FCFS"), ("PER_RANK", 64, "FCFS")):
        add("A3_qstruct", "%s_%d_%s" % (qs, n, sched), w,
            {"system.queue_structure": qs, "system.cmd_queue_size": n, "system.scheduler": sched},
            tags={"total_entries": n * (8 if qs == "PER_BANK" else 1)})
    # A5: refresh policy x temperature (above 85 C tREFI and tREFIpb halve)
    for pol in ("RANK_LEVEL_STAGGERED", "BANK_LEVEL_STAGGERED"):
        for temp, refi, refib in (("normal", 4164, 520), ("hot", 2082, 260)):
            add("A5_refresh", "%s_%s" % (pol, temp), w,
                {"system.refresh_policy": pol, "timing.tREFI": refi, "timing.tREFIb": refib})
# A4: write drain policy (CPU: 30 % writes)
for thr in (4, 8, 16, 24):
    for idle in ("true", "false"):
        add("A4_drain", "thr%d_idle_%s" % (thr, idle), "CPU",
            {"system.write_drain_threshold": thr, "system.write_drain_when_idle": idle})
# A6: self-refresh (CPU, at the default load and at 10 % load where idle gaps are long)
for load in ("0.4", "0.1"):
    add("A6_selfrefresh", "off_load%s" % load, "CPU", {"system.enable_self_refresh": "false"},
        ["--load", load])
    for thr in (200, 1000, 5000):
        add("A6_selfrefresh", "on%d_load%s" % (thr, load), "CPU",
            {"system.enable_self_refresh": "true", "system.sref_threshold": thr}, ["--load", load])
# B1: CPU offered load, both schedulers
for load in ("0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "1.0", "1.2"):
    for sched in ("FRFCFS", "FCFS"):
        add("B1_load", "%s_%s" % (load, sched), "CPU", {"system.scheduler": sched}, ["--load", load],
            tags={"load": load, "scheduler": sched})
# B2: CPU read/write ratio
for wr in ("0.0", "0.1", "0.3", "0.5"):
    add("B2_rw", "w%s" % wr, "CPU", None, ["--write-ratio", wr], tags={"write_ratio": wr})
# B3: CPU access mix (random / streams / hot)
for name, pr, ps, ph in (("default", "0.4", "0.4", "0.2"), ("random", "0.8", "0.1", "0.1"),
                         ("streams", "0.1", "0.8", "0.1"), ("hot", "0.1", "0.1", "0.8")):
    for sched in ("FRFCFS", "FCFS"):
        add("B3_mix", "%s_%s" % (name, sched), "CPU", {"system.scheduler": sched},
            ["--p-random", pr, "--p-stream", ps, "--p-hot", ph], tags={"mix": name, "scheduler": sched})
# B4-B6: AI scenario
for b in (1, 4, 8, 16):
    add("B4_batch", b, "AI", None, ["--batch", str(b)], tags={"batch": b})
for c in (512, 2048, 8192):
    add("B5_context", c, "AI", None, ["--context", str(c)], tags={"context": c})
for lay in ("paged", "contiguous"):
    for sched in ("FRFCFS", "FCFS"):
        add("B6_kvlayout", "%s_%s" % (lay, sched), "AI", {"system.scheduler": sched},
            ["--kv-layout", lay], tags={"kv_layout": lay, "scheduler": sched})

m = {"milestone": "m09_ext", "base_config": CFG, "cycles": 0, "seeds": SEEDS, "cases": cases}
with open(os.path.join(HERE, "m09.json"), "w") as f:
    json.dump(m, f, indent=1)
print("%d cases, %d runs" % (len(cases), sum(len(c["seeds"]) for c in cases)))
