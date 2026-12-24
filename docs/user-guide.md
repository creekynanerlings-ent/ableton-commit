# DAW Commit: User Guide

DAW Commit is a plugin for Ableton Live that keeps **versions** of your songs.
Save a version whenever the track sounds good. Later you can go back to how
the song sounded yesterday, last week, or before you "fixed" the drums, and
then come back to today.

You don't need to know anything about computers or programming to use it. If
you can save a song in Live, you can use DAW Commit.

![The DAW Commit plugin window open in Ableton Live](images/live-plugin-window.png)

---

## Contents

1. [New to this? Start here](#new-to-this-start-here)
2. [Words you'll see](#words-youll-see)
3. [What you need](#what-you-need)
4. [Install on a Mac](#install-on-a-mac)
5. [Install on Windows](#install-on-windows)
6. [Add it to your song](#add-it-to-your-song)
7. [Your first ten minutes](#your-first-ten-minutes)
8. [Save a version](#save-a-version)
9. [Look back at old versions](#look-back-at-old-versions)
10. [Back up a version](#back-up-a-version)
11. [Take back one version (undo)](#take-back-one-version-undo)
12. [Try an idea without risking your song (branches)](#try-an-idea-without-risking-your-song-branches)
13. [Keep the idea (merge)](#keep-the-idea-merge)
14. [When Live closes and reopens your song](#when-live-closes-and-reopens-your-song)
15. [Good habits](#good-habits)
16. [Problems and fixes](#problems-and-fixes)
17. [Remove DAW Commit](#remove-daw-commit)

---

## New to this? Start here

### The problem it solves

You've probably done this:

```
Midnight Drive.als
Midnight Drive v2.als
Midnight Drive v3 NEW BASS.als
Midnight Drive v3 NEW BASS (old drums).als
Midnight Drive FINAL.als
Midnight Drive FINAL final USE THIS.als
```

It works, until you can't remember which file had the good chorus, or which
one you sent to the singer. DAW Commit does the same job without the mess:
you keep **one** song, and it keeps the earlier versions for you, each with a
short note saying what you changed.

### How it works, in studio terms

Think of it like a studio notebook that also keeps a copy of the session
every time you write in it.

| In the studio | In DAW Commit |
|---|---|
| Writing "Day 3: new bass line, chorus at 124 BPM" in the session notebook | **Saving a version** with a note |
| Flipping back through the notebook | The **History** tab |
| Pulling out last Tuesday's session to hear it again | **Go to this version** |
| Doing a remix or a second take on a copy, so the keeper stays safe | A **branch** |
| Comping: taking the best bits of the second take back into the keeper | A **merge** |
| Putting something on the shelf to deal with later | **Parked** changes |

### What happens to your files

Nothing strange. Your song stays where it is, as a normal Live project you can
open without the plugin. DAW Commit adds one hidden folder, called `.r3v`,
inside your project folder, and keeps the versions there. Nothing is uploaded:
everything stays on your computer.

### Live's Save and a version are different things

This is the one idea worth getting right from the start:

- **Live's Save** (⌘S on a Mac, Ctrl+S on Windows) writes your song to disk,
  over the top of what was there. Keep doing it as often as you always do.
- **A version** is an extra snapshot you choose to keep, with a note. You can
  always go back to it, however many times you've pressed Save since.

The plugin only sees what Live has saved. So the order is always:
**Save in Live first, then save a version.**

---

## Words you'll see

| Word | What it means |
|---|---|
| **Version** | A snapshot of your whole song (the set, samples and all) at one moment, with your note. Some screens call saving one a **commit**. |
| **Note** | The short description you type for a version, like "new drum groove". |
| **Changes** | What you've changed and saved in Live since your last version. |
| **History** | The list of every version you've saved, newest at the top. |
| **You are here** | The version your song is on right now. |
| **main** | Your main song: the normal, everyday path your versions go on. |
| **Branch** | A separate path for trying an idea. Versions you save there don't touch main. |
| **Switch** | Move your song to another branch. |
| **Merge** | Bring the changes from one branch into another (usually into main). |
| **Both changed the same setting** | During a merge, both branches changed the same knob or fader to different values, so you pick which one to keep. |
| **Parked** | Changes you hadn't saved as a version yet, put safely aside when you went somewhere else. They come back when you return. |
| **Discard** | Throw away changes you don't want. |
| **Go to this version** | Turn your whole song back into an older version (you can come back). |
| **Undo this version** | Take back just what one version changed, and keep everything after it. |
| **Back up** | Save a version as a separate Live Set you can open any time. |

---

## What you need

- **Ableton Live 12** (Intro, Standard or Suite). Live 11 should also work.
- A **Mac** with Apple Silicon (M1 or later) or an Intel chip, on macOS 11 or newer,
  or a **Windows 10/11** PC. The Mac installer is the same file for both chips.
- The installer file:
  - Mac: **DAW Commit 0.1.0.pkg**
  - Windows: **DAW Commit 0.1.0 Setup.exe**

Your song needs to be saved as a **Live project**: a folder with your `.als`
file and a folder called **Ableton Project Info** inside it. Live makes this
folder for you the first time you save a song, so if you've saved your song
at least once, you already have one.

---

## Install on a Mac

1. **Quit Ableton Live** if it's open.
2. **Double-click** `DAW Commit 0.1.0.pkg`.
3. If your Mac says the installer **"can't be opened"** or is from an
   **"unidentified developer"**, that's expected for now. Do this:
   1. Click **Done** (or **OK**) on the warning.
   2. Open **System Settings** → **Privacy & Security**.
   3. Scroll down. Next to the message about "DAW Commit", click
      **Open Anyway**, and confirm.
4. Follow the installer: **Continue** → **Install**. Your Mac asks for your
   password; that's your normal Mac login password.
5. Click **Close** when it says the installation was successful.

That's it. There's nothing else to install.

---

## Install on Windows

1. **Close Ableton Live** if it's open.
2. **Double-click** `DAW Commit 0.1.0 Setup.exe`.
3. If Windows shows **"Windows protected your PC"**, click **More info**, then
   **Run anyway**. (This appears because the installer isn't signed yet.)
4. Click **Yes** if Windows asks whether to allow changes.
5. Click through the installer: **Next** → **Install** → **Finish**.

---

## Add it to your song

You do this once per song.

1. **Open Live** and open your song.
2. In Live's browser on the left, click **Plug-Ins**. Open the
   **Creeky Nanerlings Productions** folder and find **DAW Commit**.
   - Don't see it? See [The plugin isn't in Live's list](#the-plugin-isnt-in-lives-list).

   ![Live's browser: Plug-Ins on the left, then DAW Commit inside the Creeky Nanerlings Productions folder](images/live-browser-plugins.png)

3. **Drag DAW Commit onto the Main track** (the master track, at the bottom
   of the track list). Any track works, but Main is easy to find again. It
   doesn't change your sound at all: audio passes straight through.

   ![DAW Commit in the device area at the bottom of Live, with the Main track selected](images/live-on-main-track.png)

4. Open the plugin's window: click the **wrench icon** on the plugin, in the
   device area at the bottom of the screen.

   ![The wrench icon in the DAW Commit device's title bar](images/live-wrench.png)

5. The first time, it asks **"Which project is this?"**
   - Click **Use (your song's name)**. It suggests the song you have open.
   - Or click **Choose folder…** and pick your song's project folder (the one
     with "Ableton Project Info" in it).

   ![The plugin asks which project this is, with a Use Night Bus button](images/first-which-project.png)

6. It asks **"Start keeping versions of (your song)?"**. Click
   **Start tracking it**.

   ![The plugin asks whether to start keeping versions, with Start tracking it](images/first-start-tracking.png)

7. The **Changes** tab opens and lists the files in your project. Save your
   first version: type a note like *"First version"* in **"What changed?"**
   and press **Enter** (or click **Commit**). See [Save a version](#save-a-version).

   ![The Changes tab right after tracking starts, listing the project's files](images/first-tracked.png)

8. **Save your song in Live** (⌘S on Mac, Ctrl+S on Windows), so the plugin
   remembers which project it belongs to.

From now on, whenever you open this song, the plugin is already set up.

---

## Your first ten minutes

A quick tour to get the feel of it. Try it on a song you don't mind
experimenting with.

1. **Set it up** on your song: [Add it to your song](#add-it-to-your-song).
   Your first version is saved.
2. **Change something you'll hear.** Nudge the tempo, mute a track, turn a
   fader down.
3. **Save in Live** (⌘S / Ctrl+S).
4. **Look at Changes** in the plugin. Within a few seconds it shows what you
   changed, in music words: *"tempo: 120 → 124"*.
5. **Save a second version** with a note: *"faster"*.
6. **Open History.** Both versions are there, newest at the top, with
   **you are here** on the newest.
7. **Go back:** click your first version, then **Go to this version**. Live
   closes the song for a moment and reopens it: press play, and it's the old
   tempo. (Live asks whether to save; the plugin tells you which button to
   click.)
8. **Come back:** click **Back to latest** in the amber bar at the top. You're
   on the newest version again.

That's the whole idea. Everything else in this guide is a variation on it.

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

   ![Changes lists Midnight Drive.als; clicked open it shows tempo: 120 -> 124](images/changes-detail.png)

3. Type a short note in **"What changed?"**, like *"new drum groove"*. There's
   a **Details** box under it if you want to write more.
4. Press **Enter** (or click **Commit**).

   ![A note typed in What changed?, with the Commit button highlighted](images/changes-note.png)

Your version is saved. A message at the bottom says so, and the version is
now in the **History** tab.

![Changes is empty again and a message says the version was committed](images/changes-committed.png)

**Tip:** Short, clear notes make old versions easy to find later.
"Louder chorus, new hi-hats" beats "stuff".

### What the letters mean

Next to each file in Changes is a letter:

- **A** (added): a new file, like a sample you just recorded.
- **M** (modified): a file you changed, usually your song's `.als`.
- **D** (deleted): a file you removed.
- **R** (moved): a file you moved or renamed, like a sample you put in
  another folder.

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
your notes. **"you are here"** marks the version you're on.

![History: a list of versions with notes and dates, and a tree of colored lines on the left](images/history.png)

The colored lines on the left are a **tree** of your branches: each branch has
its own color (main is purple), a line splits off where a branch started, and
joins back in where it was merged. Click **This branch** at the top to see
only the versions that led to where you are; **All branches** shows them all.
Clicking a version that started a branch, or a merge, says so under its name
("Started *faster chorus* from … on main", "Merged *faster chorus* into
main").

Click a version to see what it changed, in music words (here, the Bass
track's volume went from 0 dB to −14 dB):

![A version clicked in History, with Go to this version, Back up this version and Undo this version highlighted](images/history-version.png)

Files you moved show as **moved** (*Samples/kick.wav → Stems/kick.wav*), not
as one deleted and one added. Click **History of this file** next to any file
to list every version that added, changed, moved or deleted it; click one of
those to jump to it. (The **History** button next to a file in **Changes**
does the same.)

![History of this file lists each version that added or changed Midnight Drive.als](images/history-file.png)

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

### While you're on an older version

An amber bar at the top reminds you that you're listening to the past.

![The amber bar: You're on an older version of main, with Back to latest, Make this the latest and Start a branch from here](images/history-older-version.png)

Saving a version, merging, switching branches and undo wait while you're
here, because a new version always goes on top of the newest one. The bar
gives you three ways on:

- **Back to latest**: back to the newest version.
- **Make this the latest**: you liked it better back then. It saves the old
  version (with anything you changed since) as a new version on top of the
  newest one. The versions in between stay in History, so nothing is lost.
  Your song stays open in Live.
- **Start a branch from here**: type a name, and a new branch begins at that
  old version, where you can save and merge.

If you had unsaved changes when you went back, they wait under
**Parked changes** in the **Changes** tab. **Bring here** brings them into
where you are now; **Discard** throws them away.

![Parked changes in the Changes tab: On main, 1 file, with Bring here and Discard](images/parked-changes.png)

---

## Back up a version

Want a copy of a version as a normal Live Set, to send to someone, play
live, or just keep? Click **Back up this version…** on a version in
**History**, or **Back up…** on a branch in **Branches** (for that branch's
newest version). DAW Commit asks which kind of backup you want:

![The Back up dialog: Just save the set, or Save and collect all, and Open it in Live afterwards](images/backup-dialog.png)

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
- From the command line: `dcm backup <version or branch>`, or add
  `--collect` for a project with all its samples.

---

## Take back one version (undo)

Changed something a few versions ago and want only **that** change gone,
keeping everything you did after it? Say you turned the bass down on Tuesday,
added a vocal chop on Wednesday, and now want the bass back up but keep the
vocal chop. Use **Undo this version**:

1. In **History**, click the version.
2. Click **Undo this version**. It shows what goes back.
3. Click **Undo it**. A new version is saved that takes back just what that
   version changed (in a song, only the settings it changed). Nothing is
   deleted: the old version is still in History, and you can undo the undo.

![Undo Bass a bit quieter: a new version takes back what it changed in 1 file, with Undo it](images/undo-dialog.png)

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

A **branch** is a separate path for your song. Try a wild idea on a branch
(a faster chorus, a stripped-back remix, a different drop) and your main
song, called **main**, stays exactly as it was. If the idea doesn't work,
switch back to main and forget it. If it does, [merge](#keep-the-idea-merge)
it in.

![The Branches tab: faster chorus with Switch and Merge into main highlighted, and main marked current](images/branches.png)

### Start a branch

1. Open the **Branches** tab.
2. Type a name, like *"faster chorus"*, and click **Start branch**.
   The branch starts from the version you're on, and takes any unsaved
   changes with it.
3. Keep working in Live as usual and save versions. They go on the branch.

![A branch name typed into the New branch box, next to Start branch](images/branches-start.png)

The name at the top of the plugin (*on main*, *on faster chorus*) always
tells you which branch you're on.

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
   showing its value:

   ![Merge faster chorus into main: the Bass track's Mixer Volume is -14.0 dB on main and -6.0 dB on faster chorus](images/merge-dialog.png)

   Click the branch whose value you want. **Take everything from** at the top
   picks one branch for all of them at once. Everything else is combined
   either way.
   - If one branch **deleted** a track the other changed, you choose for the
     whole track, and there's a third button, **Keep both**: both versions of
     the track side by side, so you can choose by ear.

Live closes and reopens the song with the merged result, saved as a new
version. In History you can see the branch's line join back into main:

![History after the merge: the pink faster chorus line joins back into main at the merge version](images/merge-history.png)

> **Plugins:** a plugin keeps all its settings in one block, so two
> different changes to the *same* plugin (say, both branches turned knobs on
> the same Wider) count as one setting changed on both sides.

---

## When Live closes and reopens your song

**Go to this version**, **Undo this version**, **Switch**, **Merge**,
**Discard** and bringing back parked changes all rewrite your song's files.
Live keeps the open song in memory and would save its own copy over the new
files, so DAW Commit has Live close the song for a moment. While your song is
open, a yellow bar at the top of the plugin reminds you of this.

1. You click the button and confirm with **Continue**.

   ![Switching to faster chorus: Live closes Midnight Drive for a moment. Live's Save button is marked choose this; Continue is highlighted](images/handoff-ask.png)

2. Live asks **"Save changes to (your song) before closing?"** The plugin
   shows which button to click, highlighted, both before you click
   **Continue** and while Live's question is on screen:

   ![The blue bar while waiting for Live: If Live asks Save changes, choose Save](images/handoff-bar.png)

   | You're doing | Click in Live | Why |
   |---|---|---|
   | **Merge**, **Undo this version**, **Switch**, **Go to this version**, bringing back parked changes | **Save** | Anything you changed since your last save is kept: combined into the merge or undo, or set aside until you come back. Nothing is lost. |
   | **Discard** | **Don't Save** | You're throwing those changes away anyway. |

   - **Cancel** stops everything: the song stays open and nothing changes.
     Then click **Stop** in the plugin's blue bar.
   - Live often asks even when you didn't change anything. That's normal;
     click the same button.
   - On a song in Google Drive, Dropbox or iCloud, Live can take a few
     seconds to save. DAW Commit waits for it before changing anything.
3. Live opens the song again a few seconds later, with the change done.
   Playback stops during this.
4. **The plugin window doesn't reopen by itself.** Click the wrench icon to
   open it; it shows how it went.

---

## Good habits

- **Save a version before anything risky**: before a big arrangement change,
  before trying a new mix, before you let someone else at the song.
- **Save a version at the end of every session.** Tomorrow-you will thank
  you.
- **Save a version before you send the song to anyone** (a singer, a mix
  engineer, a label), with a note like *"sent to Sam for vocals"*. Then you
  always know exactly what they heard.
- **Write notes you'll understand in six months.** Say what you changed and
  why: *"Chorus at 124, bass down 2 dB, it was muddy"*.
- **Use a branch for "what if" ideas** instead of making copies of the song.
- **Keep pressing ⌘S / Ctrl+S in Live** as you always have. Versions are on
  top of that, not instead of it.
- **Back up the whole project folder** (for example to an external drive) as
  you normally would. Your versions are inside it and go along.

---

## Problems and fixes

### The plugin isn't in Live's list

1. In Live, open **Settings** (Mac: **Live** menu → **Settings…**;
   Windows: **Options** → **Settings…**).
2. Go to **Plug-Ins**.
3. Turn on **Use VST3 Plug-In System Folders**.
4. Click **Rescan**.

![Live's Settings, Plug-Ins page: Rescan Plug-Ins and Use VST3 Plug-In System Folders set to On](images/live-settings-plugins.png)

Still missing? Run the installer again, then quit and reopen Live.

### Windows: the plugin window says it needs WebView2

DAW Commit's window is shown by Microsoft Edge WebView2 Runtime, a free part
of Windows that most PCs already have. If yours doesn't, the window says so.
Click **Get WebView2 from Microsoft**, download and install the "Evergreen"
runtime, then close the plugin window and open it again. Your sound isn't
affected while it's missing: the plugin passes audio through as normal.

### The plugin shows "Starting DAW Commit again…"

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
computer, not about DAW Commit.

### Check the project: plugins, samples, which Live

Click **Project check** at the top of the plugin. It lists each song in the
project, the Live that saved it and the plugins it uses, and where your
samples are: in the project folder, elsewhere on your computer, or from Live
packs. Samples that are **missing** are listed first in red; in Live, use
**File → Manage Files** to find them. The check only reads; it changes
nothing.

![Project check: 1 sample missing in red, then the set, its plugins, and where the samples are](images/project-check.png)

### "needs R3V … or later"

The project's `.r3v.yaml` rules file was written for a newer R3V than this
DAW Commit understands. Update DAW Commit.

### Where are my versions kept?

In a hidden folder called **.r3v** inside your project folder. Back up or move
the whole project folder as usual and your versions go with it. Don't delete
the `.r3v` folder: that deletes all your versions.

---

## Remove DAW Commit

Removing the plugin doesn't delete your versions: they stay in each project's
`.r3v` folder.

- **Mac:** quit Live, open Finder, choose **Go** → **Go to Folder…**, type
  `/Library/Audio/Plug-Ins/VST3`, and move **DAW Commit.vst3** to the
  Trash.
- **Windows:** quit Live, open **Settings** → **Apps** → **Installed apps**,
  find **DAW Commit**, and click **Uninstall**.

---

*DAW Commit is an independent project and isn't made by or affiliated
with Ableton.*
