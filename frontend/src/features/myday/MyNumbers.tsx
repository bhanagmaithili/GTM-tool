import { useQuery } from "@tanstack/react-query";
import { callsToday, scorecard, type ScorecardMetric } from "@/shared/api/legacyAnalytics";
import { useInTeam } from "@/shared/session/me";
import { cn } from "@/shared/lib/cn";
import { Skeleton, Tooltip } from "@/shared/ui";

// Always shown; the rest appear when the role has a target for them.
const ALWAYS = ["calls_made", "calls_connected", "emails_sent", "linkedin_whatsapp_touches"];
const BAR: Record<string, string> = { green: "bg-success", amber: "bg-warning", red: "bg-danger" };

function lastWeek(): string {
  const date = new Date();
  date.setDate(date.getDate() - 7);
  return date.toISOString().slice(0, 10);
}

// Last week as a plain reference: the week so far against a whole week would always look like a drop.
function Tile({ metric, previous }: { metric: ScorecardMetric; previous?: number }) {
  const share = metric.target ? Math.min(1, metric.value / metric.target) : null;
  return (
    <div className="min-w-0 rounded-lg border border-line px-3 py-2">
      <div className="truncate text-xs text-fg-muted" title={metric.label}>
        {metric.label}
      </div>
      <div className="flex items-baseline gap-1.5">
        <span className="text-lg font-semibold text-fg tabular-nums">{Math.round(metric.value)}</span>
        {metric.target ? <span className="text-xs text-fg-subtle tabular-nums">/ {Math.round(metric.target)}</span> : null}
        {previous !== undefined ? <span className="ml-auto truncate text-xs text-fg-subtle tabular-nums">last wk {Math.round(previous)}</span> : null}
      </div>
      {share !== null ? (
        <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-overlay" aria-hidden>
          <div className={cn("h-full rounded-full", BAR[metric.rag ?? ""] ?? "bg-accent", WIDTHS[Math.round(share * 10)])} />
        </div>
      ) : null}
    </div>
  );
}

// Progress widths as classes (no inline styles): 0%, 10% … 100%.
const WIDTHS = ["w-0", "w-[10%]", "w-[20%]", "w-[30%]", "w-[40%]", "w-1/2", "w-[60%]", "w-[70%]", "w-[80%]", "w-[90%]", "w-full"];

/** Your week against your role's targets, as the reports count it, and today's dials so far. */
export function MyNumbers({ personId, isMe }: { personId: string; isMe: boolean }) {
  // The scorecards are the team's: the agency has no role targets and isn't shown them.
  const inTeam = useInTeam();
  const week = useQuery({ queryKey: ["scorecard", personId, "week"], queryFn: () => scorecard(personId, "week"), staleTime: 60_000, enabled: inTeam });
  const before = useQuery({ queryKey: ["scorecard", personId, "last-week"], queryFn: () => scorecard(personId, "week", lastWeek()), staleTime: 10 * 60_000, enabled: inTeam });
  // The daily-report count is your own; it's left out when an admin opens someone else's day.
  const today = useQuery({ queryKey: ["calls-today"], queryFn: callsToday, staleTime: 60_000, enabled: isMe });

  if (week.isLoading) return <Skeleton className="h-16" />;
  if (!week.data) return null;
  const all = [...week.data.activity.metrics, ...week.data.outcomes.metrics];
  const shown = all.filter((metric) => ALWAYS.includes(metric.key) || metric.target);
  const previous = new Map([...(before.data?.activity.metrics ?? []), ...(before.data?.outcomes.metrics ?? [])].map((m) => [m.key, m.value]));
  return (
    <section aria-label="My numbers" className="flex flex-col gap-2">
      <h2 className="flex items-baseline gap-2 text-sm font-semibold text-fg">
        This week <span className="text-xs font-normal text-fg-muted">{week.data.header.period_label} · same counts as the reports</span>
      </h2>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {isMe && today.data ? (
          <Tooltip content={`Since ${today.data.cutoff} ${today.data.timezone}, the daily report's day`}>
            <div className="rounded-lg border border-accent/40 bg-accent-soft px-3 py-2">
              <div className="text-xs text-fg-muted">Calls today</div>
              <div className="text-lg font-semibold text-fg tabular-nums">{today.data.total}</div>
            </div>
          </Tooltip>
        ) : null}
        {shown.map((metric) => (
          <Tile key={metric.key} metric={metric} previous={previous.get(metric.key)} />
        ))}
      </div>
    </section>
  );
}
