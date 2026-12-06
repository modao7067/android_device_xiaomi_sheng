#!/bin/bash
set -eu -o pipefail
src=$(cd "$(dirname "$0")" && pwd); top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}; prior=${SHENG_BUILD:-$top/out-sheng-pixel-final-20261205-r2}
r=${1:?reports directory}; donor=$r/oppo-audio-offline-20261206-101657; root=$donor/qemu-root; odm=$donor/libs/odm; product=$prior/target/product/sheng; d=$(mktemp -d "$src/../out.mapping.XXXXXXXX"); cd "$d"; export TMPDIR=$d OUT_DIR=$d; ulimit -c 0; exec > >(tee run.log) 2>&1; pwd
mkdir -p root/odm/etc/spatializer; ln -s "$root/system" root/system; ln -s "$root/apex" root/apex; ln -s "$odm" root/odm/lib64
mkdir donor-mount
unshare --mount --propagation private bash -eu -c 'mount -t erofs -o ro,loop "$1" donor-mount; cp -a donor-mount/etc/spatializer/. root/odm/etc/spatializer/; umount donor-mount' _ "$r/oppo-oreality-20261206-0743/odm.img"
(cd root/odm/etc/spatializer; sha256sum -- *.bin > "$d/spatial-assets.sha256")
(cd root/odm; sha256sum -c "$src/../inputs.sha256")
tc=$top/prebuilts/clang/host/linux-x86/clang-r584948b; hdr=$top/bionic/libc; bind=$top/frameworks/native/libs/binder/ndk; ints=$prior/soong/.intermediates; gen=$ints/system/hardware/interfaces/media/android.media.audio.common.types-V2-ndk-source/gen/include
probe_source=$src/probe.cpp
extra=()
analyzer=$src/analyze.py
crt=$ints/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o
if [[ ${2:-mapping} == pcm ]]; then
    probe_source=$src/compare_pcm.cpp
    analyzer=$src/check_pcm.py
    "$tc/bin/clang" --target=aarch64-linux-android35 -std=c11 -O2 -fPIC -Wall -Wextra -Werror -nostdlibinc \
        -isystem "$hdr/include" -isystem "$hdr/kernel/uapi/asm-arm64" -isystem "$hdr/kernel/uapi" \
        -isystem "$hdr/kernel/android/uapi" -c "$src/../speaker.c" -o speaker.o
    extra=(speaker.o -loplus_audiox)
fi
"$tc/bin/clang++" --target=aarch64-linux-android35 -std=c++20 -nostdinc++ -nostdlibinc -nostdlib -pie -fno-exceptions -fno-rtti -Wl,--export-dynamic -isystem "$tc/android_libc++/ndk/aarch64/include/c++/v1" -isystem "$tc/include/c++/v1" -isystem "$hdr/include" -isystem "$hdr/kernel/uapi/asm-arm64" -isystem "$hdr/kernel/uapi" -isystem "$hdr/kernel/android/uapi" -I"$bind/include_cpp" -I"$bind/include_ndk" -I"$bind/include_platform" -I"$gen" "$crt" "$probe_source" -L"$odm" -L"$root/system/lib64" -L"$product/system/lib64" "${extra[@]}" -lOplusSpatializerAidl -lc++_shared -ldl -lc -o probe
libs=$odm:$root/system/lib64:$product/system/lib64:$product/system/lib64/bootstrap:$product/vendor/lib64:$product/system_ext/lib64
python3 -B "$analyzer" "$d" "$root/system/bin/linker64" "$libs" "${@:3}"
