#!/usr/bin/env python3
"""Check the shared machine before a heavy task and print safe limits.

The machine is shared (dozens of users, often load > number of cores), so
every heavy task of this study runs inside a cgroup scope with a memory cap
and a CPU quota, and with a low priority:

    eval "$(python3 resources.py --task dramsim3 --shell)"
    $LIMIT_PREFIX ./build/dramsim3main ...

usage: resources.py [--task NAME] [--shell] [--json]

Tasks and their per-job needs (measured or conservative estimates):
    dramsim3   one dramsim3main run            0.5 GB, 1 core
    gem5build  one g++ job of the gem5 build   2.0 GB, 1 core
    gem5run    one gem5 simulation             2.5 GB, 1 core
    dynamorio  one traced program + filter     2.0 GB, 1 core

The study never takes more than BUDGET_CORES cores and BUDGET_RAM_GB of RAM in
total, and never more than half of the RAM that is free at the moment. RAM is
the hard limit: exceeding it would push other users' jobs out. "Free cores" is
nproc minus the 1-minute load average; when the machine is overloaded (fewer
than 2 free cores) the study still runs up to MIN_JOBS jobs, but at nice 19,
so that it only gets CPU time other users do not need.

Off-hours (18:00 to 07:00, agreed with the machine owner) the study may use
the machine freely: up to nproc - 2 cores at nice 5, and up to 80 % of the RAM
that is free (the cap stays, since other users' long jobs keep running at
night). --wait-offhours blocks until the off-hours window starts, for heavy
jobs started from a background script.
"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta

BUDGET_CORES = 8          # upper bound for the whole study at any time
BUDGET_RAM_GB = 10.0      # upper bound for the whole study at any time
MIN_JOBS = 2              # floor when overloaded (run at nice 19)
OFFHOURS = (18, 7)        # free use from 18:00 to 07:00 local time
NIGHT_RAM_SHARE = 0.8     # off-hours: share of the free RAM the study may use
TASKS = {                 # GB of RAM, cores per job
    "dramsim3": (0.5, 1),
    "gem5build": (2.0, 1),
    "gem5run": (2.5, 1),
    "dynamorio": (2.0, 1),
}


def available_ram_gb():
    with open("/proc/meminfo") as f:
        info = {line.split(":")[0]: int(line.split()[1]) for line in f}
    return info["MemAvailable"] / 1024.0 / 1024.0


def is_offhours(now=None):
    hour = (now or datetime.now()).hour
    return hour >= OFFHOURS[0] or hour < OFFHOURS[1]


def seconds_to_offhours(now=None):
    now = now or datetime.now()
    if is_offhours(now):
        return 0
    start = now.replace(hour=OFFHOURS[0], minute=0, second=0, microsecond=0)
    return int((start - now).total_seconds())


def limits(task):
    ram_job, cores_job = TASKS[task]
    ncpu = os.cpu_count() or 1
    load1 = os.getloadavg()[0]
    free_cores = max(0.0, ncpu - load1)
    ram_free = available_ram_gb()
    night = is_offhours()
    overloaded = free_cores < 2 and not night
    if night:
        cores = max(MIN_JOBS, ncpu - 2)
        ram = ram_free * NIGHT_RAM_SHARE
    else:
        cores = min(BUDGET_CORES, max(MIN_JOBS, int(free_cores / 2)))
        ram = min(BUDGET_RAM_GB, ram_free / 2)
    jobs = max(1, min(cores // cores_job, int(ram // ram_job)))
    return {
        "task": task,
        "nproc": ncpu,
        "load1": round(load1, 1),
        "free_cores": round(free_cores, 1),
        "ram_available_gb": round(ram_free, 1),
        "jobs": jobs,
        "mem_max_gb": round(min(ram, jobs * ram_job * 1.5), 1),
        "cpu_quota_pct": 100 * max(1, min(cores, jobs * cores_job)),
        "offhours": night,
        "nice": 5 if night else (19 if overloaded else 10),
        "warning": ("machine overloaded: %d job(s) at nice 19" % jobs
                    if overloaded else ""),
    }


def prefix(lim):
    """Command prefix: cgroup memory cap + CPU quota + low priority."""
    if shutil.which("systemd-run"):
        return ("systemd-run --user --scope -q -p MemoryMax=%dM "
                "-p MemorySwapMax=0 -p CPUQuota=%d%% nice -n %d"
                % (int(lim["mem_max_gb"] * 1024), lim["cpu_quota_pct"],
                   lim["nice"]))
    return "nice -n %d" % lim["nice"]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", default="dramsim3", choices=sorted(TASKS))
    ap.add_argument("--shell", action="store_true",
                    help="print JOBS=... and LIMIT_PREFIX=... for eval")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--wait-offhours", action="store_true",
                    help="sleep until 18:00 if it is daytime, then print")
    args = ap.parse_args()
    if args.wait_offhours:
        wait = seconds_to_offhours()
        if wait > 0:
            print("waiting %d s for the off-hours window" % wait,
                  file=sys.stderr)
            time.sleep(wait)
        while not is_offhours():        # the sleep can end a little early
            time.sleep(1)
    lim = limits(args.task)
    if args.json:
        print(json.dumps(dict(lim, prefix=prefix(lim)), indent=2))
    elif args.shell:
        print("JOBS=%d" % lim["jobs"])
        print("LIMIT_PREFIX='%s'" % prefix(lim))
    else:
        for k, v in lim.items():
            print("%-18s %s" % (k, v))
        print("%-18s %s" % ("prefix", prefix(lim)))
    if lim["warning"]:
        print("WARNING: " + lim["warning"], file=sys.stderr)


if __name__ == "__main__":
    main()
