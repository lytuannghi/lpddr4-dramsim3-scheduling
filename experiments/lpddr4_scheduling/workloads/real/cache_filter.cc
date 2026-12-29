// cache_filter: turn the data-reference stream of a program (written by the
// refdump drmemtrace tool) into a DRAMsim3 trace of the DRAM requests that a
// private two-level write-back cache would send to memory.
//
// Model (all sizes are options, the defaults are the M8 setup):
//   - L1D 32 KiB 8-way and L2 1 MiB 16-way, 64-byte lines, true LRU,
//     write-back, write-allocate, non-inclusive (an L2 eviction does not
//     invalidate the L1 copy).
//   - An access that misses L1 looks up L2; an L2 miss is a DRAM READ of the
//     64-byte line and fills L2 and L1. A dirty L1 victim is written into L2
//     (allocated there without a DRAM read: the whole line is written). A dirty
//     L2 victim is a DRAM WRITE of that line.
//   - A reference that crosses a line boundary touches every line it covers.
//     Software prefetches are treated as loads. Instruction fetches are not in
//     the stream (instruction-cache misses are ignored).
//   - Virtual 4 KiB pages get physical frames inside the memory (default
//     1 GiB) from a seeded random permutation of all frames: the first touch of
//     a page takes the next frame of the permutation, like an allocator that
//     hands out random free frames. Offsets inside a page are kept.
//   - Timing: instruction i (counted from the end of the warm-up) issues at
//     i * instr_ps picoseconds (1 GHz core, CPI 1 by default) and a request it
//     causes is stamped with DRAM cycle floor(i * instr_ps / tck_ps). A READ
//     and the WRITE of the victim it evicts get the same cycle (READ first).
//   - The first --warmup-instrs instructions only warm the caches and the page
//     table; requests are written for the next --window-instrs instructions.
//
// Input: the refdump stream on stdin or --in FILE (16-byte header, then
// 16-byte records, see refdump_tool.cpp). Output: --out FILE, one request per
// line "0x<hex address> READ|WRITE <cycle>", and --stats FILE (JSON).
//
// C++11, no dependencies:  g++ -std=c++11 -O2 -o cache_filter cache_filter.cc

#include <cinttypes>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {

struct Options {
    std::string in = "-";
    std::string out;
    std::string stats;
    uint64_t line = 64;
    uint64_t l1_size = 32 * 1024;
    uint64_t l1_ways = 8;
    uint64_t l2_size = 1024 * 1024;
    uint64_t l2_ways = 16;
    uint64_t page = 4096;
    uint64_t mem = 1ULL << 30;
    uint64_t seed = 1;
    uint64_t warmup = 0;
    uint64_t window = 0;  // 0: until the end of the stream
    uint64_t stream_instrs = 0;  // instructions in the stream (refdump meta)
    double instr_ps = 1000.0;  // 1 GHz core, CPI 1
    double tck_ps = 937.5;     // LPDDR4-2133
};

void Usage(const char *argv0) {
    fprintf(stderr,
            "usage: %s --out TRACE [--in REFS|-] [--stats JSON]\n"
            "  [--line 64] [--l1-size 32768] [--l1-ways 8] [--l2-size 1048576]\n"
            "  [--l2-ways 16] [--page 4096] [--mem 1073741824] [--seed 1]\n"
            "  [--warmup-instrs 0] [--window-instrs 0] [--stream-instrs 0]\n"
            "  [--instr-ps 1000] [--tck-ps 937.5]\n",
            argv0);
    exit(2);
}

bool IsPow2(uint64_t x) { return x != 0 && (x & (x - 1)) == 0; }

// A set-associative cache with true LRU (per-line last-use stamp).
class Cache {
   public:
    struct Victim {
        bool valid;
        bool dirty;
        uint64_t line;
    };

    Cache(uint64_t size, uint64_t ways, uint64_t line)
        : ways_(ways), sets_(size / line / ways) {
        if (!IsPow2(sets_) || sets_ * ways * line != size) {
            fprintf(stderr, "cache %" PRIu64 " B %" PRIu64
                    "-way: the number of sets must be a power of two\n",
                    size, ways);
            exit(2);
        }
        tag_.assign(sets_ * ways_, 0);
        stamp_.assign(sets_ * ways_, 0);
        flags_.assign(sets_ * ways_, 0);
    }

    // Returns true on a hit and updates LRU (and dirty if write).
    bool Lookup(uint64_t line, bool write) {
        uint64_t base = (line & (sets_ - 1)) * ways_;
        for (uint64_t w = base; w < base + ways_; ++w) {
            if ((flags_[w] & kValid) && tag_[w] == line) {
                stamp_[w] = ++clock_;
                if (write) flags_[w] |= kDirty;
                return true;
            }
        }
        return false;
    }

