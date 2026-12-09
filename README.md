# TDM — Download Manager

TDM is a fast desktop download manager: up to 32 connections per file, pause/resume that survives crashes and reboots, queues with a scheduler, and a browser extension that takes over downloads from Chrome, Edge, Opera, Brave and Firefox.

- **Design:** [docs/DESIGN.md](docs/DESIGN.md) — every window and how it behaves
- **Plan:** [docs/PLAN.md](docs/PLAN.md) — architecture, engine design, phases

---

## User guide

### Install and run (from source)

Requires Python 3.12+.

```sh
python -m venv .venv
.venv\Scripts\activate            # Windows   (source .venv/bin/activate elsewhere)
pip install -e ".[dev]"
tdm                                # or: python -m tdm
```

Only one TDM runs at a time: starting it again brings the open window to the front.

### Downloading

- **Add URL** (Ctrl+N) — paste an address (copied links are filled in for you). Tick *Use authorization* for sites that need a login.
- **Download File Info** — check the name, category and folder, then **Start Download**, or **Download Later** to put it in a queue.
- **Progress window** — speed, time left and a bar per connection. **Pause** keeps everything downloaded so far; **Resume** carries on, even after restarting the computer.
- Double-click a finished file to open it, or an unfinished one to see its progress.
- Copying a link to a file type TDM captures (zip, exe, mp4 …) opens Add URL automatically (Options → General → *Monitor clipboard*).

### Categories and queues

- Files are sorted into **Compressed, Documents, Music, Programs, Video** by extension, each with its own folder. Right-click the category tree to add or edit categories.
- **Queues** download files one after another (or several at a time). Drag downloads from the list onto a queue in the tree.
- **Scheduler** — start and stop a queue at set times on chosen days, retry failed files, and exit TDM or shut down / sleep / hibernate when the queue finishes (with a 30-second countdown you can cancel).

### Browser integration

