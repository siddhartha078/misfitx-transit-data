#!/usr/bin/env python3
"""Plan offline map downloads that respect OpenFreeMap's rules.

OpenFreeMap (tiles.openfreemap.org) allows at most 3,000 tiles and 50 MB per download, at most 4 parallel
requests, a unique User-Agent, and bigger areas only as separate downloads the user starts. So:
  - each district is one download at full detail (z5-14) if it fits, otherwise split into parts at
    full detail, each started by its own tap (Nalgonda and Bhadradri Kothagudem in Telangana);
  - the state overview stops at z11 so it fits in one download.
No map tiles are hosted here: the app downloads them from OpenFreeMap. This only writes maps.json.

usage: build_maps.py <districts.geojson> <out maps.json> [--max-tiles 3000]
"""
import argparse
import json
import math

from shapely.geometry import shape
from shapely.ops import unary_union


def tile(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    r = math.radians(lat)
    y = int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n)
    return x, y


def count(b, z0, z1):
    w, s, e, n = b
    t = 0
    for z in range(z0, z1 + 1):
        x0, y0 = tile(n, w, z)
        x1, y1 = tile(s, e, z)
        t += (x1 - x0 + 1) * (y1 - y0 + 1)
    return t


def split(b, z0, z1, cap):
    """Split a bbox into the fewest equal strips (along its longer side) that each fit under the cap."""
    w, s, e, n = b
    for k in range(1, 12):
        if (e - w) * math.cos(math.radians((s + n) / 2)) >= (n - s):
            parts = [(w + (e - w) * i / k, s, w + (e - w) * (i + 1) / k, n) for i in range(k)]
        else:
            parts = [(w, s + (n - s) * i / k, e, s + (n - s) * (i + 1) / k) for i in range(k)]
        if all(count(p, z0, z1) <= cap for p in parts):
            return parts
    raise SystemExit(f'cannot split {b} under {cap} tiles')


def r5(b):
    return [round(v, 4) for v in b]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('districts')
    ap.add_argument('out')
    ap.add_argument('--max-tiles', type=int, default=3000)
    ap.add_argument('--min-zoom', type=int, default=5)
    ap.add_argument('--max-zoom', type=int, default=14)
    ap.add_argument('--overview-max-zoom', type=int, default=11)
    a = ap.parse_args()
    gj = json.load(open(a.districts))
    res = {'source': 'https://tiles.openfreemap.org/planet', 'rules': {'max_tiles': a.max_tiles, 'max_mb': 50, 'max_parallel': 4}, 'districts': {}}
    geoms = []
    for f in gj['features']:
        g = shape(f['geometry'])
        geoms.append(g)
        b = g.bounds  # w s e n
        parts = split(b, a.min_zoom, a.max_zoom, a.max_tiles)
        res['districts'][f['properties']['name']] = {
            'bbox': r5(b),
            'parts': [{'bbox': r5(p), 'minz': a.min_zoom, 'maxz': a.max_zoom, 'tiles': count(p, a.min_zoom, a.max_zoom)} for p in parts],
        }
        if len(parts) > 1:
            print(f"{f['properties']['name']}: {count(b, a.min_zoom, a.max_zoom)} tiles -> {len(parts)} parts {[count(p, a.min_zoom, a.max_zoom) for p in parts]}")
    sb = unary_union(geoms).bounds
    t = count(sb, a.min_zoom, a.overview_max_zoom)
    while t > a.max_tiles and a.overview_max_zoom > 8:
        a.overview_max_zoom -= 1
        t = count(sb, a.min_zoom, a.overview_max_zoom)
    res['overview'] = {'bbox': r5(sb), 'minz': a.min_zoom, 'maxz': a.overview_max_zoom, 'tiles': t}
    print(f'overview z{a.min_zoom}-{a.overview_max_zoom}: {t} tiles')
    with open(a.out, 'w') as f:
        json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
