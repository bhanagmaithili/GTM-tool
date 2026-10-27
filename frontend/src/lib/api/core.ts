import type { Paginated } from "../../types";

async function requestList<T>(path: string): Promise<T[]> {
  const res = await request<Paginated<T> | T[]>(path);
  if (Array.isArray(res)) return res;
  return res.items ?? [];
}

/**
 * Fetch every page of a paginated endpoint.
 *
 * Several call sites used to request one fixed page — `list(0, 500)` — and
 * treat it as the whole dataset. Production outgrew all of those ceilings
 * (704 deals, 1,353 companies), so records simply went missing from pickers
 * and filters with nothing on screen saying the list was partial.
 *
 * `buildPath` receives the offset and returns the URL for that page. Pages are
 * fetched in sequence and stop as soon as the server says there is nothing
 * left, so a small dataset still costs exactly one request. `maxPages` is a
 * seatbelt against an endpoint that never reports completion — not a data
 * limit; size `pageSize` so real volumes finish well inside it.
 */
async function requestAllPages<T>(
  buildPath: (skip: number, limit: number) => string,
  { pageSize = 500, maxPages = 40 }: { pageSize?: number; maxPages?: number } = {},
): Promise<T[]> {
  const all: T[] = [];
  for (let page = 0; page < maxPages; page += 1) {
    const res = await requestPaginated<T>(buildPath(all.length, pageSize));
    const items = res.items ?? [];
    all.push(...items);
    // Short page, empty page, or we already hold everything the server counted.
    if (items.length < pageSize) break;
    if (typeof res.total === "number" && all.length >= res.total) break;
  }
  return all;
}

async function requestPaginated<T>(path: string): Promise<Paginated<T>> {
  const res = await request<Paginated<T> | T[]>(path);
  if (Array.isArray(res)) {
    return {
      items: res,
      total: res.length,
      page: 1,
      size: res.length,
      pages: 1,
    };
  }
  return res;
}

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

// Marketing Inbound reuses the Prospecting and Account Sourcing screens. While
// the user is anywhere under /marketing-inbound, the list/summary/export/bulk
// endpoints those screens call are scoped to marketing leads with origin=marketing
// (the server leaves marketing leads out of every other request).
const MARKETING_SCOPED_PATHS = [
  /^\/api\/v1\/contacts\/?(\?|$)/,
  /^\/api\/v1\/contacts\/(stats|board|export\.csv)(\?|$)/,
  /^\/api\/v1\/account-sourcing\/(companies|summary|export|export-contacts)(\?|$)/,
  // Writes that create Marketing Inbound leads, and the filter-wide assign tools.
  /^\/api\/v1\/account-sourcing\/(upload|companies\/manual|batches)(\?|$)/,
  /^\/api\/v1\/contacts\/import-csv(\?|$)/,
  /^\/api\/v1\/assignments\/(contacts|companies)\/by-filter(\?|$)/,
  /^\/api\/v1\/assignments\/(company\/[^/?]+|bulk-companies)(\?|$)/,
];

function withLeadOrigin(path: string): string {
  if (typeof window === "undefined" || !window.location.pathname.startsWith("/marketing-inbound")) return path;
  if (!MARKETING_SCOPED_PATHS.some((re) => re.test(path))) return path;
  if (/[?&]origin=/.test(path)) return path;
  return `${path}${path.includes("?") ? "&" : "?"}origin=marketing`;
}

/** Like request(), but also hands back the response headers — for endpoints
 *  that report paging or refresh state in X-Beacon-* headers. */
async function requestWithHeaders<T>(rawPath: string, options?: RequestInit): Promise<{ data: T; headers: Headers }> {
  const path = withLeadOrigin(rawPath);
  // A multipart body must keep the browser-generated Content-Type, which
  // carries the boundary. Forcing application/json here made the server see no
  // file at all ("Field required"), which is why every upload call site until
  // now hand-rolled its own fetch instead of using this helper.
  const isMultipart = options?.body instanceof FormData;
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    // Must come AFTER the ...options spread: options carries its own `headers`
    // at some call sites, and spreading options last replaced this merged
    // object wholesale — dropping the Authorization/Content-Type entries.
    headers: {
      ...(isMultipart ? {} : { "Content-Type": "application/json" }),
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
    const apiError = new Error(readErrorDetail(err?.detail, res.statusText || "Request failed"));
    // Structured error bodies (e.g. DuplicateDealError's existing_deal) ride
    // along on the thrown Error so a call site can branch on err.type/body
    // instead of parsing the message string. Existing `catch { err.message }`
    // call sites are unaffected — this only adds properties.
    (apiError as Error & { type?: string; body?: unknown }).type = err?.type;
    (apiError as Error & { type?: string; body?: unknown }).body = err;
    throw apiError;
  }
  if (res.status === 204) return { data: undefined as T, headers: res.headers };
  const payload = await res.json();
  return { data: normalizeUtcDateStrings(payload) as T, headers: res.headers };
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  return (await requestWithHeaders<T>(path, options)).data;
}

export {
  BASE,
  SESSION_EXPIRED_EVENT,
  getAuthHeaders,
  normalizeUtcDateStrings,
  notifySessionExpired,
  request,
  requestWithHeaders,
  requestAllPages,
  requestList,
  requestPaginated,
  withLeadOrigin,
};
