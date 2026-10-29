/**
 * The extension's service worker. It takes over a signed-in CRM tab's session, renews it while the extension is
 * used, opens the side panel from the LinkedIn badge, and runs the badge's lookups (content scripts can't call the
 * API themselves).
 */
import { API_URL } from "./config";
import type { Message } from "./messages";
import { THEME_KEY, claims, needsRenewal, readSession, writeSession, type Session } from "./session";

const RENEW = "renew-session";

async function issue(token: string, reason: "connect" | "renew"): Promise<Session | null> {
  const response = await fetch(`${API_URL}/api/v1/auth/extension/token`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", "X-Beacon-Client": "extension" },
    body: JSON.stringify({ reason }),
  });
  if (!response.ok) return null;
  const body = (await response.json()) as { token: string; user: Session["user"] };
  const session = { token: body.token, user: { id: body.user.id, name: body.user.name, email: body.user.email, role: body.user.role } };
  await writeSession(session);
  return session;
}

/** A CRM tab's session: taken over when the extension has none, it belongs to someone else, or it's running out. */
async function fromCrm(token: string): Promise<void> {
  const page = claims(token);
  if (!page || page.imp_by) return; // viewing as a teammate never reaches the extension
  const current = await readSession();
  if (current && current.user.id === page.sub && !needsRenewal(current.token)) return;
  await issue(token, current?.user.id === page.sub ? "renew" : "connect");
}

async function renew(): Promise<void> {
  const current = await readSession();
  if (!current) return writeSession(null);
  if (needsRenewal(current.token)) await issue(current.token, "renew");
}

async function lookup(path: string, params: Record<string, string | undefined>) {
  const session = await readSession();
  if (!session) return { ok: false, signedOut: true } as const;
  const query = new URLSearchParams(Object.entries(params).filter((entry): entry is [string, string] => Boolean(entry[1])));
  const response = await fetch(`${API_URL}/api/v2/extension/${path}?${query}`, {
    headers: { Authorization: `Bearer ${session.token}`, "X-Beacon-Client": "extension" },
  });
  if (response.status === 401) {
    await writeSession(null);
    return { ok: false, signedOut: true } as const;
  }
  if (!response.ok) return { ok: false, signedOut: false } as const;
  return { ok: true, data: await response.json(), me: session.user.id } as const;
}

chrome.runtime.onInstalled.addListener(() => {
  // The toolbar icon opens the popup; the side panel is for docking it beside the page.
  void chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: false });
  void chrome.alarms.create(RENEW, { periodInMinutes: 60 });
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === RENEW) void renew();
});

chrome.runtime.onMessage.addListener((message: Message, sender, reply) => {
  switch (message.type) {
    case "crm-session":
      void fromCrm(message.token);
      return false;
    case "crm-theme":
      void chrome.storage.local.set({ [THEME_KEY]: message.theme });
      return false;
    case "open-panel":
      // The badge opens the same popup as the toolbar icon, straight away while Chrome still counts the click as the
      // rep's; where Chrome can't open it, the side panel instead.
      void chrome.action.openPopup().catch(() => {
        if (sender.tab?.id !== undefined) void chrome.sidePanel.open({ tabId: sender.tab.id });
      });
      return false;
    case "lookup-person":
      void lookup("person", { linkedin: message.linkedin, name: message.name, company: message.company }).then(reply);
      return true;
    case "lookup-company":
      void lookup("company", { name: message.name, domain: message.domain }).then(reply);
      return true;
    default:
      return false;
  }
});
