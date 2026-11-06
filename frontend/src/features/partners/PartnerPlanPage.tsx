import { Target } from "lucide-react";
import { Link } from "react-router-dom";

import { compactMoney } from "@/features/analytics/charts/delta";
import { useGetPartnerPlan } from "@/shared/api/generated/plan/plan";
import type { CreditedDeal } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, CardBody, CardHeader, ErrorState, IconMark, Page, PageHeader, Skeleton } from "@/shared/ui";

const KIND: Record<string, string> = { sourced: "Partner-sourced sale", co_sell: "Co-sold sale", partner_deal: "Partner deal, signed" };
// Bar widths as classes (no inline styles): 0%, 10% … 100%.
const WIDTHS = ["w-0", "w-[10%]", "w-[20%]", "w-[30%]", "w-[40%]", "w-1/2", "w-[60%]", "w-[70%]", "w-[80%]", "w-[90%]", "w-full"];
const width = (ratio: number) => WIDTHS[Math.round(Math.min(Math.max(ratio, 0), 1) * 10)];

function Deal({ deal }: { deal: CreditedDeal }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
      <span className="min-w-0">
        <Link to={deal.kind === "partner_deal" ? `/partners/deals/${deal.deal_id}` : `/deals/${deal.deal_id}`} className="font-medium text-fg hover:underline">
          {deal.name}
        </Link>
        <span className="block text-xs text-fg-muted">
          {KIND[deal.kind] ?? deal.kind}
          {deal.partner ? ` · ${deal.partner}` : ""}
          {deal.on ? ` · ${formatDay(deal.on)}` : ""}
        </span>
      </span>
      <span className="tabular-nums">{compactMoney(deal.arr)}</span>
    </li>
  );
}

/** The Partnerships team plan (spec 46.9): one shared target, with the deals that count toward it. */
export default function PartnerPlanPage() {
  const plan = useGetPartnerPlan();
  const data = plan.data;
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Target />
          </IconMark>
        }
        title="Partnerships plan"
        description="One team target for the partnerships team. No per-person split yet."
      />
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-5 md:px-6">
        {plan.isLoading ? (
          <Skeleton className="h-48" />
        ) : plan.error || !data ? (
          <ErrorState title="The plan didn't load" action={<Button size="sm" onClick={() => void plan.refetch()}>Try again</Button>} />
        ) : (
          <>
            <Card>
              <CardHeader title="Team target" />
              <CardBody className="flex flex-col gap-3" data-tour="partner-plan-target">
                <p className="text-xs text-fg-muted">{`${compactMoney(data.target_arr)} new ARR from ${data.target_deals} deals, ${formatDay(data.period_start)} to ${formatDay(data.period_end)}.`}</p>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p>
                    <span className="text-2xl font-semibold tabular-nums">{compactMoney(data.attained_arr)}</span>
                    <span className="ml-2 text-sm text-fg-muted">
                      from {data.attained_deals} {data.attained_deals === 1 ? "deal" : "deals"} · {Math.round(data.pct_arr * 100)}% of the target
                    </span>
                  </p>
                  <Badge tone={data.on_pace ? "success" : "warning"}>{data.on_pace ? "On pace" : `Behind pace (${compactMoney(data.pace_arr)} by today)`}</Badge>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-surface-overlay" aria-hidden>
                  <div className={`h-full rounded-full bg-accent ${width(data.pct_arr)}`} />
                </div>
                <p className="text-xs text-fg-muted">{data.how_we_count}</p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="What counts so far" />
              <CardBody>
                <p className="text-xs text-fg-muted">Newest last.</p>
                {data.deals.length ? (
                  <ul className="divide-y divide-line-subtle" data-tour="partner-plan-deals">
                    {data.deals.map((deal) => (
                      <Deal key={deal.deal_id} deal={deal} />
                    ))}
                  </ul>
                ) : (
                  <p className="py-4 text-center text-sm text-fg-muted">Nothing counts yet. A partner-sourced sale closing, or a partner deal reaching Signed with a value, adds to it.</p>
                )}
              </CardBody>
            </Card>
          </>
        )}
      </div>
    </Page>
  );
}
