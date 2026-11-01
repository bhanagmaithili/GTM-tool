import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { EngagementChip } from "@/features/engagement/EngagementChip";
import { getGetMyDealCycleQueryKey, useGetMyDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Badge, Button } from "@/shared/ui";
import { Panel } from "@/features/myday/DayPanels";
import { NotesDialog } from "./NotesDialog";

const ROWS = "flex flex-col divide-y divide-line-subtle rounded-lg border border-line text-sm";

/** What the deal cycle needs from a rep today, on My day (spec 33.2 to 33.6). */
export function MyDayCycle() {
  const queryClient = useQueryClient();
  const now = useNow();
  const { data } = useGetMyDealCycle({ query: { refetchInterval: 120_000 } });
  const [adding, setAdding] = useState<{ id: string; title: string } | null>(null);
  if (!data) return null;
  return (
    <>
      {data.missing_notes.length ? (
        <Panel title="Notes we couldn't find" count={data.missing_notes.length} tone="danger" className="order-1" tour="myday-missing-notes">
          <ul className={ROWS}>
            {data.missing_notes.map((row) => (
              <li key={row.meeting_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <span className="min-w-0 flex-1 basis-48 break-words text-fg">
                  No transcript found for {row.title ?? row.deal_name}
                  <span className="block text-xs text-fg-muted">{formatDateTime(row.scheduled_at)}</span>
                </span>
                <Button size="sm" variant="primary" data-tour="myday-add-notes" onClick={() => setAdding({ id: row.meeting_id, title: row.title ?? row.deal_name })}>
                  Add notes
                </Button>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {data.briefs.length ? (
        <Panel title="Coming up" count={data.briefs.length} className="order-2" tour="myday-briefs">
          <ul className={ROWS}>
            {data.briefs.map((row) => (
              <li key={row.meeting_id} className="flex flex-col gap-1 px-3 py-2">
                <Link to={`/deals/${row.deal_id}?tab=cycle`} className="break-words font-medium text-fg hover:underline" data-tour="myday-brief-link">
                  {row.title ?? row.deal_name}
                </Link>
                <span className="text-xs text-fg-muted">
                  {formatDateTime(row.scheduled_at)}
                  {row.brief_ready ? "" : ", the brief's on its way"}
                </span>
                {row.highlights ? <p className="line-clamp-3 whitespace-pre-wrap break-words text-xs text-fg-muted">{row.highlights}</p> : null}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {data.decisions.length ? (
        <Panel title="Qualified or not?" count={data.decisions.length} className="order-2">
          <ul className={ROWS}>
            {data.decisions.map((row) => (
              <li key={row.deal_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <Link to={`/deals/${row.deal_id}?tab=cycle`} className="min-w-0 flex-1 basis-48 break-words text-fg hover:underline">
                  {row.deal_name}
                </Link>
                {row.due_at ? <span className="text-xs text-fg-muted">by {formatDate(row.due_at)}</span> : null}
                {row.overdue ? <Badge tone="danger">Overdue</Badge> : null}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {data.deals.length ? (
        <Panel title="Buyers to re-engage" count={data.deals.length} className="order-2" tour="myday-reengage">
          <ul className={ROWS}>
            {data.deals.map((row) => (
              <li key={row.deal_id} className="flex flex-col gap-0.5 px-3 py-2">
                <span className="flex flex-wrap items-center gap-2">
                  <Link to={`/deals/${row.deal_id}?tab=cycle`} className="min-w-0 break-words text-fg hover:underline">
                    {row.deal_name}
                  </Link>
                  <EngagementChip engagement={row.engagement} now={now} />
                </span>
                {row.next_action ? <span className="break-words text-xs text-fg-muted">Next: {row.next_action}</span> : null}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {adding ? <NotesDialog meetingId={adding.id} title={adding.title} onClose={() => setAdding(null)} onDone={() => void queryClient.invalidateQueries({ queryKey: getGetMyDealCycleQueryKey() })} /> : null}
    </>
  );
}
