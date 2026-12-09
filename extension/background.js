// TDM browser integration — background (service worker in Chrome/Edge, event page in Firefox).
//
// * Catches downloads whose file type is in TDM's capture list and hands them to TDM
//   (with cookies, referrer and user agent so logged-in downloads work).
// * Hold Alt while clicking to let the browser download normally.
// * Context menu: Download with TDM / Download all links with TDM / Download video with TDM.
// * Remembers direct media files seen in each tab for the floating video button.

const HOST = "com.tdm.host";
const FALLBACK_URL = "http://127.0.0.1:47321/ext";
const DEFAULT_EXTENSIONS = (
  "3gp 7z aac ace aif apk arj asf avi bin bz2 deb dmg epub exe flac flv gz gzip iso " +
  "m4a m4v mkv mov mp3 mp4 mpeg mpg msi msu ogg ogv pdf rar rpm tar tgz wav webm wma wmv xz z zip"
).split(" ");
const DEFAULTS = {
  enabled: true,
  videoButton: true,
  disabledSites: [],
  config: { extensions: DEFAULT_EXTENSIONS, minSizeKB: 0, excludeSites: [], altBypass: true },
};
const MIME_EXT = {
  "application/zip": "zip", "application/x-zip-compressed": "zip", "application/x-rar-compressed": "rar",
  "application/vnd.rar": "rar", "application/x-7z-compressed": "7z", "application/gzip": "gz",
  "application/x-msdownload": "exe", "application/x-msi": "msi", "application/pdf": "pdf",
  "application/x-iso9660-image": "iso", "video/mp4": "mp4", "video/x-matroska": "mkv", "video/webm": "webm",
  "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/flac": "flac", "audio/wav": "wav",
  "application/vnd.android.package-archive": "apk",
};
const SKIP_MEDIA = /mpegurl|dash\+xml|video\/mp2t|audio\/aac$|vnd\.apple/i;
const MIN_MEDIA_BYTES = 512 * 1024;

let altUntil = 0;
const memoryMedia = new Map(); // fallback when storage.session is unavailable

// ------------------------------------------------------------------ helpers
async function settings() {
  return chrome.storage.local.get(DEFAULTS);
}

function browserName() {
  const ua = navigator.userAgent;
  if (/Firefox\//.test(ua)) return "firefox";
  if (/Edg\//.test(ua)) return "edge";
  if (/OPR\//.test(ua)) return "opera";
  if (navigator.brave) return "brave";
  return "chrome";
}

function hostOf(url) {
  try { return new URL(url).hostname.toLowerCase(); } catch { return ""; }
}

function wildcard(pattern, text) {
  const re = new RegExp("^" + pattern.toLowerCase().replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*") + "$");
  return re.test(text);
}

function siteDisabled(s, ...urls) {
  const hosts = urls.filter(Boolean).map(hostOf);
  const patterns = [...(s.disabledSites || []), ...((s.config && s.config.excludeSites) || [])];
  return hosts.some((h) => patterns.some((p) => p && (p === h || wildcard(p, h))));
}

function baseName(path) {
  return (path || "").split(/[\\/]/).pop();
}

function nameFromUrl(url) {
  try {
    const last = new URL(url).pathname.split("/").filter(Boolean).pop() || "";
    return decodeURIComponent(last);
  } catch { return ""; }
}

function extOf(name) {
  const m = /\.([A-Za-z0-9]{1,8})$/.exec(name || "");
  return m ? m[1].toLowerCase() : "";
}

async function cookiesFor(url) {
  try {
    const list = await chrome.cookies.getAll({ url });
    return list.map((c) => `${c.name}=${c.value}`).join("; ");
  } catch { return ""; }
}

async function send(msg) {
  msg.browser = browserName();
  try {
    const reply = await chrome.runtime.sendNativeMessage(HOST, msg);
    if (reply) return reply;
  } catch (e) {
    // Native host not installed: fall back to the app's local server.
  }
  try {
    const r = await fetch(FALLBACK_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg),
    });
    return await r.json();
  } catch {
    return { ok: false, error: "TDM is not running" };
  }
}

async function syncConfig() {
  const reply = await send({ action: "ping" });
  if (reply && reply.ok && reply.config) {
    await chrome.storage.local.set({ config: reply.config });
  }
  return reply;
}

// ------------------------------------------------------------------ capture
async function capture(item) {
  const s = await settings();
  if (!s.enabled) return;
  if (item.byExtensionId && item.byExtensionId === chrome.runtime.id) return;
  const url = item.finalUrl || item.url;
  if (!/^https?:/i.test(url)) return; // blob:, data:, file: cannot be handed over
  if (item.state && item.state !== "in_progress") return;
  if (s.config.altBypass && Date.now() < altUntil) return;
  if (siteDisabled(s, item.referrer, url)) return;

  let name = baseName(item.filename) || nameFromUrl(url);
  let ext = extOf(name);
  if (!ext && item.mime && MIME_EXT[item.mime]) {
    ext = MIME_EXT[item.mime];
    name = name ? `${name}.${ext}` : "";
  }
  if (!s.config.extensions.includes(ext)) return;
  const size = item.totalBytes > 0 ? item.totalBytes : item.fileSize > 0 ? item.fileSize : 0;
  if (size && s.config.minSizeKB && size < s.config.minSizeKB * 1024) return;

  const reply = await send({
    action: "add",
    auto: true,
    url,
    referrer: item.referrer || "",
    filename: name,
    fileSize: size || undefined,
    cookies: await cookiesFor(url),
    userAgent: navigator.userAgent,
  });
  if (reply && reply.ok) {
    try { await chrome.downloads.cancel(item.id); } catch {}
    try { await chrome.downloads.erase({ id: item.id }); } catch {}
  }
}

if (chrome.downloads.onDeterminingFilename) {
  // Chrome/Edge: the final file name (from Content-Disposition) is known here.
  chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
    suggest();
    capture(item);
  });
} else {
  chrome.downloads.onCreated.addListener((item) => capture(item));
}

