#!/usr/bin/env python3
"""Tables and figures of the M9 surveys (parts A and B).

usage: third_party/venv-plot/bin/python scripts/analyze_ext.py

Reads results/m09_ext/cases/*.json (tags: survey, point, workload, ...) and
writes results/m09_ext/tables.md and results/m09_ext/figures/*.png.
Each survey changes one thing against the base configuration; its points
are reported as mean ± 95 % CI over the seeds (3 per point).
"""
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plots  # noqa: E402
from analyze_main import last_trace_cycle, stats  # noqa: E402

STUDY = os.path.dirname(HERE)
OUT = os.path.join(STUDY, "results", "m09_ext")
COLS = {  # key: (header, format)
    "bw_gbps": ("bandwidth (GB/s)", "%.3f"), "served_pct": ("served / offered (%)", "%.1f"),
    "row_hit_pct": ("row hit (%)", "%.1f"), "rdlat_avg_ns": ("read avg (ns)", "%.0f"),
    "rdlat_p99_ns": ("read p99 (ns)", "%.0f"), "e2e_avg_ns": ("E2E read avg (ns)", "%.0f"),
    "e2e_p99_ns": ("E2E read p99 (ns)", "%.0f"), "time_us": ("run time (us)", "%.1f"),
    "turnarounds": ("turnarounds", "%.0f"), "energy_pj": ("energy (pJ)", "%.4g"),
    "energy_per_bit_pj": ("energy/bit (pJ)", "%.2f"), "avg_power_mw": ("avg power (mW)", "%.1f"),
    "write_drains": ("write drains", "%.0f"), "sref_entries": ("self-refresh entries", "%.0f"),
    "sref_pct": ("time in self-refresh (%)", "%.1f"),
}


class Points(dict):
    """(survey, workload, point) -> {seed: metrics}; get() gives the list"""

    def get(self, key, default=None):
        return list(self[key].values()) if key in self else default


def load():
    data = Points()
    tags = {}
    d = os.path.join(OUT, "cases")
    for name in sorted(os.listdir(d)):
        with open(os.path.join(d, name)) as f:
            r = json.load(f)
        m = dict(r["metrics"])
        # WARNING: with write_drain_when_idle = false a few writes stay in
        # the write buffer at the end of the trace; the run is otherwise valid
        if m.get("status") not in ("OK", "WARNING"):
            print("skipped (status %s): %s" % (m.get("status"), name))
            continue
        m["time_us"] = m["cycles"] * m["tck_ns"] / 1000.0
        last = last_trace_cycle(r)
        if last:
            m["served_pct"] = 100.0 * last / m["cycles"]
        c = r.get("summary", {}).get("memory", {}).get("counters", {})
        m["write_drains"] = sum(c.get(k, 0) for k in ("num_write_drains_full", "num_write_drains_threshold", "num_write_drains_idle"))
        m["sref_entries"] = c.get("num_srefe_cmds", 0)
        # time in self-refresh: vector statistic of dramsim3.json in the run
        # directory (runs/, not committed); absent when runs/ was not kept
        outdir = os.path.join(STUDY, r["command"].split(" -o ")[1].split()[0])
        try:
            with open(os.path.join(outdir, "dramsim3.json")) as f:
                ch = json.load(f)["0"]
            m["sref_pct"] = 100.0 * sum(ch.get("sref_cycles", {}).values()) / ch["num_cycles"]
        except (OSError, KeyError, ValueError):
            pass
        t = r["tags"]
        key = (t["survey"], t["workload"], t["point"])
        data.setdefault(key, {})[r["seed"]] = m
        tags[key] = t
    return data, tags


def paired(data, a, b, key):
    """mean ± 95 % CI of (b - a) over the seeds both points share (same trace)"""
    if a not in data or b not in data:
        return None
    seeds = sorted(set(data[a]) & set(data[b]))
    if not seeds:
        return None
    diffs = [data[b][s][key] - data[a][s][key] for s in seeds]
    base = sum(data[a][s][key] for s in seeds) / len(seeds)
    mean, ci = stats(diffs)
    return mean, ci, (100.0 * mean / base if base else float("nan"))


def paired_table(data, rows, cols, out):
    """rows: [(label, key a, key b)]; differences b - a on the same traces"""
    out.append("| comparison | " + " | ".join("Δ " + COLS[c][0] for c in cols) + " |")
    out.append("| --- | " + " | ".join("---" for _ in cols) + " |")
    for label, a, b in rows:
        cells = []
        for c in cols:
            p = paired(data, a, b, c)
            if p is None:
                cells.append("–")
                continue
            mean, ci, pct = p
            f = COLS[c][1]
            s = ("%+" + f[1:]) % mean + " ± " + (f % ci) + ("" if pct != pct else " (%+.1f %%)" % pct)
            cells.append(s if abs(mean) > ci else s + " n.s.")
        out.append("| %s | %s |" % (label, " | ".join(cells)))
    out.append("")


