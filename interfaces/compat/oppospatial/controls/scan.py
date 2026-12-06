"""Collect addressable producer evidence from the read-only c17 partition mounts."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

EXT = 'system_ext/lib64/libaudioflingerextimpl.so'
AF = 'system/system/lib64/libaudioflinger.so'
FX = 'odm/lib64/soundfx/libOplusSpatializerAidl.so'
APK = 'my_product/app/AudioEffectCenter/AudioEffectCenter.apk'
SERVICES = 'system/system/framework/services.jar'
OPLUS = 'system/system/framework/oplus-services.jar'
PIN = {EXT: 'd8007e946b2e72a6c13818c4446dc205f280dd625c71110cdaae116fe4b9ae62',
       AF: '7047c0b614c36bca02ae74d356bd3d7aba69245508575ec6c3b1c2aa7174736f',
       FX: '4aa7cd3a7fae520a2bde18d48ab092e4d72a23eec3bb6e419e23278cf9dc0fb7',
       APK: '9bd424723576b2e0532852380ce8045f0b45966fd7a29b734e228bc714a7fae6',
       SERVICES: '016c7b843d52c69531f4713361076b40228f2fe49d0404f76e2bd4f5c7483306',
       OPLUS: '1bc70c473cd87ff2cc75562627c663d3e986742bcb5dc3df112d02dd29e13828'}
CONFIG = {'my_product/etc/permissions/oplus.product.feature_multimedia_unique.xml': 'spatializer_speaker|dualspk_support',
          'my_product/build.prop': '^ro.audio.spatializer_type=', 'odm/build.prop': '^ro.oplus.audio.support.reverse_in_hal=',
          'odm/etc/audio_effects_config.xml': 'libOplusSpatializerAidl.so|de4d6aaf'}
# ELF virtual addresses, stop exclusive. Strip objdump's nearest-symbol labels:
# BTI PLT stubs in this build must be resolved via their GOT relocation.
NATIVE = {EXT: [(0x9bda4,0x9c1a0),(0x5aff0,0x5b0b8),(0x7e5d4,0x7e650),
                (0x7829c,0x7831c),(0x78464,0x784e0),(0x78598,0x78720),(0x78818,0x78888),(0x78944,0x78a98),
                (0xd10d8,0xd10e8),(0xd1258,0xd1268),(0xcf1d0,0xcf1e0),(0xd3130,0xd3140)],
          AF: [(0xca974,0xcab08),(0xcb3d8,0xcb510),(0x12c084,0x12c0bc),(0x128e70,0x128e94)],
          FX: [(0x103b18,0x103b5c),(0x105634,0x105648),(0x106628,0x106654),(0x107280,0x107294),(0x107614,0x10763c),
               (0x10b810,0x10b8c8),(0x10ba24,0x10ba50),(0x10bb48,0x10bb64),
               (0x10bc14,0x10bcb8),(0x10bd5c,0x10bd78),(0x10bd8c,0x10bdd0),
               (0x10be08,0x10beec),(0x10c000,0x10c018),(0x10c098,0x10c0c8)]}
DEX = {APK: [(0x4cc7c,0x4cd0c),(0x4d09c,0x4d3fc),(0x4d40c,0x4d5b4),(0x4d864,0x4d988),
             (0x46f9c,0x46fe4),(0x4701c,0x47092),(0x47eb0,0x47ef0),(0x3fbdc,0x3fc80),(0x45bc8,0x45d68)],
       SERVICES: [(0x517eac,0x517eca),(0x51e98c,0x51e99e),(0x54901a,0x549026)],
       OPLUS: [(0x39edd4,0x39ee16),(0x3a39bc,0x3a3a00),(0x39d052,0x39d0e8)]}


def dex_excerpt(path, ranges, tool):
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as tmp:
        dex = Path(tmp) / 'classes.dex'
        dex.write_bytes(z.read('classes.dex'))
        lines, found = [], set()
        current = previous = None
        with subprocess.Popen([tool, '-nd', dex], stdout=subprocess.PIPE, encoding='utf-8', errors='replace') as proc:
            for line in proc.stdout:
                if '|[' in line:
                    current = line.strip()
                m = re.match(r'^([0-9a-f]+):.*\|', line)
                if not m:
                    continue
                address = int(m[1], 16)
                for start, stop in ranges:
                    if start <= address < stop:
                        found.add(start)
                        if current != previous:
                            lines.append(current)
                            previous = current
                        if line.strip() != current:
                            lines.append(line.rstrip())
                        break
        if proc.returncode or len(found) != len(ranges):
            raise RuntimeError(f'incomplete DEX disassembly of {path}')
        return lines


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mount_root', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--dexdump', required=True)
    opt = p.parse_args()
    root = opt.mount_root
    inputs = {k: hashlib.sha256((root / k).read_bytes()).hexdigest() for k in [*PIN, *CONFIG]}
    if any(inputs[k] != v for k, v in PIN.items()):
        raise ValueError('donor identity mismatch')
    out = {'sha256': inputs, 'configs': {}, 'native': {}, 'dex': {}}
    for k, pattern in CONFIG.items():
        out['configs'][k] = [f'{i}: {s.strip()}' for i,s in enumerate((root/k).read_text().splitlines(),1) if re.search(pattern,s)]
        if not out['configs'][k]:
            raise ValueError(f'missing config evidence: {k}')
    for k, ranges in NATIVE.items():
        rows = []
        for start, stop in ranges:
            text = subprocess.check_output(['aarch64-linux-gnu-objdump','-d',f'--start-address={start}',
                                            f'--stop-address={stop}',root/k], text=True)
            rows.extend(line.strip().split(' <')[0] for line in text.splitlines() if re.match(r'^\s+[0-9a-f]+:\s+[0-9a-f]{8}',line))
        out['native'][k] = rows
    for k in NATIVE:
        symbols = subprocess.check_output(['nm','-DCS',root/k],text=True)
        out.setdefault('symbols',{})[k] = [s for s in symbols.splitlines() if re.search(r'::(setChannelCount|setSpatialChannelCount|setMaxChannelCount|speakerSupported|setPortsVolume|setVolumeDbParam|setAttenuateVolumeDb|updateEffectMusicVolumeDbOnCreate|reevaluateFssForActiveTracks|handleSpatializerSpeakerStateParameter|setParamforSpeaker)\(',s)]
    for k, ranges in DEX.items():
        out['dex'][k+'!classes.dex'] = dex_excerpt(root/k, ranges, opt.dexdump)
    reloc = subprocess.check_output(['llvm-readelf','-rW',root/EXT],text=True)
    reloc = subprocess.check_output(['c++filt'],input=reloc,text=True)
    out['extension_relocations'] = [s for s in reloc.splitlines() if re.search('setChannelCount\\(|setSpatialChannelCount\\(|setMaxChannelCount\\(|setAttenuateVolumeDb\\(|setVolumeDbParam\\(|updateEffectMusicVolumeDbOnCreate\\(|log10f@',s)]
    # These read-only VAs have the same file offset in the pinned first PT_LOAD.
    fx = (root/FX).read_bytes(); ext = (root/EXT).read_bytes()
    out['constructor_words_624_through_636'] = struct.unpack_from('<4i',fx,0x87bd0)
    out['constructor_words_648_through_652'] = struct.unpack_from('<2i',fx,0x87d18)
    out['rotation_lut_0x87cc0'] = struct.unpack_from('<4I',fx,0x87cc0)
    out['db_command_header_0x2efe0'] = struct.unpack_from('<4I',ext,0x2efe0)
    if out['rotation_lut_0x87cc0'] != (1,0,1,0) or out['db_command_header_0x2efe0'] != (0,4,4,0x100100c2):
        raise ValueError('unexpected donor constants')
    opt.output.write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')

if __name__ == '__main__':
    main()
