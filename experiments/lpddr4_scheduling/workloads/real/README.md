# M8 real-program CPU traces

DRAMsim3 traces of the DRAM traffic of real, memory-intensive CPU programs,
used in milestone M8 to check whether the conclusions drawn from the synthetic
CPU traces (DESIGN.md 5.4) hold for real workloads.
Target memory: one LPDDR4-2133 x32 channel, 1 GiB, 64-byte requests,
DRAM clock 1066.67 MHz (tCK 0.9375 ns).

The traces are not committed (DESIGN.md 3):
`params/real_traces.json` records how each one was made and its SHA-256,
and the scripts here regenerate them.

## Files

| File                      | Purpose                                                                    |
| ------------------------- | -------------------------------------------------------------------------- |
| `setup.sh`                | Downloads the pinned DynamoRIO release and sources, checks SHA-256, builds |
| `Makefile`                | Builds the tools and benchmarks into `third_party/m08_real/build`          |
| `capture.sh`              | Calibration, capture, cache filter, `params/real_traces.json`              |
| `refdump_tool.cpp`        | drmemtrace external analysis tool that writes the data-reference stream    |
| `cache_filter.cc`         | Cache model, page allocator and timing: reference stream to DRAM trace     |
| `filter_selftest.py`      | Self-test of the cache filter (`make test`)                                |
| `sort_array.cc`           | The sort workload: `std::sort` of 2^25 random 64-bit keys                  |
| `params/real_traces.json` | Per trace: program, arguments, window, cache, seed, counts, MPKI, SHA-256  |

## Usage

```bash
cd experiments/lpddr4_scheduling/workloads/real
./setup.sh                 # download, verify, build, self-test
./capture.sh all           # capture, filter and params for the five traces
./capture.sh all gap_pr    # or for one trace
./capture.sh calibrate     # repeat the instruction counts behind the windows
```

Every build, capture and filter runs through the study's limiter
(`scripts/resources.py --task dynamorio`), one program at a time.
Outputs (git-ignored) are in `runs/m08_real/`:

| Path                           | Content                                                 |
| ------------------------------ | ------------------------------------------------------- |
| `traces/<w>.trace`             | The DRAM trace: `0x<address> READ\|WRITE <cycle>`       |
| `<w>/refs.bin.zst`             | Recorded data-reference stream (zstd), for re-filtering |
| `<w>/refs_meta.json`           | Instruction and reference counts of the capture         |
| `<w>/filter_stats.json`        | Cache-filter statistics                                 |
| `<w>/drrun.log`, `program.out` | Logs of the traced run                                  |
| `calib/<w>.txt`                | Instruction counts of the calibration runs              |
| `pilot/<w>/`                   | Statistics of the pilot captures that set the windows   |
| `verify/`                      | `dramsim3main` outputs of the trace check               |

## Method

### Recording the references

- DynamoRIO 11.3.0 (release `release_11.3.0-1`, January 2025, the latest official release),
  binary package, no root.
  It runs on this host (Linux 7.0.0-38, Ubuntu 24.04, glibc 2.39, Intel Core i9-14900):
  `drrun`, the `inscount` sample and drmemtrace in online mode all work, so no newer build was needed.
- drmemtrace (`drrun -t drcachesim`) runs in online mode:
  the tracer in the traced process sends its records through a named pipe
  (a unique `-ipc_name` per run) to an analysis tool in the launcher.
  The tool is `refdump` (`refdump_tool.cpp`), loaded as an external tool through `tools/refdump.drcachesim`.
  It writes one 16-byte record per data reference (virtual address, size, read, write or prefetch,
  index of the instruction), compressed with zstd (about 2.3 bytes per reference).
  Online mode with this compact stream avoids the offline raw files and the `drraw2trace` conversion
  of the full instruction stream, which would be several GB per program.
- The window: `-trace_after_instrs SKIP` runs the first SKIP instructions with an instruction counter only,
  then `refdump` keeps WARMUP + WINDOW instructions and `-exit_after_tracing` stops the process.
