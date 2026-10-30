import { Link, useNavigate } from "react-router-dom";

import { compactMoney } from "@/features/analytics/charts/delta";
import { StatTile } from "@/features/analytics/charts/StatTile";
import { useGetAnalyticsMovement, useGetAnalyticsRisks } from "@/shared/api/generated/analytics/analytics";
import { useGetAttainment } from "@/shared/api/generated/plan/plan";
import { Skeleton } from "@/shared/ui";
import { pct } from "./format";
import { PulseSection } from "./pulse";

const MOVES = ["created", "advanced", "won", "lost", "slipped"];

/** The Head of Sales' week at a glance: the quarter against quota, whether pipeline covers it, what moved and what's at risk. */
export function SalesPulse({ compact = false }: { compact?: boolean }) {
  const navigate = useNavigate();
  const attainment = useGetAttainment({ offset: 0 }, { query: { staleTime: 5 * 60_000 } });
  const movement = useGetAnalyticsMovement({ window_days: 7 }, { query: { staleTime: 5 * 60_000 } });
  const risks = useGetAnalyticsRisks({}, { query: { staleTime: 5 * 60_000 } });
  const a = attainment.data;
  if (attainment.isLoading) return <Skeleton className="h-32" />;
  const atRisk = [...(risks.data?.deals ?? [])].sort((x, y) => (y.value ?? 0) - (x.value ?? 0)).slice(0, compact ? 3 : 5);
  const moved = (movement.data?.buckets ?? []).filter((bucket) => MOVES.includes(bucket.key));

  return (
    <PulseSection title="The team" meta={a ? `${a.quarter_label} · same numbers as Sales analytics → Attainment` : undefined} to="/sales-analytics/attainment" more="Attainment">
      {a ? (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <StatTile label="Quota attainment" value={pct(a.attainment)} tone={(a.attainment ?? 0) >= 100 ? "good" : "default"} detail={`${compactMoney(a.closed)} of ${compactMoney(a.quota)}`}
                    onOpen={() => navigate("/sales-analytics/attainment")} />
          <StatTile label="Pipeline coverage" value={pct(a.coverage)} tone={(a.coverage ?? 0) >= 100 ? "good" : (a.coverage ?? 0) < 66 ? "bad" : "warn"}
                    detail={`${compactMoney(a.pipeline ?? 0)} of ${compactMoney(a.pipeline_goal)} (${a.coverage_multiple}× quota)`} onOpen={() => navigate("/sales-analytics/attainment")} />
          <StatTile label="Deals at risk" value={String(risks.data?.deals.length ?? "—")} tone={(risks.data?.deals.length ?? 0) ? "warn" : "default"}
                    detail={risks.data ? `of ${risks.data.open_deals} open` : undefined} onOpen={() => navigate("/sales-analytics/pipeline")} />
          <StatTile label="Won this week" value={String(moved.find((b) => b.key === "won")?.deals ?? 0)} detail={compactMoney(moved.find((b) => b.key === "won")?.value ?? 0)}
                    onOpen={() => navigate("/sales-analytics")} />
        </div>
      ) : null}
      {!compact && a?.rows.length ? (
        <ul className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
          {a.rows.map((row) => (
            <li key={row.person.id} className="flex items-baseline gap-2">
              <span className="min-w-0 flex-1 truncate text-fg">{row.person.name}</span>
              <span className="text-xs text-fg-muted tabular-nums">{pct(row.attainment)} of quota</span>
              <span className="w-24 text-right text-xs text-fg-muted tabular-nums">{pct(row.coverage)} covered</span>
            </li>
          ))}
        </ul>
      ) : null}
      {moved.some((bucket) => bucket.deals) ? (
        <p className="text-xs text-fg-muted">
          This week: {moved.filter((b) => b.deals).map((b) => `${b.deals} ${b.label.toLowerCase()} (${compactMoney(b.value)})`).join(" · ")}
        </p>
      ) : null}
      {atRisk.length ? (
        <ul className="flex flex-col gap-1 text-sm">
          {atRisk.map((deal) => (
            <li key={deal.id} className="flex items-baseline gap-2">
              <Link to={`/deals/${deal.id}`} className="min-w-0 truncate text-fg hover:underline">
                {deal.name}
              </Link>
              <span className="min-w-0 truncate text-xs text-fg-muted">
                {[deal.owner?.name, deal.stage_label, deal.reasons.map((r) => r.label).join(", ")].filter(Boolean).join(" · ")}
              </span>
              <span className="ml-auto text-fg tabular-nums">{compactMoney(deal.value ?? 0)}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </PulseSection>
  );
}
