import { answeredLabel } from "@/features/analytics/answered";
import { keepPreviousData } from "@tanstack/react-query";
import { ArrowRight, ChartColumnBig, Layers, Send, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ActivityKindSheet, type KindDrill } from "@/features/analytics/journey/ActivityKindSheet";

import { CampaignsTab } from "@/features/analytics/campaigns/CampaignsTab";
import { StatTile } from "@/features/analytics/charts/StatTile";
import { compactMoney } from "@/features/analytics/charts/delta";
import { CardTitle } from "@/features/analytics/journey/CardTitle";
import { PRESETS, scopeLabel, scopeRange, useAnalyticsScope, v2Params } from "@/features/analytics/useAnalyticsScope";
import { useGetAnalyticsPartnersMine } from "@/shared/api/generated/analytics/analytics";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, ErrorState, IconMark, Page, PageHeader, Segmented, Skeleton } from "@/shared/ui";

/**
 * A partner rep's own page: what they did on partner accounts, what came back, what is waiting on them and where their partner deals stand.
 * Nobody else's numbers, and actuals only: there is no per-person partner target yet.
 */
export function PartnerMyNumbers() {
  const { scope, update } = useAnalyticsScope();
  const mine = useGetAnalyticsPartnersMine(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  const preset = scope.from && scope.to ? "" : String(PRESETS.find((p) => p.days === scope.windowDays)?.days ?? "");
  const d = mine.data;
  const a = d?.activity;
  const period = scopeLabel(scope).toLowerCase();
  const [panel, setPanel] = useState<Omit<KindDrill, "repId" | "repName"> | null>(null);
  return (
    <Page>
      <PageHeader
        title="My numbers"
        eyebrow="Partnerships"
        description={[scopeLabel(scope), scopeRange(scope)].filter(Boolean).filter((part, i, all) => all.indexOf(part) === i).join(" · ")}
        icon={
          <IconMark>
            <ChartColumnBig className="size-4" />
          </IconMark>
        }
        actions={<Segmented label="Period" options={PRESETS.map((p) => ({ value: String(p.days), label: p.label }))} value={preset} onChange={(days) => update({ windowDays: Number(days) })} />}
      />
      {panel ? <ActivityKindSheet drill={{ ...panel, repId: "", repName: "You" }} scope={scope} onClose={() => setPanel(null)} /> : null}
      {mine.isLoading ? <Skeleton className="h-96" /> : null}
      {mine.error || (!mine.isLoading && !d) ? <ErrorState title="Couldn't load your numbers" /> : null}
      {d && a ? (
        <div data-tour="partner-my-numbers" className={cn("flex flex-col gap-5 px-4 py-5 transition-opacity md:px-6", mine.isPlaceholderData && "opacity-60")}>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="People reached" value={formatNumber(a.reached)} detail={period} hint="People at partner accounts that you called, emailed or messaged on LinkedIn in the period." />
            <StatTile label="Calls" splitLinks onOpen={() => setPanel({ kind: "calls", title: "Calls" })} value={formatNumber(a.calls)} detail={a.connected > 0 ? <button type="button" className="underline decoration-line underline-offset-2 hover:decoration-fg" onClick={(event) => { event.stopPropagation(); setPanel({ kind: "calls", title: "Connected calls", connected: true }); }}>{`${formatNumber(a.connected)} connected`}</button> : "0 connected"} hint="Calls you made to people at partner accounts; connected ones are the calls someone answered." />
            <StatTile label="Emails" onOpen={() => setPanel({ kind: "emails", title: "Emails" })} value={formatNumber(a.emails)} hint="Emails you sent to people at partner accounts in the period, manual and from campaigns." />
            <StatTile label="LinkedIn" value={formatNumber(a.linkedin)} detail={`${formatNumber(a.accepted)} accepted`} hint="LinkedIn touches you logged or marked sent on people at partner accounts. Accepted is what the log says came back." />
            <StatTile
              label="Responded"
              splitLinks
              onOpen={() => setPanel({ kind: "responded", title: "Responded", row: a })}
              value={formatNumber(a.responded)}
              detail={answeredLabel(a.responded, a.positive, a.negative)}
              hint="People at partner accounts who answered you in the period: a connected call, an email back or a LinkedIn reply, each once. Click for them by way of answering, with what they wrote."
            />
            <StatTile label="Meetings booked" value={formatNumber(a.meetings_booked)} hint="Partner meetings put on the calendar in the period for accounts you are the partner AE or SDR of." />
            <StatTile label="Meetings held" value={formatNumber(a.meetings_held)} hint="Partner meetings of yours in the period that were logged as Held." />
          </div>
          <section aria-label="Your outreach" className="flex flex-col gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-fg">
              <Send aria-hidden className="size-4 text-fg-muted" /> Your outreach · {[scopeLabel(scope), scopeRange(scope)].filter(Boolean).filter((part, i, all) => all.indexOf(part) === i).join(" · ")}
            </h2>
            <CampaignsTab scope={scope} />
          </section>
          <div className="grid gap-5 xl:grid-cols-2">
            <Card>
              <CardHeader title={<CardTitle icon={<Layers aria-hidden className="size-4 text-fg-muted" />}>Your partner deals</CardTitle>} />
              <div className="grid grid-cols-2 gap-2 px-4 pb-3 text-sm sm:grid-cols-3">
                {d.milestones.map((m) => (
                  <div key={m.key} className="flex items-baseline justify-between gap-2">
                    <span className="text-fg-muted">{m.label}</span>
                    <span className="font-medium tabular-nums">{m.reached}</span>
                  </div>
                ))}
              </div>
              <ul className="divide-y divide-line-subtle border-t border-line-subtle text-sm">
                {d.deals.map((row) => (
                  <li key={row.stage} className="flex items-center gap-3 px-4 py-1.5">
                    <span className="min-w-0 flex-1 truncate text-fg">{row.label.charAt(0) + row.label.slice(1).toLowerCase()}</span>
                    <span className="font-medium tabular-nums">{row.deals}</span>
                    <span className="w-14 text-right text-xs text-fg-muted tabular-nums">{Number(row.value) ? compactMoney(Number(row.value)) : ""}</span>
                  </li>
                ))}
                {!d.deals.length ? <li className="px-4 py-3 text-fg-muted">No open partner deals</li> : null}
              </ul>
            </Card>
            <Card>
              <CardHeader title={<CardTitle icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}>Waiting on you</CardTitle>} />
              <ul className="divide-y divide-line-subtle text-sm">
                {d.waiting.map((item) => (
                  <li key={item.key}>
                    <Link to={item.to} className="flex items-center justify-between gap-2 px-4 py-2 text-fg transition-colors hover:bg-surface-raised">
                      {item.text} <ArrowRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
                    </Link>
                  </li>
                ))}
                {!d.waiting.length ? <li className="px-4 py-3 text-fg-muted">Nothing waiting</li> : null}
              </ul>
            </Card>
          </div>
          <p className="text-xs text-fg-muted">
            You hold {formatNumber(d.accounts)} partner accounts ({formatNumber(d.accounts_with_deal)} with an open partner deal) and {formatNumber(d.people)} people: {formatNumber(d.people_mailable)} can be emailed,{" "}
            {formatNumber(d.people_verified)} verified, {formatNumber(d.people_phone)} with a phone. These are actuals; there is no personal partner target.
          </p>
        </div>
      ) : null}
    </Page>
  );
}

export default PartnerMyNumbers;
