#!/usr/bin/env bash
# setup.sh: download the pinned DynamoRIO release and benchmark sources for M8
# (real-program CPU traces), check their SHA-256, unpack them and build
# everything with the Makefile next to this script, through the study's
# resource limiter. No root needed. Re-running skips what is already there.
#
# Layout (git-ignored):
#   third_party/dynamorio-11.3.0/       DynamoRIO release package
#   third_party/m08_real/dl/            downloaded archives
#   third_party/m08_real/src/           benchmark sources
#   third_party/m08_real/data/enwik8    input of xz
#   third_party/m08_real/build/         tools and benchmark binaries
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STUDY=$(cd "$HERE/../.." && pwd)
TP=${TP:-$STUDY/third_party}
M8=$TP/m08_real
DL=$M8/dl
SRC=$M8/src
DATA=$M8/data
DR_VER=11.3.0
DR=$TP/dynamorio-$DR_VER

# name | url | sha256
PINS=(
"DynamoRIO-Linux-$DR_VER.tar.gz|https://github.com/DynamoRIO/dynamorio/releases/download/release_$DR_VER-1/DynamoRIO-Linux-$DR_VER.tar.gz|ae02049df5c4daeb82d4087aaa0d38bf58cdd26b38fb6042dccf27cbc32ceed9"
"stream.c|https://www.cs.virginia.edu/stream/FTP/Code/stream.c|a52bae5e175bea3f7832112af9c085adab47117f7d2ce219165379849231692b"
"gapbs-b5e3e19c.tar.gz|https://github.com/sbeamer/gapbs/archive/b5e3e19c2845f22fb338f4a4bc4b1ccee861d026.tar.gz|b494c44636b0cbcb683d14a7d2f447f12442b5a6eb9cb1c527a1ea8c8cd7762e"
"xz-5.8.1.tar.gz|https://github.com/tukaani-project/xz/releases/download/v5.8.1/xz-5.8.1.tar.gz|507825b599356c10dca1cd720c9d0d0c9d5400b9de300af00e4d1ea150795543"
"enwik8.zip|https://mattmahoney.net/dc/enwik8.zip|547994d9980ebed1288380d652999f38a14fe291a6247c157c3d33d4932534bc"
)
ENWIK8_SHA256=2b49720ec4d78c3c9fabaee6e4179a5e997302b3a70029f30f2d582218c024a8

mkdir -p "$DL" "$SRC" "$DATA"

for pin in "${PINS[@]}"; do
    IFS='|' read -r name url sum <<< "$pin"
    if [ ! -f "$DL/$name" ]; then
        echo "download $name"
        curl -fsSL --retry 3 -o "$DL/$name.part" "$url"
        mv "$DL/$name.part" "$DL/$name"
    fi
    echo "$sum  $DL/$name" | sha256sum -c --quiet - \
        || { echo "checksum mismatch: $DL/$name" >&2; exit 1; }
done

unpack() {  # archive dest
    [ -d "$2" ] && return 0
    mkdir -p "$2.part"
    tar -xzf "$1" -C "$2.part" --strip-components=1
    mv "$2.part" "$2"
}
unpack "$DL/DynamoRIO-Linux-$DR_VER.tar.gz" "$DR"
unpack "$DL/gapbs-b5e3e19c.tar.gz" "$SRC/gapbs"
unpack "$DL/xz-5.8.1.tar.gz" "$SRC/xz-5.8.1"
mkdir -p "$SRC/stream" && cp "$DL/stream.c" "$SRC/stream/stream.c"
if [ ! -f "$DATA/enwik8" ]; then
    python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extract("enwik8", sys.argv[2])' \
        "$DL/enwik8.zip" "$DATA"
fi
echo "$ENWIK8_SHA256  $DATA/enwik8" | sha256sum -c --quiet -

# DynamoRIO must run on this kernel: a quick check with the inscount sample.
if ! "$DR/bin64/drrun" -c "$DR/samples/bin64/libinscount.so" -- /bin/true \
        > /dev/null 2>&1; then
    echo "drrun does not work on $(uname -r): try a newer DynamoRIO build" >&2
    exit 1
fi

eval "$(python3 "$STUDY/scripts/resources.py" --task dynamorio --shell)"
# shellcheck disable=SC2086
$LIMIT_PREFIX make -C "$HERE" -j"$JOBS" TP="$TP" all
$LIMIT_PREFIX make -C "$HERE" TP="$TP" test
echo "setup done: DynamoRIO $DR_VER at $DR, binaries in $M8/build"
