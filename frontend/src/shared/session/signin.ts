/**
 * Signing in with Google, the pieces the sign-in pages share.
 *
 * Google sends people back to /auth/callback with a one-time code in the URL
 * fragment (never sent to any server, so it stays out of history and proxy
 * logs). The page swaps it for the session token, which only works in the
 * browser that started the sign-in.
 */
const BASE = import.meta.env.VITE_API_URL ?? "";

export const googleLoginUrl = () => `${BASE}/api/v1/auth/google/login`;

/** The one-time code from the `/auth/callback#code=…` fragment, if any. */
export function readLoginCode(hash: string): string | null {
  const params = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
  const code = (params.get("code") || "").trim();
  return code || null;
}

export type LoginFailure = "login_link_expired" | "signin_unavailable";

export class LoginExchangeError extends Error {
  readonly reason: LoginFailure;

  constructor(reason: LoginFailure) {
    super(reason);
    this.reason = reason;
  }
}

const exchanges = new Map<string, Promise<string>>();

/**
 * Swap the one-time sign-in code for the token (POST /auth/exchange).
 *
 * Memoised per code: React StrictMode runs the callback effect twice in
 * development, and the code only works once.
 */
export function exchangeLoginCode(code: string): Promise<string> {
  let pending = exchanges.get(code);
  if (!pending) {
    pending = requestExchange(code);
    exchanges.set(code, pending);
  }
  return pending;
}

async function requestExchange(code: string): Promise<string> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/v1/auth/exchange`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // The code only works for the browser that started the sign-in, proven by
      // an HttpOnly cookie. Send it even when the API is on another origin.
      credentials: "include",
      body: JSON.stringify({ code }),
    });
  } catch {
    throw new LoginExchangeError("signin_unavailable");
  }
  if (res.status === 400 || res.status === 401 || res.status === 422) throw new LoginExchangeError("login_link_expired");
  if (!res.ok) throw new LoginExchangeError("signin_unavailable");
  const body = (await res.json().catch(() => null)) as { token?: unknown } | null;
  if (!body || typeof body.token !== "string" || !body.token) throw new LoginExchangeError("signin_unavailable");
  return body.token;
}

const LOGIN_ERRORS: Record<string, string> = {
  domain_not_allowed: "That Google account can't sign in to this workspace. Use your work account.",
  login_expired: "That sign-in attempt expired or was started in another browser. Please try again.",
  login_link_expired: "That sign-in link has expired. Please sign in again.",
  google_failed: "Google sign-in didn't complete. Please try again.",
  account_disabled: "Your account has been deactivated. Ask a workspace admin to reactivate it.",
  agency_no_signin: "Agency accounts are tracked in the CRM but don't sign in. Ask a Beacon admin if you need access.",
  signin_unavailable: "Sign-in is temporarily unavailable. Please try again in a minute.",
  session_check_failed: "We couldn't confirm your account after signing in. Please try again.",
};

/** Human message for a `/login?error=…` reason; null when there is none. */
export function loginErrorMessage(reason: string | null): string | null {
  if (!reason) return null;
  return LOGIN_ERRORS[reason] ?? "Sign-in didn't complete. Please try again.";
}
