import React from "react";
import ReactDOM from "react-dom/client";

import { AppProviders } from "@/app/providers";
import { SESSION_KEY, THEME_KEY, readSession, type Session } from "../session";
import { App } from "./App";
import "@/index.css";
import "./panel.css";

// The CRM's API client reads the session from this page's own storage, so the panel copies the extension's session
// there, and keeps it current when the background renews it or a CRM tab hands over a new one.
const TOKEN_KEY = "beacon_token";

function mirror(session: Session | null) {
  try {
    if (session) window.localStorage.setItem(TOKEN_KEY, session.token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    // The panel still works for this visit; it asks again on the next request.
  }
}

// The CRM's own theme, as picked in the CRM (its tab hands it over); the toolbar popup is fixed-width, the side panel
// fills its column.
const applyTheme = (theme: unknown) => {
  document.documentElement.dataset.theme = theme === "dark" ? "dark" : "light";
};
void chrome.storage.local.get(THEME_KEY).then((stored) => applyTheme(stored[THEME_KEY]));
chrome.storage.onChanged.addListener((changes) => {
  if (THEME_KEY in changes) applyTheme(changes[THEME_KEY].newValue);
});
document.documentElement.dataset.mode = new URLSearchParams(window.location.search).get("mode") === "popup" ? "popup" : "panel";

void readSession().then((session) => {
  mirror(session);
  chrome.storage.onChanged.addListener((changes) => {
    if (SESSION_KEY in changes) mirror((changes[SESSION_KEY].newValue as Session | undefined) ?? null);
  });
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <AppProviders>
        <App initial={session} />
      </AppProviders>
    </React.StrictMode>,
  );
});
