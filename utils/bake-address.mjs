#!/usr/bin/env node
// Bake `meta.address` — the campus's address string as the official client would write it —
// into one or more mod files.
//
//   node utils/bake-address.mjs                      # print for every collected/*.json
//   node utils/bake-address.mjs collected/xx.json    # print for one file
//   … add --write to splice the value into the file's meta
//
// **The source of truth is the official client, not a geocoder.** A school's mod author opens
// the official 运动世界 app's records page (运动世界校园版 → 我的 → 运动记录 → one record's
// detail) for a run that person actually completed there, reads the address shown verbatim, and
// bakes exactly that string. That is how this campus's own value was found ("中山市" — city
// name only, no province prefix; the official server stores what its client shows and scores
// runs against it unchanged). A geocoder answer can differ in spelling or level (districts,
// provinces, full paths); the server record is the format that has already been accepted.
//
// This script therefore only *assists*: it prints the fence centroid and the reverse-geocode
// segments as a cross-check hint (Amap first with `AMAP_WEB_KEY`, Nominatim keyless), then the
// splice block — but the author should take the **string** from the records page when one is
// available, and only fall back to the geocoder's city segment when it is not.
//
// The contract (README.md, "meta.address"): `meta.address` is one **string**, verbatim from the
// official records page — usually the prefecture-city name ("中山市"), possibly "北京市" for a
// Beijing campus (the client shows what its own geocoder produced; copy it, level included, or
// the lack of one). It is a campus-level constant: the upload's `address` field rides the mod.
//
// Why a targeted splice instead of a JSON round-trip: policy objects are the server's
// `runRuleModel` **verbatim** — `JSON.stringify` would rewrite `10.0` to `10` and silently break
// that contract. The splice touches only the `meta.address` line; every other byte of the file
// survives unchanged.
//
// No dependencies: Node ≥ 18, global fetch.

import { readFileSync, writeFileSync } from "node:fs";
import { readdirSync } from "node:fs";

const WRITE = process.argv.includes("--write");
const paths = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const targets = paths.length ? paths : readdirSync("collected").map((f) => `collected/${f}`);

const AMAP_KEY = process.env.AMAP_WEB_KEY ?? "";

for (const path of targets) {
  console.log(`== ${path} ==`);
  const text = readFileSync(path, "utf8");
  const mod = JSON.parse(text);

  // The file does not name its campus; the file name's hash prefix is the only
  // name→file binding, and the tools derive it from the session. Shape sanity
  // only: the base name must be seven hex characters.
  if (!/^[0-9a-f]{7}\.json$/.test(path.split("/").pop() ?? "")) {
    console.log("  !! file name is not a 7-hex-char hash prefix — wrong place for a mod file");
    continue;
  }

  if (mod.meta.address !== undefined && typeof mod.meta.address !== "string") {
    console.log(`  !! meta.address is not a string (${JSON.stringify(mod.meta.address)}) — the contract changed 2026-12-08; fix by hand`);
    continue;
  }

  // Cross-check hint only: the geocoder's city segment, from the fence centroid (mean of the
  // ring vertices, GCJ-02). The records page, when reachable, outranks this.
  const points = mod.fence.points;
  const lat = points.reduce((s, p) => s + p[0], 0) / points.length;
  const lng = points.reduce((s, p) => s + p[1], 0) / points.length;
  console.log(`  fence centroid (GCJ-02): ${lat.toFixed(6)}, ${lng.toFixed(6)}`);

  let segments = null;
  if (AMAP_KEY) {
    segments = await amap(AMAP_KEY, lat, lng);
  } else {
    console.log("  (no AMAP_WEB_KEY in the environment — falling back to Nominatim)");
    segments = await nominatim(lat, lng);
  }
  const hint = segments?.city || null;
  if (hint) {
    console.log(`  geocoder hint (city segment): ${JSON.stringify(hint)}`);
  } else {
    console.log("  !! every source failed; no hint — take the string from the official records page");
  }

  // The value: what the author read off the records page, or (no page access) the geocoder's
  // city segment as the best available approximation.
  const value = mod.meta.address ?? hint;
  if (!value) {
    console.log("  !! nothing to paste — read a record's address in the official app first");
    continue;
  }
  if (mod.meta.address !== undefined) {
    console.log(`  meta.address already baked: ${JSON.stringify(value)} (splice skipped)`);
    continue;
  }
  console.log(`  paste into meta (take the records page's wording over this hint when they differ):\n    "address": ${JSON.stringify(value)},`);

  if (!WRITE) continue;
  const anchor = text.match(/^(\s*"updatedAt": "[^"]*",)$/m);
  if (!anchor || text.split(anchor[1]).length !== 2) {
    console.log("  !! could not find a unique updatedAt line to splice after");
    continue;
  }
  const spliced = text.replace(anchor[1], `${anchor[1]}\n    "address": ${JSON.stringify(value)},`);
  writeFileSync(path, spliced);
  console.log("  written (targeted splice; the rest of the file is byte-identical)");
}

async function amap(key, lat, lng) {
  const url =
    `https://restapi.amap.com/v3/geocode/regeo?key=${encodeURIComponent(key)}` +
    `&location=${lng.toFixed(6)},${lat.toFixed(6)}`; // Amap wants lng first — the one ordering trap.
  let answer;
  try {
    answer = await (await fetch(url)).json();
  } catch (cause) {
    console.log(`  !! amap unreachable: ${cause.cause?.code ?? cause.message}`);
    return null;
  }
  if (answer.status !== "1") {
    console.log(`  !! amap: ${answer.info ?? "no info"}`);
    return null;
  }
  const c = answer.regeocode.addressComponent;
  return {
    city: typeof c.city === "string" ? c.city : "",
  };
}

async function nominatim(lat, lng) {
  const url =
    `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${lat.toFixed(6)}` +
    `&lon=${lng.toFixed(6)}&accept-language=zh-CN`;
  let answer;
  try {
    answer = await (
      await fetch(url, {
        headers: {
          // Nominatim refuses an anonymous User-Agent; name the tool and a contact.
          "User-Agent": "yaw-world-school-modules utils/bake-address (contact: repo owners)",
        },
      })
    ).json();
  } catch (cause) {
    console.log(`  !! nominatim unreachable: ${cause.cause?.code ?? cause.message}`);
    return null;
  }
  if (!answer.address) {
    console.log(`  !! nominatim: ${answer.error ?? "no address"}`);
    return null;
  }
  const a = answer.address;
  return {
    city: a.city ?? a.municipality ?? a.town ?? "",
  };
}