def table(data, survey, workload, points, cols, out):
    out.append("| point | " + " | ".join(COLS[c][0] for c in cols) + " |")
    out.append("| --- | " + " | ".join("---" for _ in cols) + " |")
    for p in points:
        ms = data.get((survey, workload, p))
        if not ms:
            continue
        cells = []
        for c in cols:
            vals = [m[c] for m in ms if c in m]
            if not vals:
                cells.append("–")
                continue
            mean, ci = stats(vals)
            cells.append((COLS[c][1] % mean) + (" ± " + COLS[c][1] % ci if len(vals) > 1 else ""))
        out.append("| %s | %s |" % (p, " | ".join(cells)))
    out.append("")


def mean_ci(data, survey, workload, point, key):
    ms = data.get((survey, workload, point), [])
    vals = [m[key] for m in ms if key in m]
    return stats(vals) if vals else (float("nan"), 0.0)


def line_fig(fname, title, xs, series, ylabel, xlabel, logy=False):
    """series: [(label, [(mean, ci) per x])]"""
    fig, ax = plots.plt.subplots(figsize=(6.4, 3.6))
    for i, (label, pts) in enumerate(series):
        ys = [p[0] for p in pts]
        es = [p[1] for p in pts]
        if logy:   # a log axis cannot show a bar below 0: clip the lower half
            es = [[min(e, 0.9 * y) for e, y in zip(es, ys)], es]
        ax.errorbar(range(len(xs)), ys, yerr=es, color=plots.SERIES[i], lw=2, marker="o", ms=5,
                    capsize=2, elinewidth=0.8, label=label)
    ax.set_xticks(range(len(xs)))
    ax.set_xticklabels([str(x) for x in xs])
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if logy:
        ax.set_yscale("log")
    else:
        ax.set_ylim(bottom=0)
    if len(series) > 1:
        ax.legend(loc="best")
    plots.save(fig, os.path.join(OUT, "figures", fname))


