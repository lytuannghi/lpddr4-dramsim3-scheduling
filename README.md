# LPDDR4-2133 Scheduling & Address-Mapping Evaluation (DRAMsim3 + gem5)

[![CI](https://github.com/lytuannghi/lpddr4-dramsim3-scheduling/actions/workflows/ci.yml/badge.svg)](https://github.com/lytuannghi/lpddr4-dramsim3-scheduling/actions/workflows/ci.yml)

Cycle-accurate memory controller modeling, **Strict Head-of-Line (HoL) FCFS** scheduler implementation, address-mapping exploration, and **RISC-V 4-core closed-loop gem5** evaluation targeting **LPDDR4-2133 x32** (`1024 MiB`, 30-bit `[29:0]` physical address space) for AI inference (`Qwen2.5-0.5B` 24-layer decode) and CPU workloads.

Extended, verified, and consolidated by **Lý Tuấn Nghi** (`lytuannghi`). Built atop open-source **DRAMsim3** (`umd-memsys/DRAMsim3`) and **gem5 v26.0.0.0**, with companion microarchitecture notes referencing `jiayi-wang98/lpddr4_memory_controller`.

---

## Key Contributions & Verified Results

1. **DRAMsim3 Fixes & Strict HoL FCFS Scheduler ([`src/command_queue.cc`](https://github.com/lytuannghi/lpddr4-dramsim3-scheduling/blob/main/src/command_queue.cc#L192-L210)):**
   - Fixed 5 configuration/accounting edge cases in DRAMsim3 (including refresh/timing/stats handling and 30-bit `1024 MiB` channel sizing).
   - Implemented an **18-line Strict HoL FCFS** policy ([`GetHeadIfReady()`](https://github.com/lytuannghi/lpddr4-dramsim3-scheduling/blob/main/src/command_queue.cc#L200-L210), dispatched at [`command_queue.cc#L49`](https://github.com/lytuannghi/lpddr4-dramsim3-scheduling/blob/main/src/command_queue.cc#L49)), ensuring younger row hits never bypass an older command across banks (`PER_RANK` queue structure), validated alongside FR-FCFS.
   - Catch2 unit suite: **`458,849` assertions across `6` test cases — `All tests passed`**.
2. **Bandwidth Sanity Check (M2, LPDDR4-2133 x32, 8.5333 GB/s theoretical peak):**
   - Sequential read (`REF` off): **`8.5333 GB/s` (`100.00%` peak)**, row hit `98.44%`.
   - Sequential read (`REF` on): **`8.0005 GB/s` (`93.76%` peak)**, `9.248 pJ/bit`.
   - Random read (`REF` on): **`5.7835 GB/s` (`67.77%` peak)**, row hit `0.02%`.
3. **LLM Decode Trace (`Qwen2.5-0.5B`, 24-layer, ~663 MiB working set):**
   - **`REC16`** (`Open-page + XOR + FR-FCFS + REFpb + CQ=16`): **`8.4693 ± 0.0064 GB/s` (95% CI; `82.11 ms/token`, `97.76%` row hit)**.
   - Close-page `RoBaCo` baseline: **`2.3996 GB/s` (`289.79 ms/token`)** — a **3.53×** throughput speedup.
4. **Shared Memory Controller Contention (`MIX-ai0.5`: AI 50% + CPU 20%):**
   - **`REC16`** lowers CPU end-to-end p99 latency (`e2e_above_p99`) by **`−22.5%`**: **`3.89 µs`** (`3892.19 ns`) vs. **`5.02 µs`** (`5024.06 ns`) on `REF`.
5. **Closed-Loop RISC-V 4-Core gem5 v26.0.0.0 Evaluation (`76 / 76` OK cases in `results/gem5_closed_loop_results.csv`):**
   - Trace-to-gem5 ranking correlation (`CPU-mix` e2e p99 vs. makespan): **`O3CPU + Prefetcher` Spearman `ρ = 0.8500` (`p = 0.0037`)** vs. `MinorCPU` `ρ = 0.6099` (`p = 0.0269`; `AI-gemv` `MinorCPU` `ρ = 0.1981`).
   - **`XOR1 [18:16]`** bank-hash mapping cuts `CPU-mix` kernel cycles by **`−8.9%`** on `hashtable` (`173.554M` vs. `190.410M`) and **`−12.2%`** on `stream` (`87.683M` vs. `99.814M`).
   - **Adaptive Row Idle Timeout (`T = 400` cycles, `O3CPU + Prefetcher`):** speeds up `CPU-mix` makespan by **`−5.71%`** (`493.312 ms` vs. `523.160 ms`) while keeping `AI-gemv` nearly flat (**`+0.33%`**, `52.049 ms` vs. `51.876 ms`).

---

## Selected Visualizations

| 30-bit Address Mapping | Qwen2.5-0.5B Performance | Shared MC p99 Latency |
| :---: | :---: | :---: |
| ![30-bit Address Mapping](docs/figures/fig00_addr_30bit.png) | ![Qwen2.5-0.5B](docs/figures/fig04_m12_qwen_real.png) | ![Shared MC](docs/figures/fig09_m12_shared_mc.png) |

| gem5 Minor vs O3+PF | Spearman Rank Correlation | XOR1 & DMA Analysis |
| :---: | :---: | :---: |
| ![Minor vs O3+PF](docs/figures/fig10_gem5_minor_vs_o3pf.png) | ![Spearman](docs/figures/fig11_gem5_spearman.png) | ![XOR1](docs/figures/fig08b_m12_dma_xor1.png) |

---

## Repository Structure

```text
lpddr4-dramsim3-scheduling/
├── README.md
├── docs/
│   ├── ARCHITECTURE_AND_EXPERIMENTS.md  # Methodology, 30-bit map, FCFS diff, full tables
│   ├── LPDDR4_MC_SPEC_AUDIT.md          # RTL/protocol microarchitecture audit notes
│   ├── UPSTREAM_DRAMSIM3_README.md      # Original DRAMsim3 documentation (MIT)
│   └── figures/                         # Result plots, terminal captures & MC diagrams
├── src/                                 # DRAMsim3 C++ core (incl. Strict HoL FCFS in command_queue.cc)
├── configs/                             # Upstream DRAM INI configs
├── tests/                               # Catch2 unit tests & Python regression suite
├── scripts/                             # Upstream plotting/batch utilities
├── experiments/
│   ├── lpddr4_scheduling/               # LPDDR4-2133 x32 configs, gem5 bench/patches, matrices
│   └── closed_loop_gem5/                # Closed-loop gem5 & trace sweep scripts, matrices, results
└── results/
    ├── gem5_closed_loop_results.csv     # 76 verified RISC-V 4-core gem5 runs (all OK)
    ├── xor1_mapping_comparison.csv      # Re-run XOR1 hashtable/stream cycle comparison
    └── lpddr4_extra_results.csv         # Additional MinorCPU mapping/FCFS sweep (6 OK)
```

---

## Build & Unit Test

```bash
mkdir -p build && cd build
cmake ..
make -j$(nproc)
./dramsim3test
```
Expected unit test summary:
```text
All tests passed (458849 assertions in 6 test cases)
```

---

## Methodology Notes & Transparency

- **Omitted Workloads:** DynamoRIO-captured desktop CPU traces (planned under M8) were omitted from the final matrix because full trace binaries are too large and environment-specific for reproducible distribution; they were replaced by synthetic L2 conflict workloads and closed-loop RISC-V `gem5` runs (`76` verified cases).
- **Large Artifacts Excluded:** Raw multi-gigabyte trace files (`*.trace`), compiled `gem5` binaries, and `.git` history are excluded from this repository. Reproduction scripts and matrices are preserved under `experiments/`.
- **Upstream Credits:**
  - `umd-memsys/DRAMsim3` (MIT License, preserved in `LICENSE`).
  - `gem5` v26.0.0.0 full-system / SE RISC-V simulation framework.
  - `jiayi-wang98/lpddr4_memory_controller` (referenced in `docs/LPDDR4_MC_SPEC_AUDIT.md`).
