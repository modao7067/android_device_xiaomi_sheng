#!/bin/bash
# Rebuild the Android adapter and drive it with the actual donor renderer in WSL.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
: "${OUT_DIR:?empty isolated WSL output directory}" "${DONOR_EVIDENCE:?donor evidence directory}" "${HISTEN_ANDROID_SYSTEM:?Bionic system containing bin/linker64 and lib64}"
mkdir -p "$OUT_DIR"
out=$(realpath "$OUT_DIR")
[[ -z $(ls -A "$out") ]] || { echo 'OUT_DIR must be empty' >&2; exit 2; }
export HISTEN_ANDROID_SYSTEM=$(realpath -e "$HISTEN_ANDROID_SYSTEM")
export DONOR_EVIDENCE=$(realpath -e "$DONOR_EVIDENCE")
OUT_DIR="$out/bundle" RESULT_DIR="$out/reference" "$src/replay.sh"
BUILD_PROBE=1 OUT_DIR="$out/android" "$src/build_android.sh"
cd "$out"
mkdir -p guest/vendor/bin guest/dev/socket
cp -a bundle guest/vendor/bin/sheng-histen
# WSL has no arm64 binfmt handler. Only the test bundle has a host launch shim.
bundle=guest/vendor/bin/sheng-histen
cp "$src/stock/bin/hvs-worker" "$bundle/hvs-worker.arm64"
cat >"$bundle/hvs-worker" <<'SH'
#!/bin/sh
exec /usr/bin/qemu-aarch64 -E LD_LIBRARY_PATH=./lib ./hvs-worker.arm64 "$@"
SH
# Route the Bionic launcher through QEMU too. It then execs the worker shim above.
cp android/sheng-histen-hp-launcher "$bundle/launcher.arm64"
cat >"$bundle/sheng-histen-hp-launcher" <<'SH'
#!/bin/sh
exec /usr/bin/qemu-aarch64 -L / -E LD_LIBRARY_PATH=/system/lib64 /system/bin/linker64 /vendor/bin/sheng-histen/launcher.arm64
SH
chmod 755 "$bundle/sheng-histen-hp-launcher" "$bundle/hvs-worker"
cp android/insert-probe android/sheng-histen-hpd guest/
cp android/libsheng_histen_headphone_effect.so guest/effect.so
# chdir and execve in qemu-user use host paths. Run the daemon inside the guest root.
mkdir -p guest/{proc,dev,system}
cp -L --parents /usr/bin/qemu-aarch64 /bin/sh guest
while read -r lib; do cp -L --parents "$lib" guest; done < <(
    ldd /usr/bin/qemu-aarch64 /bin/sh | awk '/=> \// {print $3} /^[[:space:]]*\/.* \(0x/ {print $1}' | sort -u
)
ulimit -c 0
unshare -m --propagation private bash -eu -c '
    for f in null zero random urandom; do touch "guest/dev/$f"; mount --bind "/dev/$f" "guest/dev/$f"; done
    mount --bind "$HISTEN_ANDROID_SYSTEM" guest/system
    mount -o remount,bind,ro guest/system
    mount --bind /proc guest/proc
    mount --rbind guest/dev /dev
    HVS_TEST_PACE=${HVS_TEST_PACE:-4} python3 -B "$1/bridge/test/verify.py"
' _ "$src"
