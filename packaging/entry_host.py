"""PyInstaller entry point for tdm-host.exe (browser native messaging host)."""

from tdm.integration.host import main

if __name__ == "__main__":
    raise SystemExit(main())
