#!/usr/bin/env python3
"""Update a school mod from stored sessions. No command-line args.

Checks the credentials saved by login.py, then pulls the live `runRuleModel`
and geofence and writes `collected/<hash7>.json`. Both sex slots must be
pullable (campus-level fields are cross-checked between them). On an update,
`roads`, `meta.authors` and `semesterWindows` are kept; `updatedAt` advances
only when policy or fence changed.
"""

from __future__ import annotations

import json
import sys

import protocol


def ask_int(prompt: str, default: int | None = None) -> int | None:
    value = input(prompt).strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        raise protocol.ProtocolError(f"expected an integer, got {value!r}")


def collect_valid_credentials() -> list[dict]:
    creds = protocol.load_credentials()
    if not creds:
        print(f"No credentials in {protocol.CRED_DIR}. Run login.py first.")
        return []
    valid = []
    for cred in creds:
        who = f"{cred.get('account', '?')} ({'male' if cred.get('sex') == 1 else 'female'})"
        if protocol.credential_is_valid(cred):
            print(f"  ok      {who}")
            valid.append(cred)
        else:
            print(f"  expired {who} — run login.py again to refresh")
    if not valid:
        print("No valid credential left. Re-run login.py.")
    return valid


def main() -> int:
    print("School mod update — using credentials from utils/.credentials")
    try:
        creds = collect_valid_credentials()
        if not creds:
            return 1

        schools = {c.get("campusName") for c in creds}
        if len(schools) != 1:
            raise protocol.ProtocolError(
                f"stored credentials span different campuses ({sorted(schools)}); "
                "re-run login.py with accounts from one campus")
        school = next(iter(schools))
        if not school:
            raise protocol.ProtocolError("stored credentials carry no campusName")

        run_mode = ask_int("Run mode (Enter = 1 scored): ", 1)
        fence_id = ask_int("Fence id (Enter = auto, give one if several): ", None)

        clients = [(cred, protocol.client_from_credential(cred)) for cred in creds]
        rules_by_sex: dict[int, dict] = {}
        for cred, client in clients:
            slot = protocol.policy_slot_index(cred["sex"])
            if slot in rules_by_sex:
                continue
            print(f"Fetching runModePolicy for slot {slot} ("
                  f"{'female' if slot == 0 else 'male'}) ...")
            rules_by_sex[slot] = client.fetch_run_rule_model(run_mode)

        print("Fetching geofence ...")
        fence = clients[0][1].fetch_fence(fence_id)

        target = protocol.DEFAULT_OUT / f"{protocol.hash7(school)}.json"
        existing = None
        if target.exists():
            try:
                existing = json.loads(target.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as e:
                raise protocol.ProtocolError(f"cannot read {target}: {e}") from e

        # Both slots are required: campus-level fields are cross-checked across
        # them, so one gender's account alone cannot refresh the policy.
        missing = [slot for slot in (0, 1) if slot not in rules_by_sex]
        if missing:
            raise protocol.ProtocolError(
                f"no live pull for sex slot(s) {missing} — log in with an "
                "account of that sex (login.py) before updating")

        # runModePolicy carries no semester span; the published mod's
        # semesterWindows ride forward in merge_update.
        policy = protocol.build_policy(rules_by_sex, semester=None)
        fresh = protocol.fresh_mod(school, policy, fence)

        # The same diff engine check.py reports to the user, surfaced here so
        # an update says exactly which field moved, not just "changed".
        diff = protocol.diff_against_mod(
            {"policy": rules_by_sex, "fence": fence}, existing)
        if diff["changed"] and not diff["isNewMod"]:
            print("changes against the published mod:")
            for change in diff["policy"]:
                key = change["key"].removeprefix("policy.")
                print(f"  ~ {key}: {change['old']!r} -> {change['new']!r}")
            if diff["fence"]["pointsChanged"]:
                print(f"  ~ fence: id {diff['fence']['idChanged']}, "
                      "point coordinates/count changed")

        mod, changed = protocol.merge_update(existing, fresh)

        protocol.DEFAULT_OUT.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            json.dump(mod, f, ensure_ascii=False, indent=2)
            f.write("\n")

        print()
        print(f"wrote {target}")
        print(f"  campus      : {school}  (hash prefix {protocol.hash7(school)}; "
              "the name is not written into the file)")
        print(f"  fence       : id {fence['id']}, {len(fence['points'])} points "
              "(refreshed)")
        print("  distanceBandBySex: " + " / ".join(
            f"[{band[0]}, {band[1]}]" for band in policy["distanceBandBySex"]))
        if existing is None:
            print("  mode        : new mod — roads/authors left empty")
        elif changed:
            print("  mode        : updated — updatedAt set to today")
        else:
            print("  mode        : unchanged — updatedAt kept as "
                  f"{mod['meta']['updatedAt']}")
        print("  roads/authors: kept as-is" if existing else
              "  roads/authors: empty — fill in before a PR")
        return 0
    except protocol.ProtocolError as e:
        print(f"error: {e}")
        if "outside the school's valid run window" in str(e):
            print("runModePolicy only answers inside the school's validTime "
                  "(e.g. daytime).")
        return 1


if __name__ == "__main__":
    sys.exit(main())
