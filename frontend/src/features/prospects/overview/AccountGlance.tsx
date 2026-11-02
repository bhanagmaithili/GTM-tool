import { ExternalLink } from "lucide-react";
import { Link } from "react-router-dom";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import { useGetProspectIntel } from "@/shared/api/generated/prospects/prospects";
import type { ProspectDetail } from "@/shared/api/generated/model";
import { formatDate, formatRelative, humanize } from "@/shared/lib/format";
import { Skeleton, Tooltip } from "@/shared/ui";

const SHORT = 7 * 86_400_000;

function checked(at: string | null | undefined, now: Date): string | null {
  if (!at) return null;
  return now.getTime() - new Date(at).getTime() < SHORT ? `checked ${formatRelative(at, now)}` : `checked ${new Date(at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}`;
}

/** The account as the agents see it, in four lines at most. The full research lives on the account. */
export function AccountGlance({ prospect: p, now }: { prospect: ProspectDetail; now: Date }) {
  const intel = useGetProspectIntel(p.id, { query: { staleTime: 60_000 } });
  if (intel.isLoading) return <Skeleton className="h-20" />;
  const i = intel.data;
  if (!p.account) return null;
  const first = p.first_name || p.name.split(" ")[0];
  const signals = [...(i?.signals ?? [])].sort((a, b) => Number(b.about_them) - Number(a.about_them)).slice(0, 2);
  const score = i?.intent?.score ?? null;
  const empty = !i || (!i.research && score === null && !signals.length && !i.events.length && !i.deals.length);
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
          {i.deals.slice(0, 2).map((deal) => (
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
          {score !== null ? (
            <li className="flex items-start gap-1.5">
              <ZippyMark className="mt-0.5 size-3.5 shrink-0" />
              <Tooltip content={`Intent ${score}/10${i.intent?.trend ? `, ${humanize(i.intent.trend).toLowerCase()}` : ""}`}>
                <span className="min-w-0">
                  <span className="font-medium">{score >= 6 ? "High intent" : "Low intent"}</span>
                  {i.intent?.alert ? <span className="text-fg-muted"> · {i.intent.alert}</span> : null}
                  {checked(i.intent?.checked_at, now) ? <span className="text-xs text-fg-subtle"> · {checked(i.intent?.checked_at, now)}</span> : null}
                </span>
              </Tooltip>
            </li>
          ) : null}
          {signals.map((signal, index) => (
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
          {i.research ? (
            <li className="text-fg-muted">
              Sourcing{i.research.tier ? `: Tier ${i.research.tier}` : ""}
              {i.research.researched_at ? ` · researched ${new Date(i.research.researched_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : ""}
            </li>
          ) : null}
          {i.events[0] ? <li className="text-fg-muted">{[i.events[0].name, i.events[0].edition_year, i.events[0].role ? humanize(i.events[0].role) : null].filter(Boolean).join(" · ")}</li> : null}
        </ul>
      )}
    </section>
  );
}
