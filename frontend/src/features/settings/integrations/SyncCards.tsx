import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Video } from "lucide-react";

import { isApiError } from "@/shared/api/http";
import { setSyncSchedule, syncSchedule, syncTldvNow, zippyCalendarConnectUrl, type SyncSchedule } from "@/shared/api/legacyIntegrations";
import { formatRelative } from "@/shared/lib/format";
import { Button, Input, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import { NumberField } from "../ui/fields";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

type Tldv = Pick<SyncSchedule, "tldv_sync_enabled" | "tldv_sync_interval_minutes" | "tldv_page_size">;

/** Meeting recordings and transcripts from tl;dv, pulled onto the meetings they belong to. */
export function TldvCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const schedule = useQuery({ queryKey: ["settings-sync-schedule"], queryFn: syncSchedule });
  const d = schedule.data;
  const { draft, patch, dirty, discard, commit } = useDraft<Tldv>(
    d ? { tldv_sync_enabled: d.tldv_sync_enabled, tldv_sync_interval_minutes: Math.max(5, d.tldv_sync_interval_minutes), tldv_page_size: d.tldv_page_size } : undefined,
  );
  if (schedule.isLoading || !draft) return <Skeleton className="h-48" />;
  const onSave = async () => {
    try {
      const saved = await setSyncSchedule(draft);
      queryClient.setQueryData(["settings-sync-schedule"], saved);
      commit({ tldv_sync_enabled: saved.tldv_sync_enabled, tldv_sync_interval_minutes: Math.max(5, saved.tldv_sync_interval_minutes), tldv_page_size: saved.tldv_page_size });
      toast.success("tl;dv sync saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save tl;dv sync");
    }
  };
  const syncNow = async () => {
    try {
      await syncTldvNow();
      toast.success("tl;dv check queued", { description: `It runs within a minute, unless sync is off or a check ran in the last ${draft.tldv_sync_interval_minutes} minutes.` });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start a tl;dv check");
    }
  };

  return (
    <SettingsCard
      title="tl;dv recordings"
      icon={<Video aria-hidden className="size-4 text-fg-muted" />}
      status={d?.tldv_sync_enabled ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}
      description="New meeting recordings and transcripts are pulled from tl;dv and attached to their meetings."
      actions={
        canEdit ? (
          <Button size="sm" variant="ghost" disabled={!d?.tldv_sync_enabled} onClick={() => void syncNow()}>
            Check now
          </Button>
        ) : undefined
      }
      save={{ dirty, onSave: () => void onSave(), onDiscard: discard, label: "Save tl;dv sync" }}
      readOnlyNote={canEdit ? undefined : "Only admins can change tl;dv sync."}
    >
      <SettingRow label="Pull recordings" description={d?.tldv_last_synced_at ? `Last checked ${formatRelative(d.tldv_last_synced_at)}.` : "Not checked yet."}>
        <Switch checked={draft.tldv_sync_enabled} disabled={!canEdit} label="Pull recordings from tl;dv" onChange={(tldv_sync_enabled) => patch({ tldv_sync_enabled })} />
      </SettingRow>
      <SettingRow label="Check every" description="Checks are cheap; the scheduler runs every 5 minutes, so less than that has no effect.">
        <NumberField
          label="Minutes between tl;dv checks"
          value={draft.tldv_sync_interval_minutes}
          min={5}
          max={60}
          unit="minutes"
          disabled={!canEdit || !draft.tldv_sync_enabled}
          onChange={(tldv_sync_interval_minutes) => patch({ tldv_sync_interval_minutes })}
        />
      </SettingRow>
      <SettingRow label="Recordings per request" description="How many meetings each request to tl;dv asks for.">
        <NumberField
          label="Recordings per tl;dv request"
          value={draft.tldv_page_size}
          min={5}
          max={50}
          disabled={!canEdit || !draft.tldv_sync_enabled}
          onChange={(tldv_page_size) => patch({ tldv_page_size })}
        />
      </SettingRow>
    </SettingsCard>
  );
}

/** The shared calendar Zippy reads to remind AEs of their day's meetings. */
export function ZippyCalendarCard({ canEdit }: { canEdit: boolean }) {
  const connect = async () => {
    try {
      window.location.href = (await zippyCalendarConnectUrl()).url;
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't start the Google connection");
    }
  };
  return (
    <SettingsCard
      title="Zippy's calendar"
      icon={<CalendarDays aria-hidden className="size-4 text-fg-muted" />}
      description="The Google calendar Zippy reads for each AE's morning meeting reminder. Connect it once, signed in as Zippy's mailbox; reconnect if reminders stop."
      actions={
        canEdit ? (
          <Button size="sm" variant="secondary" onClick={() => void connect()}>
            Connect calendar
          </Button>
        ) : undefined
      }
      readOnlyNote={canEdit ? undefined : "Only admins can connect Zippy's calendar."}
    />
  );
}
