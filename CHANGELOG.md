# Changelog

All notable changes to this fork of DRAMsim3 are listed here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

Review of the memory controller, the trace reader and the statistics.
Every change was measured before it was made;
the regression tests are in `tests/regression/`.

### Fixed

- **Deadlock in the write drain.**
  When the write at the head of a drain waited for an older read of the same address,
  the controller stopped the drain without sending anything.
  With a full write buffer the drain restarted every cycle and the read was never sent, so the run hung.
  Now one read is sent in that cycle.
  Without such a conflict the behavior is unchanged, bit for bit.
  With a conflict the read is sent in that cycle even when the original would have recovered on its own,
  so a run that contains such conflicts can differ slightly from the original.
  On 200 random read-modify-write traces, the original controller hung on 199 and the new one on none.
- **Writes never reaching DRAM at the end of a trace.**
  Eight buffered writes or fewer were acknowledged to the CPU but never written,
  because no drain condition picked them up.
  See `write_drain_when_idle` below.
- **Trace reader.**
  - The last line was read twice when the file ended with a newline (one extra READ).
  - The last line was dropped when the file did not end with a newline.
  - A malformed line made the old reader send the previous request every cycle.
  - A line with a missing field took the first field of the next line as its cycle.
  - Any operation other than `WRITE`, `write`, `P_MEM_WR` or `BOFF` became a READ, so a misspelled `WRITE` turned into a read.
- READ with auto-precharge to ACTIVATE of the same bank was one data burst too long (`AL + burst + tRTP + tRP`).
  JESD79-3, JESD79-4 and JESD209-4 give AL + tRTP + tRP (LPDDR4: nRTP + tRPpb).
  Only `row_buf_policy = CLOSE_PAGE` is affected.
  The delay was 8 cycles too long on LPDDR4, but it limits the next ACTIVATE only when the READ comes late after its own ACTIVATE (tRC usually dominates):
  measured on LPDDR4-2133, 0 % on reads alone and up to +1.7 % bandwidth with 30 % writes.
- With `enable_self_refresh = true`, a rank entered self-refresh at most once:
  the flag that tells the controller a rank has no queued command was cleared by the first command and never set again.
  It is now updated whenever a READ or WRITE leaves the command queues (test `ctrl-self_refresh_reentry`).
- With `enable_self_refresh = true`, a request that arrived shortly after its rank entered self-refresh stopped the run with "Unknown type!" (exit 1):
  when the SREF_EXIT of the command queue was not ready yet (tCKESR), the controller asked for SREF_EXIT itself, and a bank in self-refresh rejected that command.
  The previous fix made this reachable, since ranks now enter self-refresh more than once.
  A bank in self-refresh now accepts SREF_EXIT, and a rank no longer enters self-refresh while one of its refreshes is still queued
  (its banks could not take that REFRESH).
  Runs without self-refresh are unchanged, byte for byte (test `ctrl-self_refresh_wakeup`).
- Per-bank refresh (`refresh_policy = BANK_LEVEL_STAGGERED`) had wrong timing:
  the constraints after a REFRESH_BANK were declared in the rank table, which is not applied to that command,
  so the refreshed bank could be activated at once;
  the next REFRESH_BANK of another bank waited tREFI instead of tRFCpb,
  an ACTIVATE of another bank waited tRFC (all-bank) instead of tRRD,
  and an ACTIVATE delayed a REFRESH_BANK of another bank by tRC instead of tRRD.
  The refreshes piled up and the banks waiting for them stalled:
  on LPDDR4-2133, sequential reads reached 1.45 GB/s with per-bank refresh against 8.00 GB/s with rank refresh,
  and halving tREFI doubled the bandwidth.
  The table now follows JESD209-4 table 23 (tests `ctrl-bank_refresh` and `test_timing.cc`).
  Rank-level refresh is unchanged, byte for byte.
- `num_write_buf_hits` was always 0.
  Reads served from the write buffer are now counted.
