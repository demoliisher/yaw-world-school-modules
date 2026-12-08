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

- `<hash7>` = the first 7 hex characters of SHA-256 (lowercase) of the mod's `meta.school` string,
  **verbatim** — the server's spelling exactly as it appears in the session: spaces, punctuation
  and case untouched (case is irrelevant for Chinese school names anyway). No folding, no
  normalization. The file name must equal that prefix; a mismatching file is rejected. Seven hex
  chars = 28 bits: fine for a community-scale collection, and a collision means two campuses'
  mod files claim one name — rejected at review, since every mod also carries its full `meta.school`
  string.
- `manifest.json` maps each hash prefix to the refs its file has been changed in:
  `{"<hash7>": ["<ref1>", "<ref2>"], …}`. The **last ref serves the default**, earlier refs are
  the mod's history; the list length is the version number, and a client may pin any listed ref
  to read that version's file. Clients locate a mod as
  `https://cdn.jsdelivr.net/gh/demoliisher/yaw-world-school-modules@<ref>/collected/<hash7>.json`.
  The manifest is maintained by the repository owner only: after merging a PR, the owner appends
  the PR's merge ref (or creates the entry).

## Mod file shape

```json
{
  "meta": {
    "school": "<school name as the server session spells it, e.g. the campus name>",
    "updatedAt": "2026-12-03",
    "address": "…as the official records page shows it…",
    "authors": [{ "name": "…", "contact": "email or null", "role": "creator" }]
  },
  "policy": [ { "…": "runRuleModel fields, sex 0" }, { "…": "same shape, sex 1" } ],
  "fence": { "id": 1421, "points": [[lat, lng], "… GCJ-02"] },
  "roads": { "type": "FeatureCollection", "features": ["… GCJ-02, bare: type + features only"] }
}
```

- There is **no schema/version field in the file**: a mod's version is its manifest entry's ref
  list (the list length), and the field set is pinned by this document. A breaking change to the
  shape would be announced by the owner declaring which refs carry the new shape — no per-file
  number to maintain.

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
- `policy` is a **two-element array indexed by the server's `sex` value** — index 0 carries the
  sex-0 (female) rule object, index 1 the sex-1 (male) one; each element is the server's
  `runRuleModel` verbatim (units: pace min/km, steps per 10 s), current values only. Rule
  history lives in git: pin an earlier ref from the manifest entry and read that commit's file.
- `fence` is the run geofence (`api/v1/getGeoFenceForRun`, GCJ-02, latitude first).
- `roads` is **original mod content, not a server snapshot** — the campus road network feeding
  yaw-world-protocol's navigation and run-simulation algorithms. It is embedded as a bare GeoJSON
  `FeatureCollection` — **only `type` and `features`, no root-level metadata** (no
  `name`/`datum`/`source` keys). Road centerlines are LineStrings, rings and plazas are Polygons
  with `traverse: ring|area`, gate-side stretches are flagged `random_exclude`.
- **All coordinates are GCJ-02.** GeoJSON axis order (`[lon, lat]`) inside `roads`, `[lat, lng]`
  inside `fence` — matching the client's `GeoPoint` (latitude first) and GeoJSON (longitude
  first) respectively.

## License

The whole repository is [CC-BY-SA-4.0](LICENSE); there is no per-mod license field.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: PRs add a mod file under `collected/`, and
that is all — the manifest is maintained by the repository owner.
