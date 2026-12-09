# TDM — Interface Design

This document describes every TDM window and how they behave. The layout follows the classic Windows download-manager layout people already know (menu bar, big toolbar, category tree on the left, detailed download list, per-download progress window). Name, icons, colours and artwork are TDM's own.

---

## 1. Visual Style

| Element | Spec |
|---|---|
| Overall look | Classic Windows desktop app: dense, practical, information-first |
| Font | Segoe UI 9 pt (lists), 9 pt bold (headings); fallback: system UI font |
| Accent colour | TDM Teal `#0E8A7E` (progress bars, selected items, primary buttons) |
| Progress bar | Teal fill on light grey `#E6E6E6` track, 14 px high, square ends |
| Segment bar | Each connection's downloaded range drawn in teal; active edges in bright `#19C2B0`; pending areas white |
| Status colours | Downloading: teal · Paused: amber `#D99100` · Complete: green `#2E9E3E` · Error: red `#C62828` |
| Toolbar icons | 32×32 flat icons with a label underneath (original TDM icon set) |
| List icons | 16×16 file-type icons from the OS (by extension) |
| Themes | Light (default) and Dark (`#1F1F1F` background, `#2B2B2B` panels) |
| App icon | Teal rounded square with a white downward arrow over the letters "TDM" |

---

## 2. Main Window

Default size 900×560, resizable, remembers size and position.

