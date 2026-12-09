"""PyInstaller entry point for TDM.exe: the GUI, or the CLI when given a subcommand."""

import sys

from tdm.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
