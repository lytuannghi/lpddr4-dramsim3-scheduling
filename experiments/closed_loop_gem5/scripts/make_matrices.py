#!/usr/bin/env python3
"""Generate all experiments/closed_loop_gem5 trace matrices cleanly (zero dependency on M8 real traces)."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAT_DIR = ROOT / "configs" / "matrices"
MAT_DIR.mkdir(parents=True, exist_ok=True)

BASE_CFG = "experiments/lpddr4_scheduling/configs/LPDDR4_2133_x32.ini"
WDIR = "experiments/lpddr4_scheduling/workloads"
AI = f"{WDIR}/gen_ai_decode.py"
CPU = f"{WDIR}/gen_cpu_mix.py"
MIX = f"{WDIR}/gen_mix_ai_cpu.py"
MICRO = f"{WDIR}/gen_micro.py"

MAPS = {
    "RoBaCo": {"system.address_mapping": "rochrababgco"},
    "RoCoBa": {"system.address_mapping": "rochrabgcoba"},
    "BaRoCo": {"system.address_mapping": "chrabgbaroco"},
    "RoBaCo-XOR": {"system.address_mapping": "rochrababgco", "system.bank_xor": "true"},
}

REF = {"system.row_buf_policy": "OPEN_PAGE", "system.address_mapping": "rochrababgco", "system.scheduler": "FRFCFS"}
XOR = {**REF, "system.bank_xor": "true"}
XRB = {**XOR, "system.refresh_policy": "BANK_LEVEL_STAGGERED"}
REC16 = {**XRB, "system.cmd_queue_size": 16}
REC32 = {**XRB, "system.cmd_queue_size": 32}
CLOSE = {**REF, "system.row_buf_policy": "CLOSE_PAGE"}
XOR1 = {**XOR, "system.bank_xor_row_shift": 1}


def write_mat(name, milestone, cases, extra=None):
    obj = {"milestone": milestone, "base_config": BASE_CFG, "cycles": 0, "cases": cases}
    if extra:
        obj.update(extra)
    p = MAT_DIR / f"{name}.json"
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    n_runs = sum(len(c["seeds"]) for c in cases)
    print(f"{p.name}: {len(cases)} cases, {n_runs} runs")


# 1. M2 Sanity Check (~8.533 GB/s no-refresh & ~8.001 GB/s with refresh)
m02_cases = [
    {"id": "seq_read", "seeds": [1], "tags": {"pattern": "seq_read", "refresh": "on"},
     "overrides": {"other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["seq_read", "--n", "1000000"]}},
    {"id": "seq_read_norefresh", "seeds": [1], "tags": {"pattern": "seq_read", "refresh": "off"},
     "overrides": {"timing.tREFI": 1000000000, "other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["seq_read", "--n", "1000000"]}},
    {"id": "seq_write", "seeds": [1], "tags": {"pattern": "seq_write", "refresh": "on"},
     "overrides": {"other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["seq_write", "--n", "1000000"]}},
    {"id": "seq_mixed30", "seeds": [1, 2, 3], "tags": {"pattern": "seq_mixed30", "refresh": "on"},
     "overrides": {"other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["seq_mixed", "--n", "1000000", "--write-ratio", "0.3"]}},
    {"id": "rand_read", "seeds": [1, 2, 3], "tags": {"pattern": "rand_read", "refresh": "on"},
     "overrides": {"other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["rand_read", "--n", "1000000"]}},
    {"id": "rand_read_norefresh", "seeds": [1, 2, 3], "tags": {"pattern": "rand_read", "refresh": "off"},
     "overrides": {"timing.tREFI": 1000000000, "other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["rand_read", "--n", "1000000"]}},
    {"id": "seq_read_light", "seeds": [1], "tags": {"pattern": "seq_read_light", "refresh": "on"},
     "overrides": {"other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["seq_read", "--n", "50000", "--gap", "100"]}},
    {"id": "rand_read_light", "seeds": [1, 2, 3], "tags": {"pattern": "rand_read_light", "refresh": "on"},
     "overrides": {"other.epoch_period": 100000}, "trace": {"gen": MICRO, "args": ["rand_read", "--n", "50000", "--gap", "100"]}},
]
write_mat("m02_sanity", "m02_sanity", m02_cases)

# 2. M4 XOR + M6 Main 16 configs x 2 workloads x 3 seeds = 96 runs
m06_cases = []
for wl, gen in (("AI", AI), ("CPU", CPU)):
    for pol in ("OPEN_PAGE", "CLOSE_PAGE"):
        for mname, mov in MAPS.items():
            for sched in ("FRFCFS", "FCFS"):
                ov = {**mov, "system.row_buf_policy": pol, "system.scheduler": sched}
                m06_cases.append({
                    "id": f"{wl}__{pol}__{mname}__{sched}",
                    "seeds": [1, 2, 3],
                    "tags": {"workload": wl, "row_policy": pol, "mapping": mname, "scheduler": sched},
                    "overrides": ov,
                    "trace": {"gen": gen, "args": []},
                })
write_mat("m06_main", "m06_main", m06_cases)

# 3. M9 Extended A1-A6 (Dong + Dang) and B1-B6 (Kien) x 3 seeds
m09_cases = []

def add_m9(survey, point, wl, ov=None, args=None, tags=None):
    gen = AI if wl == "AI" else CPU
    t = {"survey": survey, "point": str(point), "workload": wl}
    if tags:
        t.update(tags)
    m09_cases.append({
        "id": f"{survey}__{wl}__{str(point).replace(' ', '_')}",
        "seeds": [1, 2, 3],
        "tags": t,
        "overrides": {**REF, **(ov or {})},
        "trace": {"gen": gen, "args": list(args or [])},
    })

for w in ("AI", "CPU"):
    for n in (8, 16, 32, 64):
        add_m9("A1_buffers", n, w, {"system.read_buffer_size": n, "system.write_buffer_size": n})
    for n in (4, 8, 16, 32):
        add_m9("A2_cmdq", n, w, {"system.cmd_queue_size": n})
    for qs, n, sched in (
        ("PER_BANK", 8, "FRFCFS"), ("PER_RANK", 8, "FRFCFS"), ("PER_RANK", 64, "FRFCFS"),
        ("PER_BANK", 8, "FCFS"), ("PER_RANK", 8, "FCFS"), ("PER_RANK", 64, "FCFS"),
    ):
        add_m9("A3_qstruct", f"{qs}_{n}_{sched}", w,
               {"system.queue_structure": qs, "system.cmd_queue_size": n, "system.scheduler": sched})
    for pol in ("RANK_LEVEL_STAGGERED", "BANK_LEVEL_STAGGERED"):
        for temp, refi, refib in (("normal", 4164, 520), ("hot", 2082, 260)):
            add_m9("A5_refresh", f"{pol}_{temp}", w,
                   {"system.refresh_policy": pol, "timing.tREFI": refi, "timing.tREFIb": refib})

for thr in (4, 8, 16, 24):
    for idle in ("true", "false"):
        add_m9("A4_drain", f"thr{thr}_idle_{idle}", "CPU",
               {"system.write_drain_threshold": thr, "system.write_drain_when_idle": idle})

for load in ("0.4", "0.1"):
    add_m9("A6_selfrefresh", f"off_load{load}", "CPU", {"system.enable_self_refresh": "false"}, ["--load", load])
    for thr in (200, 1000, 5000):
        add_m9("A6_selfrefresh", f"on{thr}_load{load}", "CPU",
               {"system.enable_self_refresh": "true", "system.sref_threshold": thr}, ["--load", load])

for load in ("0.1", "0.2", "0.4", "0.5", "0.6", "0.8", "1.0", "1.2"):
    for sched in ("FRFCFS", "FCFS"):
        add_m9("B1_load", f"{load}_{sched}", "CPU", {"system.scheduler": sched}, ["--load", load], {"load": load, "scheduler": sched})

for wr in ("0.0", "0.1", "0.3", "0.5"):
    for sched in ("FRFCFS", "FCFS"):
        add_m9("B2_rw", f"w{wr}_{sched}", "CPU", {"system.scheduler": sched}, ["--write-ratio", wr], {"write_ratio": wr, "scheduler": sched})

for name, pr, ps, ph in (
    ("default", "0.4", "0.4", "0.2"),
    ("random", "0.8", "0.1", "0.1"),
    ("streams", "0.1", "0.8", "0.1"),
    ("hot", "0.1", "0.1", "0.8"),
):
    for sched in ("FRFCFS", "FCFS"):
        add_m9("B3_mix", f"{name}_{sched}", "CPU", {"system.scheduler": sched},
               ["--p-random", pr, "--p-stream", ps, "--p-hot", ph], {"mix": name, "scheduler": sched})

for b in (1, 4, 8, 16):
    for sched in ("FRFCFS", "FCFS"):
        add_m9("B4_batch", f"{b}_{sched}", "AI", {"system.scheduler": sched}, ["--batch", str(b)], {"batch": b, "scheduler": sched})

for c in (512, 2048, 8192):
    for sched in ("FRFCFS", "FCFS"):
        add_m9("B5_context", f"{c}_{sched}", "AI", {"system.scheduler": sched}, ["--context", str(c)], {"context": c, "scheduler": sched})

for lay in ("paged", "contiguous"):
    for sched in ("FRFCFS", "FCFS"):
        add_m9("B6_kvlayout", f"{lay}_{sched}", "AI", {"system.scheduler": sched}, ["--kv-layout", lay], {"kv_layout": lay, "scheduler": sched})

write_mat("m09_ext", "m09_ext", m09_cases)

# 4. M12_dma (2048 -> 64 B interleave) x 3 seeds
dma_cases = []
for b in (2048, 512, 256, 128, 64):
    for sched in ("FRFCFS", "FCFS"):
        dma_cases.append({
            "id": f"AI__b{b}__{sched}",
            "seeds": [1, 2, 3],
            "tags": {"workload": "AI", "dma_burst": b, "scheduler": sched},
            "overrides": {**REF, "system.scheduler": sched},
            "trace": {"gen": AI, "args": ["--dma-burst", str(b)]},
        })
write_mat("m12_dma", "m12_dma", dma_cases)

# 5. M12_qwen (Qwen2.5-0.5B full 24-layer decode, 8 OPEN/CLOSE configs + REC16, 2 seeds)
qwen_cases = []
for pol in ("OPEN_PAGE", "CLOSE_PAGE"):
    for mname, mov in MAPS.items():
        qwen_cases.append({
            "id": f"Qwen0.5B__{pol}__{mname}__FRFCFS",
            "seeds": [1, 2],
            "tags": {"workload": "AI-Qwen0.5B", "row_policy": pol, "mapping": mname, "scheduler": "FRFCFS"},
            "overrides": {**mov, "system.row_buf_policy": pol, "system.scheduler": "FRFCFS"},
            "trace": {"gen": AI, "args": ["--model", "qwen05", "--full"]},
        })
qwen_cases.append({
    "id": "Qwen0.5B__REC16",
    "seeds": [1, 2],
    "tags": {"workload": "AI-Qwen0.5B", "config": "REC16"},
    "overrides": REC16,
    "trace": {"gen": AI, "args": ["--model", "qwen05", "--full"]},
})
qwen_cases.append({
    "id": "Qwen0.5B__REC32",
    "seeds": [1, 2],
    "tags": {"workload": "AI-Qwen0.5B", "config": "REC32"},
    "overrides": REC32,
    "trace": {"gen": AI, "args": ["--model", "qwen05", "--full"]},
})
write_mat("m12_qwen", "m12_qwen", qwen_cases)

# 6. M12_more (E1 REC16/32, E2 Timeout T50..800, E5 XOR1, E4 AI+CPU shared MC) x 3 seeds (NO M8 dependency!)
m12_cfgs = {"REF": REF, "XOR": XOR, "XRB": XRB, "REC16": REC16, "REC32": REC32, "CLOSE": CLOSE, "XOR1": XOR1}
for t in (50, 100, 200, 400, 800):
    m12_cfgs[f"T{t}"] = {**REF, "system.row_idle_timeout": t}

m12_map = {}
def add_m12(exp, cname, wl, gen):
    cid = f"{wl}__{cname}"
    if cid in m12_map:
        m12_map[cid]["tags"]["experiments"].append(exp)
        return
    m12_map[cid] = {
        "id": cid,
        "seeds": [1, 2, 3],
        "tags": {"experiments": [exp], "config": cname, "workload": wl},
        "overrides": m12_cfgs[cname],
        "trace": {"gen": gen, "args": []},
    }

for cname in ("REF", "XOR", "XRB", "REC16", "REC32"):
    for wl, gen in (("AI", AI), ("CPU", CPU)):
        add_m12("E1", cname, wl, gen)
for cname in ("REF", "CLOSE", "T50", "T100", "T200", "T400", "T800"):
    for wl, gen in (("AI", AI), ("CPU", CPU)):
        add_m12("E2", cname, wl, gen)
for cname in ("REF", "XOR", "XOR1"):
    for wl, gen in (("AI", AI), ("CPU", CPU)):
        add_m12("E5", cname, wl, gen)

m12_cases = list(m12_map.values())
CPU_BASE = 768 << 20
for rate in ("0", "0.25", "0.5", "0.75"):
    for cname, ov in (("REF", REF), ("REC16", REC16), ("REC16_FCFS", {**REC16, "system.scheduler": "FCFS"})):
        m12_cases.append({
            "id": f"MIX-ai{rate}__{cname}",
            "seeds": [1, 2, 3],
            "tags": {"experiments": ["E4"], "config": cname, "workload": "MIX", "ai_rate": rate, "cpu_load": "0.2"},
            "overrides": {**ov, "other.e2e_split_addr": CPU_BASE},
            "trace": {"gen": MIX, "args": ["--ai-rate", rate, "--cpu-load", "0.2", "--cycles", "20000000", "--cpu-base", str(CPU_BASE)]},
        })
write_mat("m12_more", "m12_more", m12_cases)
