import { useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { getEventResultsQueryKey, showLastEditionsLessons, useEventResults } from "@/shared/api/generated/events/events";
import type { Actuals, EventResults, GoalProgress, MoneyGoal, WebinarResults } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { useCan } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { plural, SectionStack, type StackSection } from "../SectionStack";
import { SlotButton } from "../SlotRun";
import { moneyText, totalsText } from "../spendLines";
import { GoalsForm } from "./GoalsForm";
import { LessonsPanel } from "./LessonsPanel";
import { PostReviewPanel } from "./PostReviewPanel";

const sign = (n: number) => (n > 0 ? `+${n}` : String(n));
const cents = (n: number, code: string) => moneyText(n / 100, code);
const money = (list: { currency: string; amount_cents: number }[] | undefined) => totalsText(list) || "None yet";

function Row({ label, goal, actual, note }: { label: string; goal: ReactNode; actual: ReactNode; note?: ReactNode }) {
  return (
    <li className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5 px-3 py-2">
      <span className="min-w-0 flex-1 basis-32 text-sm font-medium text-fg">{label}</span>
      {goal === "" ? null : <span className="text-xs text-fg-muted">Goal {goal}</span>}
      <span className="text-sm font-medium tabular-nums">{actual}</span>
      {note ? <span className="basis-full text-xs text-fg-muted">{note}</span> : null}
    </li>
  );
}

const countRow = (label: string, m: GoalProgress) => <Row key={label} label={label} goal={m.goal ?? "not set"} actual={m.actual} note={m.delta == null ? undefined : `${sign(m.delta)} against the goal`} />;
const moneyRow = (label: string, m: MoneyGoal) => (
  <Row key={label} label={label} goal={m.goal_cents != null && m.currency ? cents(m.goal_cents, m.currency) : "not set"} actual={m.goal_cents != null && m.currency ? cents(m.actual_cents ?? 0, m.currency) : money(m.actual)}
    note={[m.delta_cents != null && m.currency ? `${m.delta_cents > 0 ? "+" : ""}${cents(m.delta_cents, m.currency)} against the goal` : null, (m.actual ?? []).length > 1 || (m.goal_cents != null && (m.actual ?? []).some((a) => a.currency !== m.currency)) ? `All currencies seen, kept apart: ${money(m.actual)}` : null].filter(Boolean).join(". ") || undefined} />
);

function GoalsSection({ eventId, data }: { eventId: string; data: EventResults }) {
  const [editing, setEditing] = useState(false);
  return (
    <div className="flex min-w-0 flex-col gap-3" data-tour="event-results-goals">
      <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle" aria-label="Goals against actuals">
        {countRow("Meetings booked", data.meetings)}
        {countRow("Demos", data.demos)}
        {moneyRow("Pipeline", data.pipeline)}
        {moneyRow("Cost", data.cost)}
      </ul>
      <p className="text-xs text-fg-muted" data-tour="event-results-counting">{data.counting_note}</p>
      {data.can_edit_goals ? (editing ? <GoalsForm eventId={eventId} goals={data.goals} onDone={() => setEditing(false)} /> : <div><Button size="sm" variant="secondary" onClick={() => setEditing(true)}>Set goals</Button></div>) : <p className="text-xs text-fg-muted">Only people who manage events set goals.</p>}
      {(data.history ?? []).length ? (
        <details className="text-xs text-fg-muted"><summary className="cursor-pointer">Goal history ({(data.history ?? []).length})</summary>
          <ul className="mt-1 flex flex-col gap-1">{(data.history ?? []).map((h) => <li key={h.id} className="break-words">{h.text}{h.by ? ` (${h.by.name}, ${formatDay(h.at)})` : ""}</li>)}</ul>
        </details>
      ) : null}
    </div>
  );
}

function Counts({ title, items }: { title: string; items: { key: string; label: string; count: number }[] }) {
  return (
    <div className="min-w-0">
      <p className="text-xs font-medium text-fg-muted">{title}</p>
      <ul className="mt-1 flex flex-wrap gap-2">{items.map((b) => <li key={b.key} className="rounded-md bg-surface-raised px-2 py-1 text-sm tabular-nums">{b.label}: {b.count}</li>)}</ul>
    </div>
  );
}

function LeadsSection({ a }: { a: Actuals }) {
  if (!a.leads.total) return <p className="text-sm text-fg-muted">No leads were captured at this event yet.</p>;
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <Counts title="By rating" items={a.leads.by_rating ?? []} />
      <Counts title="By how they ended" items={a.leads.by_end_status ?? []} />
      <div className="min-w-0 text-sm">
        <p className="text-xs font-medium text-fg-muted">Deals made from leads</p>
        <p>{plural(a.deals.count, "deal")}{a.deals.without_amount ? `, ${a.deals.without_amount} without an amount` : ""}</p>
        <p className="tabular-nums">{money(a.deals.amounts)}</p>
      </div>
    </div>
  );
}