- Every instruction record counts as one instruction.
  The capture fails if the window is not reached or if records of more than one thread appear;
  all programs are single-threaded (gapbs and STREAM are built without OpenMP, xz runs with `-T1`).
- Instruction fetches are not recorded: the instruction cache is not modelled and its misses are ignored.

### glibc string functions

glibc 2.39 on this CPU (ERMS and FSRM) copies and clears large blocks with `rep movsb`/`rep stosb`
and very large ones with non-temporal stores.
drmemtrace expands a rep-string instruction into one instruction per iteration (per byte for `rep movsb`):
a measured 8 MiB `memcpy` became 8.4 million one-byte "instructions",
which makes the instruction count depend on the tool (`inscount` counts the instruction once)
and turns the CPI-1 timing into 1 byte per ns.
The cache model also has no non-temporal path.
`capture.sh` therefore sets, for the calibration and the capture alike:

```bash
GLIBC_TUNABLES=glibc.cpu.hwcaps=-ERMS,-FSRM:glibc.cpu.x86_rep_movsb_threshold=1099511627776:glibc.cpu.x86_rep_stosb_threshold=1099511627776:glibc.cpu.x86_non_temporal_threshold=1099511627776
```

glibc then uses its AVX2 vector loops for every size.
With this setting `inscount` and drmemtrace agree within 0.003 % on whole runs
(STREAM 134 371 845 against 134 369 888 instructions, `sort_array 20` 196 316 328 against 196 318 218,
`gapbs_bfs -g 12 -n 2` 49 962 716 against 49 964 143),
and no window contains a rep-string iteration.

### Programs

| Trace     | Program (pinned source)                                                        | Arguments          | Behaviour                                                 |
| --------- | ------------------------------------------------------------------------------ | ------------------ | --------------------------------------------------------- |
| `stream`  | STREAM 5.10, `stream.c` from cs.virginia.edu, 2^20 doubles per array, 10 times | none               | Sequential, three 8 MiB arrays, saturating                |
| `gap_bfs` | GAP benchmark suite v1.5 (`b5e3e19c`) `bfs`, serial                            | `-g 21 -n 16`      | Irregular, direction-optimizing BFS on a Kronecker graph  |
| `gap_pr`  | GAP benchmark suite v1.5 (`b5e3e19c`) `pr`, serial                             | `-g 21 -n 2`       | Irregular gathers (pull PageRank), almost read-only       |
| `xz`      | xz-utils 5.8.1, static liblzma                                                 | `-6 -T1 -c enwik8` | Compression: match finder over an 8 MiB dictionary, mixed |
| `sort`    | `sort_array.cc`: libstdc++ `std::sort` of 2^25 splitmix64 keys (256 MiB)       | `25 1`             | Partitioning: sequential streams, half writes, bursty     |

The Kronecker graph has 2^21 vertices and 31.8 million undirected edges (degree 16, Graph500 parameters,
vertex IDs permuted, fixed generator seed), 256 MiB of adjacency.
`enwik8` is the first 10^8 bytes of an English Wikipedia dump (Hutter prize corpus).
All programs are built with gcc 13.3 `-O2` (gapbs without its default `-O3`).
In STREAM, gcc turns the Copy kernel into a `memcpy` call and the zeroing of `c` into `memset`;
they run as glibc's AVX2 loops (see above), the other three kernels as SSE2 loops.

### Windows

The instruction counts come from `capture.sh calibrate`
(the `inscount` sample on variants of each run, `runs/m08_real/calib/`),
and the window lengths from pilot captures (filtered and binned per 10 million instructions).
Every window has a warm-up of 20 million traced instructions before it:
the caches and the page table are warmed, no request is written,
and L2 is full (16 384 valid lines) at the start of every window.

