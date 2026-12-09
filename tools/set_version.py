"""Set the TDM version everywhere it is written down.

    python tools/set_version.py 1.2.0      (a leading "v" is ignored, so a tag works too)

Updates tdm/__init__.py, pyproject.toml, packaging/installer.iss and both extension manifests.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FILES = [
    ("tdm/__init__.py", r'(__version__ = ")[^"]*(")'),
    ("pyproject.toml", r'(?m)(^version = ")[^"]*(")'),
    ("packaging/installer.iss", r'(#define AppVersion ")[^"]*(")'),
    ("extension/manifest.json", r'("version":\s*")[^"]*(")'),
    ("extension/manifest.firefox.json", r'("version":\s*")[^"]*(")'),
]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    version = argv[0].strip().lstrip("vV")
    if not re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?", version):
        print(f"Not a version: {argv[0]!r} (expected 1.2.3 or v1.2.3)")
        return 2
    numeric = version.split("-")[0]  # browsers only accept dotted numbers
    for rel, pattern in FILES:
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        value = numeric if rel.startswith("extension/") else version
        new, n = re.subn(pattern, lambda m: f"{m.group(1)}{value}{m.group(2)}", text, count=1)
        if n != 1:
            print(f"version not found in {rel}")
            return 1
        path.write_text(new, encoding="utf-8")
        print(f"{rel}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
