import { createContext, useContext, useEffect, useState, useCallback, useMemo, useRef } from "react";
import { useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { apiFetch, SESSION_EXPIRED_EVENT } from "@/shared/api/http";
import { checkSession, type SessionUser as User } from "./session";
import { SessionExpired } from "./SessionExpired";
import { googleLoginUrl } from "./signin";

// Administrators and superadmins can view as a specific PERSON to see the CRM
// from their exact perspective (their pipeline, scoped meetings, and tasks).
// It's read-only, enforced server-side. There is no role-only preview: every
// screen takes its permissions from the server (/api/v2/me), not from here.
const TOKEN_KEY = "beacon_token";
// While impersonating, the active token is the target user's; we stash the real
// superadmin token here so "Exit" can restore it.
const IMPERSONATOR_TOKEN_KEY = "beacon_impersonator_token";

// A /me check that can't reach the backend (offline, a deploy rolling out) is
// retried with backoff while the session is kept — it says nothing about the
// token, so it must not sign anyone out.
const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 15000];
// How long "you're signed in again" stays up after re-authenticating.
const RESUMED_NOTICE_MS = 6000;

interface AuthState {
  user: User | null;        // effective user — the impersonated person, else yourself
  realUser: User | null;    // the actual signed-in user (identity, superadmin check)
  loading: boolean;
  isAdmin: boolean;         // derived from the EFFECTIVE role
  isSuperAdmin: boolean;    // based on the real user
  isImpersonating: boolean;       // true while viewing as a specific person
  impersonatedUser: User | null;  // the person being viewed (for the banner)
  impersonate: (userId: string, reason: string) => Promise<void>;
  stopImpersonating: () => void;
  /** Store a fresh token; resolves once /me has answered (null if it was rejected). */
  login: (token: string) => Promise<User | null>;
  logout: () => void;
}

const AuthContext = createContext<AuthState>({
  user: null,
  realUser: null,
  loading: true,
  isAdmin: false,
  isSuperAdmin: false,
  isImpersonating: false,
  impersonatedUser: null,
  impersonate: async () => {},
  stopImpersonating: () => {},
  login: async () => null,
  logout: () => {},
});

const wait = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

