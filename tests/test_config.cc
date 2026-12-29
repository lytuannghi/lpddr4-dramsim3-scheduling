#define CATCH_CONFIG_MAIN
#include <set>
#include <tuple>
#include "catch.hpp"
#include "configuration.h"

TEST_CASE("Address Mapping", "[config]") {
    dramsim3::Config config("configs/HBM1_4Gb_x128.ini", ".");

    SECTION("TEST address mapping set up") {
        REQUIRE(config.address_mapping == "rorabgbachco");
        // COL width is not necessarily the same as col bits because BL
        REQUIRE(config.co_pos == 0);
        REQUIRE(config.ch_pos == 5);
        REQUIRE(config.ba_pos == 8);
        REQUIRE(config.bg_pos == 10);
        REQUIRE(config.ra_pos == 12);
        REQUIRE(config.ro_pos == 12);
    }

    SECTION("Test address mapping column") {
        uint64_t hex_addr = 0x0;
        auto addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.column == 0);

        hex_addr = 0b11111000000;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.column == 31);
    }

    SECTION("Test address mapping channel") {
        uint64_t hex_addr = 0b11111111111;
        auto addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.channel == 0);

        hex_addr = 0b111110111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.channel == 5);

        hex_addr = 0b000011111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.channel == 7);
    }

    SECTION("Test address mapping bank") {
        uint64_t hex_addr = 0b11111111111111;
        auto addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.bank == 0);

        hex_addr = 0b1011111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.bank == 2);

        hex_addr = 0b1111011111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.bank == 2);
    }

    SECTION("Test address mapping bankgroup") {
        uint64_t hex_addr = 0b1111111111111111;
        auto addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.bankgroup == 0);

        hex_addr = 0b101111111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.bankgroup == 2);

        hex_addr = 0b111101111111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.bankgroup == 2);
    }

    SECTION("Test address mapping rank") {
        uint64_t hex_addr = 0xFFFFFFFFFFFF;
        auto addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.rank == 0);
    }

    SECTION("Test address mapping row") {
        uint64_t hex_addr = 0b111111111111111111;
        auto addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.row == 0);

        hex_addr = 0b10001111111111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.row == 17);

        hex_addr = 0b10000000000000111111111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.row == 0b10000000000000);

        hex_addr = 0b11110000000000000111111111111111111;
        addr = config.AddressMapping(hex_addr);
        REQUIRE(addr.row == 0b10000000000000);
    }
}

TEST_CASE("Bank XOR address mapping", "[config]") {
    // 4 bank groups x 4 banks; the bit positions are taken from the config
    dramsim3::Config plain("configs/DDR4_8Gb_x8_3200.ini", ".");
    dramsim3::Config xored("configs/DDR4_8Gb_x8_3200.ini", ".");
    REQUIRE_FALSE(plain.bank_xor);  // default
    xored.bank_xor = true;
    REQUIRE(plain.banks == 16);

    SECTION("only the bank changes, and the mapping is a bijection") {
        // every request index up to the 4 lowest row bits
        const uint64_t n = uint64_t(1) << (xored.ro_pos + 4);
        std::set<std::tuple<int, int, int, int, int, int>> seen;
        for (uint64_t i = 0; i < n; i++) {
            uint64_t hex_addr = i << xored.shift_bits;
            auto p = plain.AddressMapping(hex_addr);
            auto x = xored.AddressMapping(hex_addr);
            REQUIRE(x.channel == p.channel);
            REQUIRE(x.rank == p.rank);
            REQUIRE(x.row == p.row);
            REQUIRE(x.column == p.column);
            int pb = p.bankgroup * plain.banks_per_group + p.bank;
            int xb = x.bankgroup * xored.banks_per_group + x.bank;
            REQUIRE(xb == (pb ^ (p.row & (plain.banks - 1))));
            REQUIRE(x.bankgroup < xored.bankgroups);
            REQUIRE(x.bank < xored.banks_per_group);
            seen.insert(std::make_tuple(x.channel, x.rank, x.bankgroup,
                                        x.bank, x.row, x.column));
        }
        REQUIRE(seen.size() == n);
    }

    SECTION("consecutive rows of one bank spread over all banks") {
        std::set<int> banks;
        for (uint64_t row = 0; row < 16; row++) {
            uint64_t hex_addr = (row << xored.ro_pos) << xored.shift_bits;
            auto p = plain.AddressMapping(hex_addr);
            REQUIRE(p.bankgroup == 0);
            REQUIRE(p.bank == 0);
            auto x = xored.AddressMapping(hex_addr);
            banks.insert(x.bankgroup * xored.banks_per_group + x.bank);
        }
        REQUIRE(banks.size() == 16);
    }
}

