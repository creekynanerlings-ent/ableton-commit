"""Checking the history on this computer: every version record, folder list
and stored file read again against its hash.

A port of the local part of R3V internal/project/verify.go (its result
fields; no repairs, no team storage).
"""

from __future__ import annotations

from ..store.store import hash_file


def verify(r) -> dict:
    """Checks the history kept on this computer (``dcm verify``).

    Looks for missing or unreadable versions and folder lists, stored files
    whose content no longer matches their hash, files neither stored nor in the
    project, and branches whose latest version is missing.

    Args:
        r: The repository.

    Returns:
        The counts checked, the problems found, and a summary for people.
    """
    problems: list[dict] = []

    def problem(kind: str, id: str = "", path: str = "", detail: str = "") -> None:
        problems.append({"kind": kind, "id": id, "path": path, "detail": detail, "fixed": False, "how": ""})

    versions = r.stored_versions()
    for id in (r.head(), r.config.tip):  # the version the project is on, and the latest when it's on an older one
        if id and not r.has_snapshot(id):
            problem("version", id, "", "the version the project is on is missing")
    # This branch's history, as `log` lists it (a damaged version stops it
    # where it is: reported below, with the versions).
    in_history: set[str] = set()
    for id in (r.latest(), r.head()):
        if id:
            try:
                in_history |= r.ancestors(id)
            except (OSError, ValueError):
                pass
    trees: set[str] = set()
    needed: dict[str, str] = {}  # object hash -> a path that uses it
    # Every version's folder lists (trees) are read, and every file it names is noted.
    for id in versions:
        try:
            m = r.read_record(id)
        except (OSError, ValueError) as e:
            problem("version", id, "", str(e))
            continue
        try:
            r.walk_trees([m.tree], lambda h, _entries: trees.add(h))
            r.fill_files(m)
        except Exception as e:
            problem("folder_list", id, "", str(e))
            continue
        for f in m.files or []:
            needed.setdefault(f.hash, f.path)
        for x in m.external or []:
            needed.setdefault(x.hash, x.path)
    stored = r.store.list()
    local_bytes = 0
    # Each stored file is hashed again: a changed hash means damaged storage.
    for h in stored:
        got, n = hash_file(r.store.path(h))
        local_bytes += n
        if got != h:
            problem("damaged_file", h, needed.get(h, ""), f"its content now hashes to {got[:10]}")
    folder_only = 0
    for h, path in needed.items():
        if h in stored:
            continue
        if r.local_copy(h):  # not stored, but the project folder has it (it can be stored again)
            folder_only += 1
        else:
            problem("missing_file", h, path, "neither stored nor in the project folder")
    for name, head in r.branch_heads().items():
        if head and not r.has_snapshot(head):
            problem("branch", head, name, f"branch {name}'s latest version is missing")
    summary = (f"No problems: {len(versions)} versions, {len(trees)} folder lists and {len(stored)} stored files "
               f"kept on this computer checked." if not problems else
               f"{len(problems)} problem(s) in {len(versions)} versions, {len(trees)} folder lists and "
               f"{len(stored)} stored files.")
    return {"versions": len(versions), "in_history": len(in_history), "other_versions": len(set(versions) - in_history),
            "folder_lists": len(trees), "local_files": len(stored), "local_bytes": local_bytes,
            "team_only_files": 0, "folder_only_files": folder_only, "team_checked": False,
            "problems": problems, "open_problems": len(problems), "summary": summary}

