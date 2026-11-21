import { keepPreviousData } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ArrowRight, Layers, Route, Sparkles } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { dealsLink } from "@/features/plan/planFilter";

import { useGetAnalyticsMine } from "@/shared/api/generated/analytics/analytics";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button, Card, CardHeader, ErrorState } from "@/shared/ui";
import { StillLoading } from "../StillLoading";
import { compactMoney } from "../charts/delta";
import { StatTile } from "../charts/StatTile";
import { stageLabel } from "../labels";
import { scopeLabel, scopeRange, v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { drillLink } from "./drillFilter";
import { answeredParts } from "../answered";
import { ActivityKindSheet, type KindDrill } from "./ActivityKindSheet";
import { MineActivityList } from "./MineActivityList";
import { CampaignsTab } from "../campaigns/CampaignsTab";
import { CardTitle } from "./CardTitle";
import { goalSub, goalTone } from "./GoalPercent";
import { bookedSub, NO_MEETINGS, OutreachMeetingsSheet, periodSub } from "./OutreachMeetingsSheet";
import { FunnelRows } from "./FunnelRows";
import { MomentumBar } from "./MomentumBar";

const WEEK = 7;
const LISTS = ["calls", "emails", "linkedin_connects", "linkedin_messages"] as const;
type ListKind = (typeof LISTS)[number];

/** One rep's own page: what they did, what came back, what's waiting on them, and where their deals stand. Nobody else's numbers. */
export function MyNumbers({ scope, bar }: { scope: AnalyticsScope; bar?: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const mine = useGetAnalyticsMine(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  const [panel, setPanel] = useState<Omit<KindDrill, "repId" | "repName"> | null>(null);
  const [meetings, setMeetings] = useState<"booked" | "in_period" | null>(null);
  if (mine.isLoading) return <StillLoading onRetry={() => void mine.refetch()} />;
  if (mine.error || !mine.data) return <ErrorState title="Couldn't load your numbers" />;
  const d = mine.data;
  const outreach = d.activity.outreach ?? NO_MEETINGS;
  const me = { ...d.activity, linkedin_connects: d.activity.linkedin_connects ?? 0, linkedin_messages: d.activity.linkedin_messages ?? 0 };
  const ae = d.role === "ae";
  // Targets are weekly, so they only sit beside a week's numbers.
  // Calls and emails open their list under the tiles, from the link's ?list=, so it can be shared.
  const asked = params.get("list");
  const list = LISTS.includes(asked as ListKind) ? (asked as ListKind) : null;
  const connected = params.get("connected") === "1";
  const openList = (kind: ListKind | null, onlyConnected = false) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("connected");
        if (kind) next.set("list", kind);
        else next.delete("list");
        if (kind && onlyConnected) next.set("connected", "1");
        return next;
      },
      { replace: true },
    );
  const linkClass = "underline decoration-line underline-offset-2 hover:decoration-fg";
  const steps = d.steps.map((step) => ({ ...step, to: drillLink(step.key, scope, step.count) }));
  const weekly = scope.windowDays === WEEK && !scope.from ? d.targets : null;
  return (
    <div data-tour="analytics-mine" className={cn("flex flex-col gap-5 transition-opacity", mine.isPlaceholderData && "opacity-60")}>
      {d.attainment ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile label="Quota this quarter" value={compactMoney(d.attainment.quota)} detail={`${compactMoney(d.attainment.closed)} closed`} hint="Your first-year ACV quota for the current fiscal quarter, from the sales plan." />
          <StatTile label="Attainment" value={`${Math.round(d.attainment.attainment ?? 0)}%`} hint="First-year ACV you closed this quarter as a percent of your quota." />
          <StatTile label="Qualified pipeline" to={d.attainment.pipeline > 0 ? dealsLink("pipeline_this", "", "quarter") : undefined} value={compactMoney(d.attainment.pipeline)} detail={`of ${compactMoney(d.attainment.pipeline_goal)} goal`} hint="Your open deals in qualified stages today, whatever their close date, against the goal: 3 times this quarter's quota." />
          <StatTile label="Coverage" to={(d.attainment.coverage ?? 0) > 0 ? dealsLink("pipeline_next", "", "quarter") : undefined} value={`${Math.round(d.attainment.coverage ?? 0)}%`} hint="Qualified pipeline as a percent of the goal (3 times this quarter's quota). 100% means you hold the pipeline the plan asks for." />
        </div>
      ) : null}
      {bar ? <div className="-mx-4 md:-mx-6">{bar}</div> : null}
      <div className={cn("grid grid-cols-2 gap-3", "lg:grid-cols-4")}>
        <StatTile label="People reached" to={drillLink("people_reached", scope, me.reached)} value={formatNumber(me.reached)} detail={scopeLabel(scope).toLowerCase()} hint="People on your accounts that you reached with any kind of touch in the period: a call, an email, LinkedIn, WhatsApp, iMessage or a video pitch." />
        <StatTile label="Calls" splitLinks onOpen={() => openList(list === "calls" && !connected ? null : "calls")} value={formatNumber(me.calls)} detail={me.connected > 0 ? <button type="button" className={linkClass} onClick={(event) => { event.stopPropagation(); openList(list === "calls" && connected ? null : "calls", true); }}>{formatNumber(me.connected)} connected</button> : "0 connected"} hint="Calls you made in the period; connected ones are the calls someone answered." />
        <StatTile label="Emails" onOpen={me.emails > 0 ? () => openList(list === "emails" ? null : "emails") : undefined} value={formatNumber(me.emails)} detail={weekly?.emails_sent ? `Weekly target ${weekly.emails_sent}` : undefined} hint="Emails you sent in the period, manual and from campaigns." />
        <StatTile label="LinkedIn connects" onOpen={me.linkedin_connects > 0 ? () => openList(list === "linkedin_connects" ? null : "linkedin_connects") : undefined} value={formatNumber(me.linkedin_connects)} detail={`${formatNumber(me.accepted)} accepted`} hint="LinkedIn connection requests you sent in the period: sent by the Watchtower extension or marked sent by you. Accepted is what the log says came back." />
        <StatTile label="LinkedIn messages" onOpen={me.linkedin_messages > 0 ? () => openList(list === "linkedin_messages" ? null : "linkedin_messages") : undefined} value={formatNumber(me.linkedin_messages)} hint="LinkedIn messages you sent in the period, same sources as connection requests. A reply that came in is not counted here." />
        <StatTile label="Responded" splitLinks onOpen={() => setPanel({ kind: "responded", title: "Responded", row: d.activity })} value={formatNumber(me.responded)} detail={<>{me.responded} answered: {me.positive > 0 ? <button type="button" className={linkClass} onClick={(event) => { event.stopPropagation(); setPanel({ kind: "responded", title: "Responded", tone: "positive", row: d.activity }); }}>{me.positive} positive</button> : `${me.positive} positive`}{", "}{me.negative > 0 ? <button type="button" className={linkClass} onClick={(event) => { event.stopPropagation(); setPanel({ kind: "responded", title: "Responded", tone: "negative", row: d.activity }); }}>{me.negative} negative</button> : `${me.negative} negative`}{", "}{answeredParts(me.responded, me.positive, me.negative).other} other</>} hint="People who answered you in the period: a connected call, an email back or a LinkedIn reply, each once. Positive and negative are their latest outcome on record; Other is everyone else who answered (a call that connected, someone later marked do-not-contact or rejected, a reply not yet read). Click for them by way of answering, with what they wrote." />
        {ae ? (
          <>
            <StatTile label="New meetings" to={drillLink("new_meetings", scope, me.new_meetings, true)} value={formatNumber(me.new_meetings)} hint="Deals you own where the account reached Demo scheduled for the first time in the period, each once, on the day it got there. A repeat meeting isn't new." detail={weekly?.demos_booked ? `Weekly target ${weekly.demos_booked}` : undefined} />
            <StatTile label="Demos held" to={drillLink("demo_done", scope, me.demos, true)} value={formatNumber(me.demos)} detail={weekly?.demos_done ? `Weekly target ${weekly.demos_done}` : undefined} hint="Accounts whose first meeting (discovery or demo) first happened in the period, on deals you own." />
          </>
        ) : null}
        <StatTile label="Meetings booked" onOpen={() => setMeetings("booked")} value={formatNumber(outreach.booked ?? 0)} detail={bookedSub(outreach) || undefined} hint="First meetings from outreach booked in the period: no open deal at the account when it was booked, and an outbound step reached someone there in the 60 days before. Deal meetings are not counted." />
        {outreach.goal_percent !== null && outreach.goal_percent !== undefined ? (
          <StatTile label="Goal %" value={`${Math.round(outreach.goal_percent)}%`} tone={{ danger: "bad", warning: "warn", success: "good" }[goalTone(outreach.goal_percent)] as "bad" | "warn" | "good"} detail={`${goalSub(outreach.booked, outreach.goal_target)} meetings booked`} hint="Meetings booked over your goal for the period: 4 a week for an AE, 3 for an SDR, times the weeks in the period. Red under 50%, orange 50 to 75%, green above 75%." />
        ) : null}
        <StatTile label="Meetings in period" onOpen={() => setMeetings("in_period")} value={formatNumber(outreach.in_period ?? 0)} detail={periodSub(outreach) || undefined} hint="The same first meetings whose meeting date is inside the period, with how many were held, no-shows or rescheduled." />
      </div>
      {meetings ? <OutreachMeetingsSheet drill={{ repId: "", repName: "You", column: meetings, counts: outreach }} scope={scope} onClose={() => setMeetings(null)} /> : null}
      {panel ? <ActivityKindSheet drill={{ ...panel, repId: "", repName: "You" }} scope={scope} onClose={() => setPanel(null)} /> : null}
      {list ? <MineActivityList kind={list} scope={scope} connected={connected && list === "calls"} onClose={() => openList(null)} /> : null}
      <section aria-label="Your outreach" className="flex flex-col gap-2">
        <h2 className="text-sm font-semibold text-fg">Your outreach · {[scopeLabel(scope), scopeRange(scope)].filter(Boolean).filter((part, i, all) => all.indexOf(part) === i).join(" · ")}</h2>
        <CampaignsTab scope={scope} />
      </section>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Route aria-hidden className="size-4 text-fg-muted" />}>Your accounts · {scopeLabel(scope)}</CardTitle>} />
          <div className="pb-2">
            <FunnelRows steps={steps} showNow={false} />
          </div>
        </Card>
        <div className="flex min-w-0 flex-col gap-5">
          <Card>
            <CardHeader
              title={<CardTitle icon={<Sparkles aria-hidden className="size-4 text-fg-muted" />}>Waiting on you</CardTitle>}
              actions={
                <Button asChild size="sm" variant="ghost">
                  <Link to="/my-day">
                    My day <ArrowRight />
                  </Link>
                </Button>
              }
            />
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
          <Card>
            <CardHeader title={<CardTitle icon={<Layers aria-hidden className="size-4 text-fg-muted" />}>{ae ? "Your open deals" : "Open deals you sourced"}</CardTitle>} />
            <ul className="divide-y divide-line-subtle text-sm">
              {d.deals.map((row) => (
                <li key={row.id} className="flex items-center gap-3 px-4 py-1.5">
                  <span className="min-w-0 flex-1 truncate text-fg">{stageLabel(row.label)}</span>
                  <span className="font-medium tabular-nums">{row.deals}</span>
                  <span className="w-12 text-right text-xs text-fg-muted tabular-nums">{row.value ? compactMoney(row.value) : ""}</span>
                  <MomentumBar row={row} />
                </li>
              ))}
              {!d.deals.length ? <li className="px-4 py-3 text-fg-muted">No open deals</li> : null}
            </ul>
          </Card>
        </div>
      </div>
      <p className="text-xs text-fg-muted">
        You hold {formatNumber(d.accounts)} accounts ({formatNumber(d.accounts_parked)} parked, {formatNumber(d.accounts_with_deal)} with an open deal) and {formatNumber(d.people)} people: {formatNumber(d.people_mailable)} can be emailed, {formatNumber(d.people_verified)} verified, {formatNumber(d.people_phone)} with a phone.
      </p>
    </div>
  );
}
