# yaw-world-school-modules

Community-published **school mods** for [Yaw World](https://github.com/demoliisher/yaw-world-protocol):
one JSON file per campus. Most of it snapshots what the server only tells you while it is
reachable — the scoring rules (`runModePolicy`, per gender) and the geofence; the live server is
always their authority, and the snapshot is consulted when the server refuses (outside
`validTime`, offline, rate-limited). The **campus road network** is the exception: it is the mod's
own original content, contributed per school, feeding the navigation and run-simulation
algorithms being built into yaw-world-protocol.

## Layout

```
collected/<hash7>.json    one mod per campus (see below)
manifest.json             the index — maintained by the repository owner only
```

- `<hash7>` = the first 7 hex characters of SHA-256 (lowercase) of the campus name, **verbatim** —
  the server's spelling exactly as it appears in the session: spaces, punctuation and case
  untouched (case is irrelevant for Chinese school names anyway). No folding, no normalization.
  The file name must equal that prefix; a mismatching file is rejected. **The campus name itself
  never enters the file** — clients and the utils compute the name→hash binding from the session;
  the file is addressed by its hash alone. Seven hex chars = 28 bits: fine for a community-scale
  collection, and a collision means two campuses' mod files claim one name — the contributor names
  the campus in the PR conversation and the reviewer recomputes the hash.
- `manifest.json` maps each hash prefix to the refs its file has been changed in:
  `{"<hash7>": ["<ref1>", "<ref2>"], …}`. The **last ref serves the default**, earlier refs are
  the mod's history; the list length is the version number, and a client may pin any listed ref
  to read that version's file. Clients locate a mod as
  `https://testingcf.jsdelivr.net/gh/demoliisher/yaw-world-school-modules@<ref>/collected/<hash7>.json`.
  The manifest is maintained by the repository owner only: after merging a PR, the owner appends
  the PR's merge ref (or creates the entry), pushes, and runs `utils/purge.py` — jsDelivr serves
  the `@main` manifest from an edge cache for up to 12 hours, and clients cannot see a new ref
  until it is purged. The **`testingcf` domain is the contract** (jsDelivr's Cloudflare-only
  variant): the default `cdn` domain also routes mainland-China traffic to an edge provider the
  purge cannot reach, and clients there keep reading a stale manifest for hours.

## Mod file shape

```json
{
  "meta": {
    "updatedAt": "2026-12-03",
    "address": "…as the official records page shows it…",
    "authors": [{ "name": "…", "contact": "email or null", "role": "creator" }]
  },
  "policy": {
    "paceBand": [2.17, 10.0],
    "cadenceBand": [60, 300],
    "distanceBandBySex": [[1000, 5000.0], [1500, 8000.0]],
    "minRunSeconds": 360,
    "maxPauseSeconds": 900,
    "segmentSeconds": 30,
    "timeWindows": [["06:00:00", "21:00:00"]],
    "semesterWindows": [["2026-09-15", "2026-12-27"]],
    "unqualifiedRate": 30,
    "intervalStepModel": 0,
    "speedStandard": 900,
    "runMode": 1,
    "allowOutsideFence": false
  },
  "fence": { "id": 1421, "points": [[lat, lng], "… GCJ-02"] },
  "roads": { "type": "FeatureCollection", "features": ["… GCJ-02, bare: type + features only"] }
}
```

- There is **no schema/version field in the file**: a mod's version is its manifest entry's ref
  list (the list length), and the field set is pinned by this document. A breaking change to the
  shape would be announced by the owner declaring which refs carry the new shape — no per-file
  number to maintain.

- `policy` is the campus rule set **as the consumers read it** — one object, not a per-sex copy.
  Its values come from the live `POST api/v70103/runModePolicy` (`runMode=1`)
  `runRuleModel`, but the keys speak the consumer's vocabulary, not the server's; the two sexes
  share every campus-level value (the updater cross-checks them between the two slots), so the
  only per-sex data is `distanceBandBySex`. Array fields are positional; the positions are:

  | key | carries | source field |
  | --- | --- | --- |
  | `paceBand` | pace `[fastest, slowest]` in min/km (ascending **by number** — the fastest pace is the smallest number) | `speedTop`, `speedBottom` |
  | `cadenceBand` | cadence `[floor, ceiling]` in steps/minute | `stepBottom`, `stepTop` |
  | `distanceBandBySex` | `[start threshold, daily cap]` in metres, **indexed by the server's `sex` value** (0 female, 1 male) | `minDistance`, `dayGoal` |
  | `minRunSeconds` | shortest scored run, seconds | `minRunTime` |
  | `maxPauseSeconds` | longest single pause inside one run session, seconds (beyond it the session settles what it has recorded) | `runningPauseTime` |
  | `segmentSeconds` | analysis-segment length, seconds | `timeInterval` |
  | `timeWindows` | scored-run clock windows, each `["HH:mm:ss", "HH:mm:ss"]` | `validTime` |
  | `semesterWindows` | scored-run season spans, each `["YYYY-MM-DD", "YYYY-MM-DD"]`; **newest first** — consumers read `[0]`, older entries stay as history | the mod's own `validDate` (the server never sends a semester span) |
  | `unqualifiedRate` | unqualified-segment percent threshold for `useMobilityTools` | `unqualifiedRate` |
  | `intervalStepModel` | which segment states count as unqualified (`0` regular / `1` narrowed) | `intervalStepModel` |
  | `speedStandard` | the exemption line applied when `intervalStepModel` is 1 | `speedStandard` |
  | `runMode` | `1` sequential / `0` random checkpoints | `sequenceRule` |
  | `allowOutsideFence` | whether the campus lets the runner leave the geofence | `freedomElectronicFence` (0/1 → boolean) |

  Every interval is `["lower bound", "upper bound"]` ascending along its own axis (for
  `paceBand`, along the min/km number line). `policy` is not a verbatim `runRuleModel` snapshot:
  the server object carries more fields than this view, and `utils/protocol.py` folds what the
  consumers read into the shape above.

- `meta` is deliberately minimal: `updatedAt` is the only timestamp an app reads and shows;
  versions and provenance live in git (a PR per update, its ref appended to the manifest entry).
- `meta.address` is the campus's address **as one string, verbatim from the official client's
  records page**: open 运动世界校园版 → 我的 → 运动记录 → any record of a run completed there,
  and copy the address it shows — usually the prefecture-city name ("中山市"), possibly a
  district or a full path for another city; whatever the page shows is what the server accepts,
  because it is exactly what the official client uploaded for a scored run. Do not derive the
  string from a map service: a geocoder's answer can differ in spelling or level from what the
  official client writes, and the record page is the ground truth. (`utils/bake-address.mjs`
  prints a geocoder hint as a cross-check only.) Why it is in the mod at all: the upload's
  `address` field was the runner's position reverse-geocoded in the official client, but a
  campus run's answer is the campus's own address — more constant than the mod's `policy` or
  `fence` — so it rides the mod and the client reads it instead of geocoding per run.
- `authors[].role` is `creator` (the mod's origin maintainer) or `contributor`. Questions about
  one mod go to its listed authors by email; a change to an existing mod is a PR that edits that
  file and adds the editor as a `contributor` author.
- Rule history lives in git: pin an earlier ref from the manifest entry and read that commit's
  file.
- `fence` is the run geofence (`api/v1/getGeoFenceForRun`, GCJ-02, latitude first).
- `roads` is **original mod content, not a server snapshot** — the campus road network feeding
  yaw-world-protocol's navigation and run-simulation algorithms. It is embedded as a bare GeoJSON
  `FeatureCollection` — **only `type` and `features`, no root-level metadata** (no
  `name`/`datum`/`source` keys). Road centerlines are LineStrings, rings and plazas are Polygons
  with `traverse: ring|area`, gate-side stretches are flagged `random_exclude`.
- `roads` properties are read by name; anything not listed here is ignored. Besides `desc`,
  `traverse`, `run_direction`, `random_exclude` and the `crossing` marks, a feature may carry an
  optional **`speed_factor`** — the running-simulator's pace multiplier for places where runners
  go faster than the road default (a rubber track, a smooth promenade):
  - Accepted on Polygons (`traverse: "area"` covers the interior; `traverse: "ring"` covers a
    ±5 m band along the ring) and LineStrings (±5 m band along the line). Points ignore it.
  - A number in **[1.0, 3.0]**; 1.0 is the road default, so the field only ever speeds runners
    up. Where zones overlap, the fastest factor wins. Omitting it (or writing a non-number)
    means 1.0 everywhere; a value outside the range is refused by the simulator, not clamped.
  - Set it only where you are confident runners genuinely run faster there; the value shapes
    the simulated record's pace profile on this campus.
- **All coordinates are GCJ-02.** GeoJSON axis order (`[lon, lat]`) inside `roads`, `[lat, lng]`
  inside `fence` — matching the client's `GeoPoint` (latitude first) and GeoJSON (longitude
  first) respectively.

## License

The whole repository is [CC-BY-SA-4.0](LICENSE); there is no per-mod license field.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: PRs add a mod file under `collected/`, and
that is all — the manifest is maintained by the repository owner.
