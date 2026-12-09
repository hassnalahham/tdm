const $ = (id) => document.getElementById(id);

async function currentHost() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try { return new URL(tab.url).hostname.toLowerCase(); } catch { return ""; }
}

async function init() {
  const s = await chrome.storage.local.get({ enabled: true, videoButton: true, disabledSites: [] });
  const host = await currentHost();
  $("enabled").checked = s.enabled;
  $("video").checked = s.videoButton;
  $("site").checked = !!host && s.disabledSites.includes(host);
  $("site").disabled = !host;

  $("enabled").onchange = () => chrome.storage.local.set({ enabled: $("enabled").checked });
  $("video").onchange = () => chrome.storage.local.set({ videoButton: $("video").checked });
  $("site").onchange = async () => {
    const { disabledSites } = await chrome.storage.local.get({ disabledSites: [] });
    const set = new Set(disabledSites);
    $("site").checked ? set.add(host) : set.delete(host);
    await chrome.storage.local.set({ disabledSites: [...set] });
  };
  $("start").onclick = async () => {
    $("status").textContent = "Starting TDM…";
    await chrome.runtime.sendMessage({ type: "show" });
    setTimeout(checkStatus, 1500);
  };
  checkStatus();
}

async function checkStatus() {
  const reply = await chrome.runtime.sendMessage({ type: "status" });
  const ok = reply && reply.ok;
  $("status").className = ok ? "ok" : "bad";
  $("status").textContent = ok ? `Connected to TDM ${reply.version || ""} ✓` : "TDM not running";
  $("start").hidden = !!ok;
}

init();
