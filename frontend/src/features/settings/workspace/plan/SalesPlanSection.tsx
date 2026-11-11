import { useQueryClient } from "@tanstack/react-query";
import { History } from "lucide-react";
import { useState } from "react";

import { getGetPlanQueryKey, updatePlan, useGetPlan } from "@/shared/api/generated/plan/plan";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Button, ErrorState, Input, Skeleton, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { AeNumbers, PlanRules, SdrNumbers } from "./PlanNumbers";
import { PlanPeople } from "./PlanPeople";
import { PlanQuotas } from "./PlanQuotas";
import { ScorecardTargets } from "./ScorecardTargets";
import { fullPlan, type FullPlan } from "./planDefaults";

const today = () => new Date().toISOString().slice(0, 10);

/**
 * Every target in one place: the plan's numbers (each change applying from a date the Head of Sales picks), the weekly
 * and monthly scorecard targets with their colours, and who the plan measures.
 */
export function SalesPlanSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetPlan();
  const view = query.data;
  const draft = useDraft<FullPlan>(view ? fullPlan(view.settings) : undefined);
  const [from, setFrom] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !view || !draft.draft) return <ErrorState title="The sales plan didn't load" />;
  const editable = canEdit && view.can_edit;
  const plan = draft.draft;
  const effective = from ?? today();

  const save = async () => {
    setSaving(true);
    try {
      const saved = await updatePlan({ settings: plan, effective_from: effective, note: note.trim() || null });
      queryClient.setQueryData(getGetPlanQueryKey(), saved);
      draft.commit(fullPlan(saved.settings));
      setNote("");
      setFrom(null);
      await queryClient.invalidateQueries({ queryKey: ["/api/v2/plan/team"] });
      toast.success(`Saved. The new numbers apply from ${formatDay(effective)}.`);
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "Couldn't save the plan");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="The plan in force"
        icon={<History aria-hidden className="size-4 text-fg-muted" />}
        description="The CRM measures points and attainment; Finance works out pay. Changes apply from the date you pick, so earlier months keep the numbers they had."
        save={editable ? { dirty: draft.dirty, saving, onSave: () => void save(), onDiscard: draft.discard, label: "Save the plan" } : undefined}
        readOnlyNote={editable ? undefined : "Only admins and the Head of Sales change the sales plan."}
      >
        <SettingRow label="In force since" description={view.version?.note ?? undefined}>
          <span className="text-sm text-fg">{view.version ? formatDay(view.version.effective_from) : "Not saved yet"}</span>
        </SettingRow>
        {editable && draft.dirty ? (
          <>
            <SettingRow label="Your changes apply from">
              <Input type="date" aria-label="Changes apply from" value={effective} onChange={(e) => setFrom(e.target.value)} className="h-8 w-40" />
            </SettingRow>
            <SettingRow label="What changed">
              <Input aria-label="What changed" placeholder="e.g. Q1 quota raised" value={note} onChange={(e) => setNote(e.target.value)} className="h-8 w-72" />
            </SettingRow>
          </>
        ) : null}
        {view.versions.length > 1 ? (
          <SettingRow label="Earlier versions">
            <ul className="flex flex-col gap-0.5 text-sm text-fg-muted">
              {view.versions.slice(0, 6).map((v) => (
                <li key={v.id}>
                  From {formatDay(v.effective_from)}
                  {v.note ? ` · ${v.note}` : ""}
                  {v.created_by ? ` · ${v.created_by.name}` : ""}
                </li>
              ))}
            </ul>
          </SettingRow>
        ) : null}
      </SettingsCard>
      <SdrNumbers plan={plan} set={draft.setDraft} disabled={!editable} />
      <AeNumbers plan={plan} set={draft.setDraft} disabled={!editable} />
      <ScorecardTargets editable={editable} />
      <PlanRules plan={plan} set={draft.setDraft} disabled={!editable} />
      <PlanQuotas quotas={view.quotas ?? []} people={view.people} canEdit={editable} />
      <PlanPeople people={view.people} canEdit={editable} />
      {editable && draft.dirty ? (
        <div className="flex justify-end">
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            Save the plan
          </Button>
        </div>
      ) : null}
    </div>
  );
}
