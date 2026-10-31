import { Coins } from "lucide-react";
import { useState } from "react";

import { saveSourcingRates } from "@/shared/api/generated/sourcing/sourcing";
import type { FxRates, SourcingSettingsView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Input, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";

const CURRENCIES: [keyof FxRates, string][] = [
  ["GBP", "British pound"],
  ["EUR", "Euro"],
  ["INR", "Indian rupee"],
];

/** What one of each currency is worth in dollars, so revenue and funding filters compare like with like. */
export function RatesCard({ view, onSaved }: { view: SourcingSettingsView; onSaved: (view: SourcingSettingsView) => void }) {
  const { draft, patch, dirty, discard } = useDraft<FxRates>(view.fx_rates);
  const [saving, setSaving] = useState(false);
  if (!draft) return null;
  const save = async () => {
    setSaving(true);
    try {
      onSaved(await saveSourcingRates(draft));
      toast.success("Exchange rates saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the rates");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      title="Exchange rates"
      icon={<Coins aria-hidden className="size-4 text-fg-muted" />}
      description="US dollars for one of each currency. Used for accounts researched from now on, to compare revenue and funding."
      save={view.can_edit ? { dirty, saving, onSave: save, onDiscard: discard, disabled: CURRENCIES.some(([code]) => !(draft[code] > 0)) } : undefined}
    >
      {CURRENCIES.map(([code, label]) => (
        <SettingRow key={code} label={`${label} (${code})`}>
          <Input type="number" min={0} step="any" aria-label={`${label} rate`} value={draft[code]} disabled={!view.can_edit} onChange={(event) => patch({ [code]: Number(event.target.value) })} className="w-32" />
        </SettingRow>
      ))}
    </SettingsCard>
  );
}
