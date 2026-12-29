#!/usr/bin/env python3
"""Run a matrix of DRAMsim3 cases and record every result with its provenance.

usage: run_cases.py MATRIX.json [--binary PATH] [--jobs N] [--mem-gb G] [--only ID] [--force]

MATRIX.json (paths relative to experiments/lpddr4_scheduling/):
    {
      "milestone": "m02_bandwidth",          results/<milestone>/ and runs/<milestone>/
      "base_config": "configs/LPDDR4_2133_x32.ini",
      "cycles": 0,                           -c of dramsim3main (0: until done)
      "seeds": [1, 2, 3],                    default seeds of every case
      "overrides": {"system.cmd_queue_size": 8},   applied to every case
      "cases": [
        {"id": "seq_read",
         "trace": {"gen": "workloads/gen_micro.py", "args": ["seq_read", "--n", "1000000"]},
         "overrides": {"other.epoch_period": 100000},
         "seeds": [1]},
        {"id": "real_x", "trace_file": "runs/m08_real/x.trace", "seeds": [0]}
      ]
    }

A generator is called as `python3 GEN ARGS... --seed S --out FILE`; traces are
cached in runs/traces/ by the hash of (generator source, args, seed).

For every (case, seed) the run directory runs/<milestone>/<case>/s<seed>/
holds config.ini, the dramsim3main output files and log.txt. The record
results/<milestone>/cases/<case>__s<seed>.json holds the provenance (git
commit of the simulator, sha256 of the binary, the config and the trace, the
exact command) and the metrics, and the summary files are rebuilt from all
records: summary.csv (one row per run) and aggregate.csv (per case: mean,
standard deviation and 95 % confidence half-width over the seeds).

Every dramsim3main and generator process runs under the study's resource
limiter (cgroup memory cap, CPU quota, nice); --jobs defaults to its advice.
"""
import argparse
import configparser
import csv
import hashlib
import json
import math
import os
import shlex
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(STUDY))
sys.path.insert(0, HERE)
import resources  # noqa: E402

# Student t, two-sided 95 %, by degrees of freedom
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
       8: 2.306, 9: 2.262, 10: 2.228, 15: 2.131, 20: 2.086, 30: 2.042}


def t95(df):
    keys = sorted(k for k in T95 if k <= df)
    return T95[keys[-1]] if keys else float("nan")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", REPO] + list(args),
                                   universal_newlines=True).strip()


def study_path(p):
    return p if os.path.isabs(p) else os.path.join(STUDY, p)


# ---------------------------------------------------------------- simulator

def build_binary(commit):
    """dramsim3main built from a clean export of `commit` (cached)."""
    out = os.path.join(STUDY, "third_party", "dramsim3", commit[:12])
    exe = os.path.join(out, "build", "dramsim3main")
    if os.path.isfile(exe):
        return exe
    os.makedirs(out, exist_ok=True)
    subprocess.check_call("git -C %s archive %s | tar -x -C %s --exclude=Docs"
                          % (shlex.quote(REPO), commit, shlex.quote(out)),
                          shell=True)
    lim = resources.limits("dramsim3")
    prefix = resources.prefix(lim)
    os.makedirs(os.path.join(out, "build"), exist_ok=True)
    cmake = "uvx --from cmake cmake" if subprocess.call(
        "command -v cmake >/dev/null", shell=True) else "cmake"
    subprocess.check_call("cd %s/build && %s .. > cmake.log 2>&1 && "
                          "%s make -j%d dramsim3main > make.log 2>&1"
                          % (shlex.quote(out), cmake, prefix, lim["jobs"]),
                          shell=True)
    return exe


# ---------------------------------------------------------------- configs

def write_config(base, overrides, dst):
    cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    cp.optionxform = str
    cp.read(base)
    for key, value in overrides.items():
        sec, opt = key.split(".", 1)
        if not cp.has_section(sec):
            cp.add_section(sec)
        cp.set(sec, opt, str(value).lower() if isinstance(value, bool)
               else str(value))
    with open(dst, "w") as f:
        cp.write(f)


# ---------------------------------------------------------------- traces

def get_trace(spec, seed, prefix):
    if "trace_file" in spec:
        path = study_path(spec["trace_file"])
        return path, {"file": spec["trace_file"]}
    gen = study_path(spec["trace"]["gen"])
    args = [str(a) for a in spec["trace"]["args"]]
    key = hashlib.sha256(json.dumps([sha256(gen), args, seed]).encode())
    name = "%s_%s.trace" % (os.path.basename(gen)[:-3], key.hexdigest()[:16])
    tdir = os.path.join(STUDY, "runs", "traces")
    os.makedirs(tdir, exist_ok=True)
    path = os.path.join(tdir, name)
    meta_path = path + ".json"
    if not (os.path.isfile(path) and os.path.isfile(meta_path)):
        # a private temporary name: two jobs may generate the same trace at once
        tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
        cmd = ["python3", gen] + args + ["--seed", str(seed), "--out", tmp]
        subprocess.check_call(shlex.split(prefix) + cmd)
        os.replace(tmp, path)
        with open(path) as f:
            n = sum(1 for _ in f)
        meta = {"generator": os.path.relpath(gen, STUDY), "args": args,
                "seed": seed, "lines": n, "sha256": sha256(path),
                "generator_sha256": sha256(gen)}
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=1)
    with open(meta_path) as f:
        return path, json.load(f)


