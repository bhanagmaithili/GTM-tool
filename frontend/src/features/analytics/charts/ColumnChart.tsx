import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis, type TooltipProps } from "recharts";

import { formatNumber } from "@/shared/lib/format";

export interface Series {
  key: string;
  label: string;
  /** A series token, e.g. "var(--color-series-1)"; slots go in fixed order, never cycled. */
  color: string;
}

interface Props<Row> {
  data: Row[];
  xKey: keyof Row & string;
  series: Series[];
  stacked?: boolean;
  /** A goal to beat, drawn as a hairline across the plot. */
  target?: { value: number; label: string };
  height?: number;
  format?: (value: number) => string;
}

function Readout({ active, payload, label, format }: TooltipProps<number, string> & { format: (value: number) => string }) {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((sum, item) => sum + (Number(item.value) || 0), 0);
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-pop">
      <p className="mb-1 font-medium text-fg">{label}</p>
      <ul className="flex flex-col gap-0.5">
        {[...payload].reverse().map((item) => (
          <li key={String(item.dataKey)} className="flex items-center gap-2">
            <svg aria-hidden viewBox="0 0 12 4" className="h-1 w-3">
              <rect width="12" height="4" rx="2" fill={item.color} />
            </svg>
            <span className="font-medium text-fg tabular-nums">{format(Number(item.value) || 0)}</span>
            <span className="text-fg-muted">{item.name}</span>
          </li>
        ))}
      </ul>
      {payload.length > 1 ? <p className="mt-1 border-t border-line-subtle pt-1 text-fg-muted">Total {format(total)}</p> : null}
    </div>
  );
}

export function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null;
  return (
    <ul className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
      {series.map((item) => (
        <li key={item.key} className="inline-flex items-center gap-1.5">
          <svg aria-hidden viewBox="0 0 10 10" className="size-2.5">
            <rect width="10" height="10" rx="2" fill={item.color} />
          </svg>
          {item.label}
        </li>
      ))}
    </ul>
  );
}

/** Columns over time: thin bars from one baseline, a hairline grid, one readout per column. */
export function ColumnChart<Row extends object>({ data, xKey, series, stacked, target, height = 220, format = formatNumber }: Props<Row>) {
  return (
    <div className="flex flex-col gap-2">
      <Legend series={series} />
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }} barGap={2} barCategoryGap="28%">
          <CartesianGrid vertical={false} stroke="var(--color-line-subtle)" />
          <XAxis
            dataKey={xKey}
            tickLine={false}
            axisLine={{ stroke: "var(--color-line)" }}
            tick={{ fill: "var(--color-fg-muted)", fontSize: 11 }}
            interval="preserveStartEnd"
            minTickGap={12}
          />
          <YAxis
            tickLine={false}
            axisLine={false}
            allowDecimals={false}
            tick={{ fill: "var(--color-fg-muted)", fontSize: 11 }}
            tickFormatter={(value: number) => format(value)}
            width={44}
          />
          <Tooltip cursor={{ fill: "var(--color-surface-overlay)" }} content={<Readout format={format} />} />
          {target ? (
            <ReferenceLine
              y={target.value}
              stroke="var(--color-fg-subtle)"
              label={{ value: target.label, position: "insideTopRight", fill: "var(--color-fg-muted)", fontSize: 11 }}
            />
          ) : null}
          {series.map((item, index) => (
            <Bar
              key={item.key}
              dataKey={item.key}
              name={item.label}
              stackId={stacked ? "stack" : undefined}
              fill={item.color}
              maxBarSize={24}
              stroke="var(--color-surface)"
              strokeWidth={stacked ? 1 : 0}
              radius={!stacked || index === series.length - 1 ? [4, 4, 0, 0] : 0}
              isAnimationActive={false}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
