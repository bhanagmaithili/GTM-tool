import type { ReactNode } from "react";

import { StatTile } from "@/features/analytics/charts/StatTile";
import type { DealsSection } from "@/shared/api/generated/model";
import { partnerMoney } from "./partnerMoney";
import { n } from "./partnerNumber";
import { Section, Tiles } from "./PartnerSection";

export function Deals({
  data,
  stages,
}: {
  data: DealsSection;
  stages: ReactNode;
}) {
  return (
    <Section
      title="Deals"
      tour="partner-analytics-deals"
      note="Open partner deals by AE, how long deals sit at each partner stage before moving on, and the ones past the stage's stall limit (set in Settings, Pipeline)."
    >
      <Tiles>
        <StatTile
          label="Open deals"
          value={n(data.open)}
          detail={data.open_value ? partnerMoney(data.open_value) : undefined}
        />
        <StatTile
          label="Stuck"
          value={n(data.stuck)}
          tone={data.stuck ? "warn" : "default"}
          hint="Open deals past their stage's stall limit, in business days."
        />
      </Tiles>
      {stages}
      {data.by_rep.length ? (
        <table className="w-full text-sm" data-tour="partner-analytics-by-ae">
          <thead className="text-left text-xs text-fg-muted">
            <tr>
              <th className="py-1 font-normal">AE</th>
              {[
                "Early talks",
                "Pilot and agreement",
                "Signed and live",
                "Closed",
                "Open value",
                "Stuck",
              ].map((head) => (
                <th key={head} className="py-1 text-right font-normal">
                  {head}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle tabular-nums">
            {data.by_rep.map((row) => (
              <tr key={row.key}>
                <td className="py-1.5 font-sans">{row.label}</td>
                <td className="py-1.5 text-right">{n(row.early)}</td>
                <td className="py-1.5 text-right">{n(row.pilot)}</td>
                <td className="py-1.5 text-right">{n(row.signed)}</td>
                <td className="py-1.5 text-right">{n(row.closed)}</td>
                <td className="py-1.5 text-right">
                  {partnerMoney(row.open_value ?? 0)}
                </td>
                <td className="py-1.5 text-right">{n(row.stuck)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {data.cycle.length ? (
        <div data-tour="partner-analytics-cycle">
          <h4 className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">
            Days at a stage before moving on
          </h4>
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm tabular-nums">
            {data.cycle.map((row) => (
              <li key={row.stage}>
                <span className="font-sans">
                  {row.label.charAt(0) + row.label.slice(1).toLowerCase()}
                </span>{" "}
                <span className="font-semibold">{row.median_days}</span> median,{" "}
                {row.average_days} average ({row.moves}{" "}
                {row.moves === 1 ? "move" : "moves"})
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {data.stuck_deals.length ? (
        <div data-tour="partner-analytics-stuck">
          <h4 className="mb-1 text-xs font-semibold tracking-wide text-fg-muted uppercase">
            Stuck deals
          </h4>
          <ul className="divide-y divide-line-subtle text-sm">
            {data.stuck_deals.map((deal) => (
              <li
                key={deal.deal_id}
                className="flex flex-wrap items-baseline justify-between gap-2 py-1.5"
              >
                <a
                  className="text-accent hover:underline"
                  href={`/deals/${deal.deal_id}`}
                >
                  {deal.name}
                </a>
                <span className="text-xs text-fg-muted">
                  {deal.label.charAt(0) + deal.label.slice(1).toLowerCase()} ·{" "}
                  {deal.days} business days, limit {deal.limit}
                  {deal.owner ? ` · ${deal.owner}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Section>
  );
}
