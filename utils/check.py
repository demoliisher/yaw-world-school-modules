#!/usr/bin/env python3
"""Check a school mod against the live server. No command-line args.

Pulls the same data `update.py` would (`runRuleModel` for both sex slots + the
geofence) but writes nothing: it prints a field-level diff between the live
values and the published mod. Intended both as a user-facing "has the school
changed its rules?" check and as the algorithm prototype for the ywa in-app
checker. Exit code 0 = unchanged, 3 = changes found, 1 = could not check.
"""

from __future__ import annotations

import json
import sys

import protocol


def describe_change(change: dict) -> str:
    key = change["key"].removeprefix("policy.")
    old, new = change["old"], change["new"]
    if old is None:
        return f"  + {key}: added {new!r}"
    if new is None:
        return f"  - {key}: removed (was {old!r})"
    return f"  ~ {key}: {old!r} -> {new!r}"


def report(diff: dict) -> None:
    if diff["isNewMod"]:
        print("no published mod for this campus yet — everything would be new:")
        for change in diff["policy"]:
            print(describe_change(change))
        return
    if not diff["changed"]:
        print("unchanged: the published mod matches the live server "
              "(semesterWindows never comes from the live side).")
        return
    print("the live server differs from the published mod:")
    for change in diff["policy"]:
        print(describe_change(change))
    fence = diff["fence"]
    if fence["idChanged"]:
        print("  ~ fence.id changed")
    if fence["pointCountChanged"]:
        print("  ~ fence point count changed")
    if fence["pointsChanged"] and not fence["pointCountChanged"]:
        print("  ~ fence point coordinates changed")


def main() -> int:
    print("School mod check — using credentials from utils/.credentials")
    try:
        creds = [c for c in protocol.load_credentials() if protocol.credential_is_valid(c)]
        if not creds:
            print("No valid credential in .credentials — run login.py first.")
            return 1
        schools = {c.get("campusName") for c in creds}
        if len(schools) != 1:
            raise protocol.ProtocolError(
                f"stored credentials span different campuses ({sorted(schools)})")
        school = next(iter(schools))

        clients = [(cred, protocol.client_from_credential(cred)) for cred in creds]
        rules_by_sex: dict[int, dict] = {}
        for cred, client in clients:
            slot = protocol.policy_slot_index(cred["sex"])
            if slot not in rules_by_sex:
                rules_by_sex[slot] = client.fetch_run_rule_model(1)
        missing = [slot for slot in (0, 1) if slot not in rules_by_sex]
        if missing:
            raise protocol.ProtocolError(
                f"no live pull for sex slot(s) {missing} — both sexes' accounts "
                "are needed for the campus-level cross-check")

        fence = clients[0][1].fetch_fence(None)

        target = protocol.DEFAULT_OUT / f"{protocol.hash7(school)}.json"
        published = None
        if target.exists():
            published = json.loads(target.read_text(encoding="utf-8"))

        diff = protocol.diff_against_mod(
            {"policy": rules_by_sex, "fence": fence}, published)
        print()
        report(diff)
        return 3 if diff["changed"] else 0
    except protocol.ProtocolError as e:
        print(f"error: {e}")
        if "outside the school's valid run window" in str(e):
            print("runModePolicy only answers inside the school's validTime "
                  "(e.g. daytime).")
        return 1


if __name__ == "__main__":
    sys.exit(main())
