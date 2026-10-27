import { CalendarClock, CalendarX2 } from "lucide-react";
import { Link } from "react-router-dom";

import type { ForecastDeal } from "@/shared/api/generated/model";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Card, CardBody, CardHeader, EmptyState, Tag, Tooltip, type TagColor } from "@/shared/ui";
import { compactMoney } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import { FORECAST_LABELS, stageLabel } from "./labels";

const COLORS: Record<string, TagColor> = { commit: "green", best_case: "amber", pipeline: "gray" };
const SHOWN = 8;

/** The deals closing in the period, soonest first, each with how sure it is. */
export function ClosingDeals({ deals, label, onAll }: { deals: ForecastDeal[]; label: string; onAll: () => void }) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <CalendarClock aria-hidden className="size-4 text-fg-muted" /> Closing in {label}
          </span>
        }
        actions={deals.length > SHOWN ? <Button size="sm" variant="ghost" onClick={onAll}>{`All ${formatNumber(deals.length)}`}</Button> : undefined}
      />
      {deals.length ? (
        <ul className="divide-y divide-line-subtle">
          {deals.slice(0, SHOWN).map((deal) => (
            <li key={deal.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm">
              <div className="min-w-0 flex-1 basis-56">
                <Link to={`/deals/${deal.id}`} className="font-medium text-fg hover:underline">
                  {deal.name}
                </Link>
                <p className="truncate text-xs text-fg-muted">{[stageLabel(deal.stage_label), deal.owner?.name ?? "No AE"].join(" · ")}</p>
              </div>
              <span className="flex items-center gap-1">
                <Tag color={COLORS[deal.category]}>{FORECAST_LABELS[deal.category]}</Tag>
                {deal.committed ? (
                  <Tooltip content="The AE has committed to closing it">
                    <span>
                      <Tag color="blue">Committed</Tag>
                    </span>
                  </Tooltip>
                ) : null}
              </span>
              <span className="w-24 text-xs whitespace-nowrap text-fg-muted tabular-nums">{deal.close_date ? formatDay(deal.close_date) : ""}</span>
              <span className="w-20 text-right font-medium text-fg tabular-nums">{deal.value ? money(deal.value, deal.currency) : "—"}</span>
            </li>
          ))}
        </ul>
      ) : (
        <CardBody>
          <EmptyState title="Nothing closing" description={`No open deal has a close date in ${label}.`} />
        </CardBody>
      )}
    </Card>
  );
}

const sum = (deals: ForecastDeal[]) => deals.reduce((total, deal) => total + (deal.value ?? 0), 0);

/** Dates that make the forecast wrong: already passed, or never set. */
export function DateHygiene({ overdue, undated, onOpen }: { overdue: ForecastDeal[]; undated: ForecastDeal[]; onOpen: (which: "overdue" | "undated") => void }) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <CalendarX2 aria-hidden className="size-4 text-fg-muted" /> Fix before you trust it
          </span>
        }
      />
      <CardBody className="grid gap-3 sm:grid-cols-2 xl:grid-cols-1">
        <StatTile
          label="Close date passed"
          value={formatNumber(overdue.length)}
          detail={overdue.length ? `${compactMoney(sum(overdue))} still open` : "Every date is still ahead"}
          hint="Open deals whose close date is already behind us: close them or set a new date, or every period's forecast is off."
          tone={overdue.length ? "warn" : "default"}
          onOpen={overdue.length ? () => onOpen("overdue") : undefined}
        />
        <StatTile
          label="No close date"
          value={formatNumber(undated.length)}
          detail={undated.length ? `${compactMoney(sum(undated))} in no period` : "Every late-stage deal has one"}
          hint="Open deals in stages that expect a close date (Qualified onward) without one: they're in no period's forecast."
          tone={undated.length ? "warn" : "default"}
          onOpen={undated.length ? () => onOpen("undated") : undefined}
        />
      </CardBody>
    </Card>
  );
}
