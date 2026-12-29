#!/usr/bin/env python3
"""Tables, paired comparisons and figures of a factorial milestone (M6, M8).

usage: third_party/venv-plot/bin/python scripts/analyze_main.py MILESTONE

Reads results/MILESTONE/cases/*.json (tags: workload, row_policy, mapping,
scheduler; one record per seed) and writes results/MILESTONE/tables.md and
results/MILESTONE/figures/*.png.

Paired comparisons: every configuration runs the same trace for a given seed,
so the effect of a factor is measured per seed (B - A on the same trace) and
reported as the mean difference with its 95 % confidence half-width
(Student t, n - 1 degrees of freedom). A difference whose interval contains
0 is reported as not significant ("n.s.").
"""
import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import plots  # noqa: E402
from run_cases import t95  # noqa: E402

STUDY = os.path.dirname(HERE)
MAPPINGS = ["RoBaCo", "RoCoBa", "BaRoCo", "RoBaCo-XOR"]
POLICIES = ["OPEN_PAGE", "CLOSE_PAGE"]
SCHEDS = ["FRFCFS", "FCFS"]
METRICS = {  # key: (label, unit, format, higher is better)
    "bw_gbps": ("DRAM bandwidth", "GB/s", "%.3f", True),
    "util_pct": ("utilization", "%", "%.1f", True),
    "row_hit_pct": ("row hit", "%", "%.1f", True),
    "rdlat_avg_ns": ("read latency avg", "ns", "%.0f", False),
    "rdlat_p50_ns": ("read latency p50", "ns", "%.0f", False),
    "rdlat_p95_ns": ("read latency p95", "ns", "%.0f", False),
    "rdlat_p99_ns": ("read latency p99", "ns", "%.0f", False),
    "e2e_avg_ns": ("end-to-end read avg", "ns", "%.0f", False),
    "e2e_p99_ns": ("end-to-end read p99", "ns", "%.0f", False),
    "turnarounds": ("bus turnarounds", "", "%.0f", False),
    "served_pct": ("served / offered", "%", "%.1f", True),
    "energy_per_bit_pj": ("energy per bit", "pJ/bit", "%.1f", False),
    "time_us": ("run time", "us", "%.1f", False),
}


_TRACE_INDEX = {}


def last_trace_cycle(rec):
    """last cycle of the trace a record used, found by its sha256 (0 if the
    trace is not on disk or every request is at cycle 0)"""
    if not _TRACE_INDEX:
        tdir = os.path.join(STUDY, "runs", "traces")
        for name in os.listdir(tdir) if os.path.isdir(tdir) else []:
            if name.endswith(".trace.json"):
                with open(os.path.join(tdir, name)) as f:
                    _TRACE_INDEX[json.load(f)["sha256"]] = os.path.join(tdir, name[:-5])
        _TRACE_INDEX["_"] = None
    path = _TRACE_INDEX.get(rec["trace_sha256"])
    if path is None and "file" in rec.get("trace", {}):
        path = os.path.join(STUDY, rec["trace"]["file"])
    if not path or not os.path.isfile(path):
        return 0
    if (path, "last") not in _TRACE_INDEX:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 256))
            _TRACE_INDEX[path, "last"] = int(f.read().split(b"\n")[-2].split()[2])
    return _TRACE_INDEX[path, "last"]


def load(milestone):
    d = os.path.join(STUDY, "results", milestone, "cases")
    data = collections.defaultdict(dict)   # (w, p, m, s) -> {seed: metrics}
    for name in sorted(os.listdir(d)):
        with open(os.path.join(d, name)) as f:
            r = json.load(f)
        t = r["tags"]
        m = dict(r["metrics"])
        if m.get("status") != "OK":
            print("skipped (status %s): %s" % (m.get("status"), name))
            continue
        if "cycles" in m and "tck_ns" in m:
            m["time_us"] = m["cycles"] * m["tck_ns"] / 1000.0
        # served / offered = last cycle of the trace (when the offered load
        # ends) / cycles to complete every request. About 100 % when the
        # memory keeps up with the trace; well below 100 % when it cannot and
        # its queues grow without bound (only for traces with a timing)
        last = last_trace_cycle(r)
        if last and m.get("cycles"):
            m["served_pct"] = 100.0 * last / m["cycles"]
        data[(t["workload"], t["row_policy"], t["mapping"], t["scheduler"])][r["seed"]] = m
    return data


def stats(vals):
    n = len(vals)
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    return mean, (t95(n - 1) * sd / math.sqrt(n) if n > 1 else 0.0)


def paired(data, a, b, key):
    """mean and CI of (b - a) over common seeds, and % of mean(a)"""
    seeds = sorted(set(data[a]) & set(data[b]))
    diffs = [data[b][s][key] - data[a][s][key] for s in seeds]
    base = sum(data[a][s][key] for s in seeds) / len(seeds)
    mean, ci = stats(diffs)
    return mean, ci, (100.0 * mean / base if base else float("nan")), len(seeds)


def fmt_diff(mean, ci, pct, f, n=2):
    """difference ± CI (relative change); n.s. when the CI contains 0;
    with a single run (one trace, no seeds) there is no CI"""
    if n < 2:
        rel = "" if pct != pct else " (%+.1f %%)" % pct
        return ("%+" + f[1:]) % mean + rel + ", 1 run"
    sig = abs(mean) > ci
    rel = "" if pct != pct else " (%+.1f %%)" % pct      # no % against a zero base
    s = ("%+" + f[1:]) % mean + " ± " + (f % ci) + rel
    return s if sig else s + " n.s."


