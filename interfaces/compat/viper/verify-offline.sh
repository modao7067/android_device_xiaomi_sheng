#!/bin/bash
# Re-run the archived inputs and compare each output to the measured reference.
set -euo pipefail
report=${VIPER_REPORT:-/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/viper-sheng-legacy-20261206}
ref=$report/arm64-bionic
bin=$(realpath "${1:-$ref}")
pub=$(realpath "$report/../oppo-audio-offline-20261206-101657/qemu-root")
ulimit -c 0
for name in 1920 1920x10; do
    for mode in 0 1; do
        expected=$ref/output-corr-$mode.f32
        if [[ $name = 1920x10 ]]; then
            if [[ $mode = 0 ]]; then expected=$ref/output-corr-off.f32; else expected=$ref/output-corr-on.f32; fi
        fi
        setpriv --reuid=65534 --regid=65534 --clear-groups qemu-aarch64 -L "$pub" -E LD_LIBRARY_PATH="$bin:$pub/system/lib64" "$pub/system/bin/linker64" "$bin/replay" "$bin/libv4a_re.so" "$mode" < "$ref/input-48k-stereo-f32-$name.raw" | cmp "$expected" -
    done
done
