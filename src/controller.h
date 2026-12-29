#ifndef __CONTROLLER_H
#define __CONTROLLER_H

#include <fstream>
#include <map>
#include <unordered_set>
#include <vector>
#include "channel_state.h"
#include "command_queue.h"
#include "common.h"
#include "refresh.h"
#include "simple_stats.h"

#ifdef THERMAL
#include "thermal.h"
#endif  // THERMAL

namespace dramsim3 {

enum class RowBufPolicy { OPEN_PAGE, CLOSE_PAGE, SIZE };

class Controller {
   public:
#ifdef THERMAL
    Controller(int channel, const Config &config, const Timing &timing,
               ThermalCalculator &thermalcalc);
#else
    Controller(int channel, const Config &config, const Timing &timing);
#endif  // THERMAL
    void ClockTick();
    // For the frontend: true if the target buffer has room. A false return
    // is a refused request and counts in num_read_rejects/num_write_rejects.
    bool WillAcceptTransaction(uint64_t hex_addr, bool is_write) const;
    // The same capacity check without counting a reject, for internal
    // callers that retry every cycle (the HMC crossbar feeding a vault).
    bool HasRoom(bool is_write) const;
    // Returns false (and drops nothing) if the target buffer is full; callers
    // must check WillAcceptTransaction() first.
    bool AddTransaction(Transaction trans);
    int QueueUsage() const;
    // Stats output
    void PrintEpochStats();
    void PrintFinalStats();
    void ResetStats();
    std::pair<uint64_t, int> ReturnDoneTrans(uint64_t clock);

    // True when nothing will happen any more without new requests: all reads
    // returned, command queues empty, the last DRAM data transfer has ended,
    // and any writes left in the write buffer are writes that no drain
    // condition will pick up.
    bool IsIdle() const;
    // True once the watchdog has detected a stall (see watchdog_cycles).
    bool WatchdogTripped() const { return watchdog_tripped_; }
    const SimpleStats &Stats() const { return simple_stats_; }
    // first cycle a request was accepted (max uint64 if none) and the cycle
    // the last DRAM data transfer ends, for bandwidth windows
    uint64_t FirstRequestCycle() const { return first_trans_clk_; }
    uint64_t LastDataCycle() const { return last_data_clk_; }

    int channel_id_;

   private:
    uint64_t clk_;
    const Config &config_;
    SimpleStats simple_stats_;
    ChannelState channel_state_;
    CommandQueue cmd_queue_;
    Refresh refresh_;

#ifdef THERMAL
    ThermalCalculator &thermal_calc_;
#endif  // THERMAL

    // queues that take transactions from the CPU side
    bool is_unified_queue_;
    std::vector<Transaction> unified_queue_;
    std::vector<Transaction> read_buffer_;
    std::vector<Transaction> write_buffer_;
    size_t unified_queue_cap_;
    size_t read_buffer_cap_;
    size_t write_buffer_cap_;

    // transactions that are not completed, use map for convenience
    std::multimap<uint64_t, Transaction> pending_rd_q_;
    std::multimap<uint64_t, Transaction> pending_wr_q_;

    // completed transactions
    std::vector<Transaction> return_queue_;

    // row buffer policy
    RowBufPolicy row_buf_policy_;

#ifdef CMD_TRACE
    std::ofstream cmd_trace_;
#endif  // CMD_TRACE

    // used to calculate inter-arrival latency
    uint64_t last_trans_clk_;

    // transaction queueing
    int write_draining_;
    void ScheduleTransaction();
    bool MoveOneRead();
    enum class DrainReason { NONE, FULL, THRESHOLD, IDLE };
    // which write drain condition holds now (separate queues only)
    DrainReason DrainTrigger() const;
    // condition that started the current drain, until the drain is counted
    // in num_write_drains_* (when its first write moves to the command
    // queue); NONE once counted or when no drain is pending
    DrainReason drain_reason_;
    void CountDrain();
    void IssueCommand(const Command &tmp_cmd, bool on_demand);
    Command TransToCommand(const Transaction &trans);
    void UpdateCommandStats(const Command &cmd, bool on_demand);
    int BankIndex(const Command &cmd) const;
    // OPEN_PAGE with row_idle_timeout > 0: a PRECHARGE for a bank whose row
    // has been open and unused for row_idle_timeout cycles, with no command
    // for that bank in the command queue; invalid when no bank qualifies
    Command IdleRowPrecharge() const;

    // measurement state that is not a plain counter
    mutable uint64_t read_rejects_;   // refused WillAcceptTransaction calls
    mutable uint64_t write_rejects_;  // (const method, flushed at print time)
    int last_rw_dir_;                 // -1 none, 0 read, 1 write
    std::vector<bool> closed_by_conflict_;  // per bank, for miss/conflict
    uint64_t row_idle_timeout_;             // 0: rows stay open (OPEN_PAGE)
    std::vector<uint64_t> last_bank_use_;   // per bank, last ACT/READ/WRITE
    uint64_t first_trans_clk_;
    uint64_t last_data_clk_;
    struct Occupancy {
        uint64_t sum = 0;
        uint64_t max = 0;
        void Sample(uint64_t v) {
            sum += v;
            if (v > max) max = v;
        }
    };
    Occupancy occ_read_, occ_write_, occ_unified_, occ_cmd_;
    Occupancy epoch_occ_read_, epoch_occ_write_, epoch_occ_unified_,
        epoch_occ_cmd_;
    uint64_t occ_samples_;
    uint64_t epoch_occ_samples_;
    void SampleOccupancy();
    void SetPrintTimeStats(bool epoch);

    // watchdog
    uint64_t stall_cycles_;
    uint64_t max_stall_cycles_;
    bool watchdog_tripped_;
    bool HasWaitingWork() const;
    void ReportWatchdog() const;
};
}  // namespace dramsim3
#endif
