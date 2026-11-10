import { describe, expect, it } from "vitest";

import type { AlertView, FirstMeeting, InboxItem, MyDay, MyDealCycle, TaskItem } from "@/shared/api/generated/model";
import { DAY, dayPersona, showsReviewerRows } from "../roleConfig";
import { buildQueue, dialList, dueCount } from "./buildQueue";
import { ladderNote } from "./dealRows";
import { groupQueue } from "./group";

const NOW = new Date("2026-11-02T15:00:00Z");
const earlier = (hours: number) => new Date(NOW.getTime() - hours * 3_600_000).toISOString();

const emptyDay = (over: Partial<MyDay> = {}): MyDay =>
  ({
    catch_up: { tasks: 0, followups: 0, oldest: null },
    close_dates: [],
    counts: { overdue: 0, due_today: 0, meetings: 0, upcoming_week: 0 },
    date: "2026-11-02",
    deals: [],
    first_meetings: [],
    followups: [],
    inbox: [],
    meetings: [],
    new_leads: [],
    person: { id: "me", name: "Alex Rep" },
    replies: [],
    suggestions: [],
    tasks: [],
    to_close: [],
    to_link: [],
    ...over,
  }) as unknown as MyDay;

const emptyCycle = (over: Partial<MyDealCycle> = {}): MyDealCycle => ({ briefs: [], deals: [], decisions: [], missing_notes: [], meddpicc: [], ...over });

const task = (id: string, over: Partial<TaskItem> = {}): TaskItem =>
  ({ id, title: `Task ${id}`, status: "open", kind: "person", due_at: earlier(2), record: null, prospect: null, step: null, recommended_action: null, can_manage: true, can_delete: true, ...over }) as unknown as TaskItem;

const person = (id: string, phone: string | null = `+1555000${id}`) =>
  ({ id, name: `Person ${id}`, phone, email: `p${id}@example.test`, linkedin_url: null, title: null, account: null, timezone: null, status: null, last_disposition: null, linkedin_status: null, sequence_status: null }) as never;

const alert = (id: string, kind: string): AlertView => ({ id, kind, title: `Alert ${id}`, deal_id: `deal-${id}`, deal_name: `Deal ${id}`, silent: true, evidence: [], contacts: [] }) as unknown as AlertView;

const bell = (id: string, kind: string, over: Partial<InboxItem> = {}): InboxItem =>
  ({ id, kind, kind_label: kind, title: `Bell ${id}`, body: null, link: null, priority: "normal", read: false, record: null, can_accept: false, ...over }) as unknown as InboxItem;

const dealAttention = (id: string, reasons: string[]) => ({ id, name: `Deal ${id}`, account: null, stage: "demo_done", value: 1000, currency: "USD", days_in_stage: 20, next_step: null, next_step_due_at: null, reasons }) as never;

const engagement = (state: string) => ({ state, label: state, reason: "", last_client: null, last_rep: null, last_touch_at: null, next_meeting: null, since_reply: 0 }) as never;

const firstMeeting = (dealId: string, meetingId: string, due: string): FirstMeeting =>
  ({ meeting_id: meetingId, deal: { id: dealId, name: `Deal ${dealId}` }, account: { id: "a", name: "Account" }, at: earlier(72), due, cutoff: due, motion: "M1", status: "waiting", title: "Intro" }) as unknown as FirstMeeting;

