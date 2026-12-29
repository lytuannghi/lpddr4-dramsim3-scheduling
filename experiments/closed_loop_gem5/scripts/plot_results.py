#!/usr/bin/env python3
"""Generate publication-quality diagrams and 95%-CI experimental charts for experiments/closed_loop_gem5."""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

NAVY = "#0F172A"
BLUE = "#0284C7"
TEAL = "#0D9488"
AMBER = "#D97706"
RED = "#DC2626"
PURPLE = "#7C3AED"
SLATE = "#475569"
LIGHT = "#F8FAFC"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.9,
    "grid.color": "#E2E8F0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.7,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def load_csv(res_dir: Path, name: str, fname: str = "aggregate.csv") -> dict:
    p = res_dir / name / fname
    if not p.exists():
        suffix = "_agg.csv" if fname == "aggregate.csv" else "_sum.csv"
        p = res_dir / f"{name}{suffix}"
    if not p.exists():
        return {}
    out = {}
    with p.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out[row["case_id"]] = row
    return out


def fval(row: dict, key: str, scale: float = 1.0) -> float:
    return float(row[key]) * scale


def save(fig, out_dir: Path, name: str):
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / name
    fig.savefig(p, dpi=260, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved {p.name}")


# ---------- Architectural Diagrams (clean vector-rendered PNGs) ----------

def draw_arch_diagrams(out_dir: Path):
    # 1. DRAMsim3 Request Flow Diagram
    fig, ax = plt.subplots(figsize=(11.5, 4.2))
    ax.set_xlim(0, 11.5)
    ax.set_ylim(0, 4.2)
    ax.axis("off")
    ax.set_title("Luồng xử lý Request trong Memory Controller (DRAMsim3)", fontsize=13, color=NAVY, pad=10)

    boxes = [
        (0.3, 2.2, 2.0, 1.3, "#E0F2FE", BLUE, "Frontend / Trace\n/ gem5 CPU", "AddTransaction()\nClockTick()"),
        (2.8, 2.75, 2.1, 0.9, "#ECFDF5", TEAL, "Read Buffer (32)", "Ưu tiên đọc\nWrite-buffer hit fwd"),
        (2.8, 1.55, 2.1, 0.9, "#FEF3C7", AMBER, "Write Buffer (32)", "Posted Write Ack\nDrain thr / Idle"),
        (5.4, 2.15, 2.1, 1.35, "#EDE9FE", PURPLE, "Scheduler", "FR-FCFS / FCFS\nPolicy + Timeout T"),
        (8.0, 2.15, 1.8, 1.35, "#FEE2E2", RED, "Cmd Queue\n(8/bank)", "PER_BANK / RANK\nTiming JEDEC"),
        (10.2, 2.15, 1.05, 1.35, "#E2E8F0", NAVY, "LPDDR4\nx32", "8 Banks\n1 GiB"),
    ]
    for x, y, w, h, fc, ec, title, sub in boxes:
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.1",
                                      facecolor=fc, edgecolor=ec, linewidth=1.6)
        ax.add_patch(rect)
        ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=9.5, fontweight="bold", color=NAVY)
        ax.text(x + w / 2, y + h * 0.27, sub, ha="center", va="center", fontsize=8.0, color=SLATE)

    # Bottom feedback/refresh bar
    ref_rect = patches.FancyBboxPatch((5.4, 0.45), 5.85, 0.9, boxstyle="round,pad=0.06,rounding_size=0.1",
                                      facecolor="#F1F5F9", edgecolor=SLATE, linewidth=1.2)
    ax.add_patch(ref_rect)
    ax.text(8.32, 0.9, "ChannelState / BankState / Refresh (REFab vs REFpb) / Self-Refresh\nReturn Queue -> Callback hoàn tất (đo E2E Latency & Bank State)",
            ha="center", va="center", fontsize=8.8, color=NAVY)

    arrows = [
        ((2.3, 3.0), (2.8, 3.2)),
        ((2.3, 2.4), (2.8, 2.0)),
        ((4.9, 3.2), (5.4, 2.95)),
        ((4.9, 2.0), (5.4, 2.6)),
        ((7.5, 2.82), (8.0, 2.82)),
        ((9.8, 2.82), (10.2, 2.82)),
        ((8.9, 2.15), (8.9, 1.35)),
        ((6.45, 1.35), (6.45, 2.15)),
    ]
    for p1, p2 in arrows:
        ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=1.4))
    save(fig, out_dir, "fig00_dram_mc_flow.png")

    # 2. 30-bit Physical Address Mapping Diagram [29:0]
    fig, ax = plt.subplots(figsize=(11.5, 4.6))
    ax.set_xlim(0, 31)
    ax.set_ylim(0, 6.4)
    ax.axis("off")
    ax.set_title("Phân bố 30-bit địa chỉ vật lý [29:0] (LPDDR4-2133 x32, 1 GiB/kênh, 32 768 Row, 8 Bank)",
                 fontsize=12.5, color=NAVY, pad=10)

    mappings = [
        ("RoBaCo\n(rochrababgco)", [("Row (15b)\n[29:15]", 15, "#BFDBFE", BLUE),
                                     ("Bank (3b)\n[14:12]", 3, "#A7F3D0", TEAL),
                                     ("Col (6b)\n[11:6]", 6, "#FDE68A", AMBER),
                                     ("Offset (6b)\n[5:0]", 6, "#E2E8F0", SLATE)]),
        ("RoCoBa\n(rochrabgcoba)", [("Row (15b)\n[29:15]", 15, "#BFDBFE", BLUE),
                                     ("Col (6b)\n[14:9]", 6, "#FDE68A", AMBER),
                                     ("Bank (3b)\n[8:6]", 3, "#A7F3D0", TEAL),
                                     ("Offset (6b)\n[5:0]", 6, "#E2E8F0", SLATE)]),
        ("BaRoCo\n(chrabgbaroco)", [("Bank (3b)\n[29:27]", 3, "#A7F3D0", TEAL),
                                     ("Row (15b)\n[26:12]", 15, "#BFDBFE", BLUE),
                                     ("Col (6b)\n[11:6]", 6, "#FDE68A", AMBER),
                                     ("Offset (6b)\n[5:0]", 6, "#E2E8F0", SLATE)]),
        ("RoBaCo-XOR\n(shift=0)", [("Row (15b)\n[29:15]", 15, "#BFDBFE", BLUE),
                                    ("Bank^r\n[14:12]", 3, "#DDD6FE", PURPLE),
                                    ("Col (6b)\n[11:6]", 6, "#FDE68A", AMBER),
                                    ("Offset (6b)\n[5:0]", 6, "#E2E8F0", SLATE)]),
        ("RoBaCo-XOR1\n(shift=1)", [("Row (15b)\n[29:15]", 15, "#BFDBFE", BLUE),
                                    ("Bank^r\n[18:16]", 3, "#FECDD3", RED),
                                    ("Col (6b)\n[11:6]", 6, "#FDE68A", AMBER),
                                    ("Offset (6b)\n[5:0]", 6, "#E2E8F0", SLATE)]),
    ]
    for r_idx, (mname, segs) in enumerate(mappings):
        y = 5.0 - r_idx * 1.1
        ax.text(0.1, y + 0.35, mname, ha="left", va="center", fontsize=9.2, fontweight="bold", color=NAVY)
        x = 5.2
        scale = 25.0 / 30.0
        for label, bits, fc, ec in segs:
            w = bits * scale
            rect = patches.Rectangle((x, y), w - 0.08, 0.72, facecolor=fc, edgecolor=ec, linewidth=1.4)
            ax.add_patch(rect)
            ax.text(x + w / 2 - 0.04, y + 0.36, label, ha="center", va="center",
                    fontsize=7.6 if bits <= 4 else 8.4, fontweight="bold", color=NAVY)
            x += w
    ax.text(17.7, 0.15, "LSB [5:0] = 64 Byte cache line / burst offset (BL16 x 32-bit = 64 B)",
            ha="center", va="center", fontsize=8.8, color=SLATE, style="italic")
    save(fig, out_dir, "fig00_addr_30bit.png")

    # 3. gem5 Closed-Loop System Diagram
    fig, ax = plt.subplots(figsize=(11.5, 4.1))
    ax.set_xlim(0, 11.5); ax.set_ylim(0, 4.1); ax.axis("off")
    ax.set_title("Hệ thống mô phỏng Closed-Loop: gem5 RISC-V SE + DRAMsim3 LPDDR4-2133 x32", fontsize=13, color=NAVY, pad=10)
    gboxes = [
        (0.3, 1.5, 2.35, 1.85, "#E0F2FE", BLUE, "4x Nhân RISC-V", "RiscvMinorCPU (In-order)\nhoặc\nRiscvO3CPU + StridePF\n4 core đồng thời"),
        (3.15, 1.5, 2.35, 1.85, "#ECFDF5", TEAL, "Phân cấp Cache\n(Coherent)", "L1I / L1D Private (32 KiB)\nShared L2 Cache (1 MiB)\nMSHR = giới hạn MLP"),
        (6.0, 1.5, 2.55, 1.85, "#EDE9FE", PURPLE, "DRAMsim3Wrapper\n(libdramsim3.so)", "Chuyển Read/Write Miss\nCallback đánh thức CPU\n(Backpressure thực tế)"),
        (9.05, 1.5, 2.15, 1.85, "#FEF3C7", AMBER, "LPDDR4-2133 x32\n(1 GiB, 30-bit)", "8 Banks, 32 768 Rows\n8.533 GB/s Peak\nFR-FCFS / FCFS / REFpb"),
    ]
    for x, y, w, h, fc, ec, title, sub in gboxes:
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.1",
                                      facecolor=fc, edgecolor=ec, linewidth=1.6)
        ax.add_patch(rect)
        ax.text(x + w/2, y + h*0.72, title, ha="center", va="center", fontsize=9.8, fontweight="bold", color=NAVY)
        ax.text(x + w/2, y + h*0.28, sub, ha="center", va="center", fontsize=8.2, color=SLATE)
    for x1, x2 in [(2.65, 3.15), (5.5, 6.0), (8.55, 9.05)]:
        ax.annotate("", xy=(x2, 2.55), xytext=(x1, 2.55), arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=1.6))
        ax.annotate("", xy=(x1, 2.2), xytext=(x2, 2.2), arrowprops=dict(arrowstyle="-|>", color=RED, lw=1.3, ls="--"))
    ax.text(5.75, 0.72, "Closed-loop: Độ trễ thực tế của DRAM quyết định chu kỳ CPU tiến bước (IPC, CPI, Cache stall -> Runtime ms)\nWorkload SE: AI-gemv (4x gemv_int8 4096x4096) & CPU-mix (ptrchase + hashtable + qsort + stream)",
            ha="center", va="center", fontsize=8.9, color=NAVY,
            bbox=dict(boxstyle="round,pad=0.4", facecolor="#F1F5F9", edgecolor=SLATE, lw=1.0))
    save(fig, out_dir, "fig00_gem5_system.png")


