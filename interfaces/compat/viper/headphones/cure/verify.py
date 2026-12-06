"""Check the upstream public ABI against an independent sub-threshold PCM model."""
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys

ref, pub, out = map(Path, sys.argv[1:])
FRAMES = 1920
RATE = 48000
DELAY = 255
PIN = 'eb65772bb01ef9040f8be034bd9315460f31394c'
PRESETS = [(650, 95), (700, 60), (700, 45)]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(name, expected):
    data = (ref / name).read_bytes()
    if digest(data) != expected:
        raise ValueError(name + ' SHA256 mismatch')
    return data


def require(ok, message):
    if not ok:
        raise ValueError(message)


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def filter1(b0, b1, a1):
    state = 0.

    def process(x):
        nonlocal state
        y = state + b0*x
        state = b1*x + a1*y
        return y
    return process


def cure(preset):
    # Crossfeed::Reset stores feedback in uint16_t and divides by ten in place.
    cutoff, feedback = PRESETS[preset]
    level = feedback // 10
    lo_db, hi_db = -5*level/6 - 3, level/6 - 3
    lo, hi = 10**(lo_db/20), 1 - 10**(hi_db/20)
    hi_cutoff = cutoff * 2**((lo_db - 20*math.log10(hi))/12)
    x, y = [math.exp(-2*math.pi*hz/RATE) for hz in (cutoff, hi_cutoff)]
    low = [filter1(lo*(1-x), 0, x) for _ in range(2)]
    high = [filter1(1-hi*(1-y), -y, y) for _ in range(2)]
    post = []
    for _ in range(2):
        filters = []
        for hz in (10, 18000, 18000, 18000):
            t = math.tan(math.pi*hz/RATE)
            b0 = (1 if hz == 10 else t)/(1+t)
            filters.append(filter1(b0, -b0 if hz == 10 else b0, (1-t)/(1+t)))
        post.append(filters)

    def process(left, right):
        mixed = [high[0](left) + low[1](right), high[1](right) + low[0](left)]
        for ch in (0, 1):
            mixed[ch] /= 1-hi+lo
            for stage in post[ch]:
                mixed[ch] = stage(mixed[ch])
        return mixed
    return process


def reference(data, schedule):
    # Shared stereo limiter operates below its gate throughout this fixture.
    # Retain the delayed frames and envelope across module toggles.
    ring = [(0., 0.)] * 256
    cursor = 0
    gain = smooth = 1.
    last = None
    result = bytearray()
    inputs = struct.iter_unpack('<ff', data)
    for mode in schedule:
        if mode != last:
            stage = None if mode == '-' else cure(int(mode))
            last = mode
        for _ in range(FRAMES):
            frame = next(inputs)
            processed = stage(*frame) if stage else frame
            require(max(map(abs, processed)) < 0.99, 'stimulus hit limiter')
            ring[cursor] = processed
            cursor = (cursor+1) % 256
            smooth = f32(.0999 + smooth*.8999)
            gain = min(smooth, f32(gain*.9999 + .0001))
            result.extend(struct.pack('<ff', *(v*gain for v in ring[cursor])))
    return bytes(result)


def run(name, data, schedule):
    cmd = ['qemu-aarch64', '-L', str(pub), '-E', 'LD_LIBRARY_PATH='+str(pub/'system/lib64'),
           str(pub/'system/bin/linker64'), str(out/'replay'), str(ref/'libv4a_re.so'), schedule]
    with (out/(name+'.log')).open('xb') as log:
        pcm = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=log, check=True).stdout
    require(len(pcm) == len(data), 'capture length')
    (out/(name+'.f32')).write_bytes(pcm)
    return pcm


lib_hash = '4cdb31b4fb2b603e7110b6db383fc0e6a160cf5046e46dd07c0989e076954992'
pinned('libv4a_re.so', lib_hash)
archive = pinned('input-48k-stereo-f32-1920x10.raw', '8ee76dc803e0d0b8afbe414a28986c25d565b94f0390db5aad56a94d94a71cd6')
archive_off = pinned('output-corr-off.f32', '718fae60c5a6dcd6f823a9abc7789fc7f366b7761f0b90e25569ef4989b13cea')
stim = bytearray()
for n in range(4*FRAMES):
    left = right = 0.
    if n == 0:
        left = .125
    if n == FRAMES:
        right = -.125
    if 2*FRAMES <= n < 3*FRAMES:
        left = .09*math.sin(2*math.pi*300*n/RATE)
        right = .07*math.sin(2*math.pi*4500*n/RATE)
    if n == 4*FRAMES-1:
        left = -.125  # Leave a nonzero frame in the limiter at each switch.
    stim.extend(struct.pack('<ff', left, right))
schedule = '-'*10 + ''.join((str(p)*4 + '-'*4)*2 for p in range(3))
data = archive + stim*12
(out/'input.f32').write_bytes(data)
base = run('always-off', data, '-'*len(schedule))
require(base[:len(archive)] == archive_off, 'archived full-driver baseline')
actual = run('toggle', data, schedule)
require(run('repeat', data, schedule) == actual, 'cold reproducibility')
expected = reference(data, schedule)
(out/'reference.f32').write_bytes(expected)
floats = lambda b: [x[0] for x in struct.iter_unpack('<f', b)]
a, e = floats(actual), floats(expected)
require(all(map(math.isfinite, a)), 'nonfinite output')
max_error = max(abs(x-y) for x,y in zip(a,e))
require(max_error < 2e-6, f'full-output reference max error {max_error}')
phase_bytes = len(stim)
phases = []
for i in range(12):
    start = len(archive) + i*phase_bytes
    pcm = actual[start:start+phase_bytes]
    off = base[start:start+phase_bytes]
    phase = dict(mode=schedule[start//(8*FRAMES)], sha256=digest(pcm))
    if phase['mode'] == '-':
        require(pcm[:8*DELAY] != off[:8*DELAY], 'missing in-flight effect tail')
        require(pcm[8*DELAY:] == off[8*DELAY:], 'off did not restore baseline')
    else:
        # The opposite-channel response of the isolated left and right impulses.
        samples = floats(pcm)
        peaks = [max(map(abs, samples[2*frame+ch:2*(frame+128):2]))
                 for frame,ch in ((DELAY,1), (FRAMES+DELAY,0))]
        require(min(peaks) > .001, 'absent crossfeed')
        phase['opposite_peaks_L_to_R_R_to_L'] = peaks
    phases.append(phase)
# Compare like-for-like after identical input history and a fresh driver per preset.
preset_sha = []
for p in range(3):
    cold = run(f'isolated-{p}', archive + stim, '-'*10 + str(p)*4)[len(archive):]
    start = len(archive) + 4*p*phase_bytes
    # The first 255 frames can carry different material from the preceding phase.
    for pos in (start, start + 2*phase_bytes):
        require(cold[8*DELAY:] == actual[pos+8*DELAY:pos+phase_bytes],
                f'preset {p} did not recover its fresh-session response')
    preset_sha.append(digest(cold))
require(len(set(preset_sha)) == 3, 'indistinct presets after identical history')
receipt = dict(pin=PIN, driver_sha256=lib_hash, format='stereo LE float32', rate=RATE,
    block_frames=FRAMES, schedule=schedule, frames_per_run=len(data)//8,
    capture_sha256=digest(actual), input_sha256=digest(data), baseline_sha256=digest(base),
    reference_sha256=digest(expected), reference_peak_abs_error=max_error,
    restored_after_frames=DELAY, fresh_preset_sha256=preset_sha, phases=phases)
(out/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
print('PASS', len(a), 'float samples, peak reference error', max_error)
