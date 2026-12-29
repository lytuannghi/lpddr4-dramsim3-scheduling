#!/usr/bin/env python3
"""Run gem5 RISC-V + DRAMsim3 cases (milestone M10) with provenance.

usage: run_gem5.py MATRIX.json [--jobs N] [--only ID[,ID...]] [--force]
       run_gem5.py MATRIX.json --reparse [--only ID[,ID...]]

MATRIX.json:
    {"milestone": "m10_gem5", "base_config": "configs/LPDDR4_2133_x32.ini",
     "workloads": {"CPU-mix": {"cmd": [b0, b1, b2, b3], "args": [a0, a1, a2, a3]}},
     "options": ["--max-insts", "0"],           extra system_riscv.py options
     "cases": [{"id": ..., "workload": "CPU-mix", "overrides": {...}, "tags": {...},
                "options": ["--cpu-type", "o3"]}]}     per-case options (optional)
Binaries are relative to third_party/bench/riscv/.

Each case runs gem5.opt (third_party/gem5/build/RISCV/gem5.opt) with
gem5/system_riscv.py, the DRAMsim3 config of the case (base config +
overrides) and its output in runs/<milestone>/<case>/. The record
results/<milestone>/cases/<case>.json holds the gem5 version, the DRAMsim3
commit compiled into gem5 (ext/dramsim3/DRAMsim3/FORK_COMMIT), the sha256 of
every benchmark binary and of the config, the command, the gem5 statistics
(simulated time, instructions, IPC, cache misses) and the DRAMsim3
statistics of the run, and the sha256 of every gem5 patch applied
(gem5/patches/). summary.csv is rebuilt from all records. --reparse rebuilds
the program outputs and metrics of the existing records from runs/ (after a
metric is added to the parser) without running gem5 again.
gem5 is deterministic: one run per case.

--only keeps the cases whose id contains one of the comma-separated
substrings. A case with a record is skipped ("cached") unless --force, or
unless the record failed or is a reservation ({"metrics": {"status":
"RESERVED"}}). A runner checks the record only when it reaches the case, so
two runners must not be given the same cases (use --only).
"""
import argparse
import csv
import json
import os
import re
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import resources  # noqa: E402
from run_cases import sha256, write_config, study_path  # noqa: E402

GEM5 = os.path.join(STUDY, "third_party", "gem5", "build", "RISCV", "gem5.opt")
BENCH = os.path.join(STUDY, "third_party", "bench", "riscv")
SCRIPT = os.path.join(STUDY, "gem5", "system_riscv.py")


def gem5_stats(path):
    """first-dump statistics of stats.txt as {name: float}"""
    out = {}
    with open(path) as f:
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


def pick(stats, pattern):
    return {k: v for k, v in stats.items() if re.fullmatch(pattern, k)}


def dram_metrics(js, tck=0.9375):
    s = js["0"]
    rw = s["num_read_cmds"] + s["num_write_cmds"]
    hits = s["num_read_row_hits"] + s["num_write_row_hits"]
    acc = hits + s["num_row_misses"] + s["num_row_conflicts"]
    m = {"dram_read_cmds": s["num_read_cmds"], "dram_write_cmds": s["num_write_cmds"],
         "dram_cycles": s["num_cycles"], "dram_bw_gbps": s["dram_average_bandwidth"],
         "dram_avg_bw_whole_run_gbps": rw * 64 / (s["num_cycles"] * tck) if s["num_cycles"] else 0,
         "row_hit_pct": 100.0 * hits / acc if acc else 0.0,
         "row_conflict_pct": 100.0 * s["num_row_conflicts"] / acc if acc else 0.0,
         "act_cmds": s["num_act_cmds"], "turnarounds": s["num_rd_to_wr_turnarounds"] + s["num_wr_to_rd_turnarounds"],
         "read_rejects": s["num_read_rejects"], "write_rejects": s["num_write_rejects"],
         "energy_per_bit_pj": s["energy_per_bit"],
         "cmdq_occ_avg": s["cmd_queue_occupancy_avg"], "cmdq_occ_max": s["cmd_queue_occupancy_max"],
         "drains_full": s["num_write_drains_full"], "drains_threshold": s["num_write_drains_threshold"],
         "drains_idle": s["num_write_drains_idle"]}
    for q in ("p50", "p95", "p99", "max"):
        m["rdlat_%s_ns" % q] = s["dram_read_latency_%s" % q] * tck
    m["rdlat_avg_ns"] = s["average_dram_read_latency"] * tck
    return m


