import { Rocket } from "lucide-react";
import { useState } from "react";

import { releaseHeldAccounts, startMigrationRun, useGetMigrationEstimate } from "@/shared/api/generated/migration/migration";
import type { MigrationOverview, StartButton } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, Dialog } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { EstimateNumbers, EstimatePanel } from "./MigrationEstimate";

const WHAT_IT_SPENDS: Record<string, string> = {
  intent: "M6 starts Agency triage and baseline checks, silently, spending Exa searches within the budgets. Holds don't apply: it doesn't touch contacts.",
  resourcing: "M8 looks up the real domain for companies that don't have one, spending Exa searches within the budgets.",
  prospecting: "M7 runs Part 1: every eligible account that isn't held, spending MoltSets records, phone tokens, Exa searches and FullEnrich credits within the budgets. The numbers below are the most it could use.",
};

/** Who waits for Part 2, chosen before Start prospecting, with the estimate following the choice (spec 31.17). */
function HoldList({ view, chosen, onChange }: { view: MigrationOverview; chosen: string[]; onChange: (next: string[]) => void }) {
  const estimate = useGetMigrationEstimate({ hold: chosen }, { query: { placeholderData: (previous) => previous } });
  return (
    <div className="flex flex-col gap-3">
      <fieldset data-tour="migration-hold" className="rounded-lg border border-line">
        <legend className="ml-3 px-1 text-sm font-medium text-fg">Hold accounts owned by</legend>
        <p className="px-3 pt-1 text-xs text-fg-muted">An account is held if this person is its AE or SDR, on the account or on its open deal. Its contacts aren't looked up until you release it.</p>
        <ul className="max-h-40 overflow-y-auto px-3 py-2">
          {view.hold_choices.map((person) => (
            <li key={person.id}>
              <label className="flex min-h-8 items-center gap-2 text-sm text-fg">
                <input type="checkbox" checked={chosen.includes(person.id)} onChange={(event) => onChange(event.target.checked ? [...chosen, person.id] : chosen.filter((item) => item !== person.id))} />
                <span className="min-w-0 break-words">{person.name}</span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <div data-tour="migration-hold-estimate">
        <EstimateNumbers estimate={estimate.data ?? view.estimate} />
      </div>
    </div>
  );
}

/** The three buttons and Release held accounts, Rakesh only, one per kind of spend (spec 31.16, 31.17). */
export function MigrationStarts({ view, busy, onAct }: { view: MigrationOverview; busy: boolean; onAct: (work: () => Promise<MigrationOverview>, done?: string) => Promise<void> }) {
  const [asking, setAsking] = useState<StartButton | null>(null);
  const [releasing, setReleasing] = useState(false);
  const [held, setHeld] = useState<string[]>([]);
  const release = view.release_held;
  const prospecting = asking?.key === "prospecting";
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
                {button.key === "prospecting" && view.held_users.length ? <span className="block break-words text-xs text-fg-muted">Held: {view.held_users.map((person) => person.name).join(", ")}</span> : null}
              </span>
              {button.started_at ? (
                <Badge tone="info">Started</Badge>
              ) : (
                <Button size="sm" variant="primary" disabled={busy || !button.can_click} data-tour={`migration-start-${button.key}`} onClick={() => setAsking(button)}>
                  {button.label}
                </Button>
              )}
            </li>
          ))}
          {release ? (
            <li data-tour="migration-release" className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm">
              <span className="min-w-0 flex-1 basis-56">
                <span className="block font-medium text-fg">{release.label}</span>
                <span className="block text-xs text-fg-muted">{view.estimate.held.accounts === 1 ? "1 account is" : `${(view.estimate.held.accounts ?? 0).toLocaleString("en-US")} accounts are`} held - waiting for rep data.</span>
                {release.why_not ? <span className="block break-words text-xs text-fg-muted">{release.why_not}</span> : null}
              </span>
              <Button size="sm" variant="primary" disabled={busy || !release.can_click} onClick={() => setReleasing(true)}>
                {release.label}
              </Button>
            </li>
          ) : null}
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
              data-tour="migration-start-confirm"
              onClick={() => {
                if (asking) void onAct(() => startMigrationRun(asking.key, prospecting ? { held_user_ids: held } : null), `${asking.job} started`).then(() => setAsking(null));
              }}
            >
              Start
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <p className="text-sm text-fg">{asking ? WHAT_IT_SPENDS[asking.key] : ""} This can't be taken back, but the job can be stopped.</p>
          {prospecting ? <HoldList view={view} chosen={held} onChange={setHeld} /> : null}
        </div>
      </Dialog>
      <Dialog
        open={releasing}
        onOpenChange={setReleasing}
        title="Release held accounts?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setReleasing(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void onAct(() => releaseHeldAccounts(), "Held accounts released").then(() => setReleasing(false))}>
              Release and run
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <p className="text-sm text-fg">M7 runs Part 2: the held accounts only. Nothing that's already filled is looked up again. The numbers are the most it could use.</p>
          <EstimateNumbers estimate={view.estimate} sides={["held"]} />
        </div>
      </Dialog>
    </>
  );
}
