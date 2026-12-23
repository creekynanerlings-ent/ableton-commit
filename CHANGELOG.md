# Changelog

Newest first.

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
