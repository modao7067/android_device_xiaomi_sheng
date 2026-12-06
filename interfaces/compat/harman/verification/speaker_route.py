"""Offline replay on the pinned sheng stock files and saved Pixel playback captures."""
import hashlib
import json
import re
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

A = Path('/root/sheng-pixelos/android')
R = Path('/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports')
ODM = A / 'vendor/xiaomi/sheng/proprietary/odm/etc'
SKU = ODM / 'audio/sku_kalama'
LIVE = R / 'sheng-six-speaker-20261206-1424'
UNITS = {'TRL', 'BRL', 'TLH', 'TLL', 'BLH', 'BLL'}


def one(items):
    value, = items
    return value


def amps(text):
    result = {}
    for line in text.splitlines():
        unit, enabled, source, rx1, rx2 = line.split()
        if unit in result or (enabled, source) != ('On', 'DSP'):
            raise ValueError(line)
        result[unit] = [int(rx1), int(rx2)]
    if result.keys() != UNITS:
        raise ValueError('incomplete amp set')
    return result


def playback(flinger, policy):
    # Only current output threads. Stop before historical (-) threads or inputs.
    active = []
    for block in re.findall(r'^Output thread .*?(?=^(?:- |Output thread |Input thread )|\Z)',
                            flinger, re.M | re.S):
        if ('Standby: no' not in block or 'Output devices: 0x2 (AUDIO_DEVICE_OUT_SPEAKER)' not in block
                or not re.search(r'Tracks of which [1-9]\d* (?:are|is) active', block)):
            continue
        for uid, session, port, mask, rate in re.findall(
                r'^ +S +\d+ +yes +\d+/ *(\d+) +(\d+) +(\d+) A +\S+ +\S+ +(\w+) +(\d+)', block, re.M):
            if f'Port ID: {port}; Session ID: {session}; uid {uid}; State: Active' in policy:
                active.append(dict(io=int(one(re.findall(r'I/O handle: (\d+)', block))),
                                   session=int(session), port=int(port), uid=int(uid),
                                   track_mask=hex(int(mask, 16)), rate=int(rate)))
    return one(active)


def board(image):
    magic, _, _, stride, count, start, _, version = struct.unpack_from('>8I', image)
    assert (magic, version) == (0xd7b7ab1e, 0)
    overlays = {}
    for index in range(count):
        size, offset = struct.unpack_from('>2I', image, start + index * stride)
        blob = image[offset:offset + size]
        if b'Qualcomm Technologies, Inc. 8550 sheng\0' not in blob:
            continue
        dts = subprocess.run(['dtc', '-qqq', '-I', 'dtb', '-O', 'dts', '-'], input=blob,
                             stdout=subprocess.PIPE, check=True).stdout.decode()
        nodes = {}
        for bus, fragment in re.findall(r'(qupv3_se\d+_i2c) = "/fragment@(\d+):target:0"', dts):
            overlay = one(re.findall(rf'^\tfragment@{fragment} \{{(.*?)^\t\}};', dts, re.M | re.S))
            for addr, body in re.findall(r'cs35l43@([\da-f]+) \{([^{}]+)\};', overlay):
                assert 'compatible = "cirrus,cs35l43"' in body and 'status = "ok"' in body
                assert int(one(re.findall(r'reg = <(0x\w+)>;', body)), 16) == int(addr, 16)
                prefix = one(re.findall(r'sound-name-prefix = "(\w+)";', body))
                assert prefix not in nodes
                nodes[prefix] = [bus, '0x' + addr]
        if index == 49:
            assert not nodes and b"TLH\0" not in blob
            continue
        assert nodes.keys() == UNITS
        overlays[index] = nodes
    assert overlays[47] == overlays[48] and len(overlays) == 2
    return overlays


