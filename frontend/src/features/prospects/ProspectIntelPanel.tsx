import { ExternalLink } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetProspectIntel } from "@/shared/api/generated/prospects/prospects";
import type { IntelResearch, IntelSignal } from "@/shared/api/generated/model";
import { formatDate, formatRelative, humanize } from "@/shared/lib/format";
import { Skeleton, Tag } from "@/shared/ui";
import { OverviewSection } from "./OverviewSection";

function Research({ research: r }: { research: IntelResearch }) {
  const parts = [
    { label: "Why they fit", text: r.icp_why },
    { label: "Why now", text: r.intent_why },
    { label: "Summary", text: r.reason },
  ].filter((part) => part.text?.trim());
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-surface-raised px-3.5 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-1.5">
        {r.verdict ? <Tag color="blue">{r.verdict}</Tag> : null}
        {r.tier ? <Tag>Tier {r.tier}</Tag> : null}
        {r.icp_fit !== null ? <Tag>Fit {r.icp_fit}/10</Tag> : null}
        {r.intent !== null ? <Tag>Intent {r.intent}/10</Tag> : null}
        {r.motion ? <Tag>{r.motion}</Tag> : null}
        {r.lead_package ? <Tag>{r.lead_package}</Tag> : null}
      </div>
      {parts.length ? (
        <dl className="flex flex-col gap-2">
          {parts.map((part) => (
            <div key={part.label}>
              <dt className="text-xs text-fg-muted">{part.label}</dt>
              <dd className="whitespace-pre-line text-fg">{part.text}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {r.signals.length ? (
        <ul className="list-disc space-y-1 pl-5 text-fg marker:text-fg-subtle">
          {r.signals.map((signal) => (
            <li key={signal} className="break-words">
              {signal}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="text-xs text-fg-subtle">From the Sourcing Qualifier{r.researched_at ? ` · ${formatDate(r.researched_at)}` : ""}</p>
    </div>
  );
}

function Signal({ signal: s }: { signal: IntelSignal }) {
  return (
    <li className="flex flex-col gap-0.5">
      <span className="flex flex-wrap items-center gap-1.5">
        {s.about_them ? <Tag color="purple">About them</Tag> : null}
        {s.type ? <Tag color={s.polarity === "negative" ? "red" : undefined}>{humanize(s.type)}</Tag> : null}
        <span className="text-xs text-fg-subtle">{s.date || formatDate(s.seen_at)}</span>
      </span>
      {s.url ? (
        <a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-start gap-1 text-fg hover:underline">
          {s.detail ?? "Open"} <ExternalLink aria-hidden className="mt-1 size-3 shrink-0" />
        </a>
      ) : (
        <span className="text-fg">{s.detail}</span>
      )}
    </li>
  );
}

/** The account as the agents see it: live deals, the Sourcing Qualifier's research, the Intent agent's check, and recent signals. */
export function ProspectIntelPanel({ prospectId, now }: { prospectId: string; now: Date }) {
  const intel = useGetProspectIntel(prospectId, { query: { staleTime: 60_000 } });
  if (intel.isLoading) return <Skeleton className="h-20" />;
  const i = intel.data;
  const empty = !i || (!i.research && !i.intent && !i.signals.length && !i.events.length && !i.deals.length);
  return (
    <OverviewSection title="About the account">
      {empty ? (
        <p className="text-sm text-fg-subtle">The agents haven't looked at this account yet. Their research and intent signals show up here when they do.</p>
      ) : (
        <div className="flex flex-col gap-3 text-sm">
          {i.deals.length ? (
            <ul className="flex flex-col gap-1">
              {i.deals.map((deal) => (
                <li key={deal.id} className="flex flex-wrap items-center gap-1.5">
                  <span className="text-fg-muted">Open deal</span>
                  <Link to={`/deals/${deal.id}`} className="font-medium text-accent hover:underline">
                    {deal.name}
                  </Link>
                  <Tag>{deal.stage}</Tag>
                  {deal.on_deal ? <Tag color="green">On this deal</Tag> : null}
                </li>
              ))}
            </ul>
          ) : null}
          {i.research ? <Research research={i.research} /> : null}
          {i.intent ? (
            <div className="rounded-lg border border-line px-3.5 py-2.5">
              <p className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-fg">Intent {i.intent.score !== null ? `${i.intent.score}/10` : "not scored"}</span>
                {i.intent.trend ? <Tag>{humanize(i.intent.trend)}</Tag> : null}
                <Tag>{humanize(i.intent.segment)}</Tag>
                {i.intent.checked_at ? <span className="text-xs text-fg-subtle">Checked {formatRelative(i.intent.checked_at, now)}</span> : null}
              </p>
              {i.intent.alert ? <p className="mt-1 text-fg">{i.intent.alert}</p> : null}
            </div>
          ) : null}
          {i.signals.length ? (
            <ul className="flex flex-col gap-2">
              {i.signals.map((signal, index) => (
                <Signal key={`${signal.seen_at}-${index}`} signal={signal} />
              ))}
            </ul>
          ) : null}
          {i.events.length ? (
            <ul className="flex flex-col gap-1">
              {i.events.map((event) => (
                <li key={`${event.name}-${event.edition_year}`} className="flex flex-wrap items-center gap-1.5">
                  <Tag color="purple">Event</Tag>
                  <span className="text-fg">
                    {[event.name, event.edition_year, event.role ? humanize(event.role) : null].filter(Boolean).join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      )}
    </OverviewSection>
  );
}
