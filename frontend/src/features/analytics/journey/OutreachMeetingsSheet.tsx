import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetAnalyticsOutreachMeetings } from "@/shared/api/generated/analytics/analytics";
import type { GetAnalyticsOutreachMeetingsKind, OutreachMeetingCounts } from "@/shared/api/generated/model";
import { formatDay, formatNumber, humanize } from "@/shared/lib/format";
import { Dialog, EmptyState, ErrorState, Skeleton } from "@/shared/ui";
import { chip } from "../chip";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";

export interface MeetingDrill {
  repId: string;
  repName: string;
  /** Which column it was opened from. */
  column: "booked" | "in_period";
  /** The whole team's meetings, each once (the team line). */
  team?: boolean;
  counts: OutreachMeetingCounts;
}

export const NO_MEETINGS: OutreachMeetingCounts = { booked: 0, booked_in_period: 0, booked_future: 0, in_period: 0, in_period_booked: 0, in_period_earlier: 0, held: 0, no_show: 0, rescheduled: 0 };

type Kind = GetAnalyticsOutreachMeetingsKind;
const CHIPS: Record<MeetingDrill["column"], { kind: Kind; label: string; count: (c: OutreachMeetingCounts) => number | undefined }[]> = {
  booked: [
    { kind: "booked", label: "All booked", count: (c) => c.booked },
    { kind: "booked_in_period", label: "Meeting in period", count: (c) => c.booked_in_period },
    { kind: "booked_future", label: "Meeting after period", count: (c) => c.booked_future },
  ],
  in_period: [
    { kind: "in_period", label: "All in period", count: (c) => c.in_period },
    { kind: "in_period_booked", label: "Booked in period", count: (c) => c.in_period_booked },
    { kind: "in_period_earlier", label: "Booked earlier", count: (c) => c.in_period_earlier },
    { kind: "held", label: "Held", count: (c) => c.held },
    { kind: "no_show", label: "No-show", count: (c) => c.no_show },
    { kind: "rescheduled", label: "Rescheduled", count: (c) => c.rescheduled },
  ],
};

const n = (value?: number) => formatNumber(value ?? 0);
/** "x in period, y future" under Meetings booked. */
export const bookedSub = (c: OutreachMeetingCounts) => (c.booked ? `${n(c.booked_in_period)} in period, ${n(c.booked_future)} future` : "");
/** "p booked in period, q booked earlier", then what became of them. */
export const periodSub = (c: OutreachMeetingCounts) =>
  c.in_period ? `${n(c.in_period_booked)} booked in period, ${n(c.in_period_earlier)} booked earlier · ${n(c.held)} held, ${n(c.no_show)} no-shows, ${n(c.rescheduled)} rescheduled` : "";

/** The first meetings from outreach behind one number: company, meeting date, type, status, deal and the touch that led to it. */
export function OutreachMeetingsSheet({ drill, scope, onClose }: { drill: MeetingDrill; scope: AnalyticsScope; onClose: () => void }) {
  const chips = CHIPS[drill.column];
  const [kind, setKind] = useState<Kind>(chips[0].kind);
  const { data, isLoading, error } = useGetAnalyticsOutreachMeetings({ kind, ...(drill.team ? { team: true } : drill.repId ? { user_id: drill.repId } : {}), ...v2Params(scope) });
  return (
    <Dialog
      open
      side="right"
      className="w-[min(46rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title={`${drill.column === "booked" ? "Meetings booked" : "Meetings in period"} · ${drill.repName}${data ? `: ${formatNumber(data.total)}` : ""}`}
      description={`First meetings from outreach · ${scopeLabel(scope)}`}
    >
      <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Which meetings">
        {chips.map((c) => (
          <button key={c.kind} type="button" className={chip(c.kind === kind)} onClick={() => setKind(c.kind)}>
            {c.label}{drill.team ? "" : ` (${n(c.count(drill.counts))})`}
          </button>
        ))}
      </div>
      {isLoading ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <ErrorState title="Couldn't load these meetings" />
      ) : !data?.meetings.length ? (
        <EmptyState title="Nothing here" description="No first meeting from outreach behind this number." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {data.meetings.map((m) => (
            <li key={m.id} className="py-2.5 text-sm">
              <p className="font-medium text-fg">
                <Link to={`/meetings/${m.id}`} className="hover:underline">
                  {m.account ?? m.title ?? "Meeting"}
                </Link>
              </p>
              <p className="text-xs text-fg-muted">
                {[`meeting ${formatDay(m.meeting_at.slice(0, 10))}`, `booked ${formatDay(m.booked_at.slice(0, 10))}`, m.type ? humanize(m.type) : null, m.status ? humanize(m.status) : null, m.deal ? `deal ${m.deal}` : null].filter(Boolean).join(" · ")}
              </p>
              <p className="text-xs text-fg-muted">Led to by: {m.touch}{m.ae ? ` · AE ${m.ae}` : ""}{m.sdr ? ` · SDR ${m.sdr}` : ""}</p>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
