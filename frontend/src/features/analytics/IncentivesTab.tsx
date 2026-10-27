import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trophy } from "lucide-react";
import { useState } from "react";

import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { incentiveDeals, incentives, setIncentiveTarget, type IncentiveRow, type Period } from "@/shared/api/legacyPerformance";
import { cn } from "@/shared/lib/cn";
import { formatNumber, humanize } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Card, CardHeader, EmptyState, ErrorState, InlineEdit, Segmented, Skeleton, Tag, toast, Tooltip, type TagColor } from "@/shared/ui";
import { fromIncentive } from "./dealRows";
import { DrillSheet, type Drill } from "./DrillSheet";
import { stageNames } from "./stagePhases";
import type { TabProps } from "./tabProps";
import { isCustom } from "./useAnalyticsScope";

const PERIODS: { value: Period; label: string }[] = [
  { value: "week", label: "Week" },
  { value: "month", label: "Month" },
  { value: "quarter", label: "Quarter" },
];

// Green at target, amber from 70% of it, red below: the board's long-standing bands.
function standing(row: IncentiveRow): { label: string; color: TagColor; bar: string } {
  const pct = (row.attainment ?? 0) * 100;
  if (row.sql_total >= row.target) return { label: "Target hit", color: "green", bar: "fill-success" };
  return { label: `${row.target - row.sql_total} to go`, color: pct >= 70 ? "amber" : "red", bar: pct >= 70 ? "fill-warning" : "fill-danger" };
}

