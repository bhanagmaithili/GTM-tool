import { useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useState } from "react";

import type { PodRosterKey as PodKey, ReportSettingsView } from "@/shared/api/generated/model";
import { getGetReportSettingsQueryKey, savePodRoster } from "@/shared/api/generated/reports/reports";
import { isApiError } from "@/shared/api/http";
import { Input, toast } from "@/shared/ui";
import { EmailListField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";

type Rosters = Record<PodKey, { label: string; emails: string[] }>;

const rostersOf = (view: ReportSettingsView): Rosters =>
  Object.fromEntries(view.pods.map((pod) => [pod.key, { label: pod.label, emails: pod.members.map((m) => m.email) }])) as Rosters;

/** Who each rebuilt pod report lists, in order, by work address. */
export function PodRosterCard({ view }: { view: ReportSettingsView }) {
  const queryClient = useQueryClient();
  const draft = useDraft<Rosters>(rostersOf(view));
  const [valid, setValid] = useState<Record<string, boolean>>({});
  const [saving, setSaving] = useState(false);
  const d = draft.draft;
  if (!d) return null;
  const saved = rostersOf(view);
  const edit = (key: PodKey, changes: Partial<Rosters[PodKey]>) => draft.setDraft((current) => current && { ...current, [key]: { ...current[key], ...changes } });

  const save = async () => {
    setSaving(true);
    try {
      let latest = view;
      for (const pod of view.pods) {
        const next = d[pod.key];
        if (next.label !== saved[pod.key].label || next.emails.join(",") !== saved[pod.key].emails.join(",")) latest = await savePodRoster(pod.key, next);
      }
      queryClient.setQueryData(getGetReportSettingsQueryKey(), latest);
      draft.commit(rostersOf(latest));
      toast.success("Pod rosters saved");
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "Couldn't save the rosters");
    } finally {
      setSaving(false);
    }
  };

  return (
    <SettingsCard
      id="pod-rosters"
      title="Pod rosters"
      icon={<Users aria-hidden className="size-4 text-fg-muted" />}
      description="The reps each rebuilt pod report lists, in this order. The classic report keeps its own list until the pod is switched."
      save={{
        dirty: draft.dirty,
        saving,
        onSave: () => void save(),
        onDiscard: () => {
          setValid({});
          draft.discard();
        },
        disabled: Object.values(valid).includes(false) || Object.values(d).some((pod) => !pod.label.trim()),
        label: "Save rosters",
      }}
      readOnlyNote={view.can_manage ? undefined : "Admins, and roles that can manage reports, change the rosters."}
    >
      {view.pods.map((pod) => {
        const missing = pod.members.filter((m) => !m.user_id).map((m) => m.email);
        return (
          <SettingRow
            key={pod.key}
            stacked
            label={
              <Input
                aria-label={`${pod.label} name`}
                value={d[pod.key].label}
                disabled={!view.can_manage}
                maxLength={60}
                onChange={(event) => edit(pod.key, { label: event.target.value })}
                className="h-8 w-48"
              />
            }
            description={missing.length ? `No active user has ${missing.join(", ")}, so that row stays empty.` : `${pod.members.length} reps.`}
          >
            <EmailListField
              label={`${pod.label} reps`}
              value={d[pod.key].emails}
              disabled={!view.can_manage}
              placeholder="Nobody: the report lists no reps"
              onChange={(emails, ok) => {
                edit(pod.key, { emails });
                setValid((v) => ({ ...v, [pod.key]: ok }));
              }}
            />
          </SettingRow>
        );
      })}
    </SettingsCard>
  );
}
