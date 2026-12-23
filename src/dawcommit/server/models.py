"""The JSON bodies the app's API takes, one model per POST route.

Fields the page doesn't send are ignored (extra="ignore"), and numbers are
taken as text where text is expected, as the server took them before it
checked types. A required text field that is missing or empty is answered
"<field> is missing" (see app._validation_message), as before.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def required() -> Any:
    """A text field that must be there and not empty."""
    return Field(min_length=1)


class Body(BaseModel):
    """A request body: unknown fields ignored, numbers taken as text."""

    model_config = ConfigDict(extra="ignore", coerce_numbers_to_str=True, populate_by_name=True)


class ProjectBody(Body):
    """A body that names a listed project (and nothing else is needed)."""

    project: str = required()


class AddProject(Body):
    """POST /api/projects: a folder to list; init: start tracking it too."""

    path: str = required()
    init: bool = False


class RemoveProject(Body):
    """POST /api/projects/remove: a folder to take off the list."""

    path: str = required()


class OpenApp(Body):
    """POST /api/open-app: the tab to show (changes, history, branches; else none)."""

    tab: str = ""


class Commit(ProjectBody):
    """POST /api/commit: the version's message (and more lines), and which paths."""

    message: str = ""
    details: str = ""
    paths: list[str] = []


class BranchOp(ProjectBody):
    """POST /api/branch: new or archive, a name, and where a new one starts."""

    op: str = required()
    name: str = ""
    from_: str = Field(default="", alias="from")


class Switch(ProjectBody):
    """POST /api/switch: the branch to go to."""

    branch: str = required()
    force: bool = False


class Goto(ProjectBody):
    """POST /api/goto: the version to go to."""

    ref: str = required()
    force: bool = False


class Resolving(ProjectBody):
    """What a merge-like action takes: a strategy, and one choice per conflict."""

    strategy: str = ""
    resolve: dict[str, str] = {}


class Merge(Resolving):
    """POST /api/merge: the branch to bring in, and the version's message."""

    branch: str = required()
    message: str = ""
    force: bool = False


class Undo(Resolving):
    """POST /api/undo: the version to take back, and the new version's message."""

    ref: str = required()
    message: str = ""
    force: bool = False


class Parked(Resolving):
    """POST /api/parked: bring back or discard the changes parked at a place."""

    op: str = required()
    place: str = required()


class Discard(ProjectBody):
    """POST /api/discard: the paths to throw away (none: all)."""

    paths: list[str] = []
    force: bool = False


class Keep(ProjectBody):
    """POST /api/keep: on an older version, make it the latest, with this message."""

    message: str = required()


class Backup(ProjectBody):
    """POST /api/backup: a version; collect: copy every sample in (in the background)."""

    ref: str = required()
    collect: bool = False


class Open(ProjectBody):
    """POST /api/open: a set or folder in the project, or a backup copy next to it."""

    path: str = ""
    absolute: str = ""


class LiveAction(ProjectBody):
    """POST /api/live-action: what to do while Live closes the set; the
    action's own fields (branch, ref, resolve, ...) go on to it as they are."""

    model_config = ConfigDict(extra="allow", coerce_numbers_to_str=True, populate_by_name=True)

    action: str = required()
