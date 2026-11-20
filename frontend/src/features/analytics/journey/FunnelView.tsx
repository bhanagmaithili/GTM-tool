import { keepPreviousData } from "@tanstack/react-query";
import { ArrowRight, CircleAlert, Route, Users } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { StillLoading } from "../StillLoading";
import { answeredParts } from "../answered";

import { useGetAnalyticsFunnel } from "@/shared/api/generated/analytics/analytics";
import type { Attention, RepFunnel } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, ErrorState } from "@/shared/ui";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";
import { FunnelRows } from "./FunnelRows";
import { drillLink, drillLinkFor } from "./drillFilter";
import { NumberTable, type Column } from "./NumberTable";

const TONES = { bad: "text-danger", warn: "text-warning", default: "text-fg-muted" };

function Needs({ items }: { items: Attention[] }) {
  return (
    <Card className="min-w-0">
      <CardHeader title={<CardTitle icon={<CircleAlert aria-hidden className="size-4 text-fg-muted" />}>Sitting with someone</CardTitle>} />
      <ul className="divide-y divide-line-subtle">
        {items.map((item) => (
          <li key={item.key}>
            <Link to={item.to} className="flex items-start gap-2.5 px-4 py-2.5 text-sm transition-colors hover:bg-surface-raised">
              <CircleAlert aria-hidden className={cn("mt-0.5 size-3.5 shrink-0", TONES[item.tone])} />
              <span className="min-w-0 flex-1 text-fg">{item.text}</span>
              <span className="shrink-0 text-xs text-fg-muted">{item.who}</span>
              <ArrowRight aria-hidden className="mt-0.5 size-3.5 shrink-0 text-fg-subtle" />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function repColumns(open: (row: RepFunnel, key: string, count: number) => void): Column<RepFunnel>[] {
  return [
    { key: "reached", label: "People reached", hint: "Different people this person reached with a call, an email, LinkedIn or any other touch: the Activity tab's People reached. Two reps can reach the same person, so these don't add up to the team's people.", value: (r) => r.reached, open: (r) => open(r, "people_reached", r.reached) },
    { key: "responded", label: "People responded", hint: "Different people who answered them (a connected call, an email back, a LinkedIn reply): the Activity tab's Responded, the same people.", value: (r) => r.responded, open: (r) => open(r, "people_responded", r.responded) },
    { key: "meeting", label: "Booked", hint: "Deals reaching Demo scheduled in the period, sourced by SDRs or owned by AEs, each once.", value: (r) => r.meeting, open: (r) => open(r, "meeting", r.meeting) },
    { key: "demo", label: "Demo held", value: (r) => r.demo_done, open: (r) => open(r, "demo_done", r.demo_done) },
    { key: "qualified", label: "Qualified", value: (r) => r.qualified, open: (r) => open(r, "qualified", r.qualified) },
    { key: "won", label: "Won", value: (r) => r.won, open: (r) => open(r, "won", r.won) },
  ];
}

/** The manager's home: one line from sourcing to won, what's sitting with whom, and who's moving what. */
export function FunnelView({ scope }: { scope: AnalyticsScope }) {
  const funnel = useGetAnalyticsFunnel(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  const navigate = useNavigate();
  if (funnel.isLoading) return <StillLoading onRetry={() => void funnel.refetch()} />;
  if (funnel.error || !funnel.data) return <ErrorState title="Couldn't load the funnel" />;
  const { steps, attention, by_rep: byRep, people } = funnel.data;
  // The team lists only exist for the whole team: with a person or a geography chosen the numbers are theirs and stay plain.
  const whole = scope.reps.length === 0 && scope.geo.length === 0;
  const link = (key: string, count: number) => (whole ? drillLink(key, scope, count) : undefined);
  const peopleNum = (key: string, count: number) => {
    const to = link(key, count);
    return to ? <Link to={to} className="underline">{formatNumber(count)}</Link> : formatNumber(count);
  };
  const openRep = (row: RepFunnel, key: string, count: number) => {
    const to = drillLinkFor(key, row.id, scope, count);
    if (to) navigate(to);
  };
  return (
    <div data-tour="analytics-funnel" className={cn("flex flex-col gap-5 transition-opacity", funnel.isPlaceholderData && "opacity-60")}>
      <Card className="min-w-0">
        <CardHeader
          className="h-auto min-h-10 flex-wrap gap-y-1 py-1.5"
          title={
            <CardTitle
              icon={<Route aria-hidden className="size-4 text-fg-muted" />}
              hint="Each row counts ACCOUNTS, once each, that passed that step in the period (the line on the right counts PEOPLE, and By person counts people for Reached and Responded and deals for the rest). Click a number for its list. They're different accounts from row to row: it shows flow, and the Conversion view under Deals follows one group over time."
            >
              From sourcing to won · {scopeLabel(scope)}
            </CardTitle>
          }
          actions={
            <span className="text-xs text-fg-muted">
              {peopleNum("team_people_reached", people.reached)} <span title="Different people, each once: not accounts, so not comparable to the step rows below.">people</span> reached · {peopleNum("team_people_responded", people.responded)} answered: {peopleNum("team_people_positive", people.positive)} positive, {peopleNum("team_people_negative", people.negative)} negative, {answeredParts(people.responded, people.positive, people.negative).other} other
            </span>
          }
        />
        <div className="pb-2">
          <FunnelRows steps={steps} scope={whole ? scope : undefined} />
        </div>
      </Card>
      <div className={cn("grid gap-5", attention.length ? "xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]" : "")}>
        {attention.length ? <Needs items={attention} /> : null}
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Users aria-hidden className="size-4 text-fg-muted" />}>By person</CardTitle>} />
          <NumberTable rows={byRep} columns={repColumns(openRep)} rowKey={(r) => r.id} first={{ label: "Person", value: (r) => r.name }} />
        </Card>
      </div>
    </div>
  );
}
