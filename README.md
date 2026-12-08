# misfitx-transit-data

Offline data for **misfitx's transit**, built by GitHub Actions and published as Releases. The app reads one file,
[`manifest.json`](manifest.json), straight from `raw.githubusercontent.com` (no GitHub API, so no rate limits),
then downloads what the user taps from the Release.

Round 3 covers **Telangana** only. Other states can be switched on later by adding `states/<id>/state.json` and a
matrix entry in the workflow; nothing in the app or the pack format is Telangana-specific.

## What gets published

One Release per state per month, `state-<state>-YYYY.MM` (one Release per state keeps us far under GitHub's
1,000-assets-per-release cap):

| Asset | What | Telangana size |
|---|---|---|
| `bus-YYYYMMDD.tsv.gz` | Whole TGSRTC timetable. The app downloads it the first time Buses opens | ~0.9 MB |
| `routing-base.tar.gz` | Valhalla road graph, hierarchy levels 0–1 (highways, arterials) for the whole state | see release |
| `routing-<district>.tar.gz` | Valhalla level-2 tiles (local roads) touching that district | ~5–22 MB each |
| `search-<district>.db.gz` | SQLite FTS5 place search (every named OSM place, POI and street) | ~0.1–1 MB each |

Map tiles are **not** hosted here: the app downloads them from [OpenFreeMap](https://openfreemap.org) per district,
inside OpenFreeMap's rules (≤ 3,000 tiles and ≤ 50 MB per download, ≤ 4 parallel requests, unique User-Agent, bigger
areas as separate downloads the user starts). `manifest.json` carries the plan: districts over the cap are split into
parts at full detail (Nalgonda, Bhadradri Kothagudem), and the state overview stops at zoom 11.
If OpenFreeMap ever says no to the app's use, the fallback is to build our own tiles with Planetiler
(OpenMapTiles schema, so the app's map style keeps working) and publish them here.

## How it's built

`.github/workflows/build.yml` runs every Sunday night (UTC) and on demand:

1. **Bus timetable** — pulls [reclaimchennai/tgsrtc](https://github.com/reclaimchennai/tgsrtc) (official TGSRTC GTFS
   from Open Data Telangana joined with services reclaim.city collected; ODbL + DbCL). Rebuilt only when that repo
   changed; the file is replaced whole.
2. **Monthly, or with "full"** — downloads the state extract from download.openstreetmap.fr, pulls district
   boundaries (admin level 5), then:
   - `build_maps.py` plans the OpenFreeMap downloads;
   - `build_routing.py` builds Valhalla tiles. **India drives on the left**, so `admins.sqlite` gets
     `drive_on_right = 0` before the tiles are built. Then it slices: base pack + per-district level-2 packs. The
     phone unpacks them into one folder and Valhalla combines them (Warangal → Secunderabad over 6 districts gives
     the same route as the whole-state build);
   - `check_routes.py` fails the build if left-hand traffic isn't set, a long car route breaks, or a walking route
     comes out longer than the driving route (walkers can use any road, on either side);
   - `build_search.py` builds one FTS5 file per district. Telugu combining signs (U+0C00–U+0C7F) count as token
     characters, every Telugu name also gets a Latin transliteration, and a phonetic column makes misspellings match
     (`secundrabad` → Secunderabad).
3. Uploads to the Release, rewrites `manifest.json` and commits it. Every run commits (the `checked` time changes),
   which also stops GitHub from switching the scheduled workflow off after 60 days without activity.

Downloads in the app always re-request the stable `…/releases/download/<tag>/<file>` URL when resuming (GitHub's
signed CDN link expires after ~5 minutes) and use `Range` + `If-Range` with the ETag.
If GitHub ever throttles downloads, the fallback mirror is Cloudflare R2 (same file names; only the URLs in
`manifest.json` change).

## First run

```sh
gh repo create siddhartha078/misfitx-transit-data --public --source . --push
gh workflow run build.yml -f full=true
gh run watch
```

The first full run takes roughly 20–40 minutes (Valhalla tiles are the slow part).

## Run it locally

```sh
pip install -r requirements.txt
curl -LO https://download.openstreetmap.fr/extracts/asia/india/telangana-latest.osm.pbf
python3 scripts/districts.py telangana-latest.osm.pbf work/districts.geojson
python3 scripts/build_maps.py work/districts.geojson out/maps.json
python3 scripts/build_routing.py telangana-latest.osm.pbf work/districts.geojson out --work work/valhalla
python3 scripts/check_routes.py work/valhalla
python3 scripts/build_search.py telangana-latest.osm.pbf work/districts.geojson out
git clone --depth 1 https://github.com/reclaimchennai/tgsrtc work/tgsrtc
python3 scripts/build_bus.py work/tgsrtc/data/tgsrtc-gtfs.zip out/bus-$(date +%Y%m%d).tsv.gz
```

## What is *not* here

The train timetable. The app's train data (Neo2308/indianrailways-gtfs) has no licence, so it is converted at build
time for the owner's own GitHub-release APKs only and never committed to this repo or the app repo.

## Licences

- Scripts in this repo: GPL-3.0 (see `LICENSE`).
- Published packs: **ODbL 1.0**. Map, routing and search data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
  Bus timetable © TGSRTC (Open Data Telangana) and [reclaim.city](https://maps.reclaim.city/tgsrtc/), ODbL 1.0 + DbCL.
- Map tiles shown in the app: © OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors.

misfitx's transit is an independent app, not affiliated with TGSRTC, Indian Railways or any government body.
