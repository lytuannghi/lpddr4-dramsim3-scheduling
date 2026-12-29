# LPDDR4 Memory Controller Microarchitecture Diagrams & Spec Notes

Companion block-level and waveform reference diagrams documenting the LPDDR4 memory controller data path (address mapping, bring-up FSM, per-bank `BankMachine` FSM, multiplexer/refresher arbitration, read/write I/O timing, turnaround/refresh waveforms, and CA encoding), cross-referenced against the open-source RTL reference `jiayi-wang98/lpddr4_memory_controller`.

| System Architecture | MC Core Architecture | Address Mapping |
| :---: | :---: | :---: |
| ![System Architecture](figures/mc_spec/fig01_system_architecture.png) | ![MC Core](figures/mc_spec/fig02_mc_core_architecture.png) | ![Address Mapping](figures/mc_spec/fig03_address_mapping.png) |

| Bring-Up Flow | BankMachine FSM | Multiplexer & Refresher |
| :---: | :---: | :---: |
| ![Bring-Up Flow](figures/mc_spec/fig04_bringup_flow.png) | ![BankMachine FSM](figures/mc_spec/fig05_bankmachine_fsm.png) | ![Mux Refresher](figures/mc_spec/fig06_multiplexer_refresher.png) |

| Read I/O Waveform | Write / MWR Waveform | Turnaround & Refresh |
| :---: | :---: | :---: |
| ![Read IO](figures/mc_spec/fig07_waveform_read_io.png) | ![Write IO](figures/mc_spec/fig08_waveform_write_mwr_io.png) | ![Turnaround Refresh](figures/mc_spec/fig09_waveform_turnaround_refresh.png) |

![LPDDR4 CA Encoding](figures/mc_spec/fig10_lpddr4_ca_encoding.png)

## Simulation Evidence Screenshots

| Build & Catch2 Tests | Command Trace Log | Config & Scheduler |
| :---: | :---: | :---: |
| ![Build Tests](figures/screenshots/shot01_m2_build_tests.png) | ![Cmd Trace](figures/screenshots/shot02_cmdtrace_log.png) | ![Config & Code](figures/screenshots/shot03_config_and_code.png) |

| Stage 2 Results | gem5 Closed-Loop Results |
| :---: | :---: |
| ![Stage 2](figures/screenshots/shot04_stage2_results.png) | ![gem5 Results](figures/screenshots/shot05_gem5_results.png) |