- `write_buf_size` had no effect.
  The write buffer always had `trans_queue_size` entries.
- `AddTransaction()` on a full buffer.
  It relied on `assert()`, so a release build dropped the request and the frontend waited forever for its callback.
  It now stops with an error message.
- Descriptions of `num_reads_done`, `num_writes_done`, `average_bandwidth` and `total_energy` in the text output.
- `CommandQueue::QueueEmpty()` copied every queue on each call.
- `CMakeLists.txt` requires CMake 3.5, because CMake 4 rejects the old minimum of 3.0.
- `dramsim3main -h` printed `../build/dramsim3main` in its examples.
- README pointed to `scripts/plot_stats` instead of `scripts/plot_stats.py`.
- Scripts that did not run with Python 3:
  - `scripts/batch_run.py` used options of an older `dramsim3main` and a module missing from the repo.
    It is rewritten: parallel runs, `--set section.key=value` overrides, and a `summary.csv` built from the run summaries.
  - `scripts/final_PowerTemperature_map.py` is ported to Python 3, reads the current thermal output files
    (`<output_prefix>final_temp.csv`, `bank_pos.csv`), and titles the temperature map correctly.
  - `parse_config.sub_options()` wrote the config to a binary temporary file.
- Found by the final review:
  - Write drains were counted once per cycle while a write-after-read conflict blocked the drain;
    a drain is now counted once, when it sends its first write.
  - Queue occupancy was sampled after the scheduler removed an entry, so the maximum never reached the buffer size.
  - `-c 0` stopped before the last write burst ended; `IsIdle()` now waits for the data bus.
  - `ResetStats()` with requests in flight left the bandwidth window empty or too short.
  - HMC counted the crossbar's internal retries as rejects.
  - Configuration errors exited with 255 instead of the documented 1.
  - `-c` accepted negative and overflowing values, and an unknown `-s` value ran the random generator.
  - A trace read from a pipe was consumed by the pre-check, so the run saw no request.
    A UTF-8 BOM made line 1 invalid.
    An empty trace reported OK; it is now a warning.
  - A summary file that could not be written left the status OK; the exit code is now 2.
  - The row hit, miss and conflict percentages of the summary could exceed 100 % on HMC.
  - `scripts/batch_run.py` read a stale summary of an earlier batch as the current result,
    did not report runs that failed with an exit code other than 1, and matched `--set` keys case-sensitively.
  - `scripts/validation.py` crashed on protocols it does not support; it now says so.
  - The Makefile did not track header dependencies, so an incremental build after a pull could crash.
  - Two loops of `src/thermal.cc` used the wrong loop variable and never ended.
  - A run shorter than `epoch_period` appended to the `dramsim3epoch.json` of an earlier run in the same folder.
  - CMake 4 printed deprecation and policy warnings, and the Catch unit tests did not compile with recent glibc.

### Added

- Config keys in `[system]`:

  | Key                     | Default            | Meaning                                                                                   |
  | ----------------------- | ------------------ | ----------------------------------------------------------------------------------------- |
  | `read_buffer_size`      | `trans_queue_size` | Read buffer entries per channel                                                           |
  | `write_buffer_size`     | `trans_queue_size` | Write buffer entries per channel                                                          |
  | `write_drain_threshold` | 8                  | Was a hard-coded 8                                                                        |
  | `write_drain_when_idle` | `true`             | Drain any buffered write when no read and no command is waiting                           |
  | `watchdog_cycles`       | 10000              | Stop when no READ/WRITE is issued for this many cycles while requests wait; 0 disables it |
  | `scheduler`             | `FRFCFS`           | `FRFCFS`: each command queue issues its first ready command; `FCFS`: only its oldest one  |
  | `bank_xor`              | `false`            | XOR the bank index with the low bits of the row (permutation-based bank interleaving)     |

