# TDM — Project Plan

**TDM** is a fast, multi-connection desktop download manager with pause/resume, a download queue, a scheduler, and browser integration that takes over downloads from Chrome / Edge / Firefox.

The interface layout follows the classic download-manager style (toolbar, category sidebar, download list, per-download progress window). TDM uses its own name, icons, colours and artwork.

---

## 1. Goals

| Goal | Target |
|---|---|
| Speed | Up to 32 parallel connections per file, dynamic segmentation |
| Reliability | Resume after pause, crash, reboot, or network loss |
| Integration | Catch downloads from Chromium browsers and Firefox automatically |
| Usability | Familiar UI: toolbar, categories, list, progress window |
| Footprint | < 80 MB RAM idle, single installer, starts in < 2 s |

### Non-goals (v1)
- Downloading DRM-protected or encrypted streams
- Torrent / P2P support
- Mobile apps

---

## 2. Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| Download engine | `asyncio` + `aiohttp` |
| Storage | SQLite (download list, history, settings) + `.tdm` JSON sidecar per active download (segment state) |
| GUI | PySide6 (Qt 6) |
| Browser extension | JavaScript, Manifest V3 (Chrome / Edge); WebExtension port for Firefox |
| Extension ↔ app | Chrome Native Messaging (stdin/stdout JSON) + local fallback on `127.0.0.1` |
| Packaging | PyInstaller → Inno Setup installer (Windows); `.app` / AppImage later |
| Tests | `pytest`, `pytest-asyncio`, local test HTTP server with Range support |

---

## 3. Architecture

