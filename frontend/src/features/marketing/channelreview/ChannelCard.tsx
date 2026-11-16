import { ExternalLink } from "lucide-react";

import { formatDateTime, formatNumber } from "@/shared/lib/format";
import type { ChannelReview } from "./api";

const NOT_YET = "Not available yet";

/** One channel's week: results against target (with when they were read), open findings, what was posted, and the two intelligence-agent lines. */
export function ChannelCard({ channel }: { channel: ChannelReview }) {
  const { backlog, suggestions } = channel;
  return (
    <article aria-label={channel.name} className="rounded-lg border border-line p-3 text-sm">
      <header className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold text-fg">{channel.name}</h3>
        <span className="text-xs text-fg-muted">
          {channel.motion} · {channel.state.replaceAll("_", " ")}
          {channel.overdue_tasks ? ` · ${channel.overdue_tasks} overdue` : ""}
        </span>
      </header>
      <Results channel={channel} />
      <Block title="Open audit findings">
        {channel.findings.length ? (
          <ul className="list-disc pl-5">
            {channel.findings.map((f) => (
              <li key={f.id}>
                {f.title} <span className="text-xs text-fg-muted">({f.severity}{f.flagged ? ", check it" : ""})</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-fg-muted">None open.</p>
        )}
      </Block>
      <Block title="Posted in this period">
        {channel.posted.length ? (
          <ul className="list-disc pl-5">
            {channel.posted.map((p) => (
              <li key={p.id}>
                {p.url && /^https?:\/\//i.test(p.url) ? (
                  <a className="inline-flex items-center gap-1 text-accent underline" href={p.url} target="_blank" rel="noreferrer">
                    {p.title} <ExternalLink aria-hidden className="size-3" />
                  </a>
                ) : (
                  p.title
                )}{" "}
                <span className="text-xs text-fg-muted">{formatDateTime(p.posted_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-fg-muted">Nothing posted.</p>
        )}
      </Block>
      <Block title="Backlog">
        {backlog.available === false ? (
          <p className="text-fg-muted" title={backlog.why}>{NOT_YET}</p>
        ) : (
          <p>
            {backlog.accepted} accepted · {backlog.rejected} rejected{backlog.running_low ? " · running low" : ""}
          </p>
        )}
      </Block>
      <Block title="Intelligence agent: suggested vs accepted">
        {suggestions.available === false ? (
          <p className="text-fg-muted" title={suggestions.why}>{NOT_YET}</p>
        ) : (
          <p>
            {suggestions.suggested} suggested · {suggestions.accepted} accepted
          </p>
        )}
      </Block>
    </article>
  );
}

function Results({ channel }: { channel: ChannelReview }) {
  if (!channel.tiles.length && !channel.result_so_far) return <Block title="Results"><p className="text-fg-muted">No results recorded yet.</p></Block>;
  return (
    <Block title="Results against target">
      {channel.result_so_far ? (
        <p>
          {channel.result_so_far}
          {channel.result_as_of ? <span className="text-xs text-fg-muted"> (as of {formatDateTime(channel.result_as_of)})</span> : null}
        </p>
      ) : null}
      <ul>
        {channel.tiles.map((t) => (
          <li key={t.label}>
            {t.label}: <strong>{t.value === null ? "no value yet" : formatNumber(t.value)}</strong>
            {t.target !== null ? ` of ${formatNumber(t.target)}` : ""}
            {t.percent !== null ? ` (${t.percent}%)` : ""}
            {t.as_of ? <span className="text-xs text-fg-muted"> as of {formatDateTime(t.as_of)}</span> : null}
          </li>
        ))}
      </ul>
    </Block>
  );
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-2">
      <h4 className="text-xs font-medium uppercase tracking-wide text-fg-muted">{title}</h4>
      {children}
    </section>
  );
}
