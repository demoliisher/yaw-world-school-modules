#!/usr/bin/env python3
"""Update a school mod from stored sessions. No command-line args.

Checks the credentials saved by login.py, then pulls the live `runRuleModel`
and geofence and writes `collected/<hash7>.json`. On an update, `roads`,
`meta.authors` and each slot's `validDate` are kept; `updatedAt` advances only
when policy or fence changed.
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
        policy: list[dict | None] = [None, None]
        for cred, client in clients:
            slot = protocol.policy_slot_index(cred["sex"])
            print(f"Fetching runModePolicy for slot {slot} ("
                  f"{'female' if slot == 0 else 'male'}) ...")
            policy[slot] = client.fetch_run_rule_model(run_mode)

        print("Fetching geofence ...")
        fence = clients[0][1].fetch_fence(fence_id)

        target = protocol.DEFAULT_OUT / f"{protocol.hash7(school)}.json"
        existing = None
        if target.exists():
            try:
                existing = json.loads(target.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as e:
                raise protocol.ProtocolError(f"cannot read {target}: {e}") from e

        # A missing gender's slot comes from the published mod when available;
        # a fresh file with one account copies that account's rule, with notice.
        if policy[0] is None and policy[1] is None:
            raise protocol.ProtocolError("no policy could be fetched")
        for slot in (0, 1):
            if policy[slot] is None:
                old = (existing or {}).get("policy", [None, None])[slot]
                if isinstance(old, dict) and old:
                    policy[slot] = old
                    print(f"  policy[{slot}] kept from the existing mod — "
                          "log in with the other sex to refresh it")
                else:
                    kept = next(p for p in policy if p is not None)
                    policy[slot] = kept
                    print(f"  policy[{slot}] copied from the signed-in sex — "
                          "log in with the other sex to replace it")

        # runModePolicy carries no semester span; keep the mod's `validDate`
        # instead of dropping it on every refresh.
        old_policy = (existing or {}).get("policy") or []
        for slot in (0, 1):
            old = old_policy[slot] if slot < len(old_policy) else None
            if (isinstance(old, dict) and old.get("validDate")
                    and policy[slot] is not None and "validDate" not in policy[slot]):
                policy[slot]["validDate"] = old["validDate"]

        fresh = protocol.fresh_mod(school, policy, fence)
        mod, changed = protocol.merge_update(existing, fresh, school)

        protocol.DEFAULT_OUT.mkdir(parents=True, exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            json.dump(mod, f, ensure_ascii=False, indent=2)
            f.write("\n")

        print()
        print(f"wrote {target}")
        print(f"  meta.school : {school}  (hash prefix {protocol.hash7(school)})")
        print(f"  fence       : id {fence['id']}, {len(fence['points'])} points "
              "(refreshed)")
        print(f"  policy[0/1] : " + " / ".join(
            f"dayGoal {p.get('dayGoal')}, minDistance {p.get('minDistance')}"
            for p in policy))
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
