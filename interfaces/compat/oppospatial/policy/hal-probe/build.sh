#!/usr/bin/env bash
# Compile against the existing R2 generated HIDL headers and product libraries.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../../../../../../../.."
out=out-sheng-pixel-final-20261205-r2
int=$out/soong/.intermediates
product=$out/target/product/sheng
variant=android_vendor_arm64_armv8-2a-dotprod_kryo
clang=prebuilts/clang/host/linux-x86/clang-r584948b
build=$(mktemp -d "$here/out.XXXXXXXX")
export TMPDIR="$build"
echo "build=$build"
incs=()
for inc in bionic/libc/include bionic/libc/kernel/uapi bionic/libc/kernel/uapi/asm-arm64 bionic/libc/kernel/android/uapi \
  frameworks/native/libs/binder/ndk/{include_cpp,include_ndk,include_platform} system/libhidl/{base,transport}/include \
  system/libhwbinder/include system/core/libutils/{include,binder/include} system/core/libcutils/include system/libbase/include \
  system/logging/liblog/include system/libfmq/base system/libfmq/include system/core/libsystem/include; do incs+=(-isystem "$inc"); done
for spec in hardware/interfaces/audio/{7.0,7.1,common/7.0} system/libhidl/transport/{base,safe_union,manager}/1.0; do
  for gen in "$int/$spec"/*_genc++_headers/gen; do test -d "$gen"; incs+=(-I "$gen"); done
done
# Take the transaction ordinal from the same generated proxy that the product used.
header=$int/frameworks/av/media/libaudioclient/audioflinger-aidl-cpp-source/gen/include/android/media/BnAudioFlingerService.h
offset=$(sed -nE 's/.*TRANSACTION_newAudioUniqueId = .*FIRST_CALL_TRANSACTION \+ ([0-9]+);/\1/p' "$header")
outputUse=$(sed -nE 's/.*AUDIO_UNIQUE_ID_USE_OUTPUT = ([0-9]+),.*/\1/p' system/media/audio/include/system/audio.h)
aidl=frameworks/av/media/libaudioclient/aidl/android/media/AudioUniqueIdUse.aidl
[[ $offset =~ ^[0-9]+$ && $outputUse == 5 ]]
rg -q "^    OUTPUT = $outputUse," "$aidl"
echo "AudioFlinger transaction offset=$offset OUTPUT=$outputUse"
cc=("$clang/bin/clang++" --target=aarch64-linux-android36 -std=c++20 --sysroot=bionic -fPIE -O2 -Wall -Wextra -Werror -nostdinc++ \
  -isystem "$clang/android_libc++/platform/aarch64/include/c++/v1" -isystem "$clang/include/c++/v1" "${incs[@]}" -D__ANDROID_VNDK__ -DALLOC_OFFSET="$offset" -DOUTPUT_USE="$outputUse")
"${cc[@]}" -c "$here/probe.cpp" -o "$build/probe.o"
crt=$int/bionic/libc
libs=(-L"$product/vendor/lib64" -L"$product/system/lib64" -L"$product/apex/com.android.runtime/lib64/bionic")
"$clang/bin/clang++" --target=aarch64-linux-android36 -fuse-ld=lld -nostdlib -pie -Wl,-z,now,-z,relro,-z,noexecstack,-z,max-page-size=16384,--build-id=sha1 \
  -Wl,--dynamic-linker,/system/bin/linker64 "$crt/crtbegin_dynamic/$variant/crtbegin_dynamic.o" "$build/probe.o" \
  "${libs[@]}" -Wl,--as-needed -l:android.hardware.audio@7.1.so -l:android.hardware.audio@7.0.so \
  -l:android.hardware.audio.common@7.0.so -lhidlbase -lfmq -lutils -lcutils -lbinder_ndk -lc++ -lbase -llog -ldl -lm -lc \
  "$crt/crtend_android/$variant/crtend_android.o" -o "$build/sheng-spatial-open"
file "$build/sheng-spatial-open"
sha256sum "$build/sheng-spatial-open"
