"""Exercise the built Android server, Android insert and OHOS worker on WSL."""
import hashlib
import json
import os
import resource
import socket
import subprocess
from pathlib import Path

guest = Path('guest')
path = '/dev/socket/sheng_histen_hp'
client = ['chroot', '--userspec=65534:65534', '--groups=65534', 'guest',
          '/usr/bin/qemu-aarch64', '-L', '/', '-E', 'LD_LIBRARY_PATH=/system/lib64',
          '/system/bin/linker64', '/insert-probe']
daemon = ['chroot', '--userspec=65534:65534', '--groups=65534', 'guest',
          '/usr/bin/qemu-aarch64', '-L', '/', '-E', 'LD_LIBRARY_PATH=/system/lib64',
          '/system/bin/linker64', '/sheng-histen-hpd']
resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 1024))
music = (Path(os.environ['DONOR_EVIDENCE']) / 'music-music-wet/input.f32').read_bytes()
reference = Path('reference/a2dp-headphones-music.f32').read_bytes()
results = {'pacing_multiplier': int(os.environ.get('HVS_TEST_PACE', '4'))}


def probe(mode, period):
    with open(f'{mode}.log', 'wb') as log:
        return subprocess.run(client + [mode, str(period)], input=music, stdout=subprocess.PIPE,
                              stderr=log, timeout=25 * int(os.environ.get("HVS_TEST_PACE", "1")), check=True).stdout


probe('absent', 240)
with socket.socket(socket.AF_UNIX) as listener, open('daemon.log', 'wb') as log:
    listener.bind(path)
    listener.listen(4)
    os.chown(path, 65534, 65534)
    os.chmod(path, 0o600)
    fd = listener.fileno()
    server = subprocess.Popen(daemon, env={**os.environ, 'ANDROID_SOCKET_sheng_histen_hp': str(fd)},
                              pass_fds=[fd], stderr=log)
    try:
        for mode, period, delay in [('headset', 240, 4), ('generic', 960, 8), ('post', 960, 8)]:
            pcm = probe(mode, period)
            assert len(pcm) == len(music)
            Path(f'{mode}.f32').write_bytes(pcm)
            size = 240 * 8
            # Compare complete nonsilent output slots to their donor wet samples,
            # allowing the startup fade and occasional scheduler misses on WSL.
            blocks = 0
            matched = 0
            for i in range(delay + 1, len(pcm) // size):
                start = (i - delay) * size
                expected = reference[start:start + size]
                actual = pcm[i * size:(i + 1) * size]
                if expected == music[start:start + size] or expected == music[i * size:(i + 1) * size]:
                    continue
                blocks += 1
                matched += actual == expected
            assert blocks > 1000 and matched > blocks * 0.95, (mode, matched, blocks)
            results[mode] = dict(period_frames=period, delay_blocks=delay, matched=matched,
                                 compared=blocks, sha256=hashlib.sha256(pcm).hexdigest(),
                                 probe=Path(f'{mode}.log').read_text().splitlines()[-1])
            assert server.poll() is None
    finally:
        server.terminate()
        server.wait(timeout=5)
assert Path('daemon.log').read_text().count('command=4 rc=0 reply=21') >= 2
Path('insert-results.json').write_text(json.dumps(results, indent=2) + '\n')
print(json.dumps(results, indent=2))