describe("roles", () => {
  it.each([
    ["ceo", "owner"],
    ["superadmin", "owner"],
    ["sales_head", "sales_lead"],
    ["admin", "ops"],
    ["marketing_head", "marketing_lead"],
    ["marketing", "marketing"],
    ["ae", "ae"],
    ["sdr", "sdr"],
    ["agency", "sdr"],
    ["something_new", "sdr"],
    [null, "sdr"],
  ])("%s reads as %s", (role, persona) => {
    expect(dayPersona(role)).toBe(persona);
  });

  it("gives reviewer rows to reviewers on their own day, not to the people who only hold the capability as admins", () => {
    expect(showsReviewerRows("ops", true, true, true)).toBe(true);
    expect(showsReviewerRows("ae", true, true, false)).toBe(true);
    expect(showsReviewerRows("ae", true, false, false)).toBe(false);
    expect(showsReviewerRows("ops", false, true, true)).toBe(false);
    expect(showsReviewerRows("sales_lead", true, true, true)).toBe(false);
    expect(showsReviewerRows("owner", true, true, true)).toBe(false);
  });
});

describe("an AE's day", () => {
  const followUps = Array.from({ length: 38 }, (_, i) => task(`f${i}`, { recommended_action: "follow_up_personally", due_at: earlier(240), prospect: person(`f${i}`) }));
  const alerts = [alert("r1", "deal_risk"), alert("r2", "champion_moved"), ...Array.from({ length: 14 }, (_, i) => alert(`s${i}`, "buying_signal"))];
  const day = emptyDay({
    tasks: [...followUps, task("c1", { recommended_action: "deal_commitment", record: { type: "deal", id: "dc", name: "Deal dc" } as never })],
    deals: [dealAttention("w1", ["waiting_on_us"]), dealAttention("n1", ["no_next_step"]), dealAttention("s1", ["stalled"])],
    close_dates: Array.from({ length: 12 }, (_, i) => ({ id: `cd${i}`, name: `Close ${i}`, account: null, close_date: "2026-10-15", currency: "USD", stage: "s", stage_label: "S", value: 10 })) as never,
  });
  const cycle = emptyCycle({
    missing_notes: [{ deal_id: "dn", deal_name: "Deal dn", meeting_id: "mn", scheduled_at: earlier(4), title: "Workshop" }] as never,
    decisions: [
      { deal_id: "q1", deal_name: "Deal q1", due_at: earlier(24 * 12), overdue: true },
      { deal_id: "q2", deal_name: "Deal q2", due_at: new Date(NOW.getTime() + 86_400_000).toISOString(), overdue: false },
    ] as never,
    deals: [{ deal_id: "g1", deal_name: "Deal g1", engagement: engagement("gone_quiet"), next_action: "Send the case study" }] as never,
  });
  const items = buildQueue({ day, cycle, alerts, review: { campaign: 2, deal: 3 } }, "ae", NOW);
  const entries = groupQueue(items);

  it("turns 38 migration follow-ups into one row", () => {
    const groups = entries.filter((entry) => entry.type === "group" && entry.key === "warm_followups");
    expect(groups).toHaveLength(1);
    expect(groups[0].type === "group" && groups[0].title).toBe("38 warm follow-ups from past replies");
  });

  it("groups buying signals but never risk or a champion leaving", () => {
    const signals = entries.find((entry) => entry.type === "group" && entry.key === "intent:signal");
    expect(signals?.type === "group" && signals.items).toHaveLength(14);
    const singles = entries.filter((entry) => entry.type === "item" && entry.item.kind === "intent");
    expect(singles).toHaveLength(2);
  });

  it("leads with the meeting that has no notes, keeps the follow-ups out of the way", () => {
    expect(items[0].kind).toBe("missing_notes");
    const at = (id: string) => entries.findIndex((entry) => entry.id === id);
    expect(at("group:warm_followups")).toBeGreaterThan(at("commitment:c1"));
  });

  it("puts an overdue decision above one still in time, and marks who's been told", () => {
    const decisions = items.filter((item) => item.kind === "qualify");
    expect(decisions.map((item) => item.dealId)).toEqual(["q1", "q2"]);
    expect(decisions[0].bucket).toBe(2);
    expect(decisions[1].bucket).toBe(3);
  });

  it("groups a pile of late next steps, but never someone waiting on us", () => {
    const late = Array.from({ length: 5 }, (_, i) => dealAttention(`late${i}`, ["next_step_overdue"]));
    const both = dealAttention("both", ["waiting_on_us", "next_step_overdue"]);
    const entries = groupQueue(buildQueue({ day: emptyDay({ deals: [...late, both] }) }, "ae", NOW));
    const group = entries.find((entry) => entry.type === "group");
    expect(group?.type === "group" && group.title).toBe("5 deals with an overdue next step");
    expect(entries.some((entry) => entry.id === "deal_move:both")).toBe(true);
  });

  it("gives a deal one row, and splits clear moves from the merely quiet", () => {
    expect(items.find((item) => item.id === "deal_move:w1")?.bucket).toBe(2);
    expect(items.find((item) => item.id === "deal_move:n1")?.bucket).toBe(5);
    expect(items.find((item) => item.id === "cooling:s1")).toBeTruthy();
    expect(items.find((item) => item.id === "cooling:g1")).toBeTruthy();
  });

  it("offers nothing to approve here but the two batches", () => {
    expect(items.filter((item) => item.verb === "approve").map((item) => item.kind)).toEqual(["deal_drafts", "campaign_steps"]);
  });
});

