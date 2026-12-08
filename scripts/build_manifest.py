#!/usr/bin/env python3
"""Write manifest.json, the one file the app reads (raw.githubusercontent.com, no GitHub API).

Merges this run's outputs into the previous manifest, so a bus-only run keeps the routing and
search entries from the last full build. Always updates 'checked', so every CI run commits
something (that also keeps GitHub from switching the scheduled workflow off after 60 days).

usage: build_manifest.py --repo OWNER/NAME --state telangana --name Telangana --tag state-telangana-YYYY.MM
                         --out out --districts districts.geojson [--prev manifest.json] [--bus FILE] [--osm-date D]
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from common import asset, load_json, slug  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--state', required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--tag', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--districts', required=True)
    ap.add_argument('--prev', default='manifest.json')
    ap.add_argument('--bus', default='')
    ap.add_argument('--bus-tag', default='')
    ap.add_argument('--osm-date', default='')
    ap.add_argument('--write', default='manifest.json')
    a = ap.parse_args()
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    m = load_json(a.prev, {}) or {}
    m.update({'schema': 1, 'repo': a.repo, 'checked': now,
              'about': "Offline data for misfitx's transit. Packs: ODbL 1.0, © OpenStreetMap contributors; bus timetable © TGSRTC / reclaim.city (ODbL 1.0)."})
    st = m.setdefault('states', {}).setdefault(a.state, {})
    st['name'] = a.name
    dl = lambda tag: f'https://github.com/{a.repo}/releases/download/{tag}/'

    if a.bus:
        bus = asset(a.bus)
        meta = {}
        import gzip
        with gzip.open(a.bus, 'rt', encoding='utf-8') as f:
            for line in f:
                if not line.startswith('M\t'):
                    break
                _, k, v = line.rstrip('\n').split('\t', 2)
                meta[k] = v
        tag = a.bus_tag or a.tag
        st['bus'] = {**bus, 'url': dl(tag) + bus['file'], 'built': meta.get('built', ''), 'source_rev': meta.get('source_rev', ''),
                     'trips': int(meta.get('trips', 0) or 0), 'version': meta.get('built', '') + '-' + meta.get('source_rev', '')}

    rj = load_json(os.path.join(a.out, 'routing.json'))
    sj = load_json(os.path.join(a.out, 'search.json'))
    mj = load_json(os.path.join(a.out, 'maps.json'))
    gj = load_json(a.districts, {'features': []})
    if rj and sj and mj:  # full build this run
        st['tag'] = a.tag
        st['built'] = now
        st['osm_date'] = a.osm_date
        st['routing_base'] = {k: rj['base'][k] for k in ('file', 'bytes', 'sha256', 'tiles')}
        st['routing_base']['url'] = dl(a.tag) + rj['base']['file']
        st['overview'] = mj['overview']
        st['map_source'] = mj['source']
        ds = []
        for f in gj['features']:
            n = f['properties']['name']
            r = rj['districts'].get(n)
            s = sj['districts'].get(n)
            mp = mj['districts'].get(n)
            if not (r and s and mp):
                print(f'skip {n}: missing a part', file=sys.stderr)
                continue
            ds.append({
                'id': slug(n), 'name': n, 'name_te': f['properties'].get('name_te', ''), 'bbox': mp['bbox'],
                'map': {'parts': mp['parts']},
                'routing': {'file': r['file'], 'bytes': r['bytes'], 'sha256': r['sha256'], 'tiles': r['tiles'], 'url': dl(a.tag) + r['file']},
                'search': {'file': s['file'], 'bytes': s['bytes'], 'sha256': s['sha256'], 'places': s['places'], 'url': dl(a.tag) + s['file']},
            })
        st['districts'] = ds
    with open(a.write, 'w') as f:
        json.dump(m, f, indent=1, ensure_ascii=False)
        f.write('\n')
    print(f"manifest: {a.state} tag={st.get('tag')} districts={len(st.get('districts', []))} bus={st.get('bus', {}).get('file')}")


if __name__ == '__main__':
    main()