- `row_idle_timeout`, `bank_xor_row_shift` and `[other] e2e_split_addr`, for the extension of the study.
  - `row_idle_timeout = T` precharges a row left unused for `T` cycles when no command for its bank is queued
    (timeout page policy, `OPEN_PAGE` only); the new counter `num_timeout_pres` counts these precharges.
  - `bank_xor_row_shift` selects the row bits that `bank_xor` uses.
  - `e2e_split_addr` splits the end-to-end read latency of the trace frontend by address.
  - With the defaults (all 0) every statistic is unchanged, bit for bit (the golden tests).
  - Tests: `ctrl-row_idle_timeout`, `ctrl-bank_xor_row_shift`, `trace-e2e_split`.
- `scheduler = FCFS` and `bank_xor`, for the study of controller policies.
  - `FCFS` only issues the oldest command of each command queue: a younger command, even a row hit, never passes it,
    and its precharge is not held back for row hits.
    The queues are still visited round-robin, and the transaction level (buffers, write drain) is the same as with `FRFCFS`.
  - `bank_xor` XORs the bank index within the rank with the low bits of the row (Zhang, Zhu and Zhang, MICRO 2000).
    It needs a power-of-two number of banks and is refused for HMC.
  - Both are reported in the `config` section of the run summary and on its `Config` lines.
  - With the defaults (`FRFCFS`, `bank_xor = false`) every statistic is unchanged, bit for bit.
  - Tests: `ctrl-fcfs_no_bypass`, `ctrl-fcfs_completes`, `ctrl-bank_xor`, `run-bad_scheduler`, `run-bank_xor_hmc`,
    and the Catch test `Bank XOR address mapping`.
- Watchdog.
  It prints the state of the queues and stops the run with exit code 1.
  Refreshes do not count as progress, since they keep being issued while the scheduler is stuck.
  Over the 380 runs of the load sweep in the report the longest legitimate stall was 721 cycles.
- Trace reader:
  - Reads line by line and reports `file:line: error: reason`.
  - Accepts `READ` and `WRITE` in any letter case, comments (`#`), blank lines and CRLF line ends.
  - Checks the whole trace before the first cycle; `--skip-trace-check` turns this off.
  - Stops on addresses above the capacity of the config.
  - Warns about cycles that go backwards and about addresses not aligned to the request size.
- `-c 0` runs a trace until every line is sent and every request is done.
- Run summary printed at the end of `dramsim3main` and written to `<output_prefix>_summary.json`.
- Exit codes of `dramsim3main`: 0 OK, 1 error, 2 finished with warnings.
- Statistics:
  - Bandwidth: `dram_average_bandwidth`, `peak_bandwidth`, `bus_utilization`, `active_cycles`.
  - Latency: `dram_read_latency` (reads served by DRAM only), `average_dram_read_latency`, `average_write_latency`,
    and p50, p95, p99 and max of `read_latency`, `dram_read_latency` and `write_latency`.
  - Write buffer: `num_write_merges`, `num_write_drains_full`, `num_write_drains_threshold`, `num_write_drains_idle`, `write_drain_cycles`.
  - Back-pressure: `num_read_rejects`, `num_write_rejects`.
  - DRAM: `num_rd_to_wr_turnarounds`, `num_wr_to_rd_turnarounds`, `num_row_misses`, `num_row_conflicts`.
  - Queues: average and maximum occupancy of the read buffer, write buffer, unified queue and command queue.
  - Health: `pending_reads`, `pending_writes`, `max_stall_cycles`, `num_out_of_range_addrs`.
  - Energy: `total_energy_pj`, `energy_per_bit`.
- Library interface: `GetReadBufferSize()`, `GetWriteBufferSize()`, `GetRequestSizeBytes()`, `GetMemorySizeBytes()`,
  `IsIdle()`, `IsHealthy()`, `GetRunSummary()`.
