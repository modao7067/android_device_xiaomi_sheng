#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare imported rows with both manufacturers' parsed databases, without loading DMS."""
import argparse
from contextlib import closing, ExitStack
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

HEADPHONES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HEADPHONES))
from test_program_data import one


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def payload(row, *identity):
    return {k: v for k, v in row.items() if k not in ('_id', *identity)}


def diff(a, b):
    require(a.keys() == b.keys(), 'column sets differ')
    return {k: [v, b[k]] for k, v in a.items() if v != b[k]}


def check_tuning(target, donor, name):
    def tuning(db, key):
        return payload(one(db, 'tunings', custom_name='default', name=key), 'name')

    local_base, local = tuning(target, 'headphone'), tuning(target, name)
    original_base, original = tuning(donor, 'super_default'), tuning(donor, name)
    extra = original.keys() - local.keys()
    require(local.keys() <= original.keys(), 'unexpected sheng tuning column')
    require(all(original[k] == original_base[k] for k in extra), 'unmapped K90 tuning change')
    expected = local_base.copy()
    for key, (before, after) in diff(original_base, original).items():
        if key == 'virtual_bass_harmgains':
            old, new = before.split(','), after.split(',')
            require(len(old) == len(new) == 9 and old[4:] == new[4:], 'K90 harmgains tail')
            before, after = ','.join(old[:4]), ','.join(new[:4])
        require(local_base[key] == before, f'{name}: base {key}')
        expected[key] = after
    require(local == expected, f'{name}: destination tuning differs: {sorted(diff(expected, local))}')
    # A scalar, an absent surround channel and an N-element vector are distinct shapes.
    for key, value in local_base.items():
        require(len(local[key].split(',')) == len(value.split(',')) and
                bool(local[key]) == bool(value), f'{name}: sheng dimension {key}')
    return dict(changed=sorted(diff(local_base, local)), donor_only_unchanged=sorted(extra),
                common_different_from_donor=sorted(k for k in local if local[k] != original[k]),
                vector_lengths={k: len(v.split(',')) for k, v in local.items() if ',' in v})


def check_program(target, donor, local_id, donor_id, copy):
    def rows(db, profile_id):
        key = dict(profile_id=profile_id, custom_name=copy)
        profile = one(db, 'profiles', **key)
        hp = one(db, 'profile_endpoints', endpoint='headphone', **key)
        geq = one(db, 'geq_presets', custom_name=copy, profile_id=profile['selected_geq_preset_id'])
        ieq = one(db, 'ieq_presets', custom_name='default', preset_id=hp['selected_ieq_preset_id'])
        require(profile['selected_geq_preset_id'] == profile_id, 'GEQ reference')
        for field in ('geq_gain', 'geq_frequency', 'ieq_frequency', 'ieq_target'):
            values = (geq if field.startswith('geq') else ieq)[field].split(',')
            require(len(values) == 20, field)
        require(len(profile['advanced_headphone_virtualizer_rendering_config'].split(',')) == 8,
                'headphone rendering vector')
        return (payload(profile, 'name', 'profile_id', 'selected_geq_preset_id'),
                payload(hp, 'profile_id'), payload(geq, 'profile_id'), payload(ieq))

    require(rows(target, local_id) == rows(donor, donor_id), f'{copy}: program {local_id}')


def audit(target, donor):
    report = {}
    for local_id, donor_id, name in [('9', '1', 'super_bass'), ('10', '2', 'super_loudness')]:
        for copy in ('default', 'custom'):
            check_program(target, donor, local_id, donor_id, copy)
        ports = {r[0] for r in target.execute('SELECT port FROM device_tunings WHERE device=? '
                                              'AND tuning_id=? AND custom_name=?', (name, name, 'default'))}
        require(ports == {'bluetooth', 'headphone', 'usb'}, f'{name}: aliases')
        report[name] = check_tuning(target, donor, name)
    def headphone(profile_id):
        return payload(one(target, 'profile_endpoints', custom_name='default', endpoint='headphone',
                           profile_id=profile_id), 'profile_id')
    report['headphone_9_to_10'] = diff(headphone('9'), headphone('10'))
    return report


