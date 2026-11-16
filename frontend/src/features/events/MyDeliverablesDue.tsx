import { CalendarClock } from "lucide-react";
import { Link } from "react-router-dom";

import { useMyEventDeliverables } from "@/shared/api/generated/events/events";
import type { DeliverableRow, MyDeliverables } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Card, Skeleton } from "@/shared/ui";
import { localDay } from "./localDay";

const MINUTE = 60_000;
const BUCKETS = [
  { key: "overdue", label: "Overdue", tone: "text-danger" },
  { key: "due_today", label: "Due today", tone: "text-fg" },
  { key: "next_14_days", label: "Next 14 days", tone: "text-fg-muted" },
] as const;

function byEvent(rows: DeliverableRow[]): { id: string; name: string; rows: DeliverableRow[] }[] {
  const groups = new Map<string, { id: string; name: string; rows: DeliverableRow[] }>();
  for (const row of rows) {
    const group = groups.get(row.event_id) ?? { id: row.event_id, name: row.event_name, rows: [] };
    group.rows.push(row);
    groups.set(row.event_id, group);
  }
  return [...groups.values()];
}

/** Presentational: the three buckets, each grouped by event, every row a link to the event page. */
export function DeliverablesList({ data }: { data: MyDeliverables }) {
  return (
    <div className="flex flex-col gap-4 p-4">
      {BUCKETS.map(({ key, label, tone }) => {
        const rows = data[key] ?? [];
        if (!rows.length) return null;
        return (
          <section key={key} aria-label={label} className="flex flex-col gap-2">
            <h3 className={`text-xs font-medium tracking-wide uppercase ${tone}`}>
              {label} <span className="tabular-nums">({rows.length})</span>
            </h3>
            {byEvent(rows).map((group) => (
              <div key={group.id} className="flex flex-col gap-1">
                <Link to={`/events/${group.id}`} className="text-sm font-medium hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                  {group.name}
                </Link>
                <ul className="flex flex-col divide-y divide-line-subtle rounded-md border border-line">
                  {group.rows.map((row) => (
                    <li key={`${row.kind}:${row.id}`}>
                      <Link to={`/events/${row.event_id}`} className="flex items-baseline justify-between gap-3 px-3 py-2 text-sm hover:bg-surface-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                        <span className="min-w-0 break-words">{row.title}</span>
                        <span className={`shrink-0 text-xs tabular-nums ${key === "overdue" ? "text-danger" : "text-fg-muted"}`}>{formatDay(row.due)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        );
      })}
    </div>
  );
}

/**
 * "Event deliverables due": the signed-in person's open event tasks and open checklist items with a due date, in their own workspace.
 * Shows nothing when nothing is due (unless `showEmpty`) and nothing while loading fails, so a page never loses its own content to it.
 */
export function MyDeliverablesDue({ workspace, showEmpty = false }: { workspace: "sales" | "marketing"; showEmpty?: boolean }) {
  const { data, isLoading, error } = useMyEventDeliverables({ today: localDay(), workspace }, { query: { staleTime: MINUTE } });
  if (error) return null;
  if (isLoading) return <Skeleton className="h-24" />;
  const total = data ? (data.overdue?.length ?? 0) + (data.due_today?.length ?? 0) + (data.next_14_days?.length ?? 0) : 0;
  if (!data || (!total && !showEmpty)) return null;
  return (
    <Card id="event-deliverables-due" data-tour="event-deliverables-due" aria-labelledby="event-deliverables-title">
      <div className="flex items-center gap-2 border-b border-line px-4 py-3">
        <CalendarClock className="size-4 text-fg-muted" aria-hidden />
        <h2 id="event-deliverables-title" className="text-sm font-semibold">
          Event deliverables due
        </h2>
        <span className="text-xs text-fg-muted tabular-nums">{total}</span>
      </div>
      {total ? <DeliverablesList data={data} /> : <p className="p-4 text-sm text-fg-muted">Nothing is due for you on an event in the next 14 days.</p>}
    </Card>
  );
}
