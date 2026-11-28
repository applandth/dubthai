// DubThai background: relays between the page (content.js), the side panel and the DubThai program on this PC.
// Everything stays on this computer: 127.0.0.1:9440 = DubThai app, 127.0.0.1:9441 = the running dub engine.
const AGENT = "http://127.0.0.1:9440";
const ENGINE = "http://127.0.0.1:9441";
let activeTabId = null; // the tab being dubbed
let panelWidth = 0;     // side panel width (CSS px) -> where exactly the page area is

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
chrome.storage.session.get(["activeTabId"]).then((v) => { activeTabId = v.activeTabId ?? null; });

async function call(base, path, method = "GET", body = null) {
  const r = await fetch(base + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  return r.json();
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    try {
      if (msg.type === "amIActive") {
        reply({ active: !!sender.tab && sender.tab.id === activeTabId });
      } else if (msg.type === "probe") {
        if (!sender.tab || sender.tab.id !== activeTabId) return reply({ active: false });
        const res = await call(ENGINE, "/probe", "POST", { ...msg.data, panel_w: panelWidth });
        reply({ active: true, commands: res.commands || [] });
      } else if (msg.type === "agent") {
        reply(await call(AGENT, msg.path, msg.method || "GET", msg.body || null));
      } else if (msg.type === "setActiveTab") {
        activeTabId = msg.tabId;
        await chrome.storage.session.set({ activeTabId });
        reply({ ok: true });
      } else if (msg.type === "panelWidth") {
        panelWidth = msg.width || 0;
        reply({ ok: true });
      } else {
        reply({ error: "unknown" });
      }
    } catch (e) {
      reply({ error: String(e) });
    }
  })();
  return true; // async reply
});

chrome.tabs.onRemoved.addListener((tabId) => {
  if (tabId === activeTabId) {
    activeTabId = null;
    chrome.storage.session.set({ activeTabId: null });
  }
});
