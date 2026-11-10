import type { AlertView, DayReview, DeliveryItem, FitAccountView, NoCampaign, InboxItem, MyDay, MyDealCycle, TaskItem } from "@/shared/api/generated/model";
import { DAY, type DayPersona } from "../roleConfig";
import { dealRows, qualifyRows } from "./dealRows";
import { bucketFor, rank, type RankFacts } from "./rank";
import type { AgentName, ItemOf, QueueItem, QueueKind, QueueVerb, ReviewerCounts } from "./types";
import { hoursFirst } from "@/shared/lib/zones";

export interface QueueInput {
  day: MyDay;
  cycle?: MyDealCycle;
  alerts?: AlertView[];
  review?: { campaign: number; deal: number };
  reviewer?: ReviewerCounts;
  dayReview?: DayReview;
  /** Prospects waiting for review: the person's own, or the team's for a reviewer. */
  prospectsToReview?: { count: number; mine: boolean };
  /** Sends that can't go without this person: top of Do now until they're handled. */
  needsYou?: DeliveryItem[];
  /** Not a fit accounts with a campaign of theirs still running: one row each, every day until they pause or hold it. */
  fitAccounts?: FitAccountView[];
  /** Accounts they own with no campaign yet: one row with the count (10 Nov 2026). */
  noCampaign?: NoCampaign;
  /** "Not this week" on the close dates. */
  closeDatesSnoozed?: boolean;
  /** The held meetings whose ask to move the deal the AE answered Not yet. */
  moveAsksSkipped?: string[];
}

const VERBS: Record<QueueKind, QueueVerb> = {
  needs_you: "do",
  fit_account: "do",
  no_campaign: "do",
  deal_drafts: "approve",
  campaign_steps: "approve",
  pricing: "approve",
  research: "approve",
  partner_research: "approve",
  backlog: "approve",
  agency: "approve",
  older: "approve",
  pauses_review: "approve",
  prospects_review: "approve",
  to_fix: "do",
  missing_notes: "decide",
  log_outcome: "decide",
  link_account: "decide",
  qualify: "decide",
  reply: "decide",
  suggestion: "decide",
  intent: "decide",
  escalation: "decide",
  update_asked: "do",
  callback: "do",
  step: "do",
  commitment: "do",
  task: "do",
  new_lead: "do",
  deal_move: "do",
  cooling: "do",
  close_date: "do",
  meddpicc: "do",
  move_ask: "do",
  inbox: "do",
};

const AGENTS: Partial<Record<QueueKind, AgentName>> = {
  deal_drafts: "deal_assistant",
  campaign_steps: "drafter",
  missing_notes: "deal_assistant",
  qualify: "deal_assistant",
  reply: "reply",
  intent: "intent",
  research: "sourcing",
  partner_research: "sourcing",
};

type Extras = Partial<Pick<QueueItem, "groupKey" | "callable" | "value" | "dealId" | "meetingId">> & { due?: string | null };

function make<Kind extends QueueKind>(kind: Kind, sourceId: string, source: ItemOf<Kind>["source"], now: Date, facts: RankFacts = {}, extras: Extras = {}): ItemOf<Kind> {
  const { due, ...rest } = extras;
  const dueAt = due ? new Date(due) : null;
  const overdue = facts.overdue ?? false;
  return { id: `${kind}:${sourceId}`, kind, verb: VERBS[kind], bucket: bucketFor(kind, facts), dueAt, overdue: overdue && Boolean(dueAt) && dueAt! < now, agent: AGENTS[kind], source, ...rest } as ItemOf<Kind>;
}

const late = (due: string | null | undefined, now: Date) => Boolean(due) && new Date(due!) < now;

function approvals({ review, reviewer, prospectsToReview }: QueueInput, now: Date): QueueItem[] {
  const out: QueueItem[] = [];
  if (review?.deal) out.push(make("deal_drafts", "all", { count: review.deal }, now));
  if (review?.campaign) out.push(make("campaign_steps", "all", { count: review.campaign }, now));
  if (reviewer?.research?.total) out.push(make("research", "sales", reviewer.research, now));
  if (reviewer?.partner) out.push(make("partner_research", "partner", { count: reviewer.partner }, now));
  if (reviewer?.backlog?.unassigned) out.push(make("backlog", "sales", reviewer.backlog, now));
  if (reviewer?.agency) out.push(make("agency", "sales", { count: reviewer.agency, withComments: reviewer.agencyComments ?? 0 }, now));
  if (reviewer?.older) out.push(make("older", "sales", { count: reviewer.older }, now));
  if (reviewer?.pauses) out.push(make("pauses_review", "sales", { count: reviewer.pauses }, now));
  if (prospectsToReview?.count) out.push(make("prospects_review", prospectsToReview.mine ? "mine" : "team", prospectsToReview, now));
  for (const fix of reviewer?.toFix ?? []) out.push(make("to_fix", fix.key, fix, now));
  return out;
}

