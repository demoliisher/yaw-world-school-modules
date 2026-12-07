#!/usr/bin/env node
// Bake `meta.address` — the campus's administrative segments — into one or more mod files.
//
//   node utils/bake-address.mjs                      # print for every collected/*.json
//   node utils/bake-address.mjs collected/xx.json    # print for one file
//   … add --write to splice the block into the file's meta
//
// Segments come from one reverse geocode of the fence centroid (mean of the fence vertices,
// already GCJ-02 — the same datum Amap wants). Amap first (`AMAP_WEB_KEY` in the environment,
// the same Web-service key the Android client's `AMAP_WEB_KEY` build config carries); Nominatim
// as the keyless fallback. The script **prints**, it does not invent: the author reads the
// segments against the contract in README.md before splicing.
//
// The contract (README.md, "meta.address"): the three segments name administrative divisions at
// province / prefecture-city / county level, **verbatim from the geocoder** — except that a level
// with no administrative unit is the empty string. A 直筒子市 (中山、东莞: prefecture cities with
// no county-level division) therefore records `district: ""`, never a town or street name. If the
// geocoder answers the city name again in `district` or a street, the author blanks it.
//
// Why a targeted splice instead of a JSON round-trip: policy objects are the server's
// `runRuleModel` **verbatim** — `JSON.stringify` would rewrite `10.0` to `10` and silently break
// that contract. The splice touches only the `meta.address` block; every other byte of the file
// survives unchanged. (The file name check below still guards which file you are editing.)
//
// No dependencies: Node ≥ 18, global fetch.

import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { readdirSync } from "node:fs";

const WRITE = process.argv.includes("--write");
const paths = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const targets = paths.length ? paths : readdirSync("collected").map((f) => `collected/${f}`);

const AMAP_KEY = process.env.AMAP_WEB_KEY ?? "";

for (const path of targets) {
  console.log(`== ${path} ==`);
  const text = readFileSync(path, "utf8");
  const mod = JSON.parse(text);

  // The file name must be the sha256 prefix of meta.school (README layout contract).
  const expect = createHash("sha256").update(mod.meta.school, "utf8").digest("hex").slice(0, 7);
  if (!path.endsWith(`${expect}.json`)) {
    console.log(`  !! file name does not match sha256("${mod.meta.school}").slice(0,7) = ${expect}`);
    continue;
  }

  // Fence centroid: the mean of the ring vertices. GCJ-02 in, GCJ-02 out.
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
  if (!segments) {
    console.log("  !! every source failed; nothing to paste");
    continue;
  }
  console.log(`  raw: province=${JSON.stringify(segments.province)} city=${JSON.stringify(segments.city)} district=${JSON.stringify(segments.district)}`);

  const block = `    "address": { "province": ${JSON.stringify(segments.province)}, "city": ${JSON.stringify(segments.city)}, "district": ${JSON.stringify(segments.district)} },`;
  console.log(`  paste into meta:\n${block}`);

  if (!WRITE) continue;
  if (/"address"/.test(text.slice(0, text.indexOf('"authors"')))) {
    console.log("  !! meta.address already present — edit it by hand, this script only inserts");
    continue;
  }
  const anchor = text.match(/^(\s*"updatedAt": "[^"]*",)$/m);
  if (!anchor || text.split(anchor[1]).length !== 2) {
    console.log("  !! could not find a unique updatedAt line to splice after");
    continue;
  }
  const spliced = text.replace(anchor[1], `${anchor[1]}\n${block}`);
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
    province: typeof c.province === "string" ? c.province : "",
    city: typeof c.city === "string" ? c.city : "",
    district: typeof c.district === "string" ? c.district : "",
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
    province: a.state ?? a.region ?? "",
    city: a.city ?? a.municipality ?? a.town ?? "",
    district: a.county ?? "", // 直筒子市 has no county level: stays ""
  };
}
