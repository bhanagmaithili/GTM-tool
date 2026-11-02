import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import { useGetProspectIntel } from "@/shared/api/generated/prospects/prospects";
import type { IntelResearch, ProspectDetail } from "@/shared/api/generated/model";
import { formatDate, formatRelative, humanize } from "@/shared/lib/format";
import { Skeleton, Tooltip } from "@/shared/ui";

const SHORT = 7 * 86_400_000;
const DEALS_SHOWN = 2;
const SIGNALS_SHOWN = 2;
const EVENTS_SHOWN = 1;

const shortDate = (at: string) => new Date(at).toLocaleDateString(undefined, { day: "numeric", month: "short" });

function checked(at: string | null | undefined, now: Date): string | null {
  if (!at) return null;
  return now.getTime() - new Date(at).getTime() < SHORT ? `checked ${formatRelative(at, now)}` : `checked ${shortDate(at)}`;
}

function ResearchText({ label, text }: { label: string; text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <dt className="text-xs text-fg-subtle">{label}</dt>
      <dd className="text-fg">
        <button type="button" onClick={() => setOpen(!open)} className={open ? "whitespace-pre-line text-left" : "line-clamp-2 text-left"}>
          {text}
        </button>
      </dd>
    </div>
  );
}

/** What the Sourcing Qualifier said about the account: its verdict, then the summary and why, two lines each until opened. */
function Research({ research: r, showSignals }: { research: IntelResearch; showSignals: boolean }) {
  const facts = [r.verdict, r.tier ? `Tier ${r.tier}` : null, r.icp_fit !== null ? `Fit ${r.icp_fit}/10` : null, r.intent !== null ? `Intent ${r.intent}/10` : null, r.motion, r.lead_package, r.researched_at ? `researched ${shortDate(r.researched_at)}` : null].filter(Boolean).join(" · ");
  const parts = [
    { label: "Summary", text: r.reason?.trim() },
    { label: "Why they fit", text: r.icp_why?.trim() },
    { label: "Why now", text: r.intent_why?.trim() },
  ].flatMap((part) => (part.text ? [{ label: part.label, text: part.text }] : []));
  return (
    <li className="flex flex-col gap-1.5">
      <span className="text-fg-muted">Sourcing{facts ? `: ${facts}` : ""}</span>
      {parts.length ? (
        <dl className="flex flex-col gap-1.5">
          {parts.map((part) => (
            <ResearchText key={part.label} label={part.label} text={part.text} />
          ))}
        </dl>
      ) : null}
      {showSignals && r.signals.length ? (
        <ul className="list-disc space-y-1 pl-5 marker:text-fg-subtle">
          {r.signals.map((signal) => (
            <li key={signal} className="break-words">
              {signal}
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

/** The account as the agents see it: the latest few, what Sourcing said, and the rest a click away. */
export function AccountGlance({ prospect: p, now }: { prospect: ProspectDetail; now: Date }) {
  const intel = useGetProspectIntel(p.id, { query: { staleTime: 60_000 } });
  const [all, setAll] = useState(false);
  if (intel.isLoading) return <Skeleton className="h-20" />;
  const i = intel.data;
  if (!p.account) return null;
  const first = p.first_name || p.name.split(" ")[0];
  const allSignals = [...(i?.signals ?? [])].sort((a, b) => Number(b.about_them) - Number(a.about_them));
  const score = i?.intent?.score ?? null;
  const alert = i?.intent?.alert ?? null;
  const empty = !i || (!i.research && score === null && !alert && !allSignals.length && !i.events.length && !i.deals.length);
  const hidden = i ? Math.max(i.deals.length - DEALS_SHOWN, 0) + Math.max(allSignals.length - SIGNALS_SHOWN, 0) + Math.max(i.events.length - EVENTS_SHOWN, 0) + (i.research?.signals.length ?? 0) : 0;
  return (
    <section data-tour="prospect-account" className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">At {p.account.name}</h2>
        <Link to={`/accounts/${p.account.id}`} className="text-xs font-medium text-accent hover:underline">
          Open account →
        </Link>
      </div>
      {empty ? (
        <p className="text-sm text-fg-subtle">The agents haven't looked at {p.account.name} yet.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-sm text-fg">
          {(all ? i.deals : i.deals.slice(0, DEALS_SHOWN)).map((deal) => (
            <li key={deal.id} className="min-w-0 truncate">
              <Link to={`/deals/${deal.id}`} className="font-medium hover:underline">
                {deal.name}
              </Link>
              <span className="text-fg-muted">
                {" "}
                · {deal.stage}
                {deal.on_deal ? ` · ${first} is on this deal` : ""}
              </span>
            </li>
          ))}
          {score !== null || alert ? (
            <li className="flex items-start gap-1.5">
              <ZippyMark className="mt-0.5 size-3.5 shrink-0" />
              <Tooltip content={[score !== null ? `Intent ${score}/10` : "Intent not scored", i.intent?.trend ? humanize(i.intent.trend).toLowerCase() : null, i.intent?.segment ? humanize(i.intent.segment).toLowerCase() : null].filter(Boolean).join(", ")}>
                <span className="min-w-0">
                  <span className="font-medium">{score === null ? "Intent not scored" : score >= 6 ? "High intent" : "Low intent"}</span>
                  {alert ? <span className="text-fg-muted"> · {alert}</span> : null}
                  {checked(i.intent?.checked_at, now) ? <span className="text-xs text-fg-subtle"> · {checked(i.intent?.checked_at, now)}</span> : null}
                </span>
              </Tooltip>
            </li>
          ) : null}
          {(all ? allSignals : allSignals.slice(0, SIGNALS_SHOWN)).map((signal, index) => (
            <li key={`${signal.seen_at}-${index}`} className="flex items-start gap-1.5">
              <ZippyMark className="mt-0.5 size-3.5 shrink-0" />
              <span className="min-w-0">
                {signal.about_them ? <span className="font-medium">About {first}: </span> : null}
                {signal.url ? (
                  <a href={signal.url} target="_blank" rel="noreferrer" className="hover:underline">
                    {signal.detail ?? "Open"} <ExternalLink aria-hidden className="inline size-3" />
                  </a>
                ) : (
                  signal.detail
                )}
                <span className="text-xs text-fg-subtle"> · {signal.date || formatDate(signal.seen_at)}</span>
              </span>
            </li>
          ))}
          {i.research ? <Research research={i.research} showSignals={all} /> : null}
          {(all ? i.events : i.events.slice(0, EVENTS_SHOWN)).map((event) => (
            <li key={`${event.name}-${event.edition_year}`} className="text-fg-muted">
              {[event.name, event.edition_year, event.role ? humanize(event.role) : null].filter(Boolean).join(" · ")}
            </li>
          ))}
          {hidden ? (
            <li>
              <button type="button" aria-expanded={all} onClick={() => setAll(!all)} className="text-xs font-medium text-accent hover:underline">
                {all ? "Show fewer" : `Show ${hidden} more`}
              </button>
            </li>
          ) : null}
        </ul>
      )}
    </section>
  );
}