# ---------- Stage 2 Plots ----------

def plot_m02(res_dir: Path, out_dir: Path):
    rows = load_csv(res_dir, "m02_sanity")
    if not rows:
        return
    order = ["seq_read_norefresh", "seq_read", "seq_write", "seq_mixed30", "rand_read_norefresh", "rand_read"]
    labels = ["Seq Read\n(No Ref)", "Seq Read\n(JEDEC Ref)", "Seq Write\n(JEDEC Ref)", "Seq Mixed\n30% Wr", "Rand Read\n(No Ref)", "Rand Read\n(JEDEC Ref)"]
    sub = [rows[k] for k in order if k in rows]
    bws = [fval(r, "bw_gbps_mean") for r in sub]
    cis = [fval(r, "bw_gbps_ci95") for r in sub]
    cols = [TEAL, BLUE, "#0EA5E9", PURPLE, AMBER, RED]

    fig, ax = plt.subplots(figsize=(9.5, 4.3))
    x = np.arange(len(sub))
    bars = ax.bar(x, bws, yerr=cis, capsize=4, width=0.58, color=cols, edgecolor=NAVY, linewidth=0.8)
    ax.axhline(8.5333, color=NAVY, linestyle="--", linewidth=1.3, label="Trần lý thuyết LPDDR4-2133 x32 (8.533 GB/s)")
    ax.axhline(8.001, color=SLATE, linestyle=":", linewidth=1.2, label="Trần sau Refresh REFab (~8.00 GB/s)")
    for b, v in zip(bars, bws):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.22, f"{v:.3f}", ha="center", va="bottom",
                fontsize=9.2, fontweight="bold", color=NAVY,
                bbox=dict(boxstyle="square,pad=0.1", facecolor="white", edgecolor="none", alpha=0.85))
    ax.set_xticks(x)
    ax.set_xticklabels(labels[:len(sub)])
    ax.set_ylabel("Bandwidth (GB/s)")
    ax.set_ylim(0, 9.8)
    ax.set_title("M2 Sanity Check: Kiểm chứng Peak Bandwidth LPDDR4-2133 x32 & Ảnh hưởng Refresh / Random")
    ax.grid(axis="y")
    ax.legend(loc="lower left", fontsize=8.8)
    save(fig, out_dir, "fig01_m02_sanity.png")


