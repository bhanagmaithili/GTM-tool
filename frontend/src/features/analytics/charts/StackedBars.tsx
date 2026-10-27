import type { KeyboardEvent } from "react";

import { Tooltip } from "@/shared/ui";
import { Legend, type Series } from "./ColumnChart";

export interface Segment {
  key: string;
  value: number;
  /** Hover text, e.g. "ToFU · $420K · 6 deals". */
  hint: string;
  onOpen?: () => void;
}

export interface StackRow {
  key: string;
  label: string;
  total: number;
  totalDisplay: string;
  secondary?: string;
  /** In the legend's order. */
  segments: Segment[];
}

const GAP = 0.6;

function press(handler: (() => void) | undefined) {
  return (event: KeyboardEvent) => {
    if (handler && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      handler();
    }
  };
}

/** One bar per row, split into the legend's parts: who holds the pipeline, and how far along it is. */
export function StackedBars({ rows, series, emptyText = "Nothing to show" }: { rows: StackRow[]; series: Series[]; emptyText?: string }) {
  const max = Math.max(...rows.map((row) => row.total), 0);
  if (!rows.length || max === 0) return <p className="py-6 text-center text-sm text-fg-muted">{emptyText}</p>;
  const color = Object.fromEntries(series.map((item) => [item.key, item.color]));
  return (
    <div className="flex flex-col gap-2">
      <Legend series={series} />
      <ul className="flex flex-col">
        {rows.map((row) => {
          let x = 0;
          return (
            <li
              key={row.key}
              className="grid grid-cols-[minmax(0,1fr)_auto_4.5rem] items-center gap-x-3 gap-y-1 px-2 py-1.5 sm:grid-cols-[minmax(6rem,11rem)_minmax(0,1fr)_auto_4.5rem]"
            >
              <span className="truncate text-sm text-fg">{row.label}</span>
              <svg
                viewBox="0 0 100 8"
                preserveAspectRatio="none"
                className="order-last col-span-3 h-2.5 w-full overflow-visible sm:order-none sm:col-span-1"
                role="group"
                aria-label={row.label}
              >
                <rect width="100" height="8" rx="2" className="fill-surface-overlay" />
                {row.segments
                  .filter((segment) => segment.value > 0)
                  .map((segment) => {
                    const width = (segment.value / max) * 100;
                    const at = x;
                    x += width;
                    return (
                      <Tooltip key={segment.key} content={segment.hint}>
                        <rect
                          x={at}
                          width={Math.max(width - GAP, 0.8)}
                          height="8"
                          rx="2"
                          fill={color[segment.key]}
                          role={segment.onOpen ? "button" : undefined}
                          tabIndex={segment.onOpen ? 0 : undefined}
                          aria-label={segment.hint}
                          onClick={segment.onOpen}
                          onKeyDown={press(segment.onOpen)}
                          className={segment.onOpen ? "cursor-pointer hover:opacity-80 focus-visible:outline-none" : undefined}
                        />
                      </Tooltip>
                    );
                  })}
              </svg>
              <span className="text-right text-sm font-medium text-fg tabular-nums">{row.totalDisplay}</span>
              <span className="text-right text-xs text-fg-muted tabular-nums">{row.secondary ?? ""}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