```
┌────────────────────────────────────────────────────────────────────────────────────┐
│ TDM - Download Manager                                                  ─  □  ✕   │
├────────────────────────────────────────────────────────────────────────────────────┤
│ Tasks   File   Downloads   View   Help                                             │
├────────────────────────────────────────────────────────────────────────────────────┤
│ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐   │
│ │  ＋  │ │  ▶   │ │  ■   │ │ ■■   │ │  🗑  │ │ 🗑✓  │ │  ⚙   │ │  ⏰  │ │  ▶▶  │   │
│ │Add URL│ │Resume│ │ Stop │ │StopAll│ │Delete│ │Del.Co│ │Options│ │Sched.│ │Start Q│  │
│ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘   │
├──────────────────────┬─────────────────────────────────────────────────────────────┤
│ Categories           │ File Name        │ Size    │ Status   │ Time left│ Transfer │
│ ▼ 📁 All Downloads   │──────────────────┼─────────┼──────────┼──────────┼──────────│
│     📦 Compressed    │ 📦 ubuntu.iso    │ 5.70 GB │ 42.15%   │ 3 min 10s│ 12.4 MB/s│
│     📄 Documents     │ 🎵 song.mp3      │ 8.21 MB │ Complete │          │          │
│     🎵 Music         │ 💿 setup.exe     │ 120 MB  │ Paused   │          │          │
│     💿 Programs      │ 🎬 lecture.mp4   │ 900 MB  │ Error    │          │          │
│     🎬 Video         │ 📄 report.pdf    │ —       │ Queued   │          │          │
│ ▼ 📁 Unfinished      │                                                           │
│ ▶ 📁 Finished        │                                                           │
│ ▼ 🗂 Queues          │                                                           │
│     Main queue       │                                                           │
│     Synchronization  │                                                           │
├──────────────────────┴─────────────────────────────────────────────────────────────┤
│ 3 downloading · 1 paused · Total 18.6 MB/s           Speed limiter: Off            │
└────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 Menu bar

| Menu | Items |
|---|---|
| **Tasks** | Add new download… (Ctrl+N) · Add batch download… · Add batch download from clipboard · Export / Import download list · Exit |
| **File** | Open (Enter) · Open with… · Open folder · Move/Rename (F2) · Redownload · Delete (Del) · Properties (Alt+Enter) |
| **Downloads** | Resume · Stop · Stop all · Delete all completed · Find… (Ctrl+F) · Scheduler… · Start queue ▸ · Stop queue ▸ · Speed limiter ▸ · Options… |
| **View** | Hide/show categories · Toolbar ▸ (large/small buttons, show labels) · Arrange files ▸ (by name, size, status, date) · Columns… · Theme ▸ (Light/Dark) · Language ▸ |
| **Help** | User guide · Check for updates · About TDM |

### 2.2 Toolbar
Buttons in order: **Add URL**, **Resume**, **Stop**, **Stop All**, **Delete**, **Delete Completed**, **Options**, **Scheduler**, **Start Queue**, **Stop Queue**, **Grabber** (v2).
- Resume/Stop/Delete are disabled when nothing suitable is selected.
- Start/Stop Queue have a ▾ dropdown listing queues.

### 2.3 Categories tree
- **All Downloads** → Compressed, Documents, Music, Programs, Video (+ user categories)
- **Unfinished** → same sub-categories
- **Finished** → same sub-categories
- **Queues** → Main queue, Synchronization queue, user queues
- Right-click a category: Add category, Edit category (name, file extensions, default folder), Delete.
- Dragging downloads onto a queue adds them to that queue.

### 2.4 Download list
Columns (all sortable, resizable, can be shown/hidden):
**File Name · Size · Status · Time left · Transfer rate · Last Try Date · Description · Save To · Q** (queue position)

- Status shows a percentage while downloading (e.g. `42.15%`), otherwise *Queued*, *Paused*, *Complete*, *Error*, *Link expired*.
- A thin progress bar is drawn behind the Status cell.
- Double-click: complete → open file; unfinished → open its progress window.
- Multi-select with Shift/Ctrl.
- **Right-click menu:** Open · Open with… · Open folder · Resume · Stop · Redownload · Refresh download address · Move/Rename · Delete · Add to queue ▸ · Delete from queue · Copy URL · Properties.

### 2.5 Status bar
Left: counts by state and total speed. Right: speed limiter state (click to toggle).

---

## 3. Add URL Dialog

Opened by toolbar **Add URL** or Ctrl+N. If the clipboard contains a URL, it is pre-filled.

```
┌──────────────────────────────────────────────────────┐
│ Enter new address to download                    ✕   │
├──────────────────────────────────────────────────────┤
│ Address: [https://example.com/file.zip          ▾ ]  │
│ ☐ Use authorization                                  │
│    Login: [__________]  Password: [__________]       │
│                                                      │
│                              [  OK  ]  [ Cancel ]    │
└──────────────────────────────────────────────────────┘
```
OK → probes the URL → opens the **Download File Info** dialog.

---

## 4. Download File Info Dialog

Shown before every new download (unless "Don't show this dialog" is set in Options).

```
┌──────────────────────────────────────────────────────────────────┐
│ Download File Info                                           ✕   │
├──────────────────────────────────────────────────────────────────┤
│  📦  URL:      [https://example.com/files/ubuntu.iso          ]  │
│      Category: [Compressed        ▾]  [ ＋ ]                    │
│      Save As:  [D:\Downloads\Compressed\ubuntu.iso       ] [...] │
│      ☐ Remember this path for "Compressed" category             │
│      Description: [________________________________________]    │
│                                                                  │
│      File size: 5.70 GB          Resume support: Yes             │
│                                                                  │
│  [ Download Later ▾ ]          [ Start Download ]  [ Cancel ]    │
└──────────────────────────────────────────────────────────────────┘
```
- Category auto-selected by file extension; changing it updates the Save As folder.
- **Download Later** adds to the Main queue (dropdown chooses another queue).
- Duplicate URL or file name → prompt: *Add with a numbered name · Overwrite · Resume existing · Show existing*.

---

## 5. Download Progress Window

One small window per active download (can be disabled in Options). Default 460×330; expands to ~460×520 with **Show details**.

```
┌──────────────────────────────────────────────────────────────┐
│ 42% ubuntu.iso                                       ─   ✕   │
├──────────────────────────────────────────────────────────────┤
│ [ Download status ] [ Speed Limiter ] [ Options on completion ]│
│──────────────────────────────────────────────────────────────│
│ https://example.com/files/ubuntu.iso                         │
│                                                              │
│ Status          Receiving data...                            │
│ File size       5.70 GB                                      │
│ Downloaded      2.40 GB (42.15 %)                            │
│ Transfer rate   12.40 MB/sec                                 │
│ Time left       3 min 10 sec                                 │
│ Resume capability   Yes                                      │
│                                                              │
│ ███████████████████░░░░░░░░░░░░░░░░░░░░░░░░░░                │
│                                                              │
│ [ « Hide details ]                    [ Pause ]  [ Cancel ]  │
│──────────────────────────────────────────────────────────────│
│ Start positions and download progress by connections         │
│ ██▌░░░███▌░░███▌░░░██▌░░░███▌░░░██▌░░███▌░░░██▌░░            │
│ ┌────┬─────────────┬────────────────────────┐                │
│ │ N. │ Downloaded  │ Info                   │                │
│ │ 1  │ 312.5 MB    │ Receiving data...      │                │
│ │ 2  │ 298.1 MB    │ Receiving data...      │                │
│ │ 3  │ 305.7 MB    │ Receiving data...      │                │
│ │ 4  │ 120.0 MB    │ Connecting...          │                │
│ │ …  │             │                        │                │
│ └────┴─────────────┴────────────────────────┘                │
└──────────────────────────────────────────────────────────────┘
```

### 5.1 Tab: Download status
- Fields update every 500 ms; transfer rate is a 3-second moving average.
- Title shows the percentage so it is visible on the taskbar; the taskbar button also shows progress (Windows taskbar progress API).
- **Pause** toggles to **Resume**. If resume is not supported, Pause warns: *"This download cannot be resumed. Stop anyway?"*
- **Cancel** asks whether to keep the partial file.

### 5.2 Segment bar (custom widget `SegmentBar`)
- Full width = whole file. Each segment's downloaded part is painted in teal from its start position; the currently writing edge is a 2 px bright teal line.
- Segments that were split dynamically appear as new start points.
- Hover shows a tooltip: *Connection 3 · 305.7 MB of 712.5 MB*.

### 5.3 Connections table
Columns **N. · Downloaded · Info**. Info values: *Connecting…, Sending request…, Receiving data…, Retrying in 4 s…, Finished, Error: <reason>*.

### 5.4 Tab: Speed Limiter
- ☐ Use speed limiter  · Maximum download speed `[ 500 ] KB/sec`
- ☐ Remember the speed limit for this server

### 5.5 Tab: Options on completion
- ☐ Show download complete dialog
- ☐ Hang up modem/close connection when done (hidden on modern systems)
- ☐ Exit TDM when done · ☐ Turn off computer when done (☐ Force processes to terminate)

---

## 6. Download Complete Dialog

```
┌──────────────────────────────────────────────────────────┐
│ Download complete                                    ✕   │
├──────────────────────────────────────────────────────────┤
│  ✅  Download complete                                    │
│                                                          │
│  Downloaded 5.70 GB                                      │
│  Address: https://example.com/files/ubuntu.iso           │
│  The file saved as: D:\Downloads\Compressed\ubuntu.iso   │
│                                                          │
│  [ Open ]   [ Open with... ]   [ Open folder ]   [ Close ]│
│                                                          │
│  ☐ Don't show this dialog again                          │
└──────────────────────────────────────────────────────────┘
```
Plays the "complete" sound if enabled. Closes automatically after 30 s (configurable).

---

## 7. Scheduler Dialog

```
┌────────────────────────────────────────────────────────────────────┐
│ Scheduler                                                      ✕   │
├──────────────────┬─────────────────────────────────────────────────┤
│ Queues           │ [ Schedule ] [ Files in the queue ]             │
│ ▸ Main queue     │                                                 │
│   Synchronization│ ○ One-time downloading                          │
│                  │ ● Daily   ☑Mon ☑Tue ☑Wed ☑Thu ☑Fri ☐Sat ☐Sun    │
│                  │ ☑ Start download at   [ 02:00 AM ]              │
│                  │ ☑ Stop download at    [ 07:00 AM ]              │
│                  │ Retry each failed file [ 10 ] times              │
│                  │ Download [ 2 ] files at the same time            │
│                  │ ☐ Exit TDM when done                            │
│                  │ ☐ Turn off computer when done  [ Shut down ▾ ]  │
│ [ New queue ]    │                                                 │
│ [ Delete ]       │                                                 │
├──────────────────┴─────────────────────────────────────────────────┤
│                       [ Start now ]  [ Stop ]  [ Apply ]  [ Close ]│
└────────────────────────────────────────────────────────────────────┘
```
- **Files in the queue** tab: ordered list with ▲▼ buttons and drag-and-drop.
- Before shutdown/sleep: a 30-second countdown dialog with **Cancel**.

---

## 8. Options Dialog

Tabbed dialog, 560×460.

| Tab | Contents |
|---|---|
| **General** | Launch TDM on startup · Capture downloads from browsers (☑ Chrome ☑ Edge ☑ Firefox ☑ Opera ☑ Brave) · Use Alt to bypass capture · Monitor clipboard · Show progress window on start · Show Download File Info dialog · Theme · Language |
| **File types** | Text box of extensions to capture (`ZIP RAR 7Z EXE MSI ISO MP4 MKV MP3 PDF …`) · Don't capture from these sites (list) · Minimum file size to capture (KB) |
| **Save to** | Category list with default folder per category · Temporary folder for `.tdmpart` files |
| **Downloads** | Show/hide progress window · Show complete dialog · Duplicate handling · Start immediately vs add to queue · Virus scanner command line |
| **Connection** | Connection type/speed preset · Max connections per download (1–32, default 8) · Max simultaneous downloads · Per-server connection limit exceptions list · Timeout and retry settings |
| **Proxy / Socks** | No proxy · Use system settings · Manual HTTP/HTTPS/SOCKS5 with auth |
| **Site logins** | Table of site pattern + username + password (stored in the OS keyring) |
| **Sounds** | Enable sounds for: download complete, download failed, queue finished · Choose `.wav` file |

Buttons: **OK · Cancel · Help**.

---

## 9. Tray Icon

- Icon shows a small progress ring while downloads are active.
- Tooltip: `TDM — 3 downloading, 18.6 MB/s`.
- Left-click: show/hide main window.
- Right-click menu: **Open TDM · Add URL… · Speed limiter ▸ (Turn on/off, Settings) · Start queue · Stop all · Exit**.
- Closing the main window minimises to tray (configurable).

---

## 10. Browser Extension UI

### 10.1 Automatic capture
When a captured file starts downloading in the browser, the browser download disappears and TDM's **Download File Info** dialog opens. No extra browser UI.

### 10.2 Floating video button
Appears at the top-right corner of a playing video that has a downloadable direct source:

```
            ┌─────────────────────────────────────┐
            │ ⬇ Download with TDM            ✕   │
            └─────────────────────────────────────┘
┌──────────────────────────────────────────────────────┐
│                    (video player)                    │
```
- Click → dropdown of detected qualities, e.g. `1080p MP4 – 420 MB`, `720p MP4 – 210 MB`, `Audio M4A – 12 MB`.
- ✕ hides it for this page; Options can turn it off per site.
- Not shown for DRM-protected media.

### 10.3 Toolbar popup (extension icon)
- Toggle **Capture downloads** on/off
- **Turn off for this site**
- Status: `Connected to TDM ✓` or `TDM not running — Start TDM`

### 10.4 Context menu
- **Download with TDM** (on links)
- **Download all links with TDM** (opens a selection list filtered by file type)
- **Download video with TDM** (on media elements)

---

## 11. Other Dialogs

| Dialog | Purpose |
|---|---|
| **Batch download** | Pattern URL like `https://site.com/img_*.jpg` with `*` = 001–100 or a–z; preview list; add to queue |
| **Properties** | File name, URL, referrer, size, dates, save folder, description; edit URL (Refresh download address) |
| **Refresh download address** | Explains: "Open the page and click the download link again; TDM will update the address." Waits for a matching capture |
| **Error dialog** | Clear reason (e.g. "Server returned 403 Forbidden — the link may have expired") + Retry / Refresh address / Close |
| **About** | TDM logo, version, credits, licence |

---

## 12. Keyboard Shortcuts

| Key | Action |
|---|---|
| Ctrl+N | Add URL |
| Enter | Open file / progress window |
| Del | Delete selected |
| Ctrl+A | Select all |
| Ctrl+F | Find |
| F2 | Rename |
| Ctrl+R | Resume selected |
| Ctrl+S | Stop selected |
| Ctrl+Shift+S | Stop all |
| Alt+Enter | Properties |

---

## 13. Interaction States

| Download state | List status | Toolbar enabled | Progress window |
|---|---|---|---|
| Queued | `Queued` | Resume, Delete | — |
| Connecting | `Connecting…` | Stop, Delete | Status: Connecting… |
| Downloading | `42.15%` | Stop, Delete | Live stats + segment bar |
| Paused | `Paused` (amber) | Resume, Delete | Button shows Resume |
| Link expired | `Link expired` (red) | Refresh address, Delete | Error message |
| Error | `Error` (red) | Resume (retry), Delete | Error message |
| Complete | `Complete` (green) | Open, Delete | Closes; Complete dialog shown |

---

## 14. Accessibility and Localization
- All controls reachable by keyboard; visible focus ring.
- Status never shown by colour alone (text + icon).
- UI strings in Qt `.ts` translation files; right-to-left layout support (Arabic, Persian, Hebrew).
- Respects Windows text scaling (100–200 %).