def collect(rec, rdir, ncores):
    """program outputs and metrics of the run in rdir, into rec"""
    stats_path = os.path.join(rdir, "stats.txt")
    djson = os.path.join(rdir, "dramsim3", "dramsim3.json")
    outs = []
    for i in range(ncores):
        p = os.path.join(rdir, "cpu%d.out" % i)
        outs.append(open(p).read().strip() if os.path.isfile(p) else "")
    rec["program_output"] = outs
    ok = rec["exit_code"] == 0 and os.path.isfile(stats_path) and os.path.isfile(djson) and \
        all(o.endswith("OK") for o in outs)
    if ok:
        st = gem5_stats(stats_path)
        m = {"status": "OK", "sim_seconds": st.get("simSeconds"), "sim_insts": st.get("simInsts"),
             "host_seconds": st.get("hostSeconds")}
        for k, v in pick(st, r"system\.cpu\d+\.ipc").items():
            m[k.replace("system.", "")] = v
        for k, v in pick(st, r"system\.cpu\d+\.numCycles").items():
            m[k.replace("system.", "")] = v
        l2 = pick(st, r"system\.l2\w*\.overallMisses::total")
        l2a = pick(st, r"system\.l2\w*\.overallAccesses::total")
        if l2 and l2a:
            m["l2_misses"] = sum(l2.values())
            m["l2_miss_rate_pct"] = 100.0 * sum(l2.values()) / max(1.0, sum(l2a.values()))
        with open(djson) as f:
            m.update(dram_metrics(json.load(f)))
        rec["metrics"] = m
    else:
        rec["metrics"] = {"status": "FAILED", "exit_code": rec["exit_code"]}


def reparse_one(case, mx):
    """rebuild the metrics of an existing record from its run directory, without running gem5"""
    rdir = os.path.join(STUDY, "runs", mx["milestone"], case["id"])
    rec_path = os.path.join(STUDY, "results", mx["milestone"], "cases", case["id"] + ".json")
    if not (os.path.isfile(rec_path) and os.path.isdir(rdir)):
        return rec_path, "no record or run directory"
    with open(rec_path) as f:
        rec = json.load(f)
    collect(rec, rdir, len(mx["workloads"][case["workload"]]["cmd"]))
    with open(rec_path, "w") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    return rec_path, "reparsed %s" % rec["metrics"]["status"]


