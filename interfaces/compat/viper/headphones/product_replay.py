"""Targeted product ABI build and unprivileged in-process replay. Run in AOSP root."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('commands', type=Path, help='validated speaker build with commands.json and platform-command.json')
parser.add_argument('runtime', type=Path, help='staged product linker64 and libraries under system/')
parser.add_argument('reference', type=Path, help='output of upstream headphones/cure/replay.sh')
a = parser.parse_args()
here = Path(__file__).resolve().parent
viper = here.parent
name = 'libsheng_viper_cure.so'
out = Path(tempfile.mkdtemp(prefix='out.', dir=here))
print(out, flush=True)
os.environ.update(TMPDIR=str(out), OUT_DIR=str(out))

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run(argv, label):
    commands.append(list(map(str,argv)))
    (out/'commands.json').write_text(json.dumps(commands,indent=2)+'\n')
    with (out/(label+'.log')).open('wb') as log:
        subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, check=True)

commands = []
base = json.loads((a.commands/'commands.json').read_text())
probe = json.loads((a.commands/'platform-command.json').read_text())
bp = (viper/'Android.bp').read_text().split('name: "libsheng_viper_cure",')[1].split('}')[0]
def strings(key):
    return re.findall(r'"(.*?)"', re.search(key+r':\s*\[(.*?)\]', bp, re.S)[1])

common = base['compile'][0]
flags = common[:common.index('-MD')]
flags = [f for f in flags if not (f.startswith(('-DVERSION_', '-Idevice/xiaomi/sheng/interfaces/compat/viper')) or
                                  f in ('-O3','-fvisibility=hidden'))]
platform_headers = [f for f in probe if f.startswith(('-Ihardware/', '-Isystem/')) and f not in flags]
flags.extend(['-I'+str(viper/path) for path in strings('local_include_dirs')]+platform_headers+strings('cflags'))
if '-D__ANDROID_VENDOR_API__=202604' not in flags or 'aarch64-linux-android37' not in flags:
    raise ValueError('unexpected sheng product ABI')
objects = []
for src in strings('srcs'):
    obj = out/(Path(src).stem+'.o')
    run([*flags,'-o',obj,viper/src], obj.stem)
    objects.append(str(obj))
link = base['link']
first = next(i for i,x in enumerate(link) if x.endswith('/sheng-speaker.o'))
last = next(i for i in range(first,len(link)) if not link[i].endswith('.o'))
link = link[:first]+objects+link[last:]
link = [s.replace('libsheng_viper_re.so',name) for s in link if not s.endswith('/liblog.so')]
link[link.index('-o')+1] = str(out/name)
link.append('-Wl,--version-script='+str(here/'exports.map'))
run(link, 'link')
probe[probe.index('-DSHENG_VIPER_READBACK')] = '-DSHENG_CURE_PRODUCT_TEST'
probe[next(i for i,s in enumerate(probe) if s.endswith('/platform-replay.cpp'))] = str(here/'cure/replay.cpp')
probe.insert(1,'-I'+str(viper/'driver/src'))
probe[probe.index('-o')+1] = str(out/'probe')
run(probe,'probe-build')
llvm = Path(flags[0]).parent
run([llvm/'llvm-readelf','-Whd',out/name], 'elf')
exports = subprocess.check_output([llvm/'llvm-nm','-D','--defined-only',out/name],text=True)
if [line.split()[-1] for line in exports.splitlines()] != ['AELI']:
    raise ValueError('unexpected public exports: '+exports)
expected = json.loads((here/'cure/verified.json').read_text())
if json.loads((a.reference/'receipt.json').read_text()) != expected:
    raise ValueError('upstream replay does not match committed receipt')
data = (a.reference/'input.f32').read_bytes()
if sha(data) != expected['input_sha256']:
    raise ValueError('unverified input')
runs = [('toggle',expected['schedule'],expected['capture_sha256']),
        ('always-off','-'*len(expected['schedule']),expected['baseline_sha256'])]
results = {}
with tempfile.TemporaryDirectory(prefix='sheng-cure-', dir='/tmp') as tmp:
    stage = Path(tmp)
    shutil.copy2(out/name,stage/name)
    stage.chmod(0o755)
    for label, schedule, digest in runs:
        cmd = ['qemu-aarch64','-L',str(a.runtime),'-E','LD_LIBRARY_PATH='+str(a.runtime/'system/lib64'),
               str(a.runtime/'system/bin/linker64'),str(out/'probe'),str(stage/name),schedule]
        with (out/(label+'.log')).open('wb') as log:
            pcm = subprocess.run(cmd,input=data,stdout=subprocess.PIPE,stderr=log,check=True).stdout
        (out/(label+'.f32')).write_bytes(pcm)
        gold = (a.reference/(label+'.f32')).read_bytes()
        if sha(gold) != digest or pcm != gold:
            raise ValueError(f'{label}: upstream={sha(gold)} product={sha(pcm)}')
        results[label]=sha(pcm)
receipt=dict(module=name,uuid='1cb8702a-68e8-4e11-9f0a-5d0c08f9a5b7',
    product='custom_sheng', abi='arm64-v8.2-a+dotprod/kryo android37 vendor 202604',
    driver_pin=expected['pin'], so_sha256=sha((out/name).read_bytes()), input_sha256=sha(data),
    frames_per_run=len(data)//8, full_driver_matches=results)
(out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt,indent=2))
