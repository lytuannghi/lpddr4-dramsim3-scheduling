// refdump: a drmemtrace (drcachesim) external analysis tool that writes the
// data references of a traced program as a compact binary stream.
//
// It is loaded by the drmemtrace launcher through tools/refdump.drcachesim
// (written by setup.sh) and used in online mode:
//
//   REFDUMP_OUT=refs.bin.zst REFDUMP_MAX_INSTRS=M drrun -t drcachesim
//       -simulator_type refdump -trace_after_instrs N -exit_after_tracing R
//       -- prog args
//
// Stream format (little endian), see cache_filter.cc for the reader:
//   header  16 bytes: "REFDUMP1" magic, uint64 reserved (0)
//   record  16 bytes per data reference:
//     uint64 w0 = vaddr (bits 0..47) | size (bits 48..61, saturated at 16383)
//                 | prefetch flag (bit 62) | write flag (bit 63)
//     uint64 w1 = index of the instruction that made the reference, counted
//                 from 0 at the first traced instruction
//
// Instruction counting: every instruction record is one instruction,
// including TRACE_TYPE_INSTR_NO_FETCH, which drmemtrace emits for the second
// and later iterations of a rep-prefixed string instruction. Each such
// iteration therefore counts as one instruction (one core cycle at CPI 1).
// After REFDUMP_MAX_INSTRS instructions the tool ignores the rest of the
// stream. A JSON summary is written to REFDUMP_META.
//
// Build (no CMake needed, the interface is header-only):
//   g++ -std=c++17 -O2 -fPIC -shared -DLINUX -DX86_64
//       -I<DR>/tools/include/drmemtrace -o librefdump_creator.so refdump_tool.cpp

#include "analysis_tool.h"
#include "memref.h"
#include "trace_entry.h"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <set>
#include <string>

using dynamorio::drmemtrace::analysis_tool_t;
using dynamorio::drmemtrace::memref_t;
using dynamorio::drmemtrace::trace_type_t;
using namespace dynamorio::drmemtrace;

namespace {

const uint64_t kAddrMask = (1ULL << 48) - 1;
const uint64_t kMaxSize = (1ULL << 14) - 1;
const size_t kBufRecords = 1 << 16;

class refdump_t : public analysis_tool_t {
public:
    refdump_t()
    {
        const char *out = getenv("REFDUMP_OUT");
        const char *meta = getenv("REFDUMP_META");
        const char *maxi = getenv("REFDUMP_MAX_INSTRS");
        if (out == nullptr || *out == '\0') {
            fail("REFDUMP_OUT is not set");
            return;
        }
        out_path_ = out;
        meta_path_ = meta != nullptr ? meta : "";
        max_instrs_ = maxi != nullptr ? strtoull(maxi, nullptr, 10) : 0;
        size_t n = out_path_.size();
        if (n > 4 && out_path_.compare(n - 4, 4, ".zst") == 0) {
            std::string cmd = "zstd -q -f -T1 -3 -o '" + out_path_ + "'";
            out_ = popen(cmd.c_str(), "w");
            piped_ = true;
        } else {
            out_ = fopen(out_path_.c_str(), "wb");
        }
        if (out_ == nullptr) {
            fail("cannot open " + out_path_);
            return;
        }
        const char magic[16] = { 'R', 'E', 'F', 'D', 'U', 'M', 'P', '1' };
        fwrite(magic, 1, sizeof(magic), out_);
        buf_ = new uint64_t[2 * kBufRecords];
    }

    ~refdump_t() override { delete[] buf_; }

