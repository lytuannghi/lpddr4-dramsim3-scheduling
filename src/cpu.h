#ifndef __CPU_H
#define __CPU_H

#include <deque>
#include <fstream>
#include <map>
#include <functional>
#include <random>
#include <string>
#include "json.hpp"
#include "memory_system.h"

namespace dramsim3 {

class CPU {
   public:
    CPU(const std::string& config_file, const std::string& output_dir)
        : memory_system_(
              config_file, output_dir,
              std::bind(&CPU::ReadCallBack, this, std::placeholders::_1),
              std::bind(&CPU::WriteCallBack, this, std::placeholders::_1)),
          clk_(0) {}
    virtual ~CPU() {}
    virtual void ClockTick() = 0;
    // Called by the memory system when a read returns / a write is
    // acknowledged; virtual so that a frontend can measure end-to-end latency.
    virtual void ReadCallBack(uint64_t addr) { return; }
    virtual void WriteCallBack(uint64_t addr) { return; }
    void PrintStats() { memory_system_.PrintStats(); }
    const MemorySystem& Memory() const { return memory_system_; }

    // A trace frontend is finished once every line has been sent; the
    // generators never stop (open loop).
    virtual bool InputFinished() const { return false; }
    // Frontend description for the run summary.
    virtual nlohmann::json InputSummary() const = 0;

   protected:
    MemorySystem memory_system_;
    uint64_t clk_;
};

class RandomCPU : public CPU {
   public:
    using CPU::CPU;
    void ClockTick() override;
    nlohmann::json InputSummary() const override;

   private:
    uint64_t last_addr_;
    bool last_write_ = false;
    std::mt19937_64 gen;
    bool get_next_ = true;
};

class StreamCPU : public CPU {
   public:
    using CPU::CPU;
    void ClockTick() override;
    nlohmann::json InputSummary() const override;

   private:
    uint64_t addr_a_, addr_b_, addr_c_, offset_ = 0;
    std::mt19937_64 gen;
    bool inserted_a_ = false;
    bool inserted_b_ = false;
    bool inserted_c_ = false;
    const uint64_t array_size_ = 2 << 20;  // elements in array
    const int stride_ = 64;                // stride in bytes
};

// Reads a trace one line at a time. Each non-empty line that does not start
// with '#' must be "<hex address> <READ|WRITE> <decimal cycle>"; anything else
// stops the program with "file:line: reason". A UTF-8 byte order mark at the
// start of the file is ignored. Lines that are valid but suspicious are
// counted as warnings.
class TraceReader {
   public:
    // memory_bytes == 0 disables the capacity check
    TraceReader(const std::string& file_name, int request_size_bytes,
                uint64_t memory_bytes);
    // Returns false at the end of the file.
    bool Next(Transaction& trans);

    struct Warning {
        uint64_t count = 0;
        uint64_t first_line = 0;
        void Add(uint64_t line) {
            if (count++ == 0) first_line = line;
        }
    };
    uint64_t lines() const { return line_no_; }
    uint64_t valid() const { return valid_; }
    uint64_t skipped() const { return skipped_; }
    const Warning& cycle_decrease() const { return cycle_decrease_; }
    const Warning& unaligned() const { return unaligned_; }

   private:
    [[noreturn]] void Error(const std::string& reason,
                            const std::string& line) const;
    std::ifstream file_;
    std::string file_name_;
    int request_size_bytes_;
    uint64_t memory_bytes_;
    uint64_t line_no_ = 0;
    uint64_t valid_ = 0;
    uint64_t skipped_ = 0;
    uint64_t last_cycle_ = 0;
    Warning cycle_decrease_;
    Warning unaligned_;
};

class TraceBasedCPU : public CPU {
   public:
    // check_first: validate the whole trace before the first cycle. Only done
    // for a regular file: a pipe or a device can be read only once.
    TraceBasedCPU(const std::string& config_file, const std::string& output_dir,
                  const std::string& trace_file, bool check_first);
    void ClockTick() override;
    void ReadCallBack(uint64_t addr) override;
    bool InputFinished() const override { return trace_finished_; }
    nlohmann::json InputSummary() const override;

   private:
    std::string trace_name_;
    bool checked_first_;
    TraceReader reader_;
    Transaction trans_;
    bool get_next_ = true;
    bool trace_finished_ = false;
    uint64_t finished_clk_ = 0;
    // totals of the check pass over the whole file (when checked_first_)
    uint64_t file_lines_ = 0;
    uint64_t file_valid_ = 0;
    // End-to-end measurements, in memory cycles. accept_delay: cycle the
    // memory accepted the request - cycle in the trace (time waiting while
    // the buffer is full). e2e_read_latency: cycle the read data returned -
    // cycle in the trace (accept delay + controller latency).
    std::map<uint64_t, std::deque<uint64_t> > read_issue_cycles_;
    std::map<uint64_t, uint64_t> accept_delay_;
    std::map<uint64_t, uint64_t> e2e_read_latency_;
    // [other] e2e_split_addr > 0: the same distribution, split into reads
    // below and at or above that address (two traffic sources in one trace,
    // placed in two address ranges), with the cycle of the last return
    uint64_t e2e_split_addr_ = 0;
    std::map<uint64_t, uint64_t> e2e_below_, e2e_above_;
    uint64_t last_return_below_ = 0, last_return_above_ = 0;
};

}  // namespace dramsim3
#endif
