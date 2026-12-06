#!/bin/bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
top=${ANDROID_BUILD_TOP:-$(realpath "$src/../../../../../../..")}
prior=${SHENG_BUILD:-$top/out-sheng-pixel-final-20261205-r2}
product=$prior/target/product/sheng
ints=$prior/soong/.intermediates
out=$(mktemp -d "$src/out.XXXXXXXX")
export OUT_DIR=$out TMPDIR=$out
cd "$top"
cc=$top/prebuilts/clang/host/linux-x86/clang-r584948b
includes=()
for h in system/libhidl/{base,transport}/include system/core/{libcutils,libutils,libutils/binder,libsystem}/include system/libbase/include system/logging/liblog/include system/media/audio/include hardware/libhardware/include_all system/libfmq/base system/libfmq/include frameworks/native/libs/binder/include; do includes+=(-isystem "$top/$h"); done
for h in "$ints"/hardware/interfaces/audio/{effect,common}/7.0/*_genc++_headers/gen "$ints"/system/libhidl/transport/{base,manager,safe_union}/1.0/*_genc++_headers/gen; do includes+=(-isystem "$h"); done
crt=$ints/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o
"$cc/bin/clang++" --target=aarch64-linux-android35 -std=c++20 -fPIE -pie -fno-rtti -fno-exceptions -O2 -Wall -Wextra -Werror -nostdinc++ -nostdlibinc -nostdlib -isystem "$cc/android_libc++/platform_noexcept/aarch64/include/c++/v1" -isystem "$cc/include/c++/v1" -isystem bionic/libc/include -isystem bionic/libc/kernel/uapi/asm-arm64 -isystem bionic/libc/kernel/uapi -isystem bionic/libc/kernel/android/uapi "${includes[@]}" "$crt" "$src/query.cpp" -L"$product/system/lib64" -L"$product/vendor/lib64" -L"$product/system/lib64/bootstrap" -l:android.hardware.audio.effect@7.0.so -lhidlbase -lutils -lc++ -lc -o "$out/query"
printf '%s\n' "$out/query"
