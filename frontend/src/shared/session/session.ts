import { API_BASE } from "@/shared/api/http";

/** The signed-in person, as /api/v1/auth/me returns them. */
export interface SessionUser {
  id: string;
  email: string;
  name: string;
  avatar_url?: string | null;
  role: "ceo" | "superadmin" | "admin" | "sales_head" | "ae" | "sdr" | "marketing_head" | "marketing" | "agency" | "finance";
  is_active: boolean;
}

/**
 * Session plumbing shared by the session provider (auth.tsx), AuthCallback and the login page.
 *
 * The rules this encodes (F10):
 * - Only a 401/403 from /me means "this token is no good". Being offline, or a
 *   502 while a deploy rolls out, says nothing about the token, so it must
 *   never sign anyone out.
 * - A dead view-as token must not strand the admin behind it: if their own
 *   token still works, fall back to it.
 */

export type MeResult =
  | { kind: "ok"; user: SessionUser }
  | { kind: "unauthorized" }
  | { kind: "unavailable" };

/** GET /auth/me with an explicit token, classified (see the rules above). */
export async function fetchMe(token: string): Promise<MeResult> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/v1/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
  } catch {
    return { kind: "unavailable" };
  }
  if (res.status === 401 || res.status === 403) return { kind: "unauthorized" };
  if (!res.ok) return { kind: "unavailable" };
  try {
    return { kind: "ok", user: (await res.json()) as SessionUser };
  } catch {
    return { kind: "unavailable" };
  }
}

export type SessionOutcome =
  | { kind: "signed-in"; user: SessionUser }
  | { kind: "impersonating"; user: SessionUser; realUser: SessionUser }
  /** The view-as token died (expired, or the admin lost admin); their own one still works. */
  | { kind: "impersonation-ended"; realUser: SessionUser }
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

