#!/usr/bin/env python3
"""TGSRTC bus timetable for the app, from reclaim.city's combined GTFS (github.com/reclaimchennai/tgsrtc).

The app downloads this the first time the Buses tab opens and turns it into SQLite once.
Text format (gzip), one record per line, tab separated:
  M <k> <v>                                   meta
  P <label> <key> <stops> <trips> <lat> <lon> stop group; id = line order (1-based). key = bkey(name)
  R <short> <long>                            route; id = line order
  T <route id> <calls>                        trip; calls = place,Δmin;…  (first Δ = minutes after 00:00, then the gap
                                              from the previous call). Calls are in stop_sequence order.

usage: build_bus.py <tgsrtc-gtfs.zip> <out bus.tsv.gz> [--source-rev SHA]
"""
import argparse
import collections
import csv
import datetime
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(__file__))
from common import bbase, bkey, gz_write  # noqa: E402


def hms(t):
    h, m, *_ = t.split(':')
    return int(h) * 60 + int(m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('gtfs')
    ap.add_argument('out')
    ap.add_argument('--source-rev', default='')
    a = ap.parse_args()
    z = zipfile.ZipFile(a.gtfs)
    rd = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding='utf-8-sig', newline=''))

    stops = {r['stop_id']: r for r in rd('stops.txt')}
    routes = {r['route_id']: r for r in rd('routes.txt')}
    trips = {r['trip_id']: r for r in rd('trips.txt')}
    calls = collections.defaultdict(list)
    for r in rd('stop_times.txt'):
        if r['stop_id'] in stops and r['departure_time']:
            calls[r['trip_id']].append((int(r['stop_sequence']), r['stop_id'], hms(r['departure_time'] or r['arrival_time'])))

    # stop groups by key
    key_of = {}
    grp = collections.defaultdict(lambda: {'names': collections.Counter(), 'ids': set(), 'trips': set(), 'la': [], 'lo': []})
    for sid, s in stops.items():
        k = bkey(s['stop_name'])
        if not k:
            continue
        key_of[sid] = k
        g = grp[k]
        g['names'][bbase(s['stop_name']).strip().upper()] += 1
        g['ids'].add(sid)
        try:
            g['la'].append(float(s['stop_lat']))
            g['lo'].append(float(s['stop_lon']))
        except ValueError:
            pass

    rid = {}
    rlines = []
    tlines = []
    for tid, cl in calls.items():
        t = trips.get(tid)
        if not t or len(cl) < 2:
            continue
        r = routes.get(t['route_id'], {})
        rk = (r.get('route_short_name', ''), r.get('route_long_name', ''))
        if rk not in rid:
            rid[rk] = len(rid) + 1
            rlines.append(f'R\t{rk[0]}\t{rk[1]}')
        cl.sort()
        seq = [(key_of[s], m) for _, s, m in cl if s in key_of]
        if len(seq) < 2:
            continue
        for k, _ in seq:
            grp[k]['trips'].add(tid)
        tlines.append((rid[rk], seq))

    order = sorted((k for k in grp if grp[k]['trips']), key=lambda k: -len(grp[k]['trips']))
    pid = {k: i + 1 for i, k in enumerate(order)}
    lines = []
    meta = {'built': datetime.date.today().isoformat(), 'source': 'reclaimchennai/tgsrtc', 'source_rev': a.source_rev,
            'licence': 'ODbL-1.0', 'places': str(len(order)), 'routes': str(len(rid)), 'trips': str(len(tlines)), 'schema': '1'}
    for k, v in meta.items():
        lines.append(f'M\t{k}\t{v}')
    for k in order:
        g = grp[k]
        la = f"{sum(g['la']) / len(g['la']):.5f}" if g['la'] else ''
        lo = f"{sum(g['lo']) / len(g['lo']):.5f}" if g['lo'] else ''
        lines.append(f"P\t{g['names'].most_common(1)[0][0]}\t{k}\t{len(g['ids'])}\t{len(g['trips'])}\t{la}\t{lo}")
    lines += rlines
    for r, seq in tlines:
        prev = 0
        parts = []
        for k, m in seq:
            parts.append(f'{pid[k]},{m - prev}')
            prev = m
        lines.append(f"T\t{r}\t{';'.join(parts)}")
    raw = ('\n'.join(lines) + '\n').encode()
    gz_write(a.out, raw)
    print(f"places={len(order)} routes={len(rid)} trips={len(tlines)} raw={len(raw) / 1e6:.1f} MB gz={os.path.getsize(a.out) / 1e6:.2f} MB")


if __name__ == '__main__':
    main()
