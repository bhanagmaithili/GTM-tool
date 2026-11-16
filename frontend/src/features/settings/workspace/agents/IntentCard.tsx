import { useQueryClient } from "@tanstack/react-query";
import { Radar } from "lucide-react";
import { useState } from "react";

import { getGetIntentSettingsQueryKey, saveIntentSettings, useGetIntentSettings } from "@/shared/api/generated/intent/intent";
import type { IntentSettings } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Input, Skeleton, Switch, Tag, toast } from "@/shared/ui";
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
// What set each flag off, in words.
const REASONS: Record<string, string> = {
  recotap: "Recotap",
  crm_engagement: "email or meeting",
  approved: "approved to the backlog",
  entered_stage: "stage moved",
  mql_gate: "new MQL",
  salesnav: "Sales Navigator",
  signado: "Signado",
  linkedin_post: "LinkedIn post",
  events: "event",
  champion_moved: "champion moved",
  manual: "Check now",
};

function reasons(counts: Record<string, number> | undefined): string[] {
  return Object.entries(counts ?? {})
    .sort((a, b) => b[1] - a[1])
    .map(([reason, count]) => `${formatNumber(count)} ${REASONS[reason] ?? reason.replace(/_/g, " ")}`);
}

export function IntentCard() {
  const queryClient = useQueryClient();
  const query = useGetIntentSettings();
  const { draft, patch, dirty, discard } = useDraft<IntentSettings>(query.data?.settings);
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState<boolean | null>(null);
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
  const signalsOn = view.settings.marketing_signals_enabled;
  const setSignals = async (on: boolean) => {
    setSaving(true);
    try {
      queryClient.setQueryData(getGetIntentSettingsQueryKey(), await saveIntentSettings({ marketing_signals_enabled: on }));
      toast.success(on ? "Marketing signals are on" : "Marketing signals are off");
      setConfirming(null);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't change marketing signals");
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
        <span className="ml-1">
          {formatNumber(view.triggered)} waiting because something happened in the last week
          {reasons(view.triggered_by).length ? `: ${reasons(view.triggered_by).join(", ")}` : ""}
        </span>
        {view.stale_flags ? <span className="ml-1">· {formatNumber(view.stale_flags)} flags older than a week, not counted</span> : null}
        {view.check_failing ? <Tag className="ml-1 tabular-nums">{formatNumber(view.check_failing)} check failing</Tag> : null}
      </div>
      <SettingRow label="Marketing signals" description="When on: replies uploaded under Marketing > Newsletter replies become reply tasks, and Recotap rows show on the account timeline for everyone who can see the account. Nothing is sent to anyone. Off by default.">
        <Switch checked={signalsOn} disabled={!editable || saving} label={signalsOn ? "On" : "Off"} onChange={(on) => setConfirming(on)} />
      </SettingRow>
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
      {confirming !== null ? (
        <Dialog open onOpenChange={(o) => !o && setConfirming(null)} title={confirming ? "Turn marketing signals on?" : "Turn marketing signals off?"}
          description={confirming ? "Uploaded newsletter replies will create reply tasks, and Recotap rows will appear on the account timeline for everyone who can see the account. Nothing is sent to anyone." : "New uploads and marketing events will be ignored and nothing will be stored. Tasks and rows already created stay."}
          footer={<><Button onClick={() => setConfirming(null)}>Cancel</Button><Button variant="primary" loading={saving} onClick={() => void setSignals(confirming)}>{confirming ? "Turn on" : "Turn off"}</Button></>}>
          <span />
        </Dialog>
      ) : null}
    </SettingsCard>
  );
}
