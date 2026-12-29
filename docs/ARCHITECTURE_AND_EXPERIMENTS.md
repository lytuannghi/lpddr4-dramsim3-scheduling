# Architecture, Scheduling Policy & Experiment Results

## 1. Memory Configuration (`LPDDR4-2133 x32`)

- **Channel Capacity:** `1024 MiB` (`8 Gb` effective per channel), **30-bit physical byte address `[29:0]`**.
- **Peak Bandwidth:** `2133 MT/s × 4 bytes = 8.5333 GB/s` (per 32-bit channel).
- **Row Buffer & Queue Policies Compared:** `OPEN_PAGE` vs. `CLOSE_PAGE`, `FRFCFS` vs. strict `FCFS`, `RANK_LEVEL_STAGGERED` vs. `PER_BANK` refresh (`REFpb`), `CQ = 8/16/32`, and row-idle timeout `T ∈ {50, 100, 200, 400, 800}` cycles.
- **Address Mappings:** `RoBaCo` (baseline), `RoCoBa`, `BaRoCo`, `RoBaCo-XOR`, and **`XOR1 [18:16]`** (shifted bank-XOR hash).

![DRAM MC Flow](figures/fig00_dram_mc_flow.png)

## 2. Strict Head-of-Line FCFS (`src/command_queue.cc`)

Standard DRAMsim3 defaults to `FRFCFS` (first-ready first-come-first-served), allowing younger row hits to bypass older queued requests. To establish a clean, strict ordering baseline:

- Added member `fcfs_ = (config.scheduler == "FCFS")` in `CommandQueue`.
- Added `CommandQueue::GetHeadIfReady(const CMDQueue& queue)` (~18 lines), evaluating **only the oldest command at the head of the queue**.
- Younger row hits never bypass the head, and the head's `PRECHARGE` issues immediately when ready without `ArbitratePrecharge()` holding it for younger hits.
- Paired with `queue_structure = PER_RANK`, this enforces strict cross-bank FCFS ordering across the rank.

## 3. Bandwidth Sanity Check (M2)

| Case | BW (GB/s) | Bus Util (%) | Row Hit (%) | DRAM Avg / p99 (ns) | Energy (pJ/bit) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `seq_read_norefresh` | **8.5333** | **100.00%** | 98.44% | 396.6 / 685.3 | 8.708 |
| `seq_read` | **8.0005** | 93.76% | 97.98% | 424.7 / 899.1 | 9.248 |
| `seq_write` | 7.9941 | 93.68% | 97.98% | — | 8.721 |
| `seq_mixed30` | 7.6579 | 89.74% | 97.83% | 580.1 / 1275.0 | 9.200 |
| `rand_read_norefresh` | 6.1774 | 72.39% | 0.02% | 840.1 / 2657.5 | 19.740 |
| `rand_read` | 5.7835 | 67.77% | 0.02% | 895.8 / 2853.7 | 20.472 |
| `seq_read_light` | 0.6827 | 8.00% | 96.08% | 34.0 / 209.1 | 32.387 |
| `rand_read_light` | 0.6827 | 8.00% | 0.00% | 71.0 / 282.8 | 42.591 |

## 4. `Qwen2.5-0.5B` 24-Layer Decode (`~663 MiB` working set)

| Configuration | BW Mean (GB/s) | Std | 95% CI | Runtime (ms) | Row Hit (%) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`REC16`** (`Open+XOR+FRFCFS+REFpb+CQ16`) | **8.4693** | 0.0007 | 0.0064 | **82.11** | 97.76% |
| `REC32` (`Open+XOR+FRFCFS+REFpb+CQ32`) | 8.4746 | 0.0003 | — | 82.06 | 97.52% |
| `OPEN_PAGE / RoCoBa / FRFCFS` | 7.9857 | 0.0000 | — | 87.08 | 83.71% |
| `OPEN_PAGE / RoBaCo / FRFCFS` | 7.9799 | 0.0006 | — | 87.14 | 97.79% |
| `OPEN_PAGE / RoBaCo-XOR / FRFCFS` | 7.9742 | 0.0002 | — | 87.20 | 97.80% |
| `OPEN_PAGE / BaRoCo / FRFCFS` | 7.7870 | 0.0001 | — | 89.30 | 98.10% |
| `CLOSE_PAGE / RoCoBa / FRFCFS` | 5.8090 | 0.0000 | — | 119.71 | 0.00% |
| `CLOSE_PAGE / RoBaCo / FRFCFS` | 2.3996 | 0.0046 | 0.0413 | 289.79 | 0.00% |
| `CLOSE_PAGE / RoBaCo-XOR / FRFCFS` | 2.3509 | 0.0012 | 0.0108 | 295.80 | 0.00% |
| `CLOSE_PAGE / BaRoCo / FRFCFS` | 1.3957 | 0.0000 | — | 498.23 | 0.00% |

## 5. Shared Memory Controller Contention (`MIX-ai0.5`: AI 50% + CPU 20%)

| Config | Total BW (GB/s) | Combined `e2e_p99` (ns) | CPU `e2e_above_p99` (ns) | Delta vs `REF` |
| :--- | :---: | :---: | :---: | :---: |
| `REF` | 5.9621 | 4744.06 | **5024.06** (`5.02 µs`) | — |
| **`REC16`** | 5.9621 | **3484.38** | **3892.19** (`3.89 µs`) | **−22.5%** |
| `REC16_FCFS` | 5.9621 | 4874.69 | 5269.38 (`5.27 µs`) | +4.9% |

## 6. Closed-Loop `gem5 v26.0.0.0` (RISC-V 4-Core, `76` OK Cases)

Key `O3CPU + Prefetcher` results from [`results/gem5_closed_loop_results.csv`](../results/gem5_closed_loop_results.csv):

| Config | `AI-gemv` Makespan (ms) | Delta vs `REF` | `CPU-mix` Makespan (ms) | Delta vs `REF` |
| :--- | :---: | :---: | :---: | :---: |
| `REF` (`Open / RoBaCo / FRFCFS`) | 51.876 | — | 523.160 | — |
| **`REC16`** | **50.892** | **−1.90%** | 502.757 | −3.90% |
| **`T400`** (Row-idle timeout 400 cyc) | 52.049 | **+0.33%** | **493.312** | **−5.71%** |
| `XOR1` (`[18:16]` bank hash) | 52.818 | +1.82% | 514.119 | −1.73% |
| `CLOSE` (`RoBaCo / FRFCFS`) | 72.203 | +39.18% | 528.769 | +1.07% |

### `XOR1 [18:16]` Kernel-Level Cycle Comparison (`results/xor1_mapping_comparison.csv`)
- `hashtable`: **`173.554M`** (`XOR1`) vs. `178.683M` (`XOR`) vs. `190.410M` (`REF`) → **`−8.9%`** vs. `REF`.
- `stream`: **`87.683M`** (`XOR1`) vs. `88.909M` (`XOR`) vs. `99.814M` (`REF`) → **`−12.2%`** vs. `REF`.

### Trace-to-gem5 Spearman Rank Correlation
- `CPU-mix` (`O3CPU + Prefetcher`, `n = 9`): **`ρ = 0.8500` (`p = 0.0037`)**.
- `AI-gemv` (`O3CPU + Prefetcher`, `n = 9`): `ρ = 0.6193` (`p = 0.0754`).
- `CPU-mix` (`MinorCPU`, `n = 13`): `ρ = 0.6099` (`p = 0.0269`).
- `AI-gemv` (`MinorCPU`, `n = 13`): `ρ = 0.1981` (`p = 0.5165`).