def plot_m06(res_dir: Path, out_dir: Path):
    rows = load_csv(res_dir, "m06_main")
    if not rows:
        return
    maps = ["RoBaCo", "RoCoBa", "BaRoCo", "RoBaCo-XOR"]

    # AI figure: OPEN vs CLOSE x FRFCFS vs FCFS
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.7), constrained_layout=True)
    x = np.arange(len(maps))
    w = 0.2
    series = [
        ("OPEN_PAGE", "FRFCFS", "OPEN + FR-FCFS", BLUE),
        ("OPEN_PAGE", "FCFS", "OPEN + FCFS", "#38BDF8"),
        ("CLOSE_PAGE", "FRFCFS", "CLOSE + FR-FCFS", RED),
        ("CLOSE_PAGE", "FCFS", "CLOSE + FCFS", "#FB923C"),
    ]
    handles = []
    for i, (pol, sch, lbl, col) in enumerate(series):
        bws = [fval(rows[f"AI__{pol}__{m}__{sch}"], "bw_gbps_mean") for m in maps]
        cis = [fval(rows[f"AI__{pol}__{m}__{sch}"], "bw_gbps_ci95") for m in maps]
        bars = ax1.bar(x + (i - 1.5) * w, bws, yerr=cis, capsize=2, width=w, label=lbl, color=col, edgecolor=NAVY, lw=0.6)
        handles.append(bars)
        for b, v, ci in zip(bars, bws, cis):
            ax1.text(b.get_x() + b.get_width() / 2, v + ci + 0.14, f"{v:.2f}", ha="center", va="bottom", fontsize=7.5, rotation=90)

        hits = [fval(rows[f"AI__{pol}__{m}__{sch}"], "dram_lat_avg_ns_mean") for m in maps]
        hcis = [fval(rows[f"AI__{pol}__{m}__{sch}"], "dram_lat_avg_ns_ci95") for m in maps]
        ax2.bar(x + (i - 1.5) * w, hits, yerr=hcis, capsize=2, width=w, color=col, edgecolor=NAVY, lw=0.6)

    ax1.axhline(8.001, color=SLATE, ls="--", lw=1.0)
    ax1.set_xticks(x); ax1.set_xticklabels(maps)
    ax1.set_ylim(0, 9.8); ax1.set_ylabel("Bandwidth (GB/s)")
    ax1.set_title("AI Decode: Bandwidth theo Policy, Mapping & Scheduler")
    ax1.grid(axis="y")

    ax2.set_xticks(x); ax2.set_xticklabels(maps)
    ax2.set_ylabel("DRAM Read Latency Avg (ns)")
    ax2.set_title("AI Decode: Độ trễ đọc DRAM trung bình (ns)")
    ax2.grid(axis="y")
    fig.legend(handles, [s[2] for s in series], loc="upper center", bbox_to_anchor=(0.5, 1.07), ncol=4, frameon=True, fontsize=9)
    save(fig, out_dir, "fig02_m06_ai_policy_mapping.png")

    # CPU figure: DRAM p99 & Row Hit %
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.7), constrained_layout=True)
    handles = []
    for i, (pol, sch, lbl, col) in enumerate(series):
        dp99 = [fval(rows[f"CPU__{pol}__{m}__{sch}"], "dram_lat_p99_ns_mean") for m in maps]
        dcis = [fval(rows[f"CPU__{pol}__{m}__{sch}"], "dram_lat_p99_ns_ci95") for m in maps]
        bars = ax1.bar(x + (i - 1.5) * w, dp99, yerr=dcis, capsize=2, width=w, label=lbl, color=col, edgecolor=NAVY, lw=0.6)
        handles.append(bars)
        for b, v, ci in zip(bars, dp99, dcis):
            ax1.text(b.get_x() + b.get_width() / 2, v + ci + 140, f"{v:.0f}", ha="center", va="bottom", fontsize=7.2, rotation=90)

        rh = [fval(rows[f"CPU__{pol}__{m}__{sch}"], "row_hit_pct_mean") for m in maps]
        ax2.bar(x + (i - 1.5) * w, rh, width=w, color=col, edgecolor=NAVY, lw=0.6)

    ax1.set_xticks(x); ax1.set_xticklabels(maps)
    ax1.set_ylim(0, 6800); ax1.set_ylabel("DRAM Read Latency p99 (ns)")
    ax1.set_title("CPU Mix: Độ trễ đuôi DRAM p99 (thấp hơn = tốt hơn)")
    ax1.grid(axis="y")

    ax2.set_xticks(x); ax2.set_xticklabels(maps)
    ax2.set_ylim(0, 18.5); ax2.set_ylabel("Row-Buffer Hit Rate (%)")
    ax2.set_title("CPU Mix: Tỉ lệ Row Hit (%) (CLOSE_PAGE = 0%)")
    ax2.grid(axis="y")
    fig.legend(handles, [s[2] for s in series], loc="upper center", bbox_to_anchor=(0.5, 1.07), ncol=4, frameon=True, fontsize=9)
    save(fig, out_dir, "fig03_m06_cpu_policy_mapping.png")


