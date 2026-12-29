#!/usr/bin/env python3
"""Run experiments/closed_loop_gem5 gem5 closed-loop cases sequentially (1 job at a time to prevent VM OOM)."""

import argparse
import csv
import json
import re
import shlex
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from run_study_traces import apply_overrides

STUDY = Path(__file__).resolve().parent.parent
REPO = STUDY.parent
EXPS = REPO / "experiments" / "lpddr4_scheduling"
GEM5 = EXPS / "third_party" / "gem5" / "build" / "RISCV" / "gem5.opt"
BENCH = EXPS / "third_party" / "bench" / "riscv"
SYS_PY = EXPS / "gem5" / "system_riscv.py"


def parse_stats_txt(path: Path) -> dict:
    out = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("---------- End"):
                break
            m = re.match(r"^(\S+)\s+([-+0-9.eE]+|nan|inf)\s", line)
            if m:
                try:
                    out[m.group(1)] = float(m.group(2))
                except ValueError:
                    pass
    return out


def dram_metrics(js: dict, tck: float = 0.9375) -> dict:
    s = js["0"]
    rw = s["num_read_cmds"] + s["num_write_cmds"]
    hits = s["num_read_row_hits"] + s["num_write_row_hits"]
    acc = hits + s["num_row_misses"] + s["num_row_conflicts"]
    m = {
        "dram_cycles": s["num_cycles"],
        "dram_bw_gbps": round(float(s["dram_average_bandwidth"]), 4),
        "dram_avg_bw_whole_gbps": round(rw * 64 / (s["num_cycles"] * tck), 4) if s["num_cycles"] else 0.0,
        "row_hit_pct": round(100.0 * hits / acc, 2) if acc else 0.0,
        "row_conflict_pct": round(100.0 * s["num_row_conflicts"] / acc, 2) if acc else 0.0,
        "act_cmds": int(s["num_act_cmds"]),
        "turnarounds": int(s["num_rd_to_wr_turnarounds"] + s["num_wr_to_rd_turnarounds"]),
        "read_rejects": int(s["num_read_rejects"]),
        "write_rejects": int(s["num_write_rejects"]),
        "energy_per_bit_pj": round(float(s["energy_per_bit"]), 3),
        "cmdq_occ_avg": round(float(s["cmd_queue_occupancy_avg"]), 3),
        "cmdq_occ_max": float(s["cmd_queue_occupancy_max"]),
        "rdlat_avg_ns": round(float(s["average_dram_read_latency"]) * tck, 2),
        "rdlat_p50_ns": round(float(s["dram_read_latency_p50"]) * tck, 2),
        "rdlat_p95_ns": round(float(s["dram_read_latency_p95"]) * tck, 2),
        "rdlat_p99_ns": round(float(s["dram_read_latency_p99"]) * tck, 2),
    }
    return m


