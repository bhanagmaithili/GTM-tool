import { Compass } from "lucide-react";
import type { ReactNode } from "react";

import type { OutcomeRow } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, EmptyState, Skeleton, Tooltip } from "@/shared/ui";
import { compactMoney, SMALL_BASE } from "./charts/delta";

interface Props {
  title: string;
  /** What a row is, e.g. "Source" or "AE". */
  column: string;
  hint: string;
  rows: OutcomeRow[] | undefined;
  icon?: ReactNode;
}

const days = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${Math.round(value)}d`);

/** New pipeline, wins and win rate per group, with the counts beside every rate so small samples are obvious. */
export function SourceTable({ title, column, hint, rows, icon }: Props) {
  const sorted = [...(rows ?? [])].filter((row) => row.created || row.won || row.lost).sort((a, b) => b.won_value - a.won_value || b.created_value - a.created_value);
  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <Tooltip content={hint}>
            <span className="inline-flex items-center gap-2">
              {icon ?? <Compass aria-hidden className="size-4 text-fg-muted" />} {title}
            </span>
          </Tooltip>
        }
      />
      {!rows ? (
        <Skeleton className="m-4 h-40" />
      ) : !sorted.length ? (
        <EmptyState title="Nothing in the period" description="No deals were created, won or lost." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-xs text-fg-muted">
                <th className="px-4 py-1.5 text-left font-medium">{column}</th>
                <th className="px-2 py-1.5 text-right font-medium">New pipeline</th>
                <th className="px-2 py-1.5 text-right font-medium">Won</th>
                <th className="px-2 py-1.5 text-right font-medium">Win rate</th>
                <th className="px-2 py-1.5 text-right font-medium">Avg won</th>
                <th className="px-4 py-1.5 text-right font-medium">Cycle</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {sorted.map((row) => {
                const small = row.win_rate.of < SMALL_BASE;
                return (
                  <tr key={row.key}>
                    <td className="px-4 py-2 text-fg">{row.label}</td>
                    <td className="px-2 py-2 text-right tabular-nums">
                      <span className="text-fg">{compactMoney(row.created_value)}</span> <span className="text-xs text-fg-muted">{formatNumber(row.created)}</span>
                    </td>
                    <td className="px-2 py-2 text-right tabular-nums">
                      <span className="text-fg">{compactMoney(row.won_value)}</span> <span className="text-xs text-fg-muted">{formatNumber(row.won)}</span>
                    </td>
                    <td className={cn("px-2 py-2 text-right tabular-nums", small ? "text-fg-muted" : "text-fg")}>
                      <Tooltip content={`${row.win_rate.hits} won of ${row.win_rate.of} that ended (won or lost)${small ? " · too few to lean on" : ""}`}>
                        <span>{row.win_rate.pct === null ? "—" : `${Math.round(row.win_rate.pct)}%`}</span>
                      </Tooltip>
                      <span className="ml-1 text-xs text-fg-muted">{row.win_rate.of ? `${row.win_rate.hits}/${row.win_rate.of}` : ""}</span>
                    </td>
                    <td className="px-2 py-2 text-right text-fg tabular-nums">{row.average_won_value ? compactMoney(row.average_won_value) : "—"}</td>
                    <td className="px-4 py-2 text-right text-fg tabular-nums">{days(row.cycle_median_days)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
