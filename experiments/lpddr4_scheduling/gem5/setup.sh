#!/usr/bin/env bash
# Reproduce the gem5 RISC-V + DRAMsim3 environment of milestone M10 from scratch.
#
# usage: gem5/setup.sh [step ...]      (default: all steps, in this order)
#
#   gem5       shallow clone of the pinned gem5 tag; the commit is checked
#   m4         GNU m4 from the GNU source tarball into third_party/m4 (gem5 needs m4)
#   venv       python venv third_party/venv with the pinned SCons (hash-checked)
#   toolchain  prebuilt riscv64 Linux glibc GCC toolchain into third_party/riscv
#   dramsim3   copy of this fork (git archive $DRAMSIM3_REF) into
#              gem5/ext/dramsim3/DRAMsim3 and libdramsim3.so built there with
#              CMake; run this step again to refresh the copy (no gem5 rebuild
#              is needed while src/dramsim3.h keeps its API: gem5 loads the
#              library at run time through its RPATH)
#   patch      apply gem5/patches/*.patch to gem5 (skipped when already applied)
#   smokecfg   64-byte-burst LPDDR4 config for smoke tests (see README.md)
#   bench      benchmarks: native (logic check on small sizes) and RISC-V static
#   check      sanity checks of all of the above, including the DRAMsim3 API
#              check program api_check.cc
#
# Environment: THIRD_PARTY (default <study>/third_party), DRAMSIM3_REF (default
# HEAD). Everything is written under THIRD_PARTY; nothing tracked by git is
# modified. Steps that use noticeable CPU or RAM run under the study's limits
# (scripts/resources.py --task dramsim3). The gem5 build itself is build.sh.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)   # <study>/gem5
EXP=$(dirname "$HERE")                                # <study>
REPO=$(git -C "$EXP" rev-parse --show-toplevel)
TP=${THIRD_PARTY:-$EXP/third_party}
DL=$TP/downloads
GEM5=$TP/gem5
DRAMSIM3_REF=${DRAMSIM3_REF:-HEAD}

# ---- pinned versions -------------------------------------------------------
GEM5_TAG=v26.0.0.0
GEM5_SHA=fed0e07e930fecf1e73dce94dd44e69a5bf70c46      # commit of the tag
M4_VER=1.4.21
M4_SHA256=f25c6ab51548a73a75558742fb031e0625d6485fe5f9155949d6486a2408ab66
SCONS_VER=4.11.1
SCONS_SHA256=454cef364348053422696e3d2ecb4fa593c96a624f955842eaaea64f95c8d11d
TC_TAG=2026.10.29                                      # riscv-collab release
TC_ASSET=riscv64-glibc-ubuntu-24.04-gcc.tar.xz
TC_SHA256=f2d825744278dd53922e29f05b4a0660599ae8284b9348a3e31e2da5502afbed
CMAKE_VER=4.4.5                                        # run through uvx
CMAKE="uvx --from cmake==$CMAKE_VER cmake"
RVGCC=$TP/riscv/bin/riscv64-unknown-linux-gnu-gcc

say() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# JOBS and LIMIT_PREFIX (cgroup memory cap, CPU quota, nice) for a task.
limits() {
    eval "$(python3 "$EXP/scripts/resources.py" --task "${1:-dramsim3}" --shell)"
    echo "limits: JOBS=$JOBS LIMIT_PREFIX=$LIMIT_PREFIX"
}

# fetch URL FILE SHA256: download into third_party/downloads once, then check.
fetch() {
    local url=$1 out=$DL/$2 sum=$3
    mkdir -p "$DL"
    if [ ! -f "$out" ]; then
        curl -fL --retry 3 -o "$out.part" "$url"
        mv "$out.part" "$out"
    fi
    echo "$sum  $out" | sha256sum -c --quiet - || die "checksum mismatch: $out"
}

step_gem5() {
    say "gem5 $GEM5_TAG"
    if [ ! -d "$GEM5/.git" ]; then
        git clone -q -c advice.detachedHead=false --depth 1 \
            --branch "$GEM5_TAG" https://github.com/gem5/gem5.git "$GEM5"
    fi
    local sha
    sha=$(git -C "$GEM5" rev-parse HEAD)
    [ "$sha" = "$GEM5_SHA" ] || die "gem5 is at $sha, expected $GEM5_SHA"
    echo "gem5 at $sha"
}