```
┌───────────────────────┐      native messaging       ┌──────────────────────────┐
│  Browser Extension    │ ─────────────────────────▶  │  TDM Host (bridge exe)   │
│  - catch downloads    │  {url, cookies, referrer,   │  forwards to running app │
│  - video detection    │   user-agent, filename}     └────────────┬─────────────┘
└───────────────────────┘                                          │ local IPC
                                                                   ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                               TDM Desktop App                                │
│  ┌────────────┐   ┌──────────────────┐   ┌────────────┐   ┌───────────────┐  │
│  │  GUI (Qt)  │◀─▶│ Download Manager │◀─▶│ Scheduler  │   │ Clipboard     │  │
│  │            │   │ queue, limits,   │   │ & Queues   │   │ Monitor       │  │
│  └────────────┘   │ retries, events  │   └────────────┘   └───────────────┘  │
│                   └────────┬─────────┘                                       │
│                            ▼                                                 │
│                   ┌──────────────────┐        ┌───────────────────────────┐  │
│                   │ Download Engine  │──────▶ │ Storage (SQLite + .tdm)   │  │
│                   │ segments/workers │        └───────────────────────────┘  │
│                   └──────────────────┘                                       │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Module layout

```
tdm/
├── engine/
│   ├── probe.py          # HEAD/GET probe: size, ranges, filename, final URL
│   ├── segment.py        # Segment model + dynamic splitting
│   ├── worker.py         # One connection downloading one segment
│   ├── download.py       # Orchestrates workers for one file
│   ├── ratelimit.py      # Token-bucket speed limiter (global + per download)
│   └── state.py          # Save/load .tdm sidecar
├── manager/
│   ├── manager.py        # All downloads, max active, events
│   ├── queue.py          # Named queues (Main, Synchronization, custom)
│   ├── scheduler.py      # Start/stop times, on-complete actions
│   └── categories.py     # Extension → category → save folder
├── integration/
│   ├── host.py           # Native messaging host
│   ├── ipc.py            # Local socket server inside the app
│   └── clipboard.py      # Clipboard URL watcher
├── storage/
│   ├── db.py             # SQLite schema + migrations
│   └── settings.py
├── gui/
│   ├── main_window.py
│   ├── add_url_dialog.py
│   ├── file_info_dialog.py
│   ├── progress_window.py
│   ├── complete_dialog.py
│   ├── options_dialog.py
│   ├── scheduler_dialog.py
│   ├── tray.py
│   └── widgets/segment_bar.py
├── cli.py                # Command-line interface (Phase 1)
└── app.py                # Entry point
extension/
├── manifest.json
├── background.js
├── content.js            # Video detection + floating button
└── popup.html / popup.js
```

---

## 4. Download Engine Design

### 4.1 Probe
1. Send `HEAD` (fall back to `GET` with `Range: bytes=0-0` if `HEAD` fails).
2. Follow redirects; record final URL.
3. Read `Content-Length`, `Accept-Ranges`, `Content-Disposition`, `Content-Type`, `ETag`, `Last-Modified`.
4. Resume capability = server answered `206` to the range probe **or** advertised `Accept-Ranges: bytes`.

### 4.2 Segmentation
- Pre-allocate the output file (`filename.ext.tdmpart`) to the full size.
- Start with `N` segments (default 8, max 32).
- **Dynamic splitting:** when a worker finishes, find the segment with the most bytes remaining; if remaining > `min_split` (default 1 MB), split it in half and give the second half to the free worker.
- Unknown size or no range support → single connection, no resume.

### 4.3 Workers
- Each worker sends `Range: bytes=start-end` and writes at `offset` with `os.pwrite` (or seek+write under a lock on Windows).
- Writes are buffered (256 KB) and flushed regularly.
- Per-connection retry with exponential backoff (1 s, 2 s, 4 s … max 30 s, 10 attempts).
- Verify response is `206` with matching `Content-Range`; if the server sends `200`, fall back to a single connection.

### 4.4 State and resume
`.tdm` sidecar, saved every 2 s and on pause:

```json
{
  "url": "https://example.com/file.zip",
  "final_url": "https://cdn.example.com/file.zip",
  "size": 104857600,
  "etag": "\"abc123\"",
  "last_modified": "Tue, 08 Dec 2026 10:00:00 GMT",
  "headers": { "Cookie": "...", "Referer": "...", "User-Agent": "..." },
  "segments": [
    { "start": 0, "end": 13107199, "done": 13107200 },
    { "start": 13107200, "end": 26214399, "done": 4521984 }
  ]
}
```

- On resume: re-probe; if `ETag`/size changed → warn "file changed on server", offer restart.
- Expired link (`403`/`404`/`410`) → status **"Link expired"**, enable **Refresh Download Address** (user re-clicks the link in the browser; TDM matches it by file name and size and swaps the URL).

### 4.5 Completion
- Rename `.tdmpart` → final name (auto-rename `file (2).zip` on conflict).
- Optional checksum check (MD5/SHA-256) if the user supplies one.
- Optional virus scan command, open folder, or show the Download Complete dialog.

### 4.6 Speed limiter
- Token bucket shared globally, plus optional per-download bucket.
- Settings: "Speed Limiter" on/off in the tray and per-download tab.

---

## 5. Browser Integration

### 5.1 Extension (Manifest V3)
- Permissions: `downloads`, `cookies`, `webRequest`, `nativeMessaging`, `contextMenus`, `storage`, host permissions `<all_urls>`.
- `chrome.downloads.onDeterminingFilename` / `onCreated`:
  - If the file extension is in the user's capture list **and** the file is larger than the minimum size (default 0) → `chrome.downloads.cancel()` and send the job to TDM.
  - Hold **Alt** while clicking to let the browser download normally (bypass).
- Collect `cookies` for the URL domain, `referrer`, `userAgent`, suggested filename.
- Context menu: **"Download with TDM"**, **"Download all links with TDM"**.
- Content script: detect `<video>`/`<audio>` sources and direct media files from network requests; show a floating **"Download with TDM"** button above the player (only for non-DRM, direct, or HLS-unencrypted sources).
- If the TDM app is not running, the host launches it.

### 5.2 Native messaging host
- Small executable `tdm-host.exe` registered in the registry:
  `HKCU\Software\Google\Chrome\NativeMessagingHosts\com.tdm.host`
  (plus Edge and Firefox equivalents).
- Receives length-prefixed JSON on stdin and forwards it to the app over a local named pipe / `127.0.0.1` socket with a random token.

### 5.3 Clipboard monitor
- Watch the clipboard; if a URL ending in a captured extension appears, show the **Add URL** dialog (optional, on by default).

---

## 6. Data Model (SQLite)

```sql
CREATE TABLE downloads (
  id INTEGER PRIMARY KEY,
  url TEXT NOT NULL,
  final_url TEXT,
  filename TEXT NOT NULL,
  save_dir TEXT NOT NULL,
  category TEXT,
  size INTEGER,
  downloaded INTEGER DEFAULT 0,
  status TEXT,          -- queued | downloading | paused | complete | error | link_expired
  resumable INTEGER,
  queue_id INTEGER,
  description TEXT,
  referrer TEXT,
  added_at TEXT,
  last_try_at TEXT,
  completed_at TEXT,
  error TEXT
);

