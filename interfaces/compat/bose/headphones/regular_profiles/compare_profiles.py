#!/usr/bin/env python3
"""Print the factory values and preset targets. Only the RAM database is modified."""
import argparse
import json
import sqlite3
from pathlib import Path


def lookup(db, table, **key):
    condition = ' AND '.join(f'{name}=?' for name in key)
    rows = db.execute(f'SELECT * FROM {table} WHERE {condition}', tuple(key.values())).fetchall()
    if len(rows) != 1:
        raise ValueError((table, key, len(rows)))
    return dict(rows[0])


def settings(db, profile_id, copy):
    key = dict(profile_id=profile_id, custom_name=copy)
    profile = lookup(db, 'profiles', **key)
    geq = lookup(db, 'geq_presets', profile_id=profile['selected_geq_preset_id'], custom_name=copy)
    # Compare the selected curve contents across IDs, including user-editable gains.
    result = {'geq': {k: geq[k] for k in ('geq_gain', 'geq_frequency')}}
    result['profile'] = {k: v for k, v in profile.items() if k not in
                         ('_id', 'profile_id', 'custom_name', 'name', 'selected_geq_preset_id')}
    for endpoint in ('headphone', 'other', 'speaker'):
        row = lookup(db, 'profile_endpoints', endpoint=endpoint, **key)
        result[endpoint] = {k: v for k, v in row.items() if k not in
                            ('_id', 'profile_id', 'custom_name', 'endpoint')}
    return result


def compare(stock):
    with sqlite3.connect(stock.resolve().as_uri() + '?mode=ro', uri=True) as source, sqlite3.connect(':memory:') as db:
        source.backup(db)
        db.row_factory = sqlite3.Row
        profiles = dict(db.execute("SELECT profile_id, name FROM profiles WHERE custom_name='default'"))
        if set(profiles) != set(map(str, range(9))):
            raise ValueError('Expected original sheng profiles 0 through 8')
        db.executescript(Path(__file__).resolve().parents[1].joinpath('programs.sql').read_text())
        result = {}
        for target, program in [('9', 'Bass'), ('10', 'Loudness')]:
            result[program] = {}
            for copy in ('default', 'custom'):
                wanted = settings(db, target, copy)
                matches = {}
                for profile_id, name in sorted(profiles.items()):
                    base = settings(db, profile_id, copy)
                    diff = {}
                    for scope, params in wanted.items():
                        diff[scope] = {key: [base[scope][key], value] for key, value in params.items()
                                       if base[scope][key] != value}
                    matches[f'{profile_id} {name}'] = diff
                result[program][copy] = matches
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock_db', type=Path)
    print(json.dumps(compare(parser.parse_args().stock_db), indent=2))
