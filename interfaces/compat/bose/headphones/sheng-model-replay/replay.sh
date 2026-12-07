#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd -P)
diag=${SHENG_DIAGNOSTICS:-/root/sheng-pixelos/diagnostics}
archive=$diag/usb3-kbuild.hVvpC4HQ/bose-headphone/integration.oFt8MT6k
guest_src=$archive/guest
stock=$diag/sheng-os3-dms.lGQQnsjy
seed=$archive/pre-launch.e72N0omO.db
platform=$(realpath "$(git -C "$src" rev-parse --show-toplevel)/../../..")
compiler=$platform/prebuilts/clang/host/linux-x86/clang-r596125
work=$(mktemp -d "$src/.run.XXXXXXXX")
trap '[[ $(realpath "$work") == "$src"/.run.* ]] && rm -rf -- "$work"' EXIT
export TMPDIR=$work
guest=$work/guest
mkdir -p "$guest"/{dev,proc,data/vendor/dolby,vendor/etc}
cp -a "$guest_src"/{lib,lib64,usr,linker64,odm} "$guest/"
cp -a "$guest_src/vendor/etc/dolby" "$guest/vendor/etc/"
cp "$stock"/{libdlbdsservice.so,libdapparamstorage.so} "$guest/lib/"
db=$guest/data/vendor/dolby/dax_sqlite3.db
cp "$seed" "$db"
cd "$guest"
sha256sum -c <<'SUMS'
ed5c4bd93b0fd3e97f8076c6d07ae2e7ca4ea15156b06d5d3e9788a6ebd57324  lib/libdlbdsservice.so
800a3148475fc795c8f6675f422967cfc51c7f75ef5123261639b814d84ff660  lib/libdapparamstorage.so
1d6112c0423a11f7802061a32321da6ee31a5e777b2ea31c16fd749d6b47d57b  data/vendor/dolby/dax_sqlite3.db
d799ae1bf1020ad9c710b30e6af36e401c4abffae7b46df5b04bae88f3392a43  odm/etc/dolby/dax-default.xml
7c1c8e15a20214761f21f6c339ab3c9990566443de3864cf341ca1ace8d9543f  vendor/etc/dolby/dax-default.xml
SUMS
"$compiler/bin/clang++" -target aarch64-linux-android35 --sysroot="$platform/bionic" \
    -nostdlib -nostdinc++ -isystem "$compiler/include/c++/v1" -isystem "$platform/bionic/libc/include" \
    -isystem "$platform/bionic/libc/kernel/uapi/asm-arm64" -isystem "$platform/bionic/libc/kernel/uapi" \
    -isystem "$platform/bionic/libc/kernel/android/uapi" -std=c++17 -fno-exceptions -fno-rtti \
    -fPIE -pie -fno-stack-protector -fuse-ld=lld -Wl,--allow-shlib-undefined \
    "$src/read_endpoints.cpp" -Llib -ldlbdsservice -lc++ -lc -o read-endpoints
ulimit -c 0
runner=(timeout 15 chroot "$guest" /usr/bin/qemu-aarch64 -E LD_LIBRARY_PATH=/lib /linker64)
"${runner[@]}" --list /read-endpoints > "$work/loader.log"
for lib in libdlbdsservice.so libdapparamstorage.so; do
    grep -F "$lib => /lib/$lib" "$work/loader.log" | awk '{print $1, $2, $3}'
done
"${runner[@]}" /read-endpoints | tee "$work/runtime.log"
python3 -B "$src/verify.py" "$seed" "$db" "$work/runtime.log" "$guest/lib/libdlbdsservice.so"
