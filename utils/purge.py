#!/usr/bin/env python3
"""Purge the jsDelivr CDN copy of manifest.json and verify the fresh copy.

The manifest lives under `@main`, so every update rewrites the same CDN URL and
jsDelivr serves its edge cache (up to 12 hours) unless purged. Mod files are
committed at immutable refs (`@<ref>`) and never need this.

Run it **after the manifest commit is on GitHub** — purging before the push
would just re-cache the old copy. The script reports, per manifest entry,
whether the CDN now serves the same ref list as the local manifest.json.
Exit code 0 = CDN fresh and matching, 1 = purge failed or CDN still stale.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

REPO = "demoliisher/yaw-world-school-modules"
MANIFEST_PATH = f"/gh/{REPO}@main/manifest.json"
PURGE_URL = "https://purge.jsdelivr.net" + MANIFEST_PATH
# The clients' domain (README layout contract): the Cloudflare-only jsDelivr
# variant, whose edge cache this purge does reach.
CDN_URL = "https://testingcf.jsdelivr.net" + MANIFEST_PATH
# The purge says "finished" before both providers have dropped the object.
SETTLE_SECONDS = 3


def get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "yaw-world-school-modules-utils"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def main() -> int:
    purge = json.loads(get(PURGE_URL))
    entry = purge.get("paths", {}).get(MANIFEST_PATH, {})
    providers = entry.get("providers", {})
    if not providers or entry.get("throttled"):
        print(f"purge did not clear the cache: {json.dumps(purge)}")
        return 1
    print(f"purged ({', '.join(k for k, v in providers.items() if v)})")

    time.sleep(SETTLE_SECONDS)
    served = json.loads(get(CDN_URL))
    local = json.loads((Path(__file__).resolve().parent.parent / "manifest.json")
                       .read_text(encoding="utf-8"))

    stale = False
    for hash7, refs in local.items():
        served_refs = served.get(hash7)
        if served_refs == refs:
            print(f"  {hash7}: CDN matches local ({len(refs)} refs)")
        else:
            print(f"  {hash7}: CDN stale — served {served_refs}, local {refs}")
            stale = True
    if stale:
        print("CDN still stale: is the manifest commit pushed to GitHub?")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
