import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import type { TeamMember } from "@/shared/api/generated/model";
import { getGetOverdueQueryKey, getOverdue } from "@/shared/api/generated/my-day/my-day";
import { scorecards, type ScorecardMetric } from "@/shared/api/legacyAnalytics";
import { cn } from "@/shared/lib/cn";

const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;
const STALE = 5 * 60_000;
const COLUMNS: { key: string; label: string }[] = [
  { key: "calls_made", label: "Calls" },
  { key: "calls_connected", label: "Connected" },
  { key: "emails_sent", label: "Emails" },
  { key: "linkedin_whatsapp_touches", label: "LinkedIn" },
  { key: "demos_booked", label: "Meetings booked" },
];

function shown(metric: ScorecardMetric | undefined): string {
  if (!metric) return "—";
  return metric.target ? `${Math.round(metric.value)} / ${Math.round(metric.target)}` : String(Math.round(metric.value));
}

/** After the rest of the page has had the connections: sixteen slow calls fired at once (one My day and one scorecard per SDR) held up the first paint. It's two calls now, for the whole table. */
const START_AFTER_MS = 2000;

/** True once the element is on screen and the page has had its moment, so the per-SDR numbers load behind what the person came for. */
function useWhenShown() {
  const ref = useRef<HTMLElement | null>(null);
  const [onScreen, setOnScreen] = useState(typeof IntersectionObserver === "undefined");
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setWaited(true), START_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, []);
  const node = ref.current;
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined" || !node) return;
    const watcher = new IntersectionObserver((entries) => entries.some((entry) => entry.isIntersecting) && setOnScreen(true));
    watcher.observe(node);
    return () => watcher.disconnect();
  }, [node]);
  return { ref, show: onScreen && waited };
}

/** Each SDR's week against target, the same numbers as Sales analytics. In name order: it's a check-in, not a leaderboard. */
export function SdrRollup({ team }: { team: TeamMember[] }) {
  const sdrs = team.filter((member) => member.role === "sdr").sort((a, b) => a.name.localeCompare(b.name));
  const { ref, show } = useWhenShown();
  const ids = sdrs.map((sdr) => sdr.id);
  const keys = COLUMNS.map((column) => column.key);
  // One call each for the whole table: the numbers, and the overdue counts, without building anyone's full day.
  const weeks = useQuery({ queryKey: ["scorecards", ids, "week", keys], queryFn: () => scorecards(ids, "week", keys), staleTime: STALE, retry: false, enabled: show && ids.length > 0 });
  const overdues = useQuery({ queryKey: getGetOverdueQueryKey({ tz: TZ, person: ids }), queryFn: () => getOverdue({ tz: TZ, person: ids }), staleTime: STALE, retry: false, enabled: show && ids.length > 0 });
  if (!sdrs.length) return null;
  return (
    <section ref={ref} aria-label="SDRs this week" data-tour="myday-sdr-rollup" className="flex min-w-0 flex-col gap-1.5">
      <h3 className="text-xs font-medium text-fg-muted">SDRs this week</h3>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[34rem] text-left text-xs">
          <thead className="text-fg-subtle">
            <tr>
              <th className="py-1 pr-3 font-medium">SDR</th>
              {COLUMNS.map((column) => (
                <th key={column.key} className="py-1 pr-3 text-right font-medium whitespace-nowrap">
                  {column.label}
                </th>
              ))}
              <th className="py-1 text-right font-medium">Overdue</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle">
            {sdrs.map((sdr) => {
              const metrics = weeks.data?.find((card) => card.rep_id === sdr.id)?.metrics ?? [];
              const overdue = overdues.data?.find((row) => row.person_id === sdr.id)?.overdue;
              return (
                <tr key={sdr.id}>
                  <td className="max-w-40 truncate py-1.5 pr-3 text-fg">{sdr.name}</td>
                  {COLUMNS.map((column) => (
                    <td key={column.key} className="py-1.5 pr-3 text-right text-fg-muted tabular-nums">
                      {shown(metrics.find((metric) => metric.key === column.key))}
                    </td>
                  ))}
                  <td className={cn("py-1.5 text-right tabular-nums", overdue ? "font-medium text-danger" : "text-fg-muted")}>{overdue ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
