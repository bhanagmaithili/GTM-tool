import detail from "../training/sandboxes/events_v1.json";

const base = (detail as any).reads["/api/v2/events/{event_id}/detail"];
const LONG = "Example_Summit_2026_Sponsorship_Agreement_Final_Signed_Version_With_Exhibitor_Terms_And_Conditions_v12.pdf";
const q = new URLSearchParams(window.location.search);
const cap = q.get("cap") === "1";
const me = { id: "u1", name: "Ada Admin", email: "a@example.com", role: "marketing", is_admin: false, capabilities: cap ? ["work_event_leads"] : [], flags: [], impersonated_by: null, workspaces: ["sales"], home_workspace: "sales" };
const ev = { ...base.event, name: "Example Summit London 2026 International Conference and Exhibition for Services Leaders", status: q.get("status") ?? "Quoted" };
const body = {
  ...base, event: ev, can_edit: true, next_status: "Confirmed", confirm_blockers: ["an agreement", "a quote"],
  fit_summary: { accounts: 12, people: 40, top_titles: ["VP Services", "CIO"], by_tier: { tier_a: 3, tier_b: 9 } },
  documents: [...base.documents, { id: "d9", kind: "sponsorship_deck", filename: LONG, url: "https://drive.example/x", created_at: "2026-11-10T10:00:00Z" }],
  progress: { ...base.progress, by_area: { ...(base.progress?.by_area ?? {}), brand_new_area: { done: 1, total: 2, percent: 50 } } },
  tabs: [{ key: "accounts", label: "Accounts", ready: true }, { key: "logistics", label: "Logistics", ready: true }, { key: "leads", label: "Leads", ready: true }, { key: "results", label: "Results", ready: false }],
};
const real = window.fetch.bind(window);
window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
  const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  const path = new URL(url, window.location.origin).pathname;
  const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "content-type": "application/json" } });
  if (!path.startsWith("/api")) return real(input, init);
  if (path === "/api/v2/me") return json(me);
  if (/\/api\/v2\/events\/[^/]+\/detail$/.test(path)) return json(body);
  if (path.startsWith("/api/v2/training")) return new Response("{}", { status: 404, headers: { "content-type": "application/json" } });
  if (path === "/api/v2/team/members") return json([{ id: "u1", name: "Ada" }]);
  return json([]);
};
localStorage.setItem("beacon_token", "harness");
history.replaceState(null, "", "/events/12000000-0000-4000-8000-000000000301" + window.location.search);
await import("./main");
