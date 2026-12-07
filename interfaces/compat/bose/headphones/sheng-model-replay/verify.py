# SPDX-License-Identifier: Apache-2.0
import hashlib
import sqlite3
import struct
import sys
from pathlib import Path

fields = ('selected_ieq_preset_id', 'ieq_amount', 'dialog_enhancer_amount',
          'virtual_bass_enable', 'volmax_boost')
expected = {9: (2, 7, 3, 1, 16), 10: (3, 9, 4, 0, 24)}
seed, private_db, runtime, service = map(Path, sys.argv[1:])
# The hash-pinned service seeds its SQL-name -> Parameter map from this table.
# See DatabaseHelper::initParameterNameMap at 0x454bc in the same image.
binary = service.read_bytes()
for parameter, name in ((39, fields[1]), (25, fields[2]), (77, fields[3]), (96, fields[4])):
    offset, = struct.unpack_from('<Q', binary, 0x6d0c0 + 8 * parameter)
    if binary[offset:binary.index(b'\0', offset)].decode() != name:
        raise ValueError(f'sheng parameter {parameter} does not map to {name}')
message_offset = 0x1de51  # Non-speaker / parameter 77 return path in setProfileParameter.
print('sheng setter:', binary[message_offset:binary.index(b'\0', message_offset)].decode())
lines = runtime.read_text().splitlines()
if len(lines) != 3 or lines[0] != 'active=0 wired_endpoint=1':
    raise ValueError(f'unexpected context: {lines!r}')
for path in (seed, private_db):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True) as db:
        if db.execute("SELECT value FROM configuration WHERE key='Profile'").fetchall() != [('0',)]:
            raise ValueError('unexpected active profile in ' + path.name)
        for line, (profile, values) in zip(lines[1:], expected.items()):
            rows = db.execute(f"SELECT custom_name, _id, {', '.join(fields)} FROM profile_endpoints "
                              "WHERE profile_id=? AND endpoint='headphone' ORDER BY custom_name",
                              (str(profile),)).fetchall()
            if ([row[0] for row in rows] != ['custom', 'default'] or
                    any(tuple(map(int, row[2:])) != values for row in rows)):
                raise ValueError(f'profile {profile} seed mismatch: {rows!r}')
            reference = ' '.join(f'{name}={value}' for name, value in zip(fields, values))
            if line != f'profile={profile} row={rows[0][1]} {reference} active=0':
                raise ValueError(f'runtime row mismatch: {line}')
print('PASS five getter differences; custom headphone row IDs match; active profile 0')

if seed.read_bytes() != private_db.read_bytes():
    raise ValueError('private database changed during getter replay')
for label, path in [('seed', seed), ('private database after getters', private_db)]:
    print(f'{label} SHA-256 {hashlib.sha256(path.read_bytes()).hexdigest()}')
