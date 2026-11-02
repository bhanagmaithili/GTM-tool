import { Calculator, TriangleAlert } from "lucide-react";

import type { EstimateSide, MigrationOverview, ProspectingEstimate, RepEstimate } from "@/shared/api/generated/model";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const number = (value: number) => value.toLocaleString("en-US");

type SideKey = "part_1" | "held" | "older_review";

const ROWS: [string, keyof EstimateSide][] = [
  ["Accounts", "accounts"],
  ["New: find contacts, then enrich", "new"],
  ["Fill: find more, then enrich", "fill"],
  ["Enrich: only what's missing, no search", "enrich"],
  ["Skip: nothing to do", "skip"],
  ["Contacts with gaps", "contacts_with_gaps"],
  ["Missing an email", "missing_emails"],
  ["Missing a phone", "missing_phones"],
  ["Missing a LinkedIn", "missing_linkedin"],
  ["Director and above missing a phone", "directors_missing_phone"],
  ["MoltSets records, at most", "moltsets_records"],
  ["MoltSets phone tokens, at most", "moltsets_phone_tokens"],
  ["Exa searches, at most", "exa_searches"],
  ["FullEnrich credits, at most", "fullenrich_credits"],
];

const REASONS: Record<string, string> = {
  skip_late_stage: "POC or later, never prospected",
  skip_past: "Past stage or status, a later run",
  skip_unassigned: "No AE, SDR or deal",
  do_not_target: "Do not target",
  review_later: "Ignored until a review date",
  unknown_domain: "Unknown domain",
  agency: "Agency",
  owner_not_ae_or_sdr: "Owner isn't an AE or SDR",
};

const SIDE_LABEL: Record<SideKey, string> = { part_1: "Part 1", held: "Held (Part 2)", older_review: "Older, if Annie approves all" };