def plot_qwen(res_dir: Path, out_dir: Path):
    rows = load_csv(res_dir, "m12_qwen")
    if not rows:
        return
    cids = [
        "Qwen0.5B__REC32", "Qwen0.5B__REC16",
        "Qwen0.5B__OPEN_PAGE__RoBaCo__FRFCFS", "Qwen0.5B__OPEN_PAGE__RoCoBa__FRFCFS",
        "Qwen0.5B__OPEN_PAGE__RoBaCo-XOR__FRFCFS", "Qwen0.5B__OPEN_PAGE__BaRoCo__FRFCFS",
        "Qwen0.5B__CLOSE_PAGE__RoCoBa__FRFCFS", "Qwen0.5B__CLOSE_PAGE__RoBaCo__FRFCFS",
        "Qwen0.5B__CLOSE_PAGE__RoBaCo-XOR__FRFCFS", "Qwen0.5B__CLOSE_PAGE__BaRoCo__FRFCFS",
    ]
    lbls = ["REC32", "REC16", "OPEN\nRoBaCo", "OPEN\nRoCoBa", "OPEN\nXOR", "OPEN\nBaRoCo",
            "CLOSE\nRoCoBa", "CLOSE\nRoBaCo", "CLOSE\nXOR", "CLOSE\nBaRoCo"]
    sub = [rows[k] for k in cids if k in rows]
    bws = [fval(r, "bw_gbps_mean") for r in sub]
    epb = [fval(r, "energy_per_bit_pj_mean") for r in sub]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.4))
    y = np.arange(len(sub))
    cols = [TEAL, "#10B981"] + [BLUE]*4 + [AMBER] + [RED]*3
    bars = ax1.barh(y, bws, color=cols[:len(sub)], edgecolor=NAVY, lw=0.7)
    ax1.axvline(8.5333, color=NAVY, ls="--", lw=1.0, label="Trần 8.533 GB/s")
    ax1.axvline(8.001, color=SLATE, ls=":", lw=1.0, label="Trần REFab 8.001 GB/s")
    for b, v in zip(bars, bws):
        ax1.text(v + 0.08, b.get_y() + b.get_height()/2, f"{v:.3f}", va="center", fontsize=8.3, fontweight="bold")
    ax1.set_yticks(y); ax1.set_yticklabels(lbls[:len(sub)], fontsize=8.5)
    ax1.invert_yaxis(); ax1.set_xlim(0, 9.7); ax1.set_xlabel("Bandwidth (GB/s)")
    ax1.set_title("Qwen2.5-0.5B (24 Layers): Bandwidth (GB/s)")
    ax1.grid(axis="x"); ax1.legend(loc="lower right", fontsize=8)

    bars2 = ax2.barh(y, epb, color=cols[:len(sub)], edgecolor=NAVY, lw=0.7)
    for b, v in zip(bars2, epb):
        ax2.text(v + 0.3, b.get_y() + b.get_height()/2, f"{v:.2f}", va="center", fontsize=8.3, fontweight="bold")
    ax2.set_yticks(y); ax2.set_yticklabels([])
    ax2.invert_yaxis(); ax2.set_xlim(0, 33); ax2.set_xlabel("Energy per bit (pJ/bit)")
    ax2.set_title("Qwen2.5-0.5B (24 Layers): Năng lượng trên mỗi bit")
    ax2.grid(axis="x")
    save(fig, out_dir, "fig04_m12_qwen_real.png")