# ---------------------------------------------------------------- metrics

def metrics(summary, stats):
    m = summary["memory"]
    c, perf, lat, en = m["counters"], m["performance"], m["latency_cycles"], m["energy"]
    tck = m["config"]["tCK_ns"]
    hits = c["num_read_row_hits"] + c["num_write_row_hits"]
    acc = hits + c["num_row_misses"] + c["num_row_conflicts"]
    pct = lambda a, b: 100.0 * a / b if b else 0.0
    out = {
        "exit_code": summary["exit_code"],
        "status": summary["status"],
        "cycles": summary["run"]["cycles_simulated"],
        "bw_gbps": perf["dram_average_bandwidth_gbps"],
        "util_pct": perf["bus_utilization_pct"],
        "active_cycles": perf["active_cycles"],
        "read_cmds": c["num_read_cmds"],
        "write_cmds": c["num_write_cmds"],
        "reads_done": c["num_reads_done"],
        "writes_done": c["num_writes_done"],
        "act_cmds": c["num_act_cmds"],
        "ref_cmds": c["num_ref_cmds"],
        "row_hit_pct": pct(hits, acc),
        "row_miss_pct": pct(c["num_row_misses"], acc),
        "row_conflict_pct": pct(c["num_row_conflicts"], acc),
        "turnarounds": c["num_rd_to_wr_turnarounds"] + c["num_wr_to_rd_turnarounds"],
        "write_buf_hits": c["num_write_buf_hits"],
        "write_merges": c["num_write_merges"],
        "read_rejects": c["num_read_rejects"],
        "write_rejects": c["num_write_rejects"],
        "energy_pj": en["total_pj"],
        "energy_per_bit_pj": en["energy_per_bit_pj"],
        "avg_power_mw": en["average_power_mw"],
        "tck_ns": tck,
    }
    for name, key in (("rdlat", "dram_read_latency"), ("wrlat", "write_latency")):
        d = lat[key]
        for q in ("avg", "p50", "p95", "p99", "max"):
            out["%s_%s_cyc" % (name, q)] = d[q]
            out["%s_%s_ns" % (name, q)] = d[q] * tck
    inp = summary["input"]
    for name, key in (("e2e", "e2e_read_latency_cycles"), ("accdelay", "accept_delay_cycles")):
        d = inp.get(key)
        if d:
            for q in ("avg", "p50", "p95", "p99", "max"):
                out["%s_%s_cyc" % (name, q)] = d[q]
                out["%s_%s_ns" % (name, q)] = d[q] * tck
    out["warnings"] = "; ".join(summary["errors"] + summary["warnings"])
    return out


# ---------------------------------------------------------------- runner

def run_one(job, exe, prefix, force):
    case, seed, mx = job["case"], job["seed"], job["matrix"]
    rdir = os.path.join(STUDY, "runs", mx["milestone"], case["id"], "s%d" % seed)
    rec_path = os.path.join(STUDY, "results", mx["milestone"], "cases",
                            "%s__s%d.json" % (case["id"], seed))
    if os.path.isfile(rec_path) and not force:
        with open(rec_path) as f:
            if json.load(f)["metrics"].get("status") == "OK":
                return rec_path, "cached"      # a failed run is run again
    os.makedirs(rdir, exist_ok=True)
    for f in os.listdir(rdir):
        os.remove(os.path.join(rdir, f))
    overrides = dict(mx.get("overrides", {}))
    overrides.update(case.get("overrides", {}))
    cfg = os.path.join(rdir, "config.ini")
    write_config(study_path(case.get("base_config", mx["base_config"])), overrides, cfg)
    trace, tmeta = get_trace(case, seed, prefix)
    cycles = case.get("cycles", mx.get("cycles", 0))
    cmd = [exe, cfg, "-c", str(cycles), "-t", trace, "-o", rdir]
    with open(os.path.join(rdir, "log.txt"), "w") as log:
        rc = subprocess.call(shlex.split(prefix) + cmd, stdout=log,
                             stderr=subprocess.STDOUT)
    rec = {"milestone": mx["milestone"], "case": case["id"], "seed": seed,
           "overrides": overrides,
           "base_config": case.get("base_config", mx["base_config"]),
           "config_sha256": sha256(cfg), "trace": tmeta,
           "trace_sha256": tmeta.get("sha256") or sha256(trace),
           "simulator_commit": job["commit"], "binary_sha256": job["binary_sha"],
           "command": " ".join(os.path.relpath(a, STUDY) if a.startswith(STUDY) else a
                               for a in cmd),
           "exit_code": rc, "tags": case.get("tags", {})}
    sfile = os.path.join(rdir, "dramsim3_summary.json")
    if rc in (0, 2) and os.path.isfile(sfile):
        with open(sfile) as f:
            summary = json.load(f)
        with open(os.path.join(rdir, "dramsim3.json")) as f:
            stats = json.load(f)
        rec["metrics"] = metrics(summary, stats)
        rec["summary"] = {"run": summary["run"], "input": summary["input"],
                          "memory": summary["memory"]}
    else:
        rec["metrics"] = {"exit_code": rc, "status": "FAILED"}
    os.makedirs(os.path.dirname(rec_path), exist_ok=True)
    with open(rec_path, "w") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    return rec_path, "rc=%d" % rc


