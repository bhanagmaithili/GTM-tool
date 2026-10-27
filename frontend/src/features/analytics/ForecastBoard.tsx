import { Target } from "lucide-react";
import { useState } from "react";

import type { Forecast, ForecastRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Segmented } from "@/shared/ui";
import { ChartCard } from "./charts/ChartCard";
import { compactMoney } from "./charts/delta";
import { StackedBars } from "./charts/StackedBars";
import { stageLabel } from "./labels";

export type ForecastPart = "won" | "commit" | "best_case" | "pipeline";

// Won is settled, the rest by how sure the deal's MEDDPICC says it is; pipeline is the least sure, so it stays grey.
const SERIES: { key: ForecastPart; label: string; color: string }[] = [
  { key: "won", label: "Won", color: "var(--color-series-3)" },
  { key: "commit", label: "Commit", color: "var(--color-series-1)" },
  { key: "best_case", label: "Best case", color: "var(--color-series-4)" },
  { key: "pipeline", label: "Pipeline", color: "var(--color-fg-subtle)" },
];

interface Props {
  forecast: Forecast;
  onOpen: (view: "owner" | "stage", row: ForecastRow, part: ForecastPart) => void;
}

/** The forecast board: each AE's (or stage's) won so far and open amount closing in the period, by how sure it is. */
export function ForecastBoard({ forecast, onOpen }: Props) {
  const [view, setView] = useState<"owner" | "stage">("owner");
  const rows = view === "owner" ? forecast.by_owner : forecast.by_stage;
  // Wins have no stage left to sit in, and "every date" has no period to win in.
  const series = SERIES.filter((item) => item.key !== "won" || (view === "owner" && forecast.won));
  const name = (row: ForecastRow) => (view === "stage" ? stageLabel(row.label) : row.label);
  const total = (row: ForecastRow) => series.reduce((sum, item) => sum + row[item.key], 0);

  return (
    <ChartCard
      title={view === "owner" ? "Forecast by AE" : "Forecast by stage"}
      icon={<Target aria-hidden className="size-4 text-fg-muted" />}
      hint="Won so far in the period, then the open deals whose close date falls in it, split by forecast category. Click a segment for its deals."
      actions={
        <Segmented
          label="Break down by"
          options={[
            { value: "owner", label: "By AE" },
            { value: "stage", label: "By stage" },
          ]}
          value={view}
          onChange={setView}
        />
      }
      table={{
        columns: [view === "owner" ? "AE" : "Stage", ...series.map((item) => item.label), "Total", "Open deals"],
        rows: rows.map((row) => [name(row), ...series.map((item) => money(row[item.key])), money(total(row)), row.deals]),
      }}
    >
      <StackedBars
        series={series}
        emptyText={`Nothing closing in ${forecast.label}`}
        rows={rows.map((row) => ({
          key: row.key || "none",
          label: name(row),
          total: total(row),
          totalDisplay: compactMoney(total(row)),
          secondary: row.deals ? `${formatNumber(row.deals)} open` : "",
          segments: series.map((item) => ({
            key: item.key,
            value: row[item.key],
            hint: `${name(row)} · ${item.label}: ${compactMoney(row[item.key])}`,
            onOpen: row[item.key] ? () => onOpen(view, row, item.key) : undefined,
          })),
        }))}
      />
    </ChartCard>
  );
}
