/**
 * The extension's service worker. It takes over a signed-in CRM tab's session, renews it while the extension is
 * used, opens the popup from the LinkedIn badge, and runs the badge's lookups (content scripts can't call the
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

/** The badge's popup: the toolbar's own, or, where Chrome won't open that from a page, the same card in a small floating window. */
async function openPopup(tab: chrome.tabs.Tab | undefined) {
  try {
    await chrome.action.openPopup();
  } catch {
    if (tab?.id === undefined) return;
    const left = tab.width ? Math.max(0, tab.width - 420) : undefined;
    await chrome.windows.create({ url: chrome.runtime.getURL(`extension/panel.html?mode=popup&tab=${tab.id}`), type: "popup", width: 400, height: 600, left, top: 80 });
  }
}

chrome.runtime.onInstalled.addListener(() => {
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
    case "crm-signed-out":
      void writeSession(null);
      return false;
    case "crm-theme":
      void chrome.storage.local.set({ [THEME_KEY]: message.theme });
      return false;
    case "open-panel":
      // The same popup as the toolbar icon, straight away while Chrome still counts the click as the rep's.
      void openPopup(sender.tab);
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
