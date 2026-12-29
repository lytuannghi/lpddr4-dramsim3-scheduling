# gem5 RISC-V + DRAMsim3 (milestone M10)

Closed-loop setup of the LPDDR4 scheduling study (see `../DESIGN.md`, M10):
gem5 in syscall-emulation (SE) mode runs 4 in-order RISC-V cores (MinorCPU, RV64GC, close to CVA6)
with private L1 caches and a shared L2,
and DRAMsim3 from this fork is the main memory.
Everything downloaded or built lives in `../third_party/` (git-ignored);
this directory holds only what reproduces it.

## Files

| File                   | Purpose                                                                                        |
| ---------------------- | ---------------------------------------------------------------------------------------------- |
| `setup.sh`             | Downloads (pinned, checksummed), builds m4, SCons venv, toolchain, DRAMsim3 copy, patches      |
| `build.sh`             | gem5 build (`build/RISCV/gem5.opt`) inside the study's resource limits, off-hours              |
| `system_riscv.py`      | gem5 config script: N MinorCPU, L1I/L1D, shared L2, DRAMsim3, one process per core             |
| `patches/0001-*.patch` | gem5 patch: ask `WillAcceptTransaction()` before every request (see below)                     |
| `patches/0002-*.patch` | gem5 patch: `#include <cstdint>` in `dramsim3_wrapper.hh`, needed to compile with GCC 13       |
| `patches/0003-*.patch` | gem5 patch: RISC-V `AT_RANDOM` points to the random bytes, not to the argv strings (see below) |
| `api_check.cc`         | Checks the DRAMsim3 copy against every call of gem5's wrapper; shows why the patch is needed   |
| `bench/`               | C benchmarks for the RISC-V cross compiler, `Makefile` with native and QEMU checks             |

## Versions

| Component        | Version                                                        | Source                                                       |
| ---------------- | -------------------------------------------------------------- | ------------------------------------------------------------ |
| gem5             | `v26.0.0.0` (released 2026-10-21)                              | shallow clone of the tag from github.com/gem5/gem5           |
| RISC-V toolchain | riscv-collab `2026.10.29`: GCC 16.1.0, glibc 2.44, QEMU 11.0.0 | release asset `riscv64-glibc-ubuntu-24.04-gcc.tar.xz`        |
| GNU m4           | 1.4.21 (gem5 needs >= 1.4)                                     | ftp.gnu.org tarball, built into `third_party/m4`             |
| SCons            | 4.11.1 (gem5 needs >= 4.0)                                     | PyPI wheel, `pip --require-hashes` into `third_party/venv`   |
| CMake            | 4.4.5                                                          | `uvx --from cmake==4.4.5 cmake`                              |
| DRAMsim3         | this fork at `DRAMSIM3_REF` (default `HEAD`)                   | `git archive`; commit in `ext/dramsim3/DRAMsim3/FORK_COMMIT` |
| Host             | GCC 13.3, Python 3.12.3 (embedded in gem5), zlib               | system packages                                              |

Pins checked by `setup.sh` (the same values are at its top):

- gem5 commit `fed0e07e930fecf1e73dce94dd44e69a5bf70c46`.
- Toolchain sha256 `f2d825744278dd53922e29f05b4a0660599ae8284b9348a3e31e2da5502afbed` (equal to the digest GitHub lists).
- m4 sha256 `f25c6ab51548a73a75558742fb031e0625d6485fe5f9155949d6486a2408ab66` (GPG signature by Eric Blake verified once with the GNU keyring).
- SCons wheel sha256 `454cef364348053422696e3d2ecb4fa593c96a624f955842eaaea64f95c8d11d`.

Optional gem5 features that are off because their headers are missing:
protobuf traces (no `protoc`), Capstone disassembly, PNG framebuffers, zstd, HDF5, tcmalloc (gem5 says about 12 % slower simulation).

## Setup

Needed on the host (no root): `git`, `curl`, `python3` with `venv`, `gcc`/`g++` 11 to 16, `make`, `uvx`, `systemd-run --user`,
and the Python 3 and zlib headers.

