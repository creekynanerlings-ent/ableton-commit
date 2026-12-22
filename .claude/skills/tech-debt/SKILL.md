---
name: tech-debt
description: Audits DAW Commit for tech debt (the Python engine, the Svelte app page, the C++ VST3 plug-in, and build/CI), ranks what it finds by cost and risk in a numbered table, lets the user pick items, and fixes the picked ones on a branch, one commit each, behaviour unchanged. Use when the user asks about tech debt, code health, cleaning up the code, what to refactor, or paying down debt. Takes an optional area - python, ui, plugin or ci - to audit only that.
---

# Tech debt: audit, then fix what the user picks

The model for this is commit 7f402a3 ("Pay down tech debt"): duplicate code
paths made one, big modules split, private helpers used across modules
made public, dead code removed, and what the type checker found fixed, all
without changing what the program does.

Findings live only in this conversation: there's no tracking file or issue
list. Each run audits from scratch.

## Rules

- **Nothing changes before the user picks** (step 4). Steps 1 to 3 only read.
- **Never weaken a check to clear an item**: no new `noqa` or `type:
  ignore`, no lower coverage floor (CI's `--cov-fail-under=85`), no skipped
  or loosened tests, no ruff rule turned off.
- **Behaviour stays the same.** A fix that would change what the program
  does, or the R3V format it reads and writes (`FORMAT` in
  `src/dawcommit/store/manifest.py`, `R3V_COMPATIBLE` in `__init__.py`,
  anything `tests/golden/` checks), isn't a refactor: report it as its own
  item for the user to decide.
- **Never touch `upstream/`** (the R3V Go submodule).
- Keep docstrings and comments true after a refactor: a moved or renamed
  function keeps its docstring; a comment that no longer fits is updated.
- Downloading or installing tools isn't part of an audit: use what's in
  `uv` and `ui/node_modules`.

## 1. Baseline (read only)

```sh
git branch --show-current && git status --porcelain   # fixing needs a clean tree
uv run ruff check src tests scripts
uv run mypy
uv run pytest -n auto -q --cov=dawcommit --cov-report=term-missing:skip-covered
(cd ui && npm run check && npm test)
[ -d build/plugin ] && ctest --test-dir build/plugin -C Release --output-on-failure
```

Note what passes now and the total coverage: every fix must leave these at
least as good. If something already fails, say so: it's the first finding.

## 2. Audit

Do only the area asked for (`python`, `ui`, `plugin`, `ci`), else all four.
Read the code behind each signal before calling it debt: a signal is a
place to look, not a finding.

### Python engine (`src/dawcommit`)

```sh
uv run ruff check src --select C901 --config 'lint.mccabe.max-complexity = 12' --output-format concise
uv run ruff check src --select BLE,SIM,RET,PERF,PLR0913,ERA --statistics
uv run ruff check src --select BLE,PLR0913,ERA --output-format concise
grep -rnE "noqa|type: ignore|pragma: no cover" src
grep -rnE "^from \.+[a-z_.]* import .*\b_[a-z]" src     # private names used across modules
git ls-files 'src/*.py' | xargs wc -l | sort -n | tail -8
```

Look for:
- **Complexity** that hides bugs: a C901 function whose branches repeat
  each other, or mix two jobs. A long function that mirrors its R3V Go
  original on purpose (its docstring or module says it's ported) is fine:
  keeping it close to Go is the point.
- **Broad excepts** (BLE001, `except Exception`) that could hide a bug, unless
  a comment says why (e.g. the server reporting a bug instead of dying).
- **Suppressions** still needed? Each `noqa`/`type: ignore`/`pragma: no
  cover` should have a reason a reader can see. `no cover` on code a test
  could reach is a coverage gap.
- **Coverage**: files under 85% in the baseline report, and the missed
  lines that are real logic (not OS-only paths).
- **Size**: modules over ~500 lines that hold two subjects (7f402a3 split
  `repo.py`, `branches.py` and `cli/main.py` this way).
- **Duplication**: two functions doing one job (read the biggest modules and
  the C901 list; 7f402a3 made sample relinking one path).
- **Dead code**: a function or constant nothing else names
  (`grep -rnw <name> src tests ui/src plugin/src`).
- SIM/RET/PERF counts are style: report them as one item at most, never one
  per line.

### App page (`ui/`)

```sh
(cd ui && npm run check)
grep -rnE ": any\b|as unknown as|@ts-ignore|@ts-expect-error" ui/src | grep -v "\.test\."
wc -l ui/src/*.svelte ui/src/lib/*.svelte | sort -n | tail -6
grep -rn "fetch(" ui/src | grep -v "\.test\." | grep -v "lib/api.ts"   # calls that skip api.ts
ls ui/src/lib/*.svelte                                                 # compare with *.test.ts
(cd ui && npm outdated)
```

Look for: `any` in non-test code (a type for the server's answer is
usually in `ui/src/lib/types.ts` already); components over ~300 lines with
two jobs; requests or error handling that bypass `ui/src/lib/api.ts`;
dialogs that don't use the shared `Modal.svelte`; components with no test;
dependencies behind (a major version behind is a finding; a patch is not).

### Plug-in (`plugin/`)

```sh
wc -l plugin/src/* plugin/tests/*
grep -nE "^[A-Za-z].*\(" plugin/src/platform_mac.mm plugin/src/platform_win.cpp   # the two platforms side by side
grep -rnE '/api/|"serve"|serve --port|--idle-exit' plugin/src                      # what it asks of the engine (cli/main.py, server/app.py)
```

Look for: logic written twice in `platform_mac.mm` and `platform_win.cpp`
that could live once in shared code; errors or return values ignored
(a failed engine start the user never hears about); routes, ports or file
names hard-coded on both the C++ and the Python side with nothing checking
they agree; what `plugin/tests/tests.cpp` and `processor_tests.cpp` don't
test.

### Build and CI

```sh
uv tree --outdated --depth 1
(cd ui && npm outdated)
grep -rn "uses:" .github/workflows | sort | uniq -c | sort -rn
gh run list --workflow ci --limit 10 --json databaseId,headBranch,conclusion,createdAt,updatedAt
gh run view <id> --json jobs --jq '.jobs[] | {name, conclusion, failed: [.steps[] | select(.conclusion == "failure") | .name]}'
ls scripts && grep -rn "scripts/" .github installer plugin pyproject.toml README.md
```

Look for: CI that keeps failing or never finishes (jobs **cancelled with no
step run** mean no runner picked them up, e.g. macOS minutes used up: CI
gives no signal there, which is the costliest kind of debt); steps
copied between workflows instead of shared (`installers.yml` is the shared
installer build); slow jobs; dependencies or actions behind; scripts
nothing calls.

## 3. Rank and show

Each finding is concrete:

| # | Where | What's wrong | What it costs | Fix | Size | Risk |
|---|-------|--------------|---------------|-----|------|------|
| 1 | `src/dawcommit/cli/reading.py` (80%) | `cmd_diff`'s text-file and two-version paths untested | a broken `dcm diff` ships unseen | tests for both paths | S | low |

- **Where**: `file:line` (or a function, or a workflow job).
- **What it costs**: the concrete harm (a bug slips through, a change needs
  editing two places, CI says nothing), not "it's messy".
- **Fix**: one line saying what changes. Never "consider refactoring".
- **Size**: S (under an hour), M (a few hours), L (a day or more). **Risk**:
  low, medium (touches the merge, the format or the hand-off with Live),
  high.

Order by cost over size: cheap fixes for real harm first. At most ~15
items, grouped by area, numbered across the whole list. Below the table,
one line per area on what's fine (so the user knows it was looked at).

## 4. Pick

Ask with AskUserQuestion, `multiSelect: true`: the top items as options
(4 per question, up to 4 questions), each label `#<n> <short fix>` and
the description its cost, size and risk. The user can type other item
numbers under Other, or pick none. If none, stop here.

## 5. Fix

```sh
git switch -c tech-debt/<YYYY-MM-DD>
```

For each picked item, one at a time:

1. Read the code again; check the fix still fits. If it's bigger or riskier
   than ranked, or would change behaviour, stop and ask.
2. A coverage item: write the tests (they pass on the code as it is).
   A refactor: make sure tests cover the code first; add them if not, and
   commit them as part of the item.
3. Make the change. Re-run that area's checks from step 1:
   - Python: ruff, mypy, pytest with coverage.
   - UI: `npm run check`, `npm test`, then `npm run build`, which rewrites
     `src/dawcommit/server/web` (committed: CI fails if it's stale).
   - Plug-in: `cmake --build build/plugin --config Release` and ctest.
     Code only Windows builds (`platform_win.cpp`) can't be compiled here:
     say CI must check it.
   - CI: workflows still parse (`uv run python -c "import yaml, sys;
     [yaml.safe_load(open(f)) for f in sys.argv[1:]]" .github/workflows/*.yml`).
4. Commit the item alone, its message saying what changed and why, with
   this session's attribution lines.

## 6. Report

In chat:
- **Fixed**: each item with its commit (short hash and title).
- **Skipped**: items started and stopped, and why.
- **Not picked**: the rest of the table, briefly. Nothing keeps it, so say
  it'll be found again next time if it's still there.
- That the branch isn't pushed; offer to push it or open a pull request.