function SpendSection({ a }: { a: Actuals }) {
  const s = a.spend;
  return (
    <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
      <Row label="Cost" goal="" actual={money(s.cost)} note="Spend lines plus approved requests that no line points at. One total per currency." />
      <Row label="Spend lines entered" goal="" actual={money(s.spend_lines)} />
      <Row label="Approved, not on a line" goal="" actual={money(s.approved_not_on_a_line)} />
      <Row label="Pending approval (not counted)" goal="" actual={money(s.pending)} />
      <Row label="Cost per meeting" goal="" actual={(s.cost_per_meeting_by_currency ?? []).length ? (s.cost_per_meeting_by_currency ?? []).map((c) => cents(c.amount_cents, c.currency)).join(" · ") : "Not shown"} note={(s.cost_per_meeting_by_currency ?? []).length ? undefined : "Shown once there is a meeting tagged to the event and some cost; one figure for each currency, never converted."} />
    </ul>
  );
}

function WebinarSection({ w }: { w: WebinarResults }) {
  if (!w.has_source) return <p className="text-sm text-fg-muted">{w.note ?? "No source yet"}: the Zoom sync has not brought anyone in for this webinar.</p>;
  return (
    <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
      <Row label="Registered" goal="" actual={w.registered} />
      <Row label="Attended" goal="" actual={w.attended} />
      <Row label="Attendance rate" goal="" actual={w.attendance_rate_pct == null ? "Not shown" : `${w.attendance_rate_pct}%`} />
      <Row label="Meetings from attendees" goal="" actual={w.meetings_from_attendees} note="Meetings tagged to this event with a company an attendee belongs to." />
      <Row label="Cost per attendee" goal="" actual={w.cost_per_attendee?.length ? money(w.cost_per_attendee) : "Not shown"} note="One figure per currency, never converted." />
      <Row label="As of" goal="" actual={w.as_of ? formatDay(w.as_of) : "No sync yet"} note="The last Zoom sync." />
    </ul>
  );
}

