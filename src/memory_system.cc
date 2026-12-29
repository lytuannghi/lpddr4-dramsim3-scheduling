#include "memory_system.h"

#include <algorithm>

namespace dramsim3 {
MemorySystem::MemorySystem(const std::string &config_file,
                           const std::string &output_dir,
                           std::function<void(uint64_t)> read_callback,
                           std::function<void(uint64_t)> write_callback)
    : config_(new Config(config_file, output_dir)) {
    // TODO: ideal memory type?
    if (config_->IsHMC()) {
        dram_system_ = new HMCMemorySystem(*config_, output_dir, read_callback,
                                           write_callback);
    } else {
        dram_system_ = new JedecDRAMSystem(*config_, output_dir, read_callback,
                                           write_callback);
    }
}

MemorySystem::~MemorySystem() {
    delete (dram_system_);
    delete (config_);
}

void MemorySystem::ClockTick() { dram_system_->ClockTick(); }

double MemorySystem::GetTCK() const { return config_->tCK; }

int MemorySystem::GetBusBits() const { return config_->bus_width; }

int MemorySystem::GetBurstLength() const { return config_->BL; }

// A capacity hint only, not a safe outstanding-request limit (posted writes
// stay buffered after their callback); see the comment in memory_system.h.
int MemorySystem::GetQueueSize() const {
    if (config_->unified_queue) {
        return config_->trans_queue_size;
    }
    return std::min(config_->read_buffer_size, config_->write_buffer_size);
}

// In unified mode reads and writes share one queue, so GetReadBufferSize()
// and GetWriteBufferSize() both return that one shared capacity, not two
// separate ones.
int MemorySystem::GetReadBufferSize() const {
    return config_->unified_queue ? config_->trans_queue_size
                                  : config_->read_buffer_size;
}

int MemorySystem::GetWriteBufferSize() const {
    return config_->unified_queue ? config_->trans_queue_size
                                  : config_->write_buffer_size;
}

int MemorySystem::GetRequestSizeBytes() const {
    return config_->request_size_bytes;
}

uint64_t MemorySystem::GetMemorySizeBytes() const {
    if (config_->IsHMC() || config_->address_bits >= 64) {
        return 0;
    }
    return 1ULL << config_->address_bits;
}

bool MemorySystem::IsIdle() const { return dram_system_->IsIdle(); }

bool MemorySystem::IsHealthy() const { return dram_system_->IsHealthy(); }

std::string MemorySystem::GetRunSummary() const {
    return dram_system_->GetRunSummary().dump();
}

void MemorySystem::RegisterCallbacks(
    std::function<void(uint64_t)> read_callback,
    std::function<void(uint64_t)> write_callback) {
    dram_system_->RegisterCallbacks(read_callback, write_callback);
}

bool MemorySystem::WillAcceptTransaction(uint64_t hex_addr,
                                         bool is_write) const {
    return dram_system_->WillAcceptTransaction(hex_addr, is_write);
}

bool MemorySystem::AddTransaction(uint64_t hex_addr, bool is_write) {
    return dram_system_->AddTransaction(hex_addr, is_write);
}

void MemorySystem::PrintStats() const { dram_system_->PrintStats(); }

void MemorySystem::ResetStats() { dram_system_->ResetStats(); }

MemorySystem* GetMemorySystem(const std::string &config_file, const std::string &output_dir,
                 std::function<void(uint64_t)> read_callback,
                 std::function<void(uint64_t)> write_callback) {
    return new MemorySystem(config_file, output_dir, read_callback, write_callback);
}
}  // namespace dramsim3

// This function can be used by autoconf AC_CHECK_LIB since
// apparently it can't detect C++ functions.
// Basically just an entry in the symbol table
extern "C" {
void libdramsim3_is_present(void) { ; }
}