step_m4() {
    say "GNU m4 $M4_VER"
    if "$TP/m4/bin/m4" --version 2>/dev/null | grep -q " $M4_VER\$"; then
        echo "already installed"; return
    fi
    fetch "https://ftp.gnu.org/gnu/m4/m4-$M4_VER.tar.xz" "m4-$M4_VER.tar.xz" "$M4_SHA256"
    mkdir -p "$TP/src"
    rm -rf "$TP/src/m4-$M4_VER"
    tar -xJf "$DL/m4-$M4_VER.tar.xz" -C "$TP/src"
    limits dramsim3
    (cd "$TP/src/m4-$M4_VER" &&
        $LIMIT_PREFIX ./configure -q --prefix="$TP/m4" &&
        $LIMIT_PREFIX make -s -j"$JOBS" &&
        make -s install) > "$TP/src/m4-$M4_VER.log" 2>&1 ||
        die "m4 build failed (see $TP/src/m4-$M4_VER.log)"
    "$TP/m4/bin/m4" --version | head -1
}

step_venv() {
    say "python venv with SCons $SCONS_VER"
    [ -x "$TP/venv/bin/python" ] || python3 -m venv "$TP/venv"
    printf 'scons==%s --hash=sha256:%s\n' "$SCONS_VER" "$SCONS_SHA256" \
        > "$TP/venv/requirements.txt"
    "$TP/venv/bin/pip" install -q --disable-pip-version-check \
        --require-hashes -r "$TP/venv/requirements.txt"
    "$TP/venv/bin/scons" --version | grep -m1 'SCons:'
}

step_toolchain() {
    say "RISC-V toolchain $TC_TAG $TC_ASSET"
    if [ -x "$RVGCC" ] && [ "$(cat "$TP/riscv/RELEASE" 2>/dev/null)" = "$TC_TAG $TC_ASSET" ]; then
        echo "already installed"; return
    fi
    local file=${TC_ASSET%.tar.xz}-$TC_TAG.tar.xz
    fetch "https://github.com/riscv-collab/riscv-gnu-toolchain/releases/download/$TC_TAG/$TC_ASSET" \
        "$file" "$TC_SHA256"
    rm -rf "$TP/riscv"
    limits dramsim3
    $LIMIT_PREFIX tar -xJf "$DL/$file" -C "$TP"      # the tarball holds riscv/
    echo "$TC_TAG $TC_ASSET" > "$TP/riscv/RELEASE"
    "$RVGCC" --version | head -1
}

step_dramsim3() {
    local dst=$GEM5/ext/dramsim3/DRAMsim3 bld=$TP/build/dramsim3 sha
    [ -d "$GEM5/ext/dramsim3" ] || die "run the gem5 step first"
    sha=$(git -C "$REPO" rev-parse "$DRAMSIM3_REF^{commit}")
    say "DRAMsim3 fork $sha ($DRAMSIM3_REF) -> $dst"
    if ! git -C "$REPO" diff --quiet "$sha" -- src configs CMakeLists.txt ext; then
        echo "WARNING: the working tree differs from $sha in src/, configs/, ext/ or"
        echo "CMakeLists.txt; the copy holds the committed tree only (git archive)."
    fi
    rm -rf "$dst" "$bld"
    mkdir -p "$dst" "$bld"
    git -C "$REPO" archive "$sha" | tar -x -C "$dst"
    echo "$sha" > "$dst/FORK_COMMIT"
    limits dramsim3
    $LIMIT_PREFIX $CMAKE -S "$dst" -B "$bld" -DCMAKE_BUILD_TYPE=Release > "$bld/cmake.log"
    $LIMIT_PREFIX $CMAKE --build "$bld" --target dramsim3 -j "$JOBS" >> "$bld/cmake.log"
    [ -f "$dst/libdramsim3.so" ] || die "libdramsim3.so not built (see $bld/cmake.log)"
    ls -l "$dst/libdramsim3.so"
}

