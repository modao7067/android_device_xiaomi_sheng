#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
top=$(realpath -e "${ANDROID_BUILD_TOP:-$src/../../../../../../..}")
system=$(realpath -m "${HISTEN_ANDROID_SYSTEM:-$src/inputs/android-system}")
crt=$(realpath -m "${HISTEN_CRTBEGIN:-$src/inputs/crtbegin_dynamic.o}")
for lib in libc.so libdl.so libm.so; do
  [[ -f $system/lib64/$lib ]] || { echo "HISTEN_ANDROID_SYSTEM: missing $system/lib64/$lib" >&2; exit 2; }
done
[[ -f $crt ]] || { echo "HISTEN_CRTBEGIN: missing AArch64 crtbegin object $crt" >&2; exit 2; }
cd "$(mktemp -d "$src/out.XXXXXX")"
export OUT_DIR=$PWD TMPDIR=$PWD
exec > >(tee build.log) 2>&1
set -x
tools="$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin"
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
  "$tools/clang" "${flags[@]}" -pie "${link[@]}" "$crt" "$src/replay.c" -ldl -lc -o replay
fi
# Test-only DSO; never install or include it in the candidate mount.
mkdir fault-fixture
"$tools/clang" "${flags[@]}" -shared -Wl,-soname,libsheng_histen_direct.so "${link[@]}" "$src/fault_direct_test.c" -lc -o fault-fixture/libsheng_histen_direct.so
