import { useQueryClient } from "@tanstack/react-query";
import { Gauge } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetEventConfigQueryKey, saveEventConfig, useGetEventConfig } from "@/shared/api/generated/events/events";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Input, Select, Skeleton, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const CURRENCIES = ["USD", "GBP", "EUR", "INR"];
const DEFAULTS = { go_icp: "15", go_tier1: "3", small_icp: "8", small_tier1: "1" };
interface Draft {
  go_icp: string;
  go_tier1: string;
  small_icp: string;
  small_tier1: string;
  amount: string;
  currency: string;
}

const whole = (text: string): number | null => (/^\d{1,6}$/.test(text.trim()) ? Number(text.trim()) : null);

/**
 * The numbers the event fit check turns research into a verdict with. Go needs at least this many ICP accounts with the right persona AND this many Tier 1 or active-deal accounts (and cost per
 * meeting within the limit, when one is set); Go small needs the smaller pair; anything less is Skip. Blank cost limit means "not set". Saving changes no event and sends nothing; it applies to the next fit check.
 */
export function FitThresholdsCard() {
  const queryClient = useQueryClient();
  const query = useGetEventConfig();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const data = query.data;
  const saved: Draft = {
    go_icp: String(data?.fit_go_icp ?? 15),
    go_tier1: String(data?.fit_go_tier1 ?? 3),
    small_icp: String(data?.fit_small_icp ?? 8),
    small_tier1: String(data?.fit_small_tier1 ?? 1),
    amount: data?.cost_per_meeting_limit?.amount == null ? "" : String(Number(data.cost_per_meeting_limit.amount)),
    currency: data?.cost_per_meeting_limit?.currency ?? "USD",
  };
  useEffect(() => {
    if (query.data) setDraft((current) => current ?? saved);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query.data]);
  if (query.isLoading) return <Skeleton className="h-24" />;
  if (query.error || !data || !draft) return <ErrorState title="The event fit thresholds didn't load" />;
  const typed = draft.amount.trim().replace(/,/g, "");
  const nums = { go_icp: whole(draft.go_icp), go_tier1: whole(draft.go_tier1), small_icp: whole(draft.small_icp), small_tier1: whole(draft.small_tier1) };
  const problem =
    Object.values(nums).some((n) => n === null)
      ? "Use whole numbers, zero or more."
      : nums.small_icp! > nums.go_icp! || nums.small_tier1! > nums.go_tier1!
        ? "Go small can't ask for more than Go."
        : typed !== "" && !(Number.isFinite(Number(typed)) && Number(typed) > 0)
          ? "Use a cost above zero, or leave it empty."
          : null;
  const dirty = (Object.keys(saved) as (keyof Draft)[]).some((k) => (k === "currency" ? draft.amount.trim() !== "" && draft.currency !== saved.currency : draft[k].trim() !== saved[k]));
  const persist = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await saveEventConfig({
        fit_go_icp: nums.go_icp!,
        fit_go_tier1: nums.go_tier1!,
        fit_small_icp: nums.small_icp!,
        fit_small_tier1: nums.small_tier1!,
        cost_per_meeting_limit: { amount: typed === "" ? null : Number(typed), currency: draft.currency },
      });
      queryClient.setQueryData(getGetEventConfigQueryKey(), next);
      const after = next.cost_per_meeting_limit;
      setDraft({
        go_icp: String(next.fit_go_icp ?? nums.go_icp),
        go_tier1: String(next.fit_go_tier1 ?? nums.go_tier1),
        small_icp: String(next.fit_small_icp ?? nums.small_icp),
        small_tier1: String(next.fit_small_tier1 ?? nums.small_tier1),
        amount: after?.amount == null ? "" : String(Number(after.amount)),
        currency: after?.currency ?? draft.currency,
      });
      toast.success("Event fit thresholds saved.");
    } catch (failure) {
      const message = isApiError(failure) ? failure.message : "That didn't save.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  };
  const field = (key: "go_icp" | "go_tier1" | "small_icp" | "small_tier1", label: string) => (
    <Input aria-label={label} inputMode="numeric" className="w-24" value={draft[key]} onChange={(event) => setDraft({ ...draft, [key]: event.target.value })} />
  );
  return (
    <SettingsCard
      tour="event-settings-fit-thresholds"
      title="Event fit thresholds"
      icon={<Gauge aria-hidden className="size-4 text-fg-muted" />}
      description="How the fit check turns research into Go, Go small or Skip. The CRM counts the researched companies against these numbers; your CRM data never goes to the research agent."
      save={{ dirty, saving: busy, disabled: problem !== null, onSave: () => void persist(), onDiscard: () => setDraft(saved) }}
    >
      {error ? (
        <p role="alert" className="px-4 py-2.5 text-sm break-words text-danger">
          Not saved: {error}
        </p>
      ) : null}
      <SettingRow label="Go needs at least" description={`ICP accounts with the right persona, and Tier 1 or active-deal accounts. Defaults ${DEFAULTS.go_icp} and ${DEFAULTS.go_tier1}.`} stacked>
        <div className="flex flex-wrap items-center gap-2">
          {field("go_icp", "Go: ICP accounts with the right persona")}
          <span className="text-xs text-fg-muted">ICP accounts</span>
          {field("go_tier1", "Go: Tier 1 or active-deal accounts")}
          <span className="text-xs text-fg-muted">Tier 1 or active-deal</span>
        </div>
      </SettingRow>
      <SettingRow label="Go small needs at least" description={`Defaults ${DEFAULTS.small_icp} and ${DEFAULTS.small_tier1}. Less than this is Skip.`} stacked>
        <div className="flex flex-wrap items-center gap-2">
          {field("small_icp", "Go small: ICP accounts with the right persona")}
          <span className="text-xs text-fg-muted">ICP accounts</span>
          {field("small_tier1", "Go small: Tier 1 or active-deal accounts")}
          <span className="text-xs text-fg-muted">Tier 1 or active-deal</span>
        </div>
      </SettingRow>
      <SettingRow label="Cost per meeting limit" description={typed === "" ? "Not set: the cost gate shows 'not set' and never blocks a Go." : "Go also needs the cost per expected meeting to be within this."} stacked>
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
      </SettingRow>
      {problem ? <p role="alert" className="px-4 py-2.5 text-xs text-danger">{problem}</p> : null}
    </SettingsCard>
  );
}