    // Inserts a line that is not present; returns the evicted line, if any.
    Victim Insert(uint64_t line, bool dirty) {
        uint64_t base = (line & (sets_ - 1)) * ways_;
        uint64_t pick = base;
        for (uint64_t w = base; w < base + ways_; ++w) {
            if (!(flags_[w] & kValid)) {
                pick = w;
                break;
            }
            if (stamp_[w] < stamp_[pick]) pick = w;
        }
        Victim v = {(flags_[pick] & kValid) != 0, (flags_[pick] & kDirty) != 0,
                    tag_[pick]};
        tag_[pick] = line;
        stamp_[pick] = ++clock_;
        flags_[pick] = kValid | (dirty ? kDirty : 0);
        return v;
    }

    uint64_t CountFlag(uint8_t f) const {
        uint64_t n = 0;
        for (size_t i = 0; i < flags_.size(); ++i) n += (flags_[i] & f) ? 1 : 0;
        return n;
    }
    uint64_t Valid() const { return CountFlag(kValid); }
    uint64_t Dirty() const { return CountFlag(kDirty); }
    uint64_t Lines() const { return flags_.size(); }

   private:
    static const uint8_t kValid = 1, kDirty = 2;
    uint64_t ways_, sets_;
    uint64_t clock_ = 0;
    std::vector<uint64_t> tag_, stamp_;
    std::vector<uint8_t> flags_;
};

// Seeded random page allocator: frame k of a fixed random permutation of all
// frames goes to the k-th distinct page touched. The permutation uses
// mt19937_64 (standardised output) and an explicit unbiased Fisher-Yates
// shuffle, so it is the same with every C++11 library.
class PageMap {
   public:
    PageMap(uint64_t frames, uint64_t seed)
        : perm_(frames), in_window_(frames, false) {
        std::mt19937_64 rng(seed);
        for (uint64_t i = 0; i < frames; ++i) perm_[i] = i;
        for (uint64_t i = frames - 1; i > 0; --i) {
            uint64_t j = Below(rng, i + 1);
            uint64_t t = perm_[i];
            perm_[i] = perm_[j];
            perm_[j] = t;
        }
        map_.reserve(1 << 16);
    }

    uint64_t Frame(uint64_t vpage) {
        if (vpage == last_vpage_) return last_frame_;
        std::unordered_map<uint64_t, uint64_t>::iterator it = map_.find(vpage);
        if (it != map_.end()) {
            last_vpage_ = vpage;
            last_frame_ = it->second;
            return it->second;
        }
        if (next_ >= perm_.size()) {
            fprintf(stderr,
                    "error: the program touched more than %zu pages: the "
                    "footprint does not fit the memory\n",
                    perm_.size());
            exit(1);
        }
        uint64_t f = perm_[next_++];
        map_.insert(std::make_pair(vpage, f));
        last_vpage_ = vpage;
        last_frame_ = f;
        return f;
    }

    // Marks a frame as touched inside the output window.
    void MarkWindow(uint64_t frame) {
        if (!in_window_[frame]) {
            in_window_[frame] = true;
            ++window_pages_;
        }
    }

    uint64_t Pages() const { return next_; }
    uint64_t WindowPages() const { return window_pages_; }

   private:
    static uint64_t Below(std::mt19937_64 &rng, uint64_t n) {
        // Rejection sampling: accept x below the largest multiple of n that
        // fits in 2^64, so that x % n is unbiased.
        uint64_t limit = UINT64_MAX - (UINT64_MAX % n + 1) % n;
        uint64_t x;
        do {
            x = rng();
        } while (x > limit);
        return x % n;
    }

    std::vector<uint64_t> perm_;
    std::vector<bool> in_window_;
    std::unordered_map<uint64_t, uint64_t> map_;
    uint64_t next_ = 0, window_pages_ = 0;
    uint64_t last_vpage_ = UINT64_MAX, last_frame_ = 0;
};

struct Stats {
    uint64_t refs = 0, ref_reads = 0, ref_writes = 0, ref_prefetches = 0;
    uint64_t line_accesses = 0, l1_hits = 0, l1_misses = 0;
    uint64_t l2_hits = 0, l2_misses = 0, l1_writebacks = 0, l2_wb_allocs = 0;
    uint64_t dram_reads = 0, dram_writes = 0, last_cycle = 0;
};

