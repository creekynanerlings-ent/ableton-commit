"""The engine's entry point when frozen (PyInstaller): acm."""

import sys

from abletoncommit.cli.main import main

if __name__ == "__main__":
    sys.exit(main())
