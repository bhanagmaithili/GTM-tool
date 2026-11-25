import { Send } from "lucide-react";
import { useState } from "react";

import type { MeRead } from "@/shared/api/generated/model";
import { sendPodReport, type PodSchedule } from "@/shared/api/legacyReports";
import { Button, ErrorState, Select, Skeleton, Switch, Tag } from "@/shared/ui";
import { TimeOfDay, TimezoneSelect } from "../ui/fields";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { DeliveryRows, TimingRows } from "./ScheduleRows";
import { reportSend } from "./send";
import { useSchedule } from "./useSchedule";

const DAYS = [
  { key: "mon", label: "Monday" },
  { key: "tue", label: "Tuesday" },
  { key: "wed", label: "Wednesday" },
  { key: "thu", label: "Thursday" },
  { key: "fri", label: "Friday" },
  { key: "sat", label: "Saturday" },
  { key: "sun", label: "Sunday" },
];

interface Props {
  pod: "us" | "india";
  canEdit: boolean;
  me: MeRead;
}

/** A pod's daily call report: when it goes out, which calls count for the day, who gets it, and a test before it does. */
export function PodReportCard({ pod, canEdit, me }: Props) {
  const name = pod === "us" ? "US pod call report" : "India pod call report";
  const schedule = useSchedule<PodSchedule>(pod, name);
  const [busy, setBusy] = useState(false);
  if (schedule.query.isLoading) return <Skeleton className="h-64" />;
  const s = schedule.draft;
  if (schedule.query.error || !s) return <ErrorState title={`Couldn't load the ${name}`} />;
  const patch = schedule.patch;
  const disabled = !canEdit;
  const live = schedule.query.data;

  const send = async (to?: string) => {
    if (!to && !window.confirm(`Send today's ${name} to everyone on its list now (${live?.recipients.length ?? 0} people)? Outside production only the test addresses get it.`))
      return;
    setBusy(true);
    await reportSend(() => sendPodReport({ pod, period: "daily" }, to));
    setBusy(false);
  };

  return (
    <SettingsCard
      id={`report-${pod}`}
      title={name}
      icon={<Send aria-hidden className="size-4 text-fg-muted" />}
      status={live?.enabled ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}
      description="Each rep's calls, connected calls and meetings booked for the sales day, by email."
      actions={
        canEdit ? (
          <>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void send(me.email)}>
              Send me a test
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void send()}>
              Send to the list now
            </Button>
          </>
        ) : undefined
      }
      save={{ dirty: schedule.dirty, saving: schedule.saving, onSave: () => void schedule.save(), onDiscard: schedule.discard, disabled: schedule.invalid, label: "Save report" }}
      readOnlyNote={canEdit ? undefined : "Admins, or roles with Manage pod reports, can change this report."}
    >
      <TimingRows s={s} patch={patch} disabled={disabled} what="report" />
      <SettingRow label="Sales day ends at" description="Calls before this time count toward the previous day's report.">
        <span className="flex flex-wrap items-center gap-2">
          <TimeOfDay
            label="Sales day ends at"
            hour={s.cutoff_hour}
            minute={s.cutoff_minute ?? 0}
            disabled={disabled}
            onChange={(cutoff_hour, cutoff_minute) => patch({ cutoff_hour, cutoff_minute })}
          />
          <TimezoneSelect label="Sales day time zone" value={s.cutoff_timezone} disabled={disabled} onChange={(cutoff_timezone) => patch({ cutoff_timezone })} />
        </span>
      </SettingRow>
      <SettingRow label="Date shown on the report" description="The subject and title carry the sales day as it is in this time zone.">
        <TimezoneSelect label="Report date time zone" value={s.report_label_timezone} disabled={disabled} onChange={(report_label_timezone) => patch({ report_label_timezone })} />
      </SettingRow>
      <SettingRow label="Weekly summary" description="On this day the week's summary goes out as well as the daily report.">
        <Select
          aria-label="Weekly summary day"
          value={s.weekly_report_day}
          disabled={disabled}
          onChange={(event) => patch({ weekly_report_day: event.target.value })}
          className="h-8 w-40"
        >
          {DAYS.map((day) => (
            <option key={day.key} value={day.key}>
              {day.label}
            </option>
          ))}
        </Select>
      </SettingRow>
      <SettingRow label="Skip weekends" description="No daily report for a Saturday or Sunday sales day.">
        <Switch checked={s.skip_weekends} disabled={disabled} label="Skip weekend sales days" onChange={(skip_weekends) => patch({ skip_weekends })} />
      </SettingRow>
      {pod === "us" ? (
        <SettingRow label="One email for both pods" description="The US pod's email gets an India Pod section on the same sales day, and goes to both recipient lists, each person once. The India pod's own email is paused while this is on. It needs the US pod on the classic report, not the rebuilt one.">
          <Switch checked={Boolean(s.include_india)} disabled={disabled} label="Include the India pod in this email" onChange={(include_india) => patch({ include_india })} />
        </SettingRow>
      ) : null}
      <DeliveryRows s={s} patch={patch} disabled={disabled} onValid={schedule.onValid} />
    </SettingsCard>
  );
}