def main():
    milestone = sys.argv[1]
    data = load(milestone)
    workloads = sorted({k[0] for k in data})
    out = []
    figdir = os.path.join(STUDY, "results", milestone, "figures")
    os.makedirs(figdir, exist_ok=True)
    for w in workloads:
        keys = ["bw_gbps", "row_hit_pct", "rdlat_avg_ns", "rdlat_p99_ns", "time_us"]
        if any("e2e_p99_ns" in v for k, d in data.items() if k[0] == w for v in d.values()):
            if not w.startswith("AI"):
                keys = ["bw_gbps", "served_pct", "row_hit_pct", "rdlat_avg_ns", "rdlat_p95_ns",
                        "rdlat_p99_ns", "e2e_avg_ns", "e2e_p99_ns", "turnarounds"]
        keys.append("energy_per_bit_pj")
        nseeds = max(len(d) for k, d in data.items() if k[0] == w)
        single = nseeds < 2
        out.append("## %s: %s\n" % (w, "one run per configuration (one trace, no CI)" if single
                                     else "mean ± 95 %% CI over %d seeds" % nseeds))
        out.append("| Row policy | Mapping | Scheduler | " + " | ".join(
            "%s (%s)" % (METRICS[k][0], METRICS[k][1]) if METRICS[k][1] else METRICS[k][0] for k in keys) + " |")
        out.append("| --- | --- | --- | " + " | ".join("---" for _ in keys) + " |")
        for p in POLICIES:
            for m in MAPPINGS:
                for s in SCHEDS:
                    d = data.get((w, p, m, s))
                    if not d:
                        continue
                    cells = []
                    for k in keys:
                        mean, ci = stats([v[k] for v in d.values()])
                        f = METRICS[k][2]
                        cells.append((f % mean) + (" ± " + f % ci if len(d) > 1 else ""))
                    out.append("| %s | %s | %s | %s |" % (p.replace("_PAGE", ""), m, s, " | ".join(cells)))
        out.append("")
        prim = "bw_gbps" if w.startswith("AI") else "rdlat_p99_ns"
        sec = "rdlat_avg_ns" if w.startswith("AI") else "e2e_p99_ns"
        for title, pairs in (
            ("FCFS - FR-FCFS", [((w, p, m, "FRFCFS"), (w, p, m, "FCFS"), "%s, %s" % (p.replace("_PAGE", ""), m))
                                for p in POLICIES for m in MAPPINGS]),
            ("CLOSE - OPEN", [((w, "OPEN_PAGE", m, s), (w, "CLOSE_PAGE", m, s), "%s, %s" % (m, s))
                              for m in MAPPINGS for s in SCHEDS]),
            ("mapping - RoBaCo", [((w, p, "RoBaCo", s), (w, p, m, s), "%s, %s, %s" % (m, p.replace("_PAGE", ""), s))
                                  for p in POLICIES for s in SCHEDS for m in MAPPINGS[1:]])):
            out.append("### %s, %s: %s\n" % (w, title, "difference on the same trace" if single
                                              else "paired difference (mean ± 95 % CI)"))
            out.append("| Comparison | %s | %s | %s |" % (METRICS[prim][0], METRICS[sec][0], "row hit"))
            out.append("| --- | --- | --- | --- |")
            for a, b, label in pairs:
                if a in data and b in data:
                    cells = []
                    for k in (prim, sec, "row_hit_pct"):
                        mean, ci, pct, n = paired(data, a, b, k)
                        cells.append(fmt_diff(mean, ci, pct, METRICS[k][2], n))
                    out.append("| %s | %s |" % (label, " | ".join(cells)))
            out.append("")
        # figures: primary metric, latency and row hit, panels per policy
        for key, ylabel, fname, refs in (
                ("bw_gbps", "DRAM bandwidth (GB/s)", "bandwidth", [(8.533, "peak 8.53"), (8.0, "refresh limit 8.0")] if w.startswith("AI") else []),
                ("rdlat_p99_ns", "Read latency p99 (ns)", "read_p99", []),
                ("rdlat_avg_ns", "Read latency average (ns)", "read_avg", []),
                ("row_hit_pct", "Row-buffer hit rate (%)", "row_hit", []),
                ("e2e_p99_ns", "End-to-end read latency p99 (ns)", "e2e_p99", [])):
            if w.startswith("AI") and key == "e2e_p99_ns":
                continue
            fig, axes = plots.plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
            ymax = 0
            for ax, p in zip(axes, POLICIES):
                vals = {s: {} for s in SCHEDS}
                errs = {s: {} for s in SCHEDS}
                for m in MAPPINGS:
                    for s in SCHEDS:
                        d = data.get((w, p, m, s))
                        mean, ci = stats([v[key] for v in d.values()]) if d else (0, 0)
                        vals[s][m], errs[s][m] = mean, ci
                        ymax = max(ymax, mean + ci)
                handles = plots.grouped_bars(ax, MAPPINGS, SCHEDS, vals, errs,
                                             ylabel=ylabel if p == POLICIES[0] else "", refs=refs)
                ax.set_title("%s, %s" % (w, p.replace("_", "-").lower()))
            for ax in axes:
                ax.set_ylim(0, max(ymax, max([r[0] for r in refs], default=0)) * 1.12)
            axes[0].legend(handles, ["FR-FCFS", "FCFS"], loc="upper left", ncol=2)
            plots.save(fig, os.path.join(figdir, "%s_%s.png" % (w.lower(), fname)))
    with open(os.path.join(STUDY, "results", milestone, "tables.md"), "w") as f:
        f.write("# %s: tables generated by scripts/analyze_main.py\n\n" % milestone)
        f.write("\n".join(out) + "\n")
    print("wrote results/%s/tables.md and figures/" % milestone)


if __name__ == "__main__":
    main()
