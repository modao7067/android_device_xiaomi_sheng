#!/bin/sh
set -eu
# Run from an isolated output directory, with the stock musl link input.
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
: "${1:?pass path to extracted original system/lib64/libc.so}"
export TMPDIR="$PWD"
aarch64-linux-gnu-gcc -Wall -Wextra -Werror -O2 -U_FORTIFY_SOURCE -nostdlib -fPIE -pie -fno-stack-protector \
  -Wl,-e,_start,--export-dynamic-symbol=GetOneCfgFile,--dynamic-linker,./ld-musl-aarch64.so.1 \
  -o render "$src/start.S" "$src/histen_replay.c" "$src/config_file_compat.c" "$1"
[ "${2:-}" = --render-only ] && exit 0
aarch64-linux-gnu-gcc -O2 -static -o drop "$src/drop_privileges.c"
