# utils

Developer tools for maintaining school mods; nothing here is published as a
mod file. No command-line arguments — every value is prompted for in the
terminal.

## Two scripts

1. **`login.py`** — sign in (account + hidden password prompts), solve the
   GeeTest slider when the server demands one, and save the session under
   `utils/.credentials/`. Up to two accounts: they must be from the same
   campus and of different sexes; a second account of the same sex is
   discarded. Session files are gitignored and never printed.
2. **`update.py`** — check every saved session against `user/info`, then pull
   the live `runRuleModel` and geofence and write the mod to
   `../collected/<hash7>.json` (`<hash7>` = SHA-256 of the server-spelled
   campus name, lower hex, first 7 chars).

```bash
cd utils
python -X utf8 login.py     # prompt for account/password, store sessions
python -X utf8 update.py    # prompt for runMode & fence id, write/update the mod
```

On a new mod, `roads` and `meta.authors` are empty (see
[CONTRIBUTING.md](../CONTRIBUTING.md) for what to add before a PR). On an
update, `roads`, `meta.authors` and each slot's `validDate` (the semester span,
which `runModePolicy` does not carry) are kept. `meta.updatedAt` advances only
when `policy` or `fence` actually changed; an unchanged run leaves the date
alone. A missing gender's policy slot is inherited from the existing mod, or
copied from the signed-in sex on a new file (with a notice) — log in with an
account of the other sex to fill it properly.

`protocol.py` holds the shared crypto/request/merge layer (pure Python stdlib;
the provenance is the verified 7.3.92 reference implementation). All JavaScript
lives in `assets/` (`geetest_solver.js`, the local `gt4.js` copy, and the
Node package files with their `node_modules`).

Notes:

- The server answers `runModePolicy` with error 11016 outside the school's
  valid run window (`validTime`, e.g. 06:00–21:00) — run `update.py` then.
- One account per sex is needed for a complete two-slot `policy`; the login
  step enforces same campus / different sexes for the two accounts.
- Logging in twice within an hour on the same account trips the single-device
  guard (error 10121); wait out the cooldown or sign out on the other device.

### Slider dependency (one-time)

The GeeTest slider in `login.py` shells out to `assets/geetest_solver.js`
(Node.js + headless Chromium):

```bash
cd assets
npm install playwright-core --no-save   # driver only, no browser download
npx playwright install chromium         # once, fetches the browser (~200 MB)
```

If `checkGeeUse` answers with a whitelisted session, the slider step is
skipped and neither Node nor a browser is needed. `assets/gt4.js` is the
unmodified GeeTest v4 SDK the solver page loads locally.
