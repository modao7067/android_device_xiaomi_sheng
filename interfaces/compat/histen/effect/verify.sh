#!/usr/bin/env bash
# Run with bash verify.sh <isolated build directory>.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cd "${1:?build directory}"
export TMPDIR=$PWD
ulimit -c 0
unshare -m --propagation private bash -eu -c '
    mkdir -p dev/socket guest
    for f in null zero random urandom; do touch "dev/$f"; mount --bind "/dev/$f" "dev/$f"; done
    [[ -L dev/fd ]] || ln -s /proc/self/fd dev/fd
    mount --rbind dev /dev
    python3 -B "$1/verify.py"
    python3 -B "$1/check_mix.py" "$PWD"
' _ "$src"