# Ableton Commit: User Guide

Ableton Commit saves **versions** of your Live projects, so you can always go
back to how a song sounded yesterday, last week, or before you "fixed" the
drums. It runs as a plugin inside Ableton Live.

You don't need to know anything about programming to use it.

---

## Contents

1. [What it does](#what-it-does)
2. [What you need](#what-you-need)
3. [Install on a Mac](#install-on-a-mac)
4. [Install on Windows](#install-on-windows)
5. [Add it to your song](#add-it-to-your-song)
6. [Save a version](#save-a-version)
7. [Look back at old versions](#look-back-at-old-versions)
8. [Back up a version](#back-up-a-version)
9. [Take back one version (undo)](#take-back-one-version-undo)
10. [Try an idea without risking your song (branches)](#try-an-idea-without-risking-your-song-branches)
11. [Keep the idea (merge)](#keep-the-idea-merge)
12. [When Live closes and reopens your song](#when-live-closes-and-reopens-your-song)
13. [Problems and fixes](#problems-and-fixes)
14. [Remove Ableton Commit](#remove-ableton-commit)

---

## What it does

Think of it as a photo album for your song.

- **Save a version** whenever you like where the song is. Give it a short
  note, like "new bass line".
- **See what changed** since your last version, in music words: which tracks,
  instruments, effects and clips you changed, and things like the tempo.
- **Go back** to any older version, and come back to the newest one again.
- **Try ideas on the side** (called *branches*). Experiment freely; your main
  song stays safe. Keep the idea later if you like it.

Everything stays on your own computer, inside your project folder. Nothing is
uploaded anywhere.

> **Versions are not the same as Live's Save (⌘S / Ctrl+S).** Keep saving in
> Live as you always do. A *version* is an extra snapshot you choose to keep,
> with a note, that you can always return to.

---

## What you need

- **Ableton Live 12** (Intro, Standard or Suite). Live 11 should also work.
- A **Mac** (macOS 12 or newer) or a **Windows 10/11** PC.
- The installer file:
  - Mac: **Ableton Commit 0.1.0.pkg**
  - Windows: **Ableton Commit Setup.exe**

Your songs need to be saved as a **Live project**: a folder with your `.als`
file and a folder called **Ableton Project Info** inside it. Live makes this
folder for you the first time you save a song.

---

## Install on a Mac

1. **Quit Ableton Live** if it's open.
2. **Double-click** `Ableton Commit 0.1.0.pkg`.
3. If your Mac says the installer **"can't be opened"** or is from an
   **"unidentified developer"**, that's expected for now. Do this:
   1. Click **Done** (or **OK**) on the warning.
   2. Open **System Settings** → **Privacy & Security**.
   3. Scroll down. Next to the message about "Ableton Commit", click
      **Open Anyway**, and confirm.
4. Follow the installer: **Continue** → **Install**. Your Mac asks for your
   password; that's your normal Mac login password.
5. Click **Close** when it says the installation was successful.

That's it. There's nothing else to install.

---

## Install on Windows

1. **Close Ableton Live** if it's open.
2. **Double-click** `Ableton Commit Setup.exe`.
3. If Windows shows **"Windows protected your PC"**, click **More info**, then
   **Run anyway**. (This appears because the installer isn't signed yet.)
4. Click **Yes** if Windows asks whether to allow changes.
5. Click through the installer: **Next** → **Install** → **Finish**.

---

## Add it to your song

You do this once per song.

1. **Open Live** and open your song.
2. In Live's browser on the left, click **Plug-Ins**, and find
   **Ableton Commit**.
   - Don't see it? See [The plugin isn't in Live's list](#the-plugin-isnt-in-lives-list).
3. **Drag Ableton Commit onto the Main track** (the master track at the
   bottom right). Any track works, but Main is easy to find again.
   It doesn't change your sound at all.
4. Open the plugin's window: click the **wrench icon** on the plugin in the
   device area at the bottom of the screen.
5. The first time, it asks **"Which project is this?"**
   - Click **Use (your song's name)**. It suggests the song you have open.
   - Or click **Choose folder…** and pick your song's project folder.
6. It asks **"Start keeping versions of (your song)?"**. Click
   **Start tracking it**. Your song as it is right now becomes the first
   version.
7. **Save your song in Live** (⌘S on Mac, Ctrl+S on Windows), so the plugin
   remembers which project it belongs to.

From now on, whenever you open this song, the plugin is already set up.

---

## Save a version

Do this whenever you're happy with where the song is, or before you try
something risky.

1. **Save in Live first** (⌘S / Ctrl+S). The plugin only sees what Live has
   saved.
2. Open the plugin window (wrench icon) and go to the **Changes** tab.
   Within a few seconds it lists what changed since your last version. Click a
   file to see the details (for example "tempo: 120 → 124", or which tracks
   and devices changed).
3. Type a short note in **"What changed?"**, like *"new drum groove"*.
4. Press **Enter** (or click **Commit**).

Your version is saved. It's now in the **History** tab.

**Tip:** Short, clear notes make old versions easy to find later.
"Louder chorus, new hi-hats" beats "stuff".

### Saved with which Live?

Next to each changed song, Changes says which Live saved it last (for example
*saved with Live 12.4.17*). Handy when a friend's copy of Live is older than
yours.

### Throwing away changes

In the **Changes** tab you can **Discard** changes you don't want, to put the
song back as it was in your last version. Be careful: discarded changes that
were never saved as a version are gone.

---

## Look back at old versions

Open the **History** tab. It lists every version, newest at the top, with
your notes. **"You are here"** marks the version you're on.

The colored lines on the left are a **tree** of your branches: each branch has
its own color (main is purple), a line splits off where a branch started, and
joins back in where it was merged. Click **This branch** at the top to see
only the versions that led to where you are; **All branches** shows them all.
Clicking a version that started a branch, or a merge, says so under its name
("Started *faster chorus* from … on main", "Merged *faster chorus* into
main").

Click a version to see what it changed. Files you moved show as **moved**
(*Samples/kick.wav → Stems/kick.wav*), not as one deleted and one added.
Click **History of this file** next to any file to list every version that
added, changed, moved or deleted it; click one of those to jump to it. (The
**History** button next to a file in **Changes** does the same.)

Then you can:

- **Back up this version…**: saves that version as a Live Set you can open
  any time, without touching your song. See
  [Back up a version](#back-up-a-version).
- **Go to this version**: turns your song back into that version. (Live
  closes and reopens the song for a moment; see
  [below](#when-live-closes-and-reopens-your-song).)
  - Changes you hadn't saved as a version aren't lost: they're put aside
    (**parked**) and come back when you return.
- **Back to latest** (in the amber bar at the top while you're on an older
  version), or **Go to latest** on the newest version in **History**: takes
  you back to the newest version.

While you're on an older version, saving a version, merging, switching
branches and undo wait: the amber bar says so, with three ways on:

- **Back to latest**: back to the newest version.
- **Make this the latest**: you liked it better back then. It saves the old
  version (with anything you changed since) as a new version on top of the
  newest one. The versions in between stay in History, so nothing is lost.
  Your song stays open in Live.
- **Start a branch from here**: a new branch that begins at that old version,
  where you can save and merge.

---

## Back up a version

Click **Back up this version…** on a version in **History**, or **Back up…**
on a branch in **Branches** (for that branch's newest version). Ableton
Commit asks which kind of backup you want:

| | What you get | Where |
|---|---|---|
| **Just save the set** | One `.als` of that version. It uses your project's samples, so it's small. | Your project's **vc-backups** folder, named like *Song (main, 3f9c2a1b44, 2026-12-21).als* |
| **Save and collect all** | A whole project of its own with every sample copied in, like Live's **File → Collect All and Save**. Move it, share it, open it on another computer. | A new folder next to your project, like *Song (2026-12-21, 3f9c2a1b) Project* |

- **Save and collect all** says how much it copies first (for example
  "Copies 94 samples · about 3.7 GB"). A big copy takes a while, and into a
  folder Google Drive, Dropbox or iCloud syncs, all of it is uploaded too.
  It copies in the background: the dialog closes and a bar above the tabs
  shows how far it is. You can keep working, or even close the plugin's
  window: the bar is back when you open it again. **Stop** ends it and
  removes the half-made copy.
- Tick **Open it in Live afterwards** to open the backup straight away. Live
  closes the song you have open to do that; if it asks to save, choose
  **Save**.
- Your song and its versions don't change. The **vc-backups** folder is left
  out of versions, so backups never show up as changes.
- From the command line: `acm backup <version or branch>`, or add
  `--collect` for a project with all its samples.

---

## Take back one version (undo)

Changed something a few versions ago and want only **that** change gone,
keeping everything you did after it? Use **Undo this version**:

1. In **History**, click the version.
2. Click **Undo this version**. It shows what goes back.
3. Click **Undo it**. A new version is saved that takes back just what that
   version changed (in a song, only the settings it changed). Nothing is
   deleted: the old version is still in History, and you can undo the undo.

If a **later** version changed the same setting again, it asks for each one:

- **Keep current**: leave it as it is now.
- **Take back**: put it back to how it was before that version.

(Changes you hadn't saved as a version are kept. Like a merge, Live closes
and reopens the song for a moment.)

> **Go to this version** is different: it turns your *whole* song back into
> that old version. **Undo this version** takes back only what *one* version
> changed.

---

## Try an idea without risking your song (branches)

A **branch** is a separate path for your song. You can try a wild idea on a
branch, and your main song (called **main**) stays exactly as it was.

### Start a branch

1. Open the **Branches** tab.
2. Type a name, like *"faster chorus"*, and click **Start branch**.
3. Keep working in Live as usual and save versions. They go on the branch.

### Switch between branches

In the **Branches** tab, click **Switch** next to the branch you want.
Live closes and reopens the song, now showing that branch.

If you had changes you hadn't saved as a version, they're **parked**: put
aside on the branch you left, and they come back when you switch back to it.
You'll see them under **Parked changes** in the **Changes** tab, with
**Bring here** and **Discard** buttons.

---

## Keep the idea (merge)

Liked the idea? **Merge** brings it into your main song.

1. Switch to the branch you want to bring the idea **into** (usually
   **main**).
2. In the **Branches** tab, click **Merge into main** next to your idea's
   branch.
3. It shows which versions come in. Click **Merge**.
   Changes from both branches are combined, even on the same track: one
   branch can change a track's volume, an effect's settings or a plugin while
   the other changes something else on that track.
   Changes you hadn't saved as a version are kept and combined too.
4. Only if **both** branches changed the **same setting** differently (the
   same volume, the same effect knob, or the same plugin) does it ask. Each
   such setting gets one row, grouped by track, with a button for each branch
   showing its value, for example:

   | BASS › Mixer › Volume | **main** −16.3 dB | **faster chorus** −6.0 dB |
   |---|---|---|

   Click the branch whose value you want. **Take everything from** at the top
   picks one branch for all of them at once. Everything else is combined
   either way.
   - If one branch **deleted** a track the other changed, you choose for the
     whole track, and there's a third button, **Keep both**: both versions of
     the track side by side, so you can choose by ear.

Live closes and reopens the song with the merged result, saved as a new
version.

> **Plugins:** a plugin keeps all its settings in one block, so two
> different changes to the *same* plugin (say, both branches turned knobs on
> the same Wider) count as one setting changed on both sides.

---

## When Live closes and reopens your song

**Go to this version**, **Undo this version**, **Switch**, **Merge**,
**Discard** and bringing back parked changes all rewrite your song's files. Live keeps the open song in memory and
would save its own copy over the new files, so Ableton Commit has Live close
the song for a moment:

1. You click the button and confirm with **Continue**.
2. Live asks **"Save changes to (your song) before closing?"** The plugin
   shows which button to click, highlighted, both before you click
   **Continue** and while Live's question is on screen:

   | You're doing | Click in Live | Why |
   |---|---|---|
   | **Merge**, **Undo this version**, **Switch**, **Go to this version**, bringing back parked changes | **Save** | Anything you changed since your last save is kept: combined into the merge or undo, or set aside until you come back. Nothing is lost. |
   | **Discard** | **Don't Save** | You're throwing those changes away anyway. |

   - **Cancel** stops everything: the song stays open and nothing changes.
     Then click **Stop** in the plugin's blue bar.
   - Live often asks even when you didn't change anything. That's normal;
     click the same button.
   - On a song in Google Drive, Dropbox or iCloud, Live can take a few
     seconds to save. Ableton Commit waits for it before changing anything.
3. Live opens the song again a few seconds later, with the change done.
   Playback stops during this.
4. **The plugin window doesn't reopen by itself.** Click the wrench icon to
   open it; it shows how it went.

---

## Problems and fixes

### The plugin isn't in Live's list

1. In Live, open **Settings** (Mac: **Live** menu → **Settings…**;
   Windows: **Options** → **Settings…**).
2. Go to **Plug-Ins**.
3. Turn on **Use VST3 Plug-In System Folders**.
4. Click **Rescan**.

Still missing? Run the installer again, then quit and reopen Live.

### The plugin shows "Starting Ableton Commit again…"

It's restarting its background helper. Wait a few seconds. If it stays, close
the plugin window and open it again.

### A yellow bar says the song "is open in Live"

That's information, not an error. It's a reminder that switching, going back
or merging closes and reopens your song for a moment.

### Nothing shows up in Changes after I edited my song

Save in Live first (⌘S / Ctrl+S). The plugin only sees saved changes. It
updates within about 5 seconds, or click **Refresh**.

### Mac: it can't tell which song Live has open

Give Live permission to read window names: **System Settings** →
**Privacy & Security** → **Accessibility** → turn on **Ableton Live**.
Then quit and reopen Live.

### "Some plug-ins are disabled" in Live

That's about other plugins your song uses that aren't installed on this
computer, not about Ableton Commit.

### Check the project: plugins, samples, which Live

Click **Project check** at the top of the plugin. It lists each song in the
project, the Live that saved it and the plugins it uses, and where your
samples are: in the project folder, elsewhere on your computer, or from Live
packs. Samples that are **missing** are listed first in red; in Live, use
**File → Manage Files** to find them. The check only reads; it changes
nothing.

### "needs R3V … or later"

The project's `.r3v.yaml` rules file was written for a newer R3V than this
Ableton Commit understands. Update Ableton Commit.

### Where are my versions kept?

In a hidden folder called **.r3v** inside your project folder. Back up or move
the whole project folder as usual and your versions go with it. Don't delete
the `.r3v` folder: that deletes all your versions.

---

## Remove Ableton Commit

Removing the plugin doesn't delete your versions: they stay in each project's
`.r3v` folder.

- **Mac:** quit Live, open Finder, choose **Go** → **Go to Folder…**, type
  `/Library/Audio/Plug-Ins/VST3`, and move **Ableton Commit.vst3** to the
  Trash.
- **Windows:** quit Live, open **Settings** → **Apps** → **Installed apps**,
  find **Ableton Commit**, and click **Uninstall**.

---

*Ableton Commit is an independent project and isn't made by or affiliated
with Ableton.*
