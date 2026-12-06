#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
: "${DONOR_EVIDENCE:?point to the read-only E report evidence directory}"
: "${OUT_DIR:?point to a new empty OUT_DIR}"
: "${RESULT_DIR:?point to a new empty result directory}"
command -v qemu-aarch64 >/dev/null
mkdir -p "$RESULT_DIR"
result=$(realpath "$RESULT_DIR")
[[ -z $(ls -A "$result") ]] || { echo 'RESULT_DIR must be empty' >&2; exit 1; }
DONOR_EVIDENCE=$(realpath "$DONOR_EVIDENCE")
"$src/build.sh"
cd "$OUT_DIR"
for mode in a2dp-headphones-music stock-off; do
    qemu-aarch64 -E LD_LIBRARY_PATH=./lib ./hvs-worker "$mode" \
        <"$DONOR_EVIDENCE/music-music-wet/input.f32" \
        >"$result/$mode.f32" 2>"$result/$mode.log"
done
cmp "$result/a2dp-headphones-music.f32" "$DONOR_EVIDENCE/music-music-wet/output.f32"
cmp "$result/stock-off.f32" "$DONOR_EVIDENCE/music-music-off/output.f32"
printf 'wet '; sha256sum "$result/a2dp-headphones-music.f32"
printf 'off '; sha256sum "$result/stock-off.f32"
(cd "$result" && sha256sum -c <<'SUMS'
adec2bcf1f3a6075f5c626816a44db4a2b5c0f9d4e9ad25bf0a9c7ea3d377db9  a2dp-headphones-music.f32
bbd4a4ba9139411420b7d78096f66217ff5fd4df8db5bc2f1468dc72ccba04cc  stock-off.f32
SUMS
)
