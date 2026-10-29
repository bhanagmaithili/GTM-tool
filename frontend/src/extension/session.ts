/**
 * The extension's own CRM session, kept in chrome.storage so the background, the panel and the LinkedIn badge share
 * it. Nobody signs in to the extension: a signed-in CRM tab hands its session over, and the extension renews it while
 * it's in use.
 */
export const SESSION_KEY = "beacon_session";
/** The light or dark theme picked in the CRM, which the extension follows. */
export const THEME_KEY = "beacon_theme";
/** false when the rep turned the LinkedIn badge off (its ×, or the popup's menu); on until then. */
export const BADGE_KEY = "beacon_badge";

export interface SessionUser {
  id: string;
  name: string;
  email: string;
  role: string;
}

export interface Session {
  token: string;
  user: SessionUser;
}

export interface Claims {
  sub: string;
  exp: number;
  imp_by?: string;
}

/** The token's claims, read without checking the signature: only the server trusts a token, this only schedules renewals. */
export function claims(token: string | null | undefined): Claims | null {
  const part = token?.split(".")[1];
  if (!part) return null;
  try {
    const json = atob(part.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(part.length / 4) * 4, "="));
    const value = JSON.parse(json) as Partial<Claims>;
    return typeof value.sub === "string" && typeof value.exp === "number" ? (value as Claims) : null;
  } catch {
    return null;
  }
}

const HOUR = 3600;

/** Renew when less than six hours are left; a token already past its time is no use. */
export function needsRenewal(token: string, nowSeconds = Date.now() / 1000): boolean {
  const c = claims(token);
  return !c || c.exp - nowSeconds < 6 * HOUR;
}

export function isExpired(token: string, nowSeconds = Date.now() / 1000): boolean {
  const c = claims(token);
  return !c || c.exp <= nowSeconds;
}

export async function readSession(): Promise<Session | null> {
  const stored = await chrome.storage.local.get(SESSION_KEY);
  const session = stored[SESSION_KEY] as Session | undefined;
  return session?.token && !isExpired(session.token) ? session : null;
}

export async function writeSession(session: Session | null): Promise<void> {
  if (session) await chrome.storage.local.set({ [SESSION_KEY]: session });
  else await chrome.storage.local.remove(SESSION_KEY);
}