def rebuild_tables(milestone):
    rdir = os.path.join(STUDY, "results", milestone)
    recs = []
    for name in sorted(os.listdir(os.path.join(rdir, "cases"))):
        with open(os.path.join(rdir, "cases", name)) as f:
            recs.append(json.load(f))
    if not recs:
        return
    mkeys = sorted({k for r in recs for k in r["metrics"]})
    tkeys = sorted({k for r in recs for k in r.get("tags", {})})
    with open(os.path.join(rdir, "summary.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "seed"] + tkeys + mkeys + ["trace_sha256", "simulator_commit"])
        for r in recs:
            w.writerow([r["case"], r["seed"]] + [r.get("tags", {}).get(k, "") for k in tkeys]
                       + [r["metrics"].get(k, "") for k in mkeys]
                       + [r["trace_sha256"], r["simulator_commit"]])
    numeric = [k for k in mkeys
               if all(isinstance(r["metrics"].get(k), (int, float)) for r in recs
                      if k in r["metrics"])]
    by_case = {}
    for r in recs:
        by_case.setdefault(r["case"], []).append(r)
    with open(os.path.join(rdir, "aggregate.csv"), "w", newline="") as f:
        w = csv.writer(f)
        head = ["case", "n_seeds"] + tkeys
        for k in numeric:
            head += [k + "_mean", k + "_sd", k + "_ci95"]
        w.writerow(head)
        for case, rs in by_case.items():
            row = [case, len(rs)] + [rs[0].get("tags", {}).get(k, "") for k in tkeys]
            for k in numeric:
                vals = [r["metrics"][k] for r in rs if k in r["metrics"]]
                n = len(vals)
                mean = sum(vals) / n if n else float("nan")
                sd = (math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
                      if n > 1 else 0.0)
                ci = t95(n - 1) * sd / math.sqrt(n) if n > 1 else 0.0
                row += ["%.6g" % mean, "%.6g" % sd, "%.6g" % ci]
            w.writerow(row)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("matrix")
    ap.add_argument("--binary", help="dramsim3main to use (default: build HEAD)")
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--only", default="", help="run cases whose id contains this")
    ap.add_argument("--force", action="store_true", help="rerun cached cases")
    ap.add_argument("--allow-dirty", action="store_true",
                    help="allow uncommitted changes in src/")
    ap.add_argument("--commit", help="build and use the simulator of this "
                    "commit instead of HEAD (e.g. to measure a fix)")
    ap.add_argument("--mem-gb", type=float, default=0,
                    help="memory limit of each job in GB (default: the share "
                    "of the task budget); large traces need more")
    args = ap.parse_args()
    with open(args.matrix) as f:
        mx = json.load(f)
    commit = git("rev-parse", args.commit or "HEAD")
    # content only: the shared folder changes file modes (chmod) under git
    dirty = 0 if args.commit else subprocess.call(
        ["git", "-C", REPO, "-c", "core.fileMode=false",
         "diff", "--quiet", "HEAD", "--", "src"])
    if dirty and not args.allow_dirty and not args.binary:
        sys.exit("src/ has uncommitted changes: commit them first (the record "
                 "must name the simulator commit) or pass --allow-dirty")
    exe = os.path.abspath(args.binary) if args.binary else build_binary(commit)
    if args.binary:
        commit += "+external-binary"
    elif dirty:
        commit += "+dirty"
    lim = resources.limits("dramsim3")
    jobs = args.jobs or lim["jobs"]
    per_job = dict(lim, jobs=1, cpu_quota_pct=100,
                   mem_max_gb=args.mem_gb or max(0.5, lim["mem_max_gb"] / max(1, jobs)))
    prefix = resources.prefix(per_job)
    print("simulator %s (%s), %d job(s), limits per job: %s"
          % (commit[:12], exe, jobs, prefix))
    binary_sha = sha256(exe)
    todo = []
    for case in mx["cases"]:
        if args.only and args.only not in case["id"]:
            continue
        for seed in case.get("seeds", mx.get("seeds", [1])):
            todo.append({"case": case, "seed": seed, "matrix": mx,
                         "commit": commit, "binary_sha": binary_sha})
    # generate the traces first, one at a time (deterministic cache)
    for job in todo:
        if "trace" in job["case"]:
            get_trace(job["case"], job["seed"], prefix)
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        for path, status in pool.map(lambda j: run_one(j, exe, prefix, args.force), todo):
            print("%-8s %s" % (status, os.path.relpath(path, STUDY)))
    rebuild_tables(mx["milestone"])
    print("tables: results/%s/summary.csv, aggregate.csv" % mx["milestone"])


if __name__ == "__main__":
    main()
