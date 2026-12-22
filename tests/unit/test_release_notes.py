# scripts/release_notes.py: a version's release notes, from CHANGELOG.md.
import importlib.util
import pathlib

_path = pathlib.Path(__file__).parents[2] / "scripts" / "release_notes.py"
_spec = importlib.util.spec_from_file_location("release_notes", _path)
assert _spec and _spec.loader
rn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rn)

CHANGELOG = """# Changelog

## 0.2.0 - 2026-12-22

### For musicians
- Undo any version.

### Fixed
- A crash.

## 0.1.0 - 2026-11-01

- First release.
"""


def test_section_is_the_text_up_to_the_next_version():
    got = rn.section(CHANGELOG, "0.2.0")
    assert got == "### For musicians\n- Undo any version.\n\n### Fixed\n- A crash.\n"


def test_last_section_runs_to_the_end():
    assert rn.section(CHANGELOG, "0.1.0") == "- First release.\n"


def test_missing_or_empty_section():
    assert rn.section(CHANGELOG, "0.3.0") is None
    assert rn.section(CHANGELOG, "0.1") is None  # not a prefix match
    assert rn.section("## 1.0.0\n\n## 0.9.0\nx\n", "1.0.0") is None


def test_bracketed_heading():
    assert rn.section("## [1.0.0] - 2027-01-01\nhi\n", "1.0.0") == "hi\n"


def test_main(tmp_path, capsys):
    p = tmp_path / "CHANGELOG.md"
    p.write_text(CHANGELOG, encoding="utf-8")
    assert rn.main(["v0.1.0", str(p)]) == 0
    assert capsys.readouterr().out == "- First release.\n"
    assert rn.main(["0.9.0", str(p)]) == 1
    assert rn.main(["0.1.0", str(tmp_path / "none.md")]) == 1
    assert rn.main([]) == 2
