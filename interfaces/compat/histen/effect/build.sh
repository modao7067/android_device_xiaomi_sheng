#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cd "$(mktemp -d "$src/out.XXXXXX")"
export OUT_DIR=$PWD TMPDIR=$PWD
exec > >(tee build.log) 2>&1
set -x
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
tools="$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin"
reports=/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports
system="$reports/oppo-audio-offline-20261206-101657/qemu-root/system"
libc="$top/bionic/libc"
flags=(--target=aarch64-linux-android35 -nostdlibinc -std=gnu11 -O2 -Wall -Wextra -Werror -fPIC
       -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64" -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi"
       -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include")
link=(-nostdlib -fuse-ld=lld -L"$system/lib64" -Wl,-z,defs,-z,relro,-z,now,-z,max-page-size=16384,--build-id=sha1)
plugin=libsheng_histen_speaker_effect.so
"$tools/clang" "${flags[@]}" -fvisibility=hidden -shared '-Wl,-rpath,$ORIGIN' -Wl,-soname,"$plugin" "${link[@]}" "$src/effect.c" "$src/transport.c" -ldl -lc -o "$plugin"
"$tools/llvm-nm" -D --defined-only "$plugin"
readelf -d "$plugin"
sha256sum "$plugin" > SHA256SUMS
cat SHA256SUMS
if [[ -f "$src/replay.c" ]]; then
  crt="$top/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o"
  "$tools/clang" "${flags[@]}" -pie "${link[@]}" "$crt" "$src/replay.c" -ldl -lc -o replay
fi
# Test-only DSO; never install or include it in the candidate mount.
mkdir fault-fixture
"$tools/clang" "${flags[@]}" -shared -Wl,-soname,libsheng_histen_direct.so "${link[@]}" "$src/fault_direct_test.c" -lc -o fault-fixture/libsheng_histen_direct.so
