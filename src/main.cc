#include <cstdint>
#include <iostream>
#include <limits>
#include <memory>
#include <string>
#include "./../ext/headers/args.hxx"
#include "cpu.h"
#include "run_summary.h"

using namespace dramsim3;

namespace {

// Parses the -c value: decimal digits only (no sign, no spaces), at most
// 2^64 - 1. Returns an empty string on success, else the reason.
std::string ParseCycles(const std::string &text, uint64_t &value) {
    if (text.empty()) return "needs a number";
    const uint64_t max = std::numeric_limits<uint64_t>::max();
    value = 0;
    for (char c : text) {
        if (c < '0' || c > '9') {
            return "takes digits only (a whole number of cycles, no sign)";
        }
        uint64_t digit = static_cast<uint64_t>(c - '0');
        if (value > (max - digit) / 10) {
            return "is too large (the maximum is " + std::to_string(max) + ")";
        }
        value = value * 10 + digit;
    }
    return "";
}

}  // namespace

int main(int argc, const char **argv) {
    args::ArgumentParser parser(
        "DRAM Simulator.",
        "Examples:\n"
        "./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 100 -t "
        "tests/example.trace\n"
        "./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t "
        "tests/example.trace   (run until the trace is done)\n"
        "./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -s random -c 100\n"
        "Exit code: 0 OK, 1 error, 2 finished with warnings (see the summary).");
    args::HelpFlag help(parser, "help", "Display the help menu", {'h', "help"});
    // read as text so that a sign or an overflow is an error, not a huge
    // cycle count
    args::ValueFlag<std::string> num_cycles_arg(
        parser, "num_cycles",
        "Number of cycles to simulate; 0 runs a trace until every line is "
        "sent and the memory is idle",
        {'c', "cycles"}, "100000");
    args::ValueFlag<std::string> output_dir_arg(
        parser, "output_dir", "Output directory for stats files",
        {'o', "output-dir"}, ".");
    args::ValueFlag<std::string> stream_arg(
        parser, "stream_type",
        "Address generator when no trace is given: random (default, or r), "
        "stream (or s)",
        {'s', "stream"}, "");
    args::ValueFlag<std::string> trace_file_arg(
        parser, "trace",
        "Trace file, setting this option will ignore -s option",
        {'t', "trace"});
    args::Flag skip_trace_check_arg(
        parser, "skip-trace-check",
        "Do not validate the whole trace before the run (errors are then "
        "reported when the bad line is reached)",
        {"skip-trace-check"});
    args::Positional<std::string> config_arg(
        parser, "config", "The config file name (mandatory)");

    try {
        parser.ParseCLI(argc, argv);
    } catch (const args::Help &) {
        std::cout << parser;
        return 0;
    } catch (const args::ParseError &e) {
        std::cerr << e.what() << std::endl;
        std::cerr << parser;
        return 1;
    }

    std::string config_file = args::get(config_arg);
    if (config_file.empty()) {
        std::cerr << parser;
        return 1;
    }

    uint64_t cycles = 0;
    std::string cycles_text = args::get(num_cycles_arg);
    std::string cycles_error = ParseCycles(cycles_text, cycles);
    if (!cycles_error.empty()) {
        std::cerr << "ERROR: -c '" << cycles_text << "' " << cycles_error
                  << std::endl;
        return 1;
    }
    std::string output_dir = args::get(output_dir_arg);
    std::string trace_file = args::get(trace_file_arg);
    std::string stream_type = args::get(stream_arg);

    bool use_stream = false;
    if (stream_arg) {
        if (stream_type == "stream" || stream_type == "s") {
            use_stream = true;
        } else if (stream_type != "random" && stream_type != "r") {
            std::cerr << "ERROR: unknown -s value '" << stream_type
                      << "' (expected random, r, stream or s)" << std::endl;
            return 1;
        }
    }

    if (cycles == 0 && trace_file.empty()) {
        std::cerr << "ERROR: -c 0 (run until done) needs a trace (-t); the "
                     "generators never finish"
                  << std::endl;
        return 1;
    }
    if (!trace_file.empty() && stream_arg) {
        std::cerr << "NOTE: -s " << stream_type
                  << " is ignored: the trace (-t) gives the requests"
                  << std::endl;
    }
    if (trace_file.empty() && skip_trace_check_arg) {
        std::cerr << "NOTE: --skip-trace-check is ignored: there is no trace "
                     "(-t)"
                  << std::endl;
    }

    std::unique_ptr<CPU> cpu;
    if (!trace_file.empty()) {
        cpu.reset(new TraceBasedCPU(config_file, output_dir, trace_file,
                                    !args::get(skip_trace_check_arg)));
    } else if (use_stream) {
        cpu.reset(new StreamCPU(config_file, output_dir));
    } else {
        cpu.reset(new RandomCPU(config_file, output_dir));
    }

    RunInfo run;
    run.config_file = config_file;
    run.cycles_requested = cycles;
    // IsIdle() can be true with writes the controller keeps buffered on
    // purpose (write_drain_when_idle = false); the summary reports them.
    run.stop_reason =
        cycles == 0 ? "trace done and memory idle" : "cycle limit reached";
    uint64_t clk = 0;
    while (cycles == 0 ? !(cpu->InputFinished() && cpu->Memory().IsIdle())
                       : clk < cycles) {
        cpu->ClockTick();
        clk++;
        if (!cpu->Memory().IsHealthy()) {
            run.stop_reason = "stopped by the watchdog";
            break;
        }
    }
    run.cycles_simulated = clk;

    cpu->PrintStats();
    return ReportRun(*cpu, run, std::cout);
}
