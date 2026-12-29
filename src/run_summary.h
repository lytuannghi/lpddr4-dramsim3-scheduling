#ifndef __RUN_SUMMARY_H
#define __RUN_SUMMARY_H

#include <cstdint>
#include <iostream>
#include <string>

#include "cpu.h"

namespace dramsim3 {

// How the simulation loop ended.
struct RunInfo {
    std::string config_file;
    uint64_t cycles_requested = 0;  // 0 = run until the trace is done
    uint64_t cycles_simulated = 0;
    std::string stop_reason;
};

// Exit codes of dramsim3main.
enum RunStatus { kRunOk = 0, kRunError = 1, kRunWarning = 2 };

// Prints the end-of-run summary to `out`, writes it as
// <output_prefix>_summary.json and returns the RunStatus. Call after
// cpu.PrintStats().
int ReportRun(const CPU& cpu, const RunInfo& run, std::ostream& out);

}  // namespace dramsim3
#endif