/** The SDR incentive: SQLs against target for the calendar week, month or quarter. */
export function IncentivesTab({ scope }: TabProps) {
  const { data: me } = useMe();
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const admin = me?.role === "admin" || me?.role === "superadmin";
  const queryClient = useQueryClient();
  const [period, setPeriod] = useState<Period>("month");
  const [drill, setDrill] = useState<Drill | null>(null);
  // A custom range picks the period it ends in; otherwise it's the current one.
  const anchor = isCustom(scope) ? scope.to : undefined;
  const query = useQuery({
    queryKey: ["analytics-incentives", period, scope.reps, anchor],
    queryFn: () => incentives(period, scope.reps, anchor),
    placeholderData: keepPreviousData,
  });

  if (query.isLoading) return <Skeleton className="h-72" />;
  if (query.error || !query.data) return <ErrorState title="Couldn't load the incentive board" />;
  const data = query.data;
  const total = data.rows.reduce((sum, row) => sum + row.sql_total, 0);
  const goal = data.rows.reduce((sum, row) => sum + row.target, 0);
  const open = (row: IncentiveRow, bucket: "direct_sql" | "converted") =>
    setDrill({
      key: ["incentive", row.sdr_id, bucket, period, anchor],
      title: bucket === "direct_sql" ? "Direct SQLs" : "Qualified SQLs",
      subtitle: `${row.sdr_name} · ${data.period_label}`,
      columns: bucket === "direct_sql" ? ["meetingDate", "meetingWith", "source", "stage"] : ["reachedOn", "meetingWith", "source", "stage"],
      load: async () => {
        const names = stageNames(options);
        const sources = new Map((options?.sources ?? []).map((source) => [source.value, source.label]));
        const rows = (await incentiveDeals(row.sdr_id, period, bucket, anchor)).rows.map(fromIncentive((stage) => (stage ? (names[stage] ?? humanize(stage)) : "—")));
        return rows.map((deal) => ({ ...deal, source: deal.source ? (sources.get(deal.source) ?? humanize(deal.source)) : null }));
      },
    });
  const save = async (row: IncentiveRow, value: string | null) => {
    const target = value === null || value.trim() === "" ? null : Math.max(0, Math.round(Number(value)));
    try {
      await setIncentiveTarget(row.sdr_id, period, target);
      await queryClient.invalidateQueries({ queryKey: ["analytics-incentives"] });
      toast.success(target === null ? `${row.sdr_name} is back on the base target` : `${row.sdr_name}'s target is ${target}`);
    } catch {
      toast.error("Couldn't save the target");
    }
  };

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", query.isPlaceholderData && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Segmented label="Incentive period" options={PERIODS} value={period} onChange={setPeriod} />
        <span className="text-sm font-medium text-fg">{data.period_label}</span>
        <span className="text-xs text-fg-muted">{`Base target ${data.target} SQLs per ${period}${anchor ? " · the period your custom range ends in" : ""} · the rep filter applies`}</span>
        <span className="ml-auto text-sm text-fg-muted">
          Team <span className="font-semibold text-fg tabular-nums">{formatNumber(total)}</span> of {formatNumber(goal)}
        </span>
      </div>
      <Card className="min-w-0">
        <CardHeader
          title={
            <Tooltip content="An SQL is a Direct SQL (a demo done with a VP, SVP or Head/Chief) or a Qualified SQL (a deal qualified with a Director, Senior Director or AVP), each deal once. Credited to the deal's SDR.">
              <span className="inline-flex items-center gap-2">
                <Trophy aria-hidden className="size-4 text-fg-muted" /> SQLs against target
              </span>
            </Tooltip>
          }
        />
        {!data.rows.length ? (
          <EmptyState title="No SDRs here" description="Nobody on the pod rosters matches the rep filter." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-sm">
              <thead>
                <tr className="border-b border-line-subtle text-xs text-fg-muted">
                  <th className="px-4 py-1.5 text-left font-medium">SDR</th>
                  <th className="px-2 py-1.5 text-right font-medium">Direct SQL</th>
                  <th className="px-2 py-1.5 text-right font-medium">Qualified SQL</th>
                  <th className="px-2 py-1.5 text-right font-medium">SQLs</th>
                  <th className="px-2 py-1.5 text-right font-medium">Target</th>
                  <th className="w-56 px-4 py-1.5 text-left font-medium">Progress</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {data.rows.map((row) => {
                  const status = standing(row);
                  const pct = Math.min((row.sql_total / Math.max(row.target, 1)) * 100, 100);
                  return (
                    <tr key={row.sdr_id}>
                      <td className="px-4 py-2 text-fg">{row.sdr_name}</td>
                      {(["direct_sql", "converted"] as const).map((bucket) => (
                        <td key={bucket} className="px-2 py-2 text-right tabular-nums">
                          {row[bucket] ? (
                            <button type="button" className="font-medium text-fg hover:underline" onClick={() => open(row, bucket)}>
                              {row[bucket]}
                            </button>
                          ) : (
                            <span className="text-fg-muted">0</span>
                          )}
                        </td>
                      ))}
                      <td className="px-2 py-2 text-right font-semibold text-fg tabular-nums">{row.sql_total}</td>
                      <td className="px-2 py-2 text-right tabular-nums">
                        {admin ? (
                          <InlineEdit
                            label={`${row.sdr_name}'s ${period} target`}
                            kind="number"
                            value={row.target}
                            display={<span className={cn(row.target !== data.target && "font-medium text-fg")}>{row.target}</span>}
                            onSave={(value) => save(row, value)}
                          />
                        ) : (
                          row.target
                        )}
                        {row.target !== data.target ? <span className="block text-xs text-fg-muted">own target</span> : null}
                      </td>
                      <td className="px-4 py-2">
                        <div className="flex items-center gap-2">
                          <svg aria-hidden viewBox="0 0 100 6" preserveAspectRatio="none" className="h-1.5 flex-1">
                            <rect width="100" height="6" rx="3" className="fill-surface-overlay" />
                            <rect width={Math.max(pct, row.sql_total ? 2 : 0)} height="6" rx="3" className={status.bar} />
                          </svg>
                          <Tag color={status.color}>{status.label}</Tag>
                        </div>
                        {row.attainment !== null ? <span className="text-xs text-fg-muted tabular-nums">{Math.round(row.attainment * 100)}% of target</span> : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {admin ? <p className="text-xs text-fg-muted">Click a target to give one SDR their own; clear it to put them back on the base target.</p> : null}
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
