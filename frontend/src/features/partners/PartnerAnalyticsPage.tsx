import { BarChart3 } from "lucide-react";
import { useState } from "react";

import { BarList, type BarRow } from "@/features/analytics/charts/BarList";
import { partnerMoney } from "./partnerMoney";
import { PartnerCloseDate } from "./PartnerCloseDate";
import { PARTNER_COUNT } from "./partnerHowWeCount";
import { StatTile } from "@/features/analytics/charts/StatTile";
import type { PartnerFunnelAnswer, PartnersAnswer } from "@/shared/api/generated/model";
import { useGetAnalyticsPartnerFunnel, useGetAnalyticsPartners } from "@/shared/api/generated/analytics/analytics";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";
import { Link } from "react-router-dom";
import { Deals } from "./PartnerDealsSection";
import { Accounts, Meetings, Outreach, Prospecting } from "./PartnerFunnelSections";

const WINDOWS = [
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "180", label: "6 months" },
  { value: "365", label: "12 months" },
];
const ROLE_LABELS: Record<string, string> = { sourced: "Sourced by a partner", influenced: "Influenced by a partner", co_sell: "Co-sold with a partner" };
const money = (value: number) => partnerMoney(value);

function Body({ data, funnel, days }: { data: PartnersAnswer; funnel?: PartnerFunnelAnswer; days: number }) {
  const stages: BarRow[] = data.stages
    .filter((row) => row.group === "active")
    .map((row) => ({ key: row.stage, label: row.label.charAt(0) + row.label.slice(1).toLowerCase(), value: row.deals, display: formatNumber(row.deals), secondary: row.value ? money(row.value) : undefined }));
  const closed = data.stages.filter((row) => row.group === "closed" && row.deals > 0);
  const other = data.stages.filter((row) => row.group === "other" && row.deals > 0);
  const target = data.target;
  const pct = target.target_arr ? Math.round((target.attained_arr / target.target_arr) * 100) : 0;
  const stagesCard = (
    <Card>
        <CardHeader title="Partners at each stage" />
        <CardBody>
          <p className="text-xs text-fg-muted">Open partner deals today. The value is the deal's ACV where it has one.</p>
          <BarList rows={stages} emptyText="No partner deals yet" />
          {other.length ? (
            <p className="mt-2 text-xs text-warning" data-tour="partner-analytics-other">
              Not in the partner pipeline yet: {other.map((row) => `${row.deals} at ${row.label}`).join(", ")}. They are on the partner board under a Sales stage and need moving to a partner stage.
            </p>
          ) : null}
          {closed.length ? <p className="mt-2 text-xs text-fg-muted">{closed.map((row) => `${row.label.charAt(0)}${row.label.slice(1).toLowerCase()} ${row.deals}`).join(" · ")}</p> : null}
        </CardBody>
    </Card>
  );
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-tour="partner-analytics-tiles">
        <StatTile label="Partners sourced" value={formatNumber(data.sourced)} hint={PARTNER_COUNT.partnersSourced} />
        <StatTile label="Approved" value={formatNumber(data.approved)} hint={PARTNER_COUNT.partnersApproved} />
        {data.milestones.slice(0, 2).map((m) => (
          <StatTile key={m.key} label={m.label} value={formatNumber(m.reached)} detail={`${m.now} there now`} hint={PARTNER_COUNT.milestone} />
        ))}
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {data.milestones.slice(2).map((m) => (
          <StatTile key={m.key} label={m.label} value={formatNumber(m.reached)} detail={`${m.now} there now`} hint={PARTNER_COUNT.milestone} />
        ))}
      </div>
      {funnel ? (
        <>
          <Accounts data={funnel.accounts} />
          <Prospecting data={funnel.prospecting} />
          <Outreach data={funnel.outreach} windowDays={days} />
          <Meetings data={funnel.meetings} />
          <Deals data={funnel.deals} stages={stagesCard} />
        </>
      ) : (
        stagesCard
      )}
      <Card>
        <CardHeader title="What partners brought in" />
        <CardBody>
          <p className="text-xs text-fg-muted">{PARTNER_COUNT.brought}</p>
          <table className="w-full text-sm" data-tour="partner-analytics-brought">
            <thead className="text-left text-xs text-fg-muted">
              <tr>
                <th className="py-1 font-normal">How</th>
                <th className="py-1 text-right font-normal">Open deals</th>
                <th className="py-1 text-right font-normal">Open value</th>
                <th className="py-1 text-right font-normal">Won</th>
                <th className="py-1 text-right font-normal">Won value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle tabular-nums">
              {data.sales_deals_by_role.map((row) => (
                <tr key={row.role}>
                  <td className="py-1.5 font-sans">{ROLE_LABELS[row.role] ?? row.role}</td>
                  <td className="py-1.5 text-right">{row.open_deals}</td>
                  <td className="py-1.5 text-right">{money(row.open_value)}</td>
                  <td className="py-1.5 text-right">{row.won_deals}</td>
                  <td className="py-1.5 text-right">{money(row.won_value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.by_partner.length ? (
            <div className="mt-4">
              <h4 className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">By partner</h4>
              <BarList
                rows={data.by_partner.map((entry) => ({ key: entry.partner, label: entry.partner, value: (entry.won_value ?? 0) + (entry.open_value ?? 0), display: money((entry.won_value ?? 0) + (entry.open_value ?? 0)), secondary: `${(entry.sourced ?? 0) + (entry.influenced ?? 0) + (entry.co_sell ?? 0)} deals` }))}
              />
            </div>
          ) : null}
        </CardBody>
      </Card>
      <PartnerCloseDate />
      <Card>
        <CardHeader title="Against the team target" />
        <CardBody className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-fg-muted">{`${money(target.target_arr)} new ARR from ${target.target_deals} deals, ${target.period_start.slice(0, 7)} to ${target.period_end.slice(0, 7)}.`}</p>
          <p className="text-sm text-fg">
            <span className="text-lg font-semibold tabular-nums">{money(target.attained_arr)}</span> from {target.attained_deals} {target.attained_deals === 1 ? "deal" : "deals"} · {pct}% of the target. Straight-line pace is {money(target.pace_arr)} by today.
          </p>
          <Button asChild size="sm" variant="secondary">
            <Link to="/partners/plan">Open Plan</Link>
          </Button>
          <p className="basis-full text-xs text-fg-muted">{PARTNER_COUNT.target}</p>
        </CardBody>
      </Card>
    </div>
  );
}

/** Partnerships' analytics (spec 46.9): the numbers a partnerships team steers by, and what partners brought into Sales. */
export default function PartnerAnalyticsPage() {
  const [days, setDays] = useState("90");
  const query = useGetAnalyticsPartners({ window_days: Number(days) });
  const funnel = useGetAnalyticsPartnerFunnel({ window_days: Number(days) });
  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <BarChart3 />
          </IconMark>
        }
        title="Partnerships analytics"
        description="The whole partner funnel in order: accounts, prospecting, outreach, meetings and deals, then pilots, signed, enabled, and the pipeline and revenue partners brought in."
        actions={<Segmented label="Window" value={days} onChange={setDays} options={WINDOWS} />}
      />
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-5 md:px-6">
        {query.isLoading ? <Skeleton className="h-64" /> : query.error || !query.data ? <ErrorState title="Partnerships analytics didn't load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} /> : <Body data={query.data} funnel={funnel.data} days={Number(days)} />}
      </div>
    </Page>
  );
}
