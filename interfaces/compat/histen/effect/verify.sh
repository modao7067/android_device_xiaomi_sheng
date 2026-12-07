#!/usr/bin/env bash
# Run with bash verify.sh <isolated build directory> [service|direct].
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
build=$(realpath -e "${1:?usage: verify.sh BUILD [service|direct] [CASE ...]}")
mode=${2:-service}
case $mode in service|direct) ;; *) echo "unknown replay mode: $mode" >&2; exit 2;; esac
# Resolve caller-relative overrides before changing directory or mounting /dev.
export HISTEN_REFERENCE=$(realpath -m "${HISTEN_REFERENCE:-$build/inputs/reference}")
export HISTEN_ANDROID_SYSTEM=$(realpath -m "${HISTEN_ANDROID_SYSTEM:-$build/inputs/android-system}")
for file in bin/linker64 lib64/libc.so lib64/libdl.so lib64/libm.so; do
    if [[ ! -f $HISTEN_ANDROID_SYSTEM/$file ]]; then
        echo "HISTEN_ANDROID_SYSTEM: missing $HISTEN_ANDROID_SYSTEM/$file" >&2; exit 2
    fi
done
if [[ ! -d $HISTEN_REFERENCE ]]; then
    echo "HISTEN_REFERENCE: missing reference directory $HISTEN_REFERENCE" >&2; exit 2
fi
for name in replay libsheng_histen_speaker_effect.so; do
    [[ -f $build/$name ]] || { echo "replay build: missing $build/$name" >&2; exit 2; }
done
export HISTEN_BUILD=$build
cd "$(mktemp -d "$build/$mode.XXXXXX")"
if [[ $mode == service ]]; then
    ln -s "$build/replay" "$build/libsheng_histen_speaker_effect.so" .
fi
printf 'Replay output: %s\n' "$PWD"
export TMPDIR=$PWD
ulimit -c 0
unshare -m --propagation private bash -eu -c '
    mkdir -p dev/socket guest
    for f in null zero random urandom; do touch "dev/$f"; mount --bind "/dev/$f" "dev/$f"; done
    [[ -L dev/fd ]] || ln -s /proc/self/fd dev/fd
    mkdir -p dev/histen-system
    mount --bind "$HISTEN_ANDROID_SYSTEM" dev/histen-system
    mount -o remount,bind,ro dev/histen-system
    mount --rbind dev /dev
    export HISTEN_ANDROID_SYSTEM=/dev/histen-system
    if [[ $2 == direct ]]; then
        if (( $# > 2 )); then echo "direct: select cases via HISTEN_TEST_CASES" >&2; exit 2; fi
        exec python3 -B "$1/verify_direct.py"
    fi
    src=$1
    shift 2
    python3 -B "$src/verify.py" "$@"
    if (($#)); then
        for mode in "$@"; do
            case $mode in absent|idle-close|headphones) continue;; esac
            python3 -B "$src/check_mix.py" "$PWD" "$mode"
        done
    else
        python3 -B "$src/check_mix.py" "$PWD"
    fi
' _ "$src" "${2:-service}" "${@:3}"
