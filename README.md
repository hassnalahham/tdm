<p align="center">
  <img src="docs/TDM%20-%20Download%20Manager%20Showcase.png" alt="TDM - Download Manager: the main window with a download in progress" width="100%">
</p>

<h1 align="center">TDM — Download Manager</h1>

<p align="center">
  <b>Fast · Simple · Powerful</b><br>
  A free download manager for Windows that splits every file into parts and downloads them at the same time.
</p>

<p align="center">
  <a href="https://github.com/hassnalahham/tdm/releases/latest"><b>⬇ Download the latest version</b></a>
</p>

---

## Why TDM?

- **⚡ High-speed downloads.** TDM opens up to 32 connections per file and keeps all of them busy until the end, so it gets your connection's full speed even from slow servers.
- **⏸ Pause and resume anytime.** Stop a download and carry on later, even after closing TDM, a crash or a restart. Nothing already downloaded is lost.
- **🗂 Organized files.** Downloads are sorted into Compressed, Documents, Music, Programs and Video, each with its own folder.
- **⏰ Scheduled downloads.** Queues download files one after another. The scheduler can start them at night and shut down the computer when they finish.
- **🌐 Browser integration.** An extension for Chrome, Edge, Opera, Brave and Firefox sends your downloads to TDM, including ones that need you to be logged in.
- **🔄 Automatic updates.** New versions download and install themselves.

## Download and install

1. Go to the [latest release](https://github.com/hassnalahham/tdm/releases/latest) and download **`TDM-Setup-<version>.exe`**.
2. Run it. Windows may show **"Windows protected your PC"**, because the installer isn't signed yet. Click **More info**, then **Run anyway**.
3. Choose whether to add a desktop shortcut and to start TDM with Windows, then click **Install**.

TDM runs on Windows 10 and 11. By default it installs for your user only, so it doesn't need administrator rights.

### Add the browser extension (optional)

The same release page has the extension: **`tdm-chrome.zip`** for Chrome, Edge, Opera and Brave, and **`tdm-firefox.zip`** for Firefox.

- **Chrome / Edge / Opera / Brave:** unzip `tdm-chrome.zip` into a folder you'll keep. Open `chrome://extensions` (or `edge://extensions`), turn on **Developer mode**, click **Load unpacked** and pick that folder.
- **Firefox:** open `about:debugging`, click **This Firefox**, then **Load Temporary Add-on**, and pick `manifest.json` inside the unzipped `tdm-firefox.zip`. Firefox removes temporary add-ons when it closes.

The extension works whenever TDM is running.

## How to use TDM

### Download a file

1. Click **Add URL** (or press **Ctrl+N**) and paste the link. If you copied a download link, TDM notices it and fills it in for you.
2. Check the file name, category and folder, then click **Start Download**. **Download Later** puts it in a queue instead.
3. A progress window shows the speed, the time left and what each connection is doing. Use **Pause** and **Resume** whenever you like.
4. When it finishes, click **Open** or **Open folder**.

With the browser extension installed, just click download links as usual and TDM takes over. **Hold Alt** while clicking to let the browser download it instead. You can also right-click a link and choose **Download with TDM**, or right-click a page and choose **Download all links with TDM**.

### Find your files

The **Categories** panel on the left filters the list: **Unfinished**, **Finished**, or a type such as **Video**. Double-click a finished download to open it, or an unfinished one to see its progress. **Ctrl+F** searches by name.

### Queues and the scheduler

Drag downloads onto **Main queue** in the left panel, then click **Start Queue**. Open **Scheduler** to start a queue at a set time on chosen days, retry failed files, and exit TDM or shut down, sleep or hibernate the computer when the queue finishes. You get 30 seconds to cancel.

### Limit the speed

Turn on **Speed limiter** from the tray icon menu, or from the progress window of a single download, when you need bandwidth for something else.

### When a link expires

Some sites give download links that stop working after a while. If that happens, the download shows **Link expired**. Right-click it, choose **Refresh download address**, then click the download link on the website again. TDM picks up the new link and continues from where it stopped.

### Updates

TDM checks for a new version when it starts and every few hours. When one is available, it downloads it in the background and installs it as soon as nothing is downloading. TDM restarts by itself and unfinished downloads carry on. To check now, use **Help → Check for updates**. To turn automatic updates off, go to **Options → Updates**.

### Keyboard shortcuts

| Key | Action | Key | Action |
|---|---|---|---|
| Ctrl+N | Add URL | Ctrl+R | Resume selected |
| Enter | Open file / progress window | Ctrl+S | Stop selected |
| Del | Delete selected | Ctrl+Shift+S | Stop all |
| Ctrl+A | Select all | F2 | Move/Rename |
| Ctrl+F | Find | Alt+Enter | Properties |

### Where your data is kept

| What | Where |
|---|---|
| Download list, queues, settings | `%APPDATA%\TDM\tdm.db` |
| Logs and crash reports | `%APPDATA%\TDM\logs\` |
| Unfinished downloads | `<file>.tdmpart` and `<file>.tdm` next to the file, or in the temporary folder set in Options |
| Saved passwords (site logins, proxy) | Windows Credential Manager |

## Questions

**Is it free?** Yes, completely.

**Why isn't TDM faster than my connection?** Nothing can download faster than your internet plan, and some servers limit the speed of each user. On large files TDM reaches the full line speed. Small files spend a moment connecting before the data starts flowing.

**Can it download videos from streaming sites?** It can download videos that have a direct file link. Videos protected by DRM, or streamed in encrypted pieces, aren't supported.

**I uninstalled TDM. Are my files gone?** No. Downloaded files stay in your folders. Uninstalling removes only the program.

---

## For developers

### Run from source

Requires Python 3.12+.

```sh
python -m venv .venv
.venv\Scripts\activate            # Windows   (source .venv/bin/activate elsewhere)
pip install -e ".[dev]"
tdm                                # or: python -m tdm
```

Only one TDM runs at a time: starting it again brings the open window to the front. A copy run from source never installs updates; it only reports that one is available.

### Command line

```sh
tdm get <url> [-c 16] [-o folder] [-n name] [-l 500] [-H "Cookie: a=b"] [--sha256 HEX] [--restart]
tdm add <url>                       # send to the running app
tdm install-host --chrome-id <id>   # register the native messaging host for an extension ID
tdm uninstall-host
```

`tdm get` shows a progress bar. Press **Ctrl+C** to pause; run the same command again to resume.

### Browser extension from source

`python tools/make_icons.py` then `python tools/build_extension.py` builds `extension/dist/chrome` and `extension/dist/firefox`. To let the browser start TDM through native messaging, register the host with the extension's ID: `tdm install-host --chrome-id <id>`. Without the host, the extension talks to the running app through its local port.

### Data folder

The data folder is `%APPDATA%\TDM` on Windows, `~/Library/Application Support/TDM` on macOS and `~/.local/share/tdm` on Linux. Set `TDM_HOME` to use another folder. **Options → Updates** can change the update repository and hold an access token for a private one (kept in the keyring).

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

### Design documents

- [docs/DESIGN.md](docs/DESIGN.md): every window and how it behaves
- [docs/PLAN.md](docs/PLAN.md): architecture, engine design, phases

### Not in this version

- Translations: UI strings are English only and the Language menu has one entry; right-to-left layouts are not wired up.
- Taskbar button progress (the window title shows the percentage instead).
- The Grabber (planned for v2), torrents, DRM-protected or encrypted streams.
