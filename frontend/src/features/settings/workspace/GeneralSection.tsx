import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { analyticsSettings, setAnalyticsSettings } from "@/shared/api/legacySettings";
import { ErrorState, Skeleton, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { TimezoneSelect } from "../ui/fields";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const KEY = ["settings-analytics"];

/** Workspace-wide basics: the clock every dashboard and report runs on. */
export function GeneralSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: KEY, queryFn: analyticsSettings });
  const zone = useDraft<{ workspace_timezone: string }>(settings.data ? { workspace_timezone: settings.data.workspace_timezone || "UTC" } : undefined);
  if (settings.isLoading) return <Skeleton className="h-40" />;
  if (settings.error || !zone.draft) return <ErrorState title="Couldn't load the workspace settings" />;
  const z = zone.draft;

  const save = async () => {
    try {
      const saved = await setAnalyticsSettings(z);
      queryClient.setQueryData(KEY, saved);
      zone.commit(z);
      // Every period boundary moves with the zone.
      await queryClient.invalidateQueries({ predicate: (query) => /analytics|performance|dashboard|scorecard|plan/.test(String(query.queryKey[0])) });
      toast.success("Time zone saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the time zone");
    }
  };

  return (
    <SettingsCard
      title="Workspace time zone"
      icon={<Clock aria-hidden className="size-4 text-fg-muted" />}
      description="Days, weeks and months in every dashboard, scorecard and report start and end in this zone."
      save={{ dirty: zone.dirty, onSave: () => void save(), onDiscard: zone.discard }}
      readOnlyNote={canEdit ? undefined : "Only admins change the workspace time zone."}
    >
      <SettingRow label="Time zone" description="Pick where most of the team works; reps elsewhere still see their own local times on records.">
        <TimezoneSelect label="Workspace time zone" value={z.workspace_timezone} disabled={!canEdit} onChange={(workspace_timezone) => zone.patch({ workspace_timezone })} />
      </SettingRow>
    </SettingsCard>
  );
}
