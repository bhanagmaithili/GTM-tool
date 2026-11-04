import { Activity, CalendarDays, Minus, TrendingDown, TrendingUp } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ColumnChart } from "@/features/analytics/charts/ColumnChart";
import type { EngagementDetail, EngagementTouch } from "@/shared/api/generated/model";
import { formatDateTime, formatNumber, formatRelative } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Skeleton, Tag, Tooltip } from "@/shared/ui";
import { stateRules, stateTone } from "./states";

// Our side and theirs in fixed series slots, the same everywhere engagement is drawn.
const SERIES = [
  { key: "rep", label: "Us", color: "var(--color-series-1)" },
  { key: "client", label: "Them", color: "var(--color-series-2)" },
];
const CHANNELS: Record<string, string> = { email: "Email", call: "Calls", meeting: "Meetings", calendar: "Calendar", linkedin: "LinkedIn", whatsapp: "WhatsApp" };
const RECENT_SHOWN = 5;
const PEOPLE_SHOWN = 5;

function weekLabel(start: string): string {
  return new Date(`${start}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function plural(count: number, one: string, many: string): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`;
}

function Momentum({ momentum }: { momentum: EngagementDetail["momentum"] }) {
  if (!momentum) return null;
  const [Icon, label, tone] =
    momentum === "up" ? [TrendingUp, "Picking up", "text-success"] : momentum === "down" ? [TrendingDown, "Less from them", "text-warning"] : [Minus, "Steady", "text-fg-muted"];
  return (
    <Tooltip content="Their touches in the last four weeks against the four before">
      <span className={`inline-flex items-center gap-1 text-xs font-medium ${tone}`}>
        <Icon aria-hidden className="size-3.5" /> {label}
      </span>
    </Tooltip>
  );
}

function LastTouch({ side, touch, none, now }: { side: string; touch: EngagementTouch | null; none: string; now: Date }) {
  return (
    <div className="min-w-0 rounded-lg border border-line px-3.5 py-3 text-sm">
      <p className="text-xs text-fg-muted">{side}</p>
      {touch ? (
        <>
          <p className="mt-1 truncate font-medium text-fg">
            {touch.label}
            {touch.who ? <span className="font-normal text-fg-muted"> · {touch.who}</span> : null}
          </p>
          {touch.detail ? <p className="mt-0.5 line-clamp-2 text-fg-muted">{touch.detail}</p> : null}
          <p className="mt-1 text-xs text-fg-subtle">{formatRelative(touch.at, now)}</p>
        </>
      ) : (
        <p className="mt-1 text-fg-subtle">{none}</p>
      )}
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <Tooltip content={hint}>
      <div className="min-w-0 rounded-lg bg-surface-raised px-3 py-2">
        <p className="text-xs leading-tight text-fg-muted">{label}</p>
        <p className="text-base font-semibold tracking-tight text-fg tabular-nums">{value}</p>
      </div>
    </Tooltip>
  );
}

function Side({ side }: { side: EngagementTouch["side"] }) {
  const series = SERIES[side === "rep" ? 0 : 1];
  return (
    <span className="inline-flex w-12 shrink-0 items-center gap-1.5 text-xs text-fg-muted">
      <svg aria-hidden viewBox="0 0 8 8" className="size-2">
        <circle cx="4" cy="4" r="4" fill={series.color} />
      </svg>
      {series.label}
    </span>
  );
}

interface Props {
  detail: EngagementDetail | undefined;
  loading?: boolean;
  /** A deal or an account has several of their people on it; a prospect is one. */
  scope: "deal" | "account" | "prospect";
  now?: Date;
}

/** How it's going on both sides: the state and why, each side's latest touch, twelve weeks of touches, and the latest ones. */
export function EngagementPanel({ detail, loading, scope, now = new Date() }: Props) {
  const [allRecent, setAllRecent] = useState(false);
  if (loading) return <Skeleton className="h-80" />;
  if (!detail) return null;

  const tone = stateTone(detail.state);
  const rate = detail.response_rate_90d;
  const weeks = detail.weeks.map((week) => ({ week: weekLabel(week.start), rep: week.rep, client: week.client }));
  const quiet = detail.weeks.every((week) => !week.rep && !week.client);
  const recent = allRecent ? detail.recent : detail.recent.slice(0, RECENT_SHOWN);
  const rules = (
    <span className="flex max-w-80 flex-col gap-1">
      {stateRules(detail.thresholds).map((rule) => (
        <span key={rule}>{rule}</span>
      ))}
    </span>
  );

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-2"
        title={
          <span className="inline-flex items-center gap-2">
            <Activity aria-hidden className="size-4 text-fg-muted" /> Engagement
          </span>
        }
        actions={
          <span className="flex items-center gap-3">
            <Momentum momentum={detail.momentum} />
            <Tooltip content={rules}>
              <span>
                <Tag color={tone.color} dot>
                  {detail.label}
                </Tag>
              </span>
            </Tooltip>
          </span>
        }
      />
      <CardBody className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span className="text-fg">{detail.reason}</span>
          {detail.topic ? (
            <Tooltip content="What the latest emails, calls and meetings are about">
              <span>
                <Tag color="purple">About: {detail.topic}</Tag>
              </span>
            </Tooltip>
          ) : null}
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <LastTouch side="Us" touch={detail.last_rep} none="Nothing from us yet" now={now} />
          <LastTouch side="Them" touch={detail.last_client} none="Nothing from them yet" now={now} />
        </div>

        {detail.next_meeting ? (
          <Link to={`/meetings/${detail.next_meeting.id}`} className="inline-flex items-center gap-1.5 self-start text-sm text-fg hover:underline">
            <CalendarDays aria-hidden className="size-4 text-accent" /> Next: {detail.next_meeting.title}, {formatDateTime(detail.next_meeting.at)}
          </Link>
        ) : null}

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="From us · 30 days" value={formatNumber(detail.rep_30d)} hint="Our emails, calls, messages and meetings with them in the last 30 days" />
          <Stat label="From them · 30 days" value={formatNumber(detail.client_30d)} hint="Their emails, calls they picked up, messages and meetings in the last 30 days" />
          <Stat
            label="Response rate · 90 days"
            value={rate === null ? "—" : `${Math.round(rate * 100)}%`}
            hint="Their touches for every one of ours over the last 90 days, at most 100%"
          />
          {scope === "prospect" ? (
            <Stat label="Meetings · 90 days" value={formatNumber(detail.meetings_90d)} hint="Meetings held in the last 90 days; no-shows and cancellations don't count" />
          ) : (
            <Stat
              label="People engaged · 90 days"
              value={formatNumber(detail.people_engaged_90d)}
              hint={`Their people who emailed, picked up, messaged or met us in the last 90 days · ${plural(detail.meetings_90d, "meeting", "meetings")} held`}
            />
          )}
        </div>

        <section>
          <h3 className="mb-1.5 text-xs font-medium text-fg-muted">Touches each week, last 12 weeks</h3>
          {quiet ? <p className="text-sm text-fg-subtle">No touches on either side in 12 weeks.</p> : <ColumnChart data={weeks} xKey="week" series={SERIES} height={150} />}
        </section>

        {detail.channels.length ? (
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-fg-muted">By channel, last 90 days</h3>
            <ul className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
              {detail.channels.map((channel) => (
                <li key={channel.channel} className="flex items-baseline justify-between gap-3">
                  <span className="text-fg">{CHANNELS[channel.channel] ?? channel.channel}</span>
                  <span className="text-fg-muted tabular-nums">
                    {formatNumber(channel.rep)} from us · {formatNumber(channel.client)} from them
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {scope === "deal" && detail.people.length ? (
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-fg-muted">Who's engaging, last 90 days</h3>
            <ul className="flex flex-col gap-1.5 text-sm">
              {detail.people.slice(0, PEOPLE_SHOWN).map((person) => (
                <li key={person.id} className="flex min-w-0 items-baseline gap-2">
                  <Link to={`/prospects/${person.id}`} className="min-w-0 truncate font-medium text-fg hover:underline">
                    {person.name}
                    {person.title ? <span className="font-normal text-fg-muted"> · {person.title}</span> : null}
                  </Link>
                  <span className={person.responses ? "ml-auto shrink-0 text-xs text-fg-muted tabular-nums" : "ml-auto shrink-0 text-xs text-warning tabular-nums"}>
                    {formatNumber(person.rep_touches)} from us · {formatNumber(person.responses)} from them
                    {person.last_response_at ? ` · last ${formatRelative(person.last_response_at, now)}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {detail.recent.length ? (
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-fg-muted">Latest touches</h3>
            <ul className="flex flex-col divide-y divide-line-subtle text-sm">
              {recent.map((touch, index) => (
                <li key={`${touch.at}-${touch.side}-${index}`} className="flex min-w-0 items-start gap-2 py-1.5 first:pt-0">
                  <Side side={touch.side} />
                  <span className="min-w-0 flex-1">
                    <span className="text-fg">{touch.label}</span>
                    {touch.who ? <span className="text-fg-muted"> · {touch.who}</span> : null}
                    {touch.detail ? <span className="block truncate text-fg-muted">{touch.detail}</span> : null}
                  </span>
                  <span className="shrink-0 text-xs whitespace-nowrap text-fg-subtle">{formatRelative(touch.at, now)}</span>
                </li>
              ))}
            </ul>
            {detail.recent.length > RECENT_SHOWN ? (
              <button type="button" className="mt-1 text-xs font-medium text-accent hover:underline" onClick={() => setAllRecent(!allRecent)}>
                {allRecent ? "Show fewer" : `Show all ${detail.recent.length}`}
              </button>
            ) : null}
          </section>
        ) : null}
      </CardBody>
    </Card>
  );
}
