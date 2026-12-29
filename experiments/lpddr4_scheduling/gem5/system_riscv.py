# gem5 SE-mode system of milestone M10 (LPDDR4 scheduling study):
#
#   N x RiscvMinorCPU (in-order, RV64GC like CVA6), one clock domain
#     (--cpu-type o3: RiscvO3CPU, gem5's out-of-order model, default sizes)
#     |  private L1I and L1D per core
#   L2XBar (coherent)
#     |  shared L2, 64-byte lines
#   SystemXBar (coherent)
#     |
#   DRAMsim3 (this fork; gem5 wrapper patched by patches/*.patch)
#
# One process per core (multi-program): --cmd and --args are given once (the
# same on every core) or once per core. Process i has pid 100+i and writes its
# stdout and stderr to <outdir>/cpu<i>.out and cpu<i>.err. gem5 statistics go
# to <outdir>/stats.txt and DRAMsim3's to <outdir>/dramsim3/ (--dram-outdir);
# <outdir> is gem5's own option: gem5.opt -d <outdir> system_riscv.py ...
#
# Example (two benchmarks, two cores each):
#   $G -d runs/m10/mix gem5/system_riscv.py --max-insts 20000000 \
#     --cmd $B/stream --cmd $B/stream --cmd $B/gemv_int8 --cmd $B/gemv_int8
# with G=third_party/gem5/build/RISCV/gem5.opt and B=third_party/bench/riscv;
# write --args="..." with "=" when the arguments start with "-".
#
# Assumptions (no CVA6 numbers are implied): 1 GHz for the cores, caches and
# crossbars; cache latencies and MSHR counts below; no prefetcher unless
# --prefetcher stride (a StridePrefetcher of degree 4 on the shared L2).
import argparse
import os
import shlex

import m5
from m5.objects import (
    AddrRange,
    Cache,
    DRAMsim3,
    L2XBar,
    Process,
    RiscvISA,
    RiscvMinorCPU,
    RiscvO3CPU,
    Root,
    SEWorkload,
    SrcClockDomain,
    StridePrefetcher,
    System,
    SystemXBar,
    VoltageDomain,
)

STUDY = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUDY_CFG = os.path.join(STUDY, "configs", "LPDDR4_2133_x32.ini")
SMOKE_CFG = os.path.join(
    STUDY, "third_party", "configs", "LPDDR4_8Gb_x16_2400_bw32.ini"
)

ap = argparse.ArgumentParser(description="M10: RISC-V multi-core + DRAMsim3")
ap.add_argument("--cmd", action="append", required=True,
                help="static RISC-V binary; once, or once per core")
ap.add_argument("--args", action="append", default=[],
                help='arguments of --cmd ("" for none); once, or per core')
ap.add_argument("--num-cpus", type=int, default=4)
ap.add_argument("--cpu-clock", default="1GHz")
ap.add_argument("--cpu-type", choices=("minor", "o3"), default="minor",
                help="minor: in-order RiscvMinorCPU (M10); o3: RiscvO3CPU")
ap.add_argument("--prefetcher", choices=("none", "stride"), default="none",
                help="stride: StridePrefetcher (degree 4) on the shared L2")
ap.add_argument("--riscv-profile", default="RVA20S64",
                help="RVA20S64 = RV64GC, no vector, like CVA6")
ap.add_argument("--l1i-size", default="32KiB")
ap.add_argument("--l1i-assoc", type=int, default=4)
ap.add_argument("--l1d-size", default="32KiB")
ap.add_argument("--l1d-assoc", type=int, default=8)
ap.add_argument("--l2-size", default="1MiB")
ap.add_argument("--l2-assoc", type=int, default=16)
ap.add_argument("--mem-size", default="1GiB",
                help="keep it <= the DRAMsim3 capacity (no aliasing)")
ap.add_argument("--dram-config", default=None,
                help="DRAMsim3 .ini (default: the study config if it "
                "exists, else the smoke-test config)")
ap.add_argument("--dram-outdir", default=None,
                help="DRAMsim3 output directory (default <outdir>/dramsim3)")
ap.add_argument("--max-insts", type=int, default=0,
                help="stop when the first core has committed this many "
                "instructions (0: run until every program exits)")
ap.add_argument("--max-ticks", type=int, default=0,
                help="stop after this many ticks (1 tick = 1 ps)")
args = ap.parse_args()

n = args.num_cpus
for name in ("cmd", "args"):
    vals = getattr(args, name) or [""]
    if len(vals) == 1:
        vals = vals * n
    if len(vals) != n:
        ap.error("--%s: give it once or %d times" % (name, n))
    setattr(args, name, vals)
dram_cfg = args.dram_config or (
    STUDY_CFG if os.path.exists(STUDY_CFG) else SMOKE_CFG
)
dram_out = args.dram_outdir or os.path.join(m5.options.outdir, "dramsim3")
os.makedirs(dram_out, exist_ok=True)   # DRAMsim3 falls back to ./ otherwise
print("DRAMsim3 config: %s\nDRAMsim3 output: %s" % (dram_cfg, dram_out))


def cache(size, assoc, lat, resp, mshrs):
    return Cache(size=size, assoc=assoc, tag_latency=lat, data_latency=lat,
                 response_latency=resp, mshrs=mshrs, tgts_per_mshr=16)


system = System()
system.clk_domain = SrcClockDomain(clock=args.cpu_clock,
                                   voltage_domain=VoltageDomain())
system.mem_mode = "timing"
system.cache_line_size = 64
system.mem_ranges = [AddrRange(args.mem_size)]

system.l2bus = L2XBar()
system.l2cache = cache(args.l2_size, args.l2_assoc, 8, 4, 32)
if args.prefetcher == "stride":
    system.l2cache.prefetcher = StridePrefetcher(degree=4)
system.l2cache.cpu_side = system.l2bus.mem_side_ports
system.membus = SystemXBar()
system.l2cache.mem_side = system.membus.cpu_side_ports
system.system_port = system.membus.cpu_side_ports

system.mem_ctrl = DRAMsim3(configFile=os.path.abspath(dram_cfg),
                           filePath=os.path.abspath(dram_out),
                           range=system.mem_ranges[0])
system.mem_ctrl.port = system.membus.mem_side_ports

system.workload = SEWorkload.init_compatible(args.cmd[0])
CPU = RiscvO3CPU if args.cpu_type == "o3" else RiscvMinorCPU
system.cpu = [CPU(cpu_id=i) for i in range(n)]
for i, cpu in enumerate(system.cpu):
    cpu.isa = [RiscvISA(riscv_profile=args.riscv_profile,
                        extra_extensions=[])]
    cpu.addPrivateSplitL1Caches(
        cache(args.l1i_size, args.l1i_assoc, 1, 1, 4),
        cache(args.l1d_size, args.l1d_assoc, 1, 1, 8),
    )
    cpu.connectCachedPorts(system.l2bus.cpu_side_ports)   # + MMU walkers
    cpu.createInterruptController()
    binary = os.path.abspath(args.cmd[i])
    cpu.workload = Process(pid=100 + i, executable=binary,
                           cmd=[binary] + shlex.split(args.args[i]),
                           output="cpu%d.out" % i, errout="cpu%d.err" % i)
    if args.max_insts:
        cpu.max_insts_any_thread = args.max_insts
    cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()
event = m5.simulate(args.max_ticks) if args.max_ticks else m5.simulate()
print("Exiting @ tick %d because %s" % (m5.curTick(), event.getCause()))