def run_one(case, mx, prefix, force, meta):
    rdir = os.path.join(STUDY, "runs", mx["milestone"], case["id"])
    rec_path = os.path.join(STUDY, "results", mx["milestone"], "cases", case["id"] + ".json")
    if os.path.isfile(rec_path) and not force:
        with open(rec_path) as f:
            if json.load(f).get("metrics", {}).get("status") not in ("RESERVED", "FAILED"):
                return rec_path, "cached"
    os.makedirs(os.path.join(rdir, "dramsim3"), exist_ok=True)
    cfg = os.path.join(rdir, "dram.ini")
    write_config(study_path(mx["base_config"]), case.get("overrides", {}), cfg)
    wl = mx["workloads"][case["workload"]]
    cmd = [GEM5, "-d", rdir, SCRIPT, "--dram-config", cfg,
           "--dram-outdir", os.path.join(rdir, "dramsim3")] + mx.get("options", []) + \
        case.get("options", [])
    for b, a in zip(wl["cmd"], wl["args"]):
        cmd += ["--cmd", os.path.join(BENCH, b), "--args=%s" % a]
    with open(os.path.join(rdir, "log.txt"), "w") as log:
        rc = subprocess.call(shlex.split(prefix) + cmd, stdout=log, stderr=subprocess.STDOUT, cwd=rdir)
    rec = {"milestone": mx["milestone"], "case": case["id"], "workload": case["workload"],
           "tags": dict(case.get("tags", {}), workload=case["workload"]),
           "overrides": case.get("overrides", {}), "options": case.get("options", []),
           "config_sha256": sha256(cfg),
           "benchmarks": {b: meta["bench"][b] for b in wl["cmd"]}, "args": wl["args"],
           "gem5": meta["gem5"], "dramsim3_in_gem5": meta["dramsim3"],
           "command": " ".join(os.path.relpath(c, STUDY) if c.startswith(STUDY) else c for c in cmd),
           "exit_code": rc}
    collect(rec, rdir, len(wl["cmd"]))
    os.makedirs(os.path.dirname(rec_path), exist_ok=True)
    with open(rec_path, "w") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    return rec_path, "rc=%d %s" % (rc, rec["metrics"]["status"])


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("matrix")
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--reparse", action="store_true",
                    help="rebuild the metrics of the existing records from runs/, without running gem5")
    args = ap.parse_args()
    with open(args.matrix) as f:
        mx = json.load(f)
    def wanted(cid):
        return any(s in cid for s in args.only.split(","))
    if args.reparse:
        for c in mx["cases"]:
            if wanted(c["id"]):
                path, status = reparse_one(c, mx)
                print("%-14s %s" % (status, os.path.relpath(path, STUDY)))
        write_summary(mx)
        return
    if not os.path.isfile(GEM5):
        sys.exit("gem5 is not built: run gem5/build.sh")
    ext = os.path.join(STUDY, "third_party", "gem5", "ext", "dramsim3", "DRAMsim3")
    fork = open(os.path.join(ext, "FORK_COMMIT")).read().strip() if os.path.isfile(
        os.path.join(ext, "FORK_COMMIT")) else "unknown"
    gem5_rev = subprocess.run(["git", "-C", os.path.join(STUDY, "third_party", "gem5"), "describe", "--tags", "--always"],
                              stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
    benches = {b for w in mx["workloads"].values() for b in w["cmd"]}
    pdir = os.path.join(STUDY, "gem5", "patches")
    patches = {n: sha256(os.path.join(pdir, n)) for n in sorted(os.listdir(pdir)) if n.endswith(".patch")}
    meta = {"gem5": {"version": gem5_rev, "binary_sha256": sha256(GEM5), "patches": patches},
            "dramsim3": {"fork_commit": fork, "lib_sha256": sha256(os.path.join(ext, "libdramsim3.so"))},
            "bench": {b: sha256(os.path.join(BENCH, b)) for b in benches}}
    lim = resources.limits("gem5run")
    jobs = args.jobs or lim["jobs"]
    per_job = dict(lim, jobs=1, mem_max_gb=max(3.0, lim["mem_max_gb"] / max(1, lim["jobs"])), cpu_quota_pct=100)
    prefix = resources.prefix(per_job)
    todo = [c for c in mx["cases"] if wanted(c["id"])]
    print("gem5 %s, DRAMsim3 %s, %d case(s), %d job(s), %s" % (gem5_rev, fork[:12], len(todo), jobs, prefix))
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        for path, status in pool.map(lambda c: run_one(c, mx, prefix, args.force, meta), todo):
            print("%-14s %s" % (status, os.path.relpath(path, STUDY)), flush=True)
    write_summary(mx)


def write_summary(mx):
    rdir = os.path.join(STUDY, "results", mx["milestone"])
    recs = [json.load(open(os.path.join(rdir, "cases", n))) for n in sorted(os.listdir(os.path.join(rdir, "cases")))]
    keys = sorted({k for r in recs for k in r["metrics"]})
    tkeys = sorted({k for r in recs for k in r["tags"]})
    with open(os.path.join(rdir, "summary.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case"] + tkeys + keys)
        for r in recs:
            w.writerow([r["case"]] + [r["tags"].get(k, "") for k in tkeys] + [r["metrics"].get(k, "") for k in keys])
    print("table: results/%s/summary.csv" % mx["milestone"])


if __name__ == "__main__":
    main()