CREATE TABLE queues (
  id INTEGER PRIMARY KEY,
  name TEXT,
  max_parallel INTEGER DEFAULT 1,
  start_time TEXT,
  stop_time TEXT,
  days TEXT,            -- "Mon,Tue,..."
  on_complete TEXT      -- none | exit | sleep | hibernate | shutdown
);

CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
```

---

## 7. Phases and Milestones

### Phase 1 — Engine and CLI (week 1–2)
- [ ] Probe, segments, workers, file pre-allocation
- [ ] Dynamic segmentation
- [ ] Pause (Ctrl+C) and resume from `.tdm` sidecar
- [ ] Retries and backoff
- [ ] `tdm get <url> -c 16 -o folder`
- [ ] Tests against a local Range-capable server (including servers with no range support, mid-download disconnects, and changed files)

**Done when:** a 1 GB file downloads with 16 connections, survives killing the process, and resumes to a byte-identical file (SHA-256 match).

### Phase 2 — Manager and storage (week 3)
- [ ] SQLite schema, download list persistence
- [ ] Max simultaneous downloads, retry policy
- [ ] Categories and per-category save folders
- [ ] Global and per-download speed limiter

### Phase 3 — Desktop GUI (week 4–6)
- [ ] Main window (menu, toolbar, category tree, download list, status bar)
- [ ] Add URL and Download File Info dialogs
- [ ] Progress window with segment bar and connection table
- [ ] Download Complete dialog
- [ ] Tray icon and tray menu
- [ ] Options dialog (all tabs)
- [ ] Light/dark theme

### Phase 4 — Queues and scheduler (week 7)
- [ ] Main queue + custom queues, drag and drop ordering
- [ ] Scheduler dialog: start/stop time, days, on-complete actions
- [ ] Shut down / sleep on completion (with 30 s cancel countdown)

### Phase 5 — Browser integration (week 8–9)
- [ ] Chrome/Edge extension, capture by file type
- [ ] Native messaging host and registry install
- [ ] Cookies/referrer forwarding (logged-in downloads work)
- [ ] Context menu items
- [ ] Floating video button (direct media only)
- [ ] Clipboard monitor
- [ ] Firefox port

### Phase 6 — Polish and release (week 10–11)
- [ ] Refresh Download Address
- [ ] Site logins (saved credentials, stored with OS keyring)
- [ ] Proxy settings (HTTP/SOCKS)
- [ ] Sounds on complete/fail
- [ ] Installer (PyInstaller + Inno Setup), auto-start with Windows
- [ ] Crash logs, update check

---

## 8. Testing Plan

| Area | Tests |
|---|---|
| Engine | Byte-exact output, range edge cases (last byte, 1-byte files), 200-instead-of-206, unknown size, redirects |
| Resume | Kill mid-download, power-loss simulation (truncate sidecar), ETag change |
| Network | Throttled server, random disconnects, slow start, 403 after N seconds (expired link) |
| Manager | Max active limit, queue ordering, scheduler at start/stop times |
| GUI | Manual test checklist + `pytest-qt` smoke tests |
| Extension | Capture list, Alt-bypass, cookie forwarding on a logged-in test site |
| Performance | 32 connections × 4 files without UI lag; RAM idle and under load |

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| Server bans for too many connections | Default 8, per-site connection limit in Options |
| Manifest V3 limits on intercepting downloads | Use `downloads` API (cancel + re-download) rather than blocking webRequest |
| Antivirus flags the PyInstaller exe | Code-sign the installer; avoid UPX packing |
| Cookies for some sites are `HttpOnly`/partitioned | Use `chrome.cookies` API (reads HttpOnly); fall back to browser download if TDM gets 401/403 immediately |
| Legal | No DRM circumvention; no third-party trademarks, logos or icons |

---

## 10. Deliverables
1. `tdm` Python package (engine + manager + GUI)
2. `TDM-Setup-x.y.z.exe` installer
3. TDM browser extension (Chrome/Edge, Firefox)
4. User guide (README) and developer docs
