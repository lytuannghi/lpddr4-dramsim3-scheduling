#!/usr/bin/env bash
# capture.sh: record the data references of real programs with DynamoRIO
# (drmemtrace + the refdump tool) and turn them into DRAMsim3 traces with the
# cache filter. Milestone M8 of experiments/lpddr4_scheduling (DESIGN.md 5.4).
#
# usage: capture.sh calibrate [WORKLOAD...]   count instructions (inscount)
#        capture.sh capture   [WORKLOAD...]   record the reference streams
#        capture.sh filter    [WORKLOAD...]   cache filter -> DRAM traces
#        capture.sh params                    write params/real_traces.json
#        capture.sh all       [WORKLOAD...]   capture + filter + params
#
# Workloads: stream gap_bfs gap_pr xz sort (default: all).
# Needs setup.sh first. Every run goes through the study's resource limiter,
# one program at a time. Outputs (git-ignored) go to $RUNS:
#   calib/<w>.txt               instruction counts of the calibration runs
#   <w>/refs.bin.zst            reference stream (zstd), <w>/refs_meta.json
#   <w>/drrun.log, program.out  logs of the traced run
#   <w>/filter_stats.json       cache-filter statistics
#   traces/<w>.trace            the DRAM trace (DRAMsim3 format)
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STUDY=$(cd "$HERE/../.." && pwd)
TP=${TP:-$STUDY/third_party}
DR=${DR:-$TP/dynamorio-11.3.0}
M8=${M8:-$TP/m08_real}
BUILD=${BUILD:-$M8/build}
DATA=${DATA:-$M8/data}
RUNS=${RUNS:-$STUDY/runs/m08_real}
mkdir -p "$RUNS" && RUNS=$(cd "$RUNS" && pwd)   # absolute: the capture cds
PARAMS=${PARAMS:-$HERE/params/real_traces.json}
ALL_WORKLOADS=(stream gap_bfs gap_pr xz sort)

# glibc (2.39 on this host, a CPU with ERMS and FSRM) copies and clears large
# blocks with rep movsb/stosb and very large ones with non-temporal stores.
# drmemtrace expands a rep-string instruction into one instruction per byte,
# which would make instruction counts depend on the tool (inscount counts the
# instruction once, drmemtrace once per iteration) and break the CPI-1 timing
# (1 byte per ns); the cache model has no non-temporal path. Masking ERMS and
# FSRM and raising the thresholds to 1 TiB makes glibc use its AVX2 vector
# loops for every size, in the calibration and the capture alike.
export GLIBC_TUNABLES=glibc.cpu.hwcaps=-ERMS,-FSRM:glibc.cpu.x86_rep_movsb_threshold=1099511627776:glibc.cpu.x86_rep_stosb_threshold=1099511627776:glibc.cpu.x86_non_temporal_threshold=1099511627776

# ---------------------------------------------------------------------------
# Cache, page and timing model (same for every workload; see cache_filter.cc).
L1_SIZE=32768; L1_WAYS=8; L2_SIZE=1048576; L2_WAYS=16; LINE=64
PAGE=4096; MEM=1073741824          # 1 GiB LPDDR4-2133 x32 channel
INSTR_PS=1000                      # 1 GHz core, CPI 1 for every instruction
TCK_PS=937.5                       # LPDDR4-2133: tCK 0.9375 ns

