#include "catch.hpp"
#include "configuration.h"
#include "timing.h"

// Command-to-command delays that DRAMsim3 derives from a config, checked
// against the JESD209-4 (LPDDR4) formulas for the LPDDR4 configs of this
// repository. With bankgroups = 1, the delays between banks of a rank are in
// other_banks_same_bankgroup.

namespace {

using dramsim3::CommandType;
using Table = std::vector<std::vector<std::pair<CommandType, int> > >;

// delay from `from` to `to`, -1 if the table has no constraint
int Delay(const Table& table, CommandType from, CommandType to) {
    for (const auto& p : table[static_cast<int>(from)]) {
        if (p.first == to) return p.second;
    }
    return -1;
}

}  // namespace

TEST_CASE("READ with auto-precharge to ACTIVATE", "[timing]") {
    // JESD79-4 and JESD209-4: AL + tRTP + tRP, the burst is not added
    for (const char* file :
         {"configs/DDR4_8Gb_x8_3200.ini", "configs/LPDDR4_8Gb_x16_2400.ini",
          "experiments/lpddr4_scheduling/configs/LPDDR4_2133_x32.ini"}) {
        dramsim3::Config config(file, ".");
        dramsim3::Timing timing(config);
        INFO(file);
        REQUIRE(Delay(timing.same_bank, CommandType::READ_PRECHARGE,
                      CommandType::ACTIVATE) ==
                config.AL + config.tRTP + config.tRP);
        // same internal precharge point as an explicit PRECHARGE
        REQUIRE(Delay(timing.same_bank, CommandType::READ_PRECHARGE,
                      CommandType::ACTIVATE) ==
                Delay(timing.same_bank, CommandType::READ,
                      CommandType::PRECHARGE) +
                    config.tRP);
    }
}

TEST_CASE("LPDDR4-2133 x32 delays match JESD209-4", "[timing]") {
    // tCK 0.9375 ns, RL 20, WL 10, BL16, nRTP 8, nWR 20, tRPpb 20 (18 ns)
    dramsim3::Config config(
        "experiments/lpddr4_scheduling/configs/LPDDR4_2133_x32.ini", ".");
    dramsim3::Timing timing(config);
    const Table& same = timing.same_bank;
    const Table& other = timing.other_banks_same_bankgroup;
    REQUIRE(config.request_size_bytes == 64);
    REQUIRE(config.ranks == 1);
    REQUIRE(config.banks == 8);
    REQUIRE(config.burst_cycle == 8);
    // ACT -> RD/WR = tRCD (18 ns); ACT -> PRE = tRAS (42 ns);
    // ACT -> ACT same bank = tRC = tRAS + tRPpb; other bank = tRRD (10 ns)
    REQUIRE(Delay(same, CommandType::ACTIVATE, CommandType::READ) == 20);
    REQUIRE(Delay(same, CommandType::ACTIVATE, CommandType::PRECHARGE) == 45);
    REQUIRE(Delay(same, CommandType::ACTIVATE, CommandType::ACTIVATE) == 65);
    REQUIRE(Delay(other, CommandType::ACTIVATE, CommandType::ACTIVATE) == 11);
    // RD -> RD and WR -> WR = tCCD = 8
    REQUIRE(Delay(other, CommandType::READ, CommandType::READ) == 8);
    REQUIRE(Delay(other, CommandType::WRITE, CommandType::WRITE) == 8);
    // RD -> WR = RL + RU(tDQSCK max) + BL/2 - WL + tWPRE + tRPST
    //          = 20 + 4 + 8 - 10 + 2 + 0.5 -> 25
    REQUIRE(Delay(other, CommandType::READ, CommandType::WRITE) == 25);
    // WR -> RD = WL + 1 + BL/2 + RU(tWTR) = 10 + 1 + 8 + 11 = 30
    REQUIRE(Delay(other, CommandType::WRITE, CommandType::READ) == 30);
    // RD -> PRE = BL/2 + max(8, RU(tRTP)) - 8 = 8
    REQUIRE(Delay(same, CommandType::READ, CommandType::PRECHARGE) == 8);
    // WR -> PRE = WL + 1 + BL/2 + RU(tWR) = 10 + 1 + 8 + 20 = 39
    REQUIRE(Delay(same, CommandType::WRITE, CommandType::PRECHARGE) == 39);
    // RD w/AP -> ACT = nRTP + tRPpb = 28
    REQUIRE(Delay(same, CommandType::READ_PRECHARGE, CommandType::ACTIVATE) ==
            28);
    // WR w/AP -> ACT = WL + 1 + BL/2 + nWR + tRPpb = 10 + 1 + 8 + 20 + 20
    REQUIRE(Delay(same, CommandType::WRITE_PRECHARGE, CommandType::ACTIVATE) ==
            59);
    // PRE -> ACT = tRPpb; PRE -> PRE (other bank) = tPPD = 4
    REQUIRE(Delay(same, CommandType::PRECHARGE, CommandType::ACTIVATE) == 20);
    REQUIRE(Delay(other, CommandType::PRECHARGE, CommandType::PRECHARGE) == 4);
    // REFab -> ACT = tRFCab (180 ns); REFpb -> ACT = tRFCpb (90 ns)
    REQUIRE(config.tRFC == 192);
    REQUIRE(config.tRFCb == 96);
    REQUIRE(config.tFAW == 43);
    REQUIRE(config.tREFI == 4164);
    // per-bank refresh, JESD209-4 table 23: REFpb to ACTIVATE of the same
    // bank and to the next REFpb tRFCpb; REFpb to ACTIVATE of another bank
    // and ACTIVATE to REFpb of another bank tRRD
    REQUIRE(Delay(same, CommandType::REFRESH_BANK, CommandType::ACTIVATE) == 96);
    REQUIRE(Delay(same, CommandType::REFRESH_BANK, CommandType::REFRESH_BANK) == 96);
    REQUIRE(Delay(other, CommandType::REFRESH_BANK, CommandType::ACTIVATE) == 11);
    REQUIRE(Delay(other, CommandType::REFRESH_BANK, CommandType::REFRESH_BANK) == 96);
    REQUIRE(Delay(other, CommandType::ACTIVATE, CommandType::REFRESH_BANK) == 11);
}
