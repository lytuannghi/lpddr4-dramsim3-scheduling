#!/usr/bin/env bash
# Build gem5 (build/RISCV/gem5.opt, with DRAMsim3) inside the study's limits.
#
# usage: gem5/build.sh [--now | --check]
#   (none)   wait for the off-hours window (18:00-07:00), then build with the
#            limits scripts/resources.py gives for task gem5build at that time
#   --now    build now with the current limits (daytime: a few jobs, nice 19)
#   --check  daytime-safe: configure gem5 and compile only the two DRAMsim3
#            objects (the patched dramsim3.cc and the wrapper)
#
# Run setup.sh first. It can be started at any time and left running:
#   nohup gem5/build.sh > /dev/null 2>&1 &
# from a login session that stays open (the limits use a systemd user scope,
# which needs the user's systemd instance). Output: third_party/logs/.
# The build is incremental: when a job is killed by the memory cap, the script
# retries with half the jobs, then with one job; it can also simply be rerun.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
EXP=$(dirname "$HERE")
TP=${THIRD_PARTY:-$EXP/third_party}
GEM5=$TP/gem5
RES=$EXP/scripts/resources.py
MODE=${1:-wait}
TARGETS=build/RISCV/gem5.opt
# style hooks off (non-interactive); ld told to save memory at the final link
SCONS_FLAGS="--ignore-style --limit-ld-memory-usage"

case $MODE in
    wait | --now | --check) ;;
    *) echo "usage: $0 [--now | --check]" >&2; exit 2 ;;
esac
[ -f "$GEM5/ext/dramsim3/DRAMsim3/libdramsim3.so" ] ||
    { echo "run gem5/setup.sh first" >&2; exit 1; }
for p in "$HERE"/patches/*.patch; do
    git -C "$GEM5" apply --reverse --check "$p" 2>/dev/null ||
        { echo "patch not applied: $p (run gem5/setup.sh patch)" >&2; exit 1; }
done
export PATH="$TP/m4/bin:$TP/venv/bin:$PATH"
mkdir -p "$TP/logs"
LOG=$TP/logs/gem5build-$(date +%Y%m%d-%H%M%S).log

echo "$(date '+%F %T') build.sh ${MODE}: started" > "$LOG"
WAIT=
[ "$MODE" = wait ] && WAIT=--wait-offhours    # sleeps until 18:00 if needed
[ "$MODE" = --check ] &&
    TARGETS="build/RISCV/mem/dramsim3.o build/RISCV/mem/dramsim3_wrapper.o"
LIM=$(python3 "$RES" --task gem5build $WAIT --shell 2>> "$LOG")
eval "$LIM"
{
    echo "$(date '+%F %T') gem5 $(git -C "$GEM5" describe --tags) $TARGETS"
    echo "DRAMsim3 copy: $(cat "$GEM5/ext/dramsim3/DRAMsim3/FORK_COMMIT")"
    echo "JOBS=$JOBS LIMIT_PREFIX=$LIMIT_PREFIX"
} | tee -a "$LOG"
# never build without the limits: fail now if the user scope cannot be made
if [[ $LIMIT_PREFIX == systemd-run* ]] &&
        ! systemd-run --user --scope -q true 2>> "$LOG"; then
    echo "systemd-run --user does not work (no user session?); not building" |
        tee -a "$LOG" >&2
    exit 1
fi

cd "$GEM5"
prev=0
for j in "$JOBS" $((JOBS / 2)) 1; do
    [ "$j" -ge 1 ] && { [ "$prev" -eq 0 ] || [ "$j" -lt "$prev" ]; } || continue
    prev=$j
    echo "$(date '+%F %T') scons -j$j" | tee -a "$LOG"
    # shellcheck disable=SC2086  # LIMIT_PREFIX and the lists split on purpose
    if $LIMIT_PREFIX scons $SCONS_FLAGS -j"$j" $TARGETS >> "$LOG" 2>&1; then
        # mem/dramsim3.o exists only when gem5 found ext/dramsim3/DRAMsim3
        echo "$(date '+%F %T') done: $TARGETS" | tee -a "$LOG"
        exit 0
    fi
    echo "$(date '+%F %T') scons failed with -j$j (see $LOG)" | tee -a "$LOG"
done
exit 1