| Trace     | Skip           | Warm-up    | Window      | Where the window is                                                 |
| --------- | -------------- | ---------- | ----------- | ------------------------------------------------------------------- |
| `stream`  | 30 000 000     | 20 000 000 | 10 748 970  | One repetition of the four kernels, in the middle of the timed loop |
| `gap_bfs` | 38 180 900 000 | 20 000 000 | 145 470 000 | The third BFS trial; the warm-up is the end of the second           |
| `gap_pr`  | 38 000 000 000 | 20 000 000 | 20 000 000  | 7 % into the first PageRank trial (steady state)                    |
| `xz`      | 16 000 000 000 | 20 000 000 | 250 000 000 | After about 9.1 MiB of input: the 8 MiB dictionary is full          |
| `sort`    | 2 750 000 000  | 20 000 000 | 200 000 000 | About 31 % into the sort: partitions of many sizes                  |

How the numbers were found.
The windows were set from a first calibration run without `env -i` and `setarch -R`
(`runs/m08_real/calib_first/`, see [Reproducibility](#reproducibility)),
which counted about 44 000 more instructions in every run (start-up) and the same differences,
so the windows sit about 44 000 instructions later in the programs than intended.
The figures below are from the final calibration (`runs/m08_real/calib/`), which matches the captures.

- `stream`: 134 327 084 instructions with 10 repetitions, 145 076 040 with 11,
  so one repetition (Copy, Scale, Add, Triad) is 10 748 956 instructions (10 748 970 in the first calibration)
  and initialisation plus validation take 26.8 million:
  the window (50 to 60.7 million) lies between the 3rd and the 7th repetition.
  A window of exactly one repetition holds each kernel once, wherever it starts;
  it gives 1.82 million requests (14 per 8 elements: 2^20 x 14 / 8 = 1.835 million expected).
- `gap_bfs`: graph generation and build take 37 883 401 335 instructions (`-n 0`);
  the trials take 180.1, 137.4, 145.5 and 129.3 million.
  The window covers the third trial (`-n 2` count 38 200 858 650, trial length 145 470 665),
  starting and ending about 41 000 instructions late;
  a pilot of 460 million instructions gave 2.8, 4.2 and 3.1 million requests for trials 1 (from 20 million in), 2 and 3,
  so one whole trial is the smallest representative window.
- `gap_pr`: the same build takes 37 883 405 257 instructions and one trial 1 887 134 831.
  A pilot of 100 million instructions from the window start was homogeneous
  (1.17 to 1.22 million requests per 10 million instructions),
  so 20 million instructions (2.4 million requests) represent the iterations.
- `xz`: compressing the first 8 MiB of enwik8 takes 14.02 G instructions and 16 MiB 28.93 G,
  1.86 G per MiB after the dictionary has filled.
  A pilot of 600 million instructions from the window start was steady
  (38 to 97 thousand requests per 10 million instructions, 8.2 per 1000 on average),
  so 250 million instructions give about 2 million requests.
- `sort`: initialisation with the checksum loop (`sort_array 25 1 0`) takes 0.889 G instructions,
  the whole run 7.446 G, so the sort takes about 6.6 G.
  A pilot at the start of the sort showed the top-level partition:
  two converging sequential streams at 0.40 million requests per 10 million instructions for the first 120 million,
  then far fewer once partitions fit in L2.
  A window that late (from instruction 2.77 G, about 2 G into the sort) mixes partitions of many sizes,
  like the sort as a whole (about 10 requests per 1000 instructions on average),
  instead of only the streaming phase.

### Cache filter

`cache_filter.cc` (C++11, no dependencies) reads the reference stream and models one core's private caches:

| Parameter    | Value (option)                                          |
| ------------ | ------------------------------------------------------- |
| L1D          | 32 KiB, 8-way, 64-byte lines (`--l1-size`, `--l1-ways`) |
| L2           | 1 MiB, 16-way, 64-byte lines (`--l2-size`, `--l2-ways`) |
| Replacement  | True LRU (per-line last-use stamp)                      |
| Write policy | Write-back, write-allocate, both levels                 |
| Inclusion    | Non-inclusive: an L2 eviction does not invalidate L1    |

- A reference that misses L1 looks up L2.
  An L2 miss is a DRAM `READ` of the 64-byte line, which fills L2 and L1
  (stores also fetch the line: read for ownership).
- A dirty L1 victim is written into L2 (allocated without a DRAM read, the whole line is written).
  A dirty L2 victim is a DRAM `WRITE` of that line.
- A reference that crosses a line boundary touches every line it covers.
  Software prefetches are treated as loads (none occurred in the windows).
- LLC MPKI is L2 demand misses (= DRAM reads) per 1000 window instructions.
  Dirty lines still in the caches at the end of the window are not written.
- `make test` (`filter_selftest.py`) checks the miss counts of read and write sweeps,
  write-back conservation, LRU order, line crossing, the page allocator and the cycle stamps.

### Physical pages

Virtual 4 KiB pages get physical frames inside the 1 GiB memory (`--page`, `--mem`)
from a seeded random permutation of all 262 144 frames:
the first touch of a page (during warm-up or window) takes the next frame of the permutation,
like an allocator that hands out random free frames.
The offset inside the page is kept, so the locality inside a 4 KiB page is real,
and every address is below 2^30.
The permutation uses `mt19937_64` and an explicit unbiased Fisher-Yates shuffle,
so it is the same with every C++11 library.
Each trace has its own seed (1 to 5, `params/real_traces.json`).

### Timing

An open-loop trace cannot react to memory latency.
Each request gets the cycle of the instruction that caused it,
assuming a 1 GHz core with CPI 1 for every instruction:
instruction `i` of the window (counted from the end of the warm-up) issues at `i` ns,
so its requests are stamped with DRAM cycle `floor(i * 1000 / 937.5)`.
A `READ` and the `WRITE` of the victim it evicts get the same cycle, the `READ` first.
The closed-loop check (requests delayed by memory latency) is done separately with gem5 (M10).

## Results

Five traces, all addresses below 2^30, 64-byte aligned, cycles non-decreasing
(the full records with SHA-256 are in `params/real_traces.json`):

| Trace     | Requests  | Reads     | Writes  | Reads % | LLC MPKI | Requests / 1000 instr | Offered GB/s | Pages touched (MiB) | DRAM lines (MiB) |
| --------- | --------- | --------- | ------- | ------- | -------- | --------------------- | ------------ | ------------------- | ---------------- |
| `stream`  | 1 819 072 | 1 294 640 | 524 432 | 71.2    | 120.4    | 169.2                 | 10.83        | 24.0                | 24.0             |
| `gap_bfs` | 3 056 209 | 2 613 175 | 443 034 | 85.5    | 18.0     | 21.0                  | 1.34         | 203.0               | 59.8             |
| `gap_pr`  | 2 367 321 | 2 352 727 | 14 594  | 99.4    | 117.6    | 118.4                 | 7.58         | 22.4                | 22.2             |
| `xz`      | 2 006 320 | 1 218 824 | 787 496 | 60.8    | 4.9      | 8.0                   | 0.51         | 88.0                | 26.3             |
| `sort`    | 2 019 511 | 1 021 505 | 998 006 | 50.6    | 5.1      | 10.1                  | 0.65         | 18.3                | 18.5             |

"Offered GB/s" is requests x 64 B over the window length at 1 ns per instruction (peak 8.53 GB/s);
the bursty traces (`gap_bfs`, `sort`) are several times higher inside their bursts.
"Pages touched" is the CPU footprint inside the window, "DRAM lines" the distinct lines requested.

The L2 set index (physical bits 6 to 15) contains the bank bits of the study's default mapping
(RoBaCo, bits 12 to 14),
so a dirty victim always goes to the same bank as the read that evicts it, in another row.
This read/write-back bank conflict is a property of real physically indexed caches,
and the XOR bank mapping of M4 is the usual remedy.

### Check with the simulator

`dramsim3main` (Makefile build of HEAD `bfacc7e` in a scratch copy, run under the limiter),
`-c 0 -t <trace>`, with the requested config and with the study's 1 GiB config:

| Trace     | `LPDDR4_8Gb_x16_2400.ini` (repo) | `LPDDR4_2133_x32.ini` (study) | Bandwidth (2133 x32) | Row hit / conflict (2133 x32) |
| --------- | -------------------------------- | ----------------------------- | -------------------- | ----------------------------- |
| `stream`  | exit 2, 19 s                     | exit 0, 19 s                  | 6.79 GB/s (79.5 %)   | 91.6 % / 7.2 %                |
| `gap_bfs` | exit 2, 78 s                     | exit 0, 43 s                  | 1.34 GB/s (15.8 %)   | 61.2 % / 33.7 %               |
| `gap_pr`  | exit 2, 47 s                     | exit 0, 37 s                  | 6.72 GB/s (78.8 %)   | 25.5 % / 73.2 %               |
| `xz`      | exit 2, 118 s                    | exit 0, 60 s                  | 0.51 GB/s (6.0 %)    | 4.8 % / 77.8 %                |
| `sort`    | exit 2, 91 s                     | exit 0, 46 s                  | 0.65 GB/s (7.6 %)    | 41.8 % / 56.7 %               |

The trace check passed for every trace with both configs (valid lines, addresses in range, cycles non-decreasing).
Exit code 2 with `LPDDR4_8Gb_x16_2400.ini` is only the warning "trace has unaligned addresses":
that config is a 64-bit channel with 128-byte requests, and the traces are made of 64-byte lines.

### Reproducibility

Captures run without address-space randomisation (`setarch -R`) and with a fixed environment (`env -i`),
so the program's stack and heap sit at the same virtual addresses every time.
Two captures of `gap_pr` gave the same SHA-256.
STREAM busy-waits on the clock while it calibrates its timer,
so the instruction count before its window varies by about 1000 between runs (measured with `inscount`)
and two captures differed by one request out of 1.8 million.
With address randomisation (the first captures), `xz` differed by 157 requests out of 2 million (stack addresses).

## Time and disk

Measured on the shared host at a load of 30 to 40 on 32 cores, every job at nice 19 with 2 cores:

| Step                                | Time                                         | Disk                                                                       |
| ----------------------------------- | -------------------------------------------- | -------------------------------------------------------------------------- |
| `setup.sh` downloads                | 1 min                                        | 447 MB in `third_party/m08_real/dl`                                        |
| `setup.sh` unpack, build, self-test | 8 min from scratch (1 min when all is there) | 1.7 GB in `third_party/dynamorio-11.3.0`, 115 MB in `third_party/m08_real` |
| `capture.sh calibrate`              | 4 min (14 `inscount` runs)                   | negligible                                                                 |
| Captures (skip + trace)             | 8 s to 2 min per trace, 6 min in all         | 649 MB of zstd reference streams                                           |
| Cache filter                        | 4 s to 1 min per trace                       | 271 MB of traces                                                           |
| `dramsim3main` check                | 20 s to 2 min per trace and config           | 4 MB                                                                       |

Skipping is fast (drmemtrace counts instructions at 1 to 3 G per second),
tracing runs at 2 to 4 million instructions per second.
The reference streams can be deleted once the traces are final;
they only serve to re-filter with other cache, page or timing parameters without capturing again.

## Assumptions and limits

- Open loop: the request times assume CPI 1 whatever the memory does.
  `stream` and `gap_pr` offer more than the 8.53 GB/s peak (10.8 and 7.6 GB/s on average),
  so in the simulator the trace waits for buffer space and the run is DRAM-bound;
  a real core would stall instead and the request order inside the stall would differ.
  The closed-loop comparison is M10 (gem5).
- One core, private caches, no L3, no hardware prefetcher (demand misses and write-backs only),
  no instruction-cache misses, no TLB or page-walk traffic, no other process.
- Random 4 KiB frames, no transparent huge pages:
  consecutive virtual pages land in unrelated rows and banks,
  which lowers the row-hit rate of streaming traces against a 2 MiB-page allocation.
- The traced code depends on the host: glibc picks its AVX2 string functions for this CPU,
  and the `GLIBC_TUNABLES` setting above replaces `rep movsb`/`stosb` and non-temporal stores by vector loops.
- Windows are a few hundred million instructions at most (0.1 to 0.2 s of native run time);
  the pilots show that each is steady or, for `gap_bfs`, a whole trial,
  but phases outside the windows (graph build, start of the sort, end of the compression) are not represented.
- Dirty lines left in the caches at the end of a window are not written back.
