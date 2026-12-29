#include "run_summary.h"

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <vector>

namespace dramsim3 {

namespace {

using Json = nlohmann::json;

std::string Fmt(const char* format, ...) {
    // fixed-size fields only; file paths are appended as std::string
    char buf[512];
    va_list args;
    va_start(args, format);
    std::vsnprintf(buf, sizeof(buf), format, args);
    va_end(args);
    return buf;
}

uint64_t U(const Json& j, const char* key) { return j.at(key).get<uint64_t>(); }
double D(const Json& j, const char* key) { return j.at(key).get<double>(); }

double Pct(double part, double whole) {
    return whole > 0 ? part / whole * 100.0 : 0.0;
}

// energy in pJ printed with a readable unit
std::string Energy(double pj) {
    if (pj >= 1e9) return Fmt("%.3f mJ", pj / 1e9);
    if (pj >= 1e6) return Fmt("%.3f uJ", pj / 1e6);
    if (pj >= 1e3) return Fmt("%.3f nJ", pj / 1e3);
    return Fmt("%.1f pJ", pj);
}

std::string Line(const std::string& label, const std::string& value) {
    return Fmt("  %-28s %s\n", label.c_str(), value.c_str());
}

int StatusOf(const std::vector<std::string>& errors,
             const std::vector<std::string>& warnings) {
    return !errors.empty() ? kRunError : !warnings.empty() ? kRunWarning
                                                           : kRunOk;
}

const char* StatusName(int status) {
    return status == kRunError     ? "ERROR"
           : status == kRunWarning ? "WARNING"
                                   : "OK";
}

std::string LatencyRow(const Json& l, double tck, bool ns) {
    double k = ns ? tck : 1.0;
    return Fmt("avg %7.1f  p50 %6.0f  p95 %6.0f  p99 %6.0f  max %6.0f %s",
               D(l, "avg") * k, D(l, "p50") * k, D(l, "p95") * k,
               D(l, "p99") * k, D(l, "max") * k, ns ? "ns" : "cyc");
}

}  // namespace

int ReportRun(const CPU& cpu, const RunInfo& run, std::ostream& out) {
    Json mem = Json::parse(cpu.Memory().GetRunSummary());
    Json input = cpu.InputSummary();
    const Json& cfg = mem["config"];
    const Json& c = mem["counters"];
    const Json& lat = mem["latency_cycles"];
    const Json& perf = mem["performance"];
    const Json& en = mem["energy"];
    const Json& q = mem["queues"];
    const Json& health = mem["health"];
    const double tck = D(cfg, "tCK_ns");
    const bool trace = input["type"] == "trace";
    const bool unified = cfg["unified_queue"].get<bool>();

    // ---- status ----
    std::vector<std::string> errors, warnings;
    if (health["watchdog_tripped"].get<bool>()) {
        errors.push_back("watchdog: requests stopped moving (see stderr)");
    }
    if (trace) {
        const bool finished = input["finished"].get<bool>();
        if (!finished) {
            warnings.push_back(Fmt(
                "trace not fully read (stopped after line %llu); increase "
                "-c or use -c 0",
                static_cast<unsigned long long>(U(input, "lines"))));
        } else if (U(input, "valid") == 0) {
            warnings.push_back("trace contains no requests");
        }
        // the check pass and the run read the file separately: a file that
        // changed in between gives a run that does not match the check
        if (finished && input["checked_before_run"].get<bool>() &&
            U(input, "file_valid") != U(input, "valid")) {
            errors.push_back(Fmt(
                "trace changed during the run: %llu requests when checked "
                "before the run, %llu read by the run",
                static_cast<unsigned long long>(U(input, "file_valid")),
                static_cast<unsigned long long>(U(input, "valid"))));
        }
        if (U(health, "pending_reads") > 0) {
            warnings.push_back(Fmt(
                "%llu read(s) still pending at the end",
                static_cast<unsigned long long>(U(health, "pending_reads"))));
        }
        if (U(health, "pending_writes") > 0) {
            const unsigned long long pw = U(health, "pending_writes");
            if (run.cycles_requested == 0 &&
                !health["watchdog_tripped"].get<bool>()) {
                // -c 0 ran until the memory was idle: these writes are kept
                // in the write buffer by the drain policy
                std::string hint =
                    (!unified && !cfg["write_drain_when_idle"].get<bool>())
                        ? " (write_drain_when_idle = false)"
                        : "";
                warnings.push_back(
                    Fmt("%llu write(s) acknowledged but never written to "
                        "DRAM%s",
                        pw, hint.c_str()));
            } else {
                // the run was cut short (-c N or the watchdog)
                warnings.push_back(
                    Fmt("%llu write(s) acknowledged, not yet written to DRAM "
                        "when the run stopped",
                        pw));
            }
        }
        if (U(input["cycle_decrease"], "count") > 0) {
            warnings.push_back("trace has cycles that go backwards");
        }
        if (U(input["unaligned"], "count") > 0) {
            warnings.push_back("trace has unaligned addresses");
        }
    }
    int status = StatusOf(errors, warnings);

    // ---- JSON ----
    // Written before the text, so that a failed write shows in the status.
    Json j;
    j["status"] = StatusName(status);
    j["exit_code"] = status;
    j["errors"] = errors;
    j["warnings"] = warnings;
    j["run"] = {{"config_file", run.config_file},
                {"cycles_requested", run.cycles_requested},
                {"cycles_simulated", run.cycles_simulated},
                {"stop_reason", run.stop_reason}};
    j["input"] = input;
    j["memory"] = mem;
    std::string name = cfg["output_prefix"].get<std::string>() + "_summary.json";
    errno = 0;
    std::ofstream f(name);
    if (f) {
        f << j.dump(2) << std::endl;
        f.close();  // sets failbit if the data could not be flushed
    }
    const bool json_written = static_cast<bool>(f);
    if (!json_written) {
        std::string reason = errno != 0 ? std::strerror(errno) : "write failed";
        warnings.push_back("cannot write " + name + " (" + reason + ")");
        status = StatusOf(errors, warnings);
        std::cerr << "WARNING: cannot write " << name << " (" << reason
                  << "); exit code " << status << " (" << StatusName(status)
                  << ")" << std::endl;
    }
    const char* status_name = StatusName(status);

    // ---- text ----
    const std::string rule(70, '=');
    std::string s;
    s += "\n" + rule + "\n";
    s += "DRAMsim3 run summary\n";
    s += rule + "\n";
    s += "Config     " + run.config_file + "\n";
    s += Fmt("           %s, %d ch x %d rank, tCK %.3f ns, peak %.2f GB/s\n",
             cfg["protocol"].get<std::string>().c_str(), cfg["channels"].get<int>(),
             cfg["ranks"].get<int>(), tck, D(cfg, "peak_bandwidth_gbps"));
    s += Fmt("           scheduler %s, bank XOR %s\n",
             cfg["scheduler"].get<std::string>().c_str(),
             cfg["bank_xor"].get<bool>() ? "on" : "off");
    if (cfg.contains("row_idle_timeout") &&
        (cfg["row_idle_timeout"].get<int>() > 0 ||
         cfg["bank_xor_row_shift"].get<int>() > 0)) {
        s += Fmt("           row idle timeout %d cycles, bank XOR row shift %d\n",
                 cfg["row_idle_timeout"].get<int>(),
                 cfg["bank_xor_row_shift"].get<int>());
    }
    if (unified) {
        s += Fmt("           unified queue %d, command queue %d (%s)\n",
                 cfg["trans_queue_size"].get<int>(),
                 cfg["cmd_queue_size"].get<int>(),
                 cfg["queue_structure"].get<std::string>().c_str());
    } else {
        s += Fmt("           read buffer %d, write buffer %d, command queue %d "
                 "(%s)\n",
                 cfg["read_buffer_size"].get<int>(),
                 cfg["write_buffer_size"].get<int>(),
                 cfg["cmd_queue_size"].get<int>(),
                 cfg["queue_structure"].get<std::string>().c_str());
        s += Fmt("           write drain: threshold %d, when idle %s\n",
                 cfg["write_drain_threshold"].get<int>(),
                 cfg["write_drain_when_idle"].get<bool>() ? "on" : "off");
    }

    if (trace) {
        s += "Input      trace " + input["file"].get<std::string>() + "\n";
        if (input.count("file_lines")) {
            s += Fmt("           %llu lines, %llu requests (checked before "
                     "the run)\n",
                     static_cast<unsigned long long>(U(input, "file_lines")),
                     static_cast<unsigned long long>(U(input, "file_valid")));
        }
        s += Fmt("           read %llu lines, %llu requests, %llu blank or "
                 "comment\n",
                 static_cast<unsigned long long>(U(input, "lines")),
                 static_cast<unsigned long long>(U(input, "valid")),
                 static_cast<unsigned long long>(U(input, "skipped")));
        auto warn = [&](const char* name) {
            const Json& w = input[name];
            return U(w, "count") == 0
                       ? std::string("0")
                       : Fmt("%llu (first: line %llu)",
                             static_cast<unsigned long long>(U(w, "count")),
                             static_cast<unsigned long long>(
                                 U(w, "first_line")));
        };
        s += Fmt("  checks   cycle going backwards %s | unaligned %s\n",
                 warn("cycle_decrease").c_str(), warn("unaligned").c_str());
    } else {
        s += Fmt("Input      %s generator (open loop, never finishes)\n",
                 input["type"].get<std::string>().c_str());
    }

    uint64_t cycles = run.cycles_simulated;
    s += Fmt("Run        %llu cycles (%.1f us), %s\n",
             static_cast<unsigned long long>(cycles), cycles * tck / 1e3,
             run.stop_reason.c_str());
    if (trace && input["finished"].get<bool>()) {
        s += Fmt("           trace fully read at cycle %llu\n",
                 static_cast<unsigned long long>(U(input, "finished_at_cycle")));
    }

    s += "\n";
    s += Fmt("%-38s %12s %12s\n", "Requests", "reads", "writes");
    auto row = [&](const char* label, uint64_t r, uint64_t w) {
        s += Fmt("  %-36s %12llu %12llu\n", label,
                 static_cast<unsigned long long>(r),
                 static_cast<unsigned long long>(w));
    };
    row("returned / acknowledged", U(c, "num_reads_done"),
        U(c, "num_writes_done"));
    row("served by the write buffer", U(c, "num_write_buf_hits"),
        U(c, "num_write_merges"));
    row("sent to DRAM (commands)", U(c, "num_read_cmds"),
        U(c, "num_write_cmds"));
    if (trace) {
        row("pending at the end", U(health, "pending_reads"),
            U(health, "pending_writes"));
    } else {
        s += Fmt("  %-36s %12s %12s\n", "pending at the end", "n/a", "n/a");
    }
    row("refused, buffer full (attempts)", U(c, "num_read_rejects"),
        U(c, "num_write_rejects"));
    if (U(c, "num_out_of_range_addrs") > 0) {
        s += Fmt("  %-36s %12llu %s\n", "above mapped capacity (aliased)",
                 static_cast<unsigned long long>(
                     U(c, "num_out_of_range_addrs")),
                 trace ? "" : "(expected for the generators)");
    }

    // Each row access is a hit (RD/WR to the open row), a miss or a conflict
    // (both need an ACT). On HMC there are more ACTs than RD+WR, so RD+WR
    // is not used as the denominator: the three shares add up to 100 %.
    const uint64_t row_hits =
        U(c, "num_read_row_hits") + U(c, "num_write_row_hits");
    const double row_accesses = static_cast<double>(
        row_hits + U(c, "num_row_misses") + U(c, "num_row_conflicts"));
    s += "\nDRAM commands\n";
    s += Fmt("  RD %llu | WR %llu | ACT %llu | PRE %llu | REF %llu | REFb %llu "
             "| SREF %llu/%llu\n",
             static_cast<unsigned long long>(U(c, "num_read_cmds")),
             static_cast<unsigned long long>(U(c, "num_write_cmds")),
             static_cast<unsigned long long>(U(c, "num_act_cmds")),
             static_cast<unsigned long long>(U(c, "num_pre_cmds")),
             static_cast<unsigned long long>(U(c, "num_ref_cmds")),
             static_cast<unsigned long long>(U(c, "num_refb_cmds")),
             static_cast<unsigned long long>(U(c, "num_srefe_cmds")),
             static_cast<unsigned long long>(U(c, "num_srefx_cmds")));
    s += Line("row buffer (of row accesses)",
              Fmt("hit %.1f %%  miss %.1f %%  conflict %.1f %%",
                  Pct(static_cast<double>(row_hits), row_accesses),
                  Pct(static_cast<double>(U(c, "num_row_misses")),
                      row_accesses),
                  Pct(static_cast<double>(U(c, "num_row_conflicts")),
                      row_accesses)));
    s += Line("bus turnarounds",
              Fmt("%llu (R->W %llu, W->R %llu)",
                  static_cast<unsigned long long>(
                      U(c, "num_rd_to_wr_turnarounds") +
                      U(c, "num_wr_to_rd_turnarounds")),
                  static_cast<unsigned long long>(
                      U(c, "num_rd_to_wr_turnarounds")),
                  static_cast<unsigned long long>(
                      U(c, "num_wr_to_rd_turnarounds"))));

    uint64_t active = U(perf, "active_cycles");
    s += Fmt("\nPerformance (active window %llu cycles = %.1f us)\n",
             static_cast<unsigned long long>(active), active * tck / 1e3);
    s += Line("DRAM bandwidth",
              Fmt("%.2f GB/s (%.1f %% of peak)",
                  D(perf, "dram_average_bandwidth_gbps"),
                  D(perf, "bus_utilization_pct")));
    s += Line("read latency, DRAM only",
              LatencyRow(lat["dram_read_latency"], tck, false));
    s += Line("", LatencyRow(lat["dram_read_latency"], tck, true));
    s += Line("read latency, incl. buffer",
              Fmt("avg %7.1f cyc (%.1f ns)", D(lat["read_latency"], "avg"),
                  D(lat["read_latency"], "avg") * tck));
    s += Line("write latency",
              Fmt("avg %7.1f  p99 %6.0f cyc (accepted -> end of the WRITE)",
                  D(lat["write_latency"], "avg"),
                  D(lat["write_latency"], "p99")));

    s += Fmt("\n%-38s %12s %12s\n", "Queues", "avg/channel", "max");
    auto qrow = [&](const char* label, const char* key) {
        s += Fmt("  %-36s %12.1f %12.0f\n", label,
                 D(q[key], "avg_per_channel"), D(q[key], "max"));
    };
    if (unified) {
        qrow("unified queue", "trans_queue");
    } else {
        qrow("read buffer", "read_buffer");
        qrow("write buffer", "write_buffer");
    }
    qrow("command queue (all banks)", "cmd_queue");
    if (!unified) {
        double drain_pct =
            Pct(static_cast<double>(U(c, "write_drain_cycles")),
                static_cast<double>(cycles) * cfg["channels"].get<int>());
        s += Line("write drain mode", Fmt("%.1f %% of the run", drain_pct));
        s += Line("write drains started",
                  Fmt("full %llu | threshold %llu | idle %llu",
                      static_cast<unsigned long long>(
                          U(c, "num_write_drains_full")),
                      static_cast<unsigned long long>(
                          U(c, "num_write_drains_threshold")),
                      static_cast<unsigned long long>(
                          U(c, "num_write_drains_idle"))));
    }

    double total = D(en, "total_pj");
    s += "\nEnergy and power\n";
    s += Line("total",
              Fmt("%s (ACT %.0f %% | RD %.0f %% | WR %.0f %% | REF %.0f %% | "
                  "background %.0f %%)",
                  Energy(total).c_str(), Pct(D(en, "activate_pj"), total),
                  Pct(D(en, "read_pj"), total), Pct(D(en, "write_pj"), total),
                  Pct(D(en, "refresh_pj"), total),
                  Pct(D(en, "background_pj"), total)));
    s += Line("average power", Fmt("%.1f mW", D(en, "average_power_mw")));
    s += Line("energy per bit",
              Fmt("%.2f pJ/bit (background counts the whole run)",
                  D(en, "energy_per_bit_pj")));

    s += Fmt("\nHealth     watchdog %s, longest stall with waiting requests "
             "%llu cycles\n",
             health["watchdog_tripped"].get<bool>() ? "TRIPPED"
                                                    : "not triggered",
             static_cast<unsigned long long>(U(health, "max_stall_cycles")));
    s += Fmt("Status     %s\n", status_name);
    for (const auto& e : errors) s += "  error:   " + e + "\n";
    for (const auto& w : warnings) s += "  warning: " + w + "\n";
    s += rule + "\n";
    out << s;
    if (json_written) out << "Summary written to " << name << std::endl;
    return status;
}

}  // namespace dramsim3