# ---------------------------------------------------------------------------
# Workload table. SKIP: instructions run untraced (initialisation), WARMUP:
# traced instructions that only warm the caches and the page table, WINDOW:
# instructions whose DRAM requests form the trace, SEED: page-allocator seed.
# SKIP and WINDOW come from the calibration (README.md, "Windows").
workload() {
    case "$1" in
    stream)
        PROGRAM="STREAM 5.10 (McCalpin), STREAM_ARRAY_SIZE=2^20, NTIMES=10"
        ARGS=("$BUILD/stream"); STDOUT=program.out
        SKIP=30000000; WARMUP=20000000; WINDOW=10748970; SEED=1 ;;
    gap_bfs)
        PROGRAM="GAP benchmark suite v1.5 bfs, serial, Kronecker graph 2^21 vertices, degree 16"
        ARGS=("$BUILD/gapbs_bfs" -g 21 -n 16); STDOUT=program.out
        SKIP=38180900000; WARMUP=20000000; WINDOW=145470000; SEED=2 ;;
    gap_pr)
        PROGRAM="GAP benchmark suite v1.5 pr, serial, Kronecker graph 2^21 vertices, degree 16"
        ARGS=("$BUILD/gapbs_pr" -g 21 -n 2); STDOUT=program.out
        SKIP=38000000000; WARMUP=20000000; WINDOW=20000000; SEED=3 ;;
    xz)
        PROGRAM="xz-utils 5.8.1, preset -6 (LZMA2, 8 MiB dictionary, bt4), one thread, enwik8"
        ARGS=("$BUILD/xz" -6 -T1 -c "$DATA/enwik8"); STDOUT=/dev/null
        SKIP=16000000000; WARMUP=20000000; WINDOW=250000000; SEED=4 ;;
    sort)
        PROGRAM="std::sort (libstdc++ introsort) of 2^25 random 64-bit keys (256 MiB)"
        ARGS=("$BUILD/sort_array" 25 1); STDOUT=program.out
        SKIP=2750000000; WARMUP=20000000; WINDOW=200000000; SEED=5 ;;
    *) echo "unknown workload: $1" >&2; exit 2 ;;
    esac
}

# Calibration runs: the same programs under the inscount sample client, with
# a parameter changed so that differences give the instruction counts of the
# initialisation and of one repetition of the kernel.
calibration_runs() {
    case "$1" in
    stream)  echo "ntimes10|$BUILD/stream"
             echo "ntimes11|$BUILD/stream_calib" ;;
    gap_bfs) for n in 0 1 2 3 4; do echo "n$n|$BUILD/gapbs_bfs -g 21 -n $n"; done ;;
    gap_pr)  for n in 0 1 2; do echo "n$n|$BUILD/gapbs_pr -g 21 -n $n"; done ;;
    xz)      for mb in 8 16; do echo "in${mb}M|$BUILD/xz -6 -T1 -k -f $RUNS/calib/enwik8_${mb}M"; done ;;
    sort)    echo "fill|$BUILD/sort_array 25 1 0"
             echo "full|$BUILD/sort_array 25 1 1" ;;
    esac
}

limiter() {
    eval "$(python3 "$STUDY/scripts/resources.py" --task dynamorio --shell)"
}

cmd_calibrate() {
    mkdir -p "$RUNS/calib"
    for mb in 8 16; do
        f=$RUNS/calib/enwik8_${mb}M
        [ -f "$f" ] || head -c $((mb * 1048576)) "$DATA/enwik8" > "$f"
    done
    for w in "$@"; do
        out=$RUNS/calib/$w.txt
        : > "$out"
        while IFS='|' read -r tag cmd; do
            limiter
            start=$(date +%s)
            # Same environment and address layout as the capture (below).
            # shellcheck disable=SC2086
            n=$($LIMIT_PREFIX env -i PATH=/usr/bin:/bin HOME="$HOME" \
                GLIBC_TUNABLES="$GLIBC_TUNABLES" setarch "$(uname -m)" -R \
                "$DR/bin64/drrun" -c "$DR/samples/bin64/libinscount.so" \
                -- $cmd 2>/dev/null | sed -n 's/^Instrumentation results: \([0-9]*\) instructions executed$/\1/p')
            echo "$tag $n $(( $(date +%s) - start ))s" | tee -a "$out"
        done < <(calibration_runs "$w")
    done
}

