import type { ReactNode } from "react";

import type { Lessons, ReviewedActuals } from "@/shared/api/generated/model";
import { formatDateTime, formatDay } from "@/shared/lib/format";
import { Badge, type BadgeTone } from "@/shared/ui";
import { totalsText } from "../spendLines";

const SUGGESTION: Record<string, { label: string; tone: BadgeTone; hint: string }> = {
  repeat: { label: "Repeat it", tone: "success", hint: "The agent suggests going again." },
  change: { label: "Change it", tone: "warning", hint: "The agent suggests going again with changes." },
  drop: { label: "Drop it", tone: "danger", hint: "The agent suggests not going again." },
};
type Row = Record<string, unknown>;
const isRecord = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const shown = (v: unknown): string => (typeof v === "number" ? v.toLocaleString() : typeof v === "string" && v.trim() ? v.trim() : "-");

/** The agent's numbers beside the CRM's own count of the same edition, so a disagreement is visible. Money is never added across currencies. */
export function compared(l: Lessons): { key: string; label: string; goal: string; agent: string; crm: string; differs: boolean }[] {
  const mine: ReviewedActuals | null | undefined = l.crm_actuals;
  const vs = isRecord(l.vs_goal) ? l.vs_goal : {};
  const money = (list: { currency: string; amount_cents: number }[] | undefined) => (list && list.length ? totalsText(list) : "None");
  const spec: [string, string, string | null][] = [
    ["meetings", "Meetings", mine ? String(mine.meetings) : null],
    ["demos", "Demos", mine ? String(mine.demos) : null],
    ["pipeline", "Pipeline", mine ? money(mine.pipeline) : null],
    ["cost", "Cost", mine ? money(mine.cost) : null],
  ];
  return spec.flatMap(([key, label, crm]) => {
    const v = vs[key];
    if (!isRecord(v) && crm === null) return [];
    const o = isRecord(v) ? v : {};
    const agentActual = typeof o.actual === "number" ? o.actual : null;
    const differs = (key === "meetings" || key === "demos") && agentActual !== null && crm !== null && String(agentActual) !== crm;
    return [{ key, label, goal: shown(o.target), agent: shown(o.actual), crm: crm ?? "-", differs }];
  });
}

function List({ title, items }: { title: string; items: string[] | undefined }) {
  if (!items?.length) return null;
  return (
    <div className="min-w-0">
      <h4 className="text-xs font-medium text-fg-muted">{title}</h4>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{items.map((t, i) => <li key={`${i}-${t}`} className="min-w-0 break-words">{t}</li>)}</ul>
    </div>
  );
}

/** The stored review of the last edition: what to repeat, what to stop, the numbers compared and the notes for next time. A draft to read; it changes and sends nothing. */
export function LessonsPanel({ l, action }: { l: Lessons; action: ReactNode }) {
  const rows = compared(l);
  const say = l.recommendation ? SUGGESTION[l.recommendation] : undefined;
  const running = l.status === "queued" || l.status === "running";
  const prev = l.previous;
  return (
    <div className="flex min-w-0 flex-col gap-3" data-tour="event-results-lessons">
      <p className="min-w-0 break-words text-sm text-fg-muted">{prev ? `Last edition: ${prev.name}${prev.date_start ? `, ${formatDay(prev.date_start)}` : ""}.` : "There is no earlier edition of this event in the CRM to look back on. An earlier edition is another event with the same name and an earlier start date, so a first edition, or an event with no start date, has none."}</p>
      {action}
      {running ? <p role="status" className="text-sm text-fg-muted">The agent is reading last edition. The lessons show here when they are ready.</p> : null}
      {l.status === "failed" ? <p role="alert" className="min-w-0 break-words text-sm text-danger">The last attempt failed{l.error ? `: ${l.error}` : "."}{l.summary ? " The lessons below are from the earlier run." : ""}</p> : null}
      {prev && !l.summary && !running && l.status !== "failed" ? (
        <div className="min-w-0 rounded-md border border-dashed border-line p-3 text-sm text-fg-muted" data-testid="lessons-empty">
          No review of the last edition yet. When it is asked for, this shows what to repeat, what to stop and how last edition's numbers compare with its goals.
        </div>
      ) : null}
      {l.summary ? (
        <div className="flex min-w-0 flex-col gap-3" aria-label="Last edition's lessons" data-testid="lessons-body">
          {l.asked_at ? <p className="text-xs text-fg-muted">Drafted {formatDateTime(l.asked_at)}. A draft for people to read: it changes nothing and sends nothing.</p> : null}
          {say ? <div className="flex min-w-0 flex-wrap items-center gap-2"><Badge tone={say.tone}>{say.label}</Badge><span className="min-w-0 text-sm text-fg-muted">{say.hint}</span></div> : null}
          <p className="min-w-0 break-words whitespace-pre-line text-sm text-fg">{l.summary}</p>
          <div className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
            <List title="What to repeat" items={l.what_worked} />
            <List title="What to stop or change" items={l.what_didnt} />
          </div>
          <List title="Why" items={l.reasons} />
          {rows.length ? (
            <div className="min-w-0">
              <h4 className="mb-1 text-xs font-medium text-fg-muted">Numbers compared</h4>
              <ul className="flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle" aria-label="Numbers compared">
                {rows.map((r) => (
                  <li key={r.key} className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-0.5 px-3 py-2 text-sm">
                    <span className="min-w-0 flex-1 basis-24 font-medium">{r.label}</span>
                    <span className="text-xs text-fg-muted">Goal {r.goal}</span>
                    <span className="tabular-nums">Agent: {r.agent}</span>
                    <span className="tabular-nums">CRM: {r.crm}</span>
                    {r.differs ? <Badge tone="warning">Differs</Badge> : null}
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-xs text-fg-muted">The agent's figures are shown as it gave them; the CRM's are counted from the edition's own meetings, leads, deals and spend.</p>
            </div>
          ) : null}
          {l.next_year_notes ? <div className="min-w-0"><h4 className="text-xs font-medium text-fg-muted">Notes for next time</h4><p className="mt-1 min-w-0 break-words whitespace-pre-line text-sm">{l.next_year_notes}</p></div> : null}
        </div>
      ) : null}
    </div>
  );
}

