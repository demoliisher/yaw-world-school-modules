# Contributing

Thanks for publishing a school mod. The workflow is deliberately narrow:

## What a PR may do

**Add exactly one new file: `collected/<hash7>.json`.** Nothing else.

- `<hash7>` = the first 7 hex characters of SHA-256 (lowercase) of your campus's name,
  **verbatim** — the server's spelling exactly as it appears in the session: spaces, punctuation
  and case untouched, no folding, no normalization. The file name must equal that prefix; a
  mismatching file is rejected without review. Seven hex chars are plenty for a community-scale
  collection; a collision (two campuses claiming one prefix) is resolved by naming the campus in
  the PR conversation, where the reviewer recomputes the hash. **The campus name itself never
  enters the file** — the file is addressed by its hash alone.
- One file per **campus** — the campus is the registration unit, so a school with several
  campuses publishes one mod per campus, each against the campus name exactly as the server
  session spells it (that name's SHA-256 prefix is what the file is named after; the name is not
  written into the file).
- Only `.json` suffixed files are accepted. No `schema` or version field in the file — a mod's
  version is its manifest ref list.

## What a PR must not do

- **Do not touch `manifest.json`.** The manifest maps each hash prefix to the refs its file has
  been changed in (`{"<hash7>": ["<ref1>", "<ref2>"], …}`); it is maintained by the repository
  owner only — after merging your PR the owner appends the merge ref (or creates the entry),
  pushes, then runs `utils/purge.py` (jsDelivr serves `@main` from an edge cache for up to 12
  hours; without the purge clients cannot see the new ref). A PR that edits the manifest is
  closed without review.
- Do not modify or delete other schools' files, the README, the LICENSE, or this document.

## How to build a mod

Capture the values from a logged-in session of your school:

| Field | Source | Notes |
| --- | --- | --- |
| `policy` | `POST api/v70103/runModePolicy` (`runMode=1`) | fold both slots' `runRuleModel` into the published object — the shape in the README's "Mod file shape". You need accounts of **both sexes** (the campus-level fields are cross-checked between the slots; the updater refuses one-sex runs). Run `utils/update.py`: it pulls, folds and validates. Current values only |
| `fence` | `POST api/v1/getGeoFenceForRun` | `id` + `points` as `[glat, glon]` pairs |
| `roads` | **your own campus road network — original content, not a server snapshot**; it feeds yaw-world-protocol's navigation and run-simulation algorithms | **Bare GeoJSON FeatureCollection — only `type` and `features`**, no root-level metadata keys (`name`/`datum`/`source` are not read and must be omitted). **All coordinates GCJ-02**: centerlines as LineStrings, rings and plazas as Polygons with `traverse: ring|area`, gate-side stretches flagged `random_exclude`. Optional per-feature `speed_factor` — see the README's "Roads properties" |
| `meta.authors` | you | `name` required; `contact` an **email address** (or `null` if you prefer not to publish one); `role` is `creator` for the mod's origin maintainer, `contributor` for later editors |

Validate before opening the PR: the file name equals the hash prefix of your campus's name (the
utils compute it from the session), fence
coordinates are inside your campus's GCJ-02 extent, and `policy` keeps the units pinned by the
README (pace min/km, cadence steps/minute, distances metres).

## Updating an existing mod

Questions about a mod go to its listed authors (`meta.authors[].contact`, email). To change an
existing mod: edit that one file, update its `meta.updatedAt`, and add yourself as an author
with `role: "contributor"` (keeping the existing authors) — then open the PR. All other rules
above apply unchanged: one file, no manifest edits (the owner appends your merge ref to the
mod's manifest entry after merging).

By opening a PR you agree your contribution is published under the repository-wide
[CC-BY-SA-4.0](LICENSE) — there is no per-mod license field to fill.
