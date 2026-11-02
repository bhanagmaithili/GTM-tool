import type { SourcedAccountDetail } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Badge } from "@/shared/ui";
import { asList, asRecord, asSignal, type SignalItem } from "./evidence";
import { Fact, NONE, SignalList, Source } from "./EvidenceParts";
import { LinkedText } from "./LinkedText";

export function Revenue({ account, research }: { account: SourcedAccountDetail; research: Record<string, unknown> }) {
  const metrics = asList(research.revenue_metrics).map(asRecord).filter((metric) => metric.value);
  if (!metrics.length) return research.money ? <p className="text-sm">{String(research.money)}</p> : NONE;
  return (
    <div className="overflow-x-auto" data-tour="evidence-revenue">
      <table className="w-full min-w-96 text-left text-sm">
        <thead className="text-xs text-fg-muted">
          <tr>
            {["Value", "Metric", "Period", "Source", "As of"].map((label) => (
              <th key={label} scope="col" className="pr-3 pb-1 font-normal">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {metrics.map((metric, index) => {
            const used = metric.value === account.revenue_best_value && metric.source_name === account.revenue_best_source;
            return (
              <tr key={index} className={cn(used && "font-medium")}>
                <td className="py-0.5 pr-3">
                  {String(metric.value)} {used ? <Badge tone="success">Used</Badge> : null}
                </td>
                <td className="py-0.5 pr-3">{metric.metric ? String(metric.metric) : "—"}</td>
                <td className="py-0.5 pr-3">{metric.period ? String(metric.period) : "—"}</td>
                <td className="py-0.5 pr-3">
                  <Source url={metric.source_url} label={metric.source_name ?? "Source"} />
                </td>
                <td className="py-0.5 pr-3">{metric.as_of ? String(metric.as_of) : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Funding({ research }: { research: Record<string, unknown> }) {
  const funding = asRecord(research.funding);
  const last = asRecord(funding.last_round);
  const round = [last.type, last.amount, last.date].filter(Boolean).join(" · ");
  const sources = asList(funding.sources).map(asRecord);
  if (!funding.ownership && !funding.total_raised && !round) return NONE;
  return (
    <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
      <Fact label="Ownership">{funding.ownership ? String(funding.ownership) : null}</Fact>
      <Fact label="Owner or investors">{funding.owner_or_investors ? String(funding.owner_or_investors) : null}</Fact>
      <Fact label="Total raised">{funding.total_raised ? String(funding.total_raised) : null}</Fact>
      <Fact label="Last round">{round || null}</Fact>
      <Fact label="Lead investors">{last.lead_investors ? String(last.lead_investors) : null}</Fact>
      <Fact label="Valuation">{funding.valuation ? String(funding.valuation) : null}</Fact>
      <Fact label="Ticker">{funding.ticker ? String(funding.ticker) : null}</Fact>
      {sources.length ? (
        <Fact label="Sources">
          <span className="flex flex-wrap gap-x-2">
            {sources.map((source, index) => (
              <Source key={index} url={source.url} label={source.name} />
            ))}
          </span>
        </Fact>
      ) : null}
    </dl>
  );
}

export function Size({ research }: { research: Record<string, unknown> }) {
  const employees = asList(research.employees).map(asRecord).filter((entry) => entry.value);
  const ps = asRecord(research.ps_team);
  if (!employees.length && !ps.estimate && !research.employees) return NONE;
  return (
    <div className="flex flex-col gap-2 text-sm">
      {employees.length ? (
        <ul className="flex flex-col gap-0.5">
          {employees.map((entry, index) => (
            <li key={index} className="break-words">
              {String(entry.value)} employees · <Source url={entry.source_url} label={entry.source_name ?? "Source"} />
              {entry.as_of ? <span className="text-fg-muted"> · {String(entry.as_of)}</span> : null}
            </li>
          ))}
        </ul>
      ) : typeof research.employees === "string" ? (
        <p>{research.employees}</p>
      ) : null}
      {ps.estimate ? (
        <p className="break-words">
          PS team: {String(ps.estimate)}
          {ps.evidence ? <span className="text-fg-muted"> · <LinkedText text={String(ps.evidence)} /></span> : null}
          {ps.source_url ? (
            <>
              {" · "}
              <Source url={ps.source_url} />
            </>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}

export function Implementation({ research }: { research: Record<string, unknown> }) {
  const cycle = asRecord(research.implementation_cycle);
  const evidence = asList(cycle.evidence).map(asSignal).filter((item): item is SignalItem => item !== null);
  const news = asList(research.implementation_news).map(asSignal).filter((item): item is SignalItem => item !== null);
  if (!cycle.summary && !evidence.length && !news.length) return NONE;
  return (
    <div className="flex flex-col gap-2 text-sm">
      {cycle.summary ? <p className="break-words"><LinkedText text={String(cycle.summary)} /></p> : null}
      {evidence.length ? <SignalList items={evidence} /> : null}
      {news.length ? (
        <div>
          <p className="text-xs text-fg-muted">News</p>
          <SignalList items={news} />
        </div>
      ) : null}
    </div>
  );
}

export function Careers({ research }: { research: Record<string, unknown> }) {
  const careers = asRecord(research.careers);
  const roles = asList(careers.top_roles).map(asRecord);
  if (!careers.ats && careers.open_roles === undefined && !roles.length) return NONE;
  return (
    <div className="flex flex-col gap-1 text-sm">
      <p>
        {[careers.ats, careers.open_roles !== undefined ? `${careers.open_roles} open roles` : null, careers.matching_roles !== undefined ? `${careers.matching_roles} matching` : null].filter(Boolean).join(" · ")}
      </p>
      {roles.length ? (
        <ul className="flex flex-col gap-0.5">
          {roles.map((role, index) => (
            <li key={index} className="break-words">
              <Source url={role.url} label={role.title} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
