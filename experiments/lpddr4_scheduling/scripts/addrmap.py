#!/usr/bin/env python3
"""Address mapping of a DRAMsim3 config, mirrored from src/configuration.cc.

usage: addrmap.py CONFIG [--set SECTION.KEY=VALUE ...] decode ADDR [ADDR ...]
       addrmap.py CONFIG [--set ...] encode BANK ROW COL
       addrmap.py CONFIG [--set ...] layout

decode prints the channel, rank, bank, row and column DRAMsim3 assigns to a
byte address; encode gives the byte address of (bank, row, column), where
column counts 64-byte bursts (requests) in the row; layout prints the bit
fields. It follows Config::CalculateSize(), Config::SetAddressMapping() and
Config::AddressMapping() (including bank_xor) for DDR/LPDDR configs; it is
checked against the simulator itself in milestone M4.
"""
import argparse
import configparser
import sys


def log2(x):
    n = x.bit_length() - 1
    if 1 << n != x:
        raise ValueError("%d is not a power of two" % x)
    return n


class AddrMap:
    def __init__(self, ini, overrides=None):
        cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
        cp.optionxform = str
        cp.read(ini)
        for key, value in (overrides or {}).items():
            sec, opt = key.split(".", 1)
            if not cp.has_section(sec):
                cp.add_section(sec)
            cp.set(sec, opt, str(value))
        g = lambda s, k, d: cp.get(s, k, fallback=d)
        protocol = g("dram_structure", "protocol", "DDR3")
        if protocol.startswith(("GDDR", "HBM", "HMC")):
            raise ValueError("only DDR/LPDDR configs are mirrored here")
        self.bankgroups = int(g("dram_structure", "bankgroups", 2))
        self.banks_per_group = int(g("dram_structure", "banks_per_group", 2))
        if g("dram_structure", "bankgroup_enable", "true").lower() in ("false", "0", "no", "off"):
            self.banks_per_group *= self.bankgroups
            self.bankgroups = 1
        self.banks = self.bankgroups * self.banks_per_group
        self.rows = int(g("dram_structure", "rows", 1 << 16))
        self.columns = int(g("dram_structure", "columns", 1 << 10))
        device_width = int(g("dram_structure", "device_width", 8))
        bl = int(g("dram_structure", "BL", 8))
        self.channels = int(g("system", "channels", 1))
        channel_size = int(g("system", "channel_size", 1024))
        bus_width = int(g("system", "bus_width", 64))
        self.mapping = g("system", "address_mapping", "chrobabgraco")
        self.bank_xor = g("system", "bank_xor", "false").lower() in ("true", "1", "yes", "on")
        self.xor_shift = int(g("system", "bank_xor_row_shift", 0))
        # Config::CalculateSize (integer arithmetic as in C++)
        devices_per_rank = bus_width // device_width
        page_size = self.columns * device_width // 8
        megs_per_bank = page_size * (self.rows // 1024) // 1024
        megs_per_rank = megs_per_bank * self.banks * devices_per_rank
        self.ranks = 1 if megs_per_rank > channel_size else channel_size // megs_per_rank
        # Config::SetAddressMapping
        self.request_size = bus_width // 8 * bl
        self.shift = log2(self.request_size)
        widths = {"ch": log2(self.channels), "ra": log2(self.ranks),
                  "bg": log2(self.bankgroups), "ba": log2(self.banks_per_group),
                  "ro": log2(self.rows), "co": log2(self.columns) - log2(bl)}
        if len(self.mapping) != 12:
            raise ValueError("address_mapping needs 6 fields of 2 characters")
        tokens = [self.mapping[i:i + 2] for i in range(0, 12, 2)]
        self.pos, self.width, pos = {}, widths, 0
        for t in reversed(tokens):
            self.pos[t] = pos
            pos += widths[t]
        self.address_bits = self.shift + pos
        self.capacity = 1 << self.address_bits

    def field(self, a, name):
        return (a >> self.pos[name]) & ((1 << self.width[name]) - 1)

    def decode(self, addr):
        a = addr >> self.shift
        f = {k: self.field(a, k) for k in ("ch", "ra", "bg", "ba", "ro", "co")}
        if self.bank_xor:
            b = (f["bg"] * self.banks_per_group + f["ba"]) ^ \
                ((f["ro"] >> self.xor_shift) & (self.banks - 1))
            f["bg"], f["ba"] = divmod(b, self.banks_per_group)
        f["bank"] = f["bg"] * self.banks_per_group + f["ba"]
        return f

    def encode(self, bank, row, col, rank=0, channel=0):
        if self.bank_xor:
            bank ^= (row >> self.xor_shift) & (self.banks - 1)
        bg, ba = divmod(bank, self.banks_per_group)
        a = 0
        for name, v in (("ch", channel), ("ra", rank), ("bg", bg), ("ba", ba),
                        ("ro", row), ("co", col)):
            if v >> self.width[name]:
                raise ValueError("%s = %d does not fit %d bits" % (name, v, self.width[name]))
            a |= v << self.pos[name]
        return a << self.shift


def parse_sets(items):
    out = {}
    for item in items or []:
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--set", action="append", metavar="SECTION.KEY=VALUE")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decode")
    d.add_argument("addr", nargs="+")
    e = sub.add_parser("encode")
    e.add_argument("bank", type=int)
    e.add_argument("row", type=int)
    e.add_argument("col", type=int)
    sub.add_parser("layout")
    args = ap.parse_args()
    m = AddrMap(args.config, parse_sets(args.set))
    if args.cmd == "decode":
        for s in args.addr:
            f = m.decode(int(s, 0))
            print("%-12s rank %d bank %d row %d col %d" % (s, f["ra"], f["bank"], f["ro"], f["co"]))
    elif args.cmd == "encode":
        print("0x%X" % m.encode(args.bank, args.row, args.col))
    else:
        print("mapping %s, bank_xor %s, request %d B, capacity %d B" %
              (m.mapping, m.bank_xor, m.request_size, m.capacity))
        for k in sorted(m.pos, key=lambda k: -m.pos[k]):
            if m.width[k]:
                lo = m.pos[k] + m.shift
                print("  %s: bits [%d:%d]" % (k, lo + m.width[k] - 1, lo))
        print("  offset: bits [%d:0]" % (m.shift - 1))


if __name__ == "__main__":
    main()
