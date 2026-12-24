# Changelog

Newest first.

## 0.2.0 - 2026-12-23

DAW Commit now runs on Intel Macs too, and this release makes it safer to use and more careful with your project.

### For musicians
- **Intel Macs:** the Mac installer now works on Intel Macs as well as Apple Silicon ones (macOS 11 or later). It's one file for both. Before, it installed on an Intel Mac but DAW Commit never showed up in Live.
- **Saving while Live saves:** if you click Save version just as Live is saving your set, DAW Commit now waits for Live to finish, instead of failing with a confusing error.
- **Backups check for space first:** a backup now makes sure your disk has room before it starts, and says how much it needs, instead of stopping halfway.
- **Backups of Max for Live devices:** a backup with every sample collected now also points devices such as Convolution Reverb Pro at their own copies of their files, so the backup stands on its own.
- **A smoother plug-in window:** opening the window never makes Live wait while DAW Commit starts. You see the starting page at once, and it tells you if something's wrong.
- **Windows:** if your PC is missing Microsoft's WebView2, which the window needs, the plug-in now says so and gives you a button to get it, instead of showing a blank window. The installer offers it too.
- **Safer on a shared computer:** only the DAW Commit plug-in on your account can use its engine.

### Added
- Intel Mac support: a Universal plug-in carrying an engine for each chip, and `scripts/build_engine.py --arch`.
- A secret token for the engine's API, and an `/api/hello` check that the plug-in is talking to its own engine. One engine per user.
- `DCM_DEV=1` serves the API's docs at `/api/docs`, behind the token.

### Changed
- The engine's server is FastAPI on Uvicorn, with typed routes. The same paths and JSON as before.
- The plug-in starts its engine on a free port rather than always 8765.
- "Open" opens only Live Sets and folders, and "Add project" accepts only Live projects.
- The Mac installer is now 45 MB (it was 16 MB), because it carries two engines.

### Fixed
- A version saved while Live was writing a set could fail ("Compressed file ended before the end-of-stream marker was reached").
- Backups didn't check for free disk space, and didn't repoint Max for Live device files.
- The plug-in checked for its engine on Live's own thread, which could pause the window.
- The Mac plug-in's Info.plist was blank (no bundle id or version).

### Compatibility
- Reads and writes R3V 0.3.0 projects and versions (unchanged).

### Installing
Download **DAW Commit 0.2.0.pkg** (Mac, Apple Silicon or Intel, macOS 11 or later) or **DAW Commit 0.2.0 Setup.exe** (Windows) below, quit Live, and run it. It replaces 0.1.0 if you have it. The installers aren't signed yet:
- Mac: if it "can't be opened", click Done, then go to System Settings > Privacy & Security and click **Open Anyway** next to DAW Commit.
- Windows: if it says "Windows protected your PC", click **More info**, then **Run anyway**.

Then open Live, find DAW Commit under Plug-Ins in the browser, and drag it onto your Main track. The [user guide](https://github.com/creekynanerlings-ent/daw-commit/blob/main/docs/user-guide.md) walks you through it, with pictures.

## 0.1.0 - 2026-12-22

The first release of DAW Commit: version control for Ableton Live projects, as a plug-in on your Main track.

### For musicians
- Save versions of your song with a note ("faster chorus", "new bass"), and go back to any of them, samples included.
- Try ideas on a branch without touching the main song, then bring them back in with a merge. When both versions changed the same setting (say, the bass volume), you choose which one to keep, setting by setting.
- Take back what one version changed while keeping everything after it (Undo in History).
- Switch branches or go back in time while Live is open: the plug-in has Live close and reopen the set for you, and tells you which button to press when Live asks to save.
- Unsaved changes are parked when you switch and come back when you return.
- Back up a version as a set, or as a project of its own with every sample collected.
- A project check shows your sets, their plug-ins, and any missing samples.

### Added
- The `dcm` command line, the app (`dcm serve`) and the VST3 plug-in with its engine inside.
- Track-by-track and value-by-value merges of Live Sets; line-by-line merges of text files.
- `dcm undo`, `dcm keep`, `dcm backup [--collect]`, `dcm check`, `dcm verify`, `dcm log --file`.
- Installers for macOS (.pkg) and Windows (Setup.exe).

### Compatibility
- Reads and writes R3V 0.3.0 projects and versions; a project whose `.r3v.yaml` needs a newer R3V is refused.

### Installing
Download **DAW Commit 0.1.0.pkg** (Mac) or **DAW Commit 0.1.0 Setup.exe** (Windows) below, quit Live, and run it. The installers aren't signed yet:
- Mac: if it "can't be opened", click Done, then go to System Settings > Privacy & Security and click **Open Anyway** next to DAW Commit.
- Windows: if it says "Windows protected your PC", click **More info**, then **Run anyway**.

Then open Live, find DAW Commit under Plug-Ins in the browser, and drag it onto your Main track. The [user guide](https://github.com/creekynanerlings-ent/daw-commit/blob/main/docs/user-guide.md) walks you through it, with pictures.
