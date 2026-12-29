#!/usr/bin/env python3
"""Run dramsim3main on a batch of configs and collect one summary CSV.

Each config runs in its own directory <output-dir>/<config name>/ (stdout in
log.txt), and one row per run goes to <output-dir>/summary.csv, read from the
<output_prefix>_summary.json that dramsim3main writes there
(dramsim3_summary.json by default). Summaries left in that directory by an
earlier batch are deleted before the run, so a row never shows old numbers.
The same config file given twice runs once; two different configs with the
same file name are refused, since they would share a directory.

Examples:
    # every DDR4 config with the random generator, 100000 cycles
    python3 scripts/batch_run.py build/dramsim3main -i configs/ -k DDR4 \\
        -s random -c 100000 -o batch_ddr4

    # two configs on a trace until it is done, write buffer set to 64
    python3 scripts/batch_run.py build/dramsim3main \\
        -i configs/LPDDR4_8Gb_x16_2400.ini configs/DDR4_8Gb_x8_3200.ini \\
        -t tests/example.trace -c 0 --set system.write_buffer_size=64 -o batch_wb64

The script exits with 0 when every run ended with exit code 0 (OK) or 2
(warning), and with 1 otherwise: a run ended with exit code 1 (error) or any
other code (a crash gives a negative code, the signal), or the script itself
could not run the simulator or read its summary (status "SCRIPT ERROR: ...",
exit_code "n/a"). Every row is written to the summary in all cases.
"""

import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

OK, ERROR, WARNING = 0, 1, 2   # exit codes of dramsim3main
SCRIPT_ERROR = "n/a"           # exit_code of a row the script failed on

COLUMNS = [
    "config", "protocol", "exit_code", "status", "cycles",
    "dram_bandwidth_gbps", "bus_utilization_pct",
    "dram_read_latency_avg", "dram_read_latency_p99", "write_latency_avg",
    "row_hit_pct", "bus_turnarounds", "write_buffer_hits", "write_merges",
    "energy_pj", "energy_per_bit_pj", "warnings_errors",
]


def find_configs(inputs, keyword):
    configs = []
    for item in inputs:
        if os.path.isdir(item):
            names = sorted(f for f in os.listdir(item) if f.endswith(".ini"))
            configs += [os.path.join(item, f) for f in names]
        elif os.path.isfile(item) and item.endswith(".ini"):
            configs.append(item)
        else:
            sys.exit("not a config file or directory: %s" % item)
    if keyword:
        configs = [c for c in configs if keyword in os.path.basename(c)]
    if not configs:
        sys.exit("no config selected")
    # the file name selects the run directory: each file runs once, and two
    # files with the same name would share a directory
    unique, seen, by_name = [], set(), {}
    for c in configs:
        real = os.path.realpath(c)
        if real in seen:
            continue
        seen.add(real)
        name = os.path.basename(c)
        if name in by_name:
            sys.exit("two configs are named %s: %s and %s; they would run "
                     "in the same output directory, rename one"
                     % (name, by_name[name], c))
        by_name[name] = c
        unique.append(c)
    return unique


def parse_sets(items):
    """--set section.key=value  ->  {section: {key: (key as given, value)}}

    Section and key are lower-cased: INIReader, which reads the config in
    dramsim3main, ignores their case."""
    sets = {}
    for item in items or []:
        try:
            name, value = item.split("=", 1)
            sec, key = name.split(".", 1)
        except ValueError:
            sys.exit("--set expects section.key=value, got %r" % item)
        sec, key = sec.strip(), key.strip()
        if not sec or not key:
            sys.exit("--set expects section.key=value, got %r" % item)
        sets.setdefault(sec.lower(), {})[key.lower()] = (key, value.strip())
    return sets


def write_config(src, dst, sets):
    """Copy a config, adding or replacing the keys of --set (comments kept).

    Sections and keys match without regard to case, as in INIReader; a
    replaced line keeps the key as the file spells it."""
    with open(src) as f:
        lines = f.read().splitlines()
    out, sec, done = [], None, set()

    def flush(section):
        for key, (given, value) in sets.get(section, {}).items():
            if (section, key) not in done:
                out.append("%s = %s" % (given, value))
                done.add((section, key))

    for line in lines:
        s = line.strip()
        if s.startswith("["):
            flush(sec)
            sec = s[1:].split("]", 1)[0].strip().lower()
            out.append(line)
            continue
        if sec in sets and not s.startswith((";", "#")):
            m = re.match(r"([^=:]+?)\s*[=:]", s)  # INIReader: key = or :
            if m and m.group(1).lower() in sets[sec]:
                key = m.group(1)
                out.append("%s = %s" % (key, sets[sec][key.lower()][1]))
                done.add((sec, key.lower()))
                continue
        out.append(line)
    flush(sec)
    for section, keys in sets.items():  # sections missing from the file
        if any((section, k) not in done for k in keys):
            out.append("[%s]" % section)
            flush(section)
    with open(dst, "w") as f:
        f.write("\n".join(out) + "\n")


