import { AlertTriangle, Globe } from "lucide-react";

import { acceptMigrationDomain, retryMigrationAccount } from "@/shared/api/generated/migration/migration";
import type { MigrationOverview } from "@/shared/api/generated/model";
import { Button } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** What the Studio runs left for a person: accounts that failed, and domains the look-up wasn't sure of (spec 31.9, 31.11). */
export function MigrationStudio({ view, busy, onAct }: { view: MigrationOverview; busy: boolean; onAct: (work: () => Promise<MigrationOverview>) => void }) {
  return (
    <>
      {view.failed_accounts.length ? (
        <SettingsCard title="Failed accounts" icon={<AlertTriangle aria-hidden className="size-4 text-fg-muted" />} description="Prospecting came back with nothing for these. Retry puts them back in line.">
          <ul className="divide-y divide-line-subtle">
            {view.failed_accounts.map((item) => (
              <li key={item.company_id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 basis-56">
                  <span className="block break-words text-fg">{item.company}</span>
                  <span className="block break-words text-xs text-fg-muted">{item.error}</span>
                </span>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAct(() => retryMigrationAccount(item.company_id))}>
                  Retry
                </Button>
              </li>
            ))}
          </ul>
        </SettingsCard>
      ) : null}
      {view.waiting_domains.length ? (
        <SettingsCard title="Domains to check" icon={<Globe aria-hidden className="size-4 text-fg-muted" />} description="The look-up wasn't sure, or another company has this domain. Accept writes it to the company.">
          <ul className="divide-y divide-line-subtle">
            {view.waiting_domains.map((item) => (
              <li key={item.company_id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 basis-56">
                  <span className="block break-words text-fg">
                    {item.company}: {item.domain}
                  </span>
                  <span className="block break-words text-xs text-fg-muted">{item.reason}</span>
                  {item.note ? <span className="block break-words text-xs text-fg-muted">{item.note}</span> : null}
                  {item.evidence_url ? (
                    <a href={item.evidence_url} target="_blank" rel="noreferrer" className="block text-xs break-all text-accent hover:underline">
                      Evidence
                    </a>
                  ) : null}
                </span>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAct(() => acceptMigrationDomain(item.company_id))}>
                  Accept
                </Button>
              </li>
            ))}
          </ul>
        </SettingsCard>
      ) : null}
    </>
  );
}
