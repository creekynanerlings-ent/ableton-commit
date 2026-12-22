"""A backup with every sample collected in (a project of its own next to
this one) can copy gigabytes, into a synced folder too: minutes, not a
request. It runs here in the background; the page follows its progress and
can stop it. It only reads the project's history, so it doesn't take the
project's lock (saving versions goes on meanwhile)."""

from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass, field
from typing import Callable

from ..project import Repo
from ..project.repo import is_set


class Stopped(Exception):
    """Raised inside a backup copy when it's been asked to stop."""
    pass


@dataclass
class BackupJob:
    """One project's ``Save and collect all`` backup, copied in the background.

    Attributes:
        project: The project folder.
        ref: The version or branch backed up.
        state: ``copying``, ``done``, ``failed`` or ``stopped``.
        folder: The project folder being written.
        done: Bytes copied so far.
        total: Bytes to copy.
        samples: How many samples it copies.
        result: When done, what ``dcm backup --collect --json`` gives.
    """
    project: str
    ref: str
    state: str = "copying"  # copying, done, failed, stopped
    folder: str = ""
    done: int = 0  # bytes copied
    total: int = 0
    samples: int = 0
    result: dict | None = None  # as dcm backup --collect --json gives it
    message: str = ""
    seen: bool = False  # the page has shown the outcome
    stop: threading.Event = field(default_factory=threading.Event)

    def public(self) -> dict:
        """The job's state as the page reads it (GET /api/backup/job)."""
        return {"ref": self.ref, "state": self.state, "folder": self.folder, "done": self.done, "total": self.total,
                "samples": self.samples, "message": self.message, "result": self.result}


class BackupJobs:
    """One collect-all backup at a time per project; its outcome until the
    page showed it."""

    def __init__(self, open_repo: Callable[[str], Repo] = Repo.open) -> None:
        self.open_repo = open_repo
        self.jobs: dict[str, BackupJob] = {}
        self.lock = threading.Lock()

    def start(self, project: str, ref: str) -> BackupJob:
        """Starts copying a backup in a thread.

        Args:
            project: The project folder.
            ref: The version or branch to back up.

        Returns:
            The job (state ``copying``).

        Raises:
            RuntimeError: A backup of this project is already being copied.
        """
        with self.lock:
            j = self.jobs.get(project)
            if j and j.state == "copying":
                raise RuntimeError("a backup of this project is already being copied")
            job = BackupJob(project, ref)
            self.jobs[project] = job
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    def get(self, project: str) -> BackupJob | None:
        """The project's latest backup job, or None."""
        return self.jobs.get(project)

    def seen(self, project: str) -> None:
        """Marks a finished job's outcome as shown on the page."""
        j = self.jobs.get(project)
        if j and j.state != "copying":
            j.seen = True

    def stop(self, project: str) -> bool:
        """Asks a copy in progress to stop (it then removes what it made).

        Args:
            project: The project folder.

        Returns:
            False when no copy of this project is running.
        """
        j = self.jobs.get(project)
        if not j or j.state != "copying":
            return False
        j.stop.set()
        return True

    def _run(self, job: BackupJob) -> None:
        """Copies a backup: works out its size and folder, copies, and records the outcome.

        A copy stopped or failed half-way removes the folder it made.

        Args:
            job: The job; its progress and outcome are set as it goes.
        """
        made = False
        try:
            r = self.open_repo(job.project)
            size = r.export_size(job.ref)
            job.total, job.samples = size["bytes"], size["samples"]
            m = r.load(size["version"])
            job.folder = r.export_folder(m)
            made = not os.path.exists(job.folder)

            def progress(done: int) -> None:
                job.done = done
                if job.stop.is_set():
                    raise Stopped()

            r.export(m.id, job.folder, progress)
            sets = [os.path.join(job.folder, *f.path.split("/")) for f in m.files or [] if is_set(f.path)]
            job.result = {"kind": "collect", "version": m.id, "folder": job.folder, "files": sets}
            job.done = job.total
            job.state = "done"
        except Stopped:
            self._remove(job.folder if made else "")  # (before saying so)
            job.message, job.state = "Stopped: the half-made copy was removed.", "stopped"
        except Exception as e:  # reported to the page, not lost
            self._remove(job.folder if made else "")
            job.message, job.state = str(e) or type(e).__name__, "failed"

    @staticmethod
    def _remove(folder: str) -> None:
        """The copy this backup made, half done: gone (it didn't exist before)."""
        if folder and os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
