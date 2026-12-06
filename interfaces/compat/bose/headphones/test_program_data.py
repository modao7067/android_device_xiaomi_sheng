#!/usr/bin/env python3
"""Compare production SQL in a RAM copy of stock.db with the K90 regular DAX XML."""
import hashlib
import sqlite3
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from make_fixture import PORTS


def one(db, table, **key):
    where = ' AND '.join(f'{column}=?' for column in key)
    rows = db.execute(f'SELECT * FROM {table} WHERE {where}', tuple(key.values())).fetchall()
    assert len(rows) == 1, (table, key, len(rows))
    return dict(rows[0])


def bands(node, tag, field):
    points = node.findall('.//' + tag)
    assert len(points) == 20
    return ','.join(point.attrib[field] for point in points)


def numeric(value):
    return {'true': '1', 'false': '0'}.get(value, value)


def check_fields(row, data):
    for field in data:
        if field.tag == 'endpoint_type':
            continue
        if field.tag == 'include':
            assert row['selected_ieq_preset_id'] == field.attrib['ieq_preset']
        elif field.tag == 'drc-metadata':
            assert not field.attrib and not len(field) and row['custom_drc_metadata'] == '0'
        else:
            column = field.tag.replace('-', '_')
            if column == 'virtual_bass_process_enable':
                column = 'virtual_bass_enable'
            assert row[column] == numeric(field.attrib['value']), column


def check_profile(db, donor, program, profile_id, copy):
    source = donor.find(f'profile[@name="{program}"]')
    profile = one(db, 'profiles', custom_name=copy, profile_id=profile_id)
    assert profile['name'] == 'Bose_' + program
    check_fields(profile, source.find('data'))
    assert profile['selected_geq_preset_id'] == profile_id
    geq = one(db, 'geq_presets', custom_name=copy, profile_id=profile['selected_geq_preset_id'])
    source_id = source.attrib['id']
    preset = donor.find(f'preset[@type="geq"][@id="{source_id}"]')
    assert geq['geq_frequency'] == bands(preset, 'band_geq', 'frequency')
    assert geq['geq_gain'] == bands(preset, 'band_geq', 'gain')

    for endpoint in ('headphone', 'speaker', 'other'):
        key = dict(custom_name=copy, endpoint=endpoint)
        row = one(db, 'profile_endpoints', profile_id=profile_id, **key)
        if endpoint == 'headphone':
            check_fields(row, source.find('data/endpoint_type[@id="headphone"]'))
        else:
            music = one(db, 'profile_endpoints', profile_id='2', **key)
            for column in music.keys() - {'_id', 'profile_id'}:
                assert row[column] == music[column], (endpoint, column)
        ieq_id = row['selected_ieq_preset_id']
        ieq = one(db, 'ieq_presets', custom_name='default', preset_id=ieq_id)
        preset = donor.find(f'preset[@type="ieq"][@id="{ieq_id}"]')
        assert ieq['ieq_frequency'] == bands(preset, 'band_ieq', 'frequency')
        assert ieq['ieq_target'] == bands(preset, 'band_ieq', 'target')


def check_tuning(db, donor, name):
    stock = one(db, 'tunings', custom_name='default', name='headphone')
    tuning = one(db, 'tunings', custom_name='default', name=name)
    expected = dict(stock, name=name, _id=tuning['_id'])
    base = donor.find('tuning[@name="super_default"]/data')
    for field in donor.find(f'tuning[@name="{name}"]/data'):
        if ET.tostring(field).strip() == ET.tostring(base.find(field.tag)).strip():
            continue
        if field.tag == 'audio-optimizer-bands':
            for suffix, attr in [('frequency', 'frequency'), ('gain_l', 'gain_left'), ('gain_r', 'gain_right')]:
                expected['audio_optimizer_' + suffix] = bands(field, 'band_optimizer', attr)
        else:
            column = field.tag.replace('-', '_')
            values = numeric(field.attrib['value']).split(',')
            if column == 'virtual_bass_harmgains':
                size = len(stock[column].split(','))
                assert size == 4 and values[size:] == base.find(field.tag).attrib['value'].split(',')[size:]
                values = values[:size]
            assert len(values) == len(stock[column].split(',')), column
            expected[column] = ','.join(values)
    for column in expected:
        assert tuning[column] == expected[column], (name, column)
    for port in PORTS:
        route = one(db, 'device_tunings', custom_name='default', device=name, port=port)
        assert route['tuning_id'] == name


def verify(stock_path, donor_path):
    raw = donor_path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == '50bc867a689e651809b14672cc13c882f478a54665a61697a4f796fbe3b63cf0'
    donor = ET.fromstring(raw)
    with sqlite3.connect(stock_path.resolve().as_uri() + '?mode=ro', uri=True) as stock, sqlite3.connect(':memory:') as db:
        stock.backup(db)
        db.row_factory = sqlite3.Row
        db.executescript(Path(__file__).with_name('programs.sql').read_text())
        for program, profile_id, tuning in [('Bass', '9', 'super_bass'), ('Loudness', '10', 'super_loudness')]:
            for copy in ('default', 'custom'):
                check_profile(db, donor, program, profile_id, copy)
            check_tuning(db, donor, tuning)


if __name__ == '__main__':
    verify(*map(Path, sys.argv[1:]))
    print('PASS: profile fields, GEQ/IEQ references and bands, Music endpoints, headphone tunings and routes')
