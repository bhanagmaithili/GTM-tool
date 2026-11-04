import { useQueryClient } from "@tanstack/react-query";
import { PhoneCall } from "lucide-react";
import { useEffect, useState } from "react";

import { changeCallingSettings, checkAircall, getGetCallingSettingsQueryKey, mapCallingRep, useGetCallingSettings } from "@/shared/api/generated/calling/calling";
import type { AircallCheck, CallingRep, CallingRepChange, CallingSettingsChange } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { AircallCard } from "./AircallCard";
import { CallingReps } from "./CallingReps";
import { CallingRules } from "./CallingRules";

/** Settings > Calling (spec 54.2): the tools, the Aircall connection, each rep's Aircall user and number, and the country rules. */
export function CallingSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetCallingSettings({ query: { retry: false } });
  const view = query.data;
  const [check, setCheck] = useState<AircallCheck | null>(null);
  const [saving, setSaving] = useState(false);
  const connected = Boolean(view?.aircall.connected);
  useEffect(() => {
    if (connected && view?.can_edit) void checkAircall().then(setCheck).catch(() => undefined);
  }, [connected, view?.can_edit]);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetCallingSettingsQueryKey() });

  const save = async (change: CallingSettingsChange) => {
    setSaving(true);
    try {
      queryClient.setQueryData(getGetCallingSettingsQueryKey(), await changeCallingSettings(change));
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setSaving(false);
    }
  };
  const map = async (rep: CallingRep, change: CallingRepChange) => {
    try {
      queryClient.setQueryData(getGetCallingSettingsQueryKey(), await mapCallingRep(rep.user.id, change));
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };

  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.isError || !view) return <ErrorState title="Couldn't load calling" description={isApiError(query.error) && query.error.status === 403 ? "Only an admin can change calling." : undefined} />;
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard title="Calling tools" icon={<PhoneCall aria-hidden className="size-4" />} description="How the Call button reaches someone. Phone works as it always has." tour="calling-tools">
        {view.tools.map((tool) => (
          <SettingRow key={tool.key} label={<span className="flex items-center gap-2">{tool.label} {tool.connected === false ? <Tag>Not connected</Tag> : null}</span>} description={tool.launches}>
            <Switch label={`${tool.label} on`} checked={tool.on} disabled={!view.can_edit || saving || tool.key === "phone"} onChange={(on) => void save({ tools_on: { [tool.key]: on } })} />
          </SettingRow>
        ))}
        <SettingRow label="Reps may choose a different tool" description="For one call from the Call button's menu, or for a country on their own.">
          <Switch label="Reps may choose a different tool" checked={view.override_allowed} disabled={!view.can_edit || saving} onChange={(on) => void save({ override_allowed: on })} />
        </SettingRow>
      </SettingsCard>
      <AircallCard view={view} onChecked={setCheck} onChanged={() => void refresh()} />
      <CallingRules view={view} saving={saving} onSave={(change) => void save(change)} />
      <CallingReps view={view} aircall={check} onMap={(rep, change) => void map(rep, change)} />
    </div>
  );
}
