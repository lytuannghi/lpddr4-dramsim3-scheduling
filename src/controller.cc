#include "controller.h"
#include <iomanip>
#include <iostream>
#include <limits>

namespace dramsim3 {

namespace {
const uint64_t kNoCycle = std::numeric_limits<uint64_t>::max();
}  // namespace

#ifdef THERMAL
Controller::Controller(int channel, const Config &config, const Timing &timing,
                       ThermalCalculator &thermal_calc)
#else
Controller::Controller(int channel, const Config &config, const Timing &timing)
#endif  // THERMAL
    : channel_id_(channel),
      clk_(0),
      config_(config),
      simple_stats_(config_, channel_id_),
      channel_state_(config, timing),
      cmd_queue_(channel_id_, config, channel_state_, simple_stats_),
      refresh_(config, channel_state_),
#ifdef THERMAL
      thermal_calc_(thermal_calc),
#endif  // THERMAL
      is_unified_queue_(config.unified_queue),
      unified_queue_cap_(static_cast<size_t>(config.trans_queue_size)),
      read_buffer_cap_(static_cast<size_t>(config.read_buffer_size)),
      write_buffer_cap_(static_cast<size_t>(config.write_buffer_size)),
      row_buf_policy_(config.row_buf_policy == "CLOSE_PAGE"
                          ? RowBufPolicy::CLOSE_PAGE
                          : RowBufPolicy::OPEN_PAGE),
      last_trans_clk_(0),
      write_draining_(0),
      drain_reason_(DrainReason::NONE),
      read_rejects_(0),
      write_rejects_(0),
      last_rw_dir_(-1),
      closed_by_conflict_(config.ranks * config.banks, false),
      row_idle_timeout_(static_cast<uint64_t>(config.row_idle_timeout)),
      last_bank_use_(config.ranks * config.banks, 0),
      first_trans_clk_(kNoCycle),
      last_data_clk_(0),
      occ_samples_(0),
      epoch_occ_samples_(0),
      stall_cycles_(0),
      max_stall_cycles_(0),
      watchdog_tripped_(false) {
    if (is_unified_queue_) {
        unified_queue_.reserve(unified_queue_cap_);
    } else {
        read_buffer_.reserve(read_buffer_cap_);
        write_buffer_.reserve(write_buffer_cap_);
    }

#ifdef CMD_TRACE
    std::string trace_file_name = config_.output_prefix + "ch_" +
                                  std::to_string(channel_id_) + "cmd.trace";
    std::cout << "Command Trace write to " << trace_file_name << std::endl;
    cmd_trace_.open(trace_file_name, std::ofstream::out);
#endif  // CMD_TRACE
}

std::pair<uint64_t, int> Controller::ReturnDoneTrans(uint64_t clk) {
    auto it = return_queue_.begin();
    while (it != return_queue_.end()) {
        if (clk >= it->complete_cycle) {
            if (it->is_write) {
                simple_stats_.Increment("num_writes_done");
            } else {
                simple_stats_.Increment("num_reads_done");
                simple_stats_.AddValue("read_latency", clk_ - it->added_cycle);
                if (!it->forwarded) {
                    simple_stats_.AddValue("dram_read_latency",
                                           clk_ - it->added_cycle);
                }
            }
            auto pair = std::make_pair(it->addr, it->is_write);
            it = return_queue_.erase(it);
            return pair;
        } else {
            ++it;
        }
    }
    return std::make_pair(-1, -1);
}

void Controller::ClockTick() {
    // Sample the queues before this cycle issues or schedules anything: the
    // buffers only grow between ticks (AddTransaction), so this sees their
    // fullest state, e.g. a full write buffer before the drain takes a write.
    SampleOccupancy();

    // update refresh counter
    refresh_.ClockTick();

    bool cmd_issued = false;
    bool rw_issued = false;
    bool on_demand = true;  // false for commands that serve a refresh
    Command cmd;
    if (channel_state_.IsRefreshWaiting()) {
        cmd = cmd_queue_.FinishRefresh();
        on_demand = !cmd.IsValid();
    }

    // cannot find a refresh related command or there's no refresh
    if (!cmd.IsValid()) {
        cmd = cmd_queue_.GetCommandToIssue();
    }

    if (cmd.IsValid()) {
        IssueCommand(cmd, on_demand);
        cmd_issued = true;
        rw_issued = cmd.IsReadWrite();

        if (config_.enable_hbm_dual_cmd) {
            auto second_cmd = cmd_queue_.GetCommandToIssue();
            if (second_cmd.IsValid()) {
                if (second_cmd.IsReadWrite() != cmd.IsReadWrite()) {
                    IssueCommand(second_cmd, true);
                    rw_issued = rw_issued || second_cmd.IsReadWrite();
                    simple_stats_.Increment("hbm_dual_cmds");
                }
            }
        }
    }

    // timeout page policy: close a row nobody has used for a while, in a
    // cycle the command bus is free, so the next access to another row of
    // that bank is a row miss instead of a row conflict
    if (!cmd_issued && row_idle_timeout_ > 0 &&
        !channel_state_.IsRefreshWaiting()) {
        Command pre = IdleRowPrecharge();
        if (pre.IsValid()) {
            IssueCommand(pre, false);
            simple_stats_.Increment("num_timeout_pres");
            cmd_issued = true;
        }
    }

    // power updates pt 1
    for (int i = 0; i < config_.ranks; i++) {
        if (channel_state_.IsRankSelfRefreshing(i)) {
            simple_stats_.IncrementVec("sref_cycles", i);
        } else {
            bool all_idle = channel_state_.IsAllBankIdleInRank(i);
            if (all_idle) {
                simple_stats_.IncrementVec("all_bank_idle_cycles", i);
                channel_state_.rank_idle_cycles[i] += 1;
            } else {
                simple_stats_.IncrementVec("rank_active_cycles", i);
                // reset
                channel_state_.rank_idle_cycles[i] = 0;
            }
        }
    }

    // power updates pt 2: move idle ranks into self-refresh mode to save power
    if (config_.enable_self_refresh && !cmd_issued) {
        for (auto i = 0; i < config_.ranks; i++) {
            if (channel_state_.IsRankSelfRefreshing(i)) {
                // wake up!
                if (!cmd_queue_.rank_q_empty[i]) {
                    auto addr = Address();
                    addr.rank = i;
                    auto cmd = Command(CommandType::SREF_EXIT, addr, -1);
                    cmd = channel_state_.GetReadyCommand(cmd, clk_);
                    if (cmd.IsValid()) {
                        IssueCommand(cmd, true);
                        break;
                    }
                }
            } else {
                // not while a refresh of the rank waits: once in
                // self-refresh its banks cannot take that REFRESH
                if (cmd_queue_.rank_q_empty[i] &&
                    !channel_state_.IsRefreshPending(i) &&
                    channel_state_.rank_idle_cycles[i] >=
                        config_.sref_threshold) {
                    auto addr = Address();
                    addr.rank = i;
                    auto cmd = Command(CommandType::SREF_ENTER, addr, -1);
                    cmd = channel_state_.GetReadyCommand(cmd, clk_);
                    if (cmd.IsValid()) {
                        IssueCommand(cmd, true);
                        break;
                    }
                }
            }
        }
    }

    // watchdog: a READ/WRITE is the only real forward progress, refreshes
    // keep being issued even when the scheduler is stuck
    if (!rw_issued && HasWaitingWork()) {
        stall_cycles_++;
        if (stall_cycles_ > max_stall_cycles_) max_stall_cycles_ = stall_cycles_;
        if (config_.watchdog_cycles > 0 && !watchdog_tripped_ &&
            stall_cycles_ >= static_cast<uint64_t>(config_.watchdog_cycles)) {
            watchdog_tripped_ = true;
            ReportWatchdog();
        }
    } else {
        stall_cycles_ = 0;
    }

    ScheduleTransaction();
    clk_++;
    cmd_queue_.ClockTick();
    simple_stats_.Increment("num_cycles");
    return;
}

bool Controller::HasRoom(bool is_write) const {
    if (is_unified_queue_) {
        return unified_queue_.size() < unified_queue_cap_;
    } else if (!is_write) {
        return read_buffer_.size() < read_buffer_cap_;
    } else {
        return write_buffer_.size() < write_buffer_cap_;
    }
}

bool Controller::WillAcceptTransaction(uint64_t hex_addr, bool is_write) const {
    bool ok = HasRoom(is_write);
    if (!ok) {
        if (is_write) {
            write_rejects_++;
        } else {
            read_rejects_++;
        }
    }
    return ok;
}

bool Controller::AddTransaction(Transaction trans) {
    if (!HasRoom(trans.is_write)) {
        return false;
    }
    trans.added_cycle = clk_;
    trans.forwarded = false;
    simple_stats_.AddValue("interarrival_latency", clk_ - last_trans_clk_);
    last_trans_clk_ = clk_;
    if (first_trans_clk_ == kNoCycle) {
        first_trans_clk_ = clk_;
    }
    if (!config_.IsHMC() && !config_.IsAddressInRange(trans.addr)) {
        // The mapping drops the high bits, so this request aliases onto a
        // lower address. The random/stream generators rely on that and some
        // frontends pass offset physical addresses, so only count it here;
        // the trace reader rejects such addresses.
        simple_stats_.Increment("num_out_of_range_addrs");
    }

    if (trans.is_write) {
        if (pending_wr_q_.count(trans.addr) == 0) {
            pending_wr_q_.insert(std::make_pair(trans.addr, trans));
            if (is_unified_queue_) {
                unified_queue_.push_back(trans);
            } else {
                write_buffer_.push_back(trans);
            }
        } else {
            // a write to the same address is still waiting: it now carries
            // the newer data, so one DRAM write serves both requests
            simple_stats_.Increment("num_write_merges");
        }
        // writes are posted: acknowledged once accepted
        trans.complete_cycle = clk_ + 1;
        return_queue_.push_back(trans);
        return true;
    } else {  // read
        // if in write buffer, use the write buffer value
        if (pending_wr_q_.count(trans.addr) > 0) {
            simple_stats_.Increment("num_write_buf_hits");
            trans.forwarded = true;
            trans.complete_cycle = clk_ + 1;
            return_queue_.push_back(trans);
            return true;
        }
        pending_rd_q_.insert(std::make_pair(trans.addr, trans));
        if (pending_rd_q_.count(trans.addr) == 1) {
            if (is_unified_queue_) {
                unified_queue_.push_back(trans);
            } else {
                read_buffer_.push_back(trans);
            }
        }
        return true;
    }
}

Controller::DrainReason Controller::DrainTrigger() const {
    if (is_unified_queue_ || write_buffer_.empty()) {
        return DrainReason::NONE;
    }
    bool cmd_queue_empty = cmd_queue_.QueueEmpty();
    if (write_buffer_.size() >= write_buffer_cap_) {
        // upper threshold: the buffer is full
        return DrainReason::FULL;
    }
    if (static_cast<int>(write_buffer_.size()) > config_.write_drain_threshold &&
        cmd_queue_empty) {
        // enough writes to batch and nothing else to do in DRAM
        return DrainReason::THRESHOLD;
    }
    if (config_.write_drain_when_idle && read_buffer_.empty() &&
        cmd_queue_empty) {
        // no read is waiting at all: write back whatever is buffered
        return DrainReason::IDLE;
    }
    return DrainReason::NONE;
}

bool Controller::MoveOneRead() {
    for (auto it = read_buffer_.begin(); it != read_buffer_.end(); it++) {
        auto cmd = TransToCommand(*it);
        if (cmd_queue_.WillAcceptCommand(cmd.Rank(), cmd.Bankgroup(),
                                         cmd.Bank())) {
            cmd_queue_.AddCommand(cmd);
            read_buffer_.erase(it);
            return true;
        }
    }
    return false;
}

void Controller::CountDrain() {
    switch (drain_reason_) {
        case DrainReason::FULL:
            simple_stats_.Increment("num_write_drains_full");
            break;
        case DrainReason::THRESHOLD:
            simple_stats_.Increment("num_write_drains_threshold");
            break;
        case DrainReason::IDLE:
            simple_stats_.Increment("num_write_drains_idle");
            break;
        case DrainReason::NONE:
            return;
    }
    drain_reason_ = DrainReason::NONE;
}

void Controller::ScheduleTransaction() {
    // determine whether to schedule read or write
    if (write_draining_ == 0) {
        DrainReason reason = DrainTrigger();
        if (reason != DrainReason::NONE) {
            write_draining_ = write_buffer_.size();
            // counted by CountDrain() once the drain moves its first write
            drain_reason_ = reason;
        }
    }
    // write_drain_cycles counts the cycles in which the scheduler serves the
    // write buffer; a cycle whose drain ends at a WAR conflict below is not
    // one (the drain stops and a read may move instead)
    bool drain_cycle = write_draining_ > 0;

    std::vector<Transaction> &queue =
        is_unified_queue_ ? unified_queue_
                          : write_draining_ > 0 ? write_buffer_ : read_buffer_;
    for (auto it = queue.begin(); it != queue.end(); it++) {
        auto cmd = TransToCommand(*it);
        if (cmd_queue_.WillAcceptCommand(cmd.Rank(), cmd.Bankgroup(),
                                         cmd.Bank())) {
            if (!is_unified_queue_ && cmd.IsWrite()) {
                // Enforce R->W dependency: an older read to the same address
                // must reach DRAM first. Stop draining and let one read move
                // this cycle; otherwise a full write buffer would restart the
                // drain every cycle and the read would never be scheduled.
                if (pending_rd_q_.count(it->addr) > 0) {
                    // A drain that has not moved a write yet did not happen:
                    // drop it uncounted, or a full buffer would count a new
                    // drain on every cycle the conflict lasts.
                    write_draining_ = 0;
                    drain_reason_ = DrainReason::NONE;
                    drain_cycle = false;
                    MoveOneRead();
                    break;
                }
                write_draining_ -= 1;
                CountDrain();
            }
            cmd_queue_.AddCommand(cmd);
            queue.erase(it);
            break;
        }
    }
    if (drain_cycle) {
        simple_stats_.Increment("write_drain_cycles");
    }
}

void Controller::IssueCommand(const Command &cmd, bool on_demand) {
#ifdef CMD_TRACE
    cmd_trace_ << std::left << std::setw(18) << clk_ << " " << cmd << std::endl;
#endif  // CMD_TRACE
#ifdef THERMAL
    // add channel in, only needed by thermal module
    thermal_calc_.UpdateCMDPower(channel_id_, cmd, clk_);
#endif  // THERMAL
    // if read/write, update pending queue and return queue
    if (cmd.IsRead()) {
        auto num_reads = pending_rd_q_.count(cmd.hex_addr);
        if (num_reads == 0) {
            std::cerr << cmd.hex_addr << " not in read queue! " << std::endl;
            exit(1);
        }
        // if there are multiple reads pending return them all
        while (num_reads > 0) {
            auto it = pending_rd_q_.find(cmd.hex_addr);
            it->second.complete_cycle = clk_ + config_.read_delay;
            return_queue_.push_back(it->second);
            pending_rd_q_.erase(it);
            num_reads -= 1;
        }
        if (clk_ + config_.read_delay > last_data_clk_) {
            last_data_clk_ = clk_ + config_.read_delay;
        }
    } else if (cmd.IsWrite()) {
        // there should be only 1 write to the same location at a time
        auto it = pending_wr_q_.find(cmd.hex_addr);
        if (it == pending_wr_q_.end()) {
            std::cerr << cmd.hex_addr << " not in write queue!" << std::endl;
            exit(1);
        }
        auto wr_lat = clk_ - it->second.added_cycle + config_.write_delay;
        simple_stats_.AddValue("write_latency", wr_lat);
        pending_wr_q_.erase(it);
        if (clk_ + config_.write_delay > last_data_clk_) {
            last_data_clk_ = clk_ + config_.write_delay;
        }
    }
    if (cmd.IsReadWrite() || cmd.cmd_type == CommandType::ACTIVATE) {
        last_bank_use_[BankIndex(cmd)] = clk_;
    }
    // must update stats before states (for row hits)
    UpdateCommandStats(cmd, on_demand);
    channel_state_.UpdateTimingAndStates(cmd, clk_);
}

Command Controller::IdleRowPrecharge() const {
    for (int r = 0; r < config_.ranks; r++) {
        if (channel_state_.IsRankSelfRefreshing(r)) continue;
        for (int bg = 0; bg < config_.bankgroups; bg++) {
            for (int b = 0; b < config_.banks_per_group; b++) {
                if (!channel_state_.IsRowOpen(r, bg, b)) continue;
                Address addr(channel_id_, r, bg, b,
                             channel_state_.OpenRow(r, bg, b), 0);
                Command pre(CommandType::PRECHARGE, addr, 0);
                if (clk_ - last_bank_use_[BankIndex(pre)] < row_idle_timeout_) {
                    continue;
                }
                if (cmd_queue_.HasCommandForBank(r, bg, b)) continue;
                Command ready = channel_state_.GetReadyCommand(pre, clk_);
                if (ready.IsValid() &&
                    ready.cmd_type == CommandType::PRECHARGE) {
                    return ready;
                }
            }
        }
    }
    return Command();
}

Command Controller::TransToCommand(const Transaction &trans) {
    auto addr = config_.AddressMapping(trans.addr);
    CommandType cmd_type;
    if (row_buf_policy_ == RowBufPolicy::OPEN_PAGE) {
        cmd_type = trans.is_write ? CommandType::WRITE : CommandType::READ;
    } else {
        cmd_type = trans.is_write ? CommandType::WRITE_PRECHARGE
                                  : CommandType::READ_PRECHARGE;
    }
    return Command(cmd_type, addr, trans.addr);
}

int Controller::QueueUsage() const { return cmd_queue_.QueueUsage(); }

bool Controller::HasWaitingWork() const {
    // Writes sitting in the write buffer while no drain is active are not
    // stalled: the policy is waiting for more writes on purpose.
    return !read_buffer_.empty() || !unified_queue_.empty() ||
           cmd_queue_.QueueUsage() > 0 ||
           (!write_buffer_.empty() &&
            (write_draining_ > 0 || write_buffer_.size() >= write_buffer_cap_));
}

bool Controller::IsIdle() const {
    if (!return_queue_.empty() || !pending_rd_q_.empty() ||
        !read_buffer_.empty() || !unified_queue_.empty() ||
        cmd_queue_.QueueUsage() > 0 || write_draining_ > 0) {
        return false;
    }
    // the last data transfer may still be on the bus: a WRITE burst ends
    // write_delay cycles after its command, and a run that stopped here
    // would end before it
    if (clk_ < last_data_clk_) {
        return false;
    }
    // writes left here are only idle if no drain condition will take them
    return DrainTrigger() == DrainReason::NONE;
}

void Controller::ReportWatchdog() const {
    std::cerr << "ERROR: watchdog: channel " << channel_id_ << " has issued no "
              << "READ/WRITE for " << stall_cycles_
              << " cycles while requests are waiting (clk " << clk_ << ")\n"
              << "  read buffer " << read_buffer_.size() << "/"
              << read_buffer_cap_ << ", write buffer " << write_buffer_.size()
              << "/" << write_buffer_cap_ << ", unified queue "
              << unified_queue_.size() << ", command queue "
              << cmd_queue_.QueueUsage() << "\n"
              << "  write_draining " << write_draining_ << ", pending reads "
              << pending_rd_q_.size() << ", pending writes "
              << pending_wr_q_.size() << ", refresh waiting "
              << (channel_state_.IsRefreshWaiting() ? "yes" : "no") << "\n";
    const std::vector<Transaction> &q =
        is_unified_queue_ ? unified_queue_ : read_buffer_;
    for (size_t i = 0; i < q.size() && i < 4; i++) {
        std::cerr << "  " << (is_unified_queue_ ? "queue" : "read buffer")
                  << "[" << i << "] 0x" << std::hex << q[i].addr << std::dec
                  << (q[i].is_write ? " WRITE" : " READ") << " added at "
                  << q[i].added_cycle << "\n";
    }
    for (size_t i = 0; i < write_buffer_.size() && i < 4; i++) {
        std::cerr << "  write buffer[" << i << "] 0x" << std::hex
                  << write_buffer_[i].addr << std::dec << " added at "
                  << write_buffer_[i].added_cycle
                  << (pending_rd_q_.count(write_buffer_[i].addr) > 0
                          ? " (waits for an older read to the same address)"
                          : "")
                  << "\n";
    }
    std::cerr << "  Increase watchdog_cycles or set it to 0 to disable the "
                 "check."
              << std::endl;
}

void Controller::SampleOccupancy() {
    uint64_t cmdq = static_cast<uint64_t>(cmd_queue_.QueueUsage());
    occ_read_.Sample(read_buffer_.size());
    occ_write_.Sample(write_buffer_.size());
    occ_unified_.Sample(unified_queue_.size());
    occ_cmd_.Sample(cmdq);
    epoch_occ_read_.Sample(read_buffer_.size());
    epoch_occ_write_.Sample(write_buffer_.size());
    epoch_occ_unified_.Sample(unified_queue_.size());
    epoch_occ_cmd_.Sample(cmdq);
    occ_samples_++;
    epoch_occ_samples_++;
}

void Controller::SetPrintTimeStats(bool epoch) {
    // values that live outside SimpleStats are pushed right before a print
    simple_stats_.IncrementBy("num_read_rejects", read_rejects_);
    simple_stats_.IncrementBy("num_write_rejects", write_rejects_);
    read_rejects_ = 0;
    write_rejects_ = 0;

    uint64_t samples = epoch ? epoch_occ_samples_ : occ_samples_;
    auto set_occ = [&](const std::string &name, const Occupancy &o) {
        double avg = samples == 0 ? 0.0
                                  : static_cast<double>(o.sum) /
                                        static_cast<double>(samples);
        simple_stats_.SetCalculated(name + "_occupancy_avg", avg);
        simple_stats_.SetCalculated(name + "_occupancy_max",
                                    static_cast<double>(o.max));
    };
    set_occ("read_buffer", epoch ? epoch_occ_read_ : occ_read_);
    set_occ("write_buffer", epoch ? epoch_occ_write_ : occ_write_);
    set_occ("trans_queue", epoch ? epoch_occ_unified_ : occ_unified_);
    set_occ("cmd_queue", epoch ? epoch_occ_cmd_ : occ_cmd_);
    if (epoch) {
        epoch_occ_read_ = Occupancy();
        epoch_occ_write_ = Occupancy();
        epoch_occ_unified_ = Occupancy();
        epoch_occ_cmd_ = Occupancy();
        epoch_occ_samples_ = 0;
    }

    uint64_t pending_reads = pending_rd_q_.size();
    for (const auto &t : return_queue_) {
        if (!t.is_write) pending_reads++;
    }
    simple_stats_.SetCalculated("pending_reads",
                                static_cast<double>(pending_reads));
    simple_stats_.SetCalculated("pending_writes",
                                static_cast<double>(pending_wr_q_.size()));
    simple_stats_.SetCalculated("max_stall_cycles",
                                static_cast<double>(max_stall_cycles_));
    double active = 0.0;
    if (epoch) {
        active = static_cast<double>(samples);
    } else if (first_trans_clk_ != kNoCycle && last_data_clk_ > first_trans_clk_) {
        active = static_cast<double>(last_data_clk_ - first_trans_clk_);
    }
    simple_stats_.SetCalculated("active_cycles", active);
}

void Controller::PrintEpochStats() {
    SetPrintTimeStats(true);
    simple_stats_.Increment("epoch_num");
    simple_stats_.PrintEpochStats();
#ifdef THERMAL
    for (int r = 0; r < config_.ranks; r++) {
        double bg_energy = simple_stats_.RankBackgroundEnergy(r);
        thermal_calc_.UpdateBackgroundEnergy(channel_id_, r, bg_energy);
    }
#endif  // THERMAL
    return;
}

void Controller::PrintFinalStats() {
    SetPrintTimeStats(false);
    simple_stats_.PrintFinalStats();

#ifdef THERMAL
    for (int r = 0; r < config_.ranks; r++) {
        double bg_energy = simple_stats_.RankBackgroundEnergy(r);
        thermal_calc_.UpdateBackgroundEnergy(channel_id_, r, bg_energy);
    }
#endif  // THERMAL
    return;
}

void Controller::ResetStats() {
    simple_stats_.Reset();
    read_rejects_ = 0;
    write_rejects_ = 0;
    // The bandwidth window restarts. Requests still in flight issue their
    // commands after the reset, so they are counted in the new window, which
    // must then start now and not at the next new request (that window
    // would be too short: bandwidth above peak). A data transfer still on
    // the bus keeps its end cycle (IsIdle() waits for it too).
    bool in_flight = !read_buffer_.empty() || !write_buffer_.empty() ||
                     !unified_queue_.empty() || !pending_rd_q_.empty() ||
                     !pending_wr_q_.empty() || cmd_queue_.QueueUsage() > 0 ||
                     !return_queue_.empty() || last_data_clk_ > clk_;
    first_trans_clk_ = in_flight ? clk_ : kNoCycle;
    if (last_data_clk_ <= clk_) {
        last_data_clk_ = 0;
    }
    occ_read_ = occ_write_ = occ_unified_ = occ_cmd_ = Occupancy();
    epoch_occ_read_ = epoch_occ_write_ = epoch_occ_unified_ = epoch_occ_cmd_ =
        Occupancy();
    occ_samples_ = 0;
    epoch_occ_samples_ = 0;
    max_stall_cycles_ = 0;
}

int Controller::BankIndex(const Command &cmd) const {
    return cmd.Rank() * config_.banks +
           cmd.Bankgroup() * config_.banks_per_group + cmd.Bank();
}

void Controller::UpdateCommandStats(const Command &cmd, bool on_demand) {
    switch (cmd.cmd_type) {
        case CommandType::READ:
        case CommandType::READ_PRECHARGE:
            simple_stats_.Increment("num_read_cmds");
            if (channel_state_.RowHitCount(cmd.Rank(), cmd.Bankgroup(),
                                           cmd.Bank()) != 0) {
                simple_stats_.Increment("num_read_row_hits");
            }
            if (last_rw_dir_ == 1) {
                simple_stats_.Increment("num_wr_to_rd_turnarounds");
            }
            last_rw_dir_ = 0;
            if (cmd.cmd_type == CommandType::READ_PRECHARGE) {
                closed_by_conflict_[BankIndex(cmd)] = false;
            }
            break;
        case CommandType::WRITE:
        case CommandType::WRITE_PRECHARGE:
            simple_stats_.Increment("num_write_cmds");
            if (channel_state_.RowHitCount(cmd.Rank(), cmd.Bankgroup(),
                                           cmd.Bank()) != 0) {
                simple_stats_.Increment("num_write_row_hits");
            }
            if (last_rw_dir_ == 0) {
                simple_stats_.Increment("num_rd_to_wr_turnarounds");
            }
            last_rw_dir_ = 1;
            if (cmd.cmd_type == CommandType::WRITE_PRECHARGE) {
                closed_by_conflict_[BankIndex(cmd)] = false;
            }
            break;
        case CommandType::ACTIVATE:
            simple_stats_.Increment("num_act_cmds");
            if (closed_by_conflict_[BankIndex(cmd)]) {
                simple_stats_.Increment("num_row_conflicts");
            } else {
                simple_stats_.Increment("num_row_misses");
            }
            closed_by_conflict_[BankIndex(cmd)] = false;
            break;
        case CommandType::PRECHARGE:
            simple_stats_.Increment("num_pre_cmds");
            // a scheduler precharge closes a row another request needs to
            // replace; a refresh precharge just closes the bank
            closed_by_conflict_[BankIndex(cmd)] = on_demand;
            break;
        case CommandType::REFRESH:
            simple_stats_.Increment("num_ref_cmds");
            break;
        case CommandType::REFRESH_BANK:
            simple_stats_.Increment("num_refb_cmds");
            break;
        case CommandType::SREF_ENTER:
            simple_stats_.Increment("num_srefe_cmds");
            break;
        case CommandType::SREF_EXIT:
            simple_stats_.Increment("num_srefx_cmds");
            break;
        default:
            AbruptExit(__FILE__, __LINE__);
    }
}

}  // namespace dramsim3
