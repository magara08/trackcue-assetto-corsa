# Contributing

Bug reports, ideas and pull requests are welcome. For anything bigger than a small fix, please open an issue first, so nobody works on something that does not fit.

## Setup

You need [Python 3.14](https://www.python.org/downloads/). The game is not needed to run the tests.

Windows (PowerShell):

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

Linux:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

macOS: the ready-made `lupa` packages come without LuaJIT there, so the app tests do not run. Open a pull request and let GitHub run them.

The tests run the real app code in LuaJIT, with a small imitation of the game (`tests/mock.lua`) and made-up tracks (`tests/harness.py`). Please add one for every bug you fix. GitHub also runs [luacheck](https://github.com/lunarmodules/luacheck); if you have it, `luacheck apps` does the same.

`python tools/build.py` puts the zips in `dist/`. Notes for maintainers are in [dev-docs](dev-docs/README.md).

## Testing in the game

Copy the app folders from `apps/lua` to `apps/lua` in your Assetto Corsa folder, start a practice session and open the apps from the app bar. Errors end up in `Documents/Assetto Corsa/logs/custom_shaders_patch.log`.

Say in the pull request which CSP version, car and track you used.

## Design rules

- **The screen stays minimal.** Every element has to earn its place while driving at the limit.
- **No text to read while driving.** No sentences, tips or error messages: problems are shown in the settings window.
- **Your data stays on your PC.** No network access, telemetry or updater.
- **Never lose laps.** Files from earlier versions stay readable, and nothing is deleted without a copy.

## Code style

- Follow the code around your change. `.editorconfig` covers the basics: UTF-8, LF and two spaces in Lua.
- Comments explain why, not what.
- Code that runs every frame avoids creating tables and strings.
- Both apps carry the same `routes.lua`. Change both copies; a test compares them.
- Calls that are new to the apps have to exist in CSP 0.2.11 and may need a line in `tests/mock.lua` and `.luacheckrc`.
- Add a line to `CHANGELOG.md` when users will notice the change.

## What will not be accepted

- Coaching, scores, pop-ups or anything else that adds reading while driving.
- Network features.
- Track or route files, lap data, game assets, logos or screenshots of the game. Most belong to someone else.
- Rewrites without a change that users notice.

By contributing you agree that your work is published under the [MIT License](LICENSE).
