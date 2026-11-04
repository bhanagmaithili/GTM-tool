import { useQueryClient } from "@tanstack/react-query";
import { Radar } from "lucide-react";
import { useState } from "react";

import { getGetIntentSettingsQueryKey, saveIntentSettings, useGetIntentSettings } from "@/shared/api/generated/intent/intent";
import type { IntentSettings } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { ErrorState, Input, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";

const SEGMENTS: [string, string][] = [
  ["active", "Active"],
  ["hot", "Hot"],
  ["warm", "Warm"],
  ["longtail", "Longtail"],
  ["client", "Clients"],
];
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** When intent tracking checks accounts, and how much it may do in a night. */
export function IntentCard() {
  const queryClient = useQueryClient();
  const query = useGetIntentSettings();
  const { draft, patch, dirty, discard } = useDraft<IntentSettings>(query.data?.settings);
  const [saving, setSaving] = useState(false);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Intent tracking didn't load" />;
  const view = query.data;
  const editable = view.can_edit;
  const save = async () => {
    setSaving(true);
    try {
      queryClient.setQueryData(getGetIntentSettingsQueryKey(), await saveIntentSettings({ ...draft, timezone: draft.timezone.trim() }));
      toast.success("Intent tracking saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save intent tracking");
    } finally {
      setSaving(false);
    }
  };
  const toggleDay = (day: number) => patch({ active_weekdays: draft.active_weekdays.includes(day) ? draft.active_weekdays.filter((value) => value !== day) : [...draft.active_weekdays, day].sort() });
  return (
    <SettingsCard
      title="Intent tracking"
      icon={<Radar aria-hidden className="size-4 text-fg-muted" />}
      description={view.schedule_allowed ? "Watched accounts get a full check overnight. Check intent now on a record works whatever this says." : "Nightly runs don't fire in this environment. Check intent now still works."}
      save={editable ? { dirty, saving, onSave: save, onDiscard: discard } : undefined}
    >
      <div className="flex flex-wrap items-center gap-1.5 px-4 py-3 text-xs text-fg-muted">
        {SEGMENTS.map(([key, label]) => (
          <Tag key={key} className="tabular-nums">
            {label} {formatNumber(view.segments[key] ?? 0)}
          </Tag>
        ))}
        <span className="ml-1">{formatNumber(view.triggered)} waiting because something happened</span>
      </div>
      <SettingRow label="Nightly run">
        <Switch checked={draft.enabled} disabled={!editable} label={draft.enabled ? "On" : "Off"} onChange={(enabled) => patch({ enabled })} />
      </SettingRow>
      <SettingRow label="Starts at" description="Allow time to finish by 06:00. In the time zone below.">
        <Input type="time" aria-label="Starts at" value={draft.run_time} disabled={!editable} onChange={(event) => patch({ run_time: event.target.value })} className="w-32" />
      </SettingRow>
      <SettingRow label="Time zone">
        <Input aria-label="Time zone" value={draft.timezone} disabled={!editable} onChange={(event) => patch({ timezone: event.target.value })} className="w-full sm:w-56" />
      </SettingRow>
      <SettingRow label="Full checks a night" description="Active first, then hot, warm, long tail and clients; triggered checks go first within each. The rest roll to the next night.">
        <NumberField label="Full checks a night" value={draft.nightly_cap} min={1} max={1000} disabled={!editable} onChange={(nightly_cap) => patch({ nightly_cap })} />
      </SettingRow>
      <SettingRow stacked label="Active deals are checked on">
        <div className="flex flex-wrap gap-1">
          {WEEKDAYS.map((label, day) => (
            <label key={label} className="flex items-center gap-1 text-xs text-fg">
              <input type="checkbox" className="size-3.5 accent-accent" checked={draft.active_weekdays.includes(day)} disabled={!editable} onChange={() => toggleDay(day)} />
              {label}
            </label>
          ))}
        </div>
      </SettingRow>
      <SettingRow label="Hot accounts, every">
        <NumberField label="Hot accounts, every" value={draft.hot_every_days} min={1} max={365} unit="days" disabled={!editable} onChange={(hot_every_days) => patch({ hot_every_days })} />
      </SettingRow>
      <SettingRow label="Warm accounts, every">
        <NumberField label="Warm accounts, every" value={draft.warm_every_days} min={1} max={365} unit="days" disabled={!editable} onChange={(warm_every_days) => patch({ warm_every_days })} />
      </SettingRow>
      <SettingRow label="Long tail accounts, every" description="No owner and no deal, closed lost over a year ago, not a fit or churned.">
        <NumberField label="Long tail accounts, every" value={draft.longtail_every_days} min={1} max={365} unit="days" disabled={!editable} onChange={(longtail_every_days) => patch({ longtail_every_days })} />
      </SettingRow>
      <SettingRow label="Clients, every">
        <NumberField label="Clients, every" value={draft.client_every_days} min={1} max={365} unit="days" disabled={!editable} onChange={(client_every_days) => patch({ client_every_days })} />
      </SettingRow>
      <SettingRow label="Least time between checks, active" description="Triggered and manual checks ignore this.">
        <NumberField label="Least time between checks, active" value={draft.min_gap_active} min={0} max={90} unit="days" disabled={!editable} onChange={(min_gap_active) => patch({ min_gap_active })} />
      </SettingRow>
      <SettingRow label="Least time between checks, others" description="Triggered and manual checks ignore this.">
        <NumberField label="Least time between checks, others" value={draft.min_gap_other} min={0} max={365} unit="days" disabled={!editable} onChange={(min_gap_other) => patch({ min_gap_other })} />
      </SettingRow>
    </SettingsCard>
  );
}
