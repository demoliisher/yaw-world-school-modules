#!/usr/bin/env python3
"""Sign in and store session credentials for `update.py`. No command-line args.

Prompts for an account and password (hidden), solves the GeeTest slider if the
server demands one, and saves the session under `utils/.credentials/`. Up to
two accounts may be stored: they must belong to the same campus and have
different sexes; a second account of the same sex is discarded.
"""

from __future__ import annotations

import getpass
import sys

import protocol


def ask_sex() -> int:
    """Fallback when the account profile carries no usable sex (0)."""
    while True:
        value = input("Account sex not on profile — enter 1 (male) or 2 (female): ").strip()
        if value in ("1", "2"):
            return int(value)
        print("Please enter 1 or 2.")


def sign_one() -> dict | None:
    account = input("Account (phone number): ").strip()
    if not account:
        print("No account entered.")
        return None
    password = getpass.getpass("Password (not echoed): ")
    if not password:
        print("No password entered.")
        return None
    try:
        cred = protocol.sign_in(account, password)
    except protocol.ProtocolError as e:
        print(f"Sign-in failed: {e}")
        return None
    if cred["sex"] not in (1, 2):
        cred["sex"] = ask_sex()
    return cred


def main() -> int:
    print("Sports World sign-in — stores sessions for update.py")

    first = sign_one()
    if first is None:
        return 1
    print(f"Signed in: {first['account']}, campus {first['campusName']!r}, "
          f"sex {'male' if first['sex'] == 1 else 'female'}")
    stored = [first]

    answer = input("Sign in a second account? (y/N): ").strip().lower()
    if answer in ("y", "yes"):
        second = sign_one()
        if second is None:
            print("Second account skipped.")
        elif second["campusName"] != first["campusName"]:
            print("Second account belongs to a different campus — discarded "
                  "(both accounts must be from the same school).")
        elif second["sex"] == first["sex"]:
            print("Second account has the same sex as the first — only the "
                  "first account is kept.")
        else:
            stored.append(second)

    for cred in stored:
        path = protocol.save_credential(cred)
        print(f"  stored {path.name}: {cred['account']} "
              f"({'male' if cred['sex'] == 1 else 'female'})")
    print(f"Done. {len(stored)} credential file(s) in {protocol.CRED_DIR} "
          "(gitignored).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
