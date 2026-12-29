#!/usr/bin/env python3
"""Aggregate all experiments/closed_loop_gem5 CSVs into verified analysis_summary.json & DATA_TABLES.md."""

import argparse
import csv
import json
from pathlib import Path
from scipy.stats import spearmanr


def read_map(path: Path) -> dict:
    if not path.exists():
        return {}
    out = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out[row["case_id"]] = row
    return out


def fv(d: dict, k: str, default=0.0) -> float:
    return float(d.get(k, default))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    rdir = Path(args.res_dir)
    odir = Path(args.out_dir)
    odir.mkdir(parents=True, exist_ok=True)

    def load(name, fname="aggregate.csv"):
        p = rdir / name / fname
        if not p.exists():
            suf = "_agg.csv" if fname == "aggregate.csv" else "_sum.csv"
            p = rdir / f"{name}{suf}"
        return read_map(p)

    m02 = load("m02_sanity")
    m06 = load("m06_main")
    m09 = load("m09_ext")
    m12 = load("m12_more")
    dma = load("m12_dma")
    qwen = load("m12_qwen")
    gem5 = load("gem5_closed_loop", "summary.csv")

    summary = {
        "counts": {
            "m02_cases": len(m02), "m06_cases": len(m06), "m09_cases": len(m09),
            "m12_cases": len(m12), "m12_dma_cases": len(dma), "m12_qwen_cases": len(qwen),
            "gem5_cases": len(gem5),
        },
        "spearman": {},
    }

    lines = ["# STUDY Verified Summary Tables (100% self-run on study branch)", ""]

    if m02:
        lines += ["## 1. M2 Sanity Check", "| Case | n | BW (GB/s) | Bus Util (%) | Row Hit (%) | DRAM Avg/p99 (ns) | E/bit (pJ) |", "|---|---:|---:|---:|---:|---:|---:|"]
        for k in ["seq_read_norefresh", "seq_read", "seq_write", "seq_mixed30", "rand_read_norefresh", "rand_read", "seq_read_light", "rand_read_light"]:
            if k in m02:
                r = m02[k]
                lines.append(f"| `{k}` | {r['n_seeds']} | {fv(r,'bw_gbps_mean'):.4f} ± {fv(r,'bw_gbps_ci95'):.4f} | {fv(r,'bus_util_pct_mean'):.2f}% | {fv(r,'row_hit_pct_mean'):.2f}% | {fv(r,'dram_lat_avg_ns_mean'):.1f} / {fv(r,'dram_lat_p99_ns_mean'):.1f} | {fv(r,'energy_per_bit_pj_mean'):.3f} |")
        lines.append("")

    if gem5:
        lines += ["## 2. gem5 Closed-Loop Results", "| Case | CPU | Makespan (ms) | avg IPC | L2 Miss % | DRAM BW (GB/s) | DRAM Avg/p99 (ns) | Host (s) |", "|---|---|---:|---:|---:|---:|---:|---:|"]
        for k, r in gem5.items():
            ipc = sum(fv(r, f"cpu{i}_ipc") for i in range(4)) / 4.0
            lines.append(f"| `{k}` | {r['tag_cpu']} | {fv(r,'makespan_ms'):.3f} | {ipc:.4f} | {fv(r,'l2_miss_rate_pct'):.2f}% | {fv(r,'dram_bw_gbps'):.4f} | {fv(r,'rdlat_avg_ns'):.1f} / {fv(r,'rdlat_p99_ns'):.1f} | {fv(r,'host_seconds'):.1f} |")
        lines.append("")

        # Spearman correlations: trace CPU e2e_p99 vs gem5 makespan_ms, and trace AI bw vs gem5 AI makespan_ms
        if m06 and m12:
            cpu_pairs = [
                ("REF", "CPU__REF"), ("FCFS", "CPU__OPEN_PAGE__RoBaCo__FCFS"),
                ("CLOSE", "CPU__CLOSE"), ("XOR", "CPU__XOR"), ("XOR1", "CPU__XOR1"),
                ("RoCoBa", "CPU__OPEN_PAGE__RoCoBa__FRFCFS"), ("BaRoCo", "CPU__OPEN_PAGE__BaRoCo__FRFCFS"),
                ("REC16", "CPU__REC16"), ("T50", "CPU__T50"), ("T100", "CPU__T100"),
                ("T200", "CPU__T200"), ("T400", "CPU__T400"), ("T800", "CPU__T800"),
            ]
            ai_pairs = [
                ("REF", "AI__REF"), ("FCFS", "AI__OPEN_PAGE__RoBaCo__FCFS"),
                ("CLOSE", "AI__CLOSE"), ("XOR", "AI__XOR"), ("XOR1", "AI__XOR1"),
                ("RoCoBa", "AI__OPEN_PAGE__RoCoBa__FRFCFS"), ("BaRoCo", "AI__OPEN_PAGE__BaRoCo__FRFCFS"),
                ("REC16", "AI__REC16"), ("T50", "AI__T50"), ("T100", "AI__T100"),
                ("T200", "AI__T200"), ("T400", "AI__T400"), ("T800", "AI__T800"),
            ]
            for cpu_t in ("minor", "o3pf"):
                xs, ys = [], []
                for gc, tc in cpu_pairs:
                    gk = f"CPU-mix__{cpu_t}__{gc}"
                    tr = m12.get(tc) or m06.get(tc)
                    if gk in gem5 and tr:
                        xs.append(fv(tr, "e2e_lat_p99_ns_mean"))
                        ys.append(fv(gem5[gk], "makespan_ms"))
                if len(xs) >= 4:
                    rho, pval = spearmanr(xs, ys)
                    summary["spearman"][f"CPU-mix_{cpu_t}_e2ep99"] = {"n": len(xs), "rho": round(float(rho), 4), "p": round(float(pval), 5)}
                # AI (higher trace BW -> lower makespan_ms, so negate runtime or check BW vs -makespan)
                axs, ays = [], []
                for gc, tc in ai_pairs:
                    gk = f"AI-gemv__{cpu_t}__{gc}"
                    tr = m12.get(tc) or m06.get(tc)
                    if gk in gem5 and tr:
                        axs.append(fv(tr, "runtime_us_mean"))
                        ays.append(fv(gem5[gk], "makespan_ms"))
                if len(axs) >= 4:
                    rho, pval = spearmanr(axs, ays)
                    summary["spearman"][f"AI-gemv_{cpu_t}_runtime"] = {"n": len(axs), "rho": round(float(rho), 4), "p": round(float(pval), 5)}

        lines += ["## 3. Spearman Correlations (Trace vs gem5 Makespan)", json.dumps(summary["spearman"], indent=2), ""]

    (odir / "analysis_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (odir / "DATA_TABLES.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote analysis_summary.json & DATA_TABLES.md ({len(lines)} lines)")


if __name__ == "__main__":
    main()
