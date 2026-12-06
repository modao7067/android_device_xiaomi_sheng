#!/bin/bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}; prior=${SHENG_BUILD:-$top/out-sheng-pixel-final-20261205-r2}; product=$prior/target/product/sheng
reports=${1:?pass offline reports directory}; donor=$reports/oppo-audio-offline-20261206-101657; root=$donor/qemu-root; odm=$donor/libs/odm
d=$(mktemp -d "$src/out.XXXXXXXX"); cd "$d"; export TMPDIR=$d OUT_DIR=$d; ulimit -c 0; echo "$d"; exec > >(tee run.log) 2>&1
mkdir -p root/odm/etc/spatializer; ln -s "$root/system" root/system; ln -s "$root/apex" root/apex; ln -s "$odm" root/odm/lib64
mkdir donor-mount
unshare --mount --propagation private bash -eu -c 'mount -t erofs -o ro,loop "$1" donor-mount; cp -a donor-mount/etc/spatializer/. root/odm/etc/spatializer/; umount donor-mount' _ "$reports/oppo-oreality-20261206-0743/odm.img"
(cd root/odm; sha256sum -c "$src/inputs.sha256")
mkdir backend-assets
cp "$src/assets/HP_MUSIC_BLUETOOTH.bin" "$src/../../oppoassets/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin" backend-assets/
for asset in HP_MUSIC_BLUETOOTH.bin SPAT_AUDIOX_ROOMMODEL_MUSIC.bin; do
    cmp "backend-assets/$asset" "root/odm/etc/spatializer/$asset"
done
tc=$top/prebuilts/clang/host/linux-x86/clang-r584948b; hdr=$top/bionic/libc; bind=$top/frameworks/native/libs/binder/ndk; ints=$prior/soong/.intermediates; gen=$ints/system/hardware/interfaces/media/android.media.audio.common.types-V2-ndk-source/gen/include
crt=$ints/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o
"$tc/bin/clang" --target=aarch64-linux-android35 -std=c11 -O2 -fPIC -Wall -Wextra -Werror -nostdlibinc -isystem "$hdr/include" -isystem "$hdr/kernel/uapi/asm-arm64" -isystem "$hdr/kernel/uapi" -isystem "$hdr/kernel/android/uapi" -c "$src/headphones.c" -o headphones.o
"$tc/bin/llvm-ar" rcs libsheng_oppo_spatial_headphones.a headphones.o
build_probe() {
  "$tc/bin/clang++" --target=aarch64-linux-android35 -std=c++20 -nostdinc++ -nostdlibinc -nostdlib -pie -fno-exceptions -fno-rtti -Wl,--export-dynamic -isystem "$tc/android_libc++/ndk/aarch64/include/c++/v1" -isystem "$tc/include/c++/v1" -isystem "$hdr/include" -isystem "$hdr/kernel/uapi/asm-arm64" -isystem "$hdr/kernel/uapi" -isystem "$hdr/kernel/android/uapi" -I"$bind/include_cpp" -I"$bind/include_ndk" -I"$bind/include_platform" -I"$gen" "$crt" "$1" -L"$odm" -L"$root/system/lib64" -L"$product/system/lib64"  libsheng_oppo_spatial_headphones.a -loplus_audiox -lOplusSpatializerAidl -lc++_shared -ldl -lc -o "$2"
}
build_probe "$src/reference.cpp" probe
build_probe "$src/trace.cpp" trace
libs=$odm:$root/system/lib64:$product/system/lib64:$product/system/lib64/bootstrap:$product/vendor/lib64:$product/system_ext/lib64
qemu-aarch64 -L "$d/root" -E "LD_LIBRARY_PATH=$libs" "$root/system/bin/linker64" "$d/trace" >trace.log 2>&1
for expected in 'create p=1 rc=0' 'update=1,0,5,1,0,0 rc=0' 'dev=1 rc=0' 'type=0 rc=0' 'para n=53208 rc=0' 'frames=480 channels=6 quaternion=1,0,0,0 index=16 db=0'; do
  grep -Fq "TRACE $expected" trace.log
done
for route in 128 256 536870912; do
  for mask in 3 63 1599 185919; do
   for cap in 2 4 6 8 12; do
    name=$route-$mask-$cap
    qemu-aarch64 -L "$d/root" -E "LD_LIBRARY_PATH=$libs" "$root/system/bin/linker64" "$d/probe" "$route" "$mask" "$cap" "$name.pcm" "$d/backend-assets" > "$name.log" 2>&1 || { tail -25 "$name.log"; exit 1; }
    grep -Fq 'mCurrentDevice 0x80, dev_id 1' "$name.log"
    grep -Fq 'Loading Parameter file /odm/etc/spatializer/HP_MUSIC_BLUETOOTH.bin' "$name.log"
    sha256sum "$name.pcm"
   done
  done
done
python3 -B "$src/summarize.py" "$d"
