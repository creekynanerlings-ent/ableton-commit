"""The engine's entry point when frozen (PyInstaller): dcm."""

import sys

from dawcommit.cli.main import main

if __name__ == "__main__":
    sys.exit(main())
