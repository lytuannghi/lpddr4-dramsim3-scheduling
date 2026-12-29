#!/usr/bin/env python3
"""Generate real -DCMD_TRACE=1 logs (Cách A: pure simulator cycle trace, no fake waveforms)."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from run_study_traces import apply_overrides, ensure_trace

STUDY = Path(__file__).resolve().parent.parent
REPO = STUDY.parent
BIN_CMD = REPO / "build_cmdtrace" / "dramsim3main"
LIB_CMD_DIR = REPO / "build_cmdtrace"
BASE_CFG = REPO / "experiments" / "lpddr4_scheduling" / "configs" / "LPDDR4_2133_x32.ini"
OUT_DIR = STUDY / "results" / "cmd_trace"
AI_GEN = "experiments/lpddr4_scheduling/workloads/gen_ai_decode.py"
CPU_GEN = "experiments/lpddr4_scheduling/workloads/gen_cpu_mix.py"


def run_window(name: str, trace_path: Path, max_lines: int, overrides: dict):
    rdir = STUDY / "runs" / "cmd_trace" / name
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True, exist_ok=True)
    win = rdir / "window.trace"
    with trace_path.open("r", encoding="utf-8") as src, win.open("w", encoding="utf-8") as dst:
        for i, line in enumerate(src):
            if i >= max_lines:
                break
            dst.write(line)
    cfg = rdir / "config.ini"
    apply_overrides(BASE_CFG, overrides, cfg)
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{LIB_CMD_DIR}:{env.get('LD_LIBRARY_PATH', '')}"
    subprocess.run([str(BIN_CMD), str(cfg), "-t", str(win), "-c", "0", "-o", str(rdir)],
                   check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cmd_file = rdir / "dramsim3ch_0cmd.trace"
    cmds = []
    with cmd_file.open("r", encoding="utf-8") as f:
        for line in f:
            p = line.split()
            # cycle, cmd, ch, ra, bg, bank, row, col
            cmds.append((int(p[0]), p[1], int(p[5]), int(p[6], 16), int(p[7], 16)))
    summary = json.loads((rdir / "dramsim3_summary.json").read_text(encoding="utf-8"))
    # Save trimmed excerpt (first 150 commands) into results for Git traceability
    excerpt = OUT_DIR / f"{name}_cmd_excerpt.trace"
    with cmd_file.open("r", encoding="utf-8") as f:
        lines = [next(f, "") for _ in range(200)]
    excerpt.write_text("".join(lines), encoding="utf-8")
    return cmds, summary


def find_interesting_window(cmds, target_bank, min_cyc=0, max_items=24):
    sub = [c for c in cmds if c[2] == target_bank and c[0] >= min_cyc]
    return sub[:max_items]


def fmt_side_by_side(title, a_label, a_cmds, b_label, b_cmds, bank=None, min_cyc=0, n=22):
    if bank is not None:
        a_sub = [c for c in a_cmds if c[2] == bank and c[0] >= min_cyc][:n]
        b_sub = [c for c in b_cmds if c[2] == bank and c[0] >= min_cyc][:n]
    else:
        a_sub = [c for c in a_cmds if c[0] >= min_cyc][:n]
        b_sub = [c for c in b_cmds if c[0] >= min_cyc][:n]
    lines = [f"### {title}", "```text", f"{a_label:<40} | {b_label}"]
    lines.append("-" * 40 + "-+-" + "-" * 40)
    for i in range(max(len(a_sub), len(b_sub))):
        sa = f"clk={a_sub[i][0]:<7} {a_sub[i][1]:<8} b{a_sub[i][2]} r{a_sub[i][3]:<5x} c{a_sub[i][4]:x}" if i < len(a_sub) else ""
        sb = f"clk={b_sub[i][0]:<7} {b_sub[i][1]:<8} b{b_sub[i][2]} r{b_sub[i][3]:<5x} c{b_sub[i][4]:x}" if i < len(b_sub) else ""
        lines.append(f"{sa:<40} | {sb}")
    lines.append("```")
    return "\n".join(lines)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cpu_tr = ensure_trace(CPU_GEN, [], 1)
    ai_tr = ensure_trace(AI_GEN, [], 1)

    cpu_fr, sm_cpu_fr = run_window("cpu_frfcfs", cpu_tr, 10000, {"system.scheduler": "FRFCFS", "system.row_buf_policy": "OPEN_PAGE", "system.address_mapping": "rochrababgco"})
    cpu_fc, sm_cpu_fc = run_window("cpu_fcfs", cpu_tr, 10000, {"system.scheduler": "FCFS", "system.row_buf_policy": "OPEN_PAGE", "system.address_mapping": "rochrababgco"})

    ai_op, sm_ai_op = run_window("ai_open", ai_tr, 5000, {"system.scheduler": "FRFCFS", "system.row_buf_policy": "OPEN_PAGE", "system.address_mapping": "rochrababgco"})
    ai_cl, sm_ai_cl = run_window("ai_close", ai_tr, 5000, {"system.scheduler": "FRFCFS", "system.row_buf_policy": "CLOSE_PAGE", "system.address_mapping": "rochrababgco"})

    ai_ra, sm_ai_ra = run_window("ai_refab", ai_tr, 10000, {"system.scheduler": "FRFCFS", "system.row_buf_policy": "OPEN_PAGE", "system.refresh_policy": "RANK_LEVEL_STAGGERED"})
    ai_rb, sm_ai_rb = run_window("ai_refpb", ai_tr, 10000, {"system.scheduler": "FRFCFS", "system.row_buf_policy": "OPEN_PAGE", "system.refresh_policy": "BANK_LEVEL_STAGGERED"})

    # Find bank where FRFCFS and FCFS differ most clearly in first 200k cycles
    best_bank, best_cyc = 0, 50000
    for b in range(8):
        fa = [c for c in cpu_fr if c[2] == b and c[0] >= 50000][:30]
        fb = [c for c in cpu_fc if c[2] == b and c[0] >= 50000][:30]
        acts_a = sum(1 for c in fa if c[1] == "ACTIVATE")
        acts_b = sum(1 for c in fb if c[1] == "ACTIVATE")
        if acts_b > acts_a:
            best_bank = b
            best_cyc = fa[0][0] if fa else 50000
            break

    sections = [
        "# Log Lệnh Chu Kỳ Thực Tế (`-DCMD_TRACE=1`, `dramsim3ch_0cmd.trace`)",
        "",
        fmt_side_by_side(
            f"1. CPU (10k req): FR-FCFS vs FCFS tại Bank {best_bank}",
            f"FR-FCFS (ACT={sm_cpu_fr['memory']['counters']['num_act_cmds']}, cyc={sm_cpu_fr['memory']['counters']['num_cycles']})",
            cpu_fr,
            f"FCFS (ACT={sm_cpu_fc['memory']['counters']['num_act_cmds']}, cyc={sm_cpu_fc['memory']['counters']['num_cycles']})",
            cpu_fc,
            bank=best_bank, min_cyc=best_cyc, n=22
        ),
        "",
        fmt_side_by_side(
            "2. AI (5k req): OPEN_PAGE vs CLOSE_PAGE tại Bank 0",
            f"OPEN_PAGE (ACT={sm_ai_op['memory']['counters']['num_act_cmds']}, BW={sm_ai_op['memory']['performance']['dram_average_bandwidth_gbps']:.3f})",
            ai_op,
            f"CLOSE_PAGE (ACT={sm_ai_cl['memory']['counters']['num_act_cmds']}, BW={sm_ai_cl['memory']['performance']['dram_average_bandwidth_gbps']:.3f})",
            ai_cl,
            bank=0, min_cyc=0, n=22
        ),
        "",
        fmt_side_by_side(
            "3. AI (10k req): REFab (Rank) vs REFpb (Bank) quanh cửa sổ Refresh (~clk 4000)",
            f"REFab (REF={sm_ai_ra['memory']['counters']['num_ref_cmds']}, BW={sm_ai_ra['memory']['performance']['dram_average_bandwidth_gbps']:.3f})",
            ai_ra,
            f"REFpb (REFb={sm_ai_rb['memory']['counters']['num_refb_cmds']}, BW={sm_ai_rb['memory']['performance']['dram_average_bandwidth_gbps']:.3f})",
            ai_rb,
            bank=None, min_cyc=4000, n=24
        ),
    ]
    report_path = OUT_DIR / "cmd_trace_report.md"
    report_path.write_text("\n".join(sections) + "\n", encoding="utf-8")
    print(f"CMD_TRACE report saved -> {report_path}")


if __name__ == "__main__":
    main()
