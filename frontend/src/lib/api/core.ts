const ISO_DATETIME_NO_TZ = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/;

function normalizeUtcDateStrings<T>(value: T): T {
  if (value == null) return value;
  if (Array.isArray(value)) {
    return value.map((item) => normalizeUtcDateStrings(item)) as T;
  }
  if (typeof value === "object") {
    const obj = value as Record<string, unknown>;
    const normalized: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(obj)) {
      normalized[key] = normalizeUtcDateStrings(item);
    }
    return normalized as T;
  }
  if (typeof value === "string" && ISO_DATETIME_NO_TZ.test(value)) {
    return `${value}Z` as T;
  }
  return value;
}

function getAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem("beacon_token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

const BASE = import.meta.env.VITE_API_URL ?? "";

/**
 * Fired on `window` whenever an API call comes back 401. AuthContext listens,
 * re-checks the session and, if it really expired, shows a "sign in again"
 * prompt while the current page stays mounted.
 */
const SESSION_EXPIRED_EVENT = "beacon:session-expired";

function notifySessionExpired(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
}

/** FastAPI returns `detail` as a string, or as an array of validation objects
 *  on 422. Stringifying the array yields "[object Object]" in the UI, so pull
 *  out the messages instead. */
function readErrorDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => (typeof d === "string" ? d : (d as { msg?: string })?.msg))
      .filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  return fallback;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    // Must come AFTER the ...options spread: options carries its own `headers`
    // at some call sites, and spreading options last replaced this merged
    // object wholesale — dropping the Authorization/Content-Type entries.
    headers: {
      "Content-Type": "application/json",
      ...getAuthHeaders(),
      ...options?.headers,
    },
  });
  if (res.status === 401) {
    // No hard redirect to /login: a full navigation threw away whatever the rep
    // had typed (call notes, drafts). AuthContext re-checks /me and, only if
    // the session really ended, shows an inline sign-in prompt. Some endpoints
    // also answer 401 for config problems ("Gmail OAuth is not configured"),
    // so the caller's catch gets the server's own message.
    notifySessionExpired();
    const err = await res.json().catch(() => null);
    throw new Error(readErrorDetail(err?.detail, "Session expired"));
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(readErrorDetail(err?.detail, res.statusText || "Request failed"));
  }
  if (res.status === 204) return undefined as T;
  return normalizeUtcDateStrings(await res.json()) as T;
}

export { BASE, SESSION_EXPIRED_EVENT, normalizeUtcDateStrings, request };