def check_bt_only_projection(stock, target, donor):
    """Prove the tuning + BT alias resolve without a new profile. Not a migration."""
    with closing(sqlite3.connect(':memory:')) as candidate:
        stock.backup(candidate)
        candidate.row_factory = sqlite3.Row
        original = list(candidate.iterdump())
        candidate.execute('SAVEPOINT projection')
        for table, key in [('tunings', dict(name='super_loudness')),
                           ('device_tunings', dict(device='super_loudness', port='bluetooth'))]:
            record = one(target, table, custom_name='default', **key)
            del record['_id']  # INTEGER PRIMARY KEY uses the next local id.
            columns = ','.join(record)
            placeholders = ','.join('?' for _ in record)
            candidate.execute(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})', tuple(record.values()))
        ids = candidate.execute('SELECT DISTINCT CAST(profile_id AS INTEGER) FROM profiles ORDER BY 1')
        require([row[0] for row in ids] == list(range(9)), 'unexpected profile added')
        aliases = candidate.execute('SELECT port,tuning_id FROM device_tunings WHERE device=?', ('super_loudness',))
        require([tuple(row) for row in aliases] == [('bluetooth', 'super_loudness')], 'alias not BT-only')
        tuning = check_tuning(candidate, donor, 'super_loudness')
        expected = set(original)
        projected = set(candidate.iterdump())
        require(expected <= projected and len(projected - expected) == 2, 'expected two additive rows')
        candidate.execute('ROLLBACK TO projection')
        candidate.execute('RELEASE projection')
        require(list(candidate.iterdump()) == original, 'projection rollback mismatch')
        return dict(profiles=list(range(9)), added=['tunings:super_loudness', 'device_tunings:bluetooth'],
                    changed_sound_fields=tuning['changed'], entire_sql_dump_restored=True,
                    scope='static alias and data only; no controller, profile selection or DSP')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock_db', type=Path, help='sheng 3.6.0 stock.db')
    parser.add_argument('donor_db', type=Path, help='archived K90 3.9.1 native importer database')
    args = parser.parse_args()
    with ExitStack() as stack:
        inputs = []
        for path, pin in [(args.stock_db, 'a9a5fabfc42062d1ac524b9ab43af347cefd4fa54656d803bc3d2a6e7b2a8a9f'),
                          (args.donor_db, '6cde63be64b783fdc1d5e9eb90a5a8f860eb8c69b33b6a50087fe1958cc57f17')]:
            require(hashlib.sha256(path.read_bytes()).hexdigest() == pin, f'archive hash: {path}')
            db = stack.enter_context(closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)))
            db.row_factory = sqlite3.Row
            inputs.append(db)
        stock, donor = inputs
        target = stack.enter_context(closing(sqlite3.connect(':memory:')))
        stock.backup(target)
        target.row_factory = sqlite3.Row
        target.executescript((HEADPHONES / 'programs.sql').read_text())
        report = audit(target, donor)
        report['bt_only_projection'] = check_bt_only_projection(stock, target, donor)
        controls = [
            ('missing IEQ', "DELETE FROM ieq_presets WHERE preset_id='3'"),
            ('wrong GEQ reference', "UPDATE profiles SET selected_geq_preset_id='9' WHERE profile_id='10'"),
            ('short right optimizer', "UPDATE tunings SET audio_optimizer_gain_r='0' WHERE name='super_loudness'"),
            ('donor-sized harmonics', "UPDATE tunings SET virtual_bass_harmgains=virtual_bass_harmgains||',0,0,0,0,0' WHERE name='super_loudness'"),
            ('changed calibrated base', "UPDATE tunings SET advanced_speaker_virtualizer_start_bin='6' WHERE name='super_loudness'"),
        ]
        report['rejected_in_memory'] = []
        for label, statement in controls:
            target.execute('SAVEPOINT negative')
            require(target.execute(statement).rowcount > 0, label)
            try:
                audit(target, donor)
            except (ValueError, AssertionError) as error:
                report['rejected_in_memory'].append(dict(name=label, reason=str(error)))
            else:
                raise ValueError(f'undetected: {label}')
            finally:
                target.execute('ROLLBACK TO negative')
                target.execute('RELEASE negative')
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
