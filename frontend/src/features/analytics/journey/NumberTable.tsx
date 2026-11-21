import { Fragment, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";

export interface Column<Row> {
  key: string;
  label: string;
  /** What the column counts, shown on hover. */
  hint?: string;
  value: (row: Row) => number | string | null;
  /** A second line under the number, e.g. "5% connected". */
  sub?: (row: Row) => string;
  /** Marks a cell that needs someone. */
  alert?: (row: Row) => boolean;
  /** Rates don't add up across rows. */
  noTotal?: boolean;
  /** The records behind the number. */
  open?: (row: Row) => void;
  /** A colour for the cell's number (never the only signal: the number is still text). */
  tone?: (row: Row) => "danger" | "warning" | "success" | undefined;
  /** Opens the list behind the second line (e.g. "3 accepted"); without it the second line is plain text. */
  subOpen?: (row: Row) => void;
  /** The total row's cell when adding the rows up would count a person or account twice: the team's own figure, with the list it counts. */
  total?: { value: number; open?: () => void };
  /** The channel the column belongs to: its cells carry that channel's tint, in light and dark mode. */
  channel?: Channel;
}

export type Channel = "call" | "email" | "linkedin";
const TINT: Record<Channel, string> = { call: "bg-amber-500/10", email: "bg-sky-500/10", linkedin: "bg-violet-500/10" };
const tint = (column: { channel?: Channel }) => (column.channel ? TINT[column.channel] : "");

interface Props<Row> {
  rows: Row[];
  columns: Column<Row>[];
  first: { label: string; value: (row: Row) => ReactNode };
  rowKey: (row: Row) => string;
  /** A last row adding every column up. */
  total?: boolean;
  emptyText?: string;
  /** Something before the name inside the pinned cell, e.g. a chevron that opens the row. */
  lead?: (row: Row) => ReactNode;
  /** More rows right under a row, e.g. the row opened into its parts. */
  after?: (row: Row) => ReactNode;
}

const shown = (value: number | string | null) => (value === null ? "—" : typeof value === "number" ? formatNumber(value) : value);

/** One row's numbers, a cell per column. */
export function NumberCells<Row>({ row, columns }: { row: Row; columns: Column<Row>[] }) {
  return columns.map((column) => {
    const value = column.value(row);
    const sub = column.sub?.(row);
    const tone = column.tone?.(row);
    const number = cn("font-medium tabular-nums", column.alert?.(row) ? "text-danger" : tone === "danger" ? "text-danger" : tone === "warning" ? "text-warning" : tone === "success" ? "text-success" : "text-fg");
    return (
      <td key={column.key} className={cn("px-2 py-2 text-right align-top whitespace-nowrap last:pr-4", tint(column))}>
        {column.open && value ? (
          <button type="button" onClick={() => column.open?.(row)} className={cn(number, "hover:underline")}>
            {shown(value)}
          </button>
        ) : (
          <span className={number}>{shown(value)}</span>
        )}
        {sub ? (
          column.subOpen ? (
            <button type="button" onClick={() => column.subOpen?.(row)} className="block text-xs text-fg-muted tabular-nums hover:underline">
              {sub}
            </button>
          ) : (
            <span className="block text-xs text-fg-muted tabular-nums">{sub}</span>
          )
        ) : null}
      </td>
    );
  });
}

/** Rows by columns of numbers, one hover definition per column. Scrolls sideways inside itself on a phone, with the name pinned. */
export function NumberTable<Row>({ rows, columns, first, rowKey, total, emptyText = "Nothing to show", lead, after }: Props<Row>) {
  if (!rows.length) return <p className="px-4 py-6 text-center text-sm text-fg-muted">{emptyText}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line-subtle text-xs text-fg-muted">
            <th className="sticky left-0 z-[1] bg-surface px-4 py-2 text-left font-medium">{first.label}</th>
            {columns.map((column) => (
              <th key={column.key} className={cn("px-2 py-2 text-right font-medium whitespace-nowrap last:pr-4", tint(column))}>
                {column.hint ? (
                  <Tooltip content={column.hint}>
                    <span className="cursor-help border-b border-dotted border-line">{column.label}</span>
                  </Tooltip>
                ) : (
                  column.label
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {rows.map((row) => (
            <Fragment key={rowKey(row)}>
              <tr>
                <th scope="row" className="sticky left-0 z-[1] max-w-44 truncate bg-surface px-4 py-2 text-left font-normal text-fg">
                  {lead ? (
                    <span className="flex items-center gap-1">
                      {lead(row)}
                      <span className="truncate">{first.value(row)}</span>
                    </span>
                  ) : (
                    first.value(row)
                  )}
                </th>
                <NumberCells row={row} columns={columns} />
              </tr>
              {after?.(row)}
            </Fragment>
          ))}
          {total ? (
            <tr className="border-t-2 border-line font-medium">
              <th scope="row" className="sticky left-0 z-[1] bg-surface px-4 py-2 text-left font-medium text-fg">
                Total
              </th>
              {columns.map((column) => (
                <td key={column.key} className="px-2 py-2 text-right tabular-nums last:pr-4">
                  {column.total ? (
                    column.total.open && column.total.value ? (
                      <button type="button" onClick={column.total.open} className="hover:underline">
                        {formatNumber(column.total.value)}
                      </button>
                    ) : (
                      formatNumber(column.total.value)
                    )
                  ) : column.noTotal ? (
                    ""
                  ) : (
                    formatNumber(rows.reduce((sum, row) => sum + (Number(column.value(row)) || 0), 0))
                  )}
                </td>
              ))}
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
