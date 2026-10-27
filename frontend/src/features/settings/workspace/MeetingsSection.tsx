import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { isApiError } from "@/shared/api/http";
import { meetingPrep, runMeetingPrep, setMeetingPrep, type MeetingPrep } from "@/shared/api/legacySettings";
import { Button, ErrorState, Input, Segmented, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { NumberField, TimezoneSelect } from "../ui/fields";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const KEY = ["settings-meeting-prep"];
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Pre-meeting briefs: research prepared ahead of each prospect meeting and emailed to its owner. */
export function MeetingsSection({ canEdit, me }: SectionProps) {
  const queryClient = useQueryClient();
  const prep = useQuery({ queryKey: KEY, queryFn: meetingPrep });
  const { draft, patch, dirty, discard, commit } = useDraft<MeetingPrep>(prep.data);
  const [running, setRunning] = useState(false);
  if (prep.isLoading) return <Skeleton className="h-96" />;
  if (prep.error || !draft) return <ErrorState title="Couldn't load meeting prep" />;
  const s = draft;
  const daily = s.send_mode === "daily_time";
  const isAdmin = me.is_admin && !me.impersonated_by;

  const onSave = async () => {
    try {
      const saved = await setMeetingPrep({ ...s, generate_hours_before: Math.max(s.generate_hours_before, s.send_hours_before) });
      commit(saved);
      queryClient.setQueryData(KEY, saved);
      toast.success("Meeting prep saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save meeting prep");
    }
  };
  const runNow = async () => {
    if (!window.confirm("Check upcoming meetings now? Briefs that are due are emailed to their owners right away.")) return;
    setRunning(true);
    try {
      const result = await runMeetingPrep();
      toast.success(`Checked ${plural(result.checked, "meeting")}`, { description: `${result.generated} researched · ${result.emailed} emailed · ${result.skipped} skipped` });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't run meeting prep");
    } finally {
      setRunning(false);
    }
  };

  return (
    <SettingsCard
      title="Pre-meeting briefs"
      icon={<CalendarClock aria-hidden className="size-4 text-fg-muted" />}
      status={prep.data?.enabled ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}
      description={
        <>
          {"Before each prospect meeting, the CRM researches the account and emails the owner a brief. Briefs go out from the "}
          <Link to="/settings/integrations" className="text-fg underline-offset-2 hover:underline">
            report sender mailbox
          </Link>
          .
        </>
      }
      actions={
        isAdmin ? (
          <Button size="sm" variant="ghost" onClick={() => void runNow()} disabled={running || !prep.data?.enabled || dirty}>
            <Play /> {running ? "Checking…" : "Run now"}
          </Button>
        ) : undefined
      }
      save={{ dirty, onSave: () => void onSave(), onDiscard: discard, label: "Save meeting prep" }}
      readOnlyNote={canEdit ? (prep.data?.enabled ? undefined : "Run now works once briefs are switched on and saved.") : "Only admins can change meeting prep."}
    >
      <SettingRow label="Send briefs automatically" description="Off: nothing is prepared or sent on its own; a brief can still be prepared by hand from the meeting.">
        <Switch checked={s.enabled} disabled={!canEdit} label="Send briefs automatically" onChange={(enabled) => patch({ enabled })} />
      </SettingRow>
      <SettingRow label="When briefs go out">
        <Segmented
          label="When briefs go out"
          value={s.send_mode}
          disabled={!canEdit || !s.enabled}
          onChange={(send_mode) => patch({ send_mode })}
          options={[
            { value: "hours_before", label: "Before each meeting" },
            { value: "daily_time", label: "Once a day" },
          ]}
        />
      </SettingRow>
      {daily ? (
        <SettingRow label="Daily send time" description="One email a day with briefs for the meetings coming up.">
          <span className="flex flex-wrap items-center gap-2">
            <Input
              type="time"
              aria-label="Daily send time"
              value={s.send_time}
              disabled={!canEdit || !s.enabled}
              onChange={(event) => patch({ send_time: event.target.value })}
              className="h-8 w-28"
            />
            <TimezoneSelect label="Daily send time zone" value={s.timezone} disabled={!canEdit || !s.enabled} onChange={(timezone) => patch({ timezone })} />
          </span>
        </SettingRow>
      ) : null}
      <SettingRow
        label={daily ? "Meetings covered" : "Send"}
        description={daily ? "Each daily email covers meetings starting within this many hours." : "How long before the meeting the brief arrives."}
      >
        <NumberField
          label={daily ? "Hours ahead the daily email covers" : "Hours before the meeting"}
          value={s.send_hours_before}
          min={1}
          max={168}
          unit={daily ? "hours ahead" : "hours before"}
          disabled={!canEdit || !s.enabled}
          onChange={(send_hours_before) => patch({ send_hours_before, generate_hours_before: Math.max(s.generate_hours_before, send_hours_before) })}
        />
      </SettingRow>
      <SettingRow label="Start researching" description="Research starts this early so the brief is ready in time. At least the send time above.">
        <NumberField
          label="Hours before the meeting research starts"
          value={s.generate_hours_before}
          min={s.send_hours_before}
          max={168}
          unit="hours before"
          disabled={!canEdit || !s.enabled}
          onChange={(generate_hours_before) => patch({ generate_hours_before })}
        />
      </SettingRow>
      <SettingRow label="Research meetings that have none" description="Off: only meetings someone already researched get a brief.">
        <Switch
          checked={s.auto_generate_if_missing}
          disabled={!canEdit || !s.enabled}
          label="Research meetings that have none"
          onChange={(auto_generate_if_missing) => patch({ auto_generate_if_missing })}
        />
      </SettingRow>
    </SettingsCard>
  );
}
