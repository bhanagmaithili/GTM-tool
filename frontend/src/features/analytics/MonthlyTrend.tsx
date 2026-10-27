import { CalendarClock } from "lucide-react";
import { useState } from "react";

import type { MonthlyFunnel } from "@/shared/api/legacyDashboard";
import { Select } from "@/shared/ui";
import { ChartCard } from "./charts/ChartCard";
import { ColumnChart } from "./charts/ColumnChart";
import { SERIES_COLORS } from "./charts/series";
import { MONTHLY_SERIES } from "./labels";

type Key = (typeof MONTHLY_SERIES)[number]["key"];

/** Twelve months of one milestone, so a good or bad month reads against the run rate, not in isolation. */
export function MonthlyTrend({ months }: { months: MonthlyFunnel[] }) {
  const [metric, setMetric] = useState<Key>("demo_done");
  const series = MONTHLY_SERIES.find((s) => s.key === metric) ?? MONTHLY_SERIES[0];
  const average = months.length ? months.reduce((sum, month) => sum + month[metric], 0) / months.length : 0;
  return (
    <ChartCard
      title="Last 12 months"
      icon={<CalendarClock aria-hidden className="size-4 text-fg-muted" />}
      hint="Unique companies reaching the milestone each calendar month, for the whole team; the period and people filters don't apply here."
      actions={
        <Select aria-label="Milestone" value={metric} onChange={(event) => setMetric(event.target.value as Key)} className="h-7 w-40">
          {MONTHLY_SERIES.map((s) => (
            <option key={s.key} value={s.key}>
              {s.label}
            </option>
          ))}
        </Select>
      }
      table={{ columns: ["Month", ...MONTHLY_SERIES.map((s) => s.label)], rows: months.map((m) => [m.label, ...MONTHLY_SERIES.map((s) => m[s.key])]) }}
    >
      <ColumnChart
        data={months}
        xKey="label"
        series={[{ key: series.key, label: series.label, color: SERIES_COLORS[0] }]}
        target={average ? { value: Math.round(average * 10) / 10, label: `Average ${Math.round(average * 10) / 10}` } : undefined}
      />
    </ChartCard>
  );
}
