#!/usr/bin/env python3
"""AI decode traffic and CPU traffic sharing one memory controller.

The AI part is the decode step of gen_ai_decode.py (weights from address 0,
KV cache blocks in [256 MiB, 768 MiB)), issued by its DMA at a constant rate:
one 64-byte request every 8 / ai_rate cycles, where 8 cycles is one burst at
the peak bandwidth of the study config (8.533 GB/s), so ai_rate is the AI
load as a fraction of peak. The CPU part is gen_cpu_mix.py at --cpu-load,
placed at --cpu-base (default 768 MiB, so [768 MiB, 1 GiB)). Both are cut at
--cycles and merged in cycle order. With [other] e2e_split_addr = cpu-base,
DRAMsim3 reports the end-to-end read latency of the AI requests (below the
split) and of the CPU requests (above it) separately.

usage: gen_mix_ai_cpu.py --out FILE [--seed S] [--ai-rate R] [--cpu-load L]
                         [--cycles C] [--cpu-base B] [--stats]
"""
import argparse
import heapq
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BURST_CYCLES = 8.0     # one 64-byte request at peak: 64 B / (4 B x 2 per cycle)


def read_trace(path):
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            addr, op, cycle = line.split()
            yield int(addr, 16), op, int(cycle)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ai-rate", type=float, default=0.5, help="AI load / peak (0: CPU only)")
    ap.add_argument("--cpu-load", type=float, default=0.2, help="CPU load / peak")
    ap.add_argument("--cycles", type=int, default=20000000, help="length of the mix in cycles")
    ap.add_argument("--cpu-base", type=int, default=768 << 20)
    ap.add_argument("--stats", action="store_true", help="print a JSON summary on stderr")
    a = ap.parse_args()
    if not 0.0 <= a.ai_rate <= 1.0 or a.cpu_load <= 0:
        ap.error("--ai-rate must be in [0, 1] and --cpu-load > 0")

    with tempfile.TemporaryDirectory() as tmp:
        cpu_path = os.path.join(tmp, "cpu.trace")
        # enough CPU requests for the whole window (mean gap 8 / load cycles)
        n_cpu = int(a.cycles * a.cpu_load / BURST_CYCLES * 1.2) + 1000
        subprocess.check_call([sys.executable, os.path.join(HERE, "gen_cpu_mix.py"),
                               "--out", cpu_path, "--seed", str(a.seed), "--n", str(n_cpu),
                               "--load", str(a.cpu_load), "--base", str(a.cpu_base)])
        streams = []
        cpu = ((addr, op, cyc) for addr, op, cyc in read_trace(cpu_path) if cyc < a.cycles)
        streams.append(cpu)
        if a.ai_rate > 0:
            ai_path = os.path.join(tmp, "ai.trace")
            subprocess.check_call([sys.executable, os.path.join(HERE, "gen_ai_decode.py"),
                                   "--out", ai_path, "--seed", str(a.seed)])
            gap = BURST_CYCLES / a.ai_rate

            def ai():
                for i, (addr, op, _) in enumerate(read_trace(ai_path)):
                    cyc = int(i * gap)
                    if cyc >= a.cycles:
                        return
                    if addr >= a.cpu_base:
                        raise SystemExit("AI address 0x%x is in the CPU range" % addr)
                    yield addr, op, cyc
            streams.append(ai())
        n = {"ai": 0, "cpu": 0}
        last_ai = -1
        with open(a.out, "w") as out:
            for addr, op, cyc in heapq.merge(*streams, key=lambda t: t[2]):
                src = "ai" if addr < a.cpu_base else "cpu"
                n[src] += 1
                if src == "ai":
                    last_ai = cyc
                out.write("0x%x %s %d\n" % (addr, op, cyc))
    if a.ai_rate > 0 and last_ai < a.cycles - 2 * BURST_CYCLES / a.ai_rate:
        raise SystemExit("the AI trace ended at cycle %d, before --cycles %d: lower --cycles"
                         % (last_ai, a.cycles))
    if a.stats:
        json.dump({"requests": n, "cycles": a.cycles, "ai_rate": a.ai_rate,
                   "cpu_load": a.cpu_load, "split_addr": a.cpu_base}, sys.stderr)
        sys.stderr.write("\n")


if __name__ == "__main__":
    main()
