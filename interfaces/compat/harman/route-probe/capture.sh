#!/usr/bin/env bash
# Run only during the owner's reserved sheng window, with the standalone APK installed.
set -euo pipefail
serial=${1:?ADB serial}; route=${2:?speaker, wired, usb or a2dp}; out=${3:?new evidence directory}
case "$route" in speaker|wired|usb|a2dp) ;; *) exit 2;; esac
adb=("${ADB:-adb}" -s "$serial"); pkg=org.lineageos.sheng.harmanprobe
shell() { "${adb[@]}" shell "$@"; }
[[ $(shell getprop ro.product.device | tr -d '\r') == sheng ]]
mkdir "$out"; cd "$out"
shell getprop ro.build.fingerprint > fingerprint.txt
shell cmd audio get-max-volume 3 > max.txt
shell cmd audio get-stream-volume 3 > initial.txt
max=$(sed -nE 's/^AudioManager\.getStreamMaxVolume\(3\) -> ([0-9]+)\r?$/\1/p' max.txt)
initial=$(sed -nE 's/^AudioManager\.getStreamVolume\(3\) -> ([0-9]+)\r?$/\1/p' initial.txt)
if [[ $max != 25 || $initial != 1 ]]; then
    echo "Set the selected endpoint to media volume 1/25 with cmd audio set-volume 3 1 before starting." >&2
    exit 1
fi
shell dumpsys audio > audio-before.txt
# Brief log window; preserve history and capture connection as well as teardown.
since=$(shell date +%s.%N | tr -d '\r')
[[ $since =~ ^[0-9]+\.[0-9]+$ ]]
"${adb[@]}" logcat -b all -v threadtime -T "$since" > window.log 2>logcat.err & logger=$!
started=0
cleanup() {
    if (( started )); then shell am force-stop "$pkg" > cleanup.txt 2>&1 || true; fi
    kill "$logger" 2>/dev/null || true; wait "$logger" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
started=1
shell am start -W -n "$pkg/.RouteProbe" --es route "$route" > launch.txt
for ((i=0; i<30; i++)); do
    if grep -q 'ShengHarmanRoute: route=' window.log; then break; fi
    if grep -q 'ShengHarmanRoute: ABORT' window.log; then tail -8 window.log; exit 1; fi
    sleep .2
done
grep -q "ShengHarmanRoute: route=$route " window.log
shell dumpsys media.audio_flinger > flinger-1.txt
shell dumpsys media.audio_policy > policy.txt
shell dumpsys audio > audio-during.txt
sleep 1
shell dumpsys media.audio_flinger > flinger-2.txt
for ((i=0; i<65; i++)); do
    if grep -Eq 'ShengHarmanRoute: (DONE|ABORT)' window.log; then break; fi
    sleep .2
done
shell cmd audio get-stream-volume 3 > final.txt
shell dumpsys media.audio_flinger > flinger-after.txt
grep 'ShengHarmanRoute:' window.log > probe.log
grep -q 'ShengHarmanRoute: DONE stable route and advancing PCM' probe.log && ! grep -q 'ShengHarmanRoute: ABORT' probe.log || exit 1
cmp initial.txt final.txt
printf 'Route window saved in %s. Check AF/policy and DSP independently.\n' "$PWD"
