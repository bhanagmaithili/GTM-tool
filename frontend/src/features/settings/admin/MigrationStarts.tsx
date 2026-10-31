import { Calculator, Rocket } from "lucide-react";
import { useState } from "react";

import { startMigrationRun } from "@/shared/api/generated/migration/migration";
import type { MigrationOverview, StartButton } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, Dialog } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const WHAT_IT_SPENDS: Record<string, string> = {
  intent: "M6 starts Agency triage and baseline checks, silently, spending Exa searches within the budgets.",
  resourcing: "M8 looks up the real domain for companies that don't have one, spending Exa searches within the budgets.",
  prospecting: "M7 starts finding contacts on eligible accounts, spending MoltSets records, phone tokens and Exa searches within the budgets. The estimate below is the most it could use.",
};

const number = (value: number) => value.toLocaleString("en-US");

/** What Rakesh reads before Start prospecting (spec 31.16). The spend is a ceiling, not a forecast. */
function EstimatePanel({ view }: { view: MigrationOverview }) {
  const { estimate } = view;
  return (
    <SettingsCard tour="migration-estimate" title="Before prospecting: the estimate" icon={<Calculator aria-hidden className="size-4 text-fg-muted" />} description="The most this could use for accounts still to go, from the per-account guards. Real use is usually lower.">
      {estimate.eligible ? (
        <div className="flex flex-col gap-3 px-4 py-3 text-sm">
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[["Eligible", estimate.eligible], ["Skip", estimate.skip], ["Fill", estimate.fill], ["New", estimate.new]].map(([label, value]) => (
              <div key={label} className="rounded-md border border-line px-3 py-2">
                <dt className="text-xs text-fg-muted">{label}</dt>
                <dd className="font-semibold text-fg tabular-nums">{number(Number(value))}</dd>
              </div>
            ))}
          </dl>
          <ul className="flex flex-col gap-1 text-fg">
            <li>
              Up to {number(estimate.moltsets_records)} MoltSets records{estimate.hours_at_records_budget ? `, about ${estimate.hours_at_records_budget} hours at the 5-hour budget` : ""}
            </li>
            <li>
              Up to {number(estimate.moltsets_phone_tokens)} MoltSets phone tokens{estimate.moltsets_tokens_left != null ? `, with ${number(estimate.moltsets_tokens_left)} left` : ""}
            </li>
            <li>
              Up to {number(estimate.exa_searches)} Exa searches{estimate.days_at_exa_budget ? `, about ${estimate.days_at_exa_budget} days at the daily budget` : ""}
            </li>
            {estimate.waiting_for_sheet ? <li className="text-fg-muted">{number(estimate.waiting_for_sheet)} accounts are waiting for their rep's sheet.</li> : null}
          </ul>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[32rem] text-left text-xs">
              <caption className="sr-only">Eligible accounts by rep</caption>
              <thead className="text-fg-muted">
                <tr>
                  {["Rep", "Skip", "Fill", "New", "Records", "Tokens", "Exa"].map((label) => (
                    <th key={label} className="py-1 pr-3 font-medium">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-fg tabular-nums">
                {estimate.by_rep.map((rep) => (
                  <tr key={rep.name}>
                    <td className="py-1.5 pr-3">{rep.name}</td>
                    <td className="py-1.5 pr-3">{rep.skip}</td>
                    <td className="py-1.5 pr-3">{rep.fill}</td>
                    <td className="py-1.5 pr-3">{rep.new}</td>
                    <td className="py-1.5 pr-3">{number(rep.moltsets_records ?? 0)}</td>
                    <td className="py-1.5 pr-3">{number(rep.moltsets_phone_tokens ?? 0)}</td>
                    <td className="py-1.5 pr-3">{number(rep.exa_searches ?? 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {estimate.largest.length ? (
            <div>
              <p className="font-medium text-fg">{estimate.largest.length === 1 ? "The account that could cost the most" : `The ${estimate.largest.length} accounts that could cost the most`}</p>
              <ul className="mt-1 flex flex-col gap-1 text-xs text-fg-muted">
                {estimate.largest.map((account) => (
                  <li key={account.company_id} className="break-words">
                    {account.company} ({account.owner}, {account.mode}): {number(account.moltsets_records)} records, {number(account.moltsets_phone_tokens)} tokens, {number(account.exa_searches)} Exa
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : (
        <p className="px-4 py-3 text-sm text-fg-muted">Nothing yet. This fills in once eligibility has run.</p>
      )}
    </SettingsCard>
  );
}

/** The three buttons, Rakesh only, one per kind of spend (spec 31.16). */
export function MigrationStarts({ view, busy, onAct }: { view: MigrationOverview; busy: boolean; onAct: (work: () => Promise<MigrationOverview>, done?: string) => Promise<void> }) {
  const [asking, setAsking] = useState<StartButton | null>(null);
  return (
    <>
      <SettingsCard tour="migration-starts" title="Start the Studio jobs" icon={<Rocket aria-hidden className="size-4 text-fg-muted" />} description="These spend credits, so each waits for its own click. They can be stopped, not taken back.">
        <ul className="divide-y divide-line-subtle">
          {view.starts.map((button) => (
            <li key={button.key} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
              <span className="min-w-0 flex-1 basis-56">
                <span className="block font-medium text-fg">{button.label}</span>
                {button.why_not ? <span className="block break-words text-xs text-fg-muted">{button.why_not}</span> : null}
                {button.started_at ? <span className="block text-xs text-fg-muted">Started {formatDateTime(button.started_at)}</span> : null}
              </span>
              {button.started_at ? (
                <Badge tone="info">Started</Badge>
              ) : (
                <Button size="sm" variant="primary" disabled={busy || !button.can_click} onClick={() => setAsking(button)}>
                  {button.label}
                </Button>
              )}
            </li>
          ))}
        </ul>
      </SettingsCard>
      <EstimatePanel view={view} />
      <Dialog
        open={asking !== null}
        onOpenChange={(open) => !open && setAsking(null)}
        title={asking ? `${asking.label}?` : ""}
        footer={
          <>
            <Button variant="ghost" onClick={() => setAsking(null)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={busy}
              onClick={() => {
                if (asking) void onAct(() => startMigrationRun(asking.key), `${asking.job} started`).then(() => setAsking(null));
              }}
            >
              Start
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">{asking ? WHAT_IT_SPENDS[asking.key] : ""} This can't be taken back, but the job can be stopped.</p>
      </Dialog>
    </>
  );
}
