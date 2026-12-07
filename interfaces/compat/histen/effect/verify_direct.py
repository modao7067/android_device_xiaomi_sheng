"""Replay the co-installed AELI candidate using a private /dev, with no service."""
from pathlib import Path
import csv
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys

src = Path(__file__).resolve().parent
for required in ('HISTEN_REFERENCE', 'HISTEN_ANDROID_SYSTEM', 'HISTEN_BUILD'):
    if not os.environ.get(required):
        sys.exit(f'{required} is unset; run via bash verify.sh BUILD')
out = Path.cwd()
build = Path(os.environ['HISTEN_BUILD'])
stage = build / 'soundfx'
reference = Path(os.environ['HISTEN_REFERENCE'])
system = Path(os.environ['HISTEN_ANDROID_SYSTEM'])
plugin = 'libsheng_histen_speaker_effect.so'
adapter = 'libsheng_histen_direct.so'
core = 'libhisten_z.so'
guest = Path('/dev/direct-test-client')
soundfx = guest / 'odm/lib64/soundfx'
soundfx.mkdir(parents=True)
(guest/'system').symlink_to(system)
shutil.copy2(build/'replay', guest/'replay')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

subprocess.run(['sha256sum', '-c', str(build/'STAGE_SHA256SUMS')], cwd=stage, check=True)
for name in (plugin, adapter, core):
    shutil.copy2(stage/name, soundfx/name)
    tags = subprocess.check_output(['readelf', '-dW', str(soundfx/name)], text=True)
    (out/(name+'.dynamic')).write_text(tags)
    if name != core:
        assert 'Library runpath: [$ORIGIN]' in tags
    if name == plugin:
        assert adapter not in tags and core not in tags
assert sha(build/plugin) == sha(soundfx/plugin)
assert not Path('/dev/socket/sheng_histen').exists()
cmd = ['qemu-aarch64', '-L', str(guest), '-E', 'LD_LIBRARY_PATH='+str(system/'lib64'),
       '-E', 'HISTEN_CHECK_LATE=1', str(system/'bin/linker64'), str(guest/'replay'), str(soundfx/plugin)]
summary = {}
golden_modes = ('period1920', 'period960', 'period240', 'silence', 'fixed', 'alias')
only = set(os.environ.get('HISTEN_TEST_CASES', '').split())
unknown = only.difference(golden_modes, ('missing-core', 'process-error'))
if unknown:
    sys.exit(f'Unknown HISTEN_TEST_CASES: {sorted(unknown)}')
selected = [mode for mode in golden_modes if not only or mode in only]
if selected:
    manifest = reference/'results.json'
    if not manifest.is_file():
        sys.exit(f'HISTEN_REFERENCE: missing golden manifest {manifest}')
    prior = json.loads(manifest.read_text())
    for mode in selected:
        row = prior.get(mode, {})
        if not row.get('directory') or not row.get('output_sha256'):
            sys.exit(f'HISTEN_REFERENCE: {manifest} lacks directory/output_sha256 for {mode}')
        for name in ('input.f32', 'output.f32', 'counts.csv'):
            file = reference/row['directory']/name
            if not file.is_file():
                sys.exit(f'HISTEN_REFERENCE: missing {mode} input {file}')

def counts(path):
    return [tuple(map(int, row)) for row in csv.reader(path.read_text().splitlines())]

for mode in selected:
    case = out/mode
    case.mkdir()
    os.chown(case, 65534, 65534)
    old = reference/prior[mode]['directory']
    shutil.copy2(old/'input.f32', case/'input.f32')
    with (case/'client.log').open('wb') as log:
        subprocess.run(cmd+['input.f32',mode], cwd=case, user=65534, group=65534,
                       extra_groups=[], stdout=log, stderr=log, check=True, timeout=60)
    data = (case/'output.f32').read_bytes()
    assert sha(old/'output.f32') == prior[mode]['output_sha256']
    assert data == (old/'output.f32').read_bytes(), mode
    rows = counts(case/'counts.csv')
    assert [r[:3] for r in rows] == [r[:3] for r in counts(old/'counts.csv')], mode
    # Golden output and per-callback counts above are mandatory. Raw socket
    # captures, when supplied, also permit an independent mix reconstruction.
    if any(old.glob('tx-*.pcm')) or any(old.glob('rx-*.pcm')):
        subprocess.run([sys.executable, '-B', str(src/'check_mix.py'), str(out),
                        mode, str(reference)], check=True)
    times = [r[2]/1e6 for r in counts(case/'callbacks.csv')]
    entry = dict(checked_floats=len(data)//4, output_sha256=sha(case/'output.f32'),
                 final_counter=rows[-1][2], calls=len(rows), max_callback_ms=max(times))
    if mode.startswith('period'):
        live = [r for r in rows if r[0] < (case/'input.f32').stat().st_size//8]
        assert all(r[1] == int(mode[6:]) for r in live)
        entry.update(live_calls=len(live), median_interval_ms=statistics.median(
            (b[3]-a[3])/1e6 for a,b in zip(live,live[1:])))
    summary[mode] = entry
    print(mode,entry,flush=True)
    (out/'results.json').write_text(json.dumps(summary,indent=2)+'\n')

# Same SONAME in both failure cases. The verified service harness checks each
# successful connection against a fresh stock renderer, including the tail.
public = Path('/dev/histen-test-client')
public.mkdir()
for case_name, dso, mode in [('missing-core',stage/adapter,'period960'),
                            ('process-error',build/'fault-fixture'/adapter,'fixed')]:
    if only and case_name not in only:
        continue
    case = out/case_name
    case.mkdir()
    (case/'guest').mkdir()
    for name in (plugin,'replay'):
        (case/name).symlink_to(build/name)
    shutil.copy2(dso, public/adapter)
    with (case/'verification.log').open('wb') as log:
        result = subprocess.run([sys.executable,'-B',str(src/'verify.py'),mode], cwd=case,
                       stdout=log, stderr=log, timeout=65, check=False)
    if result.returncode:
        sys.exit(f"{case_name} failed: {(case/'verification.log').read_text()[-1600:]}")
    row = json.loads((case/'results.json').read_text())[mode]
    subprocess.run([sys.executable, '-B', str(src/'check_mix.py'), str(case), mode], check=True, stdout=subprocess.PIPE, text=True)
    if case_name == 'process-error':
        msg = (case/row['directory']/'client.log').read_text()
        assert msg.count('injected direct process error') == 1 and row['readiness'][:3]==[1,0,1]
    assert row['connections'] and row['final32_exact']==32
    summary[case_name]=row
    (out/'results.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(case_name,row,flush=True)