describe("what a persona sees", () => {
  const day = emptyDay({
    deals: [dealAttention("w1", ["waiting_on_us"])],
    close_dates: [{ id: "cd", name: "Close", account: null, close_date: null, currency: "USD", stage: "s", stage_label: "S", value: 1 }] as never,
    first_meetings: [firstMeeting("d1", "m1", earlier(1))],
    followups: [{ prospect: person("1"), due_at: earlier(3), note: null }] as never,
    tasks: [task("t1")],
  });
  const cycle = emptyCycle({
    missing_notes: [{ deal_id: "d2", deal_name: "D2", meeting_id: "m2", scheduled_at: earlier(4), title: "T" }] as never,
    meddpicc: [{ deal_id: "d3", deal_name: "D3", stage_label: "POC WIP", happened: "Meeting held", at: earlier(4), looked_at: null, gaps: ["Champion"] }],
  });

  it("spares SDRs deal hygiene", () => {
    const kinds = new Set(buildQueue({ day, cycle }, "sdr", NOW).map((item) => item.kind));
    for (const hidden of ["deal_move", "cooling", "close_date", "qualify", "missing_notes", "meddpicc"] as const) expect(kinds.has(hidden)).toBe(false);
    expect(kinds.has("callback")).toBe(true);
  });

  it("asks an AE to update MEDDPICC, once per deal, as one row when there are four or more", () => {
    const items = buildQueue({ day: emptyDay(), cycle }, "ae", NOW).filter((item) => item.kind === "meddpicc");
    expect(items.map((item) => [item.id, item.bucket, item.dealId, item.groupKey])).toEqual([["meddpicc:d3", 3, "d3", "meddpicc"]]);
    const row = (id: string) => ({ ...cycle.meddpicc[0], deal_id: id, deal_name: id });
    const many = buildQueue({ day: emptyDay(), cycle: emptyCycle({ meddpicc: ["a", "b", "c", "d"].map(row) }) }, "ae", NOW);
    expect(groupQueue(many).map((entry) => (entry.type === "group" ? entry.title : entry.id))).toEqual(["4 deals with MEDDPICC to update"]);
  });

  it("asks an AE to move a deal whose demo was held, until they say Not yet for that meeting", () => {
    const ask = { deal_id: "d4", deal_name: "D4", meeting_id: "m4", held_at: earlier(20), stage: "demo_scheduled", stage_label: "Demo scheduled", to_stage: "demo_done", to_stage_label: "Demo done" };
    const asking = emptyCycle({ to_move: [ask] });
    const items = buildQueue({ day: emptyDay(), cycle: asking }, "ae", NOW).filter((item) => item.kind === "move_ask");
    expect(items.map((item) => [item.id, item.bucket, item.dealId, item.meetingId])).toEqual([["move_ask:d4", 3, "d4", "m4"]]);
    expect(buildQueue({ day: emptyDay(), cycle: asking, moveAsksSkipped: ["m4"] }, "ae", NOW).some((item) => item.kind === "move_ask")).toBe(false);
    expect(buildQueue({ day: emptyDay(), cycle: asking }, "sdr", NOW).some((item) => item.kind === "move_ask")).toBe(false);
  });

  it("shows marketing only what's assigned to them, and their own follow-ups", () => {
    const kinds = new Set(buildQueue({ day, cycle, review: { campaign: 4, deal: 1 } }, "marketing", NOW).map((item) => item.kind));
    expect([...kinds].sort()).toEqual(["callback", "task"]);
  });

  it("is empty on an empty marketing day", () => {
    expect(buildQueue({ day: emptyDay() }, "marketing", NOW)).toEqual([]);
  });

  it("keeps escalations and pricing for the people who hold them, and never loses the bell for anyone else", () => {
    const inbox = [bell("e", "deal_cycle_reminder", { title: "Escalation: Acme" }), bell("p", "deal_pricing_approval")];
    expect(buildQueue({ day: emptyDay({ inbox }) }, "sales_lead", NOW).map((item) => item.kind).sort()).toEqual(["escalation", "pricing"]);
    expect(buildQueue({ day: emptyDay({ inbox }) }, "ae", NOW).map((item) => item.kind)).toEqual(["inbox", "inbox"]);
    expect(DAY.owner.team && DAY.sales_lead.team).toBe(true);
    expect(DAY.ops.team).toBe(false);
  });

  it("lists a reviewer's work with the counts behind it, research first", () => {
    const items = buildQueue(
      { day: emptyDay(), reviewer: { research: { total: 60, motions: [{ motion: "M1", pending: 19 }, { motion: "M2", pending: 20 }, { motion: "M4", pending: 18 }], resubmitted: 3 }, backlog: { unassigned: 12, thin: 4 }, agency: 6, older: 255 } },
      "ops",
      NOW,
    );
    expect(items.map((item) => item.kind)).toEqual(["research", "backlog", "agency", "older"]);
    expect(items[0].bucket).toBe(2);
    expect(items.every((item) => item.verb === "approve")).toBe(true);
  });

  it("adds prospects waiting for review, and what a reviewer keeps tidy", () => {
    const items = buildQueue(
      { day: emptyDay(), prospectsToReview: { count: 838, mine: false }, reviewer: { toFix: [{ key: "library", title: "Sales Library · 1 broken link", to: "/settings/sales-library", action: "Fix" }] } },
      "ops",
      NOW,
    );
    expect(items.map((item) => [item.kind, item.verb])).toEqual([
      ["prospects_review", "approve"],
      ["to_fix", "do"],
    ]);
    expect(buildQueue({ day: emptyDay(), prospectsToReview: { count: 0, mine: true } }, "sdr", NOW)).toEqual([]);
  });
});

