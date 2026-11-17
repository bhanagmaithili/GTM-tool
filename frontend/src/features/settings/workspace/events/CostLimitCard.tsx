import { useQueryClient } from "@tanstack/react-query";
import { Coins } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetEventConfigQueryKey, saveEventConfig, useGetEventConfig } from "@/shared/api/generated/events/events";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Input, Select, Skeleton, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const CURRENCIES = ["USD", "GBP", "EUR", "INR"];
interface Draft {
  amount: string;
  currency: string;
}

/**
 * The most Beacon will pay for each meeting an event is expected to book. The fit check's cost gate compares the event's expected cost per meeting with it; blank means
 * "not set", and the gate says so instead of passing or failing. Saving here changes nothing else and sends nothing.
 */
export function CostLimitCard() {
  const queryClient = useQueryClient();
  const query = useGetEventConfig();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const limit = query.data?.cost_per_meeting_limit;
  const saved: Draft = { amount: limit?.amount == null ? "" : String(Number(limit.amount)), currency: limit?.currency ?? "USD" };
  useEffect(() => {
    if (query.data) setDraft((current) => current ?? saved);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query.data]);
  if (query.isLoading) return <Skeleton className="h-24" />;
  if (query.error || !query.data || !draft) return <ErrorState title="The cost per meeting setting didn't load" />;
  const dirty = draft.amount.trim() !== saved.amount || (draft.amount.trim() !== "" && draft.currency !== saved.currency);
  const typed = draft.amount.trim().replace(/,/g, "");
  const problem = typed !== "" && !(Number.isFinite(Number(typed)) && Number(typed) > 0) ? "Use a number above zero, or leave it empty." : null;
  const persist = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await saveEventConfig({ cost_per_meeting_limit: { amount: typed === "" ? null : Number(typed), currency: draft.currency } });
      queryClient.setQueryData(getGetEventConfigQueryKey(), next);
      const after = next.cost_per_meeting_limit;
      setDraft({ amount: after?.amount == null ? "" : String(Number(after.amount)), currency: after?.currency ?? draft.currency });
      toast.success(typed === "" ? "Cost per meeting limit cleared." : "Cost per meeting limit saved.");
    } catch (failure) {
      const message = isApiError(failure) ? failure.message : "That didn't save.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard
      tour="event-settings-cost-limit"
      title="Cost per meeting limit"
      icon={<Coins aria-hidden className="size-4 text-fg-muted" />}
      description="The most you will pay for each meeting an event is expected to book. The fit check compares an event's expected cost per meeting with it. Empty means not set."
      save={{ dirty, saving: busy, disabled: problem !== null, onSave: () => void persist(), onDiscard: () => setDraft(saved) }}
    >
      {error ? (
        <p role="alert" className="px-4 py-2.5 text-sm break-words text-danger">
          Not saved: {error}
        </p>
      ) : null}
      <SettingRow label="Limit per meeting" description={typed === "" ? "Not set: the cost gate shows 'not set' on every fit check." : "Applied to the cost gate of every fit check."} stacked>
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label="Cost per meeting limit" inputMode="decimal" placeholder="Not set" className="w-40" value={draft.amount} onChange={(event) => setDraft({ ...draft, amount: event.target.value })} />
          <Select aria-label="Cost per meeting currency" className="w-auto min-w-24" value={draft.currency} onChange={(event) => setDraft({ ...draft, currency: event.target.value })}>
            {(CURRENCIES.includes(draft.currency) ? CURRENCIES : [...CURRENCIES, draft.currency]).map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </Select>
        </div>
        {problem ? <p role="alert" className="text-xs text-danger">{problem}</p> : null}
      </SettingRow>
    </SettingsCard>
  );
}
