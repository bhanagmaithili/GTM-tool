import { useQueryClient } from "@tanstack/react-query";
import { BellRing, X } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetEventEscalationQueryKey, saveEventEscalation, useGetEventEscalation } from "@/shared/api/generated/events/events";
import type { EscalationView } from "@/shared/api/generated/model";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Button, ErrorState, Input, Select, Skeleton, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

type Step = "first" | "last";
type Side = "marketing" | "sales";
interface Draft {
  owner: string;
  first: string;
  last: string;
  marketing: Record<Step, string[]>;
  sales: Record<Step, string[]>;
}

const GONE = "no longer on the team";
const ICON_BUTTON = "size-9 shrink-0 px-0";
const draftOf = (view: EscalationView): Draft => ({
  owner: String(view.owner_after_days),
  first: String(view.first_after_days),
  last: String(view.last_after_days),
  marketing: { first: [...(view.marketing.first ?? [])], last: [...(view.marketing.last ?? [])] },
  sales: { first: [...(view.sales.first ?? [])], last: [...(view.sales.last ?? [])] },
});
const dayCount = (text: string) => (text.trim() === "" ? Number.NaN : Number(text));

/**
 * Who hears about an overdue event deliverable and after how many days. These are the settings of the "An event checklist item is overdue" alert, so there is one
 * list, not two. The alert's own on/off switch stays in Settings > Alerts: nothing here turns it on, and saving here never sends anything.
 */
export function OverdueEscalationCard() {
  const queryClient = useQueryClient();
  const query = useGetEventEscalation();
  const { data: team } = useListTeamMembers();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (query.data) setDraft((current) => current ?? draftOf(query.data));
  }, [query.data]);
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Overdue deliverable settings didn't load" />;
  const view = query.data;
  const names = new Map((team ?? []).map((person) => [person.id, person.name]));
  const personName = (id: string) => names.get(id) ?? `Former teammate (${GONE})`;
  const saved = draftOf(view);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const [owner, first, last] = [dayCount(draft.owner), dayCount(draft.first), dayCount(draft.last)];
  const problem = ((): string | null => {
    if (![owner, first, last].every(Number.isInteger)) return "Days must be whole numbers.";
    if (owner < 0 || owner > 60 || first < 1 || first > 90 || last < 1 || last > 180) return "Use 0 to 60 days for the owner, 1 to 90 for the first step and 1 to 180 for the last.";
    if (owner > first) return "The owner hears first: the first step can't come before the owner's reminder.";
    if (first >= last) return "The last step must come after the first: use more days.";
    return null;
  })();
  const set = (side: Side, step: Step, ids: string[]) => setDraft({ ...draft, [side]: { ...draft[side], [step]: ids } });
  const persist = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await saveEventEscalation({ owner_after_days: owner, first_after_days: first, last_after_days: last, marketing: draft.marketing, sales: draft.sales });
      queryClient.setQueryData(getGetEventEscalationQueryKey(), next);
      setDraft(draftOf(next));
      toast.success("Overdue deliverable settings saved.");
    } catch (failure) {
      const message = isApiError(failure) ? failure.message : "That didn't save.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  };
  const alertOn = view.alert_enabled;
  const stepLabel = (side: Side, step: Step) => `${side === "marketing" ? "Marketing items" : "Sales items"}: ${step === "first" ? "first told" : "last told"}`;
  const people = (side: Side, step: Step, hint: string) => {
    const label = stepLabel(side, step);
    const ids = draft[side][step];
    return (
      <SettingRow key={`${side}-${step}`} label={label} description={hint} stacked>
        <div className="flex flex-col gap-2" data-testid={`${side}-${step}`}>
          {ids.length === 0 ? (
            <p className="text-sm text-fg-muted">Nobody is named, so this step tells no one</p>
          ) : (
            <ul className="flex flex-col gap-1">
              {ids.map((id) => (
                <li key={id} className="flex items-center gap-2 rounded-md border border-line-subtle px-2 py-1 text-sm">
                  <span className={`min-w-0 flex-1 break-words ${names.has(id) ? "" : "text-fg-muted italic"}`}>{personName(id)}</span>
                  <Button size="sm" variant="ghost" className={ICON_BUTTON} aria-label={`Remove ${personName(id)} from ${label}`} onClick={() => set(side, step, ids.filter((other) => other !== id))}>
                    <X aria-hidden className="size-4" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <label className="flex flex-col gap-1 text-xs text-fg-muted">
            Add someone
            <Select aria-label={`Add someone to ${label}`} value="" onChange={(change) => change.target.value && set(side, step, [...ids, change.target.value])} className="w-full sm:max-w-sm">
              <option value="">Choose a teammate…</option>
              {(team ?? []).filter((person) => !ids.includes(person.id)).map((person) => (
                <option key={person.id} value={person.id}>{person.name}</option>
              ))}
            </Select>
          </label>
        </div>
      </SettingRow>
    );
  };
  return (
    <SettingsCard
      tour="event-settings-overdue"
      title="Overdue deliverables: who is told"
      icon={<BellRing aria-hidden className="size-4 text-fg-muted" />}
      description="When an event item stays open past its due date, its owner is reminded, then the people below, one step at a time. Saving here never sends anything."
      save={{ dirty, saving: busy, disabled: problem !== null, onSave: () => void persist(), onDiscard: () => setDraft(saved) }}
    >
      {error ? (
        <p role="alert" className="px-4 py-2.5 text-sm break-words text-danger">
          Not saved: {error}
        </p>
      ) : null}
      <SettingRow label="Is it switched on?" description="This card only chooses who is told. The switch is the alert 'An event checklist item is overdue' in Settings > Alerts." stacked>
        <p data-testid="escalation-state" className={alertOn ? "text-sm font-semibold text-accent" : "text-sm font-medium text-fg-muted"}>
          {alertOn ? "The alert is ON: overdue items are being escalated" : "The alert is OFF: nobody is told about overdue items yet"}
        </p>
      </SettingRow>
      <SettingRow label="Days after the due date" description="Counted from the day an item was due. The same days apply to marketing and sales items." stacked>
        <div className="flex flex-wrap gap-3" data-testid="days">
          {(
            [
              ["owner", "Owner is reminded after", "Owner's reminder, in days after the due date"],
              ["first", "First told after", "First step, in days after the due date"],
              ["last", "Last told after", "Last step, in days after the due date"],
            ] as const
          ).map(([key, text, aria]) => (
            <label key={key} className="flex flex-col gap-1 text-xs text-fg-muted">
              {text}
              <span className="flex items-center gap-2">
                <Input type="number" min={key === "owner" ? 0 : 1} aria-label={aria} value={draft[key]} onChange={(change) => setDraft({ ...draft, [key]: change.target.value })} className="w-24" />
                days
              </span>
            </label>
          ))}
        </div>
        {problem ? (
          <p role="note" className="mt-2 text-sm break-words text-danger">
            {problem}
          </p>
        ) : null}
      </SettingRow>
      {people("marketing", "first", "Told after the first step's days if a marketing item is still open. Usually the head of marketing.")}
      {people("marketing", "last", "Told after the last step's days. Usually the CEO.")}
      {people("sales", "first", "Told after the first step's days if a sales item is still open. Usually the head of sales.")}
      {people("sales", "last", "Told after the last step's days. Usually the CEO.")}
    </SettingsCard>
  );
}
