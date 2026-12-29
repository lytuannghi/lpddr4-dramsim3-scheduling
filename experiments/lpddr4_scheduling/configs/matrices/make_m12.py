#!/usr/bin/env python3
"""Write m12.json: the DRAMsim3 runs of milestone M12 (extension work).

E1 full recommended configuration, built up one change at a time:
   REF    OPEN_PAGE, RoBaCo, FR-FCFS, rank refresh, command queues 8 per bank
   XOR    REF + bank_xor
   XRB    XOR + per-bank refresh (REFpb)
   REC16  XRB + command queues 16 per bank (the recommendation)
   REC32  XRB + command queues 32 per bank
E2 timeout page policy: OPEN_PAGE, RoBaCo, FR-FCFS with row_idle_timeout
   50 ... 800 cycles, against open page (REF) and close page.
E4 AI and CPU traffic in one trace (gen_mix_ai_cpu.py): AI at 0, 25, 50 and
   75 % of peak, CPU at 20 %, on REF, REC16 and REC16 with FCFS; the
   end-to-end read latency is split at the CPU base address.
E5 bank XOR with row bits 1..3 (address bits 16..18) instead of 0..2.

Workloads: the synthetic AI and CPU traces of M6 (5 seeds, the M6 seeds),
the five real CPU traces of M8 (one run) and the full Qwen2.5-0.5B decode
step of M8 (seeds 1 and 2). All cases are in one milestone so that the
same seed gives the same trace in every case (paired comparisons).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
AI = "workloads/gen_ai_decode.py"
CPU = "workloads/gen_cpu_mix.py"
MIX = "workloads/gen_mix_ai_cpu.py"
SEEDS = [1, 2, 3, 4, 5]
REAL = ["stream", "gap_pr", "gap_bfs", "sort", "xz"]
CPU_BASE = 768 << 20

REF = {"system.row_buf_policy": "OPEN_PAGE", "system.address_mapping": "rochrababgco",
       "system.scheduler": "FRFCFS"}
XOR = dict(REF, **{"system.bank_xor": "true"})
XRB = dict(XOR, **{"system.refresh_policy": "BANK_LEVEL_STAGGERED"})
REC16 = dict(XRB, **{"system.cmd_queue_size": 16})
REC32 = dict(XRB, **{"system.cmd_queue_size": 32})
CLOSE = dict(REF, **{"system.row_buf_policy": "CLOSE_PAGE"})
XOR1 = dict(XOR, **{"system.bank_xor_row_shift": 1})
CONFIGS = {"REF": REF, "XOR": XOR, "XRB": XRB, "REC16": REC16, "REC32": REC32,
           "CLOSE": CLOSE, "XOR1": XOR1}
for t in (50, 100, 200, 400, 800):
    CONFIGS["T%d" % t] = dict(REF, **{"system.row_idle_timeout": t})

WORKLOADS = {
    "AI": {"trace": {"gen": AI, "args": []}, "seeds": SEEDS},
    "CPU": {"trace": {"gen": CPU, "args": []}, "seeds": SEEDS},
    "AI-Qwen0.5B": {"trace": {"gen": AI, "args": ["--model", "qwen05", "--full"]}, "seeds": [1, 2]},
}
for r in REAL:
    WORKLOADS["CPU-" + r] = {"trace_file": "runs/m08_real/traces/%s.trace" % r, "seeds": [0]}

cases = {}


def add(exp, cfg, wl):
    cid = "%s__%s" % (wl, cfg)
    if cid in cases:
        cases[cid]["tags"]["experiments"].append(exp)
        return
    c = {"id": cid, "seeds": WORKLOADS[wl]["seeds"],
         "tags": {"experiments": [exp], "config": cfg, "workload": wl},
         "overrides": CONFIGS[cfg]}
    c.update({k: v for k, v in WORKLOADS[wl].items() if k in ("trace", "trace_file")})
    cases[cid] = c


ALL = ["AI", "CPU", "AI-Qwen0.5B"] + ["CPU-" + r for r in REAL]
for cfg in ("REF", "XOR", "XRB", "REC16", "REC32"):
    for wl in ALL:
        add("E1", cfg, wl)
for cfg in ("REF", "CLOSE", "T50", "T100", "T200", "T400", "T800"):
    for wl in ["AI", "CPU"] + ["CPU-" + r for r in REAL]:
        add("E2", cfg, wl)
for cfg in ("REF", "XOR", "XOR1"):
    for wl in ALL:
        add("E5", cfg, wl)

out = list(cases.values())
# E4: mixed traces; the split address separates AI (below) from CPU (above)
mix_cfgs = {"REF": REF, "REC16": REC16, "REC16_FCFS": dict(REC16, **{"system.scheduler": "FCFS"})}
for rate in ("0", "0.25", "0.5", "0.75"):
    for name, ov in mix_cfgs.items():
        out.append({"id": "MIX-ai%s__%s" % (rate, name), "seeds": [1, 2, 3],
                    "tags": {"experiments": ["E4"], "config": name, "workload": "MIX",
                             "ai_rate": rate, "cpu_load": "0.2"},
                    "overrides": dict(ov, **{"other.e2e_split_addr": CPU_BASE}),
                    "trace": {"gen": MIX, "args": ["--ai-rate", rate, "--cpu-load", "0.2",
                                                   "--cycles", "20000000",
                                                   "--cpu-base", str(CPU_BASE)]}})

matrix = {"milestone": "m12_more", "base_config": "configs/LPDDR4_2133_x32.ini",
          "cycles": 0, "seeds": SEEDS, "cases": out}
with open(os.path.join(HERE, "m12.json"), "w") as f:
    json.dump(matrix, f, indent=1)
print("m12.json: %d cases, %d runs" % (len(out), sum(len(c["seeds"]) for c in out)))
