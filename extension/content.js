// TDM content script: Alt-bypass tracking, and the floating "Download with TDM" button over videos.
(() => {
  if (window.__tdmLoaded) return;
  window.__tdmLoaded = true;

  // --------------------------------------------------------------- Alt key
  const markAlt = (e) => {
    if (e.altKey) chrome.runtime.sendMessage({ type: "alt" }).catch(() => {});
  };
  document.addEventListener("mousedown", markAlt, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Alt") markAlt(e); }, true);

  // --------------------------------------------------------------- toast
  function toast(text) {
    const host = document.createElement("div");
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `<style>
      div{position:fixed;right:16px;bottom:16px;z-index:2147483647;background:#1F1F1F;color:#fff;
      font:13px Segoe UI,system-ui,sans-serif;padding:9px 14px;border-radius:4px;
      box-shadow:0 2px 10px rgba(0,0,0,.3)}b{color:#19C2B0;margin-right:6px}</style><div><b>TDM</b><span></span></div>`;
    root.querySelector("span").textContent = text;
    document.documentElement.appendChild(host);
    setTimeout(() => host.remove(), 4000);
  }

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type === "toast") toast(msg.text);
  });

  // --------------------------------------------------------- video button
  const hiddenOnPage = new WeakSet();
  let dismissedForPage = false;
  let panel = null;

  function fmtSize(n) {
    if (!n) return "";
    const u = ["B", "KB", "MB", "GB"];
    let i = 0;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
  }

  function label(item, video) {
    const ext = (item.type.split("/")[1] || "").replace("x-", "").toUpperCase() || "MEDIA";
    const quality = item.current && video.videoHeight ? `${video.videoHeight}p ` : item.type.startsWith("audio") ? "Audio " : "";
    const size = fmtSize(item.size);
    return `${quality}${ext}${size ? " – " + size : ""}`;
  }

  function removePanel() {
    if (panel) { panel.host.remove(); panel = null; }
  }

  function place(host, video) {
    const r = video.getBoundingClientRect();
    host.style.top = `${Math.max(0, r.top + window.scrollY - 34)}px`;
    host.style.left = `${Math.max(0, r.right + window.scrollX - 260)}px`;
  }

  async function showButton(video) {
    if (dismissedForPage || hiddenOnPage.has(video) || video.mediaKeys) return; // DRM: never
    const src = video.currentSrc || video.src || "";
    let reply;
    try {
      reply = await chrome.runtime.sendMessage({
        type: "media", src, srcType: video.tagName === "AUDIO" ? "audio" : "video", page: location.href,
      });
    } catch { return; }
    const items = (reply && reply.items) || [];
    if (!items.length) return;
    if (panel && panel.video === video) { place(panel.host, video); return; }
    removePanel();

    const host = document.createElement("div");
    host.style.cssText = "position:absolute;z-index:2147483646;width:260px;";
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `<style>
      *{box-sizing:border-box;font:13px "Segoe UI",system-ui,sans-serif}
      .bar{display:flex;align-items:center;background:#0E8A7E;color:#fff;height:30px;
        box-shadow:0 2px 8px rgba(0,0,0,.35);cursor:pointer;user-select:none}
      .bar .t{flex:1;padding:0 10px}.bar .x{width:30px;text-align:center;opacity:.85}
      .bar .x:hover{opacity:1;background:rgba(0,0,0,.15)}
      ul{list-style:none;margin:0;padding:4px 0;background:#fff;color:#1F1F1F;display:none;
        box-shadow:0 4px 12px rgba(0,0,0,.3);max-height:260px;overflow:auto}
      ul.open{display:block} li{padding:6px 10px;cursor:pointer;white-space:nowrap;overflow:hidden;
        text-overflow:ellipsis} li:hover{background:#E9F4F3}
    </style>
    <div class="bar"><span class="t">⬇ Download with TDM</span><span class="x" title="Hide">✕</span></div>
    <ul></ul>`;
    const list = root.querySelector("ul");
    for (const item of items) {
      const li = document.createElement("li");
      li.textContent = label(item, video);
      li.title = item.url;
      li.addEventListener("click", async (e) => {
        e.stopPropagation();
        list.classList.remove("open");
        const r = await chrome.runtime.sendMessage({ type: "download", url: item.url, page: location.href });
        toast(r && r.ok ? "sent to TDM" : (r && r.error) || "TDM is not running");
      });
      list.appendChild(li);
    }
    root.querySelector(".t").addEventListener("click", (e) => {
      e.stopPropagation();
      list.classList.toggle("open");
    });
    root.querySelector(".x").addEventListener("click", (e) => {
      e.stopPropagation();
      dismissedForPage = true;
      removePanel();
    });
    document.documentElement.appendChild(host);
    panel = { host, video };
    place(host, video);
  }

  function watch(video) {
    if (video.__tdmWatched) return;
    video.__tdmWatched = true;
    video.addEventListener("play", () => showButton(video));
    video.addEventListener("loadedmetadata", () => { if (!video.paused) showButton(video); });
    if (!video.paused) showButton(video);
  }

  const scan = () => document.querySelectorAll("video").forEach(watch);
  scan();
  new MutationObserver(scan).observe(document.documentElement, { childList: true, subtree: true });
  const reposition = () => { if (panel) place(panel.host, panel.video); };
  window.addEventListener("scroll", reposition, { passive: true });
  window.addEventListener("resize", reposition);
  document.addEventListener("fullscreenchange", removePanel);
})();
