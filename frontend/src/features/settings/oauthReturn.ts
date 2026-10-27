import type { SectionKey } from "./sections";

export interface OAuthReturn {
  section: SectionKey;
  ok: boolean;
  message: string;
}

/** Google sends people back to /settings with how a connection went; say so, and open the section it belongs to. */
export function oauthReturn(params: URLSearchParams, isAdmin: boolean): OAuthReturn | null {
  const email = params.get("email");
  const as = email ? ` as ${email}` : "";
  if (params.get("gmail_connected")) return { section: "email", ok: true, message: `Gmail connected${as}. Your email and meetings are coming in.` };
  const shared = params.get("gmail");
  if (shared === "connected") return { section: "integrations", ok: true, message: "Shared inbox connected. CC'd email is filed from now on." };
  // A failed connection doesn't say whose it was: admins most often connect the shared inbox.
  if (shared) return { section: isAdmin ? "integrations" : "email", ok: false, message: "Google didn't finish connecting Gmail. Try again." };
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
