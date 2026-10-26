import type { User } from "../types";
import { BASE, normalizeUtcDateStrings } from "./api/core";

/**
 * Session plumbing shared by AuthContext, AuthCallback and the login page.
 *
 * The rules this encodes (F10):
 * - Only a 401/403 from /me means "this token is no good". Being offline, or a
 *   502 while a deploy rolls out, says nothing about the token, so it must
 *   never sign anyone out.
 * - A dead view-as token must not strand the admin behind it: if their own
 *   token still works, fall back to it.
 */

export type MeResult =
  | { kind: "ok"; user: User }
  | { kind: "unauthorized" }
  | { kind: "unavailable" };

/** GET /auth/me with an explicit token, classified (see the rules above). */
export async function fetchMe(token: string): Promise<MeResult> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/v1/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
  } catch {
    return { kind: "unavailable" };
  }
  if (res.status === 401 || res.status === 403) return { kind: "unauthorized" };
  if (!res.ok) return { kind: "unavailable" };
  try {
    return { kind: "ok", user: normalizeUtcDateStrings(await res.json()) as User };
  } catch {
    return { kind: "unavailable" };
  }
}

export type SessionOutcome =
  | { kind: "signed-in"; user: User }
  | { kind: "impersonating"; user: User; realUser: User }
  /** The view-as token died (expired, or the admin lost admin); their own one still works. */
  | { kind: "impersonation-ended"; realUser: User }
  | { kind: "signed-out" }
  | { kind: "unavailable" };

/**
 * Combine the /me answers for the active token and, while viewing as someone,
 * the stashed impersonator token.
 */
export function decideSession(active: MeResult, real: MeResult | null): SessionOutcome {
  if (real === null) {
    if (active.kind === "ok") return { kind: "signed-in", user: active.user };
    return active.kind === "unauthorized" ? { kind: "signed-out" } : { kind: "unavailable" };
  }
  // The admin's own identity is gone: never keep them on a read-only view-as
  // token they can't exit from.
  if (real.kind === "unauthorized") return { kind: "signed-out" };
  if (real.kind === "unavailable" || active.kind === "unavailable") return { kind: "unavailable" };
  if (active.kind === "unauthorized") return { kind: "impersonation-ended", realUser: real.user };
  return { kind: "impersonating", user: active.user, realUser: real.user };
}

export async function checkSession(token: string, impersonatorToken: string | null): Promise<SessionOutcome> {
  if (!impersonatorToken) return decideSession(await fetchMe(token), null);
  const [active, real] = await Promise.all([fetchMe(token), fetchMe(impersonatorToken)]);
  return decideSession(active, real);
}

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
 * Swap the one-time sign-in code for the JWT (POST /auth/exchange).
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
      // an HttpOnly cookie. Send it even when the API is on another origin
      // (the docker dev stack serves the app on :8080 and the API on :8000).
      credentials: "include",
      body: JSON.stringify({ code }),
    });
  } catch {
    throw new LoginExchangeError("signin_unavailable");
  }
  if (res.status === 400 || res.status === 401 || res.status === 422) {
    throw new LoginExchangeError("login_link_expired");
  }
  if (!res.ok) throw new LoginExchangeError("signin_unavailable");
  const body = (await res.json().catch(() => null)) as { token?: unknown } | null;
  if (!body || typeof body.token !== "string" || !body.token) {
    throw new LoginExchangeError("signin_unavailable");
  }
  return body.token;
}

const LOGIN_ERRORS: Record<string, string> = {
  domain_not_allowed: "That Google account can't sign in to this workspace. Use your work account.",
  login_expired: "That sign-in attempt expired or was started in another browser. Please try again.",
  login_link_expired: "That sign-in link has expired. Please sign in again.",
  google_failed: "Google sign-in didn't complete. Please try again.",
  account_disabled: "Your account has been deactivated. Ask a workspace admin to reactivate it.",
  signin_unavailable: "Sign-in is temporarily unavailable. Please try again in a minute.",
  session_check_failed: "We couldn't confirm your account after signing in. Please try again.",
};

/** Human message for a `/login?error=…` reason; null when there is none. */
export function loginErrorMessage(reason: string | null): string | null {
  if (!reason) return null;
  return LOGIN_ERRORS[reason] ?? "Sign-in didn't complete. Please try again.";
}