def run_one(mx: dict, case: dict, base_ini: Path, force: bool):
    milestone = mx["milestone"]
    res_dir = STUDY / "results" / milestone
    cases_dir = res_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    case_json = cases_dir / f"{case['id']}.json"

    if not force and case_json.exists():
        try:
            old = json.loads(case_json.read_text(encoding="utf-8"))
            if old.get("metrics", {}).get("status") == "OK":
                return old["metrics"]
        except Exception:
            pass

    rdir = STUDY / "runs" / milestone / case["id"]
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True, exist_ok=True)

    cfg_path = rdir / "dramsim3_config.ini"
    apply_overrides(base_ini, case.get("overrides", {}), cfg_path)

    wl = mx["workloads"][case["workload"]]
    ncores = len(wl["cmd"])
    cmd = [str(GEM5), "-d", str(rdir), str(SYS_PY), "--dram-config", str(cfg_path)]
    for b in wl["cmd"]:
        cmd.extend(["--cmd", str(BENCH / b)])
    for a in wl["args"]:
        cmd.append(f"--args={a}")
    cmd.extend(mx.get("options", []))
    cmd.extend(case.get("options", []))

    t0 = time.time()
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(REPO))
    wall_s = time.time() - t0

    outs = []
    for i in range(ncores):
        p = rdir / f"cpu{i}.out"
        outs.append(p.read_text(encoding="utf-8").strip() if p.exists() else "")

    stats_path = rdir / "stats.txt"
    djson = rdir / "dramsim3" / "dramsim3.json"
    ok = (proc.returncode == 0) and stats_path.exists() and djson.exists() and all(o.endswith("OK") for o in outs)
    if not ok:
        raise RuntimeError(f"{case['id']} failed (rc={proc.returncode}): outs={outs}\n{proc.stderr[-600:]}")

    st = parse_stats_txt(stats_path)
    if "simSeconds" not in st:
        raise RuntimeError(f"{case['id']} missing simSeconds in stats.txt")

    m = {
        "case_id": case["id"],
        "status": "OK",
        **{f"tag_{k}": v for k, v in case.get("tags", {}).items()},
        "sim_seconds": round(st["simSeconds"], 6),
        "makespan_ms": round(st["simSeconds"] * 1000.0, 3),
        "sim_insts": int(st.get("simInsts", 0)),
        "host_seconds": round(wall_s, 1),
    }
    for i in range(ncores):
        m[f"cpu{i}_cycles"] = int(st.get(f"system.cpu{i}.numCycles", 0))
        m[f"cpu{i}_ipc"] = round(float(st.get(f"system.cpu{i}.ipc", 0.0)), 4)

    l2m = sum(v for k, v in st.items() if re.fullmatch(r"system\.l2\w*\.overallMisses::total", k))
    l2a = sum(v for k, v in st.items() if re.fullmatch(r"system\.l2\w*\.overallAccesses::total", k))
    m["l2_misses"] = int(l2m)
    m["l2_miss_rate_pct"] = round(100.0 * l2m / max(1.0, l2a), 2)

    m.update(dram_metrics(json.loads(djson.read_text(encoding="utf-8"))))
    case_json.write_text(json.dumps({"command": cmd, "program_output": outs, "metrics": m}, indent=1), encoding="utf-8")
    print(f"  [OK] {case['id']} -> {m['makespan_ms']:.3f} ms, bw={m['dram_bw_gbps']:.3f} GB/s ({wall_s:.1f}s)", flush=True)
    return m


def rebuild_csv(mx: dict):
    res_dir = STUDY / "results" / mx["milestone"]
    cases_dir = res_dir / "cases"
    order = {c["id"]: i for i, c in enumerate(mx["cases"])}
    rows = []
    for p in cases_dir.glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("metrics", {}).get("status") == "OK":
            rows.append(d["metrics"])
    rows.sort(key=lambda r: order.get(r["case_id"], 99999))
    if not rows:
        return
    fields = list(rows[0].keys())
    with (res_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"[{mx['milestone']}] Wrote {len(rows)} cases -> {res_dir / 'summary.csv'}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("matrix")
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    mx = json.loads(Path(args.matrix).read_text(encoding="utf-8"))
    base_ini = REPO / mx["base_config"]
    cases = mx["cases"]
    if args.only:
        toks = [t for t in args.only.split(",") if t]
        cases = [c for c in cases if any(t in c["id"] for t in toks)]

    print(f"Running {len(cases)} gem5 cases with jobs={args.jobs}...", flush=True)
    if args.jobs <= 1:
        for c in cases:
            run_one(mx, c, base_ini, args.force)
            rebuild_csv(mx)
    else:
        csv_lock = threading.Lock()
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futs = [pool.submit(run_one, mx, c, base_ini, args.force) for c in cases]
            for fut in as_completed(futs):
                fut.result()
                with csv_lock:
                    rebuild_csv(mx)


if __name__ == "__main__":
    main()