// ------------------------------------------------------------- context menu
function createMenus() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "tdm-link", title: "Download with TDM", contexts: ["link"] });
    chrome.contextMenus.create({ id: "tdm-all", title: "Download all links with TDM", contexts: ["page", "selection"] });
    chrome.contextMenus.create({ id: "tdm-media", title: "Download video with TDM", contexts: ["video", "audio"] });
  });
}

chrome.runtime.onInstalled.addListener(() => { createMenus(); syncConfig(); });
chrome.runtime.onStartup && chrome.runtime.onStartup.addListener(() => { createMenus(); syncConfig(); });

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const page = info.pageUrl || (tab && tab.url) || "";
  if (info.menuItemId === "tdm-link" || info.menuItemId === "tdm-media") {
    const url = info.menuItemId === "tdm-link" ? info.linkUrl : info.srcUrl;
    if (!url || !/^https?:/i.test(url)) {
      notifyTab(tab, "This media cannot be downloaded (it is not a direct link).");
      return;
    }
    await send({ action: "add", url, referrer: page, cookies: await cookiesFor(url), userAgent: navigator.userAgent });
  } else if (info.menuItemId === "tdm-all" && tab) {
    let links = [];
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId: tab.id, allFrames: true },
        func: () => {
          const sel = window.getSelection();
          const scope = sel && !sel.isCollapsed ? sel.getRangeAt(0).cloneContents() : document;
          return [...scope.querySelectorAll("a[href]")].map((a) => a.href);
        },
      });
      links = results.flatMap((r) => r.result || []);
    } catch {}
    links = [...new Set(links.filter((u) => /^https?:/i.test(u)))];
    if (!links.length) return;
    await send({
      action: "add_batch",
      items: links,
      referrer: page,
      cookies: await cookiesFor(page),
      userAgent: navigator.userAgent,
    });
  }
});

function notifyTab(tab, text) {
  if (tab && tab.id >= 0) chrome.tabs.sendMessage(tab.id, { type: "toast", text }).catch(() => {});
}

// ------------------------------------------------------------ media sniffer
const mediaStore = chrome.storage.session || null;

async function getMedia(tabId) {
  if (mediaStore) {
    const key = `m${tabId}`;
    const r = await mediaStore.get(key);
    return r[key] || [];
  }
  return memoryMedia.get(tabId) || [];
}

async function setMedia(tabId, list) {
  if (mediaStore) await mediaStore.set({ [`m${tabId}`]: list });
  else memoryMedia.set(tabId, list);
}

chrome.webRequest.onHeadersReceived.addListener(
  (details) => {
    if (details.tabId < 0 || details.statusCode >= 400) return;
    const h = {};
    for (const { name, value } of details.responseHeaders || []) h[name.toLowerCase()] = value || "";
    const type = (h["content-type"] || "").split(";")[0].trim().toLowerCase();
    if (!/^(video|audio)\//.test(type) || SKIP_MEDIA.test(type)) return;
    let size = 0;
    const cr = /\/(\d+)\s*$/.exec(h["content-range"] || "");
    if (cr) size = parseInt(cr[1], 10);
    else if (h["content-length"]) size = parseInt(h["content-length"], 10);
    if (size && size < MIN_MEDIA_BYTES) return;
    (async () => {
      const list = await getMedia(details.tabId);
      if (list.some((m) => m.url === details.url)) return;
      list.unshift({ url: details.url, type, size });
      await setMedia(details.tabId, list.slice(0, 20));
    })();
  },
  { urls: ["<all_urls>"], types: ["media", "xmlhttprequest", "other"] },
  ["responseHeaders"]
);

chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url) setMedia(tabId, []);
});
chrome.tabs.onRemoved.addListener((tabId) => {
  if (mediaStore) mediaStore.remove(`m${tabId}`);
  else memoryMedia.delete(tabId);
});

// ---------------------------------------------------------- messages in
chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  (async () => {
    const tabId = sender.tab ? sender.tab.id : msg.tabId;
    switch (msg.type) {
      case "alt":
        altUntil = Date.now() + 3000;
        respond({ ok: true });
        break;
      case "media": {
        const s = await settings();
        if (!s.enabled || !s.videoButton || siteDisabled(s, msg.page)) return respond({ items: [] });
        const items = [...(await getMedia(tabId))];
        if (msg.src && /^https?:/i.test(msg.src) && !items.some((m) => m.url === msg.src)) {
          items.unshift({ url: msg.src, type: msg.srcType || "video", size: 0, current: true });
        }
        respond({ items });
        break;
      }
      case "download": {
        const reply = await send({
          action: "add",
          url: msg.url,
          referrer: msg.page || "",
          filename: msg.filename || "",
          cookies: await cookiesFor(msg.url),
          userAgent: navigator.userAgent,
        });
        respond(reply);
        break;
      }
      case "status":
        respond(await syncConfig());
        break;
      case "show":
        respond(await send({ action: "show" }));
        break;
      default:
        respond({ ok: false });
    }
  })();
  return true; // async response
});
