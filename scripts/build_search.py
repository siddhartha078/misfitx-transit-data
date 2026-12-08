#!/usr/bin/env python3
"""Offline place search packs: one SQLite FTS5 file per district.

Covers every named OSM place, POI and street (not just bus stops). Telugu names keep their
combining signs as token characters (U+0C00..U+0C7F), each Telugu name also gets a Latin
transliteration, and a phonetic column (see common.phon) lets "secundrabad" find Secunderabad.

usage: build_search.py <state.osm.pbf> <districts.geojson> <out dir>
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys
import tempfile

import osmium
from shapely import STRtree
from shapely.geometry import Point, shape

sys.path.insert(0, os.path.dirname(__file__))
from common import asset, gz_write, has_telugu, phon_words, slug, te_to_latin  # noqa: E402

HW = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'residential', 'unclassified', 'living_street', 'service', 'pedestrian'}
RANK = {'city': 100, 'town': 92, 'station': 88, 'halt': 80, 'suburb': 82, 'village': 74, 'neighbourhood': 70, 'hamlet': 60,
        'bus_station': 86, 'bus_stop': 64, 'hospital': 72, 'university': 72, 'college': 68, 'school': 52, 'place_of_worship': 58,
        'aerodrome': 90, 'police': 55, 'townhall': 60, 'marketplace': 58, 'clinic': 50, 'cinema': 54, 'mall': 56}
KEYS = ('place', 'railway', 'aeroway', 'amenity', 'shop', 'tourism', 'leisure', 'office', 'healthcare', 'historic', 'public_transport', 'highway', 'building')


def kind_of(t):
    if t.get('railway') in ('station', 'halt'):
        return t['railway']
    if t.get('aeroway') == 'aerodrome':
        return 'aerodrome'
    if t.get('amenity') == 'bus_station' or (t.get('public_transport') == 'station' and t.get('bus') == 'yes'):
        return 'bus_station'
    if t.get('highway') == 'bus_stop':
        return 'bus_stop'
    for k in ('place', 'amenity', 'shop', 'tourism', 'leisure', 'office', 'healthcare', 'historic'):
        if t.get(k):
            return t[k]
    if t.get('highway') in HW:
        return 'street'
    if t.get('building') and t.get('name'):
        return 'building'
    return None


class H(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.wkb = osmium.geom.WKBFactory()

    def add(self, t, lat, lon):
        nm = t.get('name') or t.get('name:en') or t.get('name:te')
        if not nm:
            return
        k = kind_of(t)
        if not k:
            return
        te = (t.get('name:te') or (nm if has_telugu(nm) else '')).replace('‌', '').replace('‍', '').strip()
        alt = ' '.join(x for x in (t.get('alt_name'), t.get('old_name'), t.get('short_name'), t.get('official_name'), te_to_latin(te) if te else '') if x)
        addr = ' '.join(x for x in (t.get('addr:street'), t.get('addr:suburb'), t.get('addr:city')) if x)
        self.rows.append((nm, t.get('name:en') or '', te, alt, k, addr, round(lat, 6), round(lon, 6)))

    def node(self, n):
        if any(k in n.tags for k in KEYS):
            self.add(n.tags, n.location.lat, n.location.lon)

    def way(self, w):
        t = w.tags
        if not any(k in t for k in KEYS) or not ('name' in t or 'name:en' in t):
            return
        if t.get('highway') and t['highway'] not in HW and t['highway'] != 'bus_stop':
            return
        try:
            nodes = [n for n in w.nodes if n.location.valid()]
        except osmium.InvalidLocationError:
            return
        if not nodes:
            return
        if w.is_closed() and len(nodes) > 3:
            la = sum(n.lat for n in nodes) / len(nodes)
            lo = sum(n.lon for n in nodes) / len(nodes)
        else:
            m = nodes[len(nodes) // 2]
            la, lo = m.lat, m.lon
        self.add(t, la, lo)

    def area(self, a):
        if a.from_way():
            return  # closed ways were handled in way()
        t = a.tags
        if not any(k in t for k in KEYS) or t.get('boundary'):
            return
        try:
            import shapely.wkb
            g = shapely.wkb.loads(self.wkb.create_multipolygon(a), hex=True)
        except Exception:
            return
        p = g.representative_point()
        self.add(t, p.y, p.x)


def build_db(path, rows, meta):
    db = sqlite3.connect(path)
    db.executescript('PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA page_size=4096;')
    db.execute('CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT) WITHOUT ROWID')
    db.execute('''CREATE TABLE place(id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_en TEXT, name_te TEXT, alt TEXT,
                  kind TEXT, addr TEXT, lat REAL NOT NULL, lon REAL NOT NULL, rank INTEGER NOT NULL)''')
    te = ''.join(chr(c) for c in range(0x0C00, 0x0C80))
    db.execute(f'''CREATE VIRTUAL TABLE place_fts USING fts5(name, name_en, name_te, alt, addr, ph,
                   content='', tokenize="unicode61 remove_diacritics 2 tokenchars '{te}'")''')
    seen = set()
    n = 0
    for nm, en, te_, alt, k, addr, la, lo in rows:
        if k == 'street':  # one entry per street name per ~1 km cell, not every segment
            key = (nm, round(la, 2), round(lo, 2))
            if key in seen:
                continue
            seen.add(key)
        n += 1
        db.execute('INSERT INTO place VALUES (?,?,?,?,?,?,?,?,?,?)', (n, nm, en, te_, alt, k, addr, la, lo, RANK.get(k, 40)))
        db.execute('INSERT INTO place_fts(rowid,name,name_en,name_te,alt,addr,ph) VALUES (?,?,?,?,?,?,?)',
                   (n, nm, en, te_, alt, addr, phon_words(' '.join((nm, en, alt)))))
    db.executemany('INSERT INTO meta VALUES (?,?)', [*meta.items(), ('places', str(n))])
    db.execute("INSERT INTO place_fts(place_fts) VALUES('optimize')")
    db.commit()
    db.execute('VACUUM')
    db.close()
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pbf')
    ap.add_argument('districts')
    ap.add_argument('out')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    h = H()
    h.apply_file(a.pbf, locations=True)
    print(f'{len(h.rows)} named features')
    gj = json.load(open(a.districts))
    names = [f['properties']['name'] for f in gj['features']]
    geoms = [shape(f['geometry']) for f in gj['features']]
    tree = STRtree(geoms)
    by = {n: [] for n in names}
    for r in h.rows:
        pt = Point(r[7], r[6])
        for i in tree.query(pt):
            if geoms[i].contains(pt):
                by[names[i]].append(r)
                break
    built = datetime.date.today().isoformat()
    res = {'districts': {}}
    for name in names:
        rows = sorted(by[name], key=lambda r: -RANK.get(r[4], 40))
        fd, tmp = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        os.unlink(tmp)
        n = build_db(tmp, rows, {'district': name, 'built': built, 'schema': '1'})
        out = os.path.join(a.out, f'search-{slug(name)}.db.gz')
        gz_write(out, open(tmp, 'rb').read())
        raw = os.path.getsize(tmp)
        os.unlink(tmp)
        res['districts'][name] = {**asset(out), 'places': n, 'raw': raw}
        print(f"  {name}: {n} places, {res['districts'][name]['bytes'] / 1e6:.2f} MB")
    with open(os.path.join(a.out, 'search.json'), 'w') as f:
        json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
