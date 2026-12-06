#!/usr/bin/env bash
# bash verify-legacy.sh INPUT NEW_OUT_DIR
set -eu -o pipefail
src=$(cd "$(dirname "$0")" && pwd)
input=$(realpath "${1:?input report required}")
mkdir "${2:?fresh build directory required}"
cd "$2"
exec > >(tee build.log) 2>&1
set -x
ulimit -c 0
# Builds and checks the directly linked reference before testing the shared plugin.
bash "$src/verify-oreality.sh" "$input" direct
mkdir tmp
export TMPDIR="$PWD/tmp"
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
tools="$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin"
crt=${SHENG_CRT:-$top/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o}
system="$input/qemu-root/system"
libc="$top/bionic/libc"
flags=(--target=aarch64-linux-android35 -nostdlibinc -std=gnu11 -O2 -Wall -Wextra -Werror -fPIC
       -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64" -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi"
       -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include")
link=(-nostdlib -fuse-ld=lld -L"$system/lib64" -Wl,-z,defs)
plugin=libsheng_oreality_effect.so
"$tools/clang" "${flags[@]}" -fvisibility=hidden -DSHENG_AUDIOX_DLOPEN -shared -Wl,-soname,"$plugin" "${link[@]}" "$src/legacy_effect.c" "$src/oreality.c" -lc -ldl -o "$plugin"
"$tools/llvm-nm" -D --defined-only "$plugin"
"$tools/clang" "${flags[@]}" -pie "${link[@]}" "$crt" "$src/legacy-test.c" -ldl -lc -o harness
# Give QEMU a private /odm with the production filenames.
mkdir -p guest/odm/etc/{audio/audiox_param,spatializer}
ln -s "$system" guest/system
ln -s "$PWD/direct/assets/stereo/HP_MUSIC.bin" guest/odm/etc/audio/audiox_param/
ln -s "$PWD/direct/assets/data/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin" guest/odm/etc/spatializer/
run=(qemu-aarch64 -L "$PWD/guest" -E "LD_LIBRARY_PATH=$PWD/direct/assets/libs/odm:$system/lib64" "$system/bin/linker64")
# End during active music to expose wrong padding or dropped final samples.
head -c $((11011*8)) direct/music-mix-input.pcm > short.pcm
cp short.pcm padded.pcm
truncate -s $((23*480*8)) padded.pcm
"${run[@]}" "$PWD/direct/replay" direct/assets/stereo/HP_MUSIC.bin direct/assets/data/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin padded.pcm padded-wet.pcm
"${run[@]}" "$PWD/harness" "$PWD/$plugin"
mkdir empty-root
ln -s "$system" empty-root/system
qemu-aarch64 -L "$PWD/empty-root" -E "LD_LIBRARY_PATH=$system/lib64" "$system/bin/linker64" "$PWD/harness" "$PWD/$plugin" no-data
qemu-aarch64 -L "$PWD/guest" -E "LD_LIBRARY_PATH=$system/lib64" "$system/bin/linker64" "$PWD/harness" "$PWD/$plugin" no-core
python3 -B - <<'PY'
import struct,random
from pathlib import Path
rng=random.Random(423)
x=[rng.randrange(-32768,32768) for _ in range(11011*2)]
x[:4]=[-32768,32767,0,-1]
Path('s16-input.pcm').write_bytes(struct.pack(f'<{len(x)}h',*x))
x += [0]*(23*960-len(x))
Path('s16-expanded.pcm').write_bytes(struct.pack(f'<{len(x)}i',*(a*65536 for a in x)))
PY
"${run[@]}" "$PWD/direct/replay" direct/assets/stereo/HP_MUSIC.bin direct/assets/data/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin s16-expanded.pcm s16-wet.pcm
# Factory registration exists only in the isolated QEMU filesystem fixture.
r2=${SHENG_FACTORY_LIBDIR:-$top/out-sheng-pixel-final-20261205-r2/target/product/sheng/vendor/lib64}
mkdir -p guest/odm/lib64/soundfx
ln -s "$PWD/$plugin" "guest/odm/lib64/soundfx/$plugin"
cat > guest/odm/etc/audio_effects.xml <<'XML'
<audio_effects_conf version="2.0" xmlns="http://schemas.android.com/audio/audio_effects_conf/v2_0">
  <libraries><library name="sheng" path="libsheng_oreality_effect.so"/></libraries>
  <effects><effect name="sheng_oreality" library="sheng" uuid="fa3eb8d7-a19d-49d5-9ad4-b41d34e06072"/></effects>
</audio_effects_conf>
XML
# QEMU 6 user-mode prefix does not redirect every faccessat call. Run the
# factory with an actual private /odm in a chroot; mounts die with the shell.
mkdir -p jail/{system,vendor/lib64,odm,ref,direct,work,usr,bin,lib,lib64,dev,proc}
unshare -m --propagation private bash -eu -c '
    bind_ro() { mount --bind "$1" "$2"; mount -o remount,bind,ro "$2"; }
    for d in usr bin lib lib64 dev proc; do bind_ro "/$d" "jail/$d"; done
    bind_ro "$1" jail/system
    bind_ro "$2" jail/vendor/lib64
    bind_ro "$2/../../system/lib64" jail/ref
    cp -rL guest/odm/. jail/odm/
    cp direct/assets/libs/odm/*.so jail/odm/lib64/
    cp direct/music-mix-input.pcm jail/direct/
    cp harness s16-input.pcm jail/
    chroot jail /usr/bin/qemu-aarch64 -E LD_LIBRARY_PATH=/odm/lib64:/system/lib64:/vendor/lib64:/ref:/ref/bootstrap /system/bin/linker64 /harness /vendor/lib64/libeffects.so factory
' _ "$system" "$r2"
cmp jail/factory.pcm fixed.pcm
python3 -B - <<'PY'
import hashlib, json
from pathlib import Path
rows = {}
for name in ('fixed', 'ragged', 'partial'):
    ref = Path('padded-wet.pcm' if name == 'partial' else 'direct/music-mix-output.pcm').read_bytes()
    expected = bytes(480*8) + ref[:11011*8 if name == 'partial' else len(ref)]
    actual = Path(name + '.pcm').read_bytes()
    if actual != expected:
        raise SystemExit(f'{name}: differs, lengths {len(actual)} / {len(expected)}')
    rows[name] = dict(frames=len(actual)//8, sha256=hashlib.sha256(actual).hexdigest(), unequal_samples=0)
import struct
wet=[0]*960+[v[0]//65536 for v in struct.iter_unpack('<i',Path('s16-wet.pcm').read_bytes())][:2*11011]
wet += [713,-712]*521
dry=[v[0] for v in struct.iter_unpack('<h',Path('s16-input.pcm').read_bytes())]+[713,-712]*1001
for mode in ('fixed','write','add','alias-add'):
    bias = [0]*len(wet) if mode in ('fixed','write') else dry if mode=='alias-add' else [32767,-32768]*(len(wet)//2)
    raw=[a+b for a,b in zip(wet,bias)]
    hi=sum(v>32767 for v in raw); lo=sum(v<-32768 for v in raw)
    if mode in ('add','alias-add') and not (hi and lo): raise SystemExit('both saturation directions required')
    expected=struct.pack(f'<{len(raw)}h',*(min(32767,max(-32768,v)) for v in raw))
    actual=Path(f'jail/s16-{mode}.pcm').read_bytes()
    if actual!=expected: raise SystemExit(f'S16 {mode}: PCM mismatch')
    rows['s16-'+mode]=dict(frames=len(actual)//4,unequal_samples=0,positive_clips=hi,negative_clips=lo,sha256=hashlib.sha256(actual).hexdigest())
Path('comparison.json').write_text(json.dumps(rows, indent=2)+'\n')
print(rows)
PY
