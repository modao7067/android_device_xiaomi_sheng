#!/usr/bin/env bash
set -euo pipefail
dir=$(cd "$(dirname "$0")" && pwd)
top=$(realpath -e "${ANDROID_BUILD_TOP:-$dir/../../../../../../../..}")
cc=$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang
libc=$top/bionic/libc
system=$(realpath -e "${HISTEN_ANDROID_SYSTEM:?provide the Android system directory}")
crt=$(realpath -e "${HISTEN_CRTBEGIN:?provide AArch64 crtbegin_dynamic.o}")
cd "$(mktemp -d "$dir/../out.XXXXXX")"
export TMPDIR=$PWD OUT_DIR=$PWD
exec > >(tee build.log) 2>&1
set -x
"$cc" --target=aarch64-linux-android35 -nostdlibinc -std=gnu11 -O2 -Wall -Wextra -Werror -fPIE \
  -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64" -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi" \
  -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include" \
  -pie -nostdlib -fuse-ld=lld -Wl,-dynamic-linker,/system/bin/linker64,-z,max-page-size=16384,-z,now,--build-id=sha1 \
  "$crt" "$dir/probe.c" -L"$system/lib64" -ldl -lc -o histen-cadence-probe
sha256sum histen-cadence-probe > SHA256SUMS
pwd
