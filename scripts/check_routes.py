#!/usr/bin/env python3
"""Sanity checks on freshly built routing tiles. Fails the build if any check fails.

- admins.sqlite says India drives on the left
- a long car route works (Warangal -> Secunderabad)
- walking is never a detour longer than driving (walkers may use any road, either side)

usage: check_routes.py <valhalla work dir>
"""
import json
import os
import sqlite3
import sys

import valhalla

W = sys.argv[1]
cfg = json.load(open(os.path.join(W, 'valhalla.json')))
db = sqlite3.connect(os.path.join(W, 'admins.sqlite'))
bad = db.execute('SELECT count(*) FROM admins WHERE drive_on_right != 0').fetchone()[0]
assert bad == 0, f'{bad} admin rows still drive on the right'
actor = valhalla.Actor(cfg)

PAIRS = [  # (name, from, to) — Telangana; short urban pairs are where one-ways bite
    ('NIT Warangal -> Kazipet Jn', (17.9837, 79.5306), (17.9741, 79.5109)),
    ('Hanamkonda bus stand -> Warangal station', (18.0086, 79.5600), (17.9729, 79.6053)),
    ('Koti -> Abids', (17.3850, 78.4867), (17.3920, 78.4760)),
    ('Ameerpet -> Begumpet', (17.4375, 78.4483), (17.4440, 78.4630)),
    ('Secunderabad stn -> Paradise', (17.4334, 78.5018), (17.4430, 78.4870)),
]


def km(costing, a, b):
    r = json.loads(actor.route(json.dumps({'locations': [{'lat': a[0], 'lon': a[1]}, {'lat': b[0], 'lon': b[1]}], 'costing': costing, 'units': 'kilometers'})))
    return r['trip']['summary']['length']


ok = True
long = km('auto', (17.9557, 79.6011), (17.4344, 78.5016))
print(f'car Warangal -> Secunderabad: {long:.1f} km')
if not 120 < long < 200:
    ok = False
    print('  FAIL: expected ~150 km')
for name, a, b in PAIRS:
    c, w = km('auto', a, b), km('pedestrian', a, b)
    flag = 'ok' if w <= c * 1.02 + 0.05 else 'FAIL'
    if flag == 'FAIL':
        ok = False
    print(f'{flag}: {name}: walk {w:.2f} km, car {c:.2f} km')
sys.exit(0 if ok else 1)
