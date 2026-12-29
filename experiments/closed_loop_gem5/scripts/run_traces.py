#!/usr/bin/env python3
"""Run experiments/closed_loop_gem5 DRAMsim3 trace matrices cleanly with zero Reference path coupling."""

import argparse
import csv
import hashlib
import json
import math
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

STUDY = Path(__file__).resolve().parent.parent
REPO = STUDY.parent
BIN = REPO / "build" / "dramsim3main"
TRACE_CACHE = STUDY / "runs" / "traces"

# Exact Student-t 95% two-sided critical values for df = n - 1
T_CRIT_95 = {1: 12.7062, 2: 4.30265, 3: 3.18245, 4: 2.77645, 5: 2.57058}


def apply_overrides(base_ini: Path, overrides: dict, out_ini: Path):
    text = base_ini.read_text(encoding="utf-8")
    # Update lines in place or insert under section cleanly without stripping comments
    by_sec = {}
    for k, v in overrides.items():
        sec, key = k.split(".", 1)
        by_sec.setdefault(sec, {})[key] = str(v)

    lines = text.splitlines()
    out_lines = []
    cur_sec = None
    seen = set()
    for line in lines:
        s = line.strip()
        m = re.match(r"^\[([^\]]+)\]$", s)
        if m:
            if cur_sec in by_sec:
                for key, val in by_sec[cur_sec].items():
                    if (cur_sec, key) not in seen:
                        out_lines.append(f"{key} = {val}")
                        seen.add((cur_sec, key))
            cur_sec = m.group(1)
            out_lines.append(line)
            continue
        if cur_sec in by_sec and not s.startswith(";") and "=" in line:
            key = line.split("=", 1)[0].strip()
            if key in by_sec[cur_sec]:
                out_lines.append(f"{key} = {by_sec[cur_sec][key]}")
                seen.add((cur_sec, key))
                continue
        out_lines.append(line)
    if cur_sec in by_sec:
        for key, val in by_sec[cur_sec].items():
            if (cur_sec, key) not in seen:
                out_lines.append(f"{key} = {val}")
                seen.add((cur_sec, key))
    out_ini.parent.mkdir(parents=True, exist_ok=True)
    out_ini.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def ensure_trace(gen_rel: str, args: list, seed: int) -> Path:
    TRACE_CACHE.mkdir(parents=True, exist_ok=True)
    key_obj = {"gen": gen_rel, "args": args, "seed": seed}
    digest = hashlib.sha256(json.dumps(key_obj, sort_keys=True).encode()).hexdigest()[:16]
    stem = Path(gen_rel).stem
    tpath = TRACE_CACHE / f"{stem}_s{seed}_{digest}.trace"
    if tpath.exists() and tpath.stat().st_size > 0:
        return tpath
    tmp = TRACE_CACHE / f"{tpath.name}.part"
    cmd = ["python3", str(REPO / gen_rel), "--out", str(tmp), "--seed", str(seed)] + list(args)
    subprocess.run(cmd, check=True, cwd=str(REPO))
    tmp.replace(tpath)
    return tpath


