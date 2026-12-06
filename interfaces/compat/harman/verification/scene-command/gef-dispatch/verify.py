#!/usr/bin/env python3
"""Exercise sheng GEF after route lookup, stopping at both PAL imports."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
GEF = 'd416184452759a68a9f6348d1dd3630601d01ac5372061ff1e8cd473bf39b72d'
TRACE = '82f68f46e46fc09936f644034958c4474785f21a673638e37d811677f549d2d5'


def pinned(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'unexpected input {path}')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene_result', type=Path)
    source = parser.parse_args().scene_result.resolve()
    trace = json.loads(pinned(source, TRACE))
    work = Path(tempfile.mkdtemp(prefix='gef-dispatch.', dir=source.parent.parent))
    android = next(p for p in HERE.parents if (p/'device/xiaomi/sheng').is_dir())
    lib = android/'vendor/xiaomi/sheng/proprietary/vendor/lib64/libqtigefar.so'
    (work/'gef.elf').write_bytes(pinned(lib, GEF))
    subprocess.run(['aarch64-linux-gnu-gcc','-Wall','-Wextra','-Werror','-O2','-static',
                    HERE/'record.c', HERE/'dispatch.S','-o','probe'], cwd=work, check=True)
    cases = []
    for route, pal_device in [('SPEAKER', 3), ('BLUETOOTH_A2DP', 8)]:
        stages = trace['routes'][route]['commands']['auto2_live0_cache0']
        for stage in (stages[0], stages[2]):
            types = dict(stage['streams'])
            for operation in ('live', 'store'):
                cache = operation == 'store'
                for row in stage[operation]:
                    flags = row['flags']
                    config = [flags,row['device'],row['rate'],1]
                    stream = types[flags]
                    words = row['words']
                    packet = struct.pack(f'<{len(words)+4}I', *config, *words)
                    for count, injected in ((1,0), (1,-5), (0,0), (-22,0)):
                        args = (int(cache), pal_device, stream, count, injected)
                        raw = subprocess.check_output(['qemu-aarch64','./probe',*map(str,args)],
                                                      cwd=work, input=packet).decode().splitlines()
                        *calls, status = raw
                        expected = [4,pal_device,stream,4*len(words),*words]
                        expected += [row['rate'],1,1,1] if cache else [1]
                        assert calls == ([' '.join(map(str,expected))] if count == 1 else [])
                        assert status == f'rc {injected if count == 1 else -38}'
                        cases.append(dict(route=route, request=stage['request'], flags=flags,
                                          operation=operation, lookup_count=count, injected=injected,
                                          pal_args=[list(map(int,c.split())) for c in calls],
                                          gef_status=int(status.split()[1])))
    result = dict(gef_sha256=GEF, input_trace_sha256=TRACE, scope='after HAL route lookup, before PAL execution', cases=cases)
    (work/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(work)


if __name__ == '__main__':
    main()
