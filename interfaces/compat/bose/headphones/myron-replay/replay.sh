#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run the original K90 program controller inside a private copy of a staged sheng userspace.
set -euo pipefail
if [[ $# != 5 ]]; then
    echo "Usage: $0 SHENG_GUEST MYRON_LIB64 MYRON_ODM_XML MYRON_VENDOR_XML NEW_OUT" >&2
    exit 2
fi
src=$(cd "$(dirname "$0")" && pwd)
android=$(git -C "$src" rev-parse --show-toplevel)/../../..
platform=$(realpath "${ANDROID_BUILD_TOP:-$android}")
compiler="$platform/prebuilts/clang/host/linux-x86/clang-r596125"
stock=$(realpath "$1"); donor=$(realpath "$2"); odm=$(realpath "$3"); vendor=$(realpath "$4")
out=$(realpath -m "$5"); mkdir -m 700 "$out"; guest="$out/guest"
check_input() { printf '%s  %s\n' "$1" "$2" | sha256sum --check --status; }
check_input 50bc867a689e651809b14672cc13c882f478a54665a61697a4f796fbe3b63cf0 "$odm"
check_input 7c1c8e15a20214761f21f6c339ab3c9990566443de3864cf341ca1ace8d9543f "$vendor"
check_input 70023004170957541a8deae8871cddf85f576f81c15abfed5d7497925408f9e5 "$donor/libdlbdsservice.so"
check_input b21f8d9435d5e7cac135a066d5f2fbd78ca78e0a52d59fc05368774309152ba9 "$donor/libdapparamstorage.so"
mkdir -p "$guest"/{donor,odm/etc/dolby,vendor/etc/dolby,data/vendor/dolby,dev,proc,tmp}
cp -a "$stock"/{lib,lib64,usr,linker64} "$guest/"
cp "$donor"/{libdlbdsservice.so,libdapparamstorage.so} "$guest/donor/"
cp "${SHENG_XLOG:?set SHENG_XLOG to the sheng vendor lib64/libxlog.so}" "$guest/donor/libxlog.so"
cp "$odm" "$guest/odm/etc/dolby/dax-default.xml"; cp "$vendor" "$guest/vendor/etc/dolby/dax-default.xml"
"$compiler/bin/clang++" --sysroot="$platform/bionic" -target aarch64-linux-android35 \
    -nostdlib -nostdinc++ -isystem "$compiler/include/c++/v1" -isystem "$platform/bionic/libc/include" \
    -isystem "$platform/bionic/libc/kernel/uapi/asm-arm64" -isystem "$platform/bionic/libc/kernel/uapi" \
    -isystem "$platform/bionic/libc/kernel/android/uapi" -std=c++17 -fno-exceptions -fno-rtti \
    -fPIE -pie -fno-stack-protector -fuse-ld=lld -Wl,--allow-shlib-undefined \
    "$src/programs.cpp" -L"$guest/donor" -L"$guest/lib" -ldlbdsservice -lc++ -lc -o "$guest/compare-programs"
ulimit -c 0
runner=(chroot "$guest" /usr/bin/qemu-aarch64 -E LD_LIBRARY_PATH=/donor:/lib /linker64)
"${runner[@]}" --list /compare-programs > "$out/loader.log"
grep -qF 'libdlbdsservice.so => /donor/libdlbdsservice.so' "$out/loader.log"
grep -qF 'libdapparamstorage.so => /donor/libdapparamstorage.so' "$out/loader.log"
timeout 15 "${runner[@]}" /compare-programs | tee "$out/programs.log"
python3 - "$guest/data/vendor/dolby/dax_sqlite3.db" <<'PY'
import sqlite3, sys
from pathlib import Path

with sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + '?mode=ro', uri=True) as db:
    for copy in ('default', 'custom'):
        rows = db.execute('''SELECT p.name, h.selected_ieq_preset_id, h.ieq_amount,
                h.dialog_enhancer_amount, h.virtual_bass_enable, h.volmax_boost
            FROM profile_endpoints AS h JOIN profiles AS p USING (profile_id, custom_name)
            WHERE h.custom_name=? AND h.endpoint='headphone' AND p.profile_id IN ('1','2')
            ORDER BY p.profile_id''', (copy,)).fetchall()
        expected = [('Bass','2','7','3','1','16'), ('Loudness','3','9','4','0','24')]
        if rows != expected:
            raise ValueError(f'{copy} headphone parameters: {rows!r}')
        print(copy, rows)
PY
