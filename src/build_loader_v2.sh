#!/bin/bash
# Build the ZV-1 preload loader (glibc 2.11.2 firmware-linked build).
# Linking against a modern host glibc (2.34+) introduces pthread_create@GLIBC_2.34 /
# __stat64_time64@GLIBC_2.34 which the camera's glibc 2.11.2 cannot satisfy.
# This script instead links directly against the user-supplied firmware
# libpthread/libc/ld (old-sysroot equivalent), so every version requirement is taken
# from the libraries present on the camera, DT_NEEDED gains libpthread.so.0, and
# --no-undefined proves at link time that nothing is left unresolved (weak crt
# references excepted). The result is then checked symbol-by-symbol against the
# same firmware libraries.
# Usage: build_loader_v2.sh MLV2_BUILD_DIR OUT_DIR FW_LIB_DIR
#   MLV2_BUILD_DIR: output of build_wsl.sh --target zv1 (mlv2.req, core.bin, build.json)
#   OUT_DIR: created fresh; receives zv1_mlv2_loader.so, the host test binary and logs.
#   FW_LIB_DIR: unpacked firmware /lib (libpthread-2.11.2.so, libc-2.11.2.so, ld-2.11.2.so)
set -euo pipefail
MLV2_BUILD=$1
OUT=$2
FW_LIB=$3
HERE=$(cd "$(dirname "$0")" && pwd)
for lib in libpthread-2.11.2.so libc-2.11.2.so ld-2.11.2.so; do
    if [ ! -f "$FW_LIB/$lib" ]; then
        echo "firmware library missing: $FW_LIB/$lib" >&2
        exit 1
    fi
done
mkdir "$OUT"

# Pins come from the actual build outputs; a placeholder pin set must never ship.
python3 "$HERE/gen_pins.py" "$MLV2_BUILD" "$OUT/zv1_pins.h"
if grep -q '0000000000000000' "$OUT/zv1_pins.h"; then
    echo "pin generation produced a placeholder; refusing to build" >&2
    exit 1
fi
cp "$HERE/zv1_loader.c" "$HERE/zv1_loader.h" "$HERE/zv1_sha256.c" "$HERE/zv1_sha256.h" "$OUT/"

CC=arm-linux-gnueabi-gcc
# Compile the copies in $OUT: the generated zv1_pins.h lives there, and a quoted #include
# searches the source file's own directory first — building from $HERE would pick up the
# placeholder pins that sit next to the master sources.
# Link order matters: libpthread first, so pthread_* and the cancellation-point
# wrappers (write/close/open64/fsync/__errno_location) bind to libpthread as
# they would in a normal old-glibc -lpthread link, not to the libc stubs.
# --no-as-needed guards DT_NEEDED libpthread.so.0 against --as-needed dropping
# it; --no-undefined turns any symbol the firmware cannot provide into a
# build failure instead of a camera-side surprise.
"$CC" -O2 -fPIC -shared -fvisibility=hidden -Wall -Wextra -Werror -march=armv7-a -mfloat-abi=soft \
    -Wl,-soname,zv1_mlv2_loader.so,-z,noexecstack,-z,max-page-size=0x1000,-z,common-page-size=0x1000,--build-id=none,--no-undefined \
    -I"$OUT" "$OUT/zv1_loader.c" "$OUT/zv1_sha256.c" -o "$OUT/zv1_mlv2_loader.so" \
    -Wl,--no-as-needed \
    "$FW_LIB/libpthread-2.11.2.so" "$FW_LIB/libc-2.11.2.so" "$FW_LIB/ld-2.11.2.so" \
    -Wl,--as-needed
arm-linux-gnueabi-strip -s "$OUT/zv1_mlv2_loader.so"
size=$(stat -c%s "$OUT/zv1_mlv2_loader.so")
echo "loader size: $size"
if [ "$size" -gt 65536 ]; then
    echo "loader exceeds the 64 KiB sanity bound" >&2
    exit 1
fi
arm-linux-gnueabi-readelf -d "$OUT/zv1_mlv2_loader.so" | grep NEEDED || true

# Symbol-by-symbol verification against the firmware libraries; a failure
# here fails the build (pipefail) rather than shipping a candidate.
python3 "$HERE/verify_loader_symbols.py" "$OUT/zv1_mlv2_loader.so" "$FW_LIB" \
    | tee "$OUT/symbol-check.log"

# Host test build: same sources, host platform layer, pins of the same build outputs.
gcc -O2 -Wall -Wextra -Werror -DZV1L_HOST_TEST -I"$OUT" -I"$HERE" \
    "$OUT/zv1_loader.c" "$OUT/zv1_sha256.c" "$HERE/test_zv1_loader_host.c" \
    -o "$OUT/test_zv1_loader_host"
echo "build_loader_v2.sh done"
