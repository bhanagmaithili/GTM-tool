import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { DAY, type DayPersona } from "@/features/myday/roleConfig";
import type { QueueItem, QueueKind } from "../types";
import { partsFor } from ".";
import type { RowContext } from "./shared";
import { accountHref, bellTarget, UNASSIGNED_LEADS, UNTOUCHED_LEADS } from "./targets";

vi.mock("@/features/meetings/IgnoreMeeting", () => ({ IgnoreMeetingItems: () => null }));
vi.mock("@/features/meetings/OutcomeQuick", () => ({ OutcomeQuick: () => null }));
vi.mock("@/features/zippy/ZippyMark", () => ({ ZippyMark: () => null }));

const SRC = resolve(__dirname, "../../../..");
const read = (file: string) => readFileSync(resolve(SRC, file), "utf8");

/** Every route App.tsx registers, as a pattern that a path (without its query) must match. */
const ROUTES = [...read("App.tsx").matchAll(/path="([^"]+)"/g)].map((m) => m[1]).filter((p) => p !== "*").map((p) => new RegExp(`^/${p.replace(/^\//, "").replace(/:[A-Za-z]+/g, "[^/]+")}$`));
const registered = (href: string) => ROUTES.some((route) => route.test(href.split(/[?#]/)[0]));

const NOW = new Date("2026-11-19T10:00:00Z");
const ctx = { now: NOW, canAct: true, morningHour: 9, actions: {}, channelLabel: () => "" } as unknown as RowContext;
const ID = "11111111-1111-4111-8111-111111111111";
const person = { id: ID, name: "Jane Doe", phone: "+15550100", email: "j@x.test", linkedin_url: null, title: null, account: null, timezone: null, timezone_source: null };
const bell = (kind: string, over = {}) => ({ id: ID, kind, title: "t", body: null, link: `/deals/${ID}`, record: { type: "deal", id: ID, name: "Acme" }, can_accept: false, read: false, ...over });
const deal = { id: ID, name: "Acme", value: 1, stage: "demo", daysInStage: 1, reasons: ["no_next_step"], nextStep: null, nextStepDueAt: null, engagement: null, nextAction: null };
const task = (over = {}) => ({ id: ID, title: "T", status: "open", kind: "task", due_at: null, record: { type: "deal", id: ID, name: "Acme", subtitle: null }, prospect: person, step: null, recommended_action: null, can_manage: true, ...over });

/** One real-shaped source per queue kind. */
const SOURCES: Record<QueueKind, unknown> = {
  needs_you: { id: ID, kind: "email", name: "Jane", channel_label: "Email", contact_id: ID, reason: "bounced" },
  fit_account: { company_id: ID, why: "Not a fit", steps_waiting: 0, people: [] },
  no_campaign: { none_yet: 1, not_enrolled: 2, workspace: "sales" },
  deal_drafts: { count: 2 },
  campaign_steps: { count: 2 },
  pricing: bell("deal_pricing_approval", { record: { name: "Acme" } }),
  research: { total: 3, motions: [], resubmitted: 0 },
  partner_research: { count: 1 },
  backlog: { unassigned: 2, thin: 0 },
  agency: { count: 1, withComments: 0 },
  older: { count: 1 },
  pauses_review: { count: 1 },
  prospects_review: { count: 1, mine: true },
  to_fix: { key: "library", title: "Sales Library", to: "/settings/sales-library", action: "Fix" },
  missing_notes: { meeting_id: ID, deal_id: ID, title: "Demo", deal_name: "Acme", scheduled_at: NOW.toISOString() },
  log_outcome: { id: ID, title: "Demo", at: NOW.toISOString(), account: null, url: null },
  link_account: { id: ID, title: "Call", at: NOW.toISOString(), account: null, url: null },
  qualify: { dealId: ID, dealName: "Acme", dueAt: null, overdue: false, decision: true, firstMeeting: null },
  reply: { activity_id: ID, prospect: person, subject: "s", snippet: "", at: NOW.toISOString(), category: null, summary: null, on_review_send: false },
  suggestion: { notification_id: ID, title: "Create the deal?", body: null, at: NOW.toISOString(), has_open_deal: false, prospect_id: ID },
  intent: { id: ID, deal_id: ID, deal_name: "Acme", title: "Signal", kind: "buying_signal" },
  escalation: { item: bell("deal_cycle_reminder", { title: "Escalation: Acme" }), review: null },
  update_asked: bell("deal_update_asked"),
  callback: { prospect: { ...person, account: { id: ID, name: "Acme" } }, due_at: NOW.toISOString(), note: null },
  step: task({ kind: "sequence", record: null, step: { type: "email", sequence_name: "S", number: 1, total: 3 } }),
  commitment: task({ recommended_action: "deal_commitment" }),
  task: task({ record: { type: "company", id: ID, name: "Acme", subtitle: null } }),
  new_lead: { account: { id: ID, name: "Acme" }, channel: null, prospects: [person], due_at: NOW.toISOString() },
  deal_move: deal,
  cooling: deal,
  close_date: { id: ID, name: "Acme", close_date: null, stage_label: "Demo", account: null },
  meddpicc: { deal_id: ID, deal_name: "Acme", gaps: ["Metrics"], happened: "Demo", at: NOW.toISOString() },
  move_ask: { deal_id: ID, meeting_id: ID, deal_name: "Acme", to_stage: "q", to_stage_label: "Qualified", stage_label: "Demo", held_at: NOW.toISOString() },
  inbox: bell("lead_waiting", { link: "/marketing-inbound", record: null }),
};

const hrefOf = (kind: QueueKind) => partsFor({ id: `${kind}:x`, kind, source: SOURCES[kind], verb: "do", bucket: 3, dueAt: null, overdue: false, dealId: ID, meetingId: ID } as unknown as QueueItem, ctx).href;

describe("every My day line lands on a page the router has", () => {
  const personas = Object.keys(DAY) as DayPersona[];
  const rows = personas.flatMap((persona) => (Object.keys(SOURCES) as QueueKind[]).filter((kind) => !DAY[persona].hides.has(kind)).map((kind) => [persona, kind] as const));

  it("covers every kind for at least one persona", () => {
    expect(new Set(rows.map(([, kind]) => kind)).size).toBe(Object.keys(SOURCES).length);
  });

  it.each(rows)("%s sees %s: a non-empty href on a registered route", (_persona, kind) => {
    const href = hrefOf(kind);
    expect(href, `${kind} has no href`).toBeTruthy();
    expect(registered(href as string), `${href} is not a route in App.tsx`).toBe(true);
  });
});

describe("the exact tab or filter each landing asks for is one its page reads", () => {
  // href prefix -> the source file of the page it opens
  const PAGES: [string, string][] = [
    ["/review-send", "features/outreach/ReviewSendPage.tsx"],
    ["/sales-sourcing", "features/sourcing/SourcingPage.tsx"],
    ["/prospects?", "features/prospects/useProspectListState.ts"],
    ["/deals/", "features/deals/DealRecord.tsx"],
    ["/meetings/", "features/meetings/MeetingRecordPage.tsx"],
    ["/accounts?", "features/accounts/useAccountListState.ts"],
    ["/partners/accounts?", "features/partners/PartnerAccountsPage.tsx"],
    ["/events/", "features/events/EventDetailPage.tsx"],
    ["/settings/faqs", "features/settings/workspace/faqs/FaqsSection.tsx"],
  ];
  const hrefs = [
    "/review-send?tab=cycle",
    "/sales-sourcing?tab=backlog",
    "/sales-sourcing?motion=pauses",
    "/sales-sourcing?motion=older",
    "/prospects?prospect_status=pending_review&mine=0",
    `/deals/${ID}?tab=cycle`,
    `/deals/${ID}?tab=meddpicc&pending=1`,
    `/meetings/${ID}?tab=outcome`,
    "/accounts?mine=1&outreach=idle&pmax=0",
    UNASSIGNED_LEADS,
    UNTOUCHED_LEADS,
    "/partners/accounts?no_campaign=1&mine=1",
    `/events/${ID}?tab=logistics`,
    `/events/${ID}?tab=accounts`,
    `/events/${ID}?tab=leads`,
    "/settings/faqs?tab=suggestions",
  ];
  it.each(hrefs)("%s", (href) => {
    const page = PAGES.find(([prefix]) => href.startsWith(prefix));
    expect(page, `no page registered for ${href}`).toBeTruthy();
    const source = [read(page![1]), page![1].includes("DealRecord") ? read("features/deals/MeddpiccStagePanel.tsx") : ""].join("\n");
    const params = [...new URLSearchParams(href.split("?")[1] ?? "").keys()];
    for (const param of params) {
      const reads = source.includes(`"${param}"`) || (param === "ae" || param === "sdr" ? source.includes(`"${param}",`) : false) || (param === "prospect_status" && source.includes("prospect_status"));
      expect(reads, `${page![1]} does not read ?${param}=`).toBe(true);
    }
    expect(registered(href), `${href} is not a route`).toBe(true);
  });
});

describe("bells open on the exact place", () => {
  it.each([
    ["the old Marketing dashboard link of the no-SDR notice", bell("lead_pickup_overdue", { link: "/marketing-dashboard?view=unassigned", record: null }), "/accounts?origin=marketing&mine=0&ae=__unassigned__&sdr=__unassigned__"],
    ["the lead inbox redirect", bell("lead_waiting", { link: "/marketing-inbound/inbox", record: null }), "/marketing-inbound"],
    ["a deal reminder opens the Deal cycle tab", bell("deal_cycle_reminder"), `/deals/${ID}?tab=cycle`],
    ["a pricing bell on a deal stays as it is", bell("deal_review_due"), `/deals/${ID}`],
    ["an account bell", bell("account_nudge", { link: `/accounts/${ID}`, record: null }), `/accounts/${ID}`],
    ["a meeting brief", bell("deal_brief_ready", { link: `/meetings/${ID}` }), `/meetings/${ID}`],
    ["an FAQ suggestion opens the Suggestions tab", bell("faq_suggestion", { link: "/settings/faqs?tab=suggestions", record: null }), "/settings/faqs?tab=suggestions"],
    ["a sent-back pause opens its people", bell("pause_sent_back", { link: `/review-send?people=${ID}`, record: null }), `/review-send?people=${ID}`],
    ["an event tab", bell("event_hot_lead", { link: `/events/${ID}?tab=leads`, record: null }), `/events/${ID}?tab=leads`],
  ])("%s", (_name, item, want) => {
    expect(bellTarget(item as never)).toBe(want);
    expect(registered(want)).toBe(true);
  });

  it("has nothing to open when the bell carries no link", () => {
    expect(bellTarget(bell("x", { link: null }) as never)).toBeUndefined();
  });

  it("opens the Partnerships account on a Partnerships day", async () => {
    const { setWorkingIn } = await import("@/shared/session/workspace");
    setWorkingIn("partner");
    try {
      expect(accountHref(ID)).toBe(`/partners/accounts/${ID}`);
      expect(bellTarget(bell("account_nudge", { link: `/accounts/${ID}`, record: null }) as never)).toBe(`/partners/accounts/${ID}`);
      expect(registered(accountHref(ID))).toBe(true);
      expect(bellTarget(bell("account_moved_side", { link: `/accounts/${ID}`, record: null }) as never)).toBe(`/accounts/${ID}`);
    } finally {
      setWorkingIn("sales");
    }
  });
});