cmd_capture() {
    for w in "$@"; do
        workload "$w"
        local dir=$RUNS/$w
        mkdir -p "$dir"
        # refdump stops by itself after WARMUP + WINDOW instructions (or
        # $RECORD, used for pilot runs). References counted by
        # -exit_after_tracing include the instruction records, so the process
        # is stopped after 2.5 references per instruction.
        local total=${RECORD:-$((WARMUP + WINDOW))}
        local limit=$((total * 5 / 2))
        # Online drmemtrace connects tracer and analyzer through a named pipe;
        # a unique name keeps simultaneous captures apart (with the default
        # name, two runs read each other's records).
        local pipe; pipe=$(printf 'refdump_%s_%010d' "$w" $$)
        rm -f "$dir/refs.bin.zst" "$dir/refs_meta.json"
        limiter
        echo "[$w] capture: skip $SKIP, record $total instructions ($LIMIT_PREFIX)"
        local start; start=$(date +%s)
        # Reproducible address layout: no ASLR (setarch -R) and a fixed, minimal
        # environment (env -i), so that the stack and heap of the traced
        # program sit at the same virtual addresses in every capture.
        (cd "$dir" && $LIMIT_PREFIX env -i PATH=/usr/bin:/bin HOME="$HOME" \
            GLIBC_TUNABLES="$GLIBC_TUNABLES" REFDUMP_OUT="$dir/refs.bin.zst" \
            REFDUMP_META="$dir/refs_meta.json" REFDUMP_MAX_INSTRS="$total" \
            setarch "$(uname -m)" -R \
            "$DR/bin64/drrun" -t drcachesim -simulator_type refdump \
            -ipc_name "$pipe" \
            -trace_after_instrs "$SKIP" -exit_after_tracing "$limit" \
            -- "${ARGS[@]}" > "$( [ "$STDOUT" = /dev/null ] && echo /dev/null || echo "$dir/$STDOUT")" \
            2> "$dir/drrun.log") || true
        echo "$(( $(date +%s) - start ))" > "$dir/capture_seconds"
        if ! grep -q '"reached_max": true' "$dir/refs_meta.json" 2>/dev/null; then
            echo "[$w] capture failed: the window was not reached, see $dir/drrun.log" >&2
            exit 1
        fi
        if ! grep -q '"threads": 1,' "$dir/refs_meta.json"; then
            echo "[$w] capture failed: records of more than one thread" >&2
            exit 1
        fi
        echo "[$w] done in $(cat "$dir/capture_seconds") s, $(du -h "$dir/refs.bin.zst" | cut -f1)"
    done
}

cmd_filter() {
    mkdir -p "$RUNS/traces"
    for w in "$@"; do
        workload "$w"
        local dir=$RUNS/$w
        local stream_instrs
        stream_instrs=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["instructions"])' "$dir/refs_meta.json")
        limiter
        echo "[$w] filter: warm-up $WARMUP, window $WINDOW instructions, seed $SEED"
        local start; start=$(date +%s)
        zstd -dc "$dir/refs.bin.zst" | $LIMIT_PREFIX "$BUILD/cache_filter" \
            --out "$RUNS/traces/$w.trace" --stats "$dir/filter_stats.json" \
            --line $LINE --l1-size $L1_SIZE --l1-ways $L1_WAYS \
            --l2-size $L2_SIZE --l2-ways $L2_WAYS --page $PAGE --mem $MEM \
            --seed "$SEED" --warmup-instrs "$WARMUP" --window-instrs "$WINDOW" \
            --stream-instrs "$stream_instrs" --instr-ps $INSTR_PS --tck-ps $TCK_PS
        echo "$(( $(date +%s) - start ))" > "$dir/filter_seconds"
        sha256sum "$RUNS/traces/$w.trace" | cut -d' ' -f1 > "$dir/trace.sha256"
        python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); print("[%s] %d requests, read %.1f %%, MPKI %.2f" % (sys.argv[2], s["requests"], 100*s["read_fraction"], s["llc_mpki"]))' \
            "$dir/filter_stats.json" "$w"
    done
}

