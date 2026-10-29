/**
 * Runs on the CRM's own pages. Whoever is signed in to the CRM is signed in to the extension too: this hands the
 * session to it, and marks the page so the CRM can say the extension is connected.
 */
const TOKEN_KEY = "beacon_token";
const THEME_KEY = "beacon_theme";
let handed = "";
let theme = "";

function handOver() {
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
  if (!token || token === handed) return;
  handed = token;
  void chrome.runtime.sendMessage({ type: "crm-session", token }).catch(() => undefined);
}

document.documentElement.dataset.beaconExtension = chrome.runtime.getManifest().version;
handOver();
// Signing in happens in this tab, so check again now and then rather than only on load.
window.setInterval(handOver, 5000);
