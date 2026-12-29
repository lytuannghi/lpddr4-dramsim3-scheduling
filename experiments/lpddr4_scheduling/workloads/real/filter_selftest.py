#!/usr/bin/env python3
"""Self-test of cache_filter on small hand-made reference streams.

usage: filter_selftest.py PATH/TO/cache_filter

Checks: miss counts of a sequential read and write sweep, write-back
conservation (every dirty line is written to DRAM or still dirty in a cache),
true LRU order, line-crossing accesses, the page allocator (offsets kept,
addresses inside the memory, one frame per page, seed changes the placement,
out-of-memory error) and the cycle stamps of the warm-up/window split.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

FILTER = sys.argv[1]
TMP = tempfile.mkdtemp(prefix="filter_selftest_")
FAILS = []


def stream(refs):
    """refs: list of (vaddr, size, write, instr_index)."""
    out = bytearray(b"REFDUMP1" + bytes(8))
    for vaddr, size, write, idx in refs:
        w0 = vaddr | (size << 48) | ((1 if write else 0) << 63)
        out += struct.pack("<QQ", w0, idx)
    return bytes(out)


def run(refs, *args, expect_rc=0):
    path = os.path.join(TMP, "t.trace")
    stats = os.path.join(TMP, "t.json")
    p = subprocess.run([FILTER, "--out", path, "--stats", stats] + list(args),
                       input=stream(refs), capture_output=True)
    if p.returncode != expect_rc:
        raise SystemExit("cache_filter exit %d, expected %d: %s"
                         % (p.returncode, expect_rc, p.stderr.decode()))
    if expect_rc != 0:
        return None, None
    lines = [l.split() for l in open(path)]
    return json.load(open(stats)), lines


def check(name, cond, detail=""):
    print("%-48s %s %s" % (name, "ok" if cond else "FAIL", detail))
    if not cond:
        FAILS.append(name)


# 1. Sequential 8-byte loads over 4 MiB: one DRAM read per line, no write.
base = 0x7F0000000000
n_lines = 4 * 1024 * 1024 // 64
refs = [(base + 8 * i, 8, False, i) for i in range(n_lines * 8)]
st, tr = run(refs)
check("read sweep: reads == lines", st["reads"] == n_lines, st["reads"])
check("read sweep: no writes", st["writes"] == 0)
check("read sweep: L1 hit rate 7/8",
      st["window"]["l1_hits"] == 7 * n_lines)

# 2. Sequential 8-byte stores over 4 MiB: write-allocate reads every line;
#    every dirty line is either written back or still dirty in L1/L2.
refs = [(base + 8 * i, 8, True, i) for i in range(n_lines * 8)]
st, tr = run(refs)
check("write sweep: one RFO read per line", st["reads"] == n_lines)
left = st["dirty_lines_left_l1"] + st["dirty_lines_left_l2"]
check("write sweep: writes + dirty left == lines",
      st["writes"] + left == n_lines,
      "%d + %d" % (st["writes"], left))
check("write sweep: writes ~ lines - L2 size",
      abs(st["writes"] - (n_lines - 16384)) < 2048, st["writes"])
check("trace: cycles non-decreasing",
      all(int(a[2]) <= int(b[2]) for a, b in zip(tr, tr[1:])))

# 3. True LRU in a 1-set 2-way L1: A B A C B A -> misses A B C B A, hit A.
A, B, C = base, base + 4096, base + 8192
refs = [(a, 8, False, i) for i, a in enumerate([A, B, A, C, B, A])]
st, tr = run(refs, "--l1-size", "128", "--l1-ways", "2")
check("LRU: L1 hits 1, misses 5",
      st["window"]["l1_hits"] == 1 and st["window"]["l1_misses"] == 5)
check("LRU: DRAM reads 3 (L2 holds A B C)", st["reads"] == 3)

# 4. A 16-byte access at offset 56 touches two lines.
st, tr = run([(base + 56, 16, False, 0)])
check("line crossing: 2 reads", st["reads"] == 2)

# 5. Page allocator: offsets kept, inside memory, one frame per page,
#    seed-dependent, out-of-memory is an error.
refs = [(base + p * 4096 + (p % 64) * 64, 8, False, p) for p in range(200)]
refs += [(base + p * 4096 + 64 * ((p % 64) ^ 1), 8, False, 200 + p)
         for p in range(200)]
st, tr = run(refs, "--mem", str(1 << 20), "--seed", "7")
addrs = [int(t[0], 16) for t in tr]
check("pages: addresses < memory", all(a < (1 << 20) for a in addrs))
check("pages: line offset in page kept",
      all((a & 4095) == (r[0] & 4095) for a, r in zip(addrs, refs)))
frames = [a >> 12 for a in addrs]
check("pages: same page -> same frame", frames[:200] == frames[200:])
check("pages: distinct pages -> distinct frames", len(set(frames)) == 200)
st2, tr2 = run(refs, "--mem", str(1 << 20), "--seed", "8")
check("pages: another seed moves the pages",
      [t[0] for t in tr2] != [t[0] for t in tr])
st3, tr3 = run(refs, "--mem", str(1 << 20), "--seed", "7")
check("pages: same seed reproduces the trace", tr3 == tr)
run([(base + p * 4096, 8, False, p) for p in range(257)],
    "--mem", str(1 << 20), expect_rc=1)
check("pages: footprint above memory is an error", True)

# 6. Timing: instruction i of the window -> cycle floor(i * 1000 / 937.5);
#    warm-up references make no request.
refs = [(base, 8, False, 0), (base + 4096, 8, False, 100 + 15),
        (base + 8192, 8, False, 100 + 1000)]
st, tr = run(refs, "--warmup-instrs", "100")
check("timing: warm-up access not in trace", st["reads"] == 2)
check("timing: cycles 16 and 1066",
      [int(t[2]) for t in tr] == [16, 1066], [t[2] for t in tr])

shutil.rmtree(TMP, ignore_errors=True)
print("%d check(s) failed" % len(FAILS) if FAILS else "all checks passed")
sys.exit(1 if FAILS else 0)
