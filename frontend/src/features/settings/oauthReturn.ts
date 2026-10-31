import type { SectionKey } from "./sections";

export interface OAuthReturn {
  section: SectionKey;
  ok: boolean;
  message: string;
}

const INBOX_PROBLEMS: Record<string, string> = {
  expired: "That link has expired. Try connecting again.",
  denied: "Google didn't get your go-ahead, so nothing was connected.",
  google: "Google didn't finish connecting that inbox. Try again.",
  protected: "A beacon.li mailbox can't be an outreach inbox. Sign in with one on an outreach domain.",
  domain: "That inbox isn't on one of the outreach domains in Settings → Outreach.",
  taken: "That inbox is already connected by someone else.",
  limit: "You've already connected as many inboxes as you can.",
};

/** Google sends people back to /settings with how a connection went; say so, and open the section it belongs to. */
export function oauthReturn(params: URLSearchParams): OAuthReturn | null {
  const email = params.get("email");
  const as = email ? ` as ${email}` : "";
  if (params.get("gmail_connected")) return { section: "email", ok: true, message: `Gmail connected${as}. Your email and meetings are coming in.` };
  // The shared Zippy inbox is retired, so a failed Gmail connection was someone's own mailbox.
  if (params.get("gmail")) return { section: "email", ok: false, message: "Google didn't finish connecting Gmail. Try again." };
  const inbox = params.get("outreach_inbox");
  if (inbox) {
    return inbox === "connected" ? { section: "inboxes", ok: true, message: `${email ?? "Inbox"} connected.` } : { section: "inboxes", ok: false, message: INBOX_PROBLEMS[inbox] ?? INBOX_PROBLEMS.google };
  }
  const sender = params.get("report_sender");
  if (sender) {
    return sender === "connected"
      ? { section: "integrations", ok: true, message: `Report sender connected${as}.` }
      : { section: "integrations", ok: false, message: "Google didn't finish connecting the report sender. Try again." };
  }
  const calendar = params.get("zippy_calendar");
  if (calendar) {
    return calendar === "connected"
      ? { section: "integrations", ok: true, message: `Zippy's calendar connected${as}.` }
      : { section: "integrations", ok: false, message: "Google didn't finish connecting Zippy's calendar. Try again." };
  }
  return null;
}
