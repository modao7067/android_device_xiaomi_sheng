#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu
bspatch=$1 base=$2 patch=$3 out=$4 base_sha=$5 output_sha=$6
printf '%s  %s\n' "$base_sha" "$base" | sha256sum -c -
# Android bspatch can leave a stale tail in an existing output. Publish only
# a complete, verified patch result from a fresh file on the same filesystem.
tmp=$(mktemp "${out}.XXXXXX")
trap 'rm -f "$tmp"' EXIT
"$bspatch" "$base" "$tmp" "$patch"
printf '%s  %s\n' "$output_sha" "$tmp" | sha256sum -c -
chmod 0644 "$tmp"
mv -f "$tmp" "$out"