function GroupsSection({ data }: { data: EventResults }) {
  const tier = Boolean(data.tier1_available);
  return (
    <div className="min-w-0 overflow-x-auto">
      <table className="w-full min-w-[20rem] text-left text-sm">
        <thead><tr className="text-xs text-fg-muted"><th className="py-1 pr-2 font-medium">Group</th><th className="px-2 font-medium">Accounts</th><th className="px-2 font-medium">Replies</th><th className="px-2 font-medium" title="Meetings held or booked for this event; cancelled ones are left out">Meetings booked</th><th className="px-2 font-medium">Demos</th>{tier ? <th className="px-2 font-medium">Tier 1</th> : null}</tr></thead>
        <tbody className="divide-y divide-line-subtle tabular-nums">
          {data.groups.map((g) => (
            <tr key={g.group}><th scope="row" className="py-1.5 pr-2 font-normal">{g.label}</th><td className="px-2">{g.accounts}</td><td className="px-2">{g.replies}</td><td className="px-2">{g.meetings}</td><td className="px-2">{g.demos}</td>
              {tier ? <td className="px-2">{g.tier1 ? `${g.tier1.accounts} acc · ${g.tier1.replies} rep · ${g.tier1.meetings} mtg` : "-"}</td> : null}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function UnmatchedSection({ data }: { data: EventResults }) {
  const u = data.unmatched;
  if (!u.count) return <p className="text-sm text-fg-muted">Every captured lead is tied to a company in the CRM.</p>;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-sm text-fg" role="note">{u.note}</p>
      <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
        {(u.items ?? []).map((i) => (
          <li key={i.lead_id} className="min-w-0 px-3 py-2"><p className="break-words text-sm font-medium">{i.name}</p><p className="break-words text-xs text-fg-muted">{[i.person, i.domain, i.rating].filter(Boolean).join(" · ")}</p></li>
        ))}
      </ul>
      {u.count > (u.items ?? []).length ? <p className="text-xs text-fg-muted">Showing {(u.items ?? []).length} of {u.count}.</p> : null}
    </div>
  );
}

function LessonsSection({ eventId, data, refresh }: { eventId: string; data: EventResults; refresh: () => unknown }) {
  const mayAsk = useCan("manage_sourcing");
  const l = data.lessons;
  const action = mayAsk && l.previous ? (
    <SlotButton slot="events.review" run={() => showLastEditionsLessons(eventId)} refresh={refresh} disabled={l.status === "queued" || l.status === "running"} note="Asked. The lessons show here when ready.">{l.summary ? "Re-run" : "Show last edition's lessons"}</SlotButton>
  ) : null;
  return <LessonsPanel l={l} action={action} />;
}

/** An event's Results: goals beside what happened, leads and deals, spend, groups, scans not in the CRM and last edition's lessons. One column, every section folds. */
export function ResultsTab({ eventId }: { eventId: string }) {
  const queryClient = useQueryClient();
  const query = useEventResults(eventId);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="The results didn't load" />;
  const data = query.data;
  const refresh = () => queryClient.invalidateQueries({ queryKey: getEventResultsQueryKey(eventId) });
  const a = data.actuals;
  const sections: StackSection[] = [
    { id: "goals", title: "Goals and actuals", tour: "event-results-section-goals", count: `${a.meetings} ${a.meetings === 1 ? "meeting" : "meetings"}, ${plural(a.demos, "demo")}`, render: () => <GoalsSection eventId={eventId} data={data} /> },
    { id: "leads", title: "Leads and deals", count: plural(a.leads.total, "lead"), done: a.deals.count ? plural(a.deals.count, "deal") : undefined, render: () => <LeadsSection a={a} /> },
    { id: "spend", title: "Spend", count: totalsText(a.spend.cost) || "No cost yet", render: () => <SpendSection a={a} /> },
    ...(data.webinar ? [{ id: "webinar", title: "Webinar results", tour: "event-results-webinar", count: data.webinar.has_source ? `${data.webinar.attended} of ${data.webinar.registered} attended` : "No source yet", render: () => <WebinarSection w={data.webinar as WebinarResults} /> }] : []),
    { id: "groups", title: "Replies and meetings by group", count: plural(data.groups.length, "group"), render: () => <GroupsSection data={data} /> },
    { id: "unmatched", title: "Scans not in the CRM", count: plural(data.unmatched.count, "scan"), render: () => <UnmatchedSection data={data} /> },
    { id: "post-review", title: "Post-event review", count: undefined, render: () => <PostReviewPanel eventId={eventId} /> },
    { id: "lessons", title: "Last edition's lessons", count: data.lessons.summary ? "Ready" : data.lessons.previous ? "Not asked yet" : "No earlier edition", render: () => <LessonsSection eventId={eventId} data={data} refresh={refresh} /> },
  ];
  if (!sections.length) return <EmptyState title="Nothing to show" description="" />;
  return <SectionStack label="Results sections" prefix="results" store="events.results.collapsed" tour="event-results-jump" sections={sections} />;
}