def plot_m09(res_dir: Path, out_dir: Path):
    rows = load_csv(res_dir, "m09_ext")
    if not rows:
        return

    # Fig 05: A1 Buffers, A2 CmdQ, A3 Qstruct
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13.8, 4.3), constrained_layout=True)
    depths = [8, 16, 32, 64]
    cpu_e2e = [fval(rows[f"A1_buffers__CPU__{d}"], "e2e_lat_p99_ns_mean") for d in depths]
    cpu_dram = [fval(rows[f"A1_buffers__CPU__{d}"], "dram_lat_p99_ns_mean") for d in depths]
    ax1.plot(depths, cpu_e2e, "-o", color=RED, lw=2, label="E2E p99 (ns)")
    ax1.plot(depths, cpu_dram, "-s", color=BLUE, lw=2, label="DRAM p99 (ns)")
    for xv, ye, yd in zip(depths, cpu_e2e, cpu_dram):
        ax1.annotate(f"{ye:.0f}", (xv, ye), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=8)
        ax1.annotate(f"{yd:.0f}", (xv, yd), textcoords="offset points", xytext=(0, -12), ha="center", fontsize=8)
    ax1.set_xticks(depths); ax1.set_xlabel("Buffer depth (entries)"); ax1.set_ylabel("CPU Latency p99 (ns)")
    ax1.set_title("A1: Read/Write Buffer (CPU)"); ax1.grid(True); ax1.legend(fontsize=8)

    cqs = [4, 8, 16, 32]
    cq_dram = [fval(rows[f"A2_cmdq__CPU__{d}"], "dram_lat_p99_ns_mean") for d in cqs]
    cq_e2e = [fval(rows[f"A2_cmdq__CPU__{d}"], "e2e_lat_p99_ns_mean") for d in cqs]
    ax2.plot(cqs, cq_e2e, "-o", color=RED, lw=2, label="E2E p99 (ns)")
    ax2.plot(cqs, cq_dram, "-s", color=BLUE, lw=2, label="DRAM p99 (ns)")
    for xv, ye, yd in zip(cqs, cq_e2e, cq_dram):
        ax2.annotate(f"{ye:.0f}", (xv, ye), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=8)
        ax2.annotate(f"{yd:.0f}", (xv, yd), textcoords="offset points", xytext=(0, -12), ha="center", fontsize=8)
    ax2.set_xticks(cqs); ax2.set_xlabel("Cmd Queue / bank (entries)"); ax2.set_ylabel("CPU Latency p99 (ns)")
    ax2.set_title("A2: Command Queue Depth (CPU)"); ax2.grid(True); ax2.legend(fontsize=8)

    qs_keys = ["PER_BANK_8", "PER_RANK_8", "PER_RANK_64"]
    fr_vals = [fval(rows[f"A3_qstruct__CPU__{k}_FRFCFS"], "e2e_lat_p99_ns_mean") for k in qs_keys]
    fc_vals = [fval(rows[f"A3_qstruct__CPU__{k}_FCFS"], "e2e_lat_p99_ns_mean") for k in qs_keys]
    xq = np.arange(len(qs_keys))
    ax3.bar(xq - 0.18, fr_vals, 0.36, label="FR-FCFS", color=BLUE, edgecolor=NAVY)
    ax3.bar(xq + 0.18, fc_vals, 0.36, label="FCFS", color=AMBER, edgecolor=NAVY)
    ax3.set_yscale("log")
    ax3.set_ylim(1000, 9e7)
    for xv, vf, vc in zip(xq, fr_vals, fc_vals):
        lbl_f = f"{vf/1e6:.1f}M" if vf > 1e5 else f"{vf:.0f}"
        lbl_c = f"{vc/1e6:.1f}M" if vc > 1e5 else f"{vc:.0f}"
        ax3.text(xv - 0.18, vf * 1.18, lbl_f, ha="center", fontsize=7.8, fontweight="bold")
        ax3.text(xv + 0.18, vc * 1.18, lbl_c, ha="center", fontsize=7.8, fontweight="bold")
    ax3.set_xticks(xq); ax3.set_xticklabels(["PER_BANK\n(8/bank)", "PER_RANK\n(8 rank)", "PER_RANK\n(64 rank)"])
    ax3.set_ylabel("CPU E2E p99 (ns, log)"); ax3.set_title("A3: PER_BANK vs PER_RANK (HoL FCFS!)")
    ax3.grid(axis="y"); ax3.legend(fontsize=8)
    save(fig, out_dir, "fig05_m09_buffers_queues.png")

    # Fig 06: A4 Drain, A5 Refresh, A6 Self-Refresh
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(14.2, 4.4), constrained_layout=True)
    thrs = [4, 8, 16, 24]
    on_vals = [fval(rows[f"A4_drain__CPU__thr{t}_idle_true"], "e2e_lat_p99_ns_mean") for t in thrs]
    off_vals = [fval(rows[f"A4_drain__CPU__thr{t}_idle_false"], "e2e_lat_p99_ns_mean") for t in thrs]
    ax1.plot(thrs, on_vals, "-o", color=TEAL, lw=2, label="Idle Drain = ON")
    ax1.plot(thrs, off_vals, "--s", color=RED, lw=2, label="Idle Drain = OFF")
    ax1.set_xticks(thrs); ax1.set_xlabel("write_drain_threshold")
    ax1.set_ylabel("CPU E2E p99 (ns)"); ax1.set_title("A4: Write Drain Threshold & Idle")
    ax1.grid(True); ax1.legend(fontsize=8)

    refs = ["RANK_LEVEL_STAGGERED_normal", "BANK_LEVEL_STAGGERED_normal",
            "RANK_LEVEL_STAGGERED_hot", "BANK_LEVEL_STAGGERED_hot"]
    ref_lbl = ["REFab\nNormal", "REFpb\nNormal", "REFab\n>85°C", "REFpb\n>85°C"]
    ai_r = [fval(rows[f"A5_refresh__AI__{k}"], "bw_gbps_mean") for k in refs]
    xr = np.arange(len(refs))
    bars = ax2.bar(xr, ai_r, color=[SLATE, TEAL, RED, BLUE], edgecolor=NAVY, width=0.55)
    for b, v in zip(bars, ai_r):
        ax2.text(b.get_x() + b.get_width()/2, v + 0.1, f"{v:.3f}", ha="center", fontsize=8.2, fontweight="bold")
    ax2.set_xticks(xr); ax2.set_xticklabels(ref_lbl, fontsize=8.5)
    ax2.set_ylim(0, 9.5); ax2.set_ylabel("AI Bandwidth (GB/s)")
    ax2.set_title("A5: REFab vs REFpb (Normal vs >85°C)"); ax2.grid(axis="y")

    sr_keys = ["off", "on200", "on1000", "on5000"]
    sr_lbl = ["OFF", "thr=200", "thr=1000", "thr=5000"]
    p01 = [fval(rows[f"A6_selfrefresh__CPU__{k}_load0.1"], "avg_power_mw_mean") for k in sr_keys]
    l01 = [fval(rows[f"A6_selfrefresh__CPU__{k}_load0.1"], "e2e_lat_p99_ns_mean") for k in sr_keys]
    ax3b = ax3.twinx()
    xs = np.arange(len(sr_keys))
    ax3.bar(xs - 0.15, p01, 0.3, color=TEAL, edgecolor=NAVY, label="Power (mW)")
    ax3b.plot(xs + 0.1, l01, "-o", color=RED, lw=2, label="E2E p99 (ns)")
    ax3.set_xticks(xs); ax3.set_xticklabels(sr_lbl, fontsize=8.5)
    ax3.set_ylabel("Avg Power (mW)", color=TEAL); ax3b.set_ylabel("E2E p99 (ns)", color=RED)
    ax3.set_title("A6: Self-Refresh @ CPU Load 0.1"); ax3.grid(axis="y")
    save(fig, out_dir, "fig06_m09_write_drain_refresh.png")

    # Fig 07: B1 Load, B3 Mix, B4 Batch / B6 KV Layout
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13.8, 4.3), constrained_layout=True)
    loads = ["0.1", "0.2", "0.4", "0.5", "0.6", "0.8", "1.0", "1.2"]
    lf = [float(l) for l in loads]
    fr_l = [fval(rows[f"B1_load__CPU__{l}_FRFCFS"], "e2e_lat_p99_ns_mean") / 1000.0 for l in loads]
    fc_l = [fval(rows[f"B1_load__CPU__{l}_FCFS"], "e2e_lat_p99_ns_mean") / 1000.0 for l in loads]
    ax1.plot(lf, fr_l, "-o", color=BLUE, lw=2, label="FR-FCFS")
    ax1.plot(lf, fc_l, "--s", color=RED, lw=2, label="FCFS")
    ax1.set_yscale("log"); ax1.set_xlabel("CPU Load"); ax1.set_ylabel("CPU E2E p99 (us, log)")
    ax1.set_title("B1: Độ trễ theo tải (FR-FCFS vs FCFS)"); ax1.grid(True); ax1.legend(fontsize=8)

    mixes = ["default", "random", "streams", "hot"]
    fr_m = [fval(rows[f"B3_mix__CPU__{m}_FRFCFS"], "e2e_lat_p99_ns_mean") for m in mixes]
    fc_m = [fval(rows[f"B3_mix__CPU__{m}_FCFS"], "e2e_lat_p99_ns_mean") for m in mixes]
    xm = np.arange(len(mixes))
    ax2.bar(xm - 0.18, fr_m, 0.36, color=BLUE, edgecolor=NAVY, label="FR-FCFS")
    ax2.bar(xm + 0.18, fc_m, 0.36, color=RED, edgecolor=NAVY, label="FCFS")
    ax2.set_xticks(xm); ax2.set_xticklabels(["Default", "Random", "Streams", "Hot"])
    ax2.set_ylabel("CPU E2E p99 (ns)"); ax2.set_title("B3: Kiểu truy cập CPU")
    ax2.grid(axis="y"); ax2.legend(fontsize=8)

    ai_b = ["1", "4", "8", "16"]
    xb = np.arange(len(ai_b) + 2)
    keys_ai = [f"B4_batch__AI__{b}_FRFCFS" for b in ai_b] + ["B6_kvlayout__AI__paged_FRFCFS", "B6_kvlayout__AI__contiguous_FRFCFS"]
    lbl_ai = ["B=1", "B=4", "B=8", "B=16", "KV\nPaged", "KV\nContig"]
    bvals = [fval(rows[k], "bw_gbps_mean") for k in keys_ai]
    bars = ax3.bar(xb, bvals, color=[BLUE]*4 + [AMBER, TEAL], edgecolor=NAVY, width=0.55)
    for b, v in zip(bars, bvals):
        ax3.text(b.get_x() + b.get_width()/2, v + 0.1, f"{v:.2f}", ha="center", fontsize=8)
    ax3.set_xticks(xb); ax3.set_xticklabels(lbl_ai, fontsize=8.3)
    ax3.set_ylim(0, 9.2); ax3.set_ylabel("AI Bandwidth (GB/s)")
    ax3.set_title("B4 & B6: Batch Size & KV Cache Layout"); ax3.grid(axis="y")
    save(fig, out_dir, "fig07_m09_workload_sensitivity.png")