step_patch() {
    say "gem5 patches"
    local p
    for p in "$HERE"/patches/*.patch; do
        [ -e "$p" ] || continue
        if git -C "$GEM5" apply --reverse --check "$p" 2>/dev/null; then
            echo "already applied: $(basename "$p")"
        else
            git -C "$GEM5" apply --check "$p" || die "cannot apply $p"
            git -C "$GEM5" apply "$p"
            echo "applied: $(basename "$p")"
        fi
    done
}

# gem5 requires bus_width * BL / 8 to equal the 64-byte cache line. The sample
# LPDDR4_8Gb_x16_2400.ini has bus_width = 64 (128-byte bursts), so the smoke
# test uses a copy with bus_width = 32: two x16 devices in lockstep, like the
# study's LPDDR4-2133 x32 config. Timing and everything else are unchanged.
step_smokecfg() {
    say "smoke-test config"
    local src=$GEM5/ext/dramsim3/DRAMsim3/configs/LPDDR4_8Gb_x16_2400.ini
    local dst=$TP/configs/LPDDR4_8Gb_x16_2400_bw32.ini
    [ -f "$src" ] || die "run the dramsim3 step first"
    mkdir -p "$TP/configs"
    sed -e 's/^bus_width = 64$/bus_width = 32/' "$src" > "$dst"
    grep -q '^bus_width = 32$' "$dst" || die "bus_width not found in $src"
    echo "$dst"
}

step_bench() {
    say "benchmarks"
    limits dramsim3
    local mk="make -s -C $HERE/bench OUT=$TP/bench CROSS=$TP/riscv/bin/riscv64-unknown-linux-gnu-"
    $LIMIT_PREFIX $mk -j"$JOBS" riscv native
    $LIMIT_PREFIX $mk check          # native, small sizes: every line OK
    $LIMIT_PREFIX $mk check-riscv    # RISC-V under QEMU user mode = native
    file "$TP/bench/riscv/stream"
}

step_check() {
    say "checks"
    local tmp=$TP/tmp/check
    rm -rf "$tmp"; mkdir -p "$tmp"
    "$TP/m4/bin/m4" --version | head -1
    "$TP/venv/bin/scons" --version | grep -m1 'SCons:'
    git -C "$GEM5" describe --tags --exact-match HEAD
    # the toolchain builds static RISC-V binaries
    printf '#include <stdio.h>\nint main(void){puts("hello");return 0;}\n' > "$tmp/hello.c"
    "$RVGCC" -static -O2 -o "$tmp/hello" "$tmp/hello.c"
    file "$tmp/hello" | tee "$tmp/hello.file"
    grep -q 'RISC-V' "$tmp/hello.file" && grep -q 'statically linked' "$tmp/hello.file" ||
        die "the toolchain did not build a static RISC-V binary"
    # the gem5 patches are applied
    for p in "$HERE"/patches/*.patch; do
        git -C "$GEM5" apply --reverse --check "$p" || die "not applied: $p"
    done
    # libdramsim3.so is where gem5 looks for it, and gem5's calls work on it
    local ds=$GEM5/ext/dramsim3/DRAMsim3
    echo "DRAMsim3 copy: $(cat "$ds/FORK_COMMIT")"
    g++ -std=c++20 -O1 -Wall -I"$GEM5/ext/dramsim3" "$HERE/api_check.cc" \
        -L"$ds" -Wl,-rpath,"$ds" -ldramsim3 -o "$tmp/api_check"
    local cfg n=0
    for cfg in "$EXP/configs/LPDDR4_2133_x32.ini" \
               "$TP/configs/LPDDR4_8Gb_x16_2400_bw32.ini"; do
        [ -f "$cfg" ] || continue
        n=$((n + 1)); mkdir -p "$tmp/api$n"
        echo "api_check $cfg"
        (cd "$tmp" && ./api_check "$cfg" "api$n") || die "api_check failed"
    done
    echo "all checks passed"
}

ALL="gem5 m4 venv toolchain dramsim3 patch smokecfg bench check"
for s in ${@:-$ALL}; do
    case " $ALL " in
        *" $s "*) "step_$s" ;;
        *) die "unknown step '$s' (steps: $ALL)" ;;
    esac
done
