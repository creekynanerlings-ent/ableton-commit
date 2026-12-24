---
name: release
description: Cuts a DAW Commit release end to end - checks main is green, suggests the next version from the commits, bumps it, writes CHANGELOG.md with release notes musicians can read, opens and lands a release PR, tags it, waits for the release workflow to build the macOS and Windows installers into a draft GitHub Release, and publishes it. Use when the user asks to release, cut or ship a version, publish installers, or bump the version for a release.
disable-model-invocation: true
---

# Release DAW Commit

A release is: a version number, notes in `CHANGELOG.md`, a tag `v<version>`
on `main`, and a GitHub Release with the two installers. Pushing the tag
runs `.github/workflows/release.yml`, which builds the installers (through
`installers.yml`, the same build CI runs) and makes a **draft** release from
the version's `CHANGELOG.md` section. Nothing is public until step 8.

## Rules

- **Ask before every outward step**, each on its own: pushing the release
  branch and opening the PR (5), merging it (5), pushing the tag (6), and
  publishing (8). A yes covers that step only. Ask in a paragraph of its own
  that names the action and its target, e.g. "Push the tag v0.2.0 to GitHub?
  That starts the release build."
- The version is written in **one place**: `__version__` in
  `src/dawcommit/__init__.py`. pyproject, the plug-in's CMake and both
  installers read it from there. Never edit a version anywhere else
  (`ui/package.json`'s version isn't used: leave it).
- If any step fails, stop. Say which step, what failed (with the output),
  and how to go on. Never delete or move a tag, or delete a release,
  without a yes for that.
- The notes are for musicians first. They read them on the release page
  before downloading.

## 1. Preflight (read only)

Run these and stop at the first that fails, saying why:

```sh
git switch main && git fetch origin --tags
git status --porcelain            # must be empty
git rev-parse HEAD origin/main    # must be the same commit
gh auth status
gh run list --commit "$(git rev-parse HEAD)" --workflow ci --json conclusion,status,url
```

The latest `ci` run for `HEAD` must have `conclusion: success`. If it's still
running, offer to wait (`gh run watch <id>`). If it failed, see which jobs
and steps did:

```sh
gh run view <id> --json jobs --jq '.jobs[] | {name, conclusion, steps: [.steps[] | select(.conclusion != "success" and .conclusion != "skipped") | .name]}'
```

- Jobs **cancelled with no step run** (often all the macOS ones, at the
  15-minute mark) mean no runner picked them up: nothing is wrong with the
  code. Say so, and ask: "Re-run the jobs that didn't finish in the CI run
  for <commit>?" On a yes, `gh run rerun <id> --failed`, then
  `gh run watch <id> --exit-status`.
- A step that failed is a real failure: stop, show `gh run view <id>
  --log-failed`, and link the run. Don't release until it's fixed.

## 2. What changed

```sh
last=$(git describe --tags --abbrev=0 --match 'v*' 2>/dev/null)   # empty: first release
git log --no-merges --format='%h %s%n%b' ${last:+$last..}HEAD
git diff --stat ${last:+$last..}HEAD
```

Sort the changes, reading the diffs where a message is unclear:

- **For musicians**: what someone using the plug-in in Live can now do,
  or no longer runs into.
- **Added / Changed / Fixed**: the same, for developers.
- **Compatibility**: a change to `R3V_COMPATIBLE` (in `__init__.py`) or to
  `FORMAT` (`src/dawcommit/store/manifest.py`) means projects or versions
  read or write differently. Always call that out.
- **Internal** (tests, CI, refactors, docs for developers): one line in
  total, or leave it out.

## 3. Pick the version

Semver, while the version is 0.x:

- **minor** (0.1.0 -> 0.2.0): any new feature, or a compatibility change.
- **patch** (0.1.0 -> 0.1.1): only fixes.
- **major**: only when the user asks for it.

On the first release (no `v*` tag yet), suggest the current `__version__`
as is. Check that `git tag -l v<version>` is empty.

Ask with AskUserQuestion: the suggested version first, marked
(Recommended), with the reason in one line ("new features: Undo, Backup");
the other bump second. The user can type another.