export function AuthProvider({ children }: { children: ReactNode }) {
  const [realUser, setRealUser] = useState<User | null>(null);
  const [impersonatedUser, setImpersonatedUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionNotice, setSessionNotice] = useState<"expired" | "resumed" | null>(null);

  // Only the newest session check may write state, so a slow startup check
  // can't overwrite — or clear the token of — a login that finished after it.
  const checkSeq = useRef(0);
  // Mirrors for event handlers, which outlive the render that created them.
  const loadingRef = useRef(true);
  const effectiveIdRef = useRef<string | null>(null);
  const expiredRef = useRef(false);

  useEffect(() => {
    loadingRef.current = loading;
    effectiveIdRef.current = (impersonatedUser ?? realUser)?.id ?? null;
    expiredRef.current = sessionNotice === "expired";
  }, [loading, impersonatedUser, realUser, sessionNotice]);

  /**
   * Startup check (also used by login()): `loading` stays true until /me has
   * really answered. Only a 401/403 clears tokens; an unreachable backend is
   * retried instead.
   */
  const resolveSession = useCallback(async (): Promise<User | null> => {
    const seq = ++checkSeq.current;
    for (let attempt = 0; ; attempt += 1) {
      const token = localStorage.getItem(TOKEN_KEY);
      const impToken = localStorage.getItem(IMPERSONATOR_TOKEN_KEY);
      if (!token) {
        setRealUser(null);
        setImpersonatedUser(null);
        setLoading(false);
        return null;
      }
      const outcome = await checkSession(token, impToken);
      if (seq !== checkSeq.current) return null; // superseded by a newer check
      switch (outcome.kind) {
        case "signed-in":
          setRealUser(outcome.user);
          setImpersonatedUser(null);
          setLoading(false);
          return outcome.user;
        case "impersonating":
          setRealUser(outcome.realUser);
          setImpersonatedUser(outcome.user);
          setLoading(false);
          return outcome.user;
        case "impersonation-ended":
          // The view-as token died but the admin's own token is fine: drop
          // back to it instead of stranding them on a read-only view.
          if (impToken) localStorage.setItem(TOKEN_KEY, impToken);
          localStorage.removeItem(IMPERSONATOR_TOKEN_KEY);
          setRealUser(outcome.realUser);
          setImpersonatedUser(null);
          setLoading(false);
          return outcome.realUser;
        case "signed-out":
          // Only drop what this check looked at; a newer login may already
          // have replaced it.
          if (localStorage.getItem(TOKEN_KEY) === token) localStorage.removeItem(TOKEN_KEY);
          if (impToken && localStorage.getItem(IMPERSONATOR_TOKEN_KEY) === impToken) {
            localStorage.removeItem(IMPERSONATOR_TOKEN_KEY);
          }
          setRealUser(null);
          setImpersonatedUser(null);
          setLoading(false);
          return null;
        case "unavailable":
          await wait(RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)]);
          if (seq !== checkSeq.current) return null;
          continue;
      }
    }
  }, []);

  /**
   * Re-check while the app is showing someone (after a 401, or when another
   * tab changes the token). Never unmounts the current page: an expired session
   * becomes a prompt, and only a change of identity reloads.
   */
  const recheckSession = useCallback(async () => {
    if (loadingRef.current) {
      // Still on the startup check — restart it so it sees the new token.
      await resolveSession();
      return;
    }
    const seq = ++checkSeq.current;
    const token = localStorage.getItem(TOKEN_KEY);
    const impToken = localStorage.getItem(IMPERSONATOR_TOKEN_KEY);
    const outcome = token ? await checkSession(token, impToken) : ({ kind: "signed-out" } as const);
    if (seq !== checkSeq.current) return;
    const shownId = effectiveIdRef.current;
    switch (outcome.kind) {
      case "signed-in":
      case "impersonating": {
        if (outcome.user.id !== shownId) {
          // Someone else now (another tab signed in as a different person, or
          // started/stopped viewing as someone): reload so no screen keeps the
          // previous identity's data.
          window.location.assign("/");
          return;
        }
        setRealUser(outcome.kind === "impersonating" ? outcome.realUser : outcome.user);
        setImpersonatedUser(outcome.kind === "impersonating" ? outcome.user : null);
        if (expiredRef.current) setSessionNotice("resumed");
        return;
      }
      case "impersonation-ended":
        if (impToken) localStorage.setItem(TOKEN_KEY, impToken);
        localStorage.removeItem(IMPERSONATOR_TOKEN_KEY);
        window.location.assign("/");
        return;
      case "signed-out":
        if (shownId) setSessionNotice("expired");
        return;
      case "unavailable":
        // Says nothing about the session; the next 401 re-checks.
        return;
    }
  }, [resolveSession]);

  useEffect(() => {
    void resolveSession();
  }, [resolveSession]);

  useEffect(() => {
    // Any API 401 (shared/api/http.ts). Ignored before anyone is signed in — the
    // startup check decides then — and while the prompt is already up.
    const onExpired = () => {
      if (!effectiveIdRef.current || expiredRef.current) return;
      void recheckSession();
    };
    // Another tab stored a new token — e.g. the one opened from the prompt.
    // A removed token is left for this tab's own next 401 to notice.
    const onStorage = (event: StorageEvent) => {
      if (event.key !== TOKEN_KEY || !event.newValue || event.newValue === event.oldValue) return;
      void recheckSession();
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
      window.removeEventListener("storage", onStorage);
    };
  }, [recheckSession]);

  useEffect(() => {
    if (sessionNotice !== "resumed") return;
    const handle = window.setTimeout(() => setSessionNotice(null), RESUMED_NOTICE_MS);
    return () => window.clearTimeout(handle);
  }, [sessionNotice]);

  const login = useCallback((token: string) => {
    // A fresh login always clears any lingering impersonation.
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.removeItem(IMPERSONATOR_TOKEN_KEY);
    setImpersonatedUser(null);
    setSessionNotice(null);
    // Stay "loading" until /me answers, so nothing routes on a half-known user.
    setLoading(true);
    return resolveSession();
  }, [resolveSession]);

  const logout = useCallback(() => {
    checkSeq.current += 1; // drop any check still in flight
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(IMPERSONATOR_TOKEN_KEY);
    setImpersonatedUser(null);
    setRealUser(null);
    setSessionNotice(null);
    setLoading(false); // the cancelled check would otherwise never clear it
  }, []);

  const isSuperAdmin = realUser?.role === "superadmin";
  const isImpersonating = !!impersonatedUser;

  // Switch into a specific teammate's view. Must be invoked with the real
  // (non-impersonation) token active. A full reload guarantees every screen
  // refetches as the target user with no stale superadmin data lingering.
  const impersonate = useCallback(async (userId: string, reason: string) => {
    const myToken = localStorage.getItem(TOKEN_KEY);
    const resp = await apiFetch<{ token: string; user: User }>("/api/v1/auth/impersonate", { method: "POST", body: JSON.stringify({ user_id: userId, reason }) });
    if (myToken) localStorage.setItem(IMPERSONATOR_TOKEN_KEY, myToken);
    localStorage.setItem(TOKEN_KEY, resp.token);
    window.location.assign("/");
  }, []);

  const stopImpersonating = useCallback(() => {
    const impToken = localStorage.getItem(IMPERSONATOR_TOKEN_KEY);
    if (impToken) localStorage.setItem(TOKEN_KEY, impToken);
    localStorage.removeItem(IMPERSONATOR_TOKEN_KEY);
    window.location.assign("/");
  }, []);

  // Effective user: the impersonated person if viewing one, else the real user.
  const user = useMemo<User | null>(() => (isImpersonating && impersonatedUser ? impersonatedUser : realUser), [isImpersonating, impersonatedUser, realUser]);

  const dismissSessionNotice = useCallback(() => setSessionNotice(null), []);

  return (
    <AuthContext.Provider
      value={{
        user,
        realUser,
        loading,
        isAdmin: user?.role === "admin" || user?.role === "superadmin",
        isSuperAdmin,
        isImpersonating,
        impersonatedUser,
        impersonate,
        stopImpersonating,
        login,
        logout,
      }}
    >
      {children}
      {sessionNotice && (
        <SessionExpired status={sessionNotice} loginUrl={googleLoginUrl()} onDismiss={dismissSessionNotice} />
      )}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}

/** The marketing role works Marketing Inbound with admin-level rights, and only there. */
export function isMarketingRole(user: { role?: string } | null | undefined): boolean {
  return user?.role === "marketing";
}

/** isAdmin, plus the marketing role while on a Marketing Inbound screen. */
export function useIsAdminHere(): boolean {
  const { isAdmin, user } = useAuth();
  const { pathname } = useLocation();
  return isAdmin || (isMarketingRole(user) && pathname.startsWith("/marketing-inbound"));
}