- Trace frontend: `input.accept_delay_cycles` (cycles a request waited in the trace frontend because the buffer was full) and `input.e2e_read_latency_cycles` (trace cycle to data returned) in `<output_prefix>_summary.json`, with count, average, p50, p95, p99 and max.
- `tests/test_timing.cc`: Catch tests of the command-to-command delays derived from the LPDDR4 configs, against the JESD209-4 formulas.
- `experiments/lpddr4_scheduling/`: study of scheduler, row policy and address mapping on LPDDR4-2133 x32 (design, configs, workloads, results and reports per milestone).
- User guide in Vietnamese: `USER_GUIDE.md`.
- Report on every change, with its measurements: `Docs/report/BAO_CAO_THAY_DOI_DRAMSIM3/`.
- Regression tests: `python3 tests/regression/run_regression.py`.
  The `golden-*` tests compare against statistics produced by the unmodified DRAMsim3.

### Changed

- `configs/LPDDR4_8Gb_x16_2400.ini` did not meet JESD209-4 (for example tRAS 26.6 ns instead of at least 42 ns, tREFI 7.2 us instead of at most 3.904 us, and two bank groups, which LPDDR4 does not have).
  It is corrected; the source of every value is in `experiments/lpddr4_scheduling/configs/timing_sources.md`.
  Results with this config change: with the random generator the bandwidth of the unmodified DRAMsim3 drops by 29 %.
  Its two golden tests were regenerated with the unmodified DRAMsim3 on the corrected config.
- **Default results change at light and medium load**, because `write_drain_when_idle` is on by default.
  Measured on `LPDDR4_8Gb_x16_2400` (before the timing correction above) and `DDR4_8Gb_x8_3200` over 38 workload points, 5 seeds each:

  | Load (bus utilization) | Throughput   | DRAM read latency (avg)          | Write latency    | Data bus turnarounds |
  | ---------------------- | ------------ | -------------------------------- | ---------------- | -------------------- |
  | up to 40 %             | within 0.1 % | up to 4.8 % lower (worst +0.1 %) | up to 83 % lower | up to 3.5x more      |
  | 40 % to 60 %           | unchanged    | up to 3.3 % lower (worst +0.1 %) | up to 81 % lower | up to 2.9x more      |
  | above 60 %             | within 0.8 % | within 1.1 %                     | within 2.4 %     | within 3 %           |

  Set `write_drain_when_idle = false` to reproduce the original results.
  With that setting every original statistic matches the unmodified DRAMsim3 exactly
  on all 86 configs in `configs/` with the random and stream generators.
  A trace with write-after-read conflicts in a write drain can still differ slightly (see the deadlock fix).
- `GetQueueSize()` returns `min(read_buffer_size, write_buffer_size)` with separate queues
  (still `trans_queue_size`, 32 by default, when the sizes are not set).
- Addresses above the mapped capacity are counted in `num_out_of_range_addrs` by the library.
  The trace reader rejects them, but the library keeps accepting them,
  because the random and stream generators and some frontends rely on the aliasing.
- The `CPU` base class has a virtual destructor; `dramsim3main` deleted a `TraceBasedCPU` through a `CPU` pointer.

### Removed

- `write_buf_size` config key; a config that still sets it gets a warning.
- Trace operations other than `READ` and `WRITE` (`P_MEM_WR`, `BOFF` and others) are errors now.

### Known issues

- `average_bandwidth` counts requests served by the write buffer and divides by the whole run, so it can exceed the peak.
  `total_energy` is in mW x cycles, not pJ.
  Both are kept for comparability; use `dram_average_bandwidth` and `total_energy_pj`.
- HMC: `num_read_rejects` and `num_write_rejects` stay 0;
  requests refused at the HMC link queues are not counted.
- HMC: requests still in flight when the simulation stops are not freed.
- The thermal build was only compile-checked, because `ext/SuperLU_MT_3.1` is empty in this checkout;
  the `thermal.cc` loop fix is not tested by a run.
