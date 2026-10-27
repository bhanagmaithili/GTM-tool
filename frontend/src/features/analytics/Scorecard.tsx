import { ArrowDown, Download } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { RepActivity } from "@/shared/api/legacyDashboard";
import { cn } from "@/shared/lib/cn";
import { datedFilename, downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, EmptyState, Tooltip } from "@/shared/ui";
import { delta } from "./charts/delta";
import { DeltaBadge } from "./charts/StatTile";
import type { ScoreColumn } from "./teamColumns";

interface Props {
  title: string;
  icon: ReactNode;
  hint: string;
  rows: RepActivity[];
  columns: ScoreColumn[];
  /** The comparison period's name, e.g. "the 30 days before"; empty when there is none. */
  previousName: string;
  onMetric: (row: RepActivity, column: ScoreColumn) => void;
}

function Cell({ row, column, previousName, onOpen }: { row: RepActivity; column: ScoreColumn; previousName: string; onOpen?: () => void }) {
  const value = column.value(row);
  const text = value === null ? "—" : (column.format ?? formatNumber)(value);
  const prev = column.prev && previousName ? column.prev(row) : undefined;
  const sub = column.sub?.(row);
  return (
    <td className="px-2 py-2 text-right align-top">
      <span className="inline-flex items-center justify-end gap-1.5 whitespace-nowrap">
        {prev !== undefined ? <DeltaBadge delta={delta(value ?? 0, prev)} previous={`${formatNumber(prev)} in ${previousName}`} /> : null}
        {onOpen && value ? (
          <button type="button" onClick={onOpen} className="font-medium text-fg tabular-nums hover:underline">
            {text}
          </button>
        ) : (
          <span className={cn("font-medium tabular-nums", column.muted?.(row) ? "text-fg-muted" : "text-fg")}>{text}</span>
        )}
      </span>
      {sub ? <span className="block text-xs whitespace-nowrap text-fg-muted">{sub}</span> : null}
    </td>
  );
}

/** One row per rep, one column per number that matters; sort by any of them, open any number's records. */
export function Scorecard({ title, icon, hint, rows, columns, previousName, onMetric }: Props) {
  const [sort, setSort] = useState(columns[0].key);
  const by = columns.find((column) => column.key === sort) ?? columns[0];
  const sorted = [...rows].sort((a, b) => (by.value(b) ?? -1) - (by.value(a) ?? -1) || a.rep_name.localeCompare(b.rep_name));
  const opener = (row: RepActivity, column: ScoreColumn) => (column.open ? () => column.open?.(row) : column.metric ? () => onMetric(row, column) : undefined);
  const total = (column: ScoreColumn) => rows.reduce((sum, row) => sum + (column.value(row) ?? 0), 0);
  const exportCsv = () =>
    downloadCsv(
      datedFilename(`${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-scorecard`),
      toCsv([["Rep", ...columns.map((column) => column.label)], ...sorted.map((row) => [row.rep_name, ...columns.map((column) => column.value(row))])]),
    );

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <Tooltip content={hint}>
            <span className="inline-flex items-center gap-2">
              {icon} {title}
            </span>
          </Tooltip>
        }
        actions={
          rows.length ? (
            <Button size="sm" variant="ghost" onClick={exportCsv}>
              <Download /> CSV
            </Button>
          ) : undefined
        }
      />
      {!rows.length ? (
        <EmptyState title="Nobody here" description="No rep in this role has numbers for these filters." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[52rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-xs text-fg-muted">
                <th className="sticky left-0 z-10 bg-surface px-4 py-1.5 text-left font-medium">Rep</th>
                {columns.map((column) => (
                  <th key={column.key} className="px-2 py-1.5 text-right font-medium" aria-sort={column.key === sort ? "descending" : undefined}>
                    <Tooltip content={column.hint}>
                      <button type="button" onClick={() => setSort(column.key)} className={cn("inline-flex items-center gap-0.5 hover:text-fg", column.key === sort && "text-fg")}>
                        {column.label}
                        {column.key === sort ? <ArrowDown aria-hidden className="size-3" /> : null}
                      </button>
                    </Tooltip>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {sorted.map((row) => (
                <tr key={row.key}>
                  <th scope="row" className="sticky left-0 z-10 bg-surface px-4 py-2 text-left font-normal whitespace-nowrap text-fg">
                    {row.rep_name}
                  </th>
                  {columns.map((column) => (
                    <Cell key={column.key} row={row} column={column} previousName={previousName} onOpen={opener(row, column)} />
                  ))}
                </tr>
              ))}
            </tbody>
            {rows.length > 1 ? (
              <tfoot>
                <tr className="border-t border-line text-fg-muted">
                  <th scope="row" className="sticky left-0 z-10 bg-surface px-4 py-2 text-left font-medium">
                    Team
                  </th>
                  {columns.map((column) => (
                    <td key={column.key} className="px-2 py-2 text-right font-medium tabular-nums">
                      {column.noTotal ? "" : (column.format ?? formatNumber)(total(column))}
                    </td>
                  ))}
                </tr>
              </tfoot>
            ) : null}
          </table>
        </div>
      )}
    </Card>
  );
}
