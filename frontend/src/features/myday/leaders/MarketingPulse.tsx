import { useNavigate } from "react-router-dom";

import { compactMoney } from "@/features/analytics/charts/delta";
import { StatTile } from "@/features/analytics/charts/StatTile";
import { useGetMarketingSummary } from "@/shared/api/generated/marketing/marketing";
import { Skeleton } from "@/shared/ui";
import { PulseSection } from "./pulse";

/** The Head of Marketing's month at a glance: what came in, how fast sales picked it up, and what it turned into. */
export function MarketingPulse({ compact = false }: { compact?: boolean }) {
  const navigate = useNavigate();
  const summary = useGetMarketingSummary({ days: 30 }, { query: { staleTime: 5 * 60_000 } });
  const m = summary.data;
  if (summary.isLoading) return <Skeleton className="h-32" />;
  if (!m) return null;
  const demos = m.funnel.find((step) => step.key === "demo_done") ?? m.funnel[m.funnel.length - 2];
  const waiting = m.pickup.unassigned + m.pickup.overdue;
  const channels = [...m.channels].sort((a, b) => b.added - a.added).slice(0, compact ? 3 : 5);

  return (
    <PulseSection title="Inbound" meta="Last 30 days · same numbers as Marketing inbound" to="/marketing" more="Marketing inbound">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <StatTile label="Leads added" value={String(m.prospects_added)} onOpen={() => navigate("/marketing")} />
        <StatTile label="Waiting on sales" value={String(waiting)} tone={m.pickup.overdue ? "bad" : waiting ? "warn" : "default"}
                  detail={`${m.pickup.unassigned} unassigned · ${m.pickup.overdue} past ${m.pickup_window_hours}h`} onOpen={() => navigate("/marketing")} />
        <StatTile label="First touch" value={m.hours_to_first_touch === null || m.hours_to_first_touch === undefined ? "—" : `${Math.round(m.hours_to_first_touch)}h`}
                  hint="Median hours from a lead being added to the first call, email, LinkedIn touch or meeting." detail="median" />
        <StatTile label="Won from inbound" value={compactMoney(m.won_value)} detail={demos ? `${demos.count} ${demos.label.toLowerCase()}` : undefined} />
      </div>
      {channels.length ? (
        <ul className="flex flex-col gap-1 text-sm">
          {channels.map((channel) => (
            <li key={channel.value || "none"} className="flex items-baseline gap-2">
              <span className="min-w-0 flex-1 truncate text-fg">{channel.label}</span>
              <span className="text-xs text-fg-muted tabular-nums">{channel.added} added</span>
              <span className="w-28 text-right text-xs text-fg-muted tabular-nums">{channel.demo_done} demos done</span>
              <span className="w-16 text-right text-xs text-fg-muted tabular-nums">{channel.closed_won} won</span>
            </li>
          ))}
        </ul>
      ) : null}
    </PulseSection>
  );
}