cmd_params() {
    local tmp; tmp=$(mktemp)
    for w in "${ALL_WORKLOADS[@]}"; do
        [ -f "$RUNS/$w/filter_stats.json" ] || continue
        workload "$w"
        printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$w" "$PROGRAM" "${ARGS[*]}" \
            "$STDOUT" "$SKIP" "$WARMUP" "$WINDOW" "$SEED" >> "$tmp"
    done
    local host
    host="$(uname -sr); $(sed -n 's/^model name[^:]*: //p' /proc/cpuinfo | head -1); $(ldd --version | head -1); $(gcc --version | head -1)"
    python3 -I - "$tmp" "$RUNS" "$STUDY" "$PARAMS" "$DR" "$host" "$GLIBC_TUNABLES" <<'EOF'
import hashlib, json, os, sys
tmp, runs, study, out, dr, host, tunables = sys.argv[1:8]
traces = []
for line in open(tmp):
    w, program, args, stdout, skip, warm, win, seed = line.rstrip("\n").split("\t")
    d = os.path.join(runs, w)
    st = json.load(open(os.path.join(d, "filter_stats.json")))
    meta = json.load(open(os.path.join(d, "refs_meta.json")))
    trace = os.path.join(runs, "traces", w + ".trace")
    h = hashlib.sha256()
    with open(trace, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    args = [a.replace(study + "/", "") for a in args.split(" ")]
    c = st["config"]
    traces.append({
        "name": w,
        "program": program,
        "args": args,
        "stdout": stdout,
        "instruction_window": {
            "skip_instructions": int(skip),
            "warmup_instructions": int(warm),
            "window_instructions": int(win),
            "traced_instructions": meta["instructions"],
            "traced_rep_string_iterations": meta["instructions_nofetch"],
        },
        "cache": {k: c[k] for k in ("line", "l1_size", "l1_ways", "l2_size",
                                     "l2_ways", "replacement", "write_policy",
                                     "inclusion")},
        "page_allocator": {"page_bytes": c["page"], "memory_bytes": c["mem"],
                           "seed": c["seed"]},
        "timing": {"instr_ps": c["instr_ps"], "tck_ps": c["tck_ps"]},
        "seed": c["seed"],
        "requests": st["requests"],
        "reads": st["reads"],
        "writes": st["writes"],
        "read_fraction": st["read_fraction"],
        "llc_mpki": st["llc_mpki"],
        "dram_requests_per_kilo_instr": st["dram_requests_per_kilo_instr"],
        "offered_bandwidth_gbps": st["offered_bandwidth_gbps"],
        "last_cycle": st["last_cycle"],
        "window_footprint_mib": st["window_footprint_mib"],
        "dram_footprint_mib": st["dram_footprint_mib"],
        "l2_valid_lines_at_window_start": st["l2_valid_lines_at_window_start"],
        "trace": os.path.relpath(trace, study),
        "sha256": h.hexdigest(),
    })
doc = {
    "description": "M8 real-program CPU traces (DESIGN.md 5.4): data references "
                   "recorded with DynamoRIO drmemtrace, filtered by a private "
                   "L1D/L2 model, physical pages from a seeded random allocator",
    "dynamorio": "DynamoRIO 11.3.0 (release_11.3.0-1), drmemtrace online + refdump",
    "host": host,
    "glibc_tunables": tunables,
    "address_layout": "setarch -R (no ASLR), env -i with a fixed environment",
    "generator": "workloads/real/capture.sh",
    "traces": traces,
}
with open(out, "w") as f:
    json.dump(doc, f, indent=2)
    f.write("\n")
print("wrote %s (%d traces)" % (out, len(traces)))
EOF
    rm -f "$tmp"
}

main() {
    [ $# -ge 1 ] || { sed -n '5,10p' "$0"; exit 2; }
    local cmd=$1; shift
    local ws=("$@"); [ ${#ws[@]} -gt 0 ] || ws=("${ALL_WORKLOADS[@]}")
    case "$cmd" in
    calibrate) cmd_calibrate "${ws[@]}" ;;
    capture)   cmd_capture "${ws[@]}" ;;
    filter)    cmd_filter "${ws[@]}" ;;
    params)    cmd_params ;;
    all)       cmd_capture "${ws[@]}"; cmd_filter "${ws[@]}"; cmd_params ;;
    *) sed -n '5,10p' "$0"; exit 2 ;;
    esac
}

main "$@"