## 4. Write the release (local only)

```sh
git switch -c release/v<version>
```

1. Set `__version__ = "<version>"` in `src/dawcommit/__init__.py` (skip if
   it already is).
2. Add the section at the **top** of `CHANGELOG.md`, below the title. Make
   the file if it's missing, starting with `# Changelog` and one line saying
   newest first. The heading must be exactly `## <version> - <YYYY-MM-DD>`
   (today): `scripts/release_notes.py` and the release workflow find the
   notes by it.

   ```markdown
   ## 0.2.0 - 2026-12-22

   ### For musicians
   - You can now take back what one version changed, without losing what came after (Undo in History).
   - Fixed: the plug-in no longer asks you to save twice when you switch branches.

   ### Added
   - `dcm undo` and the History tab's Undo button (with a preview).

   ### Changed
   - ...

   ### Fixed
   - ...

   ### Compatibility
   - Reads and writes R3V 0.3.0 projects (unchanged).

   ### Installing
   Download **DAW Commit 0.2.0.pkg** (Mac, Apple Silicon or Intel, macOS 11
   or later) or **DAW Commit 0.2.0 Setup.exe** (Windows) below, quit Live,
   and run it. The installers aren't signed
   yet: on a Mac, right-click the file and choose Open; on Windows, choose
   More info, then Run anyway. Then in Live, Settings > Plug-Ins > Rescan.
   ```

   - **For musicians** comes first: plain words, no code names or command
     flags, what it means in Live. Use the words the user guide uses
     (version, branch, park, project check).
   - Leave out a heading that would be empty. Keep **Compatibility** and
     **Installing** always.
3. If `docs/user-guide.md` names an installer file with a version (e.g.
   `DAW Commit 0.1.0.pkg`), update it to the new version.
4. Check the notes come out as the workflow will see them, and run the
   checks:

   ```sh
   uv run python scripts/release_notes.py <version>
   uv run ruff check src tests scripts
   uv run mypy
   uv run pytest -n auto
   ```

Show the user the diff (`git diff`) and the notes.

## 5. Release PR (ask first)

Ask: "Commit this, push the branch release/v<version> to GitHub, and open a
pull request for it?"

```sh
git add -A && git commit -m "Release <version>"   # plus this session's attribution lines
git push -u origin release/v<version>
gh pr create --base main --title "Release <version>" --body-file <(uv run python scripts/release_notes.py <version>)
gh pr checks --watch
```

When the checks pass, ask the user to merge the PR, or offer to: "Merge the
pull request Release <version> into main (squash)?" Only on a yes:
`gh pr merge --squash --delete-branch`. If checks fail, stop and show which.

## 6. Tag (ask first)

```sh
git switch main && git pull --ff-only
grep -n '__version__' src/dawcommit/__init__.py   # must show <version>
```

Ask: "Push the tag v<version> to GitHub? That starts the release build
(about 15 minutes) and makes a draft release, not a public one."

```sh
git tag -a v<version> -m "DAW Commit <version>"
git push origin v<version>
```

## 7. Wait for the draft

```sh
gh run list --workflow release --branch v<version> --limit 1 --json databaseId,url
gh run watch <id> --exit-status
gh release view v<version> --json isDraft,assets,body,url
```

The draft must have both `DAW Commit <version>.pkg` and `DAW Commit
<version> Setup.exe`, and the notes. Give the user the draft's URL so they
can look (and, if they like, download and try the installers first).

If the run fails: show the failing job's log (`gh run view <id>
--log-failed`). A fix means a new commit on main; then the tag must point at
it. Ask before deleting the tag (`git push origin :refs/tags/v<version>` and
`git tag -d v<version>`), then tag again (step 6). A partly made draft
release is deleted only with a yes (`gh release delete v<version>`).

## 8. Publish (ask first)

Ask: "Publish the release DAW Commit <version>? It becomes public on
GitHub and people can download the installers."

```sh
gh release edit v<version> --draft=false --latest
gh release view v<version> --json url
```

Report the release's URL, and what's left (e.g. delete the local
`release/v<version>` branch if it's still there).
