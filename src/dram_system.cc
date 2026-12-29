#include "dram_system.h"

#include <assert.h>
#include <algorithm>
#include <limits>

namespace dramsim3 {

// alternative way is to assign the id in constructor but this is less
// destructive
int BaseDRAMSystem::total_channels_ = 0;

BaseDRAMSystem::BaseDRAMSystem(Config &config, const std::string &output_dir,
                               std::function<void(uint64_t)> read_callback,
                               std::function<void(uint64_t)> write_callback)
    : read_callback_(read_callback),
      write_callback_(write_callback),
      last_req_clk_(0),
      config_(config),
      timing_(config_),
#ifdef THERMAL
      thermal_calc_(config_),
#endif  // THERMAL
      clk_(0) {
    total_channels_ += config_.channels;

#ifdef ADDR_TRACE
    std::string addr_trace_name = config_.output_prefix + "addr.trace";
    address_trace_.open(addr_trace_name);
#endif
}

int BaseDRAMSystem::GetChannel(uint64_t hex_addr) const {
    hex_addr >>= config_.shift_bits;
    return (hex_addr >> config_.ch_pos) & config_.ch_mask;
}

bool BaseDRAMSystem::IsIdle() const {
    for (const auto ctrl : ctrls_) {
        if (!ctrl->IsIdle()) return false;
    }
    return true;
}

bool BaseDRAMSystem::IsHealthy() const {
    for (const auto ctrl : ctrls_) {
        if (ctrl->WatchdogTripped()) return false;
    }
    return true;
}

nlohmann::json BaseDRAMSystem::GetRunSummary() const {
    using Json = nlohmann::json;
    Json s;
    const double tck = config_.tCK;

    Json cfg;
    cfg["protocol"] = config_.protocol_name;
    cfg["channels"] = config_.channels;
    cfg["ranks"] = config_.ranks;
    cfg["banks_per_rank"] = config_.banks;
    cfg["tCK_ns"] = tck;
    cfg["request_size_bytes"] = config_.request_size_bytes;
    cfg["peak_bandwidth_gbps"] =
        config_.PeakChannelBandwidth() * config_.channels;
    cfg["address_mapping"] = config_.address_mapping;
    cfg["bank_xor"] = config_.bank_xor;
    cfg["bank_xor_row_shift"] = config_.bank_xor_row_shift;
    cfg["row_idle_timeout"] = config_.row_idle_timeout;
    cfg["row_buf_policy"] = config_.row_buf_policy;
    cfg["queue_structure"] = config_.queue_structure;
    cfg["scheduler"] = config_.scheduler;
    cfg["cmd_queue_size"] = config_.cmd_queue_size;
    cfg["unified_queue"] = config_.unified_queue;
    if (config_.unified_queue) {
        cfg["trans_queue_size"] = config_.trans_queue_size;
    } else {
        cfg["read_buffer_size"] = config_.read_buffer_size;
        cfg["write_buffer_size"] = config_.write_buffer_size;
        cfg["write_drain_threshold"] = config_.write_drain_threshold;
        cfg["write_drain_when_idle"] = config_.write_drain_when_idle;
    }
    cfg["watchdog_cycles"] = config_.watchdog_cycles;
    cfg["output_prefix"] = config_.output_prefix;
    s["config"] = cfg;

    // counters are summed over channels
    const std::vector<std::string> counter_names = {
        "num_cycles",          "num_reads_done",
        "num_writes_done",     "num_write_buf_hits",
        "num_write_merges",    "num_read_rejects",
        "num_write_rejects",   "num_out_of_range_addrs",
        "num_read_cmds",       "num_write_cmds",
        "num_act_cmds",        "num_pre_cmds",
        "num_ondemand_pres",   "num_timeout_pres",    "num_ref_cmds",
        "num_refb_cmds",       "num_srefe_cmds",
        "num_srefx_cmds",      "num_read_row_hits",
        "num_write_row_hits",  "num_row_misses",
        "num_row_conflicts",   "num_rd_to_wr_turnarounds",
        "num_wr_to_rd_turnarounds", "num_write_drains_full",
        "num_write_drains_threshold", "num_write_drains_idle",
        "write_drain_cycles"};
    Json counters;
    uint64_t cycles = 0;
    for (const auto &name : counter_names) {
        uint64_t sum = 0;
        for (const auto ctrl : ctrls_) {
            uint64_t v = ctrl->Stats().GetCounter(name);
            if (name == "num_cycles") {
                cycles = std::max(cycles, v);
            }
            sum += v;
        }
        counters[name] = name == "num_cycles" ? cycles : sum;
    }
    s["counters"] = counters;

    // latency distributions are merged over channels
    Json latency;
    for (const auto &name : {"read_latency", "dram_read_latency",
                             "write_latency", "interarrival_latency"}) {
        SimpleStats::HistoCount merged;
        for (const auto ctrl : ctrls_) {
            for (const auto &it : ctrl->Stats().GetHistoCounts(name)) {
                merged[it.first] += it.second;
            }
        }
        uint64_t count = 0;
        for (const auto &it : merged) count += it.second;
        Json l;
        l["count"] = count;
        l["avg"] = SimpleStats::HistoAvg(merged);
        l["p50"] = SimpleStats::HistoPercentile(merged, 0.50);
        l["p95"] = SimpleStats::HistoPercentile(merged, 0.95);
        l["p99"] = SimpleStats::HistoPercentile(merged, 0.99);
        l["max"] = SimpleStats::HistoPercentile(merged, 1.0);
        latency[name] = l;
    }
    s["latency_cycles"] = latency;

    // bandwidth over the active window of the whole system
    uint64_t first = std::numeric_limits<uint64_t>::max();
    uint64_t last = 0;
    for (const auto ctrl : ctrls_) {
        first = std::min(first, ctrl->FirstRequestCycle());
        last = std::max(last, ctrl->LastDataCycle());
    }
    uint64_t window = last > first ? last - first : 0;
    uint64_t rw_cmds = counters["num_read_cmds"].get<uint64_t>() +
                       counters["num_write_cmds"].get<uint64_t>();
    double bytes = static_cast<double>(rw_cmds) * config_.request_size_bytes;
    double bw = window > 0 ? bytes / (window * tck) : 0.0;
    double peak = cfg["peak_bandwidth_gbps"].get<double>();
    Json perf;
    perf["active_cycles"] = window;
    perf["first_request_cycle"] =
        first == std::numeric_limits<uint64_t>::max() ? 0 : first;
    perf["last_data_cycle"] = last;
    perf["dram_bytes"] = bytes;
    perf["dram_average_bandwidth_gbps"] = bw;
    perf["bus_utilization_pct"] = peak > 0 ? bw / peak * 100.0 : 0.0;
    s["performance"] = perf;

    // energy: the per-command increments are mW x cycles, x tCK gives pJ
    Json energy;
    double act = 0, rd = 0, wr = 0, ref = 0, bg = 0;
    for (const auto ctrl : ctrls_) {
        const auto &st = ctrl->Stats();
        act += st.GetDouble("act_energy");
        rd += st.GetDouble("read_energy");
        wr += st.GetDouble("write_energy");
        ref += st.GetDouble("ref_energy") + st.GetDouble("refb_energy");
        bg += st.GetVecDoubleSum("act_stb_energy") +
              st.GetVecDoubleSum("pre_stb_energy") +
              st.GetVecDoubleSum("sref_energy");
    }
    double total_pj = (act + rd + wr + ref + bg) * tck;
    energy["total_pj"] = total_pj;
    energy["activate_pj"] = act * tck;
    energy["read_pj"] = rd * tck;
    energy["write_pj"] = wr * tck;
    energy["refresh_pj"] = ref * tck;
    energy["background_pj"] = bg * tck;
    energy["average_power_mw"] = cycles > 0 ? total_pj / (cycles * tck) : 0.0;
    energy["energy_per_bit_pj"] = bytes > 0 ? total_pj / (bytes * 8) : 0.0;
    s["energy"] = energy;

    // queues: mean over channels of the per-channel average, max of maxima
    Json queues;
    for (const auto &name :
         {"read_buffer", "write_buffer", "trans_queue", "cmd_queue"}) {
        double avg = 0.0, max = 0.0;
        for (const auto ctrl : ctrls_) {
            avg += ctrl->Stats().GetCalculated(std::string(name) +
                                               "_occupancy_avg");
            max = std::max(max, ctrl->Stats().GetCalculated(
                                    std::string(name) + "_occupancy_max"));
        }
        Json q;
        q["avg_per_channel"] = ctrls_.empty() ? 0.0 : avg / ctrls_.size();
        q["max"] = max;
        queues[name] = q;
    }
    s["queues"] = queues;

    Json health;
    double pending_reads = 0, pending_writes = 0, max_stall = 0;
    for (const auto ctrl : ctrls_) {
        pending_reads += ctrl->Stats().GetCalculated("pending_reads");
        pending_writes += ctrl->Stats().GetCalculated("pending_writes");
        max_stall =
            std::max(max_stall, ctrl->Stats().GetCalculated("max_stall_cycles"));
    }
    health["pending_reads"] = static_cast<uint64_t>(pending_reads);
    health["pending_writes"] = static_cast<uint64_t>(pending_writes);
    health["max_stall_cycles"] = static_cast<uint64_t>(max_stall);
    health["watchdog_tripped"] = !IsHealthy();
    s["health"] = health;
    return s;
}

void BaseDRAMSystem::PrintEpochStats() {
    // first epoch, print bracket
    if (clk_ - config_.epoch_period == 0) {
        std::ofstream epoch_out(config_.json_epoch_name, std::ofstream::out);
        epoch_out << "[";
    }
    for (size_t i = 0; i < ctrls_.size(); i++) {
        ctrls_[i]->PrintEpochStats();
        std::ofstream epoch_out(config_.json_epoch_name, std::ofstream::app);
        epoch_out << "," << std::endl;
    }
#ifdef THERMAL
    thermal_calc_.PrintTransPT(clk_);
#endif  // THERMAL
    return;
}

void BaseDRAMSystem::PrintStats() {
    // Finish epoch output, remove last comma and append ]. Only when this run
    // printed an epoch: otherwise the file, if any, belongs to an earlier run
    // in the same output folder and must not be touched.
    if (clk_ >= static_cast<uint64_t>(config_.epoch_period)) {
        std::ofstream epoch_out(config_.json_epoch_name,
                                std::ios_base::in | std::ios_base::out |
                                    std::ios_base::ate);
        epoch_out.seekp(-2, std::ios_base::cur);
        epoch_out.write("]", 1);
        epoch_out.close();
    }

    std::ofstream json_out(config_.json_stats_name, std::ofstream::out);
    json_out << "{";

    // close it now so that each channel can handle it
    json_out.close();
    for (size_t i = 0; i < ctrls_.size(); i++) {
        ctrls_[i]->PrintFinalStats();
        if (i != ctrls_.size() - 1) {
            std::ofstream chan_out(config_.json_stats_name, std::ofstream::app);
            chan_out << "," << std::endl;
        }
    }
    json_out.open(config_.json_stats_name, std::ofstream::app);
    json_out << "}";

#ifdef THERMAL
    thermal_calc_.PrintFinalPT(clk_);
#endif  // THERMAL
}

void BaseDRAMSystem::ResetStats() {
    for (size_t i = 0; i < ctrls_.size(); i++) {
        ctrls_[i]->ResetStats();
    }
}

void BaseDRAMSystem::RegisterCallbacks(
    std::function<void(uint64_t)> read_callback,
    std::function<void(uint64_t)> write_callback) {
    // TODO this should be propagated to controllers
    read_callback_ = read_callback;
    write_callback_ = write_callback;
}

JedecDRAMSystem::JedecDRAMSystem(Config &config, const std::string &output_dir,
                                 std::function<void(uint64_t)> read_callback,
                                 std::function<void(uint64_t)> write_callback)
    : BaseDRAMSystem(config, output_dir, read_callback, write_callback) {
    if (config_.IsHMC()) {
        std::cerr << "Initialized a memory system with an HMC config file!"
                  << std::endl;
        AbruptExit(__FILE__, __LINE__);
    }

    ctrls_.reserve(config_.channels);
    for (auto i = 0; i < config_.channels; i++) {
#ifdef THERMAL
        ctrls_.push_back(new Controller(i, config_, timing_, thermal_calc_));
#else
        ctrls_.push_back(new Controller(i, config_, timing_));
#endif  // THERMAL
    }
}

JedecDRAMSystem::~JedecDRAMSystem() {
    for (auto it = ctrls_.begin(); it != ctrls_.end(); it++) {
        delete (*it);
    }
}

bool JedecDRAMSystem::WillAcceptTransaction(uint64_t hex_addr,
                                            bool is_write) const {
    int channel = GetChannel(hex_addr);
    return ctrls_[channel]->WillAcceptTransaction(hex_addr, is_write);
}

bool JedecDRAMSystem::AddTransaction(uint64_t hex_addr, bool is_write) {
// Record trace - Record address trace for debugging or other purposes
#ifdef ADDR_TRACE
    address_trace_ << std::hex << hex_addr << std::dec << " "
                   << (is_write ? "WRITE " : "READ ") << clk_ << std::endl;
#endif

    int channel = GetChannel(hex_addr);
    Transaction trans = Transaction(hex_addr, is_write);
    if (!ctrls_[channel]->AddTransaction(trans)) {
        // The caller did not check WillAcceptTransaction() first. Dropping the
        // request silently would leave the caller waiting for a callback that
        // never comes, so stop here.
        std::cerr << "ERROR: AddTransaction(0x" << std::hex << hex_addr
                  << std::dec << ", " << (is_write ? "write" : "read")
                  << ") on channel " << channel << " at cycle " << clk_
                  << ": the " << (is_write ? "write" : "read")
                  << " buffer is full. Call WillAcceptTransaction() before "
                     "every AddTransaction(); GetQueueSize() is a capacity "
                     "hint, not a guarantee that a request will be accepted "
                     "(a write stays in its buffer after its callback)."
                  << std::endl;
        AbruptExit(__FILE__, __LINE__);
    }
    last_req_clk_ = clk_;
    return true;
}

void JedecDRAMSystem::ClockTick() {
    for (size_t i = 0; i < ctrls_.size(); i++) {
        // look ahead and return earlier
        while (true) {
            auto pair = ctrls_[i]->ReturnDoneTrans(clk_);
            if (pair.second == 1) {
                write_callback_(pair.first);
            } else if (pair.second == 0) {
                read_callback_(pair.first);
            } else {
                break;
            }
        }
    }
    for (size_t i = 0; i < ctrls_.size(); i++) {
        ctrls_[i]->ClockTick();
    }
    clk_++;

    if (clk_ % config_.epoch_period == 0) {
        PrintEpochStats();
    }
    return;
}

IdealDRAMSystem::IdealDRAMSystem(Config &config, const std::string &output_dir,
                                 std::function<void(uint64_t)> read_callback,
                                 std::function<void(uint64_t)> write_callback)
    : BaseDRAMSystem(config, output_dir, read_callback, write_callback),
      latency_(config_.ideal_memory_latency) {}

IdealDRAMSystem::~IdealDRAMSystem() {}

bool IdealDRAMSystem::AddTransaction(uint64_t hex_addr, bool is_write) {
    auto trans = Transaction(hex_addr, is_write);
    trans.added_cycle = clk_;
    infinite_buffer_q_.push_back(trans);
    return true;
}

void IdealDRAMSystem::ClockTick() {
    for (auto trans_it = infinite_buffer_q_.begin();
         trans_it != infinite_buffer_q_.end();) {
        if (clk_ - trans_it->added_cycle >= static_cast<uint64_t>(latency_)) {
            if (trans_it->is_write) {
                write_callback_(trans_it->addr);
            } else {
                read_callback_(trans_it->addr);
            }
            trans_it = infinite_buffer_q_.erase(trans_it++);
        }
        if (trans_it != infinite_buffer_q_.end()) {
            ++trans_it;
        }
    }

    clk_++;
    return;
}

}  // namespace dramsim3
