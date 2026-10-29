import { useMutation } from "@tanstack/react-query";
import { Activity, ExternalLink, Handshake, Newspaper, RefreshCw, ThumbsDown, ThumbsUp } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetAccountResearch, useGetAccountSignals } from "@/shared/api/generated/accounts/accounts";
import type { RecotapIntent } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { refreshNews } from "@/shared/api/legacyAccounts";
import { formatDate, formatRelative, humanize } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, Skeleton, Tag, Tooltip, toast } from "@/shared/ui";
import { INTENT_LABELS, intentColor } from "./labels";

const SOURCES: [keyof RecotapIntent, string][] = [
  ["website", "Website"],
  ["g2", "G2"],
  ["bombora", "Bombora"],
  ["advertising", "Ads"],
];
const NEWS_KIND: Record<string, string> = { funding: "Funding", pr: "Press", news: "News", jobs: "Hiring" };

function webUrl(value: string | null | undefined) {
  return value && /^https?:\/\//i.test(value) ? value : null;
}

function Intent({ intent }: { intent: RecotapIntent }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium text-fg">Recotap</span>
        {intent.engagement ? (
          <Tag color={intentColor(intent.engagement)}>
            {INTENT_LABELS[intent.engagement]} intent · {intent.score}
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

/** Why the account might be ready now: Recotap intent, what the earlier research found, the news, and warm paths in. Once the
 * account has cited research, its buying signals live there, each with its source. */
export function AccountSignals({ account }: { account: { id: string; name: string } }) {
  const signals = useGetAccountSignals(account.id);
  const cited = Boolean(useGetAccountResearch(account.id).data?.brief);
  const news = useMutation({
    mutationFn: () => refreshNews(account.id),
    onSuccess: (result) => {
      void signals.refetch();
      toast.success(result.signals_created ? `${result.signals_created} new item${result.signals_created === 1 ? "" : "s"} found` : "No new news");
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't check the news"),
  });
  const s = signals.data;
  if (signals.isLoading) return <Skeleton className="h-40" />;
  if (!s) return null;
  const research = cited ? null : s.research;
  const empty = !s.recotap && !research && !s.news.length && !s.warm_intros.length;

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex items-center gap-2">
            <Activity aria-hidden className="size-4 text-fg-muted" /> Buying signals
          </span>
        }
        actions={
          <Tooltip content="Google News, free">
            <Button size="sm" variant="ghost" loading={news.isPending} onClick={() => news.mutate()}>
              <RefreshCw /> Check news
            </Button>
          </Tooltip>
        }
      />
      <CardBody className="flex flex-col gap-4">
        {empty ? <p className="text-sm text-fg-muted">No signals yet. Check the news, or research the account with AI to find hiring, funding and leadership moves.</p> : null}
        {s.recotap ? <Intent intent={s.recotap} /> : null}

        {research && (research.positive.length || research.negative.length) ? (
          <section className="flex flex-col gap-1.5 text-sm">
            <p className="font-medium text-fg">
              From the research{research.classification ? <span className="font-normal text-fg-muted"> · {research.classification}</span> : null}
            </p>
            <ul className="flex flex-col gap-1">
              {research.positive.map((item) => (
                <li key={`p-${item.label}`} className="flex items-start gap-2">
                  <ThumbsUp aria-hidden className="mt-0.5 size-3.5 shrink-0 text-success" />
                  <span>
                    <span className="text-fg-muted">{item.label}: </span>
                    {item.detail}
                  </span>
                </li>
              ))}
              {research.negative.map((item) => (
                <li key={`n-${item.label}`} className="flex items-start gap-2">
                  <ThumbsDown aria-hidden className="mt-0.5 size-3.5 shrink-0 text-danger" />
                  <span>
                    <span className="text-fg-muted">{item.label}: </span>
                    {item.detail}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {s.warm_intros.length ? (
          <section className="flex flex-col gap-1.5 text-sm">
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

        {s.news.length ? (
          <section className="flex flex-col gap-1.5 text-sm">
            <p className="inline-flex items-center gap-1.5 font-medium text-fg">
              <Newspaper aria-hidden className="size-4 text-fg-muted" /> In the news
            </p>
            <ul className="flex flex-col gap-1.5">
              {s.news.map((item) => {
                const url = webUrl(item.url);
                return (
                  <li key={item.id} className="flex items-start gap-2">
                    <Tag color={item.kind === "funding" ? "green" : "gray"}>{NEWS_KIND[item.kind] ?? humanize(item.kind)}</Tag>
                    <span className="min-w-0">
                      {url ? (
                        <a href={url} target="_blank" rel="noreferrer" className="text-fg hover:underline">
                          {item.title} <ExternalLink aria-hidden className="inline size-3" />
                        </a>
                      ) : (
                        <span className="text-fg">{item.title}</span>
                      )}
                      <span className="ml-1.5 text-xs text-fg-subtle">{formatDate(item.published_at)}</span>
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null}
      </CardBody>
    </Card>
  );
}