def extract_metrics(summary: dict, case: dict, seed: int) -> dict:
    mem = summary["memory"]
    c = mem["counters"]
    perf = mem["performance"]
    lat = mem["latency_cycles"]
    rlat = lat["read_latency"]
    dlat = lat["dram_read_latency"]
    q = mem.get("queues", {})
    eng = mem.get("energy", {})
    inp = summary.get("input", {})
    e2e = inp.get("e2e_read_latency_cycles", {})
    e2e_b = inp.get("e2e_read_latency_cycles_below_split", {})
    e2e_a = inp.get("e2e_read_latency_cycles_above_split", {})
    acc = inp.get("accept_delay_cycles", {})

    tck = float(mem["config"]["tCK_ns"])
    reads = int(c["num_reads_done"])
    writes = int(c["num_writes_done"])
    rhits = int(c["num_read_row_hits"])
    whits = int(c["num_write_row_hits"])
    tot = reads + writes
    row_hit_pct = (100.0 * (rhits + whits) / tot) if tot else 0.0
    cycles = int(c["num_cycles"])
    fin_cyc = int(inp.get("finished_at_cycle", 0))
    served_offered_pct = (100.0 * fin_cyc / cycles) if (cycles and fin_cyc) else 100.0

    return {
        "case_id": case["id"],
        "seed": seed,
        "status": summary.get("status", "UNKNOWN"),
        "exit_code": int(summary.get("exit_code", 0)),
        "warnings_cnt": len(summary.get("warnings", [])),
        **{f"tag_{k}": (",".join(v) if isinstance(v, list) else v) for k, v in case.get("tags", {}).items()},
        "cycles": cycles,
        "finished_at_cycle": fin_cyc,
        "served_offered_pct": round(served_offered_pct, 3),
        "runtime_us": round(cycles * tck / 1000.0, 3),
        "reads_done": reads,
        "writes_done": writes,
        "bw_gbps": round(float(perf["dram_average_bandwidth_gbps"]), 4),
        "bus_util_pct": round(float(perf["bus_utilization_pct"]), 2),
        "row_hit_pct": round(row_hit_pct, 2),
        "act_cmds": int(c["num_act_cmds"]),
        "pre_cmds": int(c["num_pre_cmds"]),
        "ref_cmds": int(c["num_ref_cmds"]),
        "refb_cmds": int(c["num_refb_cmds"]),
        "srefe_cmds": int(c["num_srefe_cmds"]),
        "turnarounds": int(c["num_rd_to_wr_turnarounds"]) + int(c["num_wr_to_rd_turnarounds"]),
        "write_drains": int(c["num_write_drains_full"]) + int(c["num_write_drains_threshold"]) + int(c["num_write_drains_idle"]),
        "dram_lat_avg_ns": round(float(dlat["avg"]) * tck, 2),
        "dram_lat_p50_ns": round(float(dlat["p50"]) * tck, 2),
        "dram_lat_p95_ns": round(float(dlat["p95"]) * tck, 2),
        "dram_lat_p99_ns": round(float(dlat["p99"]) * tck, 2),
        "ctrl_lat_p99_ns": round(float(rlat["p99"]) * tck, 2),
        "e2e_lat_avg_ns": round(float(e2e.get("avg", 0.0)) * tck, 2),
        "e2e_lat_p50_ns": round(float(e2e.get("p50", 0.0)) * tck, 2),
        "e2e_lat_p95_ns": round(float(e2e.get("p95", 0.0)) * tck, 2),
        "e2e_lat_p99_ns": round(float(e2e.get("p99", 0.0)) * tck, 2),
        "e2e_below_p99_ns": round(float(e2e_b.get("p99", 0.0)) * tck, 2),
        "e2e_above_p99_ns": round(float(e2e_a.get("p99", 0.0)) * tck, 2),
        "e2e_above_avg_ns": round(float(e2e_a.get("avg", 0.0)) * tck, 2),
        "accept_delay_avg_cyc": round(float(acc.get("avg", 0.0)), 2),
        "cmdq_avg": round(float(q.get("cmd_queue", {}).get("avg_per_channel", 0.0)), 2),
        "rdbuf_avg": round(float(q.get("read_buffer", {}).get("avg_per_channel", 0.0)), 2),
        "wrbuf_avg": round(float(q.get("write_buffer", {}).get("avg_per_channel", 0.0)), 2),
        "avg_power_mw": round(float(eng.get("average_power_mw", 0.0)), 2),
        "energy_per_bit_pj": round(float(eng.get("energy_per_bit_pj", 0.0)), 3),
    }


def run_one(milestone: str, base_ini: Path, case: dict, seed: int, trace_path: Path, force: bool):
    res_dir = STUDY / "results" / milestone
    cases_dir = res_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    case_json = cases_dir / f"{case['id']}__s{seed}.json"

    if not force and case_json.exists():
        try:
            old = json.loads(case_json.read_text(encoding="utf-8"))
            if old.get("metrics", {}).get("status") in ("OK", "WARNING"):
                return old["metrics"]
        except Exception:
            pass

    rdir = STUDY / "runs" / milestone / f"{case['id']}__s{seed}"
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True, exist_ok=True)

    cfg_path = rdir / "config.ini"
    apply_overrides(base_ini, case.get("overrides", {}), cfg_path)
    cmd = [str(BIN), str(cfg_path), "-t", str(trace_path), "-c", "0", "-o", str(rdir)]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    summary_file = rdir / "dramsim3_summary.json"
    if proc.returncode not in (0, 2) or not summary_file.exists():
        raise RuntimeError(f"{case['id']} s{seed} failed (rc={proc.returncode}): {proc.stderr[-500:]}")
    summary = json.loads(summary_file.read_text(encoding="utf-8"))
    if summary.get("status") not in ("OK", "WARNING"):
        raise RuntimeError(f"{case['id']} s{seed} status={summary.get('status')}: {summary.get('errors')}")

    m = extract_metrics(summary, case, seed)
    case_json.write_text(json.dumps({"command": cmd, "metrics": m, "summary": summary}, indent=1), encoding="utf-8")

    # Clean large intermediate files immediately after saving case JSON
    for fn in ("dramsim3.json", "dramsim3epoch.json"):
        p = rdir / fn
        if p.exists():
            p.unlink()
    return m