class Filter {
   public:
    explicit Filter(const Options &o)
        : o_(o),
          l1_(o.l1_size, o.l1_ways, o.line),
          l2_(o.l2_size, o.l2_ways, o.line),
          pages_(o.mem / o.page, o.seed),
          line_shift_(Log2(o.line)),
          page_shift_(Log2(o.page)) {
        out_ = fopen(o.out.c_str(), "w");
        if (out_ == NULL) {
            perror(o.out.c_str());
            exit(1);
        }
        setvbuf(out_, NULL, _IOFBF, 1 << 22);
    }

    // One data reference of instruction idx (counted from the stream start).
    // Returns false once the window is over.
    bool Ref(uint64_t vaddr, uint64_t size, bool write, bool prefetch,
             uint64_t idx) {
        if (o_.window != 0 && idx >= o_.warmup + o_.window) return false;
        bool in_window = idx >= o_.warmup;
        if (in_window && !started_) {
            started_ = true;
            warm_ = cur_;
            l2_valid_at_start_ = l2_.Valid();
            pages_at_start_ = pages_.Pages();
            cur_ = Stats();
        }
        last_idx_ = idx;
        cur_.refs++;
        if (write)
            cur_.ref_writes++;
        else if (prefetch)
            cur_.ref_prefetches++;
        else
            cur_.ref_reads++;
        uint64_t first = vaddr >> line_shift_;
        uint64_t last = (vaddr + size - 1) >> line_shift_;
        uint64_t cycle = in_window ? Cycle(idx - o_.warmup) : 0;
        for (uint64_t vl = first; vl <= last; ++vl) {
            uint64_t vbyte = vl << line_shift_;
            uint64_t frame = pages_.Frame(vbyte >> page_shift_);
            uint64_t pline =
                ((frame << page_shift_) | (vbyte & (o_.page - 1))) >> line_shift_;
            if (in_window) pages_.MarkWindow(frame);
            Access(pline, write, in_window, cycle);
        }
        return true;
    }

    void Finish(const char *stream_name) {
        if (!started_) {  // the stream ended inside the warm-up
            warm_ = cur_;
            cur_ = Stats();
        }
        if (fclose(out_) != 0) {
            perror(o_.out.c_str());
            exit(1);
        }
        if (o_.stats.empty()) return;
        FILE *f = fopen(o_.stats.c_str(), "w");
        if (f == NULL) {
            perror(o_.stats.c_str());
            exit(1);
        }
        // Instructions of the window: from the stream length if known (the
        // window may end with instructions that make no reference), else up
        // to the last reference.
        uint64_t end = o_.stream_instrs ? o_.stream_instrs : last_idx_ + 1;
        if (o_.window != 0 && end > o_.warmup + o_.window)
            end = o_.warmup + o_.window;
        uint64_t win_instrs = end > o_.warmup ? end - o_.warmup : 0;
        double kinstr = win_instrs / 1000.0;
        uint64_t req = cur_.dram_reads + cur_.dram_writes;
        double span_ns = win_instrs * o_.instr_ps / 1000.0;
        fprintf(f, "{\n");
        fprintf(f, "  \"input\": \"%s\",\n", stream_name);
        fprintf(f,
                "  \"config\": {\"line\": %" PRIu64 ", \"l1_size\": %" PRIu64
                ", \"l1_ways\": %" PRIu64 ", \"l2_size\": %" PRIu64
                ", \"l2_ways\": %" PRIu64 ", \"page\": %" PRIu64
                ", \"mem\": %" PRIu64 ", \"seed\": %" PRIu64
                ", \"warmup_instrs\": %" PRIu64 ", \"window_instrs\": %" PRIu64
                ", \"instr_ps\": %.4f, \"tck_ps\": %.4f, \"replacement\": \"LRU\""
                ", \"write_policy\": \"write-back, write-allocate\""
                ", \"inclusion\": \"non-inclusive\"},\n",
                o_.line, o_.l1_size, o_.l1_ways, o_.l2_size, o_.l2_ways, o_.page,
                o_.mem, o_.seed, o_.warmup, o_.window, o_.instr_ps, o_.tck_ps);
        fprintf(f, "  \"window_started\": %s,\n", started_ ? "true" : "false");
        fprintf(f, "  \"window_instructions\": %" PRIu64 ",\n", win_instrs);
        fprintf(f, "  \"l2_valid_lines_at_window_start\": %" PRIu64
                ", \"l2_lines\": %" PRIu64 ",\n",
                l2_valid_at_start_, l2_.Lines());
        PrintStats(f, "warmup", warm_);
        PrintStats(f, "window", cur_);
        fprintf(f, "  \"requests\": %" PRIu64 ",\n", req);
        fprintf(f, "  \"reads\": %" PRIu64 ",\n  \"writes\": %" PRIu64 ",\n",
                cur_.dram_reads, cur_.dram_writes);
        fprintf(f, "  \"read_fraction\": %.4f,\n",
                req ? (double)cur_.dram_reads / req : 0.0);
        fprintf(f, "  \"llc_mpki\": %.3f,\n",
                kinstr > 0 ? cur_.l2_misses / kinstr : 0.0);
        fprintf(f, "  \"dram_requests_per_kilo_instr\": %.3f,\n",
                kinstr > 0 ? req / kinstr : 0.0);
        fprintf(f, "  \"l1_miss_rate\": %.4f,\n",
                cur_.line_accesses ? (double)cur_.l1_misses / cur_.line_accesses
                                   : 0.0);
        fprintf(f, "  \"l2_local_miss_rate\": %.4f,\n",
                cur_.l1_misses ? (double)cur_.l2_misses / cur_.l1_misses : 0.0);
        fprintf(f, "  \"last_cycle\": %" PRIu64 ",\n", cur_.last_cycle);
        fprintf(f, "  \"offered_bandwidth_gbps\": %.3f,\n",
                span_ns > 0 ? req * (double)o_.line / span_ns : 0.0);
        fprintf(f, "  \"pages_touched_total\": %" PRIu64 ",\n", pages_.Pages());
        fprintf(f, "  \"pages_touched_before_window\": %" PRIu64 ",\n",
                pages_at_start_);
        fprintf(f, "  \"pages_touched_in_window\": %" PRIu64 ",\n",
                pages_.WindowPages());
        fprintf(f, "  \"window_footprint_mib\": %.3f,\n",
                pages_.WindowPages() * (double)o_.page / (1 << 20));
        fprintf(f, "  \"dram_distinct_lines\": %zu,\n", dram_lines_.size());
        fprintf(f, "  \"dram_footprint_mib\": %.3f,\n",
                dram_lines_.size() * (double)o_.line / (1 << 20));
        fprintf(f, "  \"dram_distinct_pages\": %zu,\n", dram_pages_.size());
        fprintf(f, "  \"dirty_lines_left_l1\": %" PRIu64
                ", \"dirty_lines_left_l2\": %" PRIu64 "\n",
                l1_.Dirty(), l2_.Dirty());
        fprintf(f, "}\n");
        fclose(f);
    }