1. Build the extension: `python tools/make_icons.py` then `python tools/build_extension.py`.
2. **Chrome / Edge / Opera / Brave:** open `chrome://extensions`, turn on *Developer mode*, *Load unpacked* → `extension/dist/chrome`. Copy the extension ID it shows.
3. **Firefox:** `about:debugging` → *This Firefox* → *Load Temporary Add-on* → `extension/dist/firefox/manifest.json`.
4. Register the native messaging host so the browser can start TDM:
   ```sh
   tdm install-host --chrome-id <extension id>
   ```
   (The installer does this for you. Without the host, the extension still works while TDM is running, through TDM's local port.)

Then:
- Downloads of captured file types go to TDM automatically, with your cookies and referrer, so logged-in downloads work. **Hold Alt** while clicking to let the browser download instead.
- Right-click a link → **Download with TDM**; right-click a page → **Download all links with TDM**; right-click a video → **Download video with TDM**.
- A **Download with TDM** button appears above playing videos that have a direct (non-DRM) source.
- The toolbar popup turns capture on/off, turns it off for the current site, and shows whether TDM is running.

If a link expires (the server answers 403/404/410), the download shows **Link expired**: choose **Refresh download address**, click the download link in the browser again, and TDM swaps in the new address and continues.

### Command line

```sh
tdm get <url> [-c 16] [-o folder] [-n name] [-l 500] [-H "Cookie: a=b"] [--sha256 HEX] [--restart]
tdm add <url>                       # send to the running app
tdm install-host --chrome-id <id>   # register the browser host
tdm uninstall-host
```

`tdm get` shows a progress bar. Press **Ctrl+C** to pause; run the same command again to resume.

### Keyboard shortcuts

| Key | Action | Key | Action |
|---|---|---|---|
| Ctrl+N | Add URL | Ctrl+R | Resume selected |
| Enter | Open file / progress window | Ctrl+S | Stop selected |
| Del | Delete selected | Ctrl+Shift+S | Stop all |
| Ctrl+A | Select all | F2 | Move/Rename |
| Ctrl+F | Find | Alt+Enter | Properties |

### Where things are kept

| What | Where |
|---|---|
| Download list, queues, settings | `%APPDATA%\TDM\tdm.db` (SQLite) |
| Logs and crash logs | `%APPDATA%\TDM\logs\` |
| Partial downloads | `<file>.tdmpart` + `<file>.tdm` (resume state) next to the file, or in the temporary folder from Options |
| Passwords (site logins, proxy) | The system keyring |

### Updates

The installed app checks GitHub Releases for a newer version about 20 seconds after it starts, and again every 6 hours. When it finds one, it downloads the installer in the background and checks its SHA-256. Once no download is running, TDM quits, installs the update silently and starts again; unfinished downloads resume. **Help > Check for updates** checks right away and asks before installing. **Options > Updates** can turn off the automatic check or the automatic install, change the repository, and hold an access token (only needed when the repository is private; it is kept in Windows Credential Manager). A copy run from source never installs updates; it only reports that one is available.

On macOS the data folder is `~/Library/Application Support/TDM`, on Linux `~/.local/share/tdm`. Set `TDM_HOME` to use another folder.

---

## Developer guide

### Layout

```
tdm/
├── engine/        probe, segments, workers, Download orchestration, rate limiter, .tdm state
├── manager/       DownloadManager (list, max active, retries, events), queues, scheduler, categories
├── integration/   IPC server, native messaging host, clipboard monitor, autostart
├── storage/       SQLite schema + migrations, settings, keyring credentials
├── gui/           PySide6 windows, models, icons (drawn in code), themes
├── cli.py         command line
└── app.py         desktop entry point
extension/         Manifest V3 extension (manifest.json for Chromium, manifest.firefox.json for Firefox)
packaging/         PyInstaller spec, Inno Setup script, icon
tools/             icon generator, extension builder
tests/             pytest suite with a local Range/fault-injection HTTP server
```

### How it fits together

- The **engine** is pure asyncio + aiohttp. `Download.run()` probes the URL, pre-allocates `<file>.tdmpart`, starts N workers that each fetch a byte range, and splits the largest remaining segment whenever a worker becomes free. Progress is saved to the `.tdm` sidecar every 2 s and on pause/error, so a killed process resumes where the sidecar left off. A server that ignores `Range` falls back to one connection.
- The **manager** owns all downloads inside one event loop: it enforces *max simultaneous downloads*, runs queues, and emits events (`added`, `changed`, `complete`, `failed`, `queue_finished` …).
- The **GUI** runs the loop in a background thread (`gui/bridge.py`). Calls go into the loop with `ctx.call(...)`; events come back to the Qt thread through a signal. The list refreshes from `manager.snapshot()` every 500 ms.
- **Browser → app:** extension → `tdm-host` (native messaging, length-prefixed JSON on stdin/stdout) → `POST 127.0.0.1:47321/api` with a random token from `ipc.json`. The extension can also post to `/ext` directly; that endpoint only accepts requests whose `Origin` is a browser extension.

### Tests

```sh
pytest                    # all tests (GUI tests run offscreen)
pytest tests/test_engine.py -q
```

The suite covers byte-exact downloads (1-byte, odd sizes, 0-byte), servers without range support, unknown sizes, redirects, random disconnects, pause/resume, hard kill + resume of the CLI (SHA-256 match), truncated sidecars, files that change on the server, links expiring mid-download, the speed limiter, checksum checks, the manager (max active, queues, crash recovery), the scheduler, IPC security, native message framing and GUI smoke tests.

### Packaging (Windows)

```sh
pip install -e .[dev]                     # includes PyInstaller
winget install JRSoftware.InnoSetup       # Inno Setup 6, once
python tools/build_installer.py           # -> packaging/Output/TDM-Setup-<version>.exe + SHA256SUMS.txt
```

`build_installer.py` runs PyInstaller (`packaging/tdm.spec` -> `dist/TDM/TDM.exe` + `tdm-host.exe`), then Inno Setup with the version from `tdm/__init__.py`. Set `SIGN_PFX` and `SIGN_PFX_PASSWORD` to sign the executables with signtool.

The installer registers the native messaging host for Chrome, Edge and Firefox and can add TDM to Windows startup. Sign the installer before distributing it; UPX packing is off to avoid antivirus false positives.

### Releasing an update

`.github/workflows/release.yml` publishes a release whenever a version tag is pushed:

```sh
git tag v1.1.0
git push origin v1.1.0
```

The workflow writes the tag's version into the code (`tools/set_version.py`), runs the tests, builds the installer and the browser extension zips, and creates the GitHub Release with `TDM-Setup-1.1.0.exe` and `SHA256SUMS.txt` attached. Installed copies then update themselves. It uses the built-in `GITHUB_TOKEN`; add the repository secrets `SIGN_PFX_BASE64` (a base64-encoded code-signing .pfx) and `SIGN_PFX_PASSWORD` to sign the builds. Tags with a suffix such as `v1.2.0-beta.1` become pre-releases, which the app skips.

### Not in this version

- Translations: UI strings are English only and the Language menu has one entry; right-to-left layouts are not wired up.
- Taskbar button progress (the window title shows the percentage instead).
- The Grabber (planned for v2), torrents, DRM-protected or encrypted streams.
