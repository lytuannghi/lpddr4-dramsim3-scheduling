# M10 benchmarks: static RISC-V binaries for gem5 SE mode, and native binaries
# to check the logic on small sizes. setup.sh runs
#   make OUT=<third_party>/bench CROSS=<third_party>/riscv/bin/riscv64-unknown-linux-gnu- riscv native check
#
# -ffp-contract=off keeps floating point results bit-identical between the
# hosts (no fused multiply-add on RISC-V), so a gem5 run prints the same line
# as the native run with the same arguments.

CROSS   ?= riscv64-unknown-linux-gnu-
OUT     ?= build
CC      ?= gcc
CFLAGS  := -O2 -std=gnu11 -Wall -Wextra -ffp-contract=off
RVFLAGS := $(CFLAGS) -march=rv64gc -mabi=lp64d -static
QEMU    ?= $(dir $(CROSS))qemu-riscv64

PROGS := hello stream ptrchase hashtable qsort gemv_int8

# small sizes for the logic check (the defaults are for gem5)
ARGS_hello     := a b
ARGS_stream    := 10000 3
ARGS_ptrchase  := 1000 5000 7
ARGS_hashtable := 12 20000 3
ARGS_qsort     := 10000 5
ARGS_gemv_int8 := 64 128 3 9
export $(PROGS:%=ARGS_%)

.PHONY: all riscv native check check-riscv clean

all: riscv

riscv: $(PROGS:%=$(OUT)/riscv/%)

native: $(PROGS:%=$(OUT)/native/%)

$(OUT)/riscv/%: %.c bench.h | $(OUT)/riscv
	$(CROSS)gcc $(RVFLAGS) -o $@ $< -lm

$(OUT)/native/%: %.c bench.h | $(OUT)/native
	$(CC) $(CFLAGS) -o $@ $< -lm

$(OUT)/riscv $(OUT)/native:
	mkdir -p $@

# Native runs on small sizes: every program must print OK.
check: native
	@set -e; for p in $(PROGS); do \
	    a=$$(printenv ARGS_$$p); \
	    out=$$($(OUT)/native/$$p $$a); echo "$$out"; \
	    case "$$out" in *" OK") ;; *) echo "FAIL: $$p"; exit 1;; esac; \
	done

# The RISC-V binaries under QEMU user mode (shipped with the toolchain) must
# print the same lines as the native ones.
check-riscv: riscv native
	@set -e; for p in $(PROGS); do \
	    a=$$(printenv ARGS_$$p); \
	    n=$$($(OUT)/native/$$p $$a | sed 's/pid [0-9]*/pid N/'); \
	    r=$$($(QEMU) $(OUT)/riscv/$$p $$a | sed 's/pid [0-9]*/pid N/'); \
	    echo "$$r"; \
	    [ "$$n" = "$$r" ] || { echo "MISMATCH: $$p native: $$n"; exit 1; }; \
	done

clean:
	rm -rf $(OUT)
