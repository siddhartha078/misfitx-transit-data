#!/usr/bin/env python3
"""Pull district boundaries (boundary=administrative, admin_level=5) out of a state extract.

usage: districts.py <state.osm.pbf> <out districts.geojson> [--admin-level 5]
"""
import argparse
import json

import osmium
import shapely.wkb
from shapely.geometry import mapping


class H(osmium.SimpleHandler):
    def __init__(self, level):
        super().__init__()
        self.level = str(level)
        self.wkb = osmium.geom.WKBFactory()
        self.out = []

    def area(self, a):
        t = a.tags
        if t.get('boundary') != 'administrative' or t.get('admin_level') != self.level:
            return
        name = t.get('name:en') or t.get('name')
        if not name:
            return
        try:
            g = shapely.wkb.loads(self.wkb.create_multipolygon(a), hex=True)
        except Exception:
            return
        self.out.append((name, t.get('name:te', ''), g))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pbf')
    ap.add_argument('out')
    ap.add_argument('--admin-level', default=5)
    a = ap.parse_args()
    h = H(a.admin_level)
    h.apply_file(a.pbf, locations=True)
    # The state extract's clip keeps slivers of neighbouring states' districts: keep real ones only.
    feats = []
    for name, te, g in sorted(h.out, key=lambda x: x[0]):
        if g.area < 0.008:  # ~95 km²; the smallest Telangana district (Hyderabad) is ~217 km²
            continue
        s = g.simplify(0.002, preserve_topology=True)
        feats.append({'type': 'Feature', 'properties': {'name': name, 'name_te': te}, 'geometry': mapping(s)})
    names = [f['properties']['name'] for f in feats]
    if len(set(names)) != len(names):
        raise SystemExit(f'duplicate district names: {names}')
    with open(a.out, 'w') as f:
        json.dump({'type': 'FeatureCollection', 'features': feats}, f, separators=(',', ':'))
    print(f'{len(feats)} districts: {", ".join(names)}')


if __name__ == '__main__':
    main()
