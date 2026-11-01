import { useQueryClient } from "@tanstack/react-query";
import { Gauge } from "lucide-react";
import { useState } from "react";

import { changeMigrationSettings, getGetMigrationQueryKey, useGetMigration } from "@/shared/api/generated/migration/migration";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Field, Input, Skeleton, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const BUDGETS: { key: string; label: string }[] = [
  { key: "moltsets_records_per_5_hours", label: "MoltSets records per 5 hours" },
  { key: "moltsets_records_per_account_stop", label: "Stop over this many records for one account" },
  { key: "moltsets_tokens_floor", label: "Stop at this many phone tokens left" },
  { key: "exa_per_account", label: "Exa searches per account" },
  { key: "exa_per_account_stop", label: "Stop over this many searches for one account" },
  { key: "exa_per_day", label: "Exa searches per day" },
  { key: "fullenrich_per_day", label: "FullEnrich credits per day" },
  { key: "fullenrich_per_account_stop", label: "Stop over this many FullEnrich credits for one account" },
];
const USED: { key: string; label: string }[] = [
  { key: "moltsets_records", label: "MoltSets records" },
  { key: "moltsets_phone_tokens", label: "Phone tokens" },
  { key: "exa_searches", label: "Exa searches" },
  { key: "fullenrich_credits", label: "FullEnrich credits" },
  { key: "heyreach_actions", label: "HeyReach actions" },
];

/** What the migration's Studio runs have used and how far they can go (spec 31.10). HeyReach stays at zero, so it isn't a field. */
export function CreditGuards() {
  const queryClient = useQueryClient();
  const query = useGetMigration();
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (!query.data) return null;
  const view = query.data;
  const used = (key: string) => view.jobs.reduce((total, job) => total + (typeof job.credits[key] === "number" ? (job.credits[key] as number) : 0), 0);
  const changed = Object.fromEntries(Object.entries(edits).map(([key, value]) => [key, Number(value)]));
  const valid = Object.keys(changed).length > 0 && Object.values(changed).every((value) => Number.isInteger(value) && value >= 0);
  const save = async () => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetMigrationQueryKey(), await changeMigrationSettings({ budgets: changed }));
      setEdits({});
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard tour="credit-guards" title="Credits" icon={<Gauge aria-hidden className="size-4 text-fg-muted" />} description="A budget pauses new batches until the window allows. Going over a stop line stops the job and emails Rakesh and DK. HeyReach is allowed no actions before go-live.">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-4 py-3 text-sm md:grid-cols-4">
        {USED.map((item) => (
          <div key={item.key}>
            <dt className="text-xs text-fg-muted">{item.label}</dt>
            <dd className="text-fg tabular-nums">{formatNumber(used(item.key))}</dd>
          </div>
        ))}
      </dl>
      <div className="grid grid-cols-1 gap-3 border-t border-line-subtle px-4 py-3 md:grid-cols-2">
        {BUDGETS.map((item) => (
          <Field key={item.key} label={item.label}>
            <Input type="number" inputMode="numeric" min={0} value={edits[item.key] ?? String(view.budgets[item.key] ?? "")} onChange={(event) => setEdits((current) => ({ ...current, [item.key]: event.target.value }))} />
          </Field>
        ))}
      </div>
      <div className="flex justify-end px-4 pb-3">
        <Button disabled={busy || !valid} onClick={() => void save()}>
          Save budgets
        </Button>
      </div>
    </SettingsCard>
  );
}
