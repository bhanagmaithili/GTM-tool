import { CheckCircle2, CircleDashed, ClipboardCheck } from "lucide-react";

import type { MigrationOverview } from "@/shared/api/generated/model";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** Spec 31.14, read from the data. */
export function DoneMeans({ view }: { view: MigrationOverview }) {
  const passing = view.done_means.filter((check) => check.ok).length;
  return (
    <SettingsCard title="Done means" icon={<ClipboardCheck aria-hidden className="size-4 text-fg-muted" />} description={`${passing} of ${view.done_means.length} are true right now.`}>
      <ul className="divide-y divide-line-subtle">
        {view.done_means.map((check) => (
          <li key={check.key} className="flex gap-2 px-4 py-2 text-sm">
            {check.ok ? <CheckCircle2 aria-label="True" className="mt-0.5 size-4 shrink-0 text-success" /> : <CircleDashed aria-label="Not yet" className="mt-0.5 size-4 shrink-0 text-fg-muted" />}
            <span className="min-w-0">
              <span className="block break-words text-fg">{check.label}</span>
              <span className="block break-words text-xs text-fg-muted">{check.detail}</span>
            </span>
          </li>
        ))}
      </ul>
    </SettingsCard>
  );
}
