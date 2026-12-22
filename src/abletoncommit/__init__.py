"""Ableton Commit: version control for Ableton Live projects (a Python port of R3V)."""

# The version: written only here. pyproject.toml, the plug-in (CMake) and
# both installers read it from this line.
__version__ = "0.1.0"

# The R3V release whose formats and .r3v.yaml this port reads and writes: a
# project whose rules say they need a newer R3V is refused.
R3V_COMPATIBLE = "0.3.0"