describe("each thing once", () => {
  it("drops a reply bell, and a bell about a deal that already has its own row", () => {
    const inbox = [
      bell("r", "reply_received"),
      bell("n", "deal_notes_missing", { record: { id: "d1", name: "D1", type: "deal" } as never }),
      bell("q", "deal_cycle_reminder", { record: { id: "d2", name: "D2", type: "deal" } as never }),
      bell("o", "deal_review_due", { record: { id: "d3", name: "D3", type: "deal" } as never }),
    ];
    const cycle = emptyCycle({
      missing_notes: [{ deal_id: "d1", deal_name: "D1", meeting_id: "m1", scheduled_at: earlier(4), title: "T" }] as never,
      decisions: [{ deal_id: "d2", deal_name: "D2", due_at: earlier(1), overdue: true }] as never,
    });
    const items = buildQueue({ day: emptyDay({ inbox }), cycle }, "ae", NOW);
    expect(items.filter((item) => item.kind === "inbox").map((item) => item.id)).toEqual(["inbox:o"]);
  });

  it("asks qualified-or-not once per deal, keeping both sources", () => {
    const items = buildQueue({ day: emptyDay({ first_meetings: [firstMeeting("d1", "m1", earlier(1))] }), cycle: emptyCycle({ decisions: [{ deal_id: "d1", deal_name: "D1", due_at: earlier(1), overdue: true }] as never }) }, "ae", NOW);
    expect(items).toHaveLength(1);
    const [only] = items;
    expect(only.kind === "qualify" && only.source.decision && only.source.firstMeeting?.meeting_id).toBe("m1");
  });

  it("doesn't ask for an outcome on a meeting that's already asking for notes", () => {
    const meeting = { id: "m1", title: "T", at: earlier(5), status: "scheduled", account: null, deal: null } as never;
    const items = buildQueue({ day: emptyDay({ to_close: [meeting] }), cycle: emptyCycle({ missing_notes: [{ deal_id: "d", deal_name: "D", meeting_id: "m1", scheduled_at: earlier(5), title: "T" }] as never }) }, "ae", NOW);
    expect(items.map((item) => item.kind)).toEqual(["missing_notes"]);
  });

  it("leaves an escalation to the team block when the leader's block lists it", () => {
    const inbox = [bell("e", "deal_cycle_reminder", { title: "Escalation: Acme", record: { id: "d1", name: "Acme", type: "deal" } as never })];
    const dayReview = { deals: [], decisions: [], commitments: [], drafts: [], escalations: [{ deal_id: "d1", deal_name: "Acme", days: 7, owner: null, since: null, text: "x" }] } as never;
    expect(buildQueue({ day: emptyDay({ inbox }), dayReview }, "sales_lead", NOW)).toEqual([]);
  });

  it("lists a sales-sounding call with no account as something to decide", () => {
    const meeting = { id: "m9", title: "Intro call", at: earlier(1), status: "scheduled", account: null, deal: null } as never;
    const [only] = buildQueue({ day: emptyDay({ to_link: [meeting] }) }, "ae", NOW);
    expect(only.kind).toBe("link_account");
    expect(only.verb).toBe("decide");
  });
});

