import { keepPreviousData } from "@tanstack/react-query";
import { CalendarClock, ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { StatTile } from "@/features/analytics/charts/StatTile";
import { ChartCard } from "@/features/analytics/charts/ChartCard";
import { StackedBars } from "@/features/analytics/charts/StackedBars";
import { useGetAnalyticsPartnerCloseDate } from "@/shared/api/generated/analytics/analytics";
import type { CloseDateDeal, GetAnalyticsPartnerCloseDatePeriod } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Segmented, Skeleton } from "@/shared/ui";
import { partnerMoney } from "./partnerMoney";
import { PARTNER_COUNT } from "./partnerHowWeCount";

const PERIODS: { value: GetAnalyticsPartnerCloseDatePeriod; label: string }[] = [
  { value: "week", label: "Week" },
  { value: "month", label: "Month" },
  { value: "quarter", label: "Quarter" },
  { value: "all", label: "All dates" },
];
const plural = (count: number) => `${formatNumber(count)} ${count === 1 ? "deal" : "deals"}`;

function DealList({ deals, emptyText }: { deals: CloseDateDeal[]; emptyText: string }) {
  if (!deals.length) return <EmptyState title="Nothing closing" description={emptyText} />;
  return (
    <ul className="divide-y divide-line-subtle" data-tour="partner-close-date-deals">
      {deals.map((deal) => (
        <li key={deal.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
          <span className="min-w-0">
            <Link to={`/partners/deals/${deal.id}`} className="font-medium text-fg hover:underline">
              {deal.name}
            </Link>
            <span className="block text-xs text-fg-muted">
              {deal.stage_label.charAt(0) + deal.stage_label.slice(1).toLowerCase()} · {deal.owner}
            </span>
          </span>
          <span className="text-right tabular-nums">
            {deal.value ? partnerMoney(deal.value) : "—"}
            <span className="block text-xs text-fg-muted">{formatDay(deal.close_date)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Partnerships' pipeline by close date: open partner deals closing in a week, month or quarter, by partner stage or by AE. */
export function PartnerCloseDate() {
  const [period, setPeriod] = useState<GetAnalyticsPartnerCloseDatePeriod>("month");
  const [offset, setOffset] = useState(0);
  const [view, setView] = useState<"stage" | "owner">("stage");
  const query = useGetAnalyticsPartnerCloseDate({ period, offset }, { query: { placeholderData: keepPreviousData } });
  const data = query.data;
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !data) return <ErrorState title="Pipeline by close date didn't load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} />;

  const stages = data.by_stage;
  const series = stages.map((stage, index) => ({ key: stage.key, label: stage.label.charAt(0) + stage.label.slice(1).toLowerCase(), color: `var(--color-series-${(index % 8) + 1})` }));
  const rows =
    view === "stage"
      ? stages.map((stage) => ({ key: stage.key, label: series.find((s) => s.key === stage.key)!.label, total: stage.value, totalDisplay: partnerMoney(stage.value), secondary: plural(stage.deals), segments: [{ key: stage.key, value: stage.value, hint: `${stage.label} · ${partnerMoney(stage.value)} · ${plural(stage.deals)}` }] }))
      : data.by_owner.map((owner) => ({
          key: owner.key || "none",
          label: owner.label,
          total: owner.value,
          totalDisplay: partnerMoney(owner.value),
          secondary: plural(owner.deals),
          segments: owner.stages.map((stage) => ({ key: stage.key, value: stage.value, hint: `${stage.label} · ${partnerMoney(stage.value)} · ${plural(stage.deals)}` })),
        }));
  const overdueValue = data.overdue.reduce((sum, deal) => sum + deal.value, 0);

  return (
    <section aria-label="Pipeline by close date" className={cn("flex flex-col gap-3 transition-opacity", query.isPlaceholderData && "opacity-60")} data-tour="partner-close-date">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-fg">
          <CalendarClock aria-hidden className="size-4 text-fg-muted" /> Pipeline by close date
        </h3>
        <Segmented
          label="Close date period"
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
            <span className="min-w-32 text-center text-sm font-medium text-fg">{data.label}</span>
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
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatTile label="Closing in the period" value={partnerMoney(data.total.value)} detail={plural(data.total.deals)} hint={PARTNER_COUNT.closeDateTotal} />
        <StatTile label="Close date passed" value={formatNumber(data.overdue.length)} detail={data.overdue.length ? `${partnerMoney(overdueValue)} still open` : "Every date is still ahead"} hint={PARTNER_COUNT.closeDatePassed} tone={data.overdue.length ? "warn" : "default"} />
        <StatTile label="No close date" value={formatNumber(data.undated)} detail={data.undated ? "In no period" : "Every open deal has one"} hint={PARTNER_COUNT.closeDateMissing} tone={data.undated ? "warn" : "default"} />
      </div>
      <ChartCard
        title={view === "stage" ? "Closing by partner stage" : "Closing by AE"}
        hint={view === "stage" ? PARTNER_COUNT.closeDateByStage : PARTNER_COUNT.closeDateByAe}
        actions={
          <Segmented
            label="Break down by"
            options={[
              { value: "stage", label: "By stage" },
              { value: "owner", label: "By AE" },
            ]}
            value={view}
            onChange={setView}
          />
        }
        table={{ columns: [view === "stage" ? "Stage" : "AE", "Value", "Deals"], rows: rows.map((row) => [row.label, row.totalDisplay, row.secondary ?? ""]) }}
      >
        <StackedBars rows={rows} series={series} emptyText={`Nothing closing in ${data.label}`} />
      </ChartCard>
      <Card>
        <CardHeader title={`Deals closing: ${data.label}`} />
        <CardBody>
          <DealList deals={data.deals} emptyText={`No open partner deal has a close date in ${data.label}.`} />
        </CardBody>
      </Card>
    </section>
  );
}
