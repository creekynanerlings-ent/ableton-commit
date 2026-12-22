"""Prints one version's section of CHANGELOG.md: the release notes.

    uv run python scripts/release_notes.py 0.2.0 [CHANGELOG.md]

The section is everything under its ``## <version>`` heading (``## 0.2.0 -
2026-12-22``), up to the next ``## `` heading, without the heading itself.
Exit status 1 when the changelog has no section for that version, so the
release workflow stops before it makes a release without notes.
"""

from __future__ import annotations

import re
import sys


def section(changelog: str, version: str) -> str | None:
    """The notes under version's heading, or None when it has none (or they're empty)."""
    lines = changelog.splitlines()
    heading = re.compile(r"^##\s+\[?" + re.escape(version) + r"\]?(\s|$)")
    for i, line in enumerate(lines):
        if heading.match(line):
            body = []
            for l in lines[i + 1 :]:
                if l.startswith("## "):  # the next version's section
                    break
                body.append(l)
            text = "\n".join(body).strip()
            return text + "\n" if text else None
    return None


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 2:
        print("usage: release_notes.py VERSION [CHANGELOG.md]", file=sys.stderr)
        return 2
    version = argv[0].removeprefix("v")
    path = argv[1] if len(argv) == 2 else "CHANGELOG.md"
    try:
        with open(path, encoding="utf-8") as f:
            text = section(f.read(), version)
    except FileNotFoundError:
        text = None
    if text is None:
        print(f"{path} has no notes for {version}: add a '## {version} - <date>' section", file=sys.stderr)
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