function meetings({ day, cycle }: QueueInput, now: Date): QueueItem[] {
  const missing = cycle?.missing_notes ?? [];
  const noted = new Set(missing.map((row) => row.meeting_id));
  const DAY_MS = 86_400_000;
  return [
    ...missing.map((row) => make("missing_notes", row.meeting_id, row, now, {}, { due: row.scheduled_at, dealId: row.deal_id, meetingId: row.meeting_id })),
    ...day.to_close
      .filter((m) => !noted.has(m.id))
      .map((m) => make("log_outcome", m.id, m, now, { fresh: now.getTime() - new Date(m.at).getTime() < DAY_MS }, { due: m.at, dealId: m.deal?.id, meetingId: m.id })),
    ...(day.to_link ?? []).map((m) => make("link_account", m.id, m, now, {}, { due: m.at, meetingId: m.id })),
  ];
}

const AT_RISK = new Set(["deal_risk", "champion_moved"]);

function decisions(input: QueueInput, now: Date): QueueItem[] {
  const { day, cycle, alerts } = input;
  return [
    ...qualifyRows(cycle?.decisions ?? [], day.first_meetings, now).map((row) =>
      make("qualify", row.dealId ?? row.firstMeeting?.meeting_id ?? row.dealName, row, now, { overdue: row.overdue }, { due: row.dueAt, dealId: row.dealId ?? undefined, meetingId: row.firstMeeting?.meeting_id }),
    ),
    ...day.replies.map((reply) => make("reply", reply.activity_id, reply, now, {}, { due: reply.at, callable: reply.prospect.phone ? reply.prospect : undefined })),
    ...day.suggestions.map((s) => make("suggestion", s.notification_id, s, now, {}, { due: s.at })),
    ...(alerts ?? []).map((alert) =>
      // Risk stays a row of its own: one of those buried in a group is the alert that gets missed.
      make("intent", alert.id, alert, now, { atRisk: AT_RISK.has(alert.kind ?? "") }, { dealId: alert.deal_id ?? undefined, groupKey: AT_RISK.has(alert.kind ?? "") ? undefined : "intent:signal" }),
    ),
  ];
}

const callableOf = (task: TaskItem): QueueItem["callable"] =>
  task.step?.type === "call" && task.prospect?.phone
    ? { ...task.prospect, title: null, account: null, status: null, last_disposition: null }
    : undefined;

function work({ day }: QueueInput, now: Date): QueueItem[] {
  const out: QueueItem[] = day.followups.map((f) => make("callback", f.prospect.id, f, now, { overdue: late(f.due_at, now) }, { due: f.due_at, callable: f.prospect.phone ? f.prospect : undefined }));
  for (const task of day.tasks) {
    if (task.status !== "open") continue;
    const overdue = late(task.due_at, now);
    if (task.kind === "sequence" && task.step) {
      out.push(make("step", task.id, task, now, { overdue }, { due: task.due_at, callable: callableOf(task), groupKey: `seq:${task.step.sequence_id}:${task.step.number}` }));
    } else if (task.recommended_action === "deal_commitment") {
      out.push(make("commitment", task.id, task, now, { overdue }, { due: task.due_at, dealId: task.record?.type === "deal" ? task.record.id : undefined }));
    } else if (task.recommended_action === "follow_up_personally") {
      out.push(make("task", task.id, task, now, { overdue, backlog: true }, { due: task.due_at, groupKey: "warm_followups" }));
    } else {
      out.push(make("task", task.id, task, now, { overdue }, { due: task.due_at }));
    }
  }
  for (const lead of day.new_leads) {
    const phone = lead.prospects.find((person) => person.phone);
    out.push(make("new_lead", lead.account.id, lead, now, { overdue: late(lead.due_at, now) }, { due: lead.due_at, callable: phone, groupKey: `lead:${lead.channel ?? "none"}` }));
  }
  return out;
}

function deals(input: QueueInput, now: Date): QueueItem[] {
  const { moves, quiet } = dealRows(input.day.deals, input.cycle?.deals ?? []);
  const waiting = (reasons: string[], state?: string | null) => reasons.includes("waiting_on_us") || state === "waiting_on_us";
  return [
    ...moves.map((row) => {
      const waitingOnUs = waiting(row.reasons, row.engagement?.state);
      // Someone waiting stays a row of its own; a pile of late next steps is one job.
      const groupKey = !waitingOnUs && row.reasons.includes("next_step_overdue") ? "next_step_overdue" : undefined;
      return make("deal_move", row.id, row, now, { waitingOnUs }, { dealId: row.id, value: row.value ?? 0, due: row.nextStepDueAt, groupKey });
    }),
    ...quiet.map((row) => make("cooling", row.id, row, now, {}, { dealId: row.id, value: row.value ?? 0, groupKey: "cooling" })),
    ...(input.closeDatesSnoozed ? [] : input.day.close_dates.map((deal) => make("close_date", deal.id, deal, now, {}, { dealId: deal.id, value: deal.value ?? 0, groupKey: "close_dates" }))),
    ...(input.cycle?.meddpicc ?? []).map((row) => make("meddpicc", row.deal_id, row, now, {}, { dealId: row.deal_id, groupKey: "meddpicc" })),
    ...(input.cycle?.to_move ?? []).filter((row) => !input.moveAsksSkipped?.includes(row.meeting_id)).map((row) => make("move_ask", row.deal_id, row, now, {}, { dealId: row.deal_id, meetingId: row.meeting_id })),
  ];
}

