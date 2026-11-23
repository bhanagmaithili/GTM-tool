import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import type { AiAnswers, Finding, SiteAudit } from "./organicApi";

export const aiAnswers = (over: Partial<AiAnswers> = {}): AiAnswers => ({
  week_of: "2026-11-15", last_read_at: "2026-11-19T05:00:00Z", next_read: "Monday", prompts_tracked: 106, citations: { chatgpt: 12, claude: 21, google_aio: 26 }, mention_rate: 39.3,
  trend: [{ week: "2026-11-08", chatgpt: 10, claude: 18, google_aio: null }, { week: "2026-11-15", chatgpt: 12, claude: 21, google_aio: 26 }], gaps: [], published: [], runs: [], banner: null, channel_id: "c1", ...over,
});
export const finding = (over: Partial<Finding> = {}): Finding => ({ id: "f1", severity: "high", page: "/pricing", detail: "The page returns an error for crawlers", first_seen: "2026-11-24T00:00:00Z", status: "open", flag: null, ...over });
export const siteAudit = (over: Partial<SiteAudit> = {}): SiteAudit => ({
  next_run: "2026-11-24T00:30:00Z", stats: { open: 0, high: 0, medium: 0, low: 0, pages_checked: 118, fixed_since: 0 }, findings: [], hidden_count: 0, runs: [], search_console: { property: "sc-domain:beacon.li", last_read: "2026-11-19T05:00:00Z", weeks_stored: 12, unmatched_pages: 20 }, banner: null, channel_id: "c2", ...over,
});

/** A stub of the API (section 5 of the build contract): GETs answer `get`; a POST answers 200 or, with `refuse`, 409 with the exact words. The site default meta route answers 403 (not an admin) unless `meta` says it is saved ({text}), a POST answers `postBody` (default {run_id}); a PUT there echoes the text or, with `metaFails`, answers 422 with those words. Records every call. */
/** Who the stub says is signed in: an admin (default), a member who is not a marketing admin, or nobody the page can tell (the /me call fails). */
export const signedIn = { as: "admin" as "admin" | "member" | "unknown" };
const me = () => ({ id: "u1", name: "Test", email: "t@beacon.li", role: "marketing", is_admin: false, capabilities: signedIn.as === "admin" ? ["marketing_admin"] : [], flags: {} });

export function stubApi(get: unknown, refuse?: string, meta?: { text: string }, metaFails?: string, postBody?: unknown) {
  const calls: { method: string; url: string; body?: string }[] = [];
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": status >= 400 ? "application/problem+json" : "application/json" } });
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const method = init?.method ?? "GET";
    const url = String(input);
    calls.push({ method, url, body: typeof init?.body === "string" ? init.body : undefined });
    if (url.endsWith("/api/v2/me")) return signedIn.as === "unknown" ? json(500, { title: "Error", status: 500 }) : json(200, me());
    if (url.includes("site-default-meta")) {
      if (!meta) return json(403, { title: "Forbidden", status: 403, detail: "Only a marketing admin can do that." });
      if (method === "PUT") return metaFails ? json(422, { title: "Unprocessable", status: 422, detail: metaFails }) : json(200, JSON.parse(String(init?.body)));
      return json(200, meta);
    }
    if (method === "POST" && refuse) return json(409, { title: "Conflict", status: 409, detail: refuse });
    return json(method === "GET" ? 200 : 202, method === "GET" ? get : postBody ?? { run_id: "r1" });
  });
  return calls;
}

export const show = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
