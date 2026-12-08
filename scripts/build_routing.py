#!/usr/bin/env python3
"""Offline routing packs (Valhalla tiles) for one state, sliced per district.

  routing-base.tar.gz        hierarchy levels 0 + 1 (highways and arterials) for the whole state
  routing-<district>.tar.gz  level-2 tiles (local roads) that touch the district

The phone unpacks the base and any districts it has into one tile folder; Valhalla combines them.
Verified: Warangal -> Secunderabad over 6 districts gives the same route as the whole-state build.

India drives on the left, so admins.sqlite gets drive_on_right=0 before the tiles are built.

usage: build_routing.py <state.osm.pbf> <districts.geojson> <out dir> [--work DIR]
"""
import argparse
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import gzip

import valhalla
from shapely.geometry import box, shape

sys.path.insert(0, os.path.dirname(__file__))
from common import asset, slug  # noqa: E402

BIN = os.path.join(os.path.dirname(valhalla.__file__), 'bin')
LEVELS = [(0, 4.0, 90), (1, 1.0, 360), (2, 0.25, 1440)]


def tile_path(level, tid):
    if level < 2:
        return f'{level}/{tid // 1000:03d}/{tid % 1000:03d}.gph'
    return f'2/{tid // 1000000:03d}/{(tid // 1000) % 1000:03d}/{tid % 1000:03d}.gph'


def tiles_touching(geom, level):
    _, step, cols = LEVELS[level]
    minx, miny, maxx, maxy = geom.bounds
    r0, r1 = int((miny + 90) / step), int((maxy + 90) / step)
    c0, c1 = int((minx + 180) / step), int((maxx + 180) / step)
    out = []
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            cell = box(c * step - 180, r * step - 90, (c + 1) * step - 180, (r + 1) * step - 90)
            if cell.intersects(geom):
                out.append(tile_path(level, r * cols + c))
    return out


def run(cmd, **kw):
    print('+', ' '.join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def tar_gz(out, root, rels):
    """Deterministic tar.gz of root/rel for each rel (sorted, fixed mtimes)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w') as t:
        for rel in sorted(rels):
            p = os.path.join(root, rel)
            ti = t.gettarinfo(p, arcname=rel)
            ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 0, 0, 0, '', ''
            with open(p, 'rb') as f:
                t.addfile(ti, f)
    with open(out, 'wb') as f:
        f.write(gzip.compress(buf.getvalue(), 9, mtime=0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pbf')
    ap.add_argument('districts')
    ap.add_argument('out')
    ap.add_argument('--work', default='work/valhalla')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    tiles = os.path.join(a.work, 'tiles')
    shutil.rmtree(a.work, ignore_errors=True)
    os.makedirs(tiles)
    cfg = os.path.join(a.work, 'valhalla.json')
    admins = os.path.join(a.work, 'admins.sqlite')
    with open(cfg, 'w') as f:
        run([sys.executable, os.path.join(os.path.dirname(valhalla.__file__), 'valhalla_build_config.py'),
             '--mjolnir-tile-dir', tiles, '--mjolnir-tile-extract', '', '--mjolnir-traffic-extract', '',
             '--mjolnir-admin', admins, '--mjolnir-timezone', '', '--mjolnir-landmarks', '',
             '--mjolnir-transit-dir', '', '--mjolnir-transit-feeds-dir', '',
             '--mjolnir-include-bicycle', 'False', '--mjolnir-include-pedestrian', 'True', '--mjolnir-include-driving', 'True'],
            stdout=f)
    run([os.path.join(BIN, 'valhalla_build_admins'), '-c', cfg, a.pbf])
    db = sqlite3.connect(admins)
    n = db.execute('UPDATE admins SET drive_on_right = 0').rowcount
    db.commit()
    db.close()
    print(f'admins: drive_on_right=0 on {n} rows (India drives on the left)')
    run([os.path.join(BIN, 'valhalla_build_tiles'), '-c', cfg, a.pbf])

    have = set()
    for dp, _, fns in os.walk(tiles):
        for fn in fns:
            if fn.endswith('.gph'):
                have.add(os.path.relpath(os.path.join(dp, fn), tiles))
    base = sorted(p for p in have if p[0] in '01')
    res = {'engine': 'valhalla', 'valhalla': valhalla.__version__ if hasattr(valhalla, '__version__') else '', 'districts': {}}
    out = os.path.join(a.out, 'routing-base.tar.gz')
    tar_gz(out, tiles, base)
    res['base'] = {**asset(out), 'tiles': len(base), 'raw': sum(os.path.getsize(os.path.join(tiles, p)) for p in base)}
    print(f"base: {len(base)} tiles, {res['base']['bytes'] / 1e6:.1f} MB")

    gj = json.load(open(a.districts))
    covered = set(base)
    for f in gj['features']:
        name = f['properties']['name']
        rels = [p for p in tiles_touching(shape(f['geometry']), 2) if p in have]
        if not rels:
            print(f'  {name}: no level-2 tiles?', file=sys.stderr)
            continue
        out = os.path.join(a.out, f'routing-{slug(name)}.tar.gz')
        tar_gz(out, tiles, rels)
        covered.update(rels)
        res['districts'][name] = {**asset(out), 'tiles': len(rels), 'files': rels}
        print(f"  {name}: {len(rels)} tiles, {res['districts'][name]['bytes'] / 1e6:.1f} MB")
    missing = have - covered
    if missing:
        print(f'note: {len(missing)} level-2 tiles fall outside every district (border slivers)')
    with open(os.path.join(a.out, 'routing.json'), 'w') as f:
        json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