describe("ranking and grouping", () => {
  it("sorts by bucket, then soonest due, then the bigger deal", () => {
    const day = emptyDay({
      tasks: [task("later", { due_at: new Date(NOW.getTime() + 3_600_000).toISOString() }), task("sooner", { due_at: earlier(1) })],
      deals: [{ ...(dealAttention("small", ["waiting_on_us"]) as object), value: 10 }, { ...(dealAttention("big", ["waiting_on_us"]) as object), value: 900 }] as never,
    });
    expect(buildQueue({ day }, "ae", NOW).map((item) => item.id)).toEqual(["deal_move:big", "deal_move:small", "task:sooner", "task:later"]);
  });

  it("leaves three of a kind as rows, and groups at four where the best of them sits", () => {
    const steps = (n: number) => Array.from({ length: n }, (_, i) => task(`s${i}`, { kind: "sequence", prospect: person(`s${i}`), step: { type: "call", number: 2, total: 5, sequence_id: "seq", sequence_name: "Campaign", send_via: null, linkedin_category: null } as never }));
    expect(groupQueue(buildQueue({ day: emptyDay({ tasks: steps(3) }) }, "ae", NOW)).every((entry) => entry.type === "item")).toBe(true);
    const entries = groupQueue(buildQueue({ day: emptyDay({ tasks: steps(4) }) }, "ae", NOW));
    expect(entries).toHaveLength(1);
    expect(entries[0].type === "group" && entries[0].title).toBe("4 call steps · Campaign");
  });
});

