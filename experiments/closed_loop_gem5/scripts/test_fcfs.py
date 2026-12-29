#!/usr/bin/env python3
"""Verify FR-FCFS vs FCFS scheduler semantics and corner cases."""

import json
import os
import subprocess
import sys
import tempfile

BINARY = "./build/dramsim3main"
BASE_CFG = "experiments/closed_loop_gem5/configs/LPDDR4_2133_x32_FRFCFS.ini"
FCFS_CFG = "experiments/closed_loop_gem5/configs/LPDDR4_2133_x32_FCFS.ini"
MICRO_TRACE = "experiments/closed_loop_gem5/configs/trace_fcfs_check.trace"


def run_sim(cfg, trace, outdir, expect_ok=True):
    """Run dramsim3main until completion (-c 0) into an isolated directory."""
    os.makedirs(outdir, exist_ok=True)
    proc = subprocess.run(
        [BINARY, cfg, "-c", "0", "-t", trace, "-o", outdir],
        capture_output=True,
        text=True,
        check=False,
    )
    if expect_ok and proc.returncode != 0:
        raise RuntimeError(
            f"Run failed for {cfg} + {trace} (exit {proc.returncode}):\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    if not expect_ok:
        return proc
    with open(os.path.join(outdir, "dramsim3_summary.json"), "r") as f:
        return json.load(f)


def test_micro_reordering(tmp):
    """Verify FR-FCFS overtakes blocked row conflict while FCFS strictly preserves FIFO."""
    print("=== Test 1: Same-bank row conflict, forwarding & parallel bank (micro-trace) ===")
    print(
        f"{'Scheduler':<10} | {'Reads':<5} | {'Writes':<6} | {'WB_Hit':<6} | "
        f"{'ACT':<4} | {'PRE':<4} | {'R_Hits':<6} | {'W_Hits':<6} | {'Conf':<4} | {'DRAM_Lat(ns)':<12}"
    )
    rows = {}
    for sched, cfg in (("FRFCFS", BASE_CFG), ("FCFS", FCFS_CFG)):
        sm = run_sim(cfg, MICRO_TRACE, os.path.join(tmp, f"micro_{sched}"))
        m = sm["memory"]
        c = m["counters"]
        tck = m["config"]["tCK_ns"]
        lat_ns = m["latency_cycles"]["dram_read_latency"]["avg"] * tck
        rows[sched] = {
            "reads": c["num_reads_done"],
            "writes": c["num_writes_done"],
            "wb_hits": c["num_write_buf_hits"],
            "act": c["num_act_cmds"],
            "pre": c["num_pre_cmds"],
            "r_hits": c["num_read_row_hits"],
            "w_hits": c["num_write_row_hits"],
            "conf": c["num_row_conflicts"],
            "lat_ns": lat_ns,
        }
        r = rows[sched]
        print(
            f"{sched:<10} | {r['reads']:<5} | {r['writes']:<6} | {r['wb_hits']:<6} | "
            f"{r['act']:<4} | {r['pre']:<4} | {r['r_hits']:<6} | {r['w_hits']:<6} | "
            f"{r['conf']:<4} | {r['lat_ns']:<12.2f}"
        )
    fr, fc = rows["FRFCFS"], rows["FCFS"]
    assert fr["reads"] == 5 and fr["writes"] == 1 and fr["wb_hits"] == 1, fr
    assert fc["reads"] == 5 and fc["writes"] == 1 and fc["wb_hits"] == 1, fc
    assert fr["r_hits"] > fc["r_hits"] and fc["lat_ns"] > fr["lat_ns"], (
        f"Expected FRFCFS row-hit overtaking > FCFS strict FIFO, got FR={fr}, FC={fc}"
    )
    print("[PASS] FR-FCFS allows same-bank row-hit overtaking; FCFS enforces strict FIFO.\n")


def test_per_rank_head_of_line_blocking(tmp):
    """Verify PER_BANK allows cross-bank progress while PER_RANK+FCFS stalls behind bank 0."""
    print("=== Test 2: Head-of-line blocking (PER_BANK vs PER_RANK under FCFS) ===")
    trace_path = os.path.join(tmp, "hol_block.trace")
    # 0x00000000 -> Bank 0 Row 0; 0x00008000 -> Bank 0 Row 1 (blocked by tRAS/tRP);
    # 0x00001000 -> Bank 1 Row 0 (ready immediately unless stuck behind PER_RANK queue)
    with open(trace_path, "w") as f:
        f.write("0x00000000 READ 0\n0x00008000 READ 1\n0x00001000 READ 2\n")

    with open(FCFS_CFG, "r") as f:
        base_txt = f.read()
    per_rank_cfg = os.path.join(tmp, "per_rank_fcfs.ini")
    with open(per_rank_cfg, "w") as f:
        f.write(base_txt.replace("queue_structure = PER_BANK", "queue_structure = PER_RANK"))

    sm_pb = run_sim(FCFS_CFG, trace_path, os.path.join(tmp, "hol_per_bank"))
    sm_pr = run_sim(per_rank_cfg, trace_path, os.path.join(tmp, "hol_per_rank"))
    cyc_pb = sm_pb["run"]["cycles_simulated"]
    cyc_pr = sm_pr["run"]["cycles_simulated"]
    print(f"PER_BANK + FCFS cycles: {cyc_pb} | PER_RANK + FCFS cycles: {cyc_pr}")
    assert cyc_pr > cyc_pb, f"Expected PER_RANK FCFS head-of-line blocking ({cyc_pr} > {cyc_pb})"
    print("[PASS] PER_BANK advances independent bank queues; PER_RANK+FCFS blocks behind head.\n")


def test_trailing_writes(tmp):
    """Verify trailing writes at end of trace drain completely under FCFS with -c 0."""
    print("=== Test 3: Trailing writes & RAW/WAR at end of trace (FCFS) ===")
    trace_path = os.path.join(tmp, "tail_writes.trace")
    with open(trace_path, "w") as f:
        f.write(
            "0x00000000 WRITE 0\n"
            "0x00000000 READ 2\n"
            "0x00001000 WRITE 5\n"
            "0x00002000 WRITE 6\n"
            "0x00003000 WRITE 7\n"
        )
    sm = run_sim(FCFS_CFG, trace_path, os.path.join(tmp, "tail_writes"))
    c = sm["memory"]["counters"]
    print(f"Reads done: {c['num_reads_done']}, Writes done: {c['num_writes_done']}, WB hits: {c['num_write_buf_hits']}")
    assert c["num_reads_done"] == 1 and c["num_writes_done"] == 4, c
    print("[PASS] Trailing writes drained completely with -c 0 under FCFS.\n")


def test_invalid_scheduler_rejected(tmp):
    """Verify invalid scheduler option triggers clean non-zero abort."""
    print("=== Test 4: Invalid scheduler rejection ===")
    with open(FCFS_CFG, "r") as f:
        bad_txt = f.read().replace("scheduler = FCFS", "scheduler = INVALID_SCHED")
    bad_cfg = os.path.join(tmp, "invalid_sched.ini")
    with open(bad_cfg, "w") as f:
        f.write(bad_txt)
    proc = run_sim(bad_cfg, MICRO_TRACE, os.path.join(tmp, "invalid_out"), expect_ok=False)
    print(f"Exit code for INVALID_SCHED: {proc.returncode}")
    assert proc.returncode != 0, "Expected non-zero exit code for INVALID_SCHED"
    print("[PASS] Invalid scheduler cleanly rejected.\n")


def main():
    with tempfile.TemporaryDirectory(prefix="dramsim3_fcfs_") as tmp:
        test_micro_reordering(tmp)
        test_per_rank_head_of_line_blocking(tmp)
        test_trailing_writes(tmp)
        test_invalid_scheduler_rejected(tmp)
    print("ALL FCFS VERIFICATION CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
