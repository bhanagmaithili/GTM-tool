/**
 * Runs on the CRM's own pages. Whoever is signed in to the CRM is signed in to the extension too: this hands the
 * session to it, signs it out when the CRM signs out, and marks the page so the CRM can say the extension is connected.
 */
const TOKEN_KEY = "beacon_token";
const THEME_KEY = "beacon_theme";
// The extension's own session, in its storage (see ../session.ts).
const SESSION_KEY = "beacon_session";
let handed = "";
let theme = "";

async function handOver() {
  let token: string | null = null;
  let picked: string | null = null;
  try {
    token = window.localStorage.getItem(TOKEN_KEY);
    picked = window.localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light";
  } catch {
    return;
  }
  // The extension wears the theme picked here.
  if (picked !== theme) {
    theme = picked;
    void chrome.runtime.sendMessage({ type: "crm-theme", theme: picked }).catch(() => undefined);
  }
  if (!token) {
    // Signed out of the CRM: the extension signs out too.
    if (handed !== "signed-out") void chrome.runtime.sendMessage({ type: "crm-signed-out" }).catch(() => undefined);
    handed = "signed-out";
    return;
  }
  // Hand it over when it's new here, or again when the extension has lost its session (expired, or signed out of it).
  const stored = await chrome.storage.local.get(SESSION_KEY).catch(() => ({}) as Record<string, unknown>);
  if (token === handed && stored[SESSION_KEY]) return;
  handed = token;
  void chrome.runtime.sendMessage({ type: "crm-session", token }).catch(() => undefined);
}

document.documentElement.dataset.beaconExtension = chrome.runtime.getManifest().version;
void handOver();
// Signing in happens in this tab, so check again now and then rather than only on load.
window.setInterval(() => void handOver(), 5000);