describe("numbers that have to agree", () => {
  it("counts what the sidebar's due badge counts, grouped follow-ups included", () => {
    const followUps = Array.from({ length: 38 }, (_, i) => task(`f${i}`, { recommended_action: "follow_up_personally" }));
    const day = emptyDay({ tasks: [...followUps, task("t"), task("c", { recommended_action: "deal_commitment" })], followups: [{ prospect: person("1"), due_at: earlier(1), note: null }] as never });
    // /my-day/count: open tasks due by tonight (within a week back) plus follow-ups in the same window.
    expect(dueCount(buildQueue({ day }, "ae", NOW), NOW)).toBe(38 + 2 + 1);
  });
});

describe("the dialler", () => {
  it("runs through callbacks, call steps and new leads in order, each person once", () => {
    const day = emptyDay({
      followups: [{ prospect: person("1"), due_at: earlier(1), note: null }] as never,
      tasks: [task("s", { kind: "sequence", prospect: person("2") as never, due_at: earlier(1), step: { type: "call", number: 1, total: 2, sequence_id: "q", sequence_name: "C", send_via: null, linkedin_category: null } as never })],
      new_leads: [{ account: { id: "a", name: "A" }, channel: "web", assigned_at: earlier(30), due_at: earlier(6), prospects: [person("3"), person("1")] }] as never,
    });
    const dials = dialList(buildQueue({ day }, "ae", NOW));
    expect(dials.map((dial) => dial.prospectId).sort()).toEqual(["1", "2", "3"]);
    expect(dials.find((dial) => dial.prospectId === "2")?.cadenceTaskId).toBe("s");
  });
});

describe("the reminder ladder's words", () => {
  const due = new Date("2026-10-19T12:00:00Z"); // A Monday.
  it("reads the Head of Sales at day 7 and the CEO at day 10", () => {
    expect(ladderNote(due, new Date("2026-10-20T12:00:00Z"))).toBe("overdue");
    expect(ladderNote(due, new Date("2026-10-21T12:00:00Z"))).toBe("overdue · Head of Sales asked");
    expect(ladderNote(due, new Date("2026-10-26T12:00:00Z"))).toBe("overdue · CEO asked");
  });
});

describe("Start calling with an unknown time zone (spec 53.6)", () => {
  it("keeps everyone, people known to be in their hours first", () => {
    const at = new Date("2026-11-03T19:00:00Z");
    const item = (id: string, timezone: string | null, timezone_source: string | null) => ({ callable: { id, name: id, phone: "+1", timezone, timezone_source }, kind: "callback", source: {} }) as unknown as Parameters<typeof dialList>[0][number];
    const dials = dialList([item("unknown", "America/New_York", "fallback"), item("london", "Europe/London", "inferred"), item("ny", "America/New_York", "verified")], at);
    expect(dials.map((dial) => dial.prospectId)).toEqual(["ny", "unknown", "london"]);
  });

  it("gives a Not a fit account one row in Do now, and none for its people", () => {
    const fit = { company_id: "a1", company_name: "Fit Co", why: "Fit Co is marked Not a fit.", people: 3, steps_waiting: 5 };
    const items = buildQueue({ day: emptyDay(), fitAccounts: [fit] }, "ae", NOW);
    expect(items.filter((item) => item.kind === "fit_account").map((item) => item.id)).toEqual(["fit_account:a1"]);
    expect(items.some((item) => item.kind === "needs_you")).toBe(false);
  });


  it("adds one row with the count of accounts that have no campaign yet, and none when there are none", () => {
    const some = buildQueue({ day: emptyDay(), noCampaign: { workspace: "sales", none_yet: 4, not_enrolled: 6 } }, "ae", NOW);
    expect(some.filter((item) => item.kind === "no_campaign").map((item) => item.id)).toEqual(["no_campaign:sales"]);
    expect(buildQueue({ day: emptyDay(), noCampaign: { workspace: "sales", none_yet: 0, not_enrolled: 0 } }, "ae", NOW).some((item) => item.kind === "no_campaign")).toBe(false);
  });

});
