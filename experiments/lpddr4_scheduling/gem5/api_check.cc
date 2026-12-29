// api_check: checks that the DRAMsim3 copy in gem5's ext/dramsim3/DRAMsim3
// offers every call of gem5's DRAMsim3 wrapper (src/mem/dramsim3_wrapper.cc,
// compiled the same way: C++20, the same include), and shows why gem5 must ask
// WillAcceptTransaction() before every request (patches/0001-*.patch).
//
// usage: api_check <config.ini> <output dir>      (setup.sh check runs it)
//
// Phase 1 sends writes to distinct lines as fast as they are accepted and
// counts the cycles in which gem5's original rule (accept while reads + writes
// not yet called back < GetQueueSize()) would have accepted a write that the
// write buffer had no room for. Phase 2 sends random reads and writes (3/8
// writes) with the patched rule and checks that every request gets its
// callback.
#include <cstdint>
#include <cstdio>

#include "DRAMsim3/src/dramsim3.h"  // the include of gem5's wrapper

static int failures = 0;

static void expect(bool ok, const char *what)
{
    std::printf("  %-58s %s\n", what, ok ? "ok" : "FAILED");
    failures += !ok;
}

int main(int argc, char **argv)
{
    if (argc != 3) {
        std::fprintf(stderr, "usage: %s <config.ini> <output dir>\n", argv[0]);
        return 2;
    }
    uint64_t reads_done = 0, writes_done = 0;
    auto read_cb = [&](uint64_t) { reads_done++; };
    auto write_cb = [&](uint64_t) { writes_done++; };

    // DRAMsim3Wrapper::DRAMsim3Wrapper()
    dramsim3::MemorySystem *mem =
        dramsim3::GetMemorySystem(argv[1], argv[2], read_cb, write_cb);
    double tck = mem->GetTCK();
    int queue = mem->GetQueueSize();
    int burst = mem->GetBusBits() * mem->GetBurstLength() / 8;
    std::printf("tCK %.4f ns, GetQueueSize() %d, burst %d B\n", tck, queue,
                burst);
    expect(tck > 0 && queue > 0, "GetTCK() and GetQueueSize() are non-zero");
    expect(burst == 64, "burst = 64 B = gem5 cache line (else gem5 fatal)");
    mem->RegisterCallbacks(read_cb, write_cb);  // Wrapper::setCallbacks()

    // Phase 1: gem5 v26.0.0.0's accept rule against the write buffer.
    const uint64_t n_writes = 8 * (uint64_t)queue;
    uint64_t sent = 0, overflow = 0, cycle = 0;
    for (; sent < n_writes && cycle < 1000000; cycle++) {
        uint64_t addr = sent * 64;
        bool old_rule = sent - writes_done < (uint64_t)queue;
        bool room = mem->WillAcceptTransaction(addr, true);  // canAccept()
        if (old_rule && !room)
            overflow++;
        if (room) {
            mem->AddTransaction(addr, true);                 // enqueue()
            sent++;
        }
        mem->ClockTick();                                    // tick()
    }
    std::printf("phase 1: %lu writes in %lu cycles; the original rule would "
                "have overflowed the write buffer in %lu cycles\n",
                (unsigned long)sent, (unsigned long)cycle,
                (unsigned long)overflow);
    expect(sent == n_writes, "all writes accepted when asked first");
    expect(overflow > 0, "original rule overflows (the patch is needed)");

    for (int i = 0; i < 10; i++)   // the last write callbacks (1 cycle)
        mem->ClockTick();
    mem->ResetStats();                       // DRAMsim3Wrapper::resetStats()

    // Phase 2: random reads and writes, asking before every request; a
    // refused request is offered again in the next cycle, as gem5 retries.
    uint64_t rng = 12345, reads = 0, writes = 0, refusals = 0, addr = 0;
    uint64_t reads0 = reads_done, writes0 = writes_done;
    const uint64_t n_req = 20000;
    bool is_write = false, have = false;
    for (cycle = 0; reads + writes < n_req && cycle < 10000000; cycle++) {
        if (!have) {
            rng = rng * 6364136223846793005ull + 1442695040888963407ull;
            addr = ((rng >> 20) % (1u << 20)) * 64;           // 64 MiB
            is_write = (rng >> 60) % 3 == 0;                  // 3/8 writes
            have = true;
        }
        if (mem->WillAcceptTransaction(addr, is_write)) {
            mem->AddTransaction(addr, is_write);
            (is_write ? writes : reads)++;
            have = false;
        } else {
            refusals++;
        }
        mem->ClockTick();
    }
    for (uint64_t i = 0; i < 1000000 && reads_done - reads0 < reads; i++)
        mem->ClockTick();
    std::printf("phase 2: %lu reads, %lu writes, %lu refusals; callbacks "
                "%lu reads, %lu writes\n", (unsigned long)reads,
                (unsigned long)writes, (unsigned long)refusals,
                (unsigned long)(reads_done - reads0),
                (unsigned long)(writes_done - writes0));
    expect(reads_done - reads0 == reads, "every read gets its callback");
    expect(writes_done - writes0 == writes, "every write gets its callback");

    mem->PrintStats();                       // DRAMsim3Wrapper::printStats()
    delete mem;                              // ~DRAMsim3Wrapper()
    std::printf("api_check %s\n", failures ? "FAILED" : "OK");
    return failures != 0;
}