/** Accounts by mode, gaps and the most it could spend, for one side or both, with what the 31 Oct export said beside it (spec 31.17). */
export function EstimateNumbers({ estimate, sides = ["part_1", "held", "older_review"] }: { estimate: ProspectingEstimate; sides?: SideKey[] }) {
  const exported = estimate.export_31_oct;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <caption className="sr-only">{sides.length > 1 ? "Part 1, the held accounts and the older accounts, side by side" : "The held accounts"}</caption>
          <thead className="text-fg-muted">
            <tr>
              <th scope="col" className="py-1 pr-3 font-medium">
                <span className="sr-only">What</span>
              </th>
              {sides.map((side) => (
                <th key={side} scope="col" className="py-1 pr-3 text-right font-medium">
                  {SIDE_LABEL[side]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle text-fg tabular-nums">
            {ROWS.map(([label, key]) => (
              <tr key={key}>
                <th scope="row" className="py-1.5 pr-3 font-normal">
                  {label}
                </th>
                {sides.map((side) => {
                  const told = exported[side]?.[key];
                  return (
                    <td key={side} className="py-1.5 pr-3 text-right">
                      {number(Number(estimate[side][key] ?? 0))}
                      {told !== undefined ? <span className="block whitespace-nowrap text-fg-muted">export {number(told)}</span> : null}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-fg">{estimate.moltsets_tokens_left != null ? `${number(estimate.moltsets_tokens_left)} MoltSets phone tokens left, as Studio last reported.` : "MoltSets phone tokens left: not known until Studio reports it."}</p>
      {estimate.tokens_warning ? (
        <p role="alert" className="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-fg">
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <span className="min-w-0 break-words">{estimate.tokens_warning}</span>
        </p>
      ) : null}
    </div>
  );
}

function RepTable({ title, reps }: { title: string; reps: RepEstimate[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] text-left text-xs">
        <caption className="pb-1 text-left text-sm font-medium text-fg">{title}</caption>
        <thead className="text-fg-muted">
          <tr>
            {["Rep", "New", "Fill", "Enrich", "Skip", "Records", "Tokens", "Exa", "FullEnrich"].map((label) => (
              <th key={label} scope="col" className="py-1 pr-3 font-medium">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle text-fg tabular-nums">
          {reps.map((rep) => (
            <tr key={rep.name}>
              <td className="py-1.5 pr-3">{rep.name}</td>
              <td className="py-1.5 pr-3">{rep.new}</td>
              <td className="py-1.5 pr-3">{rep.fill}</td>
              <td className="py-1.5 pr-3">{rep.enrich}</td>
              <td className="py-1.5 pr-3">{rep.skip}</td>
              <td className="py-1.5 pr-3">{number(rep.moltsets_records ?? 0)}</td>
              <td className="py-1.5 pr-3">{number(rep.moltsets_phone_tokens ?? 0)}</td>
              <td className="py-1.5 pr-3">{number(rep.exa_searches ?? 0)}</td>
              <td className="py-1.5 pr-3">{number(rep.fullenrich_credits ?? 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Largest({ side, title }: { side: EstimateSide; title: string }) {
  const largest = side.largest ?? [];
  if (!largest.length) return null;
  return (
    <div>
      <p className="font-medium text-fg">{title}</p>
      <ul className="mt-1 flex flex-col gap-1 text-xs text-fg-muted">
        {largest.map((account) => (
          <li key={account.company_id} className="break-words">
            {account.company} ({account.owner}, {account.mode}): {number(account.moltsets_records)} records, {number(account.moltsets_phone_tokens)} tokens, {number(account.exa_searches)} Exa
          </li>
        ))}
      </ul>
    </div>
  );
}

function Budgets({ side, label }: { side: EstimateSide; label: string }) {
  if (!side.hours_at_records_budget && !side.days_at_exa_budget) return null;
  return (
    <li>
      {label}: {side.hours_at_records_budget ? `about ${side.hours_at_records_budget} hours at the 5-hour MoltSets budget` : ""}
      {side.hours_at_records_budget && side.days_at_exa_budget ? ", and " : ""}
      {side.days_at_exa_budget ? `about ${side.days_at_exa_budget} days at the daily Exa budget` : ""}
    </li>
  );
}

function LeftOut({ estimate }: { estimate: ProspectingEstimate }) {
  const reasons = Object.entries(estimate.left_out ?? {});
  if (!reasons.length) return null;
  const told = estimate.export_31_oct.left_out ?? {};
  return (
    <div>
      <p className="font-medium text-fg">Left out of this run</p>
      <ul className="mt-1 flex flex-col gap-1 text-xs text-fg-muted">
        {reasons.map(([reason, count]) => (
          <li key={reason} className="break-words">
            {REASONS[reason] ?? reason}: {number(count)}
            {told[reason] !== undefined ? ` (export ${number(told[reason])})` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** What Rakesh reads before Start prospecting (spec 31.16, 31.17). The spend is a ceiling, not a forecast. */
export function EstimatePanel({ view }: { view: MigrationOverview }) {
  const { estimate } = view;
  const { part_1: first, held, older_review: older } = estimate;
  const any = first.accounts || held.accounts || older.accounts;
  return (
    <SettingsCard tour="migration-estimate" title="Before prospecting: the estimate" icon={<Calculator aria-hidden className="size-4 text-fg-muted" />} description="The most this could use for accounts still to go, from the per-account guards. Real use is usually lower. Each number's beside what the 31 Oct export said.">
      {any ? (
        <div className="flex flex-col gap-3 px-4 py-3 text-sm">
          <EstimateNumbers estimate={estimate} />
          <ul className="flex flex-col gap-1 text-fg">
            <Budgets side={first} label="Part 1" />
            <Budgets side={held} label="Held" />
            <Budgets side={older} label="Older, if Annie approves all" />
          </ul>
          {older.accounts ? <p className="text-fg">The {number(older.accounts ?? 0)} older accounts aren't part of this run. They wait for Annie in Account Research, and only what she approves runs, with no start button.</p> : null}
          <LeftOut estimate={estimate} />
          {first.by_rep?.length ? <RepTable title="Part 1 by rep" reps={first.by_rep} /> : null}
          {held.by_rep?.length ? <RepTable title="Held by rep" reps={held.by_rep} /> : null}
          {older.by_rep?.length ? <RepTable title="Older accounts by rep" reps={older.by_rep} /> : null}
          <Largest side={first} title="Part 1: the accounts that could cost the most" />
          <Largest side={held} title="Held: the accounts that could cost the most" />
          {view.held_accounts.length ? (
            <details>
              <summary className="cursor-pointer font-medium text-fg">The {number(held.accounts ?? 0)} held accounts</summary>
              <ul className="mt-1 flex max-h-64 flex-col gap-1 overflow-y-auto text-xs text-fg-muted">
                {view.held_accounts.map((account) => (
                  <li key={account.company_id} className="break-words">
                    {account.company} ({account.owner}, {account.mode}): {account.status}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">Nothing yet. This fills in once eligibility has run.</p>
      )}
    </SettingsCard>
  );
}