def plot_m12(res_dir: Path, out_dir: Path):
    rows = load_csv(res_dir, "m12_more")
    dma = load_csv(res_dir, "m12_dma")
    if not rows or not dma:
        return

    # Fig 08a: Stacking REC16/32 & Timeout T50..800
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.5), constrained_layout=True)
    cfgs = ["CLOSE", "REF", "XOR", "XOR1", "XRB", "REC16", "REC32"]
    ai_bw = [fval(rows[f"AI__{c}"], "bw_gbps_mean") for c in cfgs]
    cpu_p99 = [fval(rows[f"CPU__{c}"], "e2e_lat_p99_ns_mean") for c in cfgs]
    x = np.arange(len(cfgs))
    ax1b = ax1.twinx()
    b1 = ax1.bar(x - 0.16, ai_bw, 0.34, color=BLUE, edgecolor=NAVY, label="AI BW (GB/s)")
    l1 = ax1b.plot(x + 0.16, cpu_p99, "-o", color=RED, lw=2.2, label="CPU E2E p99 (ns)")
    ax1.set_xticks(x); ax1.set_xticklabels(cfgs, rotation=20, fontsize=8.8)
    ax1.set_ylim(0, 10.6); ax1.set_ylabel("AI BW (GB/s)", color=BLUE)
    ax1b.set_ylabel("CPU E2E p99 (ns)", color=RED)
    ax1.set_title("Cộng dồn cải tiến (REF -> XOR -> REFpb -> REC16/32)")
    ax1.grid(axis="y")
    h1, lb1 = ax1.get_legend_handles_labels()
    h2, lb2 = ax1b.get_legend_handles_labels()
    ax1.legend(h1 + h2, lb1 + lb2, loc="upper right", fontsize=8.2)

    tcfgs = ["CLOSE", "T50", "T100", "T200", "T400", "T800", "REF"]
    tlbls = ["0\n(CLOSE)", "50", "100", "200", "400", "800", "∞\n(OPEN)"]
    tbw = [fval(rows[f"AI__{c}"], "bw_gbps_mean") for c in tcfgs]
    tp99 = [fval(rows[f"CPU__{c}"], "e2e_lat_p99_ns_mean") for c in tcfgs]
    xt = np.arange(len(tcfgs))
    ax2b = ax2.twinx()
    ax2.plot(xt, tbw, "-o", color=BLUE, lw=2.2, label="AI BW (GB/s)")
    ax2b.plot(xt, tp99, "--s", color=RED, lw=2.2, label="CPU E2E p99 (ns)")
    ax2.set_xticks(xt); ax2.set_xticklabels(tlbls, fontsize=8.8)
    ax2.set_ylim(1.5, 9.0); ax2.set_ylabel("AI BW (GB/s)", color=BLUE)
    ax2b.set_ylabel("CPU E2E p99 (ns)", color=RED)
    ax2.set_title("Policy Timeout T (chu kỳ rỗi trước khi Precharge)")
    ax2.grid(True)
    h3, lb3 = ax2.get_legend_handles_labels()
    h4, lb4 = ax2b.get_legend_handles_labels()
    ax2.legend(h3 + h4, lb3 + lb4, loc="center right", fontsize=8.2)
    save(fig, out_dir, "fig08a_m12_rec_timeout.png")

    # Fig 08b: M12 DMA interleaving + XOR vs XOR1
    fig, (ax3, ax4) = plt.subplots(1, 2, figsize=(12.2, 4.3), constrained_layout=True)
    bursts = [2048, 512, 256, 128, 64]
    dfr = [fval(dma[f"AI__b{b}__FRFCFS"], "bw_gbps_mean") for b in bursts]
    dfc = [fval(dma[f"AI__b{b}__FCFS"], "bw_gbps_mean") for b in bursts]
    xd = np.arange(len(bursts))
    ax3.plot(xd, dfr, "-o", color=BLUE, lw=2.2, label="FR-FCFS")
    ax3.plot(xd, dfc, "--s", color=RED, lw=2.2, label="FCFS")
    for xv, vf, vc in zip(xd, dfr, dfc):
        if vf - vc > 0.1:
            ax3.annotate(f"{vc:.2f}", (xv, vc), textcoords="offset points", xytext=(0, -14), ha="center", fontsize=8.5, color=RED, fontweight="bold")
            ax3.annotate(f"{vf:.2f}", (xv, vf), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8.5, color=BLUE, fontweight="bold")
    ax3.set_xticks(xd); ax3.set_xticklabels([f"{b} B" for b in bursts])
    ax3.set_ylim(6.0, 8.4); ax3.set_ylabel("AI Bandwidth (GB/s)")
    ax3.set_title("M12 DMA: Độ mịn xen kẽ 2048B -> 64B"); ax3.grid(True); ax3.legend(fontsize=8.5)

    xcfgs = ["REF", "XOR", "XOR1"]
    xlbls = ["RoBaCo\n(REF)", "RoBaCo-XOR\n(shift=0, bit15-17)", "RoBaCo-XOR1\n(shift=1, bit16-18)"]
    xp99 = [fval(rows[f"CPU__{c}"], "e2e_lat_p99_ns_mean") for c in xcfgs]
    xact = [fval(rows[f"AI__{c}"], "act_cmds_mean") / 1000.0 for c in xcfgs]
    xx = np.arange(len(xcfgs))
    ax4b = ax4.twinx()
    ax4.bar(xx - 0.16, xp99, 0.32, color=TEAL, edgecolor=NAVY, label="CPU E2E p99 (ns)")
    ax4b.bar(xx + 0.16, xact, 0.32, color=PURPLE, edgecolor=NAVY, label="AI ACT cmds (x1000)")
    for xv, vp, va in zip(xx, xp99, xact):
        ax4.text(xv - 0.16, vp + 40, f"{vp:.0f}", ha="center", fontsize=8.2)
        ax4b.text(xv + 0.16, va + 0.6, f"{va:.1f}k", ha="center", fontsize=8.2)
    ax4.set_xticks(xx); ax4.set_xticklabels(xlbls, fontsize=8.5)
    ax4.set_ylim(0, 4300); ax4b.set_ylim(0, 50)
    ax4.set_ylabel("CPU E2E p99 (ns)", color=TEAL)
    ax4b.set_ylabel("AI ACT cmds (nghìn lệnh)", color=PURPLE)
    ax4.set_title("So sánh RoBaCo vs XOR (shift=0) vs XOR1 (shift=1)")
    ax4.grid(axis="y")
    save(fig, out_dir, "fig08b_m12_dma_xor1.png")

    # Fig 09: AI + CPU Shared MC
    rates = ["0", "0.25", "0.5", "0.75"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.3))
    xm = np.arange(len(rates))
    for cname, col, mrk in [("REF", SLATE, "-o"), ("REC16", TEAL, "-s"), ("REC16_FCFS", RED, "--^")]:
        bws = [fval(rows[f"MIX-ai{r}__{cname}"], "bw_gbps_mean") for r in rates]
        lats = [fval(rows[f"MIX-ai{r}__{cname}"], "e2e_above_p99_ns_mean") / 1000.0 for r in rates]
        ax1.plot(xm, bws, mrk, color=col, lw=2.2, label=cname)
        ax2.plot(xm, lats, mrk, color=col, lw=2.2, label=cname)
    ax1.axhline(8.5333, color=NAVY, ls=":", lw=1.0, label="Peak 8.533 GB/s")
    ax1.set_xticks(xm); ax1.set_xticklabels([f"AI {int(float(r)*100)}%\n+CPU 20%" for r in rates])
    ax1.set_ylabel("Tổng Bandwidth phục vụ (GB/s)"); ax1.set_title("AI + CPU dùng chung MC: Bandwidth")
    ax1.grid(True); ax1.legend(fontsize=8.5)

    ax2.set_yscale("log")
    ax2.set_xticks(xm); ax2.set_xticklabels([f"AI {int(float(r)*100)}%\n+CPU 20%" for r in rates])
    ax2.set_ylabel("CPU E2E Latency p99 (us, log)")
    ax2.set_title("CPU Tail Latency khi chia sẻ MC (95% Load = Bão hòa!)")
    ax2.grid(True); ax2.legend(fontsize=8.5)
    save(fig, out_dir, "fig09_m12_shared_mc.png")


