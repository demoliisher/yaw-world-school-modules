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
   campus name, lower hex, first 7 chars). Prints a field-level change list
   before writing.
3. **`check.py`** — the same pull, but writes nothing: reports whether the
   published mod still matches the live server, one line per changed field
   (`~ key: old -> new`). Exit code 0 = unchanged, 3 = changes found, 1 =
   could not check. It is the algorithm prototype for the ywa in-app checker
   (`protocol.diff_against_mod` — raw server data in, a plain change report
   out; no writing, no mutation).
4. **`purge.py`** — owner only, after a manifest commit is pushed: purges the
   jsDelivr edge cache for `manifest.json` (up to 12 hours stale without it,
   which is why clients could not see new refs) and verifies the CDN copy
   against the local `manifest.json`. Exit code 0 = CDN fresh and matching.

```bash
cd utils
python -X utf8 login.py     # prompt for account/password, store sessions
python -X utf8 update.py    # prompt for runMode & fence id, write/update the mod
python -X utf8 check.py     # report the live-vs-published diff, write nothing
python -X utf8 purge.py     # owner, after pushing a manifest commit: purge + verify
```

On a new mod, `roads` and `meta.authors` are empty (see
[CONTRIBUTING.md](../CONTRIBUTING.md) for what to add before a PR). On an
update, `roads`, `meta.authors` and `semesterWindows` (the season span, which
`runModePolicy` does not carry) are kept. `meta.updatedAt` advances only when
`policy` or `fence` actually changed; an unchanged run leaves the date alone.
Both sex slots must be pullable — `update.py` refuses to run with only one
sex's account, because the two slots' campus-level fields are cross-checked
against each other before folding into the published policy object.

`protocol.py` holds the shared crypto/request/merge layer (pure Python stdlib;
the provenance is the verified 7.3.92 reference implementation). All JavaScript
lives in `assets/` (`geetest_solver.js`, the local `gt4.js` copy, and the
Node package files with their `node_modules`).

Notes:

- The server answers `runModePolicy` with error 11016 outside the school's
  valid run window (`validTime`, e.g. 06:00–21:00) — run `update.py` then.
- One account per sex is needed: both slots feed the policy fold and the
  cross-check; the login step enforces same campus / different sexes for the
  two accounts.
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
