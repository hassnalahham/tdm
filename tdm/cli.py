"""Command-line interface.

    tdm                         start the desktop app
    tdm gui [--minimized]       start the desktop app
    tdm get URL [-c 16] [-o DIR] [--name NAME] [--limit KBPS] [-H "Header: value"] [--sha256 HEX]
    tdm add URL                 send a URL to the running app
    tdm install-host --chrome-id ID [--chrome-id ID ...]
    tdm uninstall-host
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

from tdm import __version__


def _progress_line(d) -> str:
    from tdm.util import format_eta, format_size, format_speed

    done = d.downloaded
    if d.size:
        pct = done / d.size * 100
        bar_w = 30
        filled = int(bar_w * done / d.size)
        bar = "#" * filled + "-" * (bar_w - filled)
        eta = format_eta(d.eta)
        return (f"\r[{bar}] {pct:6.2f}%  {format_size(done)} / {format_size(d.size)}  "
                f"{format_speed(d.speed):>12}  {eta:<14}  {len(d.connections)} conn ")
    return f"\r{format_size(done)}  {format_speed(d.speed):>12}  "


async def _get(args: argparse.Namespace) -> int:
    from tdm.engine.download import Download
    from tdm.engine.errors import DownloadError, FileChangedError

    headers = {}
    for h in args.header or []:
        k, _, v = h.partition(":")
        headers[k.strip()] = v.strip()
    d = Download(
        args.url,
        save_dir=args.output,
        filename=args.name,
        connections=args.connections,
        headers=headers,
        speed_limit=args.limit * 1024 if args.limit else 0,
        checksum=("sha256", args.sha256) if args.sha256 else None,
        restart=args.restart,
    )
    task = asyncio.create_task(d.run())
    try:
        while not task.done():
            sys.stdout.write(_progress_line(d))
            sys.stdout.flush()
            await asyncio.wait({task}, timeout=0.5)
        path = task.result()
    except asyncio.CancelledError:
        d.pause()
        await asyncio.gather(task, return_exceptions=True)
        print(f"\nPaused at {d.downloaded} bytes. Run the same command again to resume.")
        return 130
    except FileChangedError as e:
        print(f"\n{e}. Use --restart to download it again.")
        return 2
    except DownloadError as e:
        print(f"\nError: {e}")
        return 1
    except Exception as e:  # network errors etc.
        print(f"\nError: {e or type(e).__name__}")
        return 1
    sys.stdout.write(_progress_line(d) + "\n")
    print(f"Saved to {path}")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    if not 1 <= args.connections <= 32:
        print("--connections must be between 1 and 32")
        return 2
    try:
        return asyncio.run(_get(args))
    except KeyboardInterrupt:  # _get already printed where it paused
        return 130


def cmd_add(args: argparse.Namespace) -> int:
    from tdm.integration.host import forward

    reply = forward({"action": "add", "url": args.url})
    print("Sent to TDM" if reply.get("ok") else f"Error: {reply.get('error')}")
    return 0 if reply.get("ok") else 1


def cmd_install_host(args: argparse.Namespace) -> int:
    from tdm.integration.host import install
    from tdm.paths import db_path
    from tdm.storage.db import Database
    from tdm.storage.settings import Settings

    ids = list(args.chrome_id or [])
    db = Database(db_path())
    settings = Settings(db)
    if not ids:
        ids = settings.get("native_host_extension_ids") or []
    else:
        settings.set("native_host_extension_ids", ids)
    db.close()
    if not ids:
        print("Note: no --chrome-id given; Chrome/Edge will refuse the host until an extension ID is added.")
    for line in install(ids):
        print(line)
    return 0


def cmd_uninstall_host(args: argparse.Namespace) -> int:
    from tdm.integration.host import uninstall

    uninstall()
    print("Native messaging host removed.")
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    from tdm.app import run

    return run(minimized=getattr(args, "minimized", False), urls=getattr(args, "urls", None) or [])


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tdm", description="TDM download manager")
    p.add_argument("--version", action="version", version=f"TDM {__version__}")
    sub = p.add_subparsers(dest="cmd")

    g = sub.add_parser("get", help="download a URL from the command line")
    g.add_argument("url")
    g.add_argument("-c", "--connections", type=int, default=8, help="parallel connections (1-32)")
    g.add_argument("-o", "--output", type=Path, default=Path.cwd(), help="folder to save to")
    g.add_argument("-n", "--name", help="file name (default: from the server)")
    g.add_argument("-l", "--limit", type=int, default=0, help="speed limit in KB/s")
    g.add_argument("-H", "--header", action="append", help='extra header, e.g. "Cookie: a=b"')
    g.add_argument("--sha256", help="verify the file against this SHA-256")
    g.add_argument("--restart", action="store_true", help="ignore saved progress and start over")
    g.set_defaults(func=cmd_get)

    a = sub.add_parser("add", help="send a URL to the running app")
    a.add_argument("url")
    a.set_defaults(func=cmd_add)

    ui = sub.add_parser("gui", help="start the desktop app")
    ui.add_argument("--minimized", action="store_true")
    ui.add_argument("urls", nargs="*")
    ui.set_defaults(func=cmd_gui)

    ih = sub.add_parser("install-host", help="register the browser native messaging host")
    ih.add_argument("--chrome-id", action="append", help="Chrome/Edge extension ID (repeatable)")
    ih.set_defaults(func=cmd_install_host)

    uh = sub.add_parser("uninstall-host", help="remove the native messaging host registration")
    uh.set_defaults(func=cmd_uninstall_host)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--minimized":
        argv = ["gui", *argv]
    args = build_parser().parse_args(argv)
    if not getattr(args, "cmd", None):
        return cmd_gui(args)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
