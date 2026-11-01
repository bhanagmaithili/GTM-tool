import { Activity, ExternalLink, Handshake, Radar, TrendingDown, TrendingUp } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetAccountSignals } from "@/shared/api/generated/accounts/accounts";
import type { AgentIntent, RecotapIntent } from "@/shared/api/generated/model";
import { formatRelative, humanize } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Skeleton, Tag, Tooltip } from "@/shared/ui";
import { INTENT_LABELS, agentIntentColor, intentColor } from "./labels";

const SOURCES: [keyof RecotapIntent, string][] = [
  ["website", "Website"],
  ["g2", "G2"],
  ["bombora", "Bombora"],
  ["advertising", "Ads"],
];
const SIGNAL_SOURCE: Record<string, string> = {
  intent_agent: "Intent 1",
  salesnav: "Sales Navigator",
  signado: "Signado",
  recotap: "Recotap",
  crm_engagement: "CRM",
  job_board: "Job board",
  news_feed: "News",
  events: "Events",
};

function webUrl(value: string | null | undefined) {
  return value && /^https?:\/\//i.test(value) ? value : null;
}

/** Intent 1's read: its score, the alert still open, and the signals behind them, each with its source. */
function AgentRead({ intent }: { intent: AgentIntent | null }) {
  if (!intent) return <p className="text-sm text-fg-muted">Intent 1 hasn't checked this account yet. "Check intent now" in the account's menu starts a check.</p>;
  return (
    <section className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 font-medium text-fg">
          <Radar aria-hidden className="size-4 text-fg-muted" /> Intent 1
        </span>
        {intent.score !== null ? (
          <Tag color={agentIntentColor(intent.score)}>
            {intent.score}/10{intent.trend ? ` · ${intent.trend}` : ""}
          </Tag>
        ) : null}
        {intent.checked_at ? <span className="text-xs text-fg-subtle">Checked {formatRelative(intent.checked_at)}</span> : null}
      </div>
      {intent.alert ? (
        <div className="rounded-md border border-danger/30 bg-danger/5 px-3 py-2">
          <p className="font-medium break-words text-fg">{intent.alert.title}</p>
          {intent.alert.why_now ? <p className="break-words text-fg-muted">{intent.alert.why_now}</p> : null}
          {intent.alert.next_step ? <p className="break-words text-fg">Next: {intent.alert.next_step}</p> : null}
        </div>
      ) : null}
      {intent.signals.length ? (
        <ul className="flex flex-col gap-1.5">
          {intent.signals.map((signal) => {
            const url = webUrl(signal.url);
            return (
              <li key={signal.id} className="flex items-start gap-2">
                {signal.polarity === "negative" ? (
                  <TrendingDown aria-label="Against" className="mt-0.5 size-4 shrink-0 text-danger" />
                ) : (
                  <TrendingUp aria-label="For" className="mt-0.5 size-4 shrink-0 text-success" />
                )}
                <span className="min-w-0 flex-1 break-words">
                  {signal.detail}
                  <span className="ml-1.5 text-xs text-fg-subtle">
                    {[SIGNAL_SOURCE[signal.source] ?? humanize(signal.source), signal.date].filter(Boolean).join(" · ")}
                  </span>
                  {url ? (
                    <a href={url} target="_blank" rel="noreferrer noopener" aria-label="Open the source" className="ml-1 inline-flex align-middle text-accent hover:underline">
                      <ExternalLink aria-hidden className="size-3" />
                    </a>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}

function Recotap({ intent }: { intent: RecotapIntent }) {
  return (
    <section className="flex flex-col gap-2 border-t border-line-subtle pt-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Tooltip content="One of the inputs Intent 1 reads, not its answer">
          <span className="font-medium text-fg">Recotap</span>
        </Tooltip>
        {intent.engagement ? (
          <Tag color={intentColor(intent.engagement)}>
            {INTENT_LABELS[intent.engagement]} · {intent.score}
          </Tag>
        ) : (
          <Tag>Not scored yet</Tag>
        )}
        {intent.journey_stage ? (
          <Tooltip content={intent.journey_source === "crm" ? `From their deal; Recotap says ${intent.recotap_stage ?? "nothing yet"}` : "Recotap's read of their journey"}>
            <span className="text-fg-muted">
              {intent.journey_stage}
              {intent.journey_source === "crm" ? " (deal)" : ""}
            </span>
          </Tooltip>
        ) : null}
        {intent.sample ? <Tag color="amber">Sample data</Tag> : null}
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-4">
        {SOURCES.map(([key, label]) => {
          const value = intent[key] as number | null;
          return (
            <div key={key}>
              <dt className="text-xs text-fg-muted">{label}</dt>
              <dd className="flex items-center gap-1.5 text-sm text-fg tabular-nums">
                {value ?? "—"}
                {value !== null ? (
                  <svg aria-hidden viewBox="0 0 100 4" preserveAspectRatio="none" className="h-1 flex-1">
                    <rect width="100" height="4" rx="2" className="fill-surface-overlay" />
                    <rect width={Math.min(Math.max(value, 0), 100)} height="4" rx="2" className="fill-accent" />
                  </svg>
                ) : null}
              </dd>
            </div>
          );
        })}
      </dl>
      <p className="text-xs text-fg-subtle">
        {intent.last_activity_at ? `Last activity ${formatRelative(intent.last_activity_at)}` : "No activity recorded"}
        {intent.synced_at ? ` · synced ${formatRelative(intent.synced_at)}` : ""}
      </p>
    </section>
  );
}

/** Why the account might be ready now: Intent 1's read first, the Recotap activity that feeds it, and warm paths in. */
export function AccountSignals({ accountId }: { accountId: string }) {
  const signals = useGetAccountSignals(accountId);
  const s = signals.data;
  if (signals.isLoading) return <Skeleton className="h-40" />;
  if (!s) return null;

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex items-center gap-2">
            <Activity aria-hidden className="size-4 text-fg-muted" /> Buying signals
          </span>
        }
      />
      <CardBody className="flex flex-col gap-3">
        <AgentRead intent={s.intent} />
        {s.recotap ? <Recotap intent={s.recotap} /> : null}

        {s.warm_intros.length ? (
          <section className="flex flex-col gap-1.5 border-t border-line-subtle pt-3 text-sm">
            <p className="inline-flex items-center gap-1.5 font-medium text-fg">
              <Handshake aria-hidden className="size-4 text-fg-muted" /> Warm intros
            </p>
            <ul className="flex flex-col gap-2">
              {s.warm_intros.map((intro) => (
                <li key={intro.id} className="rounded-md bg-surface-raised px-3 py-2">
                  <p>
                    <span className="font-medium text-fg">{intro.through}</span>
                    {intro.through_role ? <span className="text-fg-muted"> ({intro.through_role})</span> : null} →{" "}
                    <Link to={`/prospects/${intro.to.id}`} className="font-medium text-fg hover:underline">
                      {intro.to.name}
                    </Link>
                    {intro.to.title ? <span className="text-fg-muted"> · {intro.to.title}</span> : null}
                    <span className="ml-2 text-xs text-fg-muted">strength {intro.strength}/5</span>
                  </p>
                  {intro.path ? <p className="text-fg-muted">{intro.path}</p> : null}
                  {intro.approach ? <p className="text-fg">Approach: {intro.approach}</p> : null}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </CardBody>
    </Card>
  );
}
