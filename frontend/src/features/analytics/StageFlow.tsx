import { ArrowRightLeft, LogOut } from "lucide-react";

import type { ConversionRow, Funnel } from "@/shared/api/legacyPerformance";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, Skeleton, Tooltip } from "@/shared/ui";
import { BarList } from "./charts/BarList";
import { compactMoney } from "./charts/delta";

interface Props {
  funnel: Funnel | undefined;
  /** Stage id → its name. */
  label: (stage: string) => string;
  note: string;
  onStep: (row: ConversionRow) => void;
  onExit: (stage: string) => void;
}

const days = (value: number | null) => (value === null ? "—" : `${value.toFixed(1)}d`);

/** The stage-to-stage moves made in the period, and the deals that left the pipeline. */
export function StageFlow({ funnel, label, note, onStep, onExit }: Props) {
  const exits = (funnel?.spilled_pipeline ?? []).filter((row) => row.deals);
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Card className="min-w-0">
        <CardHeader
          className="h-auto min-h-10 flex-wrap gap-y-1 py-1.5"
          title={
            <Tooltip content="Each step's moves in the period, against the deals that sat in its first stage when the period began. A rate above 100% means deals entered and left that stage within the period. For true conversion, follow the months above.">
              <span className="inline-flex items-center gap-2">
                <ArrowRightLeft aria-hidden className="size-4 text-fg-muted" /> Stage moves in the period
              </span>
            </Tooltip>
          }
          actions={<span className="text-xs text-fg-muted">{note}</span>}
        />
        {!funnel ? (
          <Skeleton className="m-4 h-56" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[30rem] text-sm">
              <thead>
                <tr className="border-b border-line-subtle text-xs text-fg-muted">
                  <th className="px-4 py-1.5 text-left font-medium">Step</th>
                  <th className="px-2 py-1.5 text-right font-medium">Moves</th>
                  <th className="px-2 py-1.5 text-right font-medium">
                    <Tooltip content="Moves ÷ deals in the first stage when the period began">
                      <span>Flow rate</span>
                    </Tooltip>
                  </th>
                  <th className="px-4 py-1.5 text-right font-medium">
                    <Tooltip content="Median days a deal spent in the first stage before making the move">
                      <span>Median wait</span>
                    </Tooltip>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {funnel.conversion.map((row) => {
                  const step = row.is_overall ? "All steps" : `${label(row.from_stage)} → ${label(row.to_stage)}`;
                  return (
                    <tr key={`${row.from_stage}-${row.to_stage}-${row.is_overall}`} className={cn(row.is_overall && "font-medium")}>
                      <td className="px-4 py-2 text-fg">
                        {row.deals ? (
                          <button type="button" className="text-left hover:underline" onClick={() => onStep(row)}>
                            {step}
                          </button>
                        ) : (
                          step
                        )}
                      </td>
                      <td className="px-2 py-2 text-right text-fg tabular-nums">{formatNumber(row.deals)}</td>
                      <td className="px-2 py-2 text-right text-fg-muted tabular-nums">{row.conv_rate ? `${Math.round(row.conv_rate * 100)}%` : "—"}</td>
                      <td className="px-4 py-2 text-right text-fg-muted tabular-nums">{days(row.median_days)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card className="min-w-0">
        <CardHeader
          title={
            <Tooltip content="Deals that moved from a pipeline stage into an exit stage in the period (the classic Spilled pipeline). Click a stage for its deals.">
              <span className="inline-flex items-center gap-2">
                <LogOut aria-hidden className="size-4 text-fg-muted" /> Left the pipeline
              </span>
            </Tooltip>
          }
        />
        <div className="px-2 py-2">
          {!funnel ? (
            <Skeleton className="h-40" />
          ) : (
            <BarList
              tone="danger"
              emptyText="No deal left the pipeline"
              rows={exits.map((row) => ({
                key: row.stage,
                label: label(row.stage),
                value: row.deals,
                display: formatNumber(row.deals),
                secondary: compactMoney(row.total_value),
                hint: `${formatNumber(row.deals)} moves into ${label(row.stage)} · ${compactMoney(row.total_value)} at today's amounts`,
                onOpen: () => onExit(row.stage),
              }))}
            />
          )}
        </div>
      </Card>
    </div>
  );
}
