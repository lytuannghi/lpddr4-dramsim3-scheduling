#!/usr/bin/env python3
"""Regression tests for the DRAMsim3 command-line simulator.

Usage:
    python3 tests/regression/run_regression.py [--binary PATH] [-k FILTER]

The binary defaults to build/dramsim3main (CMake) or dramsim3main.out
(Makefile). Every test runs in a temporary directory; nothing is written to
the repository. The script exits with 0 when every test passes.

Groups:
  trace-*      trace reader: end of file, comments, format errors, warnings
  ctrl-*       controller: forwarding, merging, write drain, deadlock, sizes,
               FCFS scheduler, bank XOR mapping and its row shift, row idle
               timeout
  run-*        run modes, exit codes, watchdog
  stats-*      consistency of the reported statistics
  golden-*     with write_drain_when_idle = false the original statistics
               must be reproduced exactly (golden/*.json were produced by the
               unmodified DRAMsim3)
"""

import argparse
import configparser
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
TRACES = os.path.join(HERE, "traces")
GOLDEN = os.path.join(HERE, "golden")
LPDDR4 = os.path.join(REPO, "configs", "LPDDR4_8Gb_x16_2400.ini")
DDR4 = os.path.join(REPO, "configs", "DDR4_8Gb_x8_3200.ini")

OK, ERROR, WARNING = 0, 1, 2


class Result:
    def __init__(self, rc, stdout, stderr, outdir):
        self.rc = rc
        self.stdout = stdout
        self.stderr = stderr
        self.outdir = outdir

    def stats(self, channel="0"):
        with open(os.path.join(self.outdir, "dramsim3.json")) as f:
            return json.load(f)[channel]

    def all_stats(self):
        with open(os.path.join(self.outdir, "dramsim3.json")) as f:
            return json.load(f)

    def summary(self):
        with open(os.path.join(self.outdir, "dramsim3_summary.json")) as f:
            return json.load(f)


class Runner:
    def __init__(self, binary, workdir):
        self.binary = binary
        self.workdir = workdir
        self.count = 0

    def config(self, base, **overrides):
        """Copy a config and set [system] keys (replacing existing ones)."""
        with open(base) as f:
            text = f.read()
        for key, value in overrides.items():
            value = str(value).lower() if isinstance(value, bool) else value
            pattern = re.compile(r"^\s*%s\s*=.*$" % re.escape(key), re.M)
            line = "%s = %s" % (key, value)
            if pattern.search(text):
                text = pattern.sub(line, text)
            else:
                text = text.replace("[system]", "[system]\n" + line, 1)
        self.count += 1
        path = os.path.join(self.workdir, "cfg%d.ini" % self.count)
        with open(path, "w") as f:
            f.write(text)
        return path

    def trace(self, lines):
        self.count += 1
        path = os.path.join(self.workdir, "t%d.trace" % self.count)
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        return path

    def run(self, config, args, outdir=None, stdin_text=None):
        """Run in a new output directory, or in outdir when given; stdin_text
        is sent to the standard input (for -t /dev/stdin)."""
        if outdir is None:
            self.count += 1
            outdir = os.path.join(self.workdir, "out%d" % self.count)
            os.makedirs(outdir)
        cmd = [self.binary, config, "-o", outdir] + args
        p = subprocess.run(cmd, input=stdin_text, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True,
                           timeout=600)
        return Result(p.returncode, p.stdout, p.stderr, outdir)

    def run_trace(self, trace, config=LPDDR4, cycles="0", extra=()):
        if not os.path.isabs(trace):
            trace = os.path.join(TRACES, trace)
        return self.run(config, ["-c", cycles, "-t", trace] + list(extra))


class Failure(Exception):
    pass


def check(cond, message):
    if not cond:
        raise Failure(message)


def expect_rc(res, rc):
    check(res.rc == rc, "exit code %d, expected %d\nstderr: %s" %
          (res.rc, rc, res.stderr.strip()[-400:]))


def expect_error(res, pattern):
    expect_rc(res, ERROR)
    check(re.search(pattern, res.stderr),
          "stderr does not match %r:\n%s" % (pattern, res.stderr.strip()))


def log2(n):
    return n.bit_length() - 1  # LogBase2() of src/common.cc