    bool
    process_memref(const memref_t &m) override
    {
        if (done_ || out_ == nullptr)
            return true;
        const trace_type_t t = m.instr.type;
        if (type_is_instr(t) || t == TRACE_TYPE_INSTR_NO_FETCH ||
            t == TRACE_TYPE_INSTR_MAYBE_FETCH) {
            if (max_instrs_ != 0 && instrs_ >= max_instrs_) {
                done_ = true;
                return true;
            }
            if (t == TRACE_TYPE_INSTR_NO_FETCH)
                ++instrs_nofetch_;
            ++instrs_;
            tids_.insert(m.instr.tid);
            return true;
        }
        bool write = t == TRACE_TYPE_WRITE;
        bool prefetch = type_is_prefetch(t) && t != TRACE_TYPE_PREFETCH_INSTR;
        if (t != TRACE_TYPE_READ && !write && !prefetch) {
            if (t == TRACE_TYPE_DATA_FLUSH)
                ++flushes_;
            return true;
        }
        if (instrs_ == 0) // a reference before the first instruction record
            return true;
        uint64_t size = m.data.size == 0 ? 1 : m.data.size;
        if (size > kMaxSize)
            size = kMaxSize;
        if ((uint64_t)m.data.addr > kAddrMask)
            ++high_addr_;
        uint64_t w0 = ((uint64_t)m.data.addr & kAddrMask) | (size << 48) |
            ((uint64_t)prefetch << 62) | ((uint64_t)write << 63);
        buf_[2 * nbuf_] = w0;
        buf_[2 * nbuf_ + 1] = instrs_ - 1;
        if (++nbuf_ == kBufRecords)
            flush();
        if (write)
            ++writes_;
        else if (prefetch)
            ++prefetches_;
        else
            ++reads_;
        return true;
    }

    bool
    print_results() override
    {
        if (out_ == nullptr)
            return false;
        flush();
        int rc = piped_ ? pclose(out_) : fclose(out_);
        out_ = nullptr;
        if (rc != 0) {
            fprintf(stderr, "refdump: closing %s failed (%d)\n", out_path_.c_str(), rc);
            return false;
        }
        char text[1024];
        snprintf(text, sizeof(text),
                 "{\n  \"instructions\": %llu,\n  \"instructions_nofetch\": %llu,\n"
                 "  \"reads\": %llu,\n  \"writes\": %llu,\n  \"prefetches\": %llu,\n"
                 "  \"flushes_ignored\": %llu,\n  \"addresses_above_2^48\": %llu,\n"
                 "  \"threads\": %zu,\n  \"max_instructions\": %llu,\n"
                 "  \"reached_max\": %s\n}\n",
                 (unsigned long long)instrs_, (unsigned long long)instrs_nofetch_,
                 (unsigned long long)reads_, (unsigned long long)writes_,
                 (unsigned long long)prefetches_, (unsigned long long)flushes_,
                 (unsigned long long)high_addr_, tids_.size(),
                 (unsigned long long)max_instrs_,
                 (max_instrs_ != 0 && instrs_ >= max_instrs_) ? "true" : "false");
        fputs(text, stderr);
        if (!meta_path_.empty()) {
            FILE *f = fopen(meta_path_.c_str(), "w");
            if (f == nullptr)
                return false;
            fputs(text, f);
            fclose(f);
        }
        return true;
    }

private:
    void
    fail(const std::string &msg)
    {
        success_ = false;
        error_string_ = "refdump: " + msg;
    }

    void
    flush()
    {
        if (nbuf_ > 0 && out_ != nullptr)
            fwrite(buf_, sizeof(uint64_t), 2 * nbuf_, out_);
        nbuf_ = 0;
    }

    std::string out_path_, meta_path_;
    FILE *out_ = nullptr;
    bool piped_ = false;
    uint64_t *buf_ = nullptr;
    size_t nbuf_ = 0;
    uint64_t max_instrs_ = 0;
    bool done_ = false;
    uint64_t instrs_ = 0, instrs_nofetch_ = 0;
    uint64_t reads_ = 0, writes_ = 0, prefetches_ = 0, flushes_ = 0, high_addr_ = 0;
    std::set<int64_t> tids_;
};

} // namespace

extern "C" __attribute__((visibility("default"))) const char *
get_tool_name()
{
    return "refdump";
}

extern "C" __attribute__((visibility("default"))) analysis_tool_t *
analysis_tool_create()
{
    return new refdump_t();
}
