[![Build Status](https://travis-ci.com/umd-memsys/DRAMsim3.svg?branch=master)](https://travis-ci.com/umd-memsys/DRAMsim3)

# About DRAMsim3

DRAMsim3 models the timing paramaters and memory controller behavior for several DRAM protocols such as DDR3, DDR4, LPDDR3, LPDDR4, GDDR5, GDDR6, HBM, HMC, STT-MRAM.
It is implemented in C++ as an objected oriented model that includes a parameterized DRAM bank model, DRAM controllers, command queues and system-level interfaces to interact with a CPU simulator (GEM5, ZSim) or trace workloads.
It is designed to be accurate, portable and parallel.

If you use this simulator in your work, please consider cite:

[1] S. Li, Z. Yang, D. Reddy, A. Srivastava and B. Jacob, "DRAMsim3: a Cycle-accurate, Thermal-Capable DRAM Simulator," in IEEE Computer Architecture Letters. [Link](https://ieeexplore.ieee.org/document/8999595)

See [Related Work](#related-work) for more work done with this simulator.
Changes made in this fork are listed in [CHANGELOG.md](CHANGELOG.md).
A step-by-step guide in Vietnamese for new users is in [USER_GUIDE.md](USER_GUIDE.md),
and the report on each change, with its measurements, is in [Docs/report/BAO_CAO_THAY_DOI_DRAMSIM3/](Docs/report/BAO_CAO_THAY_DOI_DRAMSIM3/).
The evaluation of LPDDR4-2133 memory controller policies (scheduler, row policy, address mapping) done with this fork,
with its milestones, runs and reports, is in [experiments/lpddr4_scheduling/](experiments/lpddr4_scheduling/);
its final report is in [Docs/report/BAO_CAO_DANH_GIA_SCHEDULING_LPDDR4/](Docs/report/BAO_CAO_DANH_GIA_SCHEDULING_LPDDR4/).

## Building and running the simulator

This simulator by default uses a CMake based build system.
The advantage in using a CMake based build system is portability and dependency management.
We require CMake 3.5+ to build this simulator.
If CMake is not available,
we also supply a Makefile to build the most basic version of the simulator.

### Building

Doing out of source builds with CMake is recommended to avoid the build files cluttering the main directory.

```bash
# cmake out of source build
mkdir build
cd build
cmake ..

# Build dramsim3 library and executables
make -j4

# Alternatively, build with thermal module enabled
cmake .. -DTHERMAL=1
```

The build process creates `dramsim3main` and executables in the `build` directory.
By default, it also creates `libdramsim3.so` shared library in the project root directory.

With the Makefile, `make` builds `dramsim3main.out` and `libdramsim3.so` in the project root.

### Running

```bash
# help
./build/dramsim3main -h

# Running random stream with a config file
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini --stream random -c 100000

# Running a trace file for a fixed number of cycles
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 100000 -t tests/example.trace

# Running a trace file until every request has completed
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t tests/example.trace

# Running with gem5
--mem-type=dramsim3 --dramsim3-ini=configs/DDR4_4Gb_x4_2133.ini
```

Command-line options:

| Option               | Meaning                                                                                                      |
| -------------------- | ------------------------------------------------------------------------------------------------------------ |
| `-c N`               | Simulate `N` cycles (default 100000). `-c 0` runs a trace until every line is sent and every request is done |
| `-t FILE`            | Trace file (see [Trace format](#trace-format)); overrides `-s`                                               |
| `-s random\|stream`  | Built-in request generator (open loop, never finishes)                                                       |
| `-o DIR`             | Output directory                                                                                             |
| `--skip-trace-check` | Do not validate the whole trace before the run; errors are then reported when the bad line is reached        |

The output can be directed to another directory by `-o` option
or can be configured in the config file.
You can control the verbosity in the config file as well.

At the end of a run, `dramsim3main` prints a [run summary](#run-summary)
and exits with one of these codes:

| Exit code | Meaning                                                                                       |
| --------- | --------------------------------------------------------------------------------------------- |
| 0         | OK                                                                                            |
| 1         | Error: invalid trace or config, a request that does not fit a buffer, or the watchdog tripped |
| 2         | Finished with warnings, listed at the end of the summary                                      |

### Trace format

Each line of a trace is one request:

```text
<hex address> <READ|WRITE> <decimal cycle>
```

For example:

```text
# comment lines and blank lines are ignored
0x2000D5C0 READ  30
0x1FF96FC0 WRITE 160
```

The rules:

- The address is hexadecimal, with or without `0x`.
- The operation is `READ` or `WRITE`, in any letter case. Any other word is an error.
- The cycle is a non-negative decimal number: the request is sent at that cycle or later.
- Lines may end with `\n` or `\r\n`, and the last line does not need a newline.

The trace is checked from start to end before the first cycle,
so a bad line near the end stops the program before the simulation instead of after it.
A trace that is not a regular file (a pipe, for example `-t <(zcat trace.gz)`) can be read only once,
so it is not checked first: a bad line stops the run when it is reached.
An error names the file, the line and the reason, and the exit code is 1:

```text
trace.txt:2: error: unknown operation 'RD' (expected READ or WRITE): "0x2000 RD 20"
```

These cases are errors:

- A line without exactly three fields.
- An address that is not hexadecimal, or that is outside the capacity of the config.
- An unknown operation.
- A cycle that is not a non-negative decimal number.

These cases are warnings (exit code 2):

- A cycle smaller than the one on the previous line. The request is sent as soon as it is read.
- An address that is not aligned to the request size (`bus_width / 8 * BL` bytes).
  Two addresses in the same request-sized block are not merged or forwarded.

### Output Visualization

`scripts/plot_stats.py` can visualize some of the output (requires `matplotlib` and `numpy`):

```bash
# generate histograms from overall output
python3 scripts/plot_stats.py dramsim3.json

# or
# generate time series for a variety stats from epoch outputs
python3 scripts/plot_stats.py dramsim3epoch.json
```

Currently stats from all channels are squashed together for cleaner plotting.

### Batch runs

`scripts/batch_run.py` runs `dramsim3main` on several configs in parallel
and writes one row per run to `summary.csv`, read from each `dramsim3_summary.json`:

```bash
# every LPDDR config with the random generator
python3 scripts/batch_run.py build/dramsim3main -i configs/ -k LPDDR -s random -c 100000 -o batch_out

# a trace until it is done, with a config key overridden in every run
python3 scripts/batch_run.py build/dramsim3main -i configs/DDR4_8Gb_x8_3200.ini \
    -t tests/example.trace -c 0 --set system.write_buffer_size=64 -o batch_wb64
```

### Integration with other simulators

**Gem5** integration: works with a forked Gem5 version, see https://github.com/umd-memsys/gem5 at `dramsim3` branch for reference.

**SST** integration: see http://git.ece.umd.edu/shangli/sst-elements/tree/dramsim3 for reference. We will try to merge to official SST repo.

**ZSim** integration: see http://git.ece.umd.edu/shangli/zsim/tree/master for reference.

Notes for frontends that use the library interface (`src/dramsim3.h`):

- Call `WillAcceptTransaction()` before `AddTransaction()`.
  `AddTransaction()` on a full buffer now stops the program with an error;
  before, a release build dropped the request and the frontend waited forever for its callback.
- `GetQueueSize()` returns the buffer capacity:
  `trans_queue_size` in unified mode, otherwise `min(read_buffer_size, write_buffer_size)`.
  It is not a safe limit on outstanding requests:
  a write gets its callback one cycle after it is accepted but stays in the write buffer until it is drained,
  so a frontend that counts outstanding requests by callbacks undercounts.
  `GetReadBufferSize()` and `GetWriteBufferSize()` return each size.
- `IsIdle()`, `IsHealthy()` and `GetRunSummary()` (a JSON string, after `PrintStats()`)
  are available to frontends that want the same checks as `dramsim3main`.

## Memory controller configuration

These keys go in the `[system]` section of a config file.
Every key is optional, and the defaults keep existing configs working.

| Key                     | Default            | Meaning                                                                                   |
| ----------------------- | ------------------ | ----------------------------------------------------------------------------------------- |
| `unified_queue`         | `false`            | One transaction queue for reads and writes, scheduled in arrival order                    |
| `trans_queue_size`      | 32                 | Size of the unified queue; default for the two sizes below                                |
| `read_buffer_size`      | `trans_queue_size` | Read buffer entries per channel (separate queues only)                                    |
| `write_buffer_size`     | `trans_queue_size` | Write buffer entries per channel (separate queues only)                                   |
| `write_drain_threshold` | 8                  | Drain writes when more than this many are buffered and the command queues are empty       |
| `write_drain_when_idle` | `true`             | Drain any buffered write when no read is waiting and the command queues are empty         |
| `watchdog_cycles`       | 10000              | Stop when no READ/WRITE is issued for this many cycles while requests wait; 0 disables it |
| `scheduler`             | `FRFCFS`           | `FRFCFS`: each command queue issues its first ready command; `FCFS`: only its oldest one  |
| `bank_xor`              | `false`            | XOR the bank index with the low bits of the row (permutation-based bank interleaving)     |
| `bank_xor_row_shift`    | 0                  | With `bank_xor`: XOR with row bits `[shift, shift + log2(banks))` instead of the lowest   |
| `row_idle_timeout`      | 0                  | `OPEN_PAGE` only: precharge a row left unused for this many cycles; 0 keeps rows open     |

`write_buf_size` is no longer read; a config that still sets it gets a warning.

### Command scheduler and bank mapping

`scheduler` picks the command that a command queue issues
(one queue per bank with `queue_structure = PER_BANK`, one per rank with `PER_RANK`).
The controller visits the queues round-robin with either scheduler, so different queues still work in parallel.

- `FRFCFS` (the default, the original DRAMsim3 scheduler) issues the first command in queue order that is ready.
  A row hit can pass an older command that waits for a precharge,
  and a precharge is held back while row hits to the open row are queued, at most 4 row hits in a row.
- `FCFS` only looks at the oldest command of each queue.
  When it is not ready, nothing in that queue issues in that cycle, and a younger command never passes it, not even a row hit.
  Its precharge is issued as soon as it is ready.
  With `PER_RANK` the oldest command is the oldest of the whole rank, so the banks of a rank are served strictly in order.

The read buffer, the write buffer and the write drain work the same way with both schedulers.
The value is case-sensitive; any other value is a configuration error (exit code 1).

`bank_xor = true` applies permutation-based bank interleaving (Zhang, Zhu and Zhang, MICRO 2000) after `address_mapping`:
the bank index within the rank (`bankgroup * banks_per_group + bank`) is XORed with the low bits of the row,
then split back into bank group and bank.
Rows, columns, ranks and channels do not change, and every address still maps to its own location.
Requests that walk through the rows of one bank then spread over the banks, so fewer of them are row conflicts.
It needs a power-of-two number of banks and is not available for HMC.
`bank_xor_row_shift` moves the XOR to higher row bits (it needs `shift + log2(banks)` row bits).

`row_idle_timeout = T` (cycles, `OPEN_PAGE` only) is a timeout page policy.
In a cycle with no other command, the controller precharges a bank whose row has been open
and has had no ACT, READ or WRITE for `T` cycles, when no command for that bank is queued.
The next access to that bank is then a row miss instead of a row conflict.
These precharges are counted in `num_timeout_pres`; the next ACT counts as a row miss.

`e2e_split_addr` in `[other]` (0 by default) splits the end-to-end read latency of the trace frontend
into reads below and at or above that address (`e2e_read_latency_cycles_below_split`, `..._above_split`),
for a trace that mixes two traffic sources placed in two address ranges.

### Write drain policy

With separate queues, writes are posted: the CPU gets the write callback as soon as the write is accepted,
and the controller sends reads first.
It switches to writes (a write drain) when one of these holds:

1. The write buffer is full.
2. More than `write_drain_threshold` writes are buffered and the command queues are empty.
3. `write_drain_when_idle` is on, some write is buffered, and neither a read nor a command is waiting.

A drain sends as many writes as the buffer held when it started, then reads resume.
Condition 3 is new.
Without it, a trace that ends with eight writes or fewer leaves them in the buffer forever:
they are acknowledged but never reach DRAM.
Set `write_drain_when_idle = false` to reproduce the results of the original DRAMsim3 exactly.
The one exception is a trace with write-after-read conflicts in a drain (see the deadlock fix below),
which can differ slightly.

Requests to the same address are kept in order:

- A read of an address with a buffered write is served from the write buffer (`num_write_buf_hits`).
- A write to an address with a buffered write updates that write (`num_write_merges`); DRAM sees one write.
- A write never passes an older read of the same address.
  When the write at the head of a drain waits for such a read, the drain stops and one read is sent in the same cycle.
  Before this fix, a full write buffer restarted the drain every cycle and the read was never sent (a deadlock).

## Run summary

At the end of a run `dramsim3main` prints a summary and writes it to `<output_prefix>_summary.json`
(`dramsim3_summary.json` by default).
Totals are over all channels.

| Section          | Content                                                                                                                        |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Config           | Protocol, channels, ranks, tCK, peak bandwidth, scheduler, bank XOR, buffer sizes, drain policy                                |
| Input            | Trace file, lines, requests, warnings, wait before acceptance and end-to-end read latency (in the JSON); or the generator type |
| Run              | Cycles simulated and why the run stopped                                                                                       |
| Requests         | Requests returned, served by the write buffer, sent to DRAM, pending at the end, refused                                       |
| DRAM commands    | Command counts, row hit / miss / conflict rates, data bus turnarounds                                                          |
| Performance      | DRAM bandwidth and utilization, read latency (DRAM only and including the buffer), write latency                               |
| Queues           | Average and maximum occupancy, time in write drain, drains by reason                                                           |
| Energy and power | Total energy with its breakdown, average power, energy per bit                                                                 |
| Health           | Watchdog state and the longest stall with waiting requests                                                                     |
| Status           | `OK`, `WARNING` or `ERROR`, with the reasons                                                                                   |

With a generator (`-s`), requests are always pending when the run stops, so "pending at the end" reads `n/a`.

## Output statistics

The per-channel statistics in `dramsim3.json`, `dramsim3.txt` and `dramsim3epoch.json` keep all the original names.
Some descriptions were corrected, and these statistics were added:

| Statistic                                              | Meaning                                                                               |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| `dram_average_bandwidth`, `peak_bandwidth`             | DRAM data bandwidth over the active window, and the peak (GB/s)                       |
| `bus_utilization`, `active_cycles`                     | Bandwidth / peak (%), and the window from the first request to the last data transfer |
| `dram_read_latency`, `average_dram_read_latency`       | Latency of reads served by DRAM only                                                  |
| `<latency>_p50`, `_p95`, `_p99`, `_max`                | Percentiles of `read_latency`, `dram_read_latency` and `write_latency`                |
| `average_write_latency`                                | From acceptance to the end of the WRITE                                               |
| `num_write_buf_hits`, `num_write_merges`               | Reads served from the write buffer, writes merged into a buffered write               |
| `num_read_rejects`, `num_write_rejects`                | Refused `WillAcceptTransaction()` calls because the buffer was full (0 on HMC)        |
| `num_rd_to_wr_turnarounds`, `num_wr_to_rd_turnarounds` | Data bus direction changes                                                            |
| `num_row_misses`, `num_row_conflicts`                  | ACT to a closed bank, and ACT after a precharge forced by a row conflict              |
| `num_write_drains_full`, `_threshold`, `_idle`         | Write drains started by each condition, counted when a drain sends its first write    |
| `write_drain_cycles`                                   | Cycles spent draining writes                                                          |
| `<queue>_occupancy_avg`, `_max`                        | For `read_buffer`, `write_buffer`, `trans_queue` and `cmd_queue`, sampled each cycle  |
| `pending_reads`, `pending_writes`                      | Requests not finished when the stats were printed                                     |
| `max_stall_cycles`                                     | Longest run of cycles with waiting requests and no READ/WRITE                         |
| `num_out_of_range_addrs`                               | Requests above the mapped capacity, which alias onto lower addresses                  |
| `total_energy_pj`, `energy_per_bit`                    | Total energy in pJ, and per bit moved by DRAM                                         |

Two original statistics measure something other than their names suggest.
They are kept unchanged so that old results stay comparable:

- `average_bandwidth` counts every completed request, including reads served from the write buffer and merged writes,
  and divides by the whole simulated time.
  It can exceed the peak bandwidth, and it falls when the run is longer than the workload.
  Use `dram_average_bandwidth` for DRAM bandwidth.
- `total_energy` is in mW x cycles, not pJ: multiply by tCK (ns) to get pJ, or use `total_energy_pj`.
  `average_power` (mW) was already correct.

`read_latency` and `average_read_latency` include reads served from the write buffer (about one cycle).
Use the `dram_read_latency` statistics to compare scheduling or mapping policies,
because the share of buffer hits depends on how long writes stay in the buffer.

### Model limitations

- The energy model has no I/O or termination energy, so data bus turnarounds cost time but no energy.
- Background energy accumulates over every simulated cycle.
  With a fixed `-c` much longer than the workload, idle cycles inflate the energy per bit; `-c 0` avoids that.
- The active window ends when the last data transfer ends, which can be a few cycles after the last simulated cycle.
- `-c 0` relies on the watchdog to end a run that stops making progress;
  with `watchdog_cycles = 0` such a run never ends.

## Testing

```bash
# regression tests of the command-line simulator (needs Python 3)
python3 tests/regression/run_regression.py --binary build/dramsim3main
```

The tests cover the trace reader, the write drain policy, the deadlock fix, the watchdog, exit codes and the statistics.
The `golden-*` tests check that, with `write_drain_when_idle = false`,
every original statistic matches the unmodified DRAMsim3 exactly.

The Catch unit tests build and run with `make dramsim3test` in the CMake build directory.
CMake defines `CATCH_CONFIG_NO_POSIX_SIGNALS` for them, because the bundled `catch.hpp` does not compile with recent glibc otherwise.

## Simulator Design

### Code Structure

```text
├── configs                 # Configs of various protocols that describe timing constraints and power consumption.
├── Docs                    # Project documents (Vietnamese), including the report on the changes of this fork
├── ext                     #
├── scripts                 # Tools and utilities
├── src                     # DRAMsim3 source files
├── tests                   # Tests of each model, includes a short example trace
│   └── regression          # Regression tests of dramsim3main
├── CHANGELOG.md
├── CMakeLists.txt
├── Makefile
├── LICENSE
├── README.md
└── USER_GUIDE.md           # User guide in Vietnamese

├── src
    bankstate.cc: Records and manages DRAM bank timings and states which is modeled as a state machine.
    channel_state.cc: Records and manages channel timings and states.
    command_queue.cc: Maintains per-bank or per-rank FIFO queueing structures, determine which commands in the queues can be issued in this cycle.
    configuration.cc: Initiates, manages system and DRAM parameters, including protocol, DRAM timings, address mapping policy and power parameters.
    controller.cc: Maintains the per-channel controller, which manages the read buffer, write buffer and write drains,
                   issues the corresponding DRAM commands (FR-FCFS or FCFS) and runs the watchdog.
    cpu.cc: Implements 3 types of simple CPU:
            1. Random, can handle random CPU requests at full speed, the entire parallelism of DRAM protocol can be exploited without limits from address mapping and scheduling pocilies.
            2. Stream, provides a streaming prototype that is able to provide enough buffer hits.
            3. Trace-based, reads and checks traces of workloads, feed the fetched transactions into the memory system.
    dram_system.cc:  Initiates JEDEC or ideal DRAM system, registers the supplied callback function to let the front end driver know that the request is finished.
    hmc.cc: Implements HMC system and interface, HMC requests are translates to DRAM requests here and a crossbar interconnect between the high-speed links and the memory controllers is modeled.
    main.cc: Handles the main program loop that reads in simulation arguments, DRAM configurations and tick cycle forward.
    memory_system.cc: A wrapper of dram_system and hmc.
    refresh.cc: Raises refresh request based on per-rank refresh or per-bank refresh.
    run_summary.cc: Builds the end-of-run summary and the exit code of dramsim3main.
    simple_stats.cc: Per-channel statistics, epoch and final output.
    timing.cc: Initiate timing constraints.
```

## Experiments

### Verilog Validation

First we generate a DRAM command trace.
There is a `CMD_TRACE` macro and by default it's disabled.
Use `cmake .. -DCMD_TRACE=1` to enable the command trace output build and then
whenever a simulation is performed the command trace file will be generated,
one per channel, named `<output_prefix>ch_<channel>cmd.trace`
(for example `dramsim3ch_0cmd.trace` in the output directory).

Next, `scripts/validation.py` helps generate a Verilog workbench for Micron's Verilog model
from the command trace file.
The script supports configs whose `protocol` is `DDR3`, `DDR4` or `LPDDR`
(the first LPDDR generation, for example `configs/lpddr_2Gb_x16.ini`);
LPDDR3, LPDDR4 and the other protocols are not supported.

Run

```bash
python3 scripts/validation.py configs/DDR4_8Gb_x8_2400.ini output/dramsim3ch_0cmd.trace
```

to generate the Verilog workbench.
Our workbench format is compatible with ModelSim Verilog simulator,
other Verilog simulators may require a slightly different format.

## Related Work

[1] Li, S., Yang, Z., Reddy D., Srivastava, A. and Jacob, B., (2020) DRAMsim3: a Cycle-accurate, Thermal-Capable DRAM Simulator, IEEE Computer Architecture Letters.

[2] Jagasivamani, M., Walden, C., Singh, D., Kang, L., Li, S., Asnaashari, M., ... & Yeung, D. (2019). Analyzing the Monolithic Integration of a ReRAM-Based Main Memory Into a CPU's Die. IEEE Micro, 39(6), 64-72.

[3] Li, S., Reddy, D., & Jacob, B. (2018, October). A performance & power comparison of modern high-speed DRAM architectures. In Proceedings of the International Symposium on Memory Systems (pp. 341-353).

[4] Li, S., Verdejo, R. S., Radojković, P., & Jacob, B. (2019, September). Rethinking cycle accurate DRAM simulation. In Proceedings of the International Symposium on Memory Systems (pp. 184-191).

[5] Li, S., & Jacob, B. (2019, September). Statistical DRAM modeling. In Proceedings of the International Symposium on Memory Systems (pp. 521-530).

[6] Li, S. (2019). Scalable and Accurate Memory System Simulation (Doctoral dissertation).
