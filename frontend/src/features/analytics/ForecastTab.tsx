import { keepPreviousData } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";

import { useGetAnalyticsForecast } from "@/shared/api/generated/analytics/analytics";
import type { ForecastDeal, ForecastPeriod } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, ErrorState, Segmented, Skeleton } from "@/shared/ui";
import { compactMoney } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import { fromForecast } from "./dealRows";
import type { DealColumn } from "./DealListSheet";
import { DrillSheet, type Drill } from "./DrillSheet";
import { ForecastBoard } from "./ForecastBoard";
import { ClosingDeals, DateHygiene } from "./ForecastDeals";
import type { TabProps } from "./tabProps";
import { v2Params } from "./useAnalyticsScope";
import { deals } from "./labels";

const PERIODS: { value: ForecastPeriod; label: string }[] = [
  { value: "week", label: "Week" },
  { value: "month", label: "Month" },
  { value: "quarter", label: "Quarter" },
  { value: "all", label: "All dates" },
];

const HINTS: Record<string, string> = {
  commit: "All eight MEDDPICC dimensions confirmed with fresh evidence.",
  best_case: "Nothing missing, but some MEDDPICC dimensions aren't confirmed in writing yet.",
  pipeline: "At least one MEDDPICC dimension hasn't been started.",
};

const COLUMNS: DealColumn[] = ["amount", "stage", "closeDate", "category"];

/** What the team will close: won so far, then what's due by each deal's real close date, by how sure it is. */
export function ForecastTab({ scope }: TabProps) {
  const [period, setPeriod] = useState<ForecastPeriod>("month");
  const [offset, setOffset] = useState(0);
  const [drill, setDrill] = useState<Drill | null>(null);
  const query = useGetAnalyticsForecast({ ...v2Params(scope), period, offset }, { query: { placeholderData: keepPreviousData } });
  const f = query.data;

  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !f) return <ErrorState title="Couldn't load the forecast" />;
  const open = (title: string, deals: ForecastDeal[]) =>
    setDrill({ key: ["forecast", title, period, offset, scope], title, subtitle: f.label, columns: COLUMNS, rows: deals.map(fromForecast) });
  const part = (key: string) => f.categories.find((bucket) => bucket.key === key)?.value ?? 0;
  const won = f.won?.value ?? 0;

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", query.isPlaceholderData && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Segmented
          label="Forecast period"
          options={PERIODS}
          value={period}
          onChange={(next) => {
            setPeriod(next);
            setOffset(0);
          }}
        />
        {period === "all" ? null : (
          <div className="inline-flex items-center gap-1">
            <Button size="icon-sm" variant="ghost" aria-label="Previous period" disabled={offset <= -12} onClick={() => setOffset(offset - 1)}>
              <ChevronLeft />
            </Button>
            <span className="min-w-32 text-center text-sm font-medium text-fg">{f.label}</span>
            <Button size="icon-sm" variant="ghost" aria-label="Next period" disabled={offset >= 12} onClick={() => setOffset(offset + 1)}>
              <ChevronRight />
            </Button>
            {offset ? (
              <Button size="sm" variant="ghost" onClick={() => setOffset(0)}>
                Back to now
              </Button>
            ) : null}
          </div>
        )}
        <span className="text-xs text-fg-muted">By each deal's close date · the AE and geography filters apply, the period above doesn't</span>
      </div>
      <section aria-label="Forecast" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {f.won ? (
          <StatTile
            label="Won"
            value={compactMoney(f.won.value)}
            detail={`${deals(f.won.deals)} so far`}
            hint="Deals won in the period so far."
            tone={f.won.deals ? "good" : "default"}
            onOpen={f.won.deals ? () => open(`Won in ${f.label}`, f.won_deals) : undefined}
          />
        ) : null}
        {f.categories.map((bucket) => (
          <StatTile
            key={bucket.key}
            label={bucket.label}
            value={compactMoney(bucket.value)}
            detail={deals(bucket.deals)}
            hint={HINTS[bucket.key]}
            onOpen={
              bucket.deals
                ? () =>
                    open(
                      `${bucket.label}: closing in ${f.label}`,
                      f.deals.filter((deal) => deal.category === bucket.key),
                    )
                : undefined
            }
          />
        ))}
        <StatTile
          label="AE committed"
          value={compactMoney(f.committed.value)}
          detail={deals(f.committed.deals)}
          hint="Deals whose AE has committed to closing them: the rep's own call, beside the MEDDPICC category."
          onOpen={
            f.committed.deals
              ? () =>
                  open(
                    `AE committed: closing in ${f.label}`,
                    f.deals.filter((deal) => deal.committed),
                  )
              : undefined
          }
        />
      </section>
      <p className="text-sm text-fg-muted">
        If commit closes: <span className="font-medium text-fg">{compactMoney(won + part("commit"))}</span> · with best case:{" "}
        <span className="font-medium text-fg">{compactMoney(won + part("commit") + part("best_case"))}</span> · if everything closes:{" "}
        <span className="font-medium text-fg">{compactMoney(won + part("commit") + part("best_case") + part("pipeline"))}</span>
      </p>
      <ForecastBoard
        forecast={f}
        onOpen={(view, row, key) => {
          const mine = (deal: ForecastDeal) => (view === "owner" ? (deal.owner?.id ?? "") === row.key : deal.stage === row.key);
          const deals = key === "won" ? f.won_deals.filter(mine) : f.deals.filter((deal) => mine(deal) && deal.category === key);
          open(`${row.label}: ${key === "won" ? "won" : key.replace("_", " ")}`, deals);
        }}
      />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <ClosingDeals deals={f.deals} label={f.label} onAll={() => open(`Closing in ${f.label}`, f.deals)} />
        <DateHygiene overdue={f.overdue} undated={f.undated} onOpen={(which) => (which === "overdue" ? open("Close date passed", f.overdue) : open("No close date", f.undated))} />
      </div>
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
