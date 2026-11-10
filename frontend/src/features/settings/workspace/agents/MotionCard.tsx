import { CalendarClock } from "lucide-react";
import { useState } from "react";

import { saveSourcingMotion } from "@/shared/api/generated/sourcing/sourcing";
import type { MotionSettings, MotionSettingsMotion, SourcingSettingsView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Input, Switch, toast } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";

interface Props {
  motion: MotionSettings;
  editable: boolean;
  scheduleAllowed: boolean;
  onSaved: (view: SourcingSettingsView) => void;
  onTest: (motion: MotionSettingsMotion, label: string) => void;
}

/** One motion's daily run: whether it's on, when, and how far it goes. */
export function MotionCard({ motion, editable, scheduleAllowed, onSaved, onTest }: Props) {
  const { draft, patch, dirty, discard } = useDraft({ ...motion, sources: motion.sources.join(", ") });
  const [saving, setSaving] = useState(false);
  if (!draft) return null;
  const save = async () => {
    setSaving(true);
    try {
      onSaved(
        await saveSourcingMotion(motion.motion, {
          target_qualified: draft.target_qualified, max_researched: draft.max_researched, max_rounds: draft.max_rounds, exa_searches_per_run: draft.exa_searches_per_run, run_time: draft.run_time,
          timezone: draft.timezone.trim(), sources: draft.sources.split(",").map((source) => source.trim()).filter(Boolean), enabled: draft.enabled,
        }),
      );
      toast.success(`${motion.label} saved`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save this motion");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      title={motion.label}
      icon={<CalendarClock aria-hidden className="size-4 text-fg-muted" />}
      description={scheduleAllowed ? "Runs on working days once it's switched on." : "Scheduled runs don't fire in this environment. Buttons still work."}
      actions={
        <Button size="sm" variant="ghost" onClick={() => onTest(motion.motion, motion.label)}>
          Test run
        </Button>
      }
      save={editable ? { dirty, saving, onSave: save, onDiscard: discard } : undefined}
    >
      <SettingRow label="Daily run">
        <Switch checked={draft.enabled} disabled={!editable} label={draft.enabled ? "On" : "Off"} onChange={(enabled) => patch({ enabled })} />
      </SettingRow>
      <SettingRow label="Run time" description="In the time zone below.">
        <Input type="time" aria-label="Run time" value={draft.run_time} disabled={!editable} onChange={(event) => patch({ run_time: event.target.value })} className="w-32" />
      </SettingRow>
      <SettingRow label="Time zone">
        <Input aria-label="Time zone" value={draft.timezone} disabled={!editable} onChange={(event) => patch({ timezone: event.target.value })} className="w-full sm:w-56" />
      </SettingRow>
      <SettingRow label="Accounts to find">
        <NumberField label="Accounts to find" value={draft.target_qualified} min={1} max={500} disabled={!editable} onChange={(target_qualified) => patch({ target_qualified })} />
      </SettingRow>
      <SettingRow label="Most to research">
        <NumberField label="Most to research" value={draft.max_researched} min={1} max={2000} disabled={!editable} onChange={(max_researched) => patch({ max_researched })} />
      </SettingRow>
      <SettingRow label="Most rounds">
        <NumberField label="Most rounds" value={draft.max_rounds} min={1} max={50} disabled={!editable} onChange={(max_rounds) => patch({ max_rounds })} />
      </SettingRow>
      <SettingRow label="Most Exa searches a run" description="Sent to Studio as its limit. A run that reports more is flagged in the run log. A Test run never gets more than 30.">
        <NumberField label="Most Exa searches a run" value={draft.exa_searches_per_run} min={1} max={5000} disabled={!editable} onChange={(exa_searches_per_run) => patch({ exa_searches_per_run })} />
      </SettingRow>
      <SettingRow stacked label="Sources" description="Optional, separated by commas. Blank lets Studio choose.">
        <Input aria-label="Sources" value={draft.sources} disabled={!editable} onChange={(event) => patch({ sources: event.target.value })} className="w-full" />
      </SettingRow>
    </SettingsCard>
  );
}