const isEscalation = (item: InboxItem) => item.kind === "deal_cycle_reminder" && item.title.startsWith("Escalation:");

/** Bells, once each: dropped when the same deal or meeting already has its own row, and never lost for want of a kind the persona can see. */
function bells({ day, dayReview }: QueueInput, shown: QueueItem[], hides: ReadonlySet<QueueKind>, now: Date): QueueItem[] {
  const covered = new Set<string>();
  for (const item of shown) {
    if (["missing_notes", "qualify", "reply"].includes(item.kind)) {
      if (item.dealId) covered.add(item.dealId);
      if (item.meetingId) covered.add(item.meetingId);
      if (item.kind === "reply") covered.add(item.source.prospect.id);
    }
  }
  // The team block already lists these, so the queue doesn't say it twice.
  const inTeamBlock = new Set((dayReview?.escalations ?? []).map((row) => row.deal_id));
  const out: QueueItem[] = [];
  for (const item of day.inbox) {
    const recordId = item.record?.id;
    if (item.kind === "reply_received" || (recordId && covered.has(recordId))) continue;
    const dealId = item.record?.type === "deal" ? item.record.id : undefined;
    if (isEscalation(item)) {
      if (dealId && inTeamBlock.has(dealId)) continue;
      out.push(hides.has("escalation") ? make("inbox", item.id, item, now) : make("escalation", item.id, { item, review: null }, now, {}, { dealId }));
    } else if (item.kind === "deal_pricing_approval") {
      out.push(hides.has("pricing") ? make("inbox", item.id, item, now) : make("pricing", item.id, item, now, {}, { dealId }));
    } else if (item.kind === "deal_update_asked" && dealId) {
      out.push(make("update_asked", item.id, item, now, {}, { dealId }));
    } else {
      out.push(make("inbox", item.id, item, now));
    }
  }
  return out;
}

/** Everything the agents and the CRM want from this person today, each thing once, in the order to do them. */
export function buildQueue(input: QueueInput, persona: DayPersona, now: Date): QueueItem[] {
  const { hides } = DAY[persona];
  const idle = input.noCampaign && input.noCampaign.none_yet + input.noCampaign.not_enrolled > 0 ? [make("no_campaign", input.noCampaign.workspace, input.noCampaign, now)] : [];
  const shown = [...idle, ...(input.fitAccounts ?? []).map((item) => make("fit_account", item.company_id, item, now)), ...(input.needsYou ?? []).map((item) => make("needs_you", `${item.kind}:${item.id}`, item, now)), ...approvals(input, now), ...meetings(input, now), ...decisions(input, now), ...work(input, now), ...deals(input, now)].filter((item) => !hides.has(item.kind));
  return rank([...shown, ...bells(input, shown, hides, now)]);
}

export const DUE_KINDS = new Set<QueueKind>(["callback", "step", "commitment", "task"]);

/** The queue's side of the sidebar badge: what's due by tonight, each grouped row's members counted one by one. */
export function dueCount(items: QueueItem[], now: Date): number {
  const tonight = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59, 999);
  return items.filter((item) => DUE_KINDS.has(item.kind) && item.dueAt && item.dueAt <= tonight).length;
}

export interface Dial {
  prospectId: string;
  name: string;
  phone: string | null;
  cadenceTaskId?: string;
  timezone?: string | null;
  timezone_source?: string | null;
}

export function dialOf(item: QueueItem): Dial | null {
  if (!item.callable?.phone) return null;
  return { prospectId: item.callable.id, name: item.callable.name, phone: item.callable.phone, cadenceTaskId: item.kind === "step" ? item.source.id : undefined, timezone: item.callable.timezone, timezone_source: item.callable.timezone_source };
}

/** Who "Start calling" runs through, each person once: those known to be in their hours first, then the rest in the queue's order. An unknown time zone is never left out. */
export function dialList(items: QueueItem[], now: Date = new Date()): Dial[] {
  const seen = new Set<string>();
  const dials = items.flatMap((item) => {
    const dial = dialOf(item);
    if (!dial || seen.has(dial.prospectId)) return [];
    seen.add(dial.prospectId);
    return [dial];
  });
  return hoursFirst(dials, (dial) => dial, now);
}

/** The calls "Start calling" skips for having no number to dial: call steps and callbacks, each person once. */
export function noNumberList(items: QueueItem[]): { id: string; name: string }[] {
  const seen = new Map<string, string>();
  for (const item of items) {
    const person = item.kind === "step" && item.source.step?.type === "call" ? item.source.prospect : item.kind === "callback" ? item.source.prospect : null;
    if (person && !person.phone && !seen.has(person.id)) seen.set(person.id, person.name);
  }
  return [...seen].map(([id, name]) => ({ id, name }));
}