def rebuild_csvs(milestone: str, cases: list):
    res_dir = STUDY / "results" / milestone
    cases_dir = res_dir / "cases"
    order = {c["id"]: i for i, c in enumerate(cases)}
    rows = []
    for p in cases_dir.glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        m = d["metrics"]
        if m.get("status") in ("OK", "WARNING"):
            rows.append(m)
    rows.sort(key=lambda r: (order.get(r["case_id"], 99999), int(r["seed"])))
    if not rows:
        return
    # Collect union of all keys preserving order
    fieldnames = []
    for r in rows:
        for k in r.keys():
            if k not in fieldnames:
                fieldnames.append(k)
    with (res_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    # Aggregate by case_id across seeds
    by_case = {}
    for r in rows:
        by_case.setdefault(r["case_id"], []).append(r)

    num_cols = [
        "cycles", "served_offered_pct", "runtime_us", "bw_gbps", "bus_util_pct", "row_hit_pct",
        "act_cmds", "pre_cmds", "ref_cmds", "refb_cmds", "srefe_cmds", "turnarounds", "write_drains",
        "dram_lat_avg_ns", "dram_lat_p50_ns", "dram_lat_p95_ns", "dram_lat_p99_ns", "ctrl_lat_p99_ns",
        "e2e_lat_avg_ns", "e2e_lat_p50_ns", "e2e_lat_p95_ns", "e2e_lat_p99_ns",
        "e2e_below_p99_ns", "e2e_above_p99_ns", "e2e_above_avg_ns", "accept_delay_avg_cyc",
        "cmdq_avg", "rdbuf_avg", "wrbuf_avg", "avg_power_mw", "energy_per_bit_pj"
    ]
    agg_rows = []
    for cid in sorted(by_case.keys(), key=lambda x: order.get(x, 99999)):
        rs = by_case[cid]
        n = len(rs)
        out = {"case_id": cid, "n_seeds": n}
        for k, v in rs[0].items():
            if k.startswith("tag_"):
                out[k] = v
        for col in num_cols:
            vals = [float(x[col]) for x in rs if col in x]
            if not vals:
                continue
            mean = sum(vals) / n
            sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
            ci = T_CRIT_95.get(n - 1, 1.96) * sd / math.sqrt(n) if n > 1 else 0.0
            out[f"{col}_mean"] = round(mean, 4)
            out[f"{col}_std"] = round(sd, 4)
            out[f"{col}_ci95"] = round(ci, 4)
        agg_rows.append(out)

    agg_fields = []
    for r in agg_rows:
        for k in r.keys():
            if k not in agg_fields:
                agg_fields.append(k)
    with (res_dir / "aggregate.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=agg_fields)
        w.writeheader()
        w.writerows(agg_rows)
    print(f"[{milestone}] Wrote {len(rows)} run rows & {len(agg_rows)} aggregated cases.")


def reparse_milestone(milestone: str, cases: list):
    res_dir = STUDY / "results" / milestone
    cases_dir = res_dir / "cases"
    by_id = {c["id"]: c for c in cases}
    updated = 0
    for p in cases_dir.glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        summary = d.get("summary")
        if not summary:
            continue
        old_m = d.get("metrics", {})
        cid = old_m.get("case_id") or p.stem.split("__s")[0]
        seed = int(old_m.get("seed") or p.stem.split("__s")[1])
        case = by_id.get(cid, {"id": cid, "tags": {}})
        d["metrics"] = extract_metrics(summary, case, seed)
        p.write_text(json.dumps(d, indent=1), encoding="utf-8")
        updated += 1
    print(f"[{milestone}] Reparsed {updated} case JSONs.")
    rebuild_csvs(milestone, cases)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("matrix", help="Path to matrix JSON")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--reparse", action="store_true", help="Re-extract metrics from saved case JSON summaries")
    ap.add_argument("--only", default="", help="Comma-separated substrings to filter case_id")
    args = ap.parse_args()

    mat = json.loads(Path(args.matrix).read_text(encoding="utf-8"))
    milestone = mat["milestone"]
    base_ini = REPO / mat["base_config"]
    cases = mat["cases"]
    if args.reparse:
        reparse_milestone(milestone, cases)
        return
    if args.only:
        toks = [t for t in args.only.split(",") if t]
        cases = [c for c in cases if any(t in c["id"] for t in toks)]

    t0 = time.time()
    # Generate unique traces sequentially first so large generators (Qwen) don't contend on RAM
    unique_traces = {}
    for c in cases:
        tr = c["trace"]
        for s in c["seeds"]:
            key = (tr["gen"], tuple(tr.get("args", [])), s)
            if key not in unique_traces:
                unique_traces[key] = ensure_trace(tr["gen"], tr.get("args", []), s)
    print(f"[{milestone}] {len(unique_traces)} traces ready in {time.time() - t0:.1f}s")

    jobs = []
    for c in cases:
        tr = c["trace"]
        for s in c["seeds"]:
            key = (tr["gen"], tuple(tr.get("args", [])), s)
            jobs.append((c, s, unique_traces[key]))

    done = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futs = [pool.submit(run_one, milestone, base_ini, c, s, tp, args.force) for c, s, tp in jobs]
        for fut in as_completed(futs):
            fut.result()
            done += 1
            if done % 16 == 0 or done == len(jobs):
                print(f"[{milestone}] {done}/{len(jobs)} runs finished ({time.time() - t0:.1f}s)")

    rebuild_csvs(milestone, mat["cases"])


if __name__ == "__main__":
    main()