# ---------- Stage 3 gem5 Plots (when available) ----------

def plot_gem5(res_dir: Path, out_dir: Path):
    rows = load_csv(res_dir, "gem5_closed_loop", "summary.csv")
    if not rows:
        return
    # Summary CSV of gem5 uses case_id directly
    # 1. Minor vs O3PF speedup normalized to REF
    cfgs = ["REF", "FCFS", "CLOSE", "XOR", "RoCoBa", "REC16", "T100", "T400"]
    fig, axes = plt.subplots(1, 2, figsize=(13.6, 4.7), constrained_layout=True)
    for ax, wl in zip(axes, ["CPU-mix", "AI-gemv"]):
        minor_vals, o3_vals, kept = [], [], []
        for c in cfgs:
            km = f"{wl}__minor__{c}"
            ko = f"{wl}__o3pf__{c}"
            if km in rows and ko in rows:
                kept.append(c)
                ref_m = float(rows[f"{wl}__minor__REF"]["makespan_ms"])
                ref_o = float(rows[f"{wl}__o3pf__REF"]["makespan_ms"])
                minor_vals.append((float(rows[km]["makespan_ms"]) / ref_m - 1.0) * 100.0)
                o3_vals.append((float(rows[ko]["makespan_ms"]) / ref_o - 1.0) * 100.0)
        if not kept:
            continue
        x = np.arange(len(kept))
        ax.bar(x - 0.18, minor_vals, 0.36, color=SLATE, edgecolor=NAVY, label="RiscvMinorCPU (In-order)")
        ax.bar(x + 0.18, o3_vals, 0.36, color=BLUE, edgecolor=NAVY, label="RiscvO3CPU + StridePF")
        ax.axhline(0, color=NAVY, lw=1.0)
        for xv, vm, vo in zip(x, minor_vals, o3_vals):
            if abs(vm) > 0.05:
                off_m = 0.45 if vm >= 0 else -1.35 if wl == "CPU-mix" else -2.2
                ax.text(xv - 0.19, vm + off_m, f"{vm:+.1f}%", ha="center", fontsize=7.5)
            if abs(vo) > 0.05:
                off_o = 0.45 if vo >= 0 else -1.35 if wl == "CPU-mix" else -2.2
                ax.text(xv + 0.19, vo + off_o, f"{vo:+.1f}%", ha="center", fontsize=7.5)
        ax.set_ylim(-12.5 if wl == "CPU-mix" else -8.5, 5.8 if wl == "CPU-mix" else 44.0)
        ax.set_xticks(x); ax.set_xticklabels(kept, rotation=25)
        ax.set_ylabel("% thay đổi Runtime so với REF (<0 = nhanh hơn)")
        ax.set_title(f"gem5 Closed-Loop: {wl}")
        ax.grid(axis="y"); ax.legend(fontsize=8.3)
    save(fig, out_dir, "fig10_gem5_minor_vs_o3pf.png")

    # 2. Spearman correlation: Trace vs gem5 Minor & O3PF
    m06 = load_csv(res_dir, "m06_main")
    m12 = load_csv(res_dir, "m12_more")
    if m06 and m12:
        from scipy.stats import spearmanr
        common_cpu = [
            ("REF", "CPU__REF"), ("FCFS", "CPU__OPEN_PAGE__RoBaCo__FCFS"),
            ("CLOSE", "CPU__CLOSE"), ("XOR", "CPU__XOR"), ("XOR1", "CPU__XOR1"),
            ("RoCoBa", "CPU__OPEN_PAGE__RoCoBa__FRFCFS"), ("REC16", "CPU__REC16"),
            ("T100", "CPU__T100"), ("T400", "CPU__T400"),
        ]
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.4), constrained_layout=True)
        for ax, cpu_key, ttl in [(ax1, "minor", "CPU-mix: Trace E2E p99 vs gem5 MinorCPU"),
                                 (ax2, "o3pf", "CPU-mix: Trace E2E p99 vs gem5 O3CPU+PF")]:
            xs, ys, lbs = [], [], []
            for gc, tc in common_cpu:
                gk = f"CPU-mix__{cpu_key}__{gc}"
                tr = m12.get(tc) or m06.get(tc)
                if gk in rows and tr:
                    xs.append(fval(tr, "e2e_lat_p99_ns_mean"))
                    ys.append(float(rows[gk]["makespan_ms"]))
                    lbs.append(gc)
            if len(xs) >= 4:
                rho, pval = spearmanr(xs, ys)
                ax.scatter(xs, ys, s=70, color=BLUE, edgecolor=NAVY, zorder=3)
                for xv, yv, lb in zip(xs, ys, lbs):
                    dy = -9 if (lb == "XOR" and cpu_key == "minor") else 4
                    dx = -28 if lb == "RoCoBa" else 5
                    ax.annotate(lb, (xv, yv), textcoords="offset points", xytext=(dx, dy), fontsize=8.2)
                ax.set_xlabel("Trace CPU E2E Latency p99 (ns)")
                ax.set_ylabel("gem5 Runtime (ms)")
                ax.set_title(f"{ttl}\nSpearman rho = {rho:+.3f} (p = {pval:.3f})")
                ax.grid(True)
        save(fig, out_dir, "fig11_gem5_spearman.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    rdir = Path(args.res_dir)
    odir = Path(args.out_dir)

    draw_arch_diagrams(odir)
    plot_m02(rdir, odir)
    plot_m06(rdir, odir)
    plot_qwen(rdir, odir)
    plot_m09(rdir, odir)
    plot_m12(rdir, odir)
    plot_gem5(rdir, odir)


if __name__ == "__main__":
    main()
