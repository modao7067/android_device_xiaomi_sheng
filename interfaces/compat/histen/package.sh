#!/bin/sh
# Package into a new directory using the verified extracted runtime and payload.
set -eu
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
stock=$(CDPATH= cd -- "${1:?stock bundle directory}" && pwd)
output=${2:?new package directory}
mkdir -- "$output"
cd -- "$output"
mkdir -p lib etc/audio/sws
while read -r hash path; do
    cp "$stock/$path" "$path"
done < "$src/stock.sha256"
sha256sum -c "$src/stock.sha256"
# The Huawei musl interpreter also supplies libc.so (the ELF SONAME).
sh "$src/build.sh" ./ld-musl-aarch64.so.1 --render-only
cp "$src/histen-pcm" .
chmod 755 histen-pcm render ld-musl-aarch64.so.1
cat "$src/stock.sha256" > SHA256SUMS
sha256sum render histen-pcm >> SHA256SUMS
