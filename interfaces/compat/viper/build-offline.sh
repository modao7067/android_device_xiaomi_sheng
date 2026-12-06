#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
report=${VIPER_REPORT:-/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/viper-sheng-legacy-20261206}
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
out=${OUT_DIR:?set to an empty local build directory}
mkdir -p "$out"
cd "$out"
[[ -z $(ls -A) ]]
export TMPDIR=$PWD/tmp
mkdir tmp src obj
pin=eb65772bb01ef9040f8be034bd9315460f31394c
git --no-optional-locks -C "$report/driver" archive "$pin" -- src CMakeLists.txt | tar -x -C src
cc=$top/prebuilts/clang/host/linux-x86/clang-r584948b
base=$top/out-sheng-pixel-final-20261205-r2/soong
pub=$(realpath "$report/../oppo-audio-offline-20261206-101657/qemu-root")
crt=$base/.intermediates/bionic/libc
variant=android_vendor_arm64_armv8-2a-dotprod_kryo
cxx=$cc/android_libc++/ndk/aarch64
incs=(--target=aarch64-linux-android35 --sysroot="$base/ndk/sysroot" -isystem "$base/ndk/sysroot/usr/include/aarch64-linux-android" -nostdinc++ -isystem "$cxx/include/c++/v1" -isystem "$cc/include/c++/v1" -Isrc/src/include)
mapfile -t files < <(sed -n '/^set(FILES/,/^add_library/p' src/CMakeLists.txt | sed -nE 's/^ +((src\/[^ )]+\.cpp)).*/\1/p')
case ${VIPER_PROFILE:-upstream} in
    upstream) replay_flags=() ;;
    sheng-speaker)
        cp "$here/sheng-speaker.cpp" src/src/ViPER4Android.cpp
        replay_flags=(-DSHENG_VIPER_READBACK)
        ;;
    *) echo 'unknown VIPER_PROFILE' >&2; exit 2 ;;
esac
set -x
"$cc/bin/clang++" "${incs[@]}" -std=gnu++17 -fPIC -O3 -flto -DNDEBUG -DVERSION_CODE=20231210 '-DVERSION_NAME="0.6.1"' -shared -nostdlib -Wl,-z,defs,-soname,libv4a_re.so "$crt/crtbegin_so/$variant/crtbegin_so.o" "${files[@]/#/src/}" -L"$pub/system/lib64" -Wl,--start-group "$cxx/lib/libc++_static.a" "$cxx/lib/libc++abi.a" "$cc/runtimes_ndk_cxx/aarch64/libunwind.a" "$cc/runtimes_ndk_cxx/libclang_rt.builtins-aarch64-android.a" -Wl,--end-group -llog -lm -ldl -lc "$crt/crtend_so/$variant/crtend_so.o" -o libv4a_re.so
"$cc/bin/clang++" "${incs[@]}" -std=gnu++17 -Isrc/src "${replay_flags[@]}" -fPIE -pie -nostdlib "$crt/crtbegin_dynamic/$variant/crtbegin_dynamic.o" "$here/replay.cpp" -L"$pub/system/lib64" -ldl -lc "$crt/crtend_android/$variant/crtend_android.o" -o replay