def forte(data):
    # Fixed offsets below are chunk-relative witnesses in this exact factory binary.
    assert hashlib.sha256(data).hexdigest() == 'd9c2b9bf1281337bebfcaf498b2a9d12bd583f548a86bdf006cf5f8683bde6e4'
    chunks = {}
    pos = 12
    while pos < len(data):
        name, size = struct.unpack_from('<4sI', data, pos)
        chunks[name.decode()] = data[pos+8:pos+8+size]
        pos += size + 8
    def words(chunk, offset, count):
        return struct.unpack_from(f'<{count}I', chunks[chunk], offset)
    def payload(offset):
        size, = words('POOL', offset, 1)
        return chunks['POOL'][offset+4:offset+4+size]
    def lookup(name, group, key):
        return one(o for g, k, o in struct.iter_unpack('<3I', chunks[name][4:]) if (g, k) == (group, key))
    group = 0xb0000002
    key_off = one(o for t, o in struct.iter_unpack('<II', chunks['MTKL'][4:]) if t == 0xc0000004)
    assert words('POOL', key_off, 3) == (8, 1, 0xa9000000)
    table = lookup('MTKT', group, 0xc0000004)
    assert words('MTLU', table, 2) == (1, 4)
    masks = {}
    for row in range(4):
        selector, de, do = words('MTLU', table + 8 + row*12, 3)
        assert words('MTDE', de, 3) == (1, 0x4433, 0x0800101b)
        count, offset = words('MTDO', do, 2)
        assert count == 1
        cfg = struct.unpack('<IIHHI6H', payload(offset))
        masks[selector] = dict(mask=hex(cfg[4]), slots=cfg[5], width=cfg[6])
    # Keyless calibration row for the sink subgraph, via CSLU/CDLU/CDDE/CDDO.
    pos = 4
    while words('CSLU', pos, 1)[0] != group:
        pos += 8 + 8 * words('CSLU', pos+4, 1)[0]
    _, rows, _, off = words('CSLU', pos, 4)
    keys, ncal, de, do, _ = words('CDLU', off, 5)
    assert (rows, keys, ncal) == (1, 0, 1)
    count, = words('CDDE', de, 1)
    assert words('CDDO', do, 1) == (count,)
    cal = {words('CDDE', de+4+i*8, 2): payload(words('CDDO', do+4+i*4, 1)[0]) for i in range(count)}
    fmt = struct.unpack('<I6H', cal[0x4474, 0x08001024])
    assert fmt == (48000, 24, 4, 1, 2, 4, 5)
    assert masks[4] == dict(mask='0xf', slots=4, width=32)
    # Module-port edges only, across two intra-subgraph blocks and their cross-link.
    edges = set()
    for offset in (0x1c2838, 0x1bc198):
        count, pid, size, n = words('POOL', offset, 4)
        assert (count, pid, size) == (1, 0x08001004, 4 + 16*n)
        edges.update(words('POOL', offset+16+i*16, 4) for i in range(n))
    de, do = one((d, o) for s, t, d, o in struct.iter_unpack('<4I', chunks['SCLU'][4:])
                 if (s, t) == (0xb0000008, group))
    assert words('SCDE', de, 3) == (1, 1, 0x08001004)
    count, pool = words('SCDO', do, 2)
    n, *cross = struct.unpack('<5I', payload(pool))
    assert count == n == 1
    edges.add(tuple(cross))
    chain = [0x43b1, 0x4ad3, 0x4616, 0x4ac9, 0x4174, 0x40cc, 0x4474, 0x418e, 0x4007, 0x4433]
    assert all((src, 1, dst, 2) in edges for src, dst in zip(chain, chain[1:]))
    return dict(port_path=[hex(x) for x in chain], final_mfc_media_format=fmt,
                tdm_table=masks, lane_mask=struct.unpack('<HH', cal[0x4433, 0x0800106a])[0])


def audit():
    hashes = {}
    def read(path):
        data = path.read_bytes()
        hashes[str(path)] = hashlib.sha256(data).hexdigest()
        return data
    prod = A / 'out-sheng-pixel-final-20261205-r2/target/product/sheng/odm/etc'
    for path in [*sorted(SKU.glob('*.xml')), ODM/'backend_conf.xml', ODM/'acdbdata/Forte/Forte_acdb_cal.acdb']:
        assert read(path) == read(prod/path.relative_to(ODM))
    route = ET.fromstring(read(SKU/'resourcemanager_kalama_mtp.xml'))
    speaker = one(x for x in route.iter('out-device') if x.findtext('id') == 'PAL_DEVICE_OUT_SPEAKER')
    backend = speaker.findtext('back_end_name')
    be = one(x for x in ET.fromstring(read(ODM/'backend_conf.xml')).iter('device') if x.get('name') == backend)
    assert (be.get('ch'), be.get('rate'), be.get('bits')) == tuple(speaker.findtext(k) for k in ('channels','samplerate','bit_width'))
    mixer = ET.fromstring(read(SKU/'mixer_paths_overlay_static.xml'))
    defaults = {x.get('name'): x.get('value') for x in mixer.findall('ctl')}
    controls = {x.get('name'): x.get('value') for x in mixer.findall('./path[@name="speaker"]/ctl')}
    slots = {}
    for unit in sorted(UNITS):
        assert (controls[unit+' AMP Enable Switch'], controls[unit+' PCM Source']) == ('1','DSP')
        slots[unit] = [int(defaults[f'{unit} ASPRX{i} Slot Position']) for i in (1, 2)]
    dtbo = one(Path('/mnt/e/6').glob('*/XiaomiPad6SPro12.4*/*/sheng_images_OS3.0.303.0.WNXCNXM_16.0/images/dtbo.img'))
    nodes = board(read(dtbo))
    cal = forte(read(ODM/'acdbdata/Forte/Forte_acdb_cal.acdb'))
    snapshots = {}
    for base, mode in [(LIVE, 'oreality'), (LIVE, 'xiaomi'), (R/'sheng-histen-system-acceptance-20261206', 'check-active')]:
        track = playback(read(base/(mode+'.flinger')).decode(), read(base/(mode+'.policy')).decode())
        actual = amps(read(base/(mode+'.amps')).decode())
        assert actual == slots
        snapshots[mode] = dict(track=track, amp_slots=actual)
    desktop = one(Path('/mnt/c/Users').glob('Dev*/Desktop/XiaomiPad6SProPort6.18/reports/speaker-live-20261206-214028'))
    snapshots['214028'] = playback(read(desktop/'flinger.txt').decode(), read(desktop/'policy.txt').decode())
    paired = read(R/'harman-qdsp-diff-20261206/live-110321/paired.log').decode()
    tags = sorted(set(re.findall(r'TAG=(\w+) MID=(\w+) MIID=(\w+)', paired)))
    for tag in [('c0000004','0700100e','00004433'), ('c0000039','07001015','00004174'),
                ('c000003d','07001015','00004474'), ('c0001003','1000a100','000043b1')]:
        assert tag in tags
    assert 'DSP_QUERY param=1000a109 status=0 error=0 miid=43b1 bytes=4 values=1' in paired
    assert 'SESSION=125 AIF=31 TAGS status=0' in paired
    return dict(separate_agm_window=dict(session=125, aif=31, tags=tags), backend=be.attrib, stock_slots=slots, cs35l43_dtbo=nodes, forte=cal,
                pixel_playback=snapshots, mms0_to_amp=None, sha256=hashes)


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2, sort_keys=True, ensure_ascii=False))