class AddressMap:
    """Address fields of a JEDEC config (not HMC), computed from the config
    file like Config::CalculateSize() and Config::SetAddressMapping(), so a
    test can aim at one bank without hard-coding the bit positions of a
    shipped config. Without bank_xor."""

    def __init__(self, path):
        ini = configparser.ConfigParser(inline_comment_prefixes=(";", "#"),
                                        strict=False)
        ini.read(path)

        def get(sec, key, default):
            return int(ini.get(sec, key, fallback=str(default)))

        protocol = ini.get("dram_structure", "protocol", fallback="DDR3")
        if protocol == "HMC":
            raise Failure("AddressMap does not support HMC")
        self.bankgroups = get("dram_structure", "bankgroups", 2)
        self.banks_per_group = get("dram_structure", "banks_per_group", 2)
        if not ini.getboolean("dram_structure", "bankgroup_enable",
                              fallback=True):
            self.banks_per_group *= self.bankgroups
            self.bankgroups = 1
        self.banks = self.bankgroups * self.banks_per_group
        self.rows = get("dram_structure", "rows", 1 << 16)
        columns = get("dram_structure", "columns", 1 << 10)
        device_width = get("dram_structure", "device_width", 8)
        bl = get("dram_structure", "BL", 8)
        if bl == 0:
            raise Failure("AddressMap does not support BL = 0")
        if protocol.startswith("GDDR"):
            columns *= bl
        elif protocol.startswith("HBM"):
            columns *= 2
        channel_size = get("system", "channel_size", 1024)
        channels = get("system", "channels", 1)
        bus_width = get("system", "bus_width", 64)
        mapping = ini.get("system", "address_mapping", fallback="chrobabgraco")

        page_size = columns * device_width // 8
        megs_per_rank = (page_size * (self.rows // 1024) // 1024 * self.banks *
                         (bus_width // device_width))
        ranks = 1 if megs_per_rank > channel_size else \
            channel_size // megs_per_rank
        self.shift = log2(bus_width // 8 * bl)
        self.width = {"ch": log2(channels), "ra": log2(ranks),
                      "bg": log2(self.bankgroups),
                      "ba": log2(self.banks_per_group),
                      "ro": log2(self.rows), "co": log2(columns) - log2(bl)}
        self.pos = {}
        pos = 0
        for i in range(len(mapping) - 2, -1, -2):  # last field = lowest bits
            field = mapping[i:i + 2]
            self.pos[field] = pos
            pos += self.width[field]

    def addr(self, **fields):
        """Byte address of the given fields (ch, ra, bg, ba, ro, co); the
        fields not given are 0."""
        a = 0
        for field, value in fields.items():
            check(0 <= value < (1 << self.width[field]),
                  "%s = %d does not fit in %d bits" % (field, value,
                                                       self.width[field]))
            a |= value << self.pos[field]
        return a << self.shift


# --------------------------------------------------------------- trace reader

def t_trace_newline(r):
    res = r.run_trace("ok_newline.trace")
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_reads_done"] == 2, "reads_done %d != 2 (no extra read at EOF)"
          % s["num_reads_done"])
    check(s["num_writes_done"] == 1, "writes_done %d != 1" % s["num_writes_done"])


def t_trace_no_newline(r):
    res = r.run_trace("ok_no_newline.trace")
    expect_rc(res, OK)
    s = res.stats()
    check((s["num_reads_done"], s["num_writes_done"]) == (2, 1),
          "last line without a newline was lost: %d reads, %d writes"
          % (s["num_reads_done"], s["num_writes_done"]))


def t_trace_comments_crlf(r):
    res = r.run_trace("ok_comments_crlf.trace")
    expect_rc(res, OK)
    s = res.stats()
    check((s["num_reads_done"], s["num_writes_done"]) == (2, 1),
          "lower-case ops, CRLF and comments: %d reads, %d writes"
          % (s["num_reads_done"], s["num_writes_done"]))
    inp = res.summary()["input"]
    check(inp["valid"] == 3, "valid %d != 3" % inp["valid"])
    # lines 1, 2, 5, 7 and 8 are comments or blank
    check(inp["skipped"] == 5, "skipped %d != 5" % inp["skipped"])


def t_trace_bad_cycle(r):
    expect_error(r.run_trace("bad_cycle.trace"),
                 r"bad_cycle\.trace:2: error: bad decimal cycle")


def t_trace_bad_line(r):
    expect_error(r.run_trace("bad_line.trace"), r"bad_line\.trace:2: error")


def t_trace_bad_address(r):
    expect_error(r.run_trace("bad_address.trace"),
                 r"bad_address\.trace:2: error: bad hexadecimal address")


def t_trace_missing_field(r):
    # the old reader took the next line's address as the cycle
    expect_error(r.run_trace("missing_field.trace"),
                 r"missing_field\.trace:2: error: expected")


def t_trace_extra_field(r):
    expect_error(r.run_trace("extra_field.trace"),
                 r"extra_field\.trace:2: error: expected")


def t_trace_unknown_op(r):
    # the old reader silently turned every unknown op into a READ
    expect_error(r.run_trace("unknown_op.trace"),
                 r"unknown_op\.trace:2: error: unknown operation 'RD'")


def t_trace_legacy_op(r):
    expect_error(r.run_trace("legacy_op.trace"),
                 r"legacy_op\.trace:2: error: unknown operation 'P_MEM_WR'")


def t_trace_negative_cycle(r):
    expect_error(r.run_trace("negative_cycle.trace"),
                 r"negative_cycle\.trace:2: error: bad decimal cycle")


def t_trace_out_of_range(r):
    expect_error(r.run_trace("out_of_range.trace"),
                 r"out_of_range\.trace:2: error: address 0x40000000000 is "
                 r"outside")


def t_trace_missing_file(r):
    res = r.run_trace(os.path.join(r.workdir, "does_not_exist.trace"))
    expect_error(res, r"cannot open trace file")


def bad_last_line_run(r, extra=()):
    """2000 reads up to cycle 19990, then a bad cycle on line 2001. With
    epoch_period = 1000 a simulation that starts writes dramsim3epoch.json
    long before it reads the bad line."""
    lines = ["0x%X READ %d" % (i * 128, i * 10) for i in range(2000)]
    lines.append("0x1000 READ oops")
    cfg = r.config(LPDDR4, epoch_period=1000)
    res = r.run_trace(r.trace(lines), config=cfg, extra=extra)
    expect_error(res, r":2001: error: bad decimal cycle")
    return res


def t_trace_error_found_before_run(r):
    # with the check pass, a bad last line stops the run before simulating
    res = bad_last_line_run(r)
    files = sorted(os.listdir(res.outdir))
    check("DRAMsim3 run summary" not in res.stdout and not files,
          "the simulation ran although the trace was invalid; output: %s"
          % files)


def t_trace_skip_check(r):
    # without the check pass the simulation starts and stops at the bad line
    res = bad_last_line_run(r, extra=["--skip-trace-check"])
    check(os.path.isfile(os.path.join(res.outdir, "dramsim3epoch.json")),
          "no dramsim3epoch.json: the simulation did not start before the "
          "bad line, was --skip-trace-check ignored?")


def t_trace_cycle_backwards(r):
    res = r.run_trace("cycle_backwards.trace")
    expect_rc(res, WARNING)
    check("line(s) have a cycle earlier" in res.stderr, res.stderr)
    w = res.summary()["input"]["cycle_decrease"]
    check(w == {"count": 1, "first_line": 2}, "cycle_decrease %s" % w)
    check(res.stats()["num_reads_done"] == 3, "all requests must still run")


def t_trace_unaligned(r):
    res = r.run_trace("unaligned.trace")  # LPDDR4 request = 128 bytes
    expect_rc(res, WARNING)
    w = res.summary()["input"]["unaligned"]
    check(w == {"count": 1, "first_line": 2}, "unaligned %s" % w)


def t_trace_bom(r):
    # a UTF-8 byte order mark from a Windows editor made line 1 invalid
    path = os.path.join(r.workdir, "bom.trace")
    with open(path, "wb") as f:
        f.write(b"\xef\xbb\xbf0x0 READ 1\n0x80 WRITE 2\n")
    res = r.run_trace(path)
    expect_rc(res, OK)
    s = res.stats()
    check((s["num_reads_done"], s["num_writes_done"]) == (1, 1),
          "BOM trace: %d reads, %d writes" % (s["num_reads_done"],
                                              s["num_writes_done"]))


def t_trace_empty(r):
    # a trace without any request used to report OK
    res = r.run_trace(r.trace(["# only a comment", ""]))
    expect_rc(res, WARNING)
    check("trace contains no requests" in res.stdout, res.stdout[-600:])


def t_trace_pipe(r):
    # a pipe can be read once: the check pass used to consume it, and the run
    # saw no request
    with open(os.path.join(TRACES, "ok_newline.trace")) as f:
        text = f.read()
    res = r.run(LPDDR4, ["-c", "0", "-t", "/dev/stdin"], stdin_text=text)
    expect_rc(res, OK)
    check("not a regular file" in res.stderr, "no NOTE about the pipe: %s"
          % res.stderr.strip())
    s = res.stats()
    check((s["num_reads_done"], s["num_writes_done"]) == (2, 1),
          "pipe trace: %d reads, %d writes" % (s["num_reads_done"],
                                               s["num_writes_done"]))


# ----------------------------------------------------------------- controller

def t_ctrl_forward(r):
    res = r.run_trace("forward.trace")
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_write_buf_hits"] == 1, "num_write_buf_hits %d != 1"
          % s["num_write_buf_hits"])
    check(s["num_reads_done"] == 2, "reads_done %d" % s["num_reads_done"])
    check(s["num_read_cmds"] == 1, "only one read may go to DRAM")
    dram = sum(s["dram_read_latency"].values())
    allr = sum(s["read_latency"].values())
    check((dram, allr) == (1, 2),
          "dram_read_latency has %d samples, read_latency %d" % (dram, allr))


def t_ctrl_merge(r):
    res = r.run_trace("merge.trace")
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_write_merges"] == 1, "num_write_merges %d" % s["num_write_merges"])
    check(s["num_write_cmds"] == 1, "num_write_cmds %d" % s["num_write_cmds"])
    check(s["num_writes_done"] == 2, "both writes are acknowledged")


def t_ctrl_tail_writes_idle_drain(r):
    res = r.run_trace("tail_writes.trace")
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_write_cmds"] == 5, "num_write_cmds %d != 5" % s["num_write_cmds"])
    check(s["pending_writes"] == 0, "pending_writes %s" % s["pending_writes"])
    check(s["num_write_drains_idle"] >= 1, "no idle drain was counted")


def t_ctrl_tail_writes_original_policy(r):
    cfg = r.config(LPDDR4, write_drain_when_idle=False)
    res = r.run_trace("tail_writes.trace", config=cfg)
    expect_rc(res, WARNING)
    s = res.stats()
    check(s["num_write_cmds"] == 0, "the original policy keeps <= 8 writes")
    check(s["pending_writes"] == 5, "pending_writes %s" % s["pending_writes"])
    check("never written to DRAM" in res.stdout, "missing warning in summary")


def deadlock_trace(seed, n=4000):
    """Writes to addresses that were read a few requests earlier, at a load
    that keeps the write buffer full: hung the original controller."""
    rnd = random.Random(seed)
    lines, recent, cyc = [], [], 0
    for _ in range(n):
        cyc += rnd.randint(1, 4)
        if recent and rnd.random() < 0.15:
            addr, op = rnd.choice(recent[-8:]), "WRITE"
        else:
            addr = rnd.randrange(16 << 20) & ~0x7F
            op = "WRITE" if rnd.random() < 0.6 else "READ"
            if op == "READ":
                recent.append(addr)
        lines.append("0x%X %s %d" % (addr, op, cyc))
    return lines


def t_ctrl_deadlock_fixed(r):
    for seed in range(6):
        for idle in (True, False):
            cfg = r.config(LPDDR4, write_drain_when_idle=idle)
            res = r.run_trace(r.trace(deadlock_trace(seed)), config=cfg)
            check(res.rc in (OK, WARNING),
                  "seed %d idle %s: exit %d\n%s" % (seed, idle, res.rc,
                                                    res.stderr[-600:]))
            s = res.stats()
            reads = sum(1 for l in deadlock_trace(seed) if " READ " in l)
            check(s["num_reads_done"] == reads and s["pending_reads"] == 0,
                  "seed %d: %d of %d reads done" % (seed, s["num_reads_done"],
                                                     reads))


def t_ctrl_buffer_sizes(r):
    cfg = r.config(LPDDR4, read_buffer_size=6, write_buffer_size=4)
    lines = []
    for i in range(3000):
        op = "WRITE" if i % 2 else "READ"
        lines.append("0x%X %s %d" % ((i * 7919 * 128) % (1 << 32), op, i))
    res = r.run_trace(r.trace(lines), config=cfg)
    expect_rc(res, OK)
    s = res.stats()
    check(s["read_buffer_occupancy_max"] == 6,
          "read buffer max %s != 6" % s["read_buffer_occupancy_max"])
    check(s["write_buffer_occupancy_max"] == 4,
          "write buffer max %s != 4" % s["write_buffer_occupancy_max"])
    check(s["num_read_rejects"] > 0 and s["num_write_rejects"] > 0,
          "a saturating trace must be refused sometimes")
    cfg_info = res.summary()["memory"]["config"]
    check(cfg_info["read_buffer_size"] == 6 and
          cfg_info["write_buffer_size"] == 4, "sizes not reported")


def t_ctrl_write_buf_size_warning(r):
    cfg = r.config(LPDDR4, write_buf_size=8)
    res = r.run_trace("ok_newline.trace", config=cfg)
    expect_rc(res, OK)
    check("'write_buf_size' is no longer used" in res.stderr + res.stdout,
          "no warning for the removed write_buf_size")


def t_ctrl_unified(r):
    cfg = r.config(LPDDR4, unified_queue=True)
    res = r.run_trace(r.trace(deadlock_trace(1)), config=cfg)
    check(res.rc in (OK, WARNING), "exit %d" % res.rc)
    check(res.stats()["pending_reads"] == 0, "reads left in unified mode")


def t_ctrl_fcfs_no_bypass(r):
    # 64 reads to one bank, alternating between rows A and B (distinct
    # columns), all arriving within 64 cycles. FCFS serves them in order, so
    # every access after the first closes the other row; FR-FCFS lets the row
    # hits queued behind a conflict go first.
    m = AddressMap(LPDDR4)
    n = 64
    check((1 << m.width["co"]) >= n // 2, "too few columns for the test")
    rows = (1, 2)
    lines = ["0x%X READ %d" % (m.addr(ro=rows[i % 2], co=i // 2), i)
             for i in range(n)]
    trace = r.trace(lines)
    counts = {}
    for sched in ("FCFS", "FRFCFS"):
        res = r.run_trace(trace, config=r.config(LPDDR4, scheduler=sched))
        expect_rc(res, OK)
        sm = res.summary()
        check(sm["memory"]["config"]["scheduler"] == sched,
              "scheduler reported as %s" % sm["memory"]["config"]["scheduler"])
        c = sm["memory"]["counters"]
        check(c["num_reads_done"] == n and
              sm["memory"]["health"]["pending_reads"] == 0,
              "%s: %d of %d reads done" % (sched, c["num_reads_done"], n))
        counts[sched] = c
    fc, fr = counts["FCFS"], counts["FRFCFS"]
    check(fc["num_read_row_hits"] == 0,
          "FCFS: %d row hits, a younger row hit passed an older conflict"
          % fc["num_read_row_hits"])
    # every read opens its row (a refresh between ACT and READ adds one)
    check(fc["num_act_cmds"] >= n, "FCFS: %d ACTs for %d reads that alternate "
          "rows" % (fc["num_act_cmds"], n))
    # a refresh closes the bank itself: the next ACT is then a miss
    refreshes = fc["num_ref_cmds"] + fc["num_refb_cmds"]
    check(fc["num_row_conflicts"] >= n - 1 - refreshes,
          "FCFS: %d row conflicts, expected %d (%d refreshes)"
          % (fc["num_row_conflicts"], n - 1, refreshes))
    check(fr["num_read_row_hits"] > n // 4,
          "FR-FCFS: only %d row hits of %d reads" % (fr["num_read_row_hits"], n))


def t_ctrl_fcfs_completes(r):
    # head-of-line blocking must not hang the controller: random reads and
    # writes, with write-after-read conflicts, per bank and per rank queues
    lines = deadlock_trace(2)
    reads = sum(1 for l in lines if " READ " in l)
    trace = r.trace(lines)
    for qs in ("PER_BANK", "PER_RANK"):
        cfg = r.config(LPDDR4, scheduler="FCFS", queue_structure=qs)
        res = r.run_trace(trace, config=cfg)
        check(res.rc in (OK, WARNING), "%s: exit %d\n%s"
              % (qs, res.rc, res.stderr[-600:]))
        s = res.stats()
        check(s["num_reads_done"] == reads and s["pending_reads"] == 0 and
              s["pending_writes"] == 0,
              "%s: %d of %d reads done, %s writes pending"
              % (qs, s["num_reads_done"], reads, s["pending_writes"]))


def t_ctrl_bank_xor(r):
    # Consecutive rows of one bank under the configured mapping: every access
    # is a row conflict in that bank. With bank_xor the low row bits select
    # the bank, so the same addresses spread over the banks and overlap.
    m = AddressMap(LPDDR4)
    n = 256
    lines = ["0x%X READ %d" % (m.addr(ro=i), i) for i in range(n)]
    trace = r.trace(lines)
    runs = {}
    for xor in (False, True):
        res = r.run_trace(trace, config=r.config(LPDDR4, bank_xor=xor))
        expect_rc(res, OK)
        sm = res.summary()
        check(sm["memory"]["config"]["bank_xor"] == xor,
              "bank_xor reported as %s" % sm["memory"]["config"]["bank_xor"])
        c = sm["memory"]["counters"]
        check(c["num_reads_done"] == n, "bank_xor %s: %d of %d reads done"
              % (xor, c["num_reads_done"], n))
        runs[xor] = sm
    plain, xor = runs[False], runs[True]
    pc, xc = plain["memory"]["counters"], xor["memory"]["counters"]
    check(pc["num_row_conflicts"] >= n - 1 - pc["num_ref_cmds"] -
          pc["num_refb_cmds"],
          "without XOR the trace must hit one bank: %d row conflicts"
          % pc["num_row_conflicts"])
    # each bank opens its first row without a conflict
    check(xc["num_row_conflicts"] <= n - min(m.banks, n),
          "with XOR %d row conflicts, at most %d expected"
          % (xc["num_row_conflicts"], n - min(m.banks, n)))
    check(xor["run"]["cycles_simulated"] < plain["run"]["cycles_simulated"],
          "with XOR the run took %d cycles, without %d"
          % (xor["run"]["cycles_simulated"], plain["run"]["cycles_simulated"]))
    bw = "dram_average_bandwidth_gbps"
    check(xor["memory"]["performance"][bw] >
          plain["memory"]["performance"][bw],
          "with XOR %.2f GB/s, without %.2f GB/s"
          % (xor["memory"]["performance"][bw],
             plain["memory"]["performance"][bw]))


def t_ctrl_bank_xor_row_shift(r):
    # Rows that are multiples of 8 in one bank: the low 3 row bits are 0, so
    # bank_xor with shift 0 leaves them all in that bank (a row conflict per
    # access); with shift 3 the XOR uses row bits 3..5 and spreads them over
    # the 8 banks.
    m = AddressMap(LPDDR4)
    check(m.banks == 8, "the test expects 8 banks, the config has %d" % m.banks)
    n = 256
    lines = ["0x%X READ %d" % (m.addr(ro=8 * i), i) for i in range(n)]
    trace = r.trace(lines)
    runs = {}
    for shift in (0, 3):
        res = r.run_trace(trace, config=r.config(LPDDR4, bank_xor=True,
                                                 bank_xor_row_shift=shift))
        expect_rc(res, OK)
        sm = res.summary()
        check(sm["memory"]["config"]["bank_xor_row_shift"] == shift,
              "shift reported as %s" % sm["memory"]["config"]["bank_xor_row_shift"])
        check(sm["memory"]["counters"]["num_reads_done"] == n,
              "shift %d: %d of %d reads done"
              % (shift, sm["memory"]["counters"]["num_reads_done"], n))
        runs[shift] = sm
    s0, s3 = runs[0]["memory"]["counters"], runs[3]["memory"]["counters"]
    check(s0["num_row_conflicts"] >= n - 1 - s0["num_ref_cmds"] - s0["num_refb_cmds"],
          "shift 0 must keep one bank: %d row conflicts" % s0["num_row_conflicts"])
    check(s3["num_row_conflicts"] <= n - m.banks,
          "shift 3: %d row conflicts, at most %d expected"
          % (s3["num_row_conflicts"], n - m.banks))
    check(runs[3]["run"]["cycles_simulated"] < runs[0]["run"]["cycles_simulated"],
          "shift 3 took %d cycles, shift 0 %d" % (runs[3]["run"]["cycles_simulated"],
                                                  runs[0]["run"]["cycles_simulated"]))
    # the XOR needs log2(banks) row bits above the shift
    bad = r.config(LPDDR4, bank_xor=True, bank_xor_row_shift=m.width["ro"] - 2)
    expect_error(r.run_trace(trace, config=bad), r"bank_xor_row_shift")
    expect_error(r.run_trace(trace, config=r.config(LPDDR4, bank_xor_row_shift=-1)),
                 r"bank_xor_row_shift must be >= 0")


def t_ctrl_row_idle_timeout(r):
    # Reads to one bank, 400 cycles apart. Open page keeps the row open: a
    # different row is a row conflict, the same row a row hit. With a 100-cycle
    # idle timeout the controller closes the row in between, so every access
    # is a row miss. With reads 40 cycles apart the timeout never fires.
    m = AddressMap(LPDDR4)
    n = 32
    other = r.trace(["0x%X READ %d" % (m.addr(ro=1 + i % 2, co=i), 400 * i)
                     for i in range(n)])
    same = r.trace(["0x%X READ %d" % (m.addr(ro=1, co=i), 400 * i)
                    for i in range(n)])
    close = r.trace(["0x%X READ %d" % (m.addr(ro=1, co=i), 40 * i)
                     for i in range(n)])

    def counters(trace, timeout):
        res = r.run_trace(trace, config=r.config(LPDDR4, row_idle_timeout=timeout))
        expect_rc(res, OK)
        sm = res.summary()
        check(sm["memory"]["config"]["row_idle_timeout"] == timeout,
              "timeout reported as %s" % sm["memory"]["config"]["row_idle_timeout"])
        c = sm["memory"]["counters"]
        check(c["num_reads_done"] == n, "%d of %d reads done"
              % (c["num_reads_done"], n))
        return c

    refreshes = lambda c: c["num_ref_cmds"] + c["num_refb_cmds"]
    c = counters(other, 0)
    check(c["num_timeout_pres"] == 0, "timeout PREs without a timeout")
    check(c["num_row_conflicts"] >= n - 1 - refreshes(c),
          "open page: %d row conflicts" % c["num_row_conflicts"])
    c = counters(other, 100)
    check(c["num_row_conflicts"] == 0,
          "timeout 100: %d row conflicts, expected 0" % c["num_row_conflicts"])
    check(c["num_timeout_pres"] >= n - 1 - refreshes(c),
          "timeout 100: %d timeout PREs" % c["num_timeout_pres"])
    c = counters(same, 0)
    check(c["num_read_row_hits"] >= n - 1 - refreshes(c),
          "open page: %d row hits" % c["num_read_row_hits"])
    c = counters(same, 100)
    check(c["num_read_row_hits"] == 0 and c["num_row_misses"] >= n,
          "timeout 100: %d row hits, %d misses"
          % (c["num_read_row_hits"], c["num_row_misses"]))
    c = counters(close, 100)
    check(c["num_timeout_pres"] <= refreshes(c) + 1 and
          c["num_read_row_hits"] >= n - 1 - refreshes(c),
          "reads 40 cycles apart: %d timeout PREs, %d row hits"
          % (c["num_timeout_pres"], c["num_read_row_hits"]))
    expect_error(r.run_trace(other, config=r.config(
        LPDDR4, row_idle_timeout=100, row_buf_policy="CLOSE_PAGE")),
        r"row_idle_timeout needs row_buf_policy = OPEN_PAGE")
    expect_error(r.run_trace(other, config=r.config(LPDDR4, row_idle_timeout=-5)),
                 r"row_idle_timeout must be >= 0")


def t_trace_e2e_split(r):
    # [other] e2e_split_addr splits the end-to-end read latency by address
    split = 0x100000
    # 128-byte steps: the request size of the LPDDR4 test config
    lines = (["0x%X READ %d" % (128 * i, 10 * i) for i in range(10)] +
             ["0x%X READ %d" % (split + 128 * i, 100 + 10 * i) for i in range(6)])
    trace = r.trace(lines)
    with open(LPDDR4) as f:
        text = f.read().replace("[other]", "[other]\ne2e_split_addr = 0x%X" % split, 1)
    cfg = os.path.join(r.workdir, "split.ini")
    with open(cfg, "w") as f:
        f.write(text)
    res = r.run_trace(trace, config=cfg)
    expect_rc(res, OK)
    inp = res.summary()["input"]
    check(inp.get("e2e_split_addr") == split, "split address not reported")
    lo = inp["e2e_read_latency_cycles_below_split"]["count"]
    hi = inp["e2e_read_latency_cycles_above_split"]["count"]
    check((lo, hi) == (10, 6), "below/above split: %d/%d reads, expected 10/6"
          % (lo, hi))
    check(inp["e2e_read_latency_cycles"]["count"] == 16, "16 reads in total")
    check(inp["last_read_return_cycle_above_split"] >
          inp["last_read_return_cycle_below_split"], "last returns out of order")
    res = r.run_trace(trace)
    expect_rc(res, OK)
    check("e2e_split_addr" not in res.summary()["input"],
          "split fields without e2e_split_addr")


# ------------------------------------------------------------------ run modes

def t_run_cycle_limit_too_small(r):
    res = r.run_trace("tail_writes.trace", cycles="200")
    expect_rc(res, WARNING)
    check("trace not fully read" in res.stdout, res.stdout[-600:])


def t_run_until_done_needs_trace(r):
    res = r.run(LPDDR4, ["-c", "0", "-s", "random"])
    expect_error(res, r"-c 0 .* needs a trace")


def t_run_bad_options(r):
    # -c with a sign, a stray character or above 64 bits, and an unknown -s
    # value, used to run (forever, or with the random generator)
    trace = os.path.join(TRACES, "ok_newline.trace")
    for cycles, pattern in (("-5", "digits only"), ("12x", "digits only"),
                            ("99999999999999999999", "too large")):
        res = r.run(LPDDR4, ["-c", cycles, "-t", trace])
        expect_error(res, r"-c '%s' .*%s" % (re.escape(cycles), pattern))
    expect_error(r.run(LPDDR4, ["-c", "100", "-s", "foo"]),
                 r"unknown -s value 'foo'")


def t_run_bad_scheduler(r):
    # scheduler is case-sensitive, like row_buf_policy
    trace = os.path.join(TRACES, "ok_newline.trace")
    for value in ("FIFO", "frfcfs"):
        res = r.run(r.config(LPDDR4, scheduler=value), ["-c", "0", "-t", trace])
        expect_error(res, r"Unknown scheduler '%s'" % value)


def t_run_bank_xor_hmc(r):
    # HMC is not a JEDEC mapping: bank_xor is refused there
    hmc = os.path.join(REPO, "configs", "HMC_2GB_4Lx16.ini")
    trace = os.path.join(TRACES, "ok_newline.trace")
    res = r.run(r.config(hmc, bank_xor=True), ["-c", "0", "-t", trace])
    expect_error(res, r"bank_xor is not supported with HMC")


def t_run_epoch_file_kept(r):
    # a run shorter than epoch_period must not touch the dramsim3epoch.json
    # an earlier run left in the same output directory
    cfg = r.config(LPDDR4, epoch_period=1000)
    first = r.run(cfg, ["-c", "5000", "-s", "random"])
    expect_rc(first, OK)
    path = os.path.join(first.outdir, "dramsim3epoch.json")
    with open(path, "rb") as f:
        before = f.read()
    second = r.run(cfg, ["-c", "500", "-s", "random"], outdir=first.outdir)
    expect_rc(second, OK)
    with open(path, "rb") as f:
        check(f.read() == before, "the short run changed dramsim3epoch.json")
    # one entry per channel and epoch: 5000 cycles are 5 epochs
    channels = second.summary()["memory"]["config"]["channels"]
    with open(path) as f:
        entries = len(json.load(f))
    check(entries == 5 * channels, "%d entries in the epoch file, expected "
          "5 epochs x %d channel(s)" % (entries, channels))


def t_run_generator(r):
    res = r.run(DDR4, ["-c", "20000", "-s", "random"])
    expect_rc(res, OK)
    sm = res.summary()
    check(sm["input"]["type"] == "random", "input type")
    check("pending at the end" in res.stdout and "n/a" in res.stdout,
          "open-loop pending must be n/a")


def t_run_watchdog(r):
    # A refresh blocks READ/WRITE for tRFC (392 cycles) > 50: with a steady
    # stream of reads the watchdog must stop the run with exit code 1.
    cfg = r.config(LPDDR4, watchdog_cycles=50)
    lines = ["0x%X READ %d" % (i * 128 * 131, i * 4) for i in range(20000)]
    res = r.run_trace(r.trace(lines), config=cfg)
    expect_rc(res, ERROR)
    check("watchdog" in res.stderr, res.stderr[-400:])
    check(res.summary()["memory"]["health"]["watchdog_tripped"],
          "watchdog_tripped not reported")


def t_run_watchdog_disabled(r):
    cfg = r.config(LPDDR4, watchdog_cycles=0)
    lines = ["0x%X READ %d" % (i * 128 * 131, i * 4) for i in range(5000)]
    res = r.run_trace(r.trace(lines), config=cfg)
    expect_rc(res, OK)


def t_run_example_trace(r):
    res = r.run_trace(os.path.join(REPO, "tests", "example.trace"), config=DDR4)
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_reads_done"] == 5365 and s["num_writes_done"] == 33009,
          "example.trace: %d reads, %d writes" % (s["num_reads_done"],
                                                    s["num_writes_done"]))


def t_run_hmc_until_done(r):
    # HMC has its own controller (hmc.cc): -c 0 must run the trace to its end
    # and complete every request. The first 2000 lines of example.trace take
    # about 1 s (the whole trace takes about 50 s on HMC).
    with open(os.path.join(REPO, "tests", "example.trace")) as f:
        lines = [line.strip() for _, line in zip(range(2000), f)]
    reads = sum(1 for l in lines if l.split()[1] == "READ")
    writes = len(lines) - reads
    hmc = os.path.join(REPO, "configs", "HMC_2GB_4Lx16.ini")
    res = r.run_trace(r.trace(lines), config=hmc)
    check(res.rc in (OK, WARNING), "exit %d\n%s" % (res.rc, res.stderr[-600:]))
    sm = res.summary()
    mem = sm["memory"]
    c, health = mem["counters"], mem["health"]
    check(mem["config"]["protocol"] == "HMC",
          "protocol %s" % mem["config"]["protocol"])
    check(sm["input"]["finished"] and sm["input"]["valid"] == len(lines),
          "trace not fully read: %s" % sm["input"])
    check((c["num_reads_done"], c["num_writes_done"]) == (reads, writes),
          "%d reads, %d writes done; the trace has %d and %d"
          % (c["num_reads_done"], c["num_writes_done"], reads, writes))
    check(health["pending_reads"] == 0 and health["pending_writes"] == 0,
          "requests left: %s" % health)


# ---------------------------------------------------------------- statistics

def t_stats_consistency(r):
    lines = deadlock_trace(3, n=8000)
    res = r.run_trace(r.trace(lines), config=DDR4)
    check(res.rc in (OK, WARNING), "exit %d" % res.rc)
    sm = res.summary()
    mem = sm["memory"]
    c = mem["counters"]
    perf = mem["performance"]
    check(perf["dram_average_bandwidth_gbps"] <=
          mem["config"]["peak_bandwidth_gbps"] + 1e-9, "bandwidth above peak")
    rw = c["num_read_cmds"] + c["num_write_cmds"]
    acts = c["num_row_misses"] + c["num_row_conflicts"]
    check(acts == c["num_act_cmds"], "misses + conflicts != ACT commands")
    hits = c["num_read_row_hits"] + c["num_write_row_hits"]
    check(hits + acts >= rw, "hits + ACTs (%d) < column commands (%d)"
          % (hits + acts, rw))
    for name, l in mem["latency_cycles"].items():
        check(l["p50"] <= l["p95"] <= l["p99"] <= l["max"],
              "%s percentiles not ordered: %s" % (name, l))
    lat = mem["latency_cycles"]
    check(lat["read_latency"]["count"] ==
          lat["dram_read_latency"]["count"] + c["num_write_buf_hits"],
          "read_latency samples != dram reads + buffer hits")
    s = res.stats()
    tck = mem["config"]["tCK_ns"]
    check(abs(s["total_energy_pj"] - s["total_energy"] * tck) < 1e-6 *
          s["total_energy_pj"], "total_energy_pj != total_energy * tCK")
    turn = c["num_rd_to_wr_turnarounds"] - c["num_wr_to_rd_turnarounds"]
    check(abs(turn) <= 1, "R->W and W->R turnarounds must alternate")
    # a drain is counted once, when it sends its first write
    drains = (c["num_write_drains_full"] + c["num_write_drains_threshold"] +
              c["num_write_drains_idle"])
    check(0 < drains <= c["num_write_cmds"],
          "%d write drains for %d WRITE commands" % (drains, c["num_write_cmds"]))
    # -c 0 stops only once the last data transfer has ended
    check(perf["last_data_cycle"] <= sm["run"]["cycles_simulated"],
          "the run stopped at cycle %d, before the last data transfer ended "
          "at %d" % (sm["run"]["cycles_simulated"], perf["last_data_cycle"]))
    check(sm["status"] in ("OK", "WARNING") and sm["exit_code"] == res.rc,
          "status/exit code mismatch")


def t_ctrl_self_refresh_reentry(r):
    # three bursts of reads separated by long idle gaps: with self-refresh on,
    # the rank must enter self-refresh after each idle gap, not just once
    # (rank_q_empty used to stay false after the first command)
    lines = []
    for start in (0, 50000, 100000):
        lines += ["0x%X READ %d" % (i * 4096, start + i) for i in range(20)]
    cfg = r.config(LPDDR4, enable_self_refresh=True, sref_threshold=1000)
    res = r.run_trace(r.trace(lines), config=cfg)
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_reads_done"] == 60, "reads done %d" % s["num_reads_done"])
    check(s["num_srefe_cmds"] >= 2 and s["num_srefx_cmds"] >= 2,
          "self-refresh entries %d, exits %d: expected one per idle gap"
          % (s["num_srefe_cmds"], s["num_srefx_cmds"]))


def t_ctrl_self_refresh_wakeup(r):
    # reads after idle gaps of every length from 150 to 450 cycles: some of
    # them arrive a few cycles after the rank entered self-refresh, before
    # SREF_EXIT may be issued (tCKESR). The controller then asks for
    # SREF_EXIT itself, which a bank in self-refresh used to reject with
    # "Unknown type!" (exit 1). Close-page: the banks are idle after every
    # read, so the rank can go to sleep in a gap (with open-page only after a
    # refresh has closed the open rows); after a wake-up the next read also
    # waits tXS = 200 cycles, so short gaps stay awake: 131 of the 301 gaps
    # end in self-refresh with LPDDR4-2400. Every read must complete, and the
    # rank must leave self-refresh as often as it entered it (it ends awake
    # or asleep).
    lines, cyc = [], 0
    for gap in range(150, 451):
        cyc += gap
        lines.append("0x%X READ %d" % ((gap % 64) * 4096, cyc))
    cfg = r.config(LPDDR4, enable_self_refresh=True, sref_threshold=100,
                   row_buf_policy="CLOSE_PAGE")
    res = r.run_trace(r.trace(lines), config=cfg)
    expect_rc(res, OK)
    s = res.stats()
    check(s["num_reads_done"] == len(lines), "reads done %d of %d" % (s["num_reads_done"], len(lines)))
    check(s["num_srefe_cmds"] >= 100, "self-refresh entries %d: expected one in most long gaps" % s["num_srefe_cmds"])
    check(0 <= s["num_srefe_cmds"] - s["num_srefx_cmds"] <= 1,
          "self-refresh entries %d, exits %d" % (s["num_srefe_cmds"], s["num_srefx_cmds"]))


def t_ctrl_bank_refresh(r):
    # per-bank refresh (JESD209-4 table 23): REFpb to REFpb and to ACTIVATE of
    # the same bank tRFCpb, to ACTIVATE of another bank tRRD; the other banks
    # stay accessible. Sequential reads must therefore keep about the
    # bandwidth of all-bank refresh, and one REFpb must be issued every
    # tREFIpb. The old model kept REFpb commands tREFI apart and blocked the
    # other banks for tRFCab, so the refreshes piled up and the bandwidth fell
    # to about a fifth.
    lines = ["0x%X READ 0" % (i * 128) for i in range(200000)]     # 128 B requests
    bw, refs = {}, {}
    for pol in ("RANK_LEVEL_STAGGERED", "BANK_LEVEL_STAGGERED"):
        res = r.run_trace(r.trace(lines), config=r.config(LPDDR4, refresh_policy=pol))
        expect_rc(res, OK)
        s = res.stats()
        bw[pol] = s["dram_average_bandwidth"]
        refs[pol] = (s["num_ref_cmds"], s["num_refb_cmds"], s["num_cycles"])
    check(bw["BANK_LEVEL_STAGGERED"] >= 0.95 * bw["RANK_LEVEL_STAGGERED"],
          "bank refresh %.3f GB/s vs rank refresh %.3f GB/s" % (bw["BANK_LEVEL_STAGGERED"], bw["RANK_LEVEL_STAGGERED"]))
    nref, nrefb, cycles = refs["BANK_LEVEL_STAGGERED"]
    expected = cycles // 585            # tREFIb of LPDDR4_8Gb_x16_2400
    check(nref == 0 and abs(nrefb - expected) <= 2,
          "REF %d, REFb %d, expected about %d REFb in %d cycles" % (nref, nrefb, expected, cycles))


def t_stats_e2e_latency(r):
    # end-to-end read latency = trace cycle -> data returned; it equals the
    # controller latency (+ at most one cycle of clocking) when nothing waits
    # before the memory accepts the request, and exceeds it under back-pressure
    spaced = ["0x%X READ %d" % (i * 4096, i * 300) for i in range(100)]
    res = r.run_trace(r.trace(spaced))
    expect_rc(res, OK)
    sm = res.summary()
    acc, e2e = sm["input"]["accept_delay_cycles"], sm["input"]["e2e_read_latency_cycles"]
    lat = sm["memory"]["latency_cycles"]["read_latency"]
    check(acc["count"] == 100 and acc["max"] == 0,
          "spaced trace waited before acceptance: %s" % acc)
    check(e2e["count"] == 100, "e2e samples %d != 100" % e2e["count"])
    check(0 <= e2e["avg"] - lat["avg"] <= 1.0,
          "e2e avg %.2f vs controller avg %.2f" % (e2e["avg"], lat["avg"]))
    burst = ["0x%X READ 0" % (i * 4096) for i in range(2000)]
    res = r.run_trace(r.trace(burst))
    expect_rc(res, OK)
    sm = res.summary()
    acc, e2e = sm["input"]["accept_delay_cycles"], sm["input"]["e2e_read_latency_cycles"]
    lat = sm["memory"]["latency_cycles"]["read_latency"]
    check(acc["p99"] > 0 and e2e["avg"] > lat["avg"] and e2e["count"] == 2000,
          "saturated trace: accept %s, e2e avg %.1f, controller avg %.1f"
          % (acc, e2e["avg"], lat["avg"]))


def t_stats_average_bandwidth_kept(r):
    # the old stat is unchanged (requests, whole run); the new one is DRAM
    res = r.run(DDR4, ["-c", "20000", "-s", "random"])
    s = res.stats()
    cfg = res.summary()["memory"]["config"]
    old = (s["num_reads_done"] + s["num_writes_done"]) * \
        cfg["request_size_bytes"] / (s["num_cycles"] * cfg["tCK_ns"])
    check(abs(s["average_bandwidth"] - old) < 1e-9 * old,
          "average_bandwidth formula changed")
    check(s["dram_average_bandwidth"] <= s["peak_bandwidth"] + 1e-9,
          "dram_average_bandwidth above peak")


def t_stats_channel_totals(r):
    # the summary adds up the channels of dramsim3.json (HBM2: 8 channels)
    hbm2 = os.path.join(REPO, "configs", "HBM2_8Gb_x128.ini")
    res = r.run(hbm2, ["-c", "20000", "-s", "random"])
    expect_rc(res, OK)
    chans = res.all_stats()
    c = res.summary()["memory"]["counters"]
    used = sum(1 for s in chans.values() if s["num_reads_done"] > 0)
    check(used > 1, "%d of %d channels did any read" % (used, len(chans)))
    for k in ("num_read_cmds", "num_write_cmds", "num_reads_done",
              "num_writes_done"):
        total = sum(s[k] for s in chans.values())
        check(c[k] == total, "%s: summary %d, sum of the channels %d"
              % (k, c[k], total))


def golden_test(name):
    def t(r):
        cfg_name, mode = name.rsplit("_", 1)
        cfg = r.config(os.path.join(REPO, "configs", cfg_name + ".ini"),
                       write_drain_when_idle=False)
        res = r.run(cfg, ["-c", "30000", "-s", mode])
        expect_rc(res, OK)
        with open(os.path.join(GOLDEN, name + ".json")) as f:
            gold = json.load(f)
        new = res.all_stats()
        diffs = []
        for ch, stats in gold.items():
            for k, v in stats.items():
                if new[ch].get(k) != v:
                    diffs.append("%s.%s: %s -> %s" % (ch, k, v, new[ch].get(k)))
        check(not diffs, "%d differences, e.g. %s" % (len(diffs), diffs[:3]))
    return t


def all_tests():
    tests = [(n[2:].replace("_", "-", 1), f) for n, f in sorted(globals().items())
             if n.startswith("t_") and callable(f)]
    for g in sorted(os.listdir(GOLDEN)):
        if g.endswith(".json"):
            tests.append(("golden-" + g[:-5], golden_test(g[:-5])))
    return tests


def find_binary():
    for p in ("build/dramsim3main", "dramsim3main", "dramsim3main.out"):
        p = os.path.join(REPO, p)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--binary", default=find_binary(),
                    help="dramsim3main executable")
    ap.add_argument("-k", default="", help="run tests whose name contains this")
    ap.add_argument("--keep", action="store_true",
                    help="keep the temporary directory")
    args = ap.parse_args()
    if not args.binary:
        sys.exit("no dramsim3main found; build it or pass --binary")
    binary = os.path.abspath(args.binary)
    selected = [(n, f) for n, f in all_tests() if args.k in n]
    if not selected:
        sys.exit("no test matches %r" % args.k)
    workdir = tempfile.mkdtemp(prefix="dramsim3_regression_")
    runner = Runner(binary, workdir)
    failed = []
    print("binary: %s\n" % binary)
    for name, fn in selected:
        try:
            fn(runner)
            print("PASS  %s" % name)
        except Failure as e:
            failed.append(name)
            print("FAIL  %s\n      %s" % (name, str(e).replace("\n", "\n      ")))
        except Exception as e:  # unexpected: report and continue
            failed.append(name)
            print("FAIL  %s\n      %s: %s" % (name, type(e).__name__, e))
    print("\n%d passed, %d failed" % (len(selected) - len(failed), len(failed)))
    if args.keep:
        print("work directory: %s" % workdir)
    else:
        shutil.rmtree(workdir, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
