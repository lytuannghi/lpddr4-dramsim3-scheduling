# Build the M8 real-workload tools and benchmarks (sources fetched by setup.sh).
# Everything is written under $(BUILD) (git-ignored third_party/m08_real/build)
# plus the refdump tool registration inside the DynamoRIO tree; nothing is
# built in this directory.
#
#   make            all tools and benchmarks
#   make test       self-test of the cache filter
#
# Run builds through the study's limiter (setup.sh does this):
#   eval "$(python3 ../../scripts/resources.py --task dynamorio --shell)"
#   $LIMIT_PREFIX make -j$JOBS

HERE    := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
STUDY   := $(abspath $(HERE)/../..)
TP      ?= $(STUDY)/third_party
DR      ?= $(TP)/dynamorio-11.3.0
M8      ?= $(TP)/m08_real
SRC     ?= $(M8)/src
BUILD   ?= $(M8)/build

CC      := gcc
CXX     := g++
OPT     := -O2

# STREAM: 2^20 doubles per array (8 MiB, 3 arrays = 24 MiB, 8x the L2),
# 10 repetitions, single-threaded (no -fopenmp).
STREAM_N      ?= 1048576
STREAM_NTIMES ?= 10

XZ_VER  := 5.8.1

TOOLS   := $(BUILD)/cache_filter $(BUILD)/librefdump_creator.so \
           $(DR)/tools/refdump.drcachesim
BENCH   := $(BUILD)/stream $(BUILD)/stream_calib $(BUILD)/gapbs_bfs \
           $(BUILD)/gapbs_pr $(BUILD)/xz $(BUILD)/sort_array

.PHONY: all tools bench test clean
all: tools bench
tools: $(TOOLS)
bench: $(BENCH)

$(BUILD):
	mkdir -p $@

$(BUILD)/cache_filter: $(HERE)/cache_filter.cc | $(BUILD)
	$(CXX) -std=c++11 $(OPT) -Wall -Wextra -o $@ $<

# drmemtrace external analysis tool: header-only interface, no CMake needed.
# The launcher finds it through tools/refdump.drcachesim, whose path is
# relative to the DynamoRIO root, so the library is copied there.
$(BUILD)/librefdump_creator.so: $(HERE)/refdump_tool.cpp | $(BUILD)
	$(CXX) -std=c++17 $(OPT) -Wall -fPIC -shared -DLINUX -DX86_64 \
	    -I$(DR)/tools/include/drmemtrace -o $@ $<

$(DR)/tools/refdump.drcachesim: $(BUILD)/librefdump_creator.so
	cp $< $(DR)/tools/lib64/release/librefdump_creator.so
	printf '# analysis tool creator config file (written by workloads/real/Makefile)\nTOOL_NAME=refdump\nCREATOR_BIN64=tools/lib64/release/librefdump_creator.so\n' > $@

$(BUILD)/sort_array: $(HERE)/sort_array.cc | $(BUILD)
	$(CXX) -std=c++11 $(OPT) -Wall -o $@ $<

$(BUILD)/stream: $(SRC)/stream/stream.c | $(BUILD)
	$(CC) $(OPT) -DSTREAM_ARRAY_SIZE=$(STREAM_N) -DNTIMES=$(STREAM_NTIMES) \
	    -o $@ $<

# One more repetition, used only by the calibration (capture.sh calibrate)
# to count the instructions of one repetition.
$(BUILD)/stream_calib: $(SRC)/stream/stream.c | $(BUILD)
	$(CC) $(OPT) -DSTREAM_ARRAY_SIZE=$(STREAM_N) \
	    -DNTIMES=$(shell echo $$(($(STREAM_NTIMES) + 1))) -o $@ $<

# GAP benchmark suite, serial build (no OpenMP) at -O2 instead of its -O3.
$(BUILD)/gapbs_%: $(SRC)/gapbs/src/%.cc $(wildcard $(SRC)/gapbs/src/*.h) | $(BUILD)
	$(CXX) -std=c++11 $(OPT) -Wall -o $@ $<

# xz-utils, static liblzma, out-of-tree build.
$(BUILD)/xz: | $(BUILD)
	rm -rf $(BUILD)/xz-build && mkdir -p $(BUILD)/xz-build
	cd $(BUILD)/xz-build && $(SRC)/xz-$(XZ_VER)/configure \
	    --disable-shared --disable-nls --disable-doc --disable-scripts \
	    --disable-xzdec --disable-lzmadec --disable-lzmainfo \
	    --disable-lzma-links CC=$(CC) CFLAGS="$(OPT)" > configure.log
	$(MAKE) -C $(BUILD)/xz-build > $(BUILD)/xz-build/make.log
	cp $(BUILD)/xz-build/src/xz/xz $@

test: $(BUILD)/cache_filter
	python3 -I $(HERE)/filter_selftest.py $(BUILD)/cache_filter

clean:
	rm -rf $(BUILD) $(DR)/tools/refdump.drcachesim \
	    $(DR)/tools/lib64/release/librefdump_creator.so
