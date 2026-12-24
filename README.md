# DAW Commit

Version control for Ableton Live projects on Windows and macOS: commit,
history, branches, and merges of Live Sets setting by setting. A Python port of
[R3V](https://github.com/nonlabhq/r3v) that keeps R3V's on-disk format: R3V
and DAW Commit read and write the same `.r3v` folder.

Work in progress: the command line, the app and the VST3 plug-in are
built; teams (sharing projects) are next.

**New here, or not a programmer?** Read the [User Guide](docs/user-guide.md):
installing, adding the plug-in to a song, saving versions, going back,
branches and merging, in plain words.

## Use

In an Ableton project folder (the one with `Ableton Project Info`):

```sh
dcm init                          # start tracking this project
dcm status                        # what changed: files, and in sets tracks, devices, clips
dcm commit -m "added drums"       # commit a version
dcm log                           # versions, newest first
dcm log --file Song.als           # the versions that changed one file (through moves)
dcm show HEAD~1                   # what a version changed, file by file
dcm diff                          # what changed in each file
dcm check                         # sets, the Live that saved them, plugins, where samples are

dcm branch new chorus-idea        # try something on a branch (changes come along)
dcm switch main                   # back to main: changes on the branch are parked
dcm merge chorus-idea             # merge it in: sets merged setting by setting
dcm merge chorus-idea --strategy both   # keep both where you both changed a track
dcm undo HEAD~1                   # a new version taking back what one version changed
dcm goto HEAD~2                   # the project as it was two versions ago
dcm goto latest                   # and back
dcm keep -m "the old mix was better"   # (on an older version) make it the latest again
dcm backup HEAD~2                 # that version's set, saved in vc-backups/
dcm backup main --collect         # main's latest as a project of its own, samples copied in
dcm export HEAD~2                 # the same as backup --collect
```

## The app

```sh
dcm serve --open                  # the app in your browser (it prints its address)
```

Your projects, what changed in them (sets: tracks, devices, clips), a commit
box, the history (go back to a version, or back it up as a set), branches and
merges with a choice for each setting both sides changed.

## Inside Live: the plug-in

Install **DAW Commit** with its installer (`DAW Commit <version>.pkg`
on macOS, `DAW Commit Setup.exe` on Windows): it puts a VST3 plug-in in
the system's VST3 folder, with the engine inside it. No Python, no terminal.
The Mac installer is one file for Apple Silicon and Intel (macOS 11 or
later): a Universal plug-in with an engine for each chip.

In Live: Browser > Plug-Ins > DAW Commit, and drop it on any track (the
Main track is a good place). Audio passes through untouched. Open its window:
the first time it asks which project the set belongs to (it suggests the one
open in Live) and remembers it in the set; then it shows what changed since
your last version, a commit box, the history and branches. It starts the
engine itself and the engine stops on its own a while after Live closes.

Only the plug-in and the app's own page can use the engine. One engine runs
per user; it writes its port and a secret token to `engine.json` in the
app's settings folder (`~/Library/Application Support/DAW Commit`,
`%APPDATA%\DAW Commit`), readable by you alone, and answers its API only to
requests that carry the token (`X-DCM-Token`). The plug-in checks the engine
holds that token (`GET /api/hello`) before it shows its page, and gives the
page the token after `#` in its address. Other user accounts on the same
computer, and apps that can't read your files, can't use it.

Switching branches, going back to a version, merging, bringing back parked
changes and discarding work from the plug-in while Live runs: Live keeps the
open set in memory and would save it over the files, so after you confirm,
the engine moves Live to a blank set (Live asks whether to save unsaved
edits: Save keeps them, parked or brought along like any uncommitted change;
Cancel keeps the set, then press Stop), does it, and opens the set again.
Playback stops for those few seconds. Open the plug-in's window again to see
how it went. Live re-saves its internal ids even without edits; such a save
is put back rather than parked.

Live's VST3 system folders must be on (Preferences > Plug-Ins, the default).
The installers are unsigned for now: a downloaded one needs right-click >
Open on macOS, "Run anyway" on Windows.

Every command takes `--json` (one object on stdout, with R3V's fields and
error codes). Commands that rewrite files refuse while Live has one of the
project's sets open (`set_open_in_live`); on macOS telling which set is
open needs Accessibility permission for the terminal, otherwise any open
Live counts.

Branches are kept on this computer (`.r3v/branches`); R3V keeps them in a
team's storage, which DAW Commit doesn't connect to yet.

Backups saved with `dcm backup` go in the project's `vc-backups/` folder,
which DAW Commit leaves out of versions (as Live's `Backup/`); R3V itself
doesn't know that folder and would list its files as new.

## Development

```sh
git submodule update --init          # upstream/r3v: the Go original (spec + test oracle)
uv sync
uv run ruff check src tests          # lint
uv run mypy                          # type check (settings in pyproject.toml)
uv run pytest -n auto                # unit, golden and format tests
(cd upstream/r3v && go build -o ../../bin/r3v ./cmd/r3v) && uv run pytest -m oracle   # against Go R3V
```

The app's page is a Node project in `ui/` (Svelte, Vite, TypeScript):

```sh
cd ui && npm install
npm run dev        # with `dcm serve` running: live reload at http://localhost:5173/#t=<its token>
npm test && npm run check
npm run build      # into src/dawcommit/server/web (committed: dcm serve needs no Node)
```

The engine's server is FastAPI on Uvicorn (`src/dawcommit/server/`: `app.py`
the routes, `models.py` their JSON bodies, `runner.py` running it). With
`DCM_DEV=1`, `dcm serve` also serves the API's docs at `/api/docs` and its
schema at `/api/openapi.json` (behind the token, like the rest of `/api/`).

The plug-in is C++ in `plugin/` (Steinberg's VST3 SDK and CHOC's web view,
fetched by CMake):

```sh
uv run python scripts/build_engine.py                # the engine, frozen (PyInstaller)
uv run python scripts/build_engine.py --arch x86_64  # macOS: the Intel engine too (Rosetta)
cmake -S plugin -B build/plugin -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/plugin                           # -> build/plugin/VST3/Release/DAW Commit.vst3
ctest --test-dir build/plugin                        # unit tests + the SDK's validator
build/plugin/bin/Release/editorhost.app/Contents/MacOS/editorhost "build/plugin/VST3/Release/DAW Commit.vst3"
installer/macos/build_pkg.sh                         # -> dist/DAW Commit <version>.pkg
```

On a Mac the plug-in is built Universal (arm64 and x86_64) and the bundle
carries `engine/arm64/` and `engine/x86_64/`; the plug-in runs the one for
the Mac's chip. The installer needs both. For a quicker one-chip build, pass
`-DCMAKE_OSX_ARCHITECTURES=arm64` and build only that engine.

`tests/golden/formats.json` is generated by the Go original
(`cd upstream/r3v && go run ./tools/pyport`); never edit it by hand.

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