   private:
    static uint64_t Log2(uint64_t x) {
        if (!IsPow2(x)) {
            fprintf(stderr, "error: %" PRIu64 " is not a power of two\n", x);
            exit(2);
        }
        uint64_t n = 0;
        while ((1ULL << n) < x) ++n;
        return n;
    }

    uint64_t Cycle(uint64_t i) const {
        return (uint64_t)std::floor((long double)i * o_.instr_ps / o_.tck_ps);
    }

    void Emit(uint64_t pline, bool write, uint64_t cycle) {
        uint64_t addr = pline << line_shift_;
        fprintf(out_, "0x%08" PRIX64 " %s %" PRIu64 "\n", addr,
                write ? "WRITE" : "READ", cycle);
        if (write)
            cur_.dram_writes++;
        else
            cur_.dram_reads++;
        cur_.last_cycle = cycle;
        dram_lines_.insert(pline);
        dram_pages_.insert(addr / o_.page);
    }

    void Access(uint64_t pline, bool write, bool emit, uint64_t cycle) {
        cur_.line_accesses++;
        if (l1_.Lookup(pline, write)) {
            cur_.l1_hits++;
            return;
        }
        cur_.l1_misses++;
        if (l2_.Lookup(pline, false)) {
            cur_.l2_hits++;
        } else {
            cur_.l2_misses++;
            if (emit) Emit(pline, false, cycle);
            Cache::Victim v = l2_.Insert(pline, false);
            if (v.valid && v.dirty && emit) Emit(v.line, true, cycle);
        }
        Cache::Victim v1 = l1_.Insert(pline, write);
        if (v1.valid && v1.dirty) {
            cur_.l1_writebacks++;
            if (!l2_.Lookup(v1.line, true)) {
                cur_.l2_wb_allocs++;
                Cache::Victim v2 = l2_.Insert(v1.line, true);
                if (v2.valid && v2.dirty && emit) Emit(v2.line, true, cycle);
            }
        }
    }

