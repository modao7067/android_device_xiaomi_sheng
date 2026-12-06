#!/bin/bash
# Recover just the fixed scalar from the unmodified original wrapper and core.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
stock="$src/stock"
out=$(realpath -m "${1:?usage: recapture.sh NEW_OUTPUT_DIRECTORY}")
mkdir "$out"
(cd "$stock" && sha256sum -c "$src/../stock.sha256") >"$out/inputs.log"
cd "$out"
export TMPDIR="$out"
aarch64-linux-gnu-gcc -O0 -g -U_FORTIFY_SOURCE -nostdlib -fno-pie -no-pie -fno-stack-protector \
    -Wl,-e,_start,--export-dynamic-symbol=GetOneCfgFile,--dynamic-linker,./ld-musl-aarch64.so.1 \
    "$src/../start.S" "$src/../histen_replay.c" "$src/../config_file_compat.c" "$stock/ld-musl-aarch64.so.1" -o probe
# The wrapper picks the profile before consuming the first block.
python3 - <<'PY'
from pathlib import Path
import struct
Path('block.f32').write_bytes(struct.pack('<ff', 0.01, -0.01) * 240)
PY
cat >capture.gdb <<'GDB'
set pagination off
break configure
continue
set $base = (unsigned long)(*effect)->process - 0x1bd48
break *($base+0x1cf64)
continue
dump binary memory scene-music.scalar $x2 ($x2+0x1ea8)
continue
GDB
# Invoke inside a private network namespace with loopback for the QEMU debugger.
python3 - <<'PY'
import fcntl, socket, struct
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
fcntl.ioctl(s, 0x8914, struct.pack('16sH14x', b'lo', 1))
PY
ulimit -c 0
(cd "$stock" && exec setpriv --reuid=65534 --regid=65534 --clear-groups qemu-aarch64 \
    -g 19421 -E LD_LIBRARY_PATH=./lib "$out/probe" --stream) <block.f32 >output.f32 2>renderer.log &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
timeout 40 gdb-multiarch -nx -nh -batch -iex 'set auto-load off' -iex 'set debuginfod enabled off' \
    -iex 'set sysroot /nonexistent' -ex 'file probe' -ex 'target remote 127.0.0.1:19421' -x capture.gdb >capture.log 2>&1
wait "$pid"
grep -q 'command=4 request=96 status=0 reply=20' renderer.log
grep -q 'exited normally' capture.log
echo '63a2cbddb3ae69154fdc23391dd12aefad9844ce0fd69b2f16cc75dd86bff983  scene-music.scalar' | sha256sum -c -
