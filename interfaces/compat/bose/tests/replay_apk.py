"""Execute the preference listener and its selected instructions from the pinned APK.

Android preference objects, persistence and effect-service calls terminate at host
observers. The entry point is a preference change, not an Android activity launch.
"""
import hashlib
import json
import re
import struct
import subprocess
import sys
from zipfile import ZipFile

APK_SHA = 'f312d20f7cffb4c318209775e2fb4858db018653ca53a93815b015fb7f43ed6d'
# Code item offsets for the private callees in this build (DEX method_idx -> code_off).
METHODS = {0x8f66: 0x328020, 0x8f5d: 0x328444, 0x8f6a: 0x3283c4,
           0x8f67: 0x328098, 0x8f5e: 0x328488, 0x358: 0x137cb8, 0x8f6b: 0x32840c}


class Replay:
    def __init__(self, dex, keys):
        self.dex = dex
        self.prefs = {key: object() for key in keys}
        self.listeners = {}
        self.checked = {}
        self.saved = {}
        self.global_values = {}
        self.fields = {}
        self.fragment = object()
        self.fields[self.fragment] = {0x656d: 'Default', 0x6564: object(), 0x656a: object(), 0x656b: object()}

    def string(self, idx):
        table, = struct.unpack_from('<I', self.dex, 60)
        offset, = struct.unpack_from('<I', self.dex, table + idx * 4)
        while self.dex[offset] >= 128:
            offset += 1
        return self.dex[offset + 1:self.dex.index(0, offset + 1)].decode('ascii')

    def invoke(self, mid, args):
        if mid in METHODS:
            return self.run(METHODS[mid], args)
        if mid == 0x6a0a:  # findPreference against compiled XML
            return self.prefs[args[1]]
        if mid == 0x696b:
            self.listeners[args[0]] = args[1]
        elif mid == 0xbb50:
            self.checked[args[0]] = args[1]
        elif mid == 0x0c7c:
            self.saved[args[1]] = args[2]
            return args[0]
        elif mid == 0x125c:
            self.global_values[args[1]] = args[2]
            return 1
        elif mid in (0x0349, 0x0352, 0x5fc4, 0x116c):  # editor, preferences, context, message
            return object()
        elif mid in (0x953d, 0x9548, 0x9544, 0x9551, 0x1468, 0x1113, 0x1142,
                     0x0c78, 0x044b, 0x11ab, 0x117d, 0x6a27):
            pass  # logging/UI scaffolding, editor.apply, spatializer bridge, XML inflation
        else:
            # Resolve only the two Java string methods left on the traced paths.
            table, = struct.unpack_from('<I', self.dex, 92)
            name = self.string(struct.unpack_from('<I', self.dex, table + mid * 8 + 4)[0])
            if name == 'equals':
                return args[0] == args[1]
            if name != 'append':
                raise ValueError(f'unhandled invoke {mid:#x}: {name}')

    def run(self, code, args):
        nreg, narg = struct.unpack_from('<HH', self.dex, code)
        assert len(args) == narg
        regs = [None] * (nreg - narg) + list(args)
        pc = code + 16
        result = None
        for _ in range(400):
            op, reg = self.dex[pc:pc + 2]
            a, b = reg & 15, reg >> 4
            word, = struct.unpack_from('<H', self.dex, pc + 2)
            step = 2
            if op == 0x0e:
                return None
            if op == 0x0f:
                return regs[reg]
            if op in (0x01, 0x07):
                regs[a] = regs[b]
            elif op in (0x0a, 0x0c):
                regs[reg] = result
            elif op == 0x12:
                regs[a] = b if b < 8 else b - 16
            elif op in (0x13, 0x14):
                step = 4 if op == 0x13 else 6
                regs[reg] = int.from_bytes(self.dex[pc+2:pc+step], 'little', signed=True)
            elif op == 0x1a:
                regs[reg], step = self.string(word), 4
            elif op == 0x1f:
                step = 4  # check-cast: objects constructed from this APK's preference keys
            elif op in (0x22, 0x62):
                regs[reg], step = object(), 4
            elif op in (0x54, 0x55):
                regs[a], step = self.fields[regs[b]][word], 4
            elif op in (0x59, 0x5b, 0x5c):
                self.fields.setdefault(regs[b], {})[word] = regs[a]
                step = 4
            elif op == 0x28:
                step = (reg if reg < 128 else reg - 256) * 2
            elif op in (0x32, 0x33, 0x38, 0x39):
                take = (regs[a] == regs[b]) if op in (0x32, 0x33) else not regs[reg]
                if op in (0x33, 0x39):
                    take = not take
                step = 2 * struct.unpack_from('<h', self.dex, pc+2)[0] if take else 4
            elif op in (0x6e, 0x70, 0x71, 0x72):
                mask, = struct.unpack_from('<H', self.dex, pc+4)
                indices = [(mask >> shift) & 15 for shift in (0, 4, 8, 12)] + [a]
                result = self.invoke(word, [regs[i] for i in indices[:b]])
                step = 6
            else:
                raise ValueError(f'unsupported {op:#x} at {pc:#x}')
            pc += step
        raise ValueError('step limit')


def main(apk, aapt):
    with open(apk, 'rb') as stream:
        assert hashlib.sha256(stream.read()).hexdigest() == APK_SHA
    with ZipFile(apk) as archive:
        dex = archive.read('classes.dex')
    for entry in ['res/_i.xml', 'res/w1.xml']:
        xml = subprocess.check_output([aapt, 'dump', 'xmltree', apk, '--file', entry], text=True)
        keys = re.findall(r'android:key\(0x010101e8\)="([^"]+)"', xml)
        if entry == 'res/w1.xml':
            assert 'bose_effect_selector' in keys and not any('bass' in k.lower() for k in keys)
            print(json.dumps({'bose_xml_keys': keys}))
            continue
        replay = Replay(dex, keys)
        replay.run(0x328300, [replay.fragment, None, None])
        for key, index, name in [('speffect_bass_boost', 1, 'Bass_Boost'),
                                 ('speffect_clear_voice', 3, 'Clear_Voice'),
                                 ('speffect_default', 0, 'Default')]:
            pref = replay.prefs[key]
            replay.saved.clear()
            replay.global_values.clear()
            ret = replay.run(0x327f80, [replay.listeners[pref], pref, True])
            assert ret == 0 and [k for k, v in replay.checked.items() if v] == [pref]
            assert replay.saved == {'select_speffect_id': index}
            assert replay.global_values == {'super_effect_type': name}
            print(json.dumps({'preference': key, **replay.saved, **replay.global_values, 'return': ret}))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('requires assertions')
    main(*sys.argv[1:])