    static void PrintStats(FILE *f, const char *name, const Stats &s) {
        fprintf(f,
                "  \"%s\": {\"refs\": %" PRIu64 ", \"ref_reads\": %" PRIu64
                ", \"ref_writes\": %" PRIu64 ", \"ref_prefetches\": %" PRIu64
                ", \"line_accesses\": %" PRIu64 ", \"l1_hits\": %" PRIu64
                ", \"l1_misses\": %" PRIu64 ", \"l2_hits\": %" PRIu64
                ", \"l2_misses\": %" PRIu64 ", \"l1_writebacks\": %" PRIu64
                ", \"l2_writeback_allocations\": %" PRIu64 "},\n",
                name, s.refs, s.ref_reads, s.ref_writes, s.ref_prefetches,
                s.line_accesses, s.l1_hits, s.l1_misses, s.l2_hits, s.l2_misses,
                s.l1_writebacks, s.l2_wb_allocs);
    }

    Options o_;
    Cache l1_, l2_;
    PageMap pages_;
    uint64_t line_shift_, page_shift_;
    FILE *out_;
    bool started_ = false;
    Stats warm_, cur_;
    uint64_t l2_valid_at_start_ = 0, pages_at_start_ = 0;
    uint64_t last_idx_ = 0;
    std::unordered_set<uint64_t> dram_lines_, dram_pages_;
};

uint64_t ParseU64(const char *s) {
    char *end = NULL;
    double d = strtod(s, &end);  // accepts 1e6 and 1048576
    if (end == s || *end != '\0' || d < 0) {
        fprintf(stderr, "error: bad number '%s'\n", s);
        exit(2);
    }
    return (uint64_t)llround(d);
}

}  // namespace

int main(int argc, char **argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (i + 1 >= argc) Usage(argv[0]);
        const char *v = argv[++i];
        if (a == "--in") o.in = v;
        else if (a == "--out") o.out = v;
        else if (a == "--stats") o.stats = v;
        else if (a == "--line") o.line = ParseU64(v);
        else if (a == "--l1-size") o.l1_size = ParseU64(v);
        else if (a == "--l1-ways") o.l1_ways = ParseU64(v);
        else if (a == "--l2-size") o.l2_size = ParseU64(v);
        else if (a == "--l2-ways") o.l2_ways = ParseU64(v);
        else if (a == "--page") o.page = ParseU64(v);
        else if (a == "--mem") o.mem = ParseU64(v);
        else if (a == "--seed") o.seed = ParseU64(v);
        else if (a == "--warmup-instrs") o.warmup = ParseU64(v);
        else if (a == "--window-instrs") o.window = ParseU64(v);
        else if (a == "--stream-instrs") o.stream_instrs = ParseU64(v);
        else if (a == "--instr-ps") o.instr_ps = strtod(v, NULL);
        else if (a == "--tck-ps") o.tck_ps = strtod(v, NULL);
        else Usage(argv[0]);
    }
    if (o.out.empty() || o.instr_ps <= 0 || o.tck_ps <= 0 || o.page < o.line ||
        o.mem % o.page != 0)
        Usage(argv[0]);

    FILE *in = o.in == "-" ? stdin : fopen(o.in.c_str(), "rb");
    if (in == NULL) {
        perror(o.in.c_str());
        return 1;
    }
    char magic[16];
    if (fread(magic, 1, sizeof(magic), in) != sizeof(magic) ||
        memcmp(magic, "REFDUMP1", 8) != 0) {
        fprintf(stderr, "error: %s is not a refdump stream\n", o.in.c_str());
        return 1;
    }
    Filter filter(o);
    const size_t kRec = 1 << 16;
    std::vector<uint64_t> buf(2 * kRec);
    uint64_t prev_idx = 0, nrec = 0;
    bool more = true;
    while (more) {
        size_t n = fread(buf.data(), 16, kRec, in);
        if (n == 0) break;
        for (size_t r = 0; r < n; ++r) {
            uint64_t w0 = buf[2 * r], idx = buf[2 * r + 1];
            if (idx < prev_idx) {
                fprintf(stderr, "error: record %" PRIu64
                        ": instruction index goes backwards\n", nrec);
                return 1;
            }
            prev_idx = idx;
            ++nrec;
            uint64_t vaddr = w0 & ((1ULL << 48) - 1);
            uint64_t size = (w0 >> 48) & ((1ULL << 14) - 1);
            bool write = (w0 >> 63) & 1;
            bool prefetch = (w0 >> 62) & 1;
            if (!filter.Ref(vaddr, size ? size : 1, write, prefetch, idx)) {
                more = false;
                break;
            }
        }
        if (n < kRec) break;
    }
    if (ferror(in)) {
        perror(o.in.c_str());
        return 1;
    }
    filter.Finish(o.in.c_str());
    if (in != stdin) fclose(in);
    return 0;
}
