#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
: "${OUT_DIR:?set an empty isolated output directory}"
mkdir -p "$OUT_DIR"
out=$(realpath "$OUT_DIR")
[[ -z $(ls -A "$out") ]] || { echo 'OUT_DIR must be empty' >&2; exit 1; }
cd "$out"
export TMPDIR="$out"
while read -r digest dest origin image_path; do
    case "$origin" in
        local) base="$src/stock" ;;
        shared) base="$src/../service/runtime" ;;
        *) exit 1 ;;
    esac
    mkdir -p "$(dirname "$dest")"
    cp "$base/$dest" "$dest"
    printf '%s  %s\n' "$digest" "$dest" | sha256sum -c -
done < "$src/inputs.tsv"
chmod 755 ld-musl-aarch64.so.1
aarch64-linux-gnu-gcc -std=c11 -O2 -Wall -Wextra -Werror -U_FORTIFY_SOURCE \
    -nostdlib -fPIE -pie -fno-stack-protector -Wl,-e,_start,-z,relro,-z,now,-z,noexecstack \
    -Wl,--dynamic-linker,./ld-musl-aarch64.so.1 "$src/../start.S" "$src/worker.c" "$src/assets.c" \
    -Wl,--export-dynamic-symbol=fopen,--export-dynamic-symbol=xmlReadFile ./ld-musl-aarch64.so.1 -o hvs-worker

if [[ ${INSTALL_PREBUILT:-0} == 1 ]]; then
    /usr/bin/install -D -m 0755 hvs-worker "$src/stock/bin/hvs-worker"
fi
