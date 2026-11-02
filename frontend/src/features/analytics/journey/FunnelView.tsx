import { keepPreviousData } from "@tanstack/react-query";
import { ArrowRight, CircleAlert, Route, Users } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetAnalyticsFunnel } from "@/shared/api/generated/analytics/analytics";
import type { Attention, RepFunnel } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { scopeLabel, v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";
import { FunnelRows } from "./FunnelRows";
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

const REP_COLUMNS: Column<RepFunnel>[] = [
  { key: "reached", label: "Reached", hint: "Accounts this person called, emailed or logged a LinkedIn touch on.", value: (r) => r.reached },
  { key: "responded", label: "Responded", hint: "Accounts where a call they made connected or an email came back to them.", value: (r) => r.responded },
  { key: "meeting", label: "Booked", hint: "Accounts reaching Demo scheduled for the first time, on deals they sourced (SDRs) or own (AEs).", value: (r) => r.meeting },
  { key: "demo", label: "Demo held", value: (r) => r.demo_done },
  { key: "qualified", label: "Qualified", value: (r) => r.qualified },
  { key: "won", label: "Won", value: (r) => r.won },
];

/** The manager's home: one line from sourcing to won, what's sitting with whom, and who's moving what. */
export function FunnelView({ scope }: { scope: AnalyticsScope }) {
  const funnel = useGetAnalyticsFunnel(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  if (funnel.isLoading) return <Skeleton className="h-96" />;
  if (funnel.error || !funnel.data) return <ErrorState title="Couldn't load the funnel" />;
  const { steps, attention, by_rep: byRep, people } = funnel.data;
  return (
    <div data-tour="analytics-funnel" className={cn("flex flex-col gap-5 transition-opacity", funnel.isPlaceholderData && "opacity-60")}>
      <Card className="min-w-0">
        <CardHeader
          className="h-auto min-h-10 flex-wrap gap-y-1 py-1.5"
          title={
            <CardTitle
              icon={<Route aria-hidden className="size-4 text-fg-muted" />}
              hint="Each row counts accounts, once each, that passed that step in the period. They're different accounts from row to row: it shows flow, and the Conversion view under Deals follows one group over time."
            >
              From sourcing to won · {scopeLabel(scope)}
            </CardTitle>
          }
          actions={
            <span className="text-xs text-fg-muted">
              {formatNumber(people.reached)} people reached · {formatNumber(people.responded)} responded · {formatNumber(people.positive)} positive · {formatNumber(people.negative)} negative
            </span>
          }
        />
        <div className="pb-2">
          <FunnelRows steps={steps} />
        </div>
      </Card>
      <div className={cn("grid gap-5", attention.length ? "xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]" : "")}>
        {attention.length ? <Needs items={attention} /> : null}
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Users aria-hidden className="size-4 text-fg-muted" />}>By person</CardTitle>} />
          <NumberTable rows={byRep} columns={REP_COLUMNS} rowKey={(r) => r.id} first={{ label: "Person", value: (r) => r.name }} />
        </Card>
      </div>
    </div>
  );
}