def run_one(args, sets, config):
    """Run one config and return its row; never raises, so that one failure
    cannot stop the batch or lose the rows of the other runs."""
    row = {"config": os.path.basename(config)[:-4]}
    try:
        simulate(args, sets, config, row)
    except Exception as e:  # reported in the row and in the exit code
        row["exit_code"] = SCRIPT_ERROR
        row["status"] = "SCRIPT ERROR: %s: %s" % (type(e).__name__, e)
    return row


def simulate(args, sets, config, row):
    """Run dramsim3main on one config and fill row from its summary."""
    name = row["config"]
    outdir = os.path.join(args.output_dir, name)
    os.makedirs(outdir, exist_ok=True)
    # a summary of an earlier batch must never be read as this run's
    # glob.escape: a directory name with [ or * must match itself
    pattern = os.path.join(glob.escape(outdir), "*_summary.json")
    for old in glob.glob(pattern):
        os.remove(old)
    if sets:
        run_config = os.path.join(outdir, name + ".ini")
        write_config(config, run_config, sets)
    else:
        run_config = config
    cmd = [args.executable, run_config, "-c", str(args.cycles), "-o", outdir]
    cmd += ["-t", args.trace] if args.trace else ["-s", args.stream]
    with open(os.path.join(outdir, "log.txt"), "w") as log:
        rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)
    row["exit_code"] = rc
    if rc not in (OK, ERROR, WARNING):  # no summary of this run to trust
        row["status"] = ("CRASHED (signal %d, see log.txt)" % -rc if rc < 0
                         else "FAILED (exit %d, see log.txt)" % rc)
        return
    # <output_prefix>_summary.json; the prefix can be changed in [other]
    found = glob.glob(pattern)
    if len(found) != 1:
        row["status"] = ("NO SUMMARY (see log.txt)" if not found else
                         "SEVERAL SUMMARIES: %s" % ", ".join(sorted(found)))
        return
    with open(found[0]) as f:
        s = json.load(f)
    m = s["memory"]
    c, perf, lat, en = m["counters"], m["performance"], m["latency_cycles"], m["energy"]
    col_cmds = c["num_read_cmds"] + c["num_write_cmds"]
    hits = c["num_read_row_hits"] + c["num_write_row_hits"]
    row.update({
        "protocol": m["config"]["protocol"],
        "status": s["status"],
        "cycles": s["run"]["cycles_simulated"],
        "dram_bandwidth_gbps": round(perf["dram_average_bandwidth_gbps"], 3),
        "bus_utilization_pct": round(perf["bus_utilization_pct"], 2),
        "dram_read_latency_avg": round(lat["dram_read_latency"]["avg"], 1),
        "dram_read_latency_p99": lat["dram_read_latency"]["p99"],
        "write_latency_avg": round(lat["write_latency"]["avg"], 1),
        "row_hit_pct": round(100.0 * hits / col_cmds, 2) if col_cmds else 0,
        "bus_turnarounds": c["num_rd_to_wr_turnarounds"] + c["num_wr_to_rd_turnarounds"],
        "write_buffer_hits": c["num_write_buf_hits"],
        "write_merges": c["num_write_merges"],
        "energy_pj": round(en["total_pj"]),
        "energy_per_bit_pj": round(en["energy_per_bit_pj"], 3),
        "warnings_errors": "; ".join(s["errors"] + s["warnings"]),
    })


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("executable", help="dramsim3main binary")
    ap.add_argument("-i", "--input", nargs="+", required=True,
                    help="config files and/or directories of .ini files")
    ap.add_argument("-k", "--keyword", default="",
                    help="keep only configs whose file name contains this")
    ap.add_argument("-o", "--output-dir", default="batch_out",
                    help="output directory (default: batch_out)")
    ap.add_argument("-c", "--cycles", type=int, default=100000,
                    help="cycles per run; 0 runs a trace until it is done")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("-s", "--stream", default="random",
                     choices=["random", "stream"], help="generator (default random)")
    src.add_argument("-t", "--trace", help="trace file (instead of a generator)")
    ap.add_argument("--set", action="append", metavar="SECTION.KEY=VALUE",
                    help="override a config key in every run; repeatable")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count(),
                    help="parallel runs (default: number of CPUs)")
    ap.add_argument("--summary", default="summary.csv",
                    help="summary file name inside the output directory")
    args = ap.parse_args()

    exe = args.executable
    if not (os.path.isfile(exe) and os.access(exe, os.X_OK)):
        sys.exit("not an executable: %s" % exe)
    # a bare name such as dramsim3main is a file here, not a PATH lookup
    args.executable = os.path.abspath(exe)
    if args.trace and not os.path.isfile(args.trace):
        sys.exit("trace not found: %s" % args.trace)
    if args.cycles == 0 and not args.trace:
        sys.exit("-c 0 needs a trace (-t)")
    configs = find_configs(args.input, args.keyword)
    sets = parse_sets(args.set)
    os.makedirs(args.output_dir, exist_ok=True)
    print("%d config(s) -> %s" % (len(configs), args.output_dir))

    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        rows = list(pool.map(lambda c: run_one(args, sets, c), configs))

    summary = os.path.join(args.output_dir, args.summary)
    with open(summary, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print("%-28s exit %s  %s" % (r["config"], r["exit_code"], r.get("status", "")))
    print("summary:", summary)
    return 1 if any(r["exit_code"] not in (OK, WARNING) for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
