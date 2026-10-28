import type { ReactNode } from "react";

import { formatNumber } from "@/shared/lib/format";
import { columnTotals, type ComparedRow, type Pair } from "./comparison";

function Value({ pair }: { pair: Pair }) {
  if (pair.classic === pair.rebuilt) return <td className="px-3 py-1.5 text-right">{formatNumber(pair.rebuilt)}</td>;
  return (
    <td className="px-3 py-1.5 text-right whitespace-nowrap">
      <span className="sr-only">{`Classic ${formatNumber(pair.classic)}, rebuilt ${formatNumber(pair.rebuilt)}`}</span>
      <span aria-hidden className="text-fg-muted">
        {formatNumber(pair.classic)}
        {" → "}
      </span>
      <span aria-hidden className="font-medium text-fg">
        {formatNumber(pair.rebuilt)}
      </span>
    </td>
  );
}

/** Rows of classic → rebuilt numbers; a number that didn't change shows once. */
export function CompareTable({ label, columns, rows, total = true }: { label: ReactNode; columns: string[]; rows: ComparedRow[]; total?: boolean }) {
  const totals = columnTotals(rows, columns.length);
  return (
    <div className="overflow-x-auto rounded-md border border-line">
      <table className="w-full text-sm tabular-nums">
        <thead className="bg-surface-raised text-left text-xs text-fg-muted">
          <tr>
            <th className="px-3 py-1.5 font-medium">{label}</th>
            {columns.map((column) => (
              <th key={column} className="px-3 py-1.5 text-right font-medium">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {rows.map((row) => (
            <tr key={row.name}>
              <td className="px-3 py-1.5 text-fg">{row.name}</td>
              {row.values.map((pair, index) => (
                <Value key={columns[index]} pair={pair} />
              ))}
            </tr>
          ))}
          {total && rows.length > 1 ? (
            <tr className="font-medium">
              <td className="px-3 py-1.5 text-fg">Team</td>
              {totals.map((pair, index) => (
                <Value key={columns[index]} pair={pair} />
              ))}
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