def main():
    data, tags = load()
    os.makedirs(os.path.join(OUT, "figures"), exist_ok=True)
    md = ["# m09_ext: tables generated by scripts/analyze_ext.py", "",
          "Mean ± 95 % CI over 3 seeds. Base: open-page, RoBaCo, FR-FCFS, buffers 32, "
          "command queues 8 per bank, drain threshold 8, drain when idle, rank-level refresh, no self-refresh.", ""]
    AI_COLS = ["bw_gbps", "row_hit_pct", "rdlat_avg_ns", "rdlat_p99_ns", "time_us", "energy_per_bit_pj"]
    CPU_COLS = ["bw_gbps", "served_pct", "row_hit_pct", "rdlat_avg_ns", "rdlat_p99_ns", "e2e_p99_ns", "turnarounds"]
    surveys = [
        ("A1_buffers", "A1. Read and write buffer entries (each)", ["8", "16", "32", "64"]),
        ("A2_cmdq", "A2. Command queue entries per bank", ["4", "8", "16", "32"]),
        ("A3_qstruct", "A3. Queue structure (per bank or per rank), entries per queue, scheduler",
         ["PER_BANK_8_FRFCFS", "PER_RANK_8_FRFCFS", "PER_RANK_64_FRFCFS", "PER_BANK_8_FCFS", "PER_RANK_8_FCFS", "PER_RANK_64_FCFS"]),
        ("A5_refresh", "A5. Refresh policy and temperature (hot: tREFI halved, above 85 \u00b0C)",
         ["RANK_LEVEL_STAGGERED_normal", "BANK_LEVEL_STAGGERED_normal", "RANK_LEVEL_STAGGERED_hot", "BANK_LEVEL_STAGGERED_hot"]),
    ]
    bases = {"A1_buffers": "32", "A2_cmdq": "8", "A3_qstruct": "PER_BANK_8_FRFCFS",
             "A5_refresh": "RANK_LEVEL_STAGGERED_normal"}
    AI_DIFF = ["bw_gbps", "rdlat_avg_ns"]
    CPU_DIFF = ["rdlat_p99_ns", "e2e_p99_ns", "served_pct"]
    for sid, title, points in surveys:
        md.append("## %s\n" % title)
        for w, cols in (("AI", AI_COLS), ("CPU", CPU_COLS)):
            md.append("### %s\n" % w)
            table(data, sid, w, points, cols, md)
            md.append("Paired difference against %s (same traces):\n" % bases[sid])
            paired_table(data, [(p, (sid, w, bases[sid]), (sid, w, p)) for p in points if p != bases[sid]],
                         AI_DIFF if w == "AI" else CPU_DIFF, md)
    md.append("## A4. Write drain threshold and drain when idle (CPU)\n")
    a4 = ["thr%d_idle_%s" % (t, i) for t in (4, 8, 16, 24) for i in ("true", "false")]
    table(data, "A4_drain", "CPU", a4, CPU_COLS + ["write_drains"], md)
    md.append("Paired difference against thr8_idle_true (same traces):\n")
    paired_table(data, [(p, ("A4_drain", "CPU", "thr8_idle_true"), ("A4_drain", "CPU", p)) for p in a4
                        if p != "thr8_idle_true"], ["rdlat_avg_ns", "rdlat_p99_ns", "e2e_p99_ns", "turnarounds"], md)
    md.append("## A6. Self-refresh (CPU; sref_threshold in cycles)\n")
    a6 = ["%s_load%s" % (p, l) for l in ("0.4", "0.1") for p in ("off", "on200", "on1000", "on5000")]
    table(data, "A6_selfrefresh", "CPU", a6, ["served_pct", "sref_entries", "sref_pct", "rdlat_avg_ns", "rdlat_p99_ns",
                                              "e2e_p99_ns", "energy_pj", "avg_power_mw"], md)
    md.append("Paired difference against self-refresh off at the same load (same traces):\n")
    paired_table(data, [(p, ("A6_selfrefresh", "CPU", "off_load" + p.split("_load")[1]), ("A6_selfrefresh", "CPU", p))
                        for p in a6 if not p.startswith("off")],
                 ["rdlat_avg_ns", "rdlat_p99_ns", "e2e_p99_ns", "energy_pj", "avg_power_mw"], md)
    md.append("## B1. CPU offered load (fraction of peak), FR-FCFS and FCFS\n")
    loads = ["0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "1.0", "1.2"]
    table(data, "B1_load", "CPU", ["%s_%s" % (l, s) for l in loads for s in ("FRFCFS", "FCFS")], CPU_COLS, md)
    md.append("Paired difference FCFS - FR-FCFS at each load (same traces):\n")
    paired_table(data, [("load %s" % l, ("B1_load", "CPU", l + "_FRFCFS"), ("B1_load", "CPU", l + "_FCFS")) for l in loads],
                 ["bw_gbps", "rdlat_p99_ns", "e2e_p99_ns", "served_pct"], md)
    md.append("## B2. CPU write ratio\n")
    table(data, "B2_rw", "CPU", ["w0.0", "w0.1", "w0.3", "w0.5"], CPU_COLS, md)
    md.append("## B3. CPU access mix, FR-FCFS and FCFS\n")
    mixes = ["default", "random", "streams", "hot"]
    table(data, "B3_mix", "CPU", ["%s_%s" % (m, s) for m in mixes for s in ("FRFCFS", "FCFS")], CPU_COLS, md)
    md.append("Paired difference FCFS - FR-FCFS for each mix (same traces):\n")
    paired_table(data, [(m, ("B3_mix", "CPU", m + "_FRFCFS"), ("B3_mix", "CPU", m + "_FCFS")) for m in mixes],
                 ["row_hit_pct", "rdlat_p99_ns", "e2e_p99_ns"], md)
    md.append("## B4. AI batch size\n")
    table(data, "B4_batch", "AI", ["1", "4", "8", "16"], AI_COLS, md)
    md.append("## B5. AI context length (tokens)\n")
    table(data, "B5_context", "AI", ["512", "2048", "8192"], AI_COLS, md)
    md.append("## B6. AI KV cache layout, FR-FCFS and FCFS\n")
    table(data, "B6_kvlayout", "AI", ["paged_FRFCFS", "paged_FCFS", "contiguous_FRFCFS", "contiguous_FCFS"], AI_COLS, md)
    md.append("Paired difference FCFS - FR-FCFS (same traces):\n")
    paired_table(data, [(k, ("B6_kvlayout", "AI", k + "_FRFCFS"), ("B6_kvlayout", "AI", k + "_FCFS"))
                        for k in ("paged", "contiguous")], ["bw_gbps", "rdlat_avg_ns"], md)
    with open(os.path.join(OUT, "tables.md"), "w") as f:
        f.write("\n".join(md) + "\n")

    # figures
    for sid, label, xs in (("A1_buffers", "Read/write buffer entries (each)", ["8", "16", "32", "64"]),
                           ("A2_cmdq", "Command queue entries per bank", ["4", "8", "16", "32"])):
        line_fig("%s_ai.png" % sid.lower(), "AI: %s" % label.lower(), xs,
                 [("bandwidth (GB/s)", [mean_ci(data, sid, "AI", x, "bw_gbps") for x in xs])], "GB/s", label)
        line_fig("%s_ai_latency.png" % sid.lower(), "AI: read latency", xs,
                 [("average", [mean_ci(data, sid, "AI", x, "rdlat_avg_ns") for x in xs]),
                  ("p99", [mean_ci(data, sid, "AI", x, "rdlat_p99_ns") for x in xs])], "ns", label)
        line_fig("%s_cpu.png" % sid.lower(), "CPU: read latency", xs,
                 [("controller p99", [mean_ci(data, sid, "CPU", x, "rdlat_p99_ns") for x in xs]),
                  ("end-to-end p99", [mean_ci(data, sid, "CPU", x, "e2e_p99_ns") for x in xs])], "ns", label)
    line_fig("b1_load_bw.png", "CPU: served bandwidth vs offered load", loads,
             [(s.replace("FRFCFS", "FR-FCFS"), [mean_ci(data, "B1_load", "CPU", "%s_%s" % (l, s), "bw_gbps") for l in loads])
              for s in ("FRFCFS", "FCFS")], "GB/s", "offered load (fraction of 8.53 GB/s)")
    line_fig("b1_load_p99.png", "CPU: end-to-end read p99 vs offered load", loads,
             [(s.replace("FRFCFS", "FR-FCFS"), [mean_ci(data, "B1_load", "CPU", "%s_%s" % (l, s), "e2e_p99_ns") for l in loads])
              for s in ("FRFCFS", "FCFS")], "ns (log scale)", "offered load (fraction of 8.53 GB/s)", logy=True)
    thr = ["4", "8", "16", "24"]
    line_fig("a4_drain.png", "CPU: read latency p99 vs write drain threshold", thr,
             [("drain when idle: on", [mean_ci(data, "A4_drain", "CPU", "thr%s_idle_true" % t, "rdlat_p99_ns") for t in thr]),
              ("drain when idle: off", [mean_ci(data, "A4_drain", "CPU", "thr%s_idle_false" % t, "rdlat_p99_ns") for t in thr])],
             "ns", "write_drain_threshold")
    # A5: refresh policy x temperature, AI bandwidth and CPU end-to-end p99
    fig, axes = plots.plt.subplots(1, 2, figsize=(10, 3.6))
    temps, pols = ["normal", "hot"], [("RANK_LEVEL_STAGGERED", "all-bank refresh (REFab)"),
                                        ("BANK_LEVEL_STAGGERED", "per-bank refresh (REFpb)")]
    for ax, (w, key, ylabel, refs) in zip(axes, (("AI", "bw_gbps", "AI bandwidth (GB/s)", [(8.533, "peak 8.53")]),
                                                 ("CPU", "e2e_p99_ns", "CPU end-to-end read p99 (ns)", []))):
        vals = {lab: {} for _, lab in pols}
        errs = {lab: {} for _, lab in pols}
        for pol, lab in pols:
            for t in temps:
                vals[lab][t], errs[lab][t] = mean_ci(data, "A5_refresh", w, "%s_%s" % (pol, t), key)
        handles = plots.grouped_bars(ax, temps, [lab for _, lab in pols], vals, errs, ylabel=ylabel, refs=refs)
        ax.set_xticklabels(["normal (tREFI 3.9 \u00b5s)", "above 85 \u00b0C (tREFI 1.95 \u00b5s)"])
        top = max(v + errs[l][t] for l in vals for t, v in vals[l].items())
        ax.set_ylim(0, max(top, max([r[0] for r in refs], default=0)) * 1.18)
    axes[0].legend(handles, [lab for _, lab in pols], loc="lower left")
    fig.suptitle("Refresh policy and temperature (open-page, RoBaCo, FR-FCFS); legend applies to both panels", fontsize=11)
    plots.save(fig, os.path.join(OUT, "figures", "a5_refresh.png"))
    bs = ["1", "4", "8", "16"]
    line_fig("b4_batch.png", "AI: bandwidth vs batch size", bs,
             [("bandwidth (GB/s)", [mean_ci(data, "B4_batch", "AI", b, "bw_gbps") for b in bs])], "GB/s", "batch")
    print("wrote results/m09_ext/tables.md and figures/")


if __name__ == "__main__":
    main()
