#ifndef __MEMORY_SYSTEM__H
#define __MEMORY_SYSTEM__H

#include <cstdint>
#include <functional>
#include <string>

#include "configuration.h"
#include "dram_system.h"
#include "hmc.h"

namespace dramsim3 {

// This should be the interface class that deals with CPU
class MemorySystem {
   public:
    MemorySystem(const std::string &config_file, const std::string &output_dir,
                 std::function<void(uint64_t)> read_callback,
                 std::function<void(uint64_t)> write_callback);
    ~MemorySystem();
    void ClockTick();
    void RegisterCallbacks(std::function<void(uint64_t)> read_callback,
                           std::function<void(uint64_t)> write_callback);
    double GetTCK() const;
    int GetBusBits() const;
    int GetBurstLength() const;
    // Per-channel buffer capacity: trans_queue_size in unified mode, otherwise
    // min(read_buffer_size, write_buffer_size). This is a capacity hint, not
    // a safe limit on outstanding requests: a write gets its callback one
    // cycle after it is accepted but stays in the write buffer until it is
    // drained, so a frontend that counts outstanding requests by callbacks
    // undercounts. Call WillAcceptTransaction() before every AddTransaction().
    int GetQueueSize() const;
    // Per-channel read and write buffer capacities. With unified_queue = true
    // reads and writes share one queue and both return its capacity,
    // trans_queue_size; a frontend that limits reads and writes separately by
    // these values could try to queue twice that.
    int GetReadBufferSize() const;
    int GetWriteBufferSize() const;
    // Bytes per request and the mapped capacity in bytes (0 if not known);
    // addresses at or above the capacity alias onto lower addresses.
    int GetRequestSizeBytes() const;
    uint64_t GetMemorySizeBytes() const;
    void PrintStats() const;
    void ResetStats();

    bool WillAcceptTransaction(uint64_t hex_addr, bool is_write) const;
    bool AddTransaction(uint64_t hex_addr, bool is_write);

    // True when no accepted request can still make progress on its own (all
    // reads returned; writes may remain if no drain condition takes them).
    bool IsIdle() const;
    // False once the watchdog has detected that requests stopped moving.
    bool IsHealthy() const;
    // End-of-run totals over all channels as a JSON string; call after
    // PrintStats().
    std::string GetRunSummary() const;

   private:
    // These have to be pointers because Gem5 will try to push this object
    // into container which will invoke a copy constructor, using pointers
    // here is safe
    Config *config_;
    BaseDRAMSystem *dram_system_;
};

MemorySystem* GetMemorySystem(const std::string &config_file, const std::string &output_dir,
                 std::function<void(uint64_t)> read_callback,
                 std::function<void(uint64_t)> write_callback);

}  // namespace dramsim3

#endif
