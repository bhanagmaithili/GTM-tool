import { useQuery } from "@tanstack/react-query";
import { Eye, Newspaper } from "lucide-react";
import { useState } from "react";

import type { MeRead } from "@/shared/api/generated/model";
import { previewDigest, sendDigest, sendTeamActivityTest, type Schedule } from "@/shared/api/legacyReports";
import { formatDay } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { DeliveryRows, TimingRows } from "./ScheduleRows";
import { reportSend } from "./send";
import { useSchedule } from "./useSchedule";

const REPORTS = {
  digest: {
    name: "Weekly CRM digest",
    description: "Last week's stage moves, account status changes, do-not-contact prospects and imports, in one email.",
  },
  activity: {
    name: "Team activity report",
    description: "Each rep's calls, emails, LinkedIn touches and meetings for last week. LinkedIn counts only what reps logged.",
  },
} as const;

/** The digest exactly as it would arrive, in a sandboxed frame. */
function DigestPreview({ onClose }: { onClose: () => void }) {
  const preview = useQuery({ queryKey: ["settings-digest-preview"], queryFn: previewDigest, staleTime: 0 });
  const p = preview.data;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={p?.subject ?? "Weekly CRM digest"}
      description={
        p
          ? `${formatDay(p.period_start)} to ${formatDay(p.period_end)} · ${p.stage_changes} stage moves · ${p.account_status_changes} account changes · ${p.imports} imports`
          : undefined
      }
      className="w-[min(52rem,calc(100vw-2rem))]"
    >
      {preview.isLoading ? (
        <Skeleton className="h-[60vh]" />
      ) : preview.error || !p ? (
        <ErrorState title="Couldn't build the preview" />
      ) : (
        <iframe title="Digest preview" sandbox="" srcDoc={p.html_body} className="h-[60vh] w-full rounded-md border border-line bg-surface" />
      )}
    </Dialog>
  );
}

interface Props {
  report: keyof typeof REPORTS;
  canEdit: boolean;
  me: MeRead;
}

/** A weekly email report: when it goes out, who gets it, and a preview or a test copy first. */
export function WeeklyReportCard({ report, canEdit, me }: Props) {
  const { name, description } = REPORTS[report];
  const schedule = useSchedule<Schedule>(report, name);
  const [busy, setBusy] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  if (schedule.query.isLoading) return <Skeleton className="h-64" />;
  const s = schedule.draft;
  if (schedule.query.error || !s) return <ErrorState title={`Couldn't load the ${name.toLowerCase()}`} />;
  const live = schedule.query.data;

  const send = async (toList: boolean) => {
    if (
      toList &&
      !window.confirm(`Send the ${name.toLowerCase()} to everyone on its list now (${live?.recipients.length ?? 0} people)? Outside production only the test addresses get it.`)
    )
      return;
    setBusy(true);
    await reportSend(() => (report === "activity" ? sendTeamActivityTest() : sendDigest(toList ? undefined : me.email)));
    setBusy(false);
  };

  return (
    <SettingsCard
      id={`report-${report}`}
      title={name}
      icon={<Newspaper aria-hidden className="size-4 text-fg-muted" />}
      status={live?.enabled ? <Tag color="green">On</Tag> : <Tag>Off</Tag>}
      description={description}
      actions={
        <>
          {report === "digest" && canEdit ? (
            <Button size="sm" variant="ghost" onClick={() => setPreviewing(true)}>
              <Eye /> Preview
            </Button>
          ) : null}
          {report === "activity" || canEdit ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void send(false)}>
              Send me a test
            </Button>
          ) : null}
          {report === "digest" && canEdit ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void send(true)}>
              Send to the list now
            </Button>
          ) : null}
        </>
      }
      save={{ dirty: schedule.dirty, saving: schedule.saving, onSave: () => void schedule.save(), onDiscard: schedule.discard, disabled: schedule.invalid, label: "Save report" }}
      readOnlyNote={canEdit ? undefined : "Only admins can change this report."}
    >
      <TimingRows s={s} patch={schedule.patch} disabled={!canEdit} what={report === "digest" ? "digest" : "report"} />
      <DeliveryRows s={s} patch={schedule.patch} disabled={!canEdit} onValid={schedule.onValid} />
      {previewing ? <DigestPreview onClose={() => setPreviewing(false)} /> : null}
    </SettingsCard>
  );
}
