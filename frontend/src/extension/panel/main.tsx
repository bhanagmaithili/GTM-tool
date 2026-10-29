import React from "react";
import ReactDOM from "react-dom/client";

import { AppProviders } from "@/app/providers";
import { SESSION_KEY, readSession, type Session } from "../session";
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

// Follow the computer's light or dark setting, as Chrome's own panels do.
const dark = window.matchMedia("(prefers-color-scheme: dark)");
const applyTheme = () => {
  document.documentElement.dataset.theme = dark.matches ? "dark" : "light";
};
applyTheme();
dark.addEventListener("change", applyTheme);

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