```bash
cd <repo-root>/experiments/lpddr4_scheduling
gem5/setup.sh            # all steps; or: gem5/setup.sh <step> ...
```

The steps, in order (each one is skipped or redone safely when run again):

1. `gem5`: shallow clone of `v26.0.0.0`, the commit is checked.
1. `m4`: GNU m4 from the GNU tarball into `third_party/m4` (no root, no apt).
1. `venv`: `third_party/venv` with SCons, hash-checked.
1. `toolchain`: prebuilt `riscv64-unknown-linux-gnu-*` into `third_party/riscv`.
1. `dramsim3`: `git archive` of the fork into `third_party/gem5/ext/dramsim3/DRAMsim3`, the path gem5's `ext/dramsim3/SConscript` looks for,
   and `libdramsim3.so` built there with CMake (CMake writes it to the copy's root, which is where gem5 links and loads it from).
1. `patch`: `patches/*.patch` applied to gem5 (skipped when already applied).
1. `smokecfg`: `third_party/configs/LPDDR4_8Gb_x16_2400_bw32.ini`, see the known issues.
1. `bench`: benchmarks built natively and for RISC-V; small sizes checked natively and under QEMU.
1. `check`: versions, a static RISC-V hello, patches applied, `api_check` on the DRAMsim3 copy.

Steps that use noticeable CPU or RAM run under `scripts/resources.py --task dramsim3` (cgroup memory cap, CPU quota, nice).

Refresh the DRAMsim3 copy after the fork changes (for example when `scheduler` and `bank_xor` are committed):

```bash
gem5/setup.sh dramsim3 smokecfg check                        # committed HEAD
DRAMSIM3_REF=<commit> gem5/setup.sh dramsim3 smokecfg check  # another commit
```

The copy holds committed files only; the step warns when the working tree differs in `src/`, `configs/`, `ext/` or `CMakeLists.txt`.
gem5 needs no rebuild while `src/dramsim3.h` keeps its API:
`gem5.opt` loads `libdramsim3.so` at run time through its RPATH (`ext/dramsim3/DRAMsim3/`).
The next `scons` run relinks `gem5.opt` anyway, because the library changed.

## Build

The full build is heavy and runs only in the off-hours window (18:00 to 07:00).
`build.sh` waits for it, takes the limits from `scripts/resources.py --task gem5build --wait-offhours`
and runs `scons build/RISCV/gem5.opt -j$JOBS` under `$LIMIT_PREFIX`.
It can be started at any time from a login session that stays open
(the limits use a systemd user scope; the script refuses to build without one):

```bash
cd <repo-root>/experiments/lpddr4_scheduling
nohup gem5/build.sh > /dev/null 2>&1 &
tail -f third_party/logs/gem5build-*.log
```

Output: `third_party/gem5/build/RISCV/gem5.opt`.
`build_opts/RISCV` is used unchanged (it also builds Ruby with `MI_example`; the script uses classic caches).
If a compiler job is killed by the memory cap, the script retries with half the jobs, then with one; the build is incremental.

`gem5/build.sh --check` is safe in the daytime:
it configures gem5 and compiles only `build/RISCV/mem/dramsim3.o` and `dramsim3_wrapper.o`.
These targets exist only when gem5 found `ext/dramsim3/DRAMsim3` (gem5 v26 prints nothing about it),
so a successful `--check` proves that DRAMsim3 is detected and that the patched files compile against this fork's `dramsim3.h`.
`scons -n build/RISCV/gem5.opt` then lists about 1850 compile steps and the final link,
which has `-ldramsim3 -Lext/dramsim3/DRAMsim3 -lgomp` and an RPATH to `ext/dramsim3/DRAMsim3/`.

## Run

`system_riscv.py` builds the system and runs one process per core.
`--cmd` and `--args` are given once (the same on every core) or once per core;
write `--args="..."` with `=` when the arguments start with `-`.
gem5's own `-d <outdir>` sets the output directory:
`stats.txt` and `config.ini` from gem5, `cpu<i>.out` and `cpu<i>.err` from process i, and `dramsim3/` from DRAMsim3.

| Option                      | Default                                                                                        |
| --------------------------- | ---------------------------------------------------------------------------------------------- |
| `--num-cpus`, `--cpu-clock` | 4, `1GHz` (cores, caches and crossbars)                                                        |
| `--cpu-type`                | `minor`: in-order RiscvMinorCPU (M10); `o3`: out-of-order RiscvO3CPU (gem5 default sizes, M12) |
| `--prefetcher`              | `none`; `stride`: StridePrefetcher of degree 4 on the shared L2 (M12)                          |
| `--riscv-profile`           | `RVA20S64`: RV64GC without vector, like CVA6                                                   |
| `--l1i-size`, `--l1i-assoc` | `32KiB`, 4                                                                                     |
| `--l1d-size`, `--l1d-assoc` | `32KiB`, 8                                                                                     |
| `--l2-size`, `--l2-assoc`   | `1MiB`, 16 (64-byte lines everywhere)                                                          |
| `--mem-size`                | `1GiB`, the capacity of the study config                                                       |
| `--dram-config`             | `configs/LPDDR4_2133_x32.ini` if it exists, else the smoke-test config                         |
| `--dram-outdir`             | `<outdir>/dramsim3`                                                                            |
| `--max-insts`               | 0: run until every program exits; N: stop when the first core reaches N                        |
| `--max-ticks`               | 0: no limit (1 tick = 1 ps)                                                                    |

Smoke test after the build (a few minutes; `runs/` is git-ignored):

```bash
cd <repo-root>/experiments/lpddr4_scheduling
eval "$(python3 scripts/resources.py --task gem5run --shell)"
G=third_party/gem5/build/RISCV/gem5.opt; B=third_party/bench/riscv
$LIMIT_PREFIX $G -d runs/m10/smoke_hello gem5/system_riscv.py --cmd $B/hello --args="smoke"
$LIMIT_PREFIX $G -d runs/m10/smoke_stream gem5/system_riscv.py --cmd $B/stream --args="65536 1"
cat runs/m10/smoke_*/cpu*.out
```

Each `cpu<i>.out` must end in `OK`, and the stream lines must equal the output of `third_party/bench/native/stream 65536 1`.
`runs/m10/smoke_stream/dramsim3/dramsim3.json` holds the DRAM statistics
(`num_read_cmds`, `num_write_cmds`, `dram_average_bandwidth`, ...),
and `stats.txt` the gem5 ones (`simInsts`, `system.cpu0.ipc`, `system.l2cache.overallMisses::total`, ...).

## Benchmarks

Static, deterministic, single-threaded, sizes from the command line;
each prints one line ending in `OK` or `FAIL`, identical on every host.
The defaults are for gem5; the instruction counts are of the RISC-V binaries at the defaults
(`qemu-riscv64 -one-insn-per-tb -d nochain,exec`, one log line per executed instruction).

| Program     | Arguments (defaults)                              | Footprint | Instructions | Access pattern                                                          |
| ----------- | ------------------------------------------------- | --------- | ------------ | ----------------------------------------------------------------------- |
| `hello`     | any                                               | -         | 0.15 M       | smoke test                                                              |
| `stream`    | `n` (1M) `ntimes` (2)                             | 24 MiB    | 69.5 M       | copy, scale, add, triad on 3 double arrays: sequential, bandwidth-bound |
| `ptrchase`  | `nodes` (256K) `hops` (4M) `seed` (1)             | 16 MiB    | 31.6 M       | one 64-byte node per line, random single cycle: latency-bound           |
| `hashtable` | `log2_slots` (21) `ops` (1M) `seed` (1)           | 32 MiB    | 41.5 M       | random read-modify-write of 16-byte slots: dirty lines, writes          |
| `qsort`     | `n` (512K) `seed` (1)                             | 2 MiB     | 87.7 M       | quicksort of int32: sequential scans shrinking into the caches          |
| `gemv_int8` | `rows` `cols` (4096 4096) `passes` (1) `seed` (1) | 16 MiB    | 86.3 M       | int8 weights streamed once, x in L1: LLM-decode-like GEMV               |

With 4 copies the footprints are 4 times larger, against the shared 1 MiB L2.
On in-order scalar cores, `gemv_int8` and `qsort` are closer to compute-bound than on a real LLM accelerator;
`stream` gives the highest DRAM bandwidth demand.

```bash
make -C gem5/bench OUT=$PWD/third_party/bench CROSS=$PWD/third_party/riscv/bin/riscv64-unknown-linux-gnu- riscv native check check-riscv
```

## DRAMsim3 API compatibility

gem5 v26.0.0.0 `src/mem/dramsim3_wrapper.cc` calls `GetMemorySystem`, `GetTCK`, `GetQueueSize`, `GetBusBits`, `GetBurstLength`,
`RegisterCallbacks`, `WillAcceptTransaction`, `AddTransaction`, `ClockTick`, `PrintStats` and `ResetStats`;
it includes `DRAMsim3/src/dramsim3.h`.
This fork's `dramsim3.h` keeps all of them (it only adds methods), and `api_check.cc` compiles them as C++20 and runs them.

The accept rule did not fit the fork. Unpatched `src/mem/dramsim3.cc`:

```cpp
    bool can_accept = nbrOutstanding() < wrapper.queueSize();
    ...
        assert(wrapper.canAccept(pkt->getAddr(), pkt->isWrite()));
        wrapper.enqueue(pkt->getAddr(), pkt->isWrite());
```

and in `tick()`: `if (retryReq && nbrOutstanding() < wrapper.queueSize())`.
`nbrOutstanding()` counts a write only until its callback, which the fork sends one cycle after accepting it,
while the write stays in the write buffer until it is drained; `GetQueueSize()` is only a capacity hint.
Under write traffic gem5 would accept writes into a full write buffer:
an assertion failure in `gem5.opt`, a stop with an error from the fork's `AddTransaction()` in `gem5.fast`.
`api_check` measures it: sending 256 writes back to back, the original rule would have accepted a write into a full write buffer
in 1423 of 1679 DRAM cycles with `configs/LPDDR4_2133_x32.ini`, and in 1842 of 2098 cycles with the smoke-test config.

`patches/0001-*.patch` (19 lines added, 10 removed) makes `recvTimingReq()` ask `wrapper.canAccept(addr, is_write)`,
that is `WillAcceptTransaction()`, before accepting any read or write,
remembers the address and type of a refused request,
and lets `tick()` send the retry once `canAccept()` is true for it.

A second problem showed up in `build.sh --check`:
gem5 v26.0.0.0 does not compile its DRAMsim3 wrapper with GCC 13
(`src/mem/dramsim3_wrapper.hh:101: error: 'uint64_t' was not declared in this scope`),
because the header uses `uint64_t` and includes only `<functional>` and `<string>`.
`patches/0002-*.patch` adds `#include <cstdint>`.
This is a gem5 bug, independent of the fork.

A third problem showed up in the first M10 smoke test: a program run as `hello smoke` printed garbage instead of `smoke`.
`RiscvProcess::argsInit()` copies the 16 `AT_RANDOM` bytes right below the stack base,
but puts in the auxiliary vector the bottom of the argument strings instead of their address.
The startup code of the static glibc 2.44 binaries writes to the `AT_RANDOM` area,
so 16 bytes of the argument strings were overwritten
(with `argv one two`: `argv[2]` at `0x...f7e`, `argv[1]` at `0x...f82`, `AT_RANDOM` at `0x...f78`).
Every benchmark reads its sizes and seed from optional arguments (with defaults in the source); AI-gemv passes a different seed to each core, so without a fix it would have run with wrong arguments or stopped.
`patches/0003-*.patch` (3 lines) gives `AT_RANDOM` the address of the random bytes.
The same binaries print their arguments correctly under QEMU; this is a gem5 bug, independent of the fork.

Other points checked:

- Clock: gem5 ticks DRAMsim3 every `GetTCK()` ns, on its own event, only in timing mode.
- Config and output: `configFile` is the `.ini` path and `filePath` is DRAMsim3's output directory
  (gem5's description "Directory to prepend to file names" is wrong for DRAMsim3);
  `system_riscv.py` passes absolute paths and creates the directory, since DRAMsim3 falls back to `./` when it does not exist.
- Burst size: gem5 stops unless `bus_width * BL / 8` equals the 64-byte cache line.
- Statistics: gem5 calls `PrintStats()` at exit (`dramsim3.json`, `dramsim3.txt`) and `ResetStats()` on `m5.stats.reset()`.
- Syscalls: the static glibc 2.44 binaries use 14 syscalls (`qemu-riscv64 -strace`);
  gem5's RISC-V SE table implements all of them, including `riscv_hwprobe`, `getrandom`, `prlimit64` and `rseq` (answered with ENOSYS).

## Assumptions

- CPU clock 1 GHz for cores, caches and crossbars (no CVA6 frequency is implied).
- Cache latencies: L1 1 cycle tag, data and response; L2 8 cycles tag and data, 4 response.
  MSHRs: L1I 4, L1D 8, L2 32; 16 targets each; no prefetcher unless `--prefetcher stride`.
- ISA profile `RVA20S64` without extra extensions: RV64GC, so glibc's `riscv_hwprobe` sees no vector unit.

## Known issues and limits

- Smoke-test config (used only when `configs/LPDDR4_2133_x32.ini` is missing; that config now exists, 64-byte bursts, 1 GiB):
  `configs/LPDDR4_8Gb_x16_2400.ini` has `bus_width = 64`, a 128-byte burst, which gem5 rejects.
  `setup.sh smokecfg` writes a copy with `bus_width = 32` (two x16 devices in lockstep, as in the study config), everything else unchanged.
- DRAM clock rounding: gem5 schedules the next DRAMsim3 cycle at `curTick() + tCK * 1000` ps, truncated to whole ps:
  0.9375 ns becomes 937 ps, so DRAMsim3 runs 0.05 % fast relative to the cores. DRAMsim3's own statistics, in its cycles, are unaffected.
- With the patch, a waiting request is checked once per DRAM cycle and each refusal counts in `num_read_rejects` or `num_write_rejects`:
  under gem5 these counters approximate the DRAM cycles during which a request waited at the port, not the number of requests.
- One port: a refused request blocks the crossbar layer, so a write waiting for the write buffer also holds back reads behind it.
- `dramsim3_summary.json` is written by `dramsim3main` only; under gem5 use `dramsim3.json` (one channel: per-channel equals total).
- SE mode allocates physical pages on first touch from one pool, so the pages of the 4 processes interleave in physical memory.
- With `--max-insts` the run stops when the first core reaches the count; without it, cores whose program has ended stay idle until the last one ends.
- gem5 warns at start that profile `RVA20S64` has mandatory extensions it cannot report (`Ziccif`, `Za128rs`, ...): harmless in SE mode.
- The toolchain is very recent (GCC 16.1, glibc 2.44); if gem5 meets an unimplemented syscall, it stops with `syscall ... unimplemented`.

## Disk space

Measured after `setup.sh` and `build.sh --check`, under `third_party/`:

| Path                     | Size   | Note                                                                |
| ------------------------ | ------ | ------------------------------------------------------------------- |
| `riscv/`                 | 3.3 GB | toolchain (GCC, glibc sysroot, GDB, QEMU)                           |
| `downloads/`             | 680 MB | tarballs; may be deleted, `setup.sh` downloads them again           |
| `gem5/`                  | 872 MB | source 164 MB, DRAMsim3 copy 35 MB, `build/` 670 MB after `--check` |
| `venv/`, `src/`, `m4/`   | 81 MB  | SCons, m4 source and install                                        |
| `bench/`, `build/`, rest | 7 MB   | benchmark binaries, DRAMsim3 CMake build, checks, logs              |

In all about 4.9 GB; the full build adds an estimated 4 to 6 GB under `gem5/build/RISCV/`.
`/data` had 397 GB free.
