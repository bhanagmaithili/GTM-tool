import { keepPreviousData } from "@tanstack/react-query";
import { Bot, Contact, MessageCircle, Users } from "lucide-react";

import { useGetAnalyticsProspecting } from "@/shared/api/generated/analytics/analytics";
import type { PeopleRow } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { BarList } from "../charts/BarList";
import { StatTile } from "../charts/StatTile";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";
import { NumberTable, type Column } from "./NumberTable";
import { share } from "./share";

const OUTCOMES: Record<string, string> = { no_reply: "No reply", none: "Never contacted", replied_positive: "Replied, positive", replied_negative: "Replied, negative", bounced: "Bounced", out_of_office: "Out of office", opted_out: "Opted out" };

const COLUMNS: Column<PeopleRow>[] = [
  { key: "n", label: "People", value: (r) => r.n },
  { key: "waiting", label: "Waiting for review", hint: "From the Prospecting agent, not yet accepted by a person.", value: (r) => r.waiting, alert: (r) => r.waiting >= 100 },
  { key: "mailable", label: "Can email", hint: "Has an address and isn't marked do not contact.", value: (r) => r.mailable },
  { key: "verified", label: "Verified", hint: "The address was checked and is good.", value: (r) => r.verified, sub: (r) => share(r.verified, r.mailable, "of emails") },
  { key: "phone", label: "Phone", value: (r) => r.phone },
  { key: "li", label: "LinkedIn", value: (r) => r.li },
  { key: "role", label: "Buying role", value: (r) => r.w_role },
  { key: "touched", label: "Ever touched", value: (r) => r.touched, sub: (r) => share(r.touched, r.n, "of people") },
  { key: "pos", label: "Positive", hint: "Their latest outcome from history reads positive.", value: (r) => r.pos },
];

/** Whether the people behind the accounts are there, reachable and reviewed, and what finding them cost. */
export function ProspectingView({ scope }: { scope: AnalyticsScope }) {
  const prospecting = useGetAnalyticsProspecting(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  if (prospecting.isLoading) return <Skeleton className="h-96" />;
  if (prospecting.error || !prospecting.data) return <ErrorState title="Couldn't load prospecting" />;
  const { total, outcome, sdrs, aes, agent } = prospecting.data;
  const coverage = [
    { key: "email", label: "Has an email", value: total.w_email },
    { key: "verified", label: "Email verified", value: total.verified },
    { key: "phone", label: "Has a phone", value: total.phone },
    { key: "li", label: "Has LinkedIn", value: total.li },
    { key: "title", label: "Has a title", value: total.title },
    { key: "role", label: "Has a buying role", value: total.w_role },
  ].map((row) => ({ ...row, display: formatNumber(row.value), secondary: share(row.value, total.n, ""), hint: `${formatNumber(row.value)} of ${formatNumber(total.n)} people` }));
  const facts: [string, number][] = [
    ["Accounts finished", agent.done],
    ["Still planned", agent.planned],
    ["Older, waiting for a decision", agent.older],
    ["Left out by rule", agent.skipped],
    ["Runs finished", agent.runs_ok],
    ["Runs with no result", agent.runs_no_result],
    ["MoltSets records used", agent.moltsets],
    ["Exa searches used", agent.exa],
  ];
  return (
    <div data-tour="analytics-prospecting" className="flex flex-col gap-5">
      <p className="text-xs text-fg-muted">As of now. The period above doesn't change these; Team, Reps and Geography do.</p>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="People" value={formatNumber(total.n)} detail={`${formatNumber(total.ready)} ready · ${formatNumber(total.by_agent)} from the agent`} />
        <StatTile label="Waiting for review" value={formatNumber(total.waiting)} tone={total.waiting ? "warn" : "default"} detail="Can't be worked until accepted" />
        <StatTile label="Email verified" value={formatNumber(total.verified)} detail={`${formatNumber(total.unknown)} unknown · ${formatNumber(total.bounced)} bounced`} />
        <StatTile label="Held back" value={formatNumber(total.dnc + total.cooldown)} detail={`${formatNumber(total.dnc)} do not contact · ${formatNumber(total.cooldown)} cooling off`} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Contact aria-hidden className="size-4 text-fg-muted" />}>What we hold</CardTitle>} />
          <CardBody className="px-2 py-2">
            <BarList rows={coverage} />
          </CardBody>
        </Card>
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<MessageCircle aria-hidden className="size-4 text-fg-muted" />} hint="Each person's latest outcome across all the history the migration brought in.">How they've answered so far</CardTitle>} />
          <CardBody className="px-2 py-2">
            <BarList rows={outcome.map((row) => ({ key: row.key, label: OUTCOMES[row.key] ?? row.key, value: row.n, display: formatNumber(row.n) }))} />
          </CardBody>
        </Card>
      </div>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<Bot aria-hidden className="size-4 text-fg-muted" />} hint="From the runs' own reports. Started on 1 Nov.">Prospecting agent</CardTitle>} />
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 px-4 py-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          {facts.map(([label, value]) => (
            <div key={label} className="flex items-center justify-between gap-3">
              <dt className="text-fg-muted">{label}</dt>
              <dd className="font-medium text-fg tabular-nums">{formatNumber(value)}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<Users aria-hidden className="size-4 text-fg-muted" />}>By SDR</CardTitle>} />
        <NumberTable rows={sdrs} columns={COLUMNS} rowKey={(r) => r.id} first={{ label: "SDR on the person", value: (r) => r.name }} />
      </Card>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<Users aria-hidden className="size-4 text-fg-muted" />}>By AE</CardTitle>} />
        <NumberTable rows={aes} columns={COLUMNS} rowKey={(r) => r.id} first={{ label: "AE on the person", value: (r) => r.name }} />
      </Card>
    </div>
  );
}
