import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import type { ReportEmail, ReportSwitchKey as ReportKey } from "@/shared/api/generated/model";
import { usePreviewActivityReport, usePreviewDigest, usePreviewPodReport } from "@/shared/api/generated/reports/reports";
import { isApiError } from "@/shared/api/http";
import { previewDigest, previewPodReport, previewTeamActivity, type Days, type PodPeriod } from "@/shared/api/legacyReports";
import { formatDay } from "@/shared/lib/format";
import { Dialog, ErrorState, Input, Select, Skeleton } from "@/shared/ui";
import { CompareTable } from "./CompareTable";
import { compareRows } from "./comparison";

const PERIODS: { value: PodPeriod; label: string }[] = [
  { value: "daily", label: "One sales day" },
  { value: "weekly", label: "Week to date" },
  { value: "month_to_date", label: "Month to date" },
  { value: "prior_quarter", label: "The 3 full months before" },
  { value: "custom", label: "Dates I choose" },
];

function Email({ email }: { email: ReportEmail }) {
  return (
    <div className="mt-4 flex flex-col gap-1.5">
      <p className="text-sm font-medium text-fg">{`The rebuilt email: ${email.subject}`}</p>
      <iframe title="The rebuilt email" sandbox="" srcDoc={email.html} className="h-[55vh] w-full rounded-md border border-line bg-surface" />
    </div>
  );
}

function Classic({ error, admin }: { error: unknown; admin?: boolean }) {
  const message = isApiError(error) && error.status === 403 ? (admin ? "Only admins can see the classic numbers." : "You can't see the classic numbers.") : "The classic numbers didn't load.";
  return <p className="rounded-md border border-line px-3 py-2 text-sm text-fg-muted">{message}</p>;
}

function DaysFields({ value, onChange }: { value?: Days; onChange: (days: Days) => void }) {
  return (
    <span className="flex flex-wrap items-center gap-2">
      <Input type="date" aria-label="From" value={value?.start ?? ""} max={value?.end} onChange={(event) => onChange({ start: event.target.value, end: value?.end ?? event.target.value })} className="h-8 w-40" />
      <Input type="date" aria-label="To" value={value?.end ?? ""} min={value?.start} onChange={(event) => onChange({ start: value?.start ?? event.target.value, end: event.target.value })} className="h-8 w-40" />
    </span>
  );
}

function PodCompare({ pod }: { pod: "us" | "india" }) {
  const [type, setType] = useState<PodPeriod>("daily");
  const [date, setDate] = useState("");
  const [days, setDays] = useState<Days>();
  const custom = type === "custom";
  const ready = !custom || Boolean(days?.start && days.end && days.start <= days.end);
  const rebuilt = usePreviewPodReport(pod, custom ? { type, start: days?.start, end: days?.end } : { type, ...(date ? { date } : {}) }, { query: { enabled: ready } });
  const period = rebuilt.data?.report.period;
  const classic = useQuery({
    queryKey: ["settings-classic-pod", pod, period?.type, period?.start, period?.end],
    queryFn: () => previewPodReport(period?.type === "custom" ? { pod, period: "custom", start: period.start, end: period.end } : { pod, period: type, date: period?.end }),
    enabled: Boolean(period),
    retry: false,
  });
  return (
    <div className="flex flex-col gap-3">
      <span className="flex flex-wrap items-center gap-2">
        <Select aria-label="Period" value={type} onChange={(event) => setType(event.target.value as PodPeriod)} className="h-8 w-52">
          {PERIODS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </Select>
        {custom ? (
          <DaysFields value={days} onChange={setDays} />
        ) : (
          <Input type="date" aria-label="Sales day" value={date || period?.end || ""} onChange={(event) => setDate(event.target.value)} className="h-8 w-40" />
        )}
        {period ? <span className="text-xs text-fg-muted">{`${formatDay(period.start)} to ${formatDay(period.end)}`}</span> : null}
      </span>
      {rebuilt.isLoading || (classic.isLoading && Boolean(period)) ? <Skeleton className="h-48" /> : null}
      {rebuilt.error ? <ErrorState title="The rebuilt report didn't build" /> : null}
      {classic.error ? <Classic error={classic.error} /> : null}
      {rebuilt.data && classic.data ? (
        <CompareTable
          label="Rep"
          columns={["Calls", "Connected", "Booked"]}
          rows={compareRows(classic.data.rows, rebuilt.data.report.rows, { classic: (r) => r.rep_name, rebuilt: (r) => r.name }, [
            { label: "Calls", classic: (r) => r.calls, rebuilt: (r) => r.calls },
            { label: "Connected", classic: (r) => r.connected_calls, rebuilt: (r) => r.connected },
            { label: "Booked", classic: (r) => r.meetings_booked_calls, rebuilt: (r) => r.booked },
          ])}
        />
      ) : null}
      {rebuilt.data ? <Email email={rebuilt.data.email} /> : null}
    </div>
  );
}

function WeeklyCompare({ report }: { report: "digest" | "activity" }) {
  const [days, setDays] = useState<Days>();
  const params = days ? { start: days.start, end: days.end } : undefined;
  const ready = !days || days.start <= days.end;
  const digest = usePreviewDigest(params, { query: { enabled: ready && report === "digest" } });
  const activity = usePreviewActivityReport(params, { query: { enabled: ready && report === "activity" } });
  const rebuilt = report === "digest" ? digest : activity;
  const period = rebuilt.data?.report.period;
  const span = period ? { start: period.start, end: period.end } : undefined;
  const classicDigest = useQuery({ queryKey: ["settings-classic-digest", span], queryFn: () => previewDigest(span), enabled: report === "digest" && Boolean(span), retry: false });
  const classicActivity = useQuery({
    queryKey: ["settings-classic-activity", span],
    queryFn: () => previewTeamActivity(span ?? { start: "", end: "" }),
    enabled: report === "activity" && Boolean(span),
    retry: false,
  });
  const classic = report === "digest" ? classicDigest : classicActivity;
  return (
    <div className="flex flex-col gap-3">
      <span className="flex flex-wrap items-center gap-2">
        <DaysFields value={days ?? span} onChange={setDays} />
        <span className="text-xs text-fg-muted">Last full week, Monday to Sunday, unless you pick other days.</span>
      </span>
      {rebuilt.isLoading || (classic.isLoading && Boolean(span)) ? <Skeleton className="h-48" /> : null}
      {rebuilt.error ? <ErrorState title="The rebuilt report didn't build" /> : null}
      {classic.error ? <Classic error={classic.error} admin /> : null}
      {digest.data && classicDigest.data ? (
        <CompareTable
          label="Section"
          total={false}
          columns={["Rows"]}
          rows={[
            { name: "Stage moves", values: [{ classic: classicDigest.data.stage_changes, rebuilt: digest.data.report.moves.length }] },
            { name: "Accounts flagged", values: [{ classic: classicDigest.data.account_status_changes, rebuilt: digest.data.report.accounts.length }] },
            { name: "Prospects marked DND", values: [{ classic: classicDigest.data.prospect_dnd, rebuilt: digest.data.report.prospects.length }] },
            { name: "Imports", values: [{ classic: classicDigest.data.imports, rebuilt: digest.data.report.imports.length }] },
          ]}
        />
      ) : null}
      {activity.data && classicActivity.data ? (
        <CompareTable
          label="Rep"
          columns={["Calls", "Connected", "Emails sent", "Replies", "LinkedIn"]}
          rows={compareRows(classicActivity.data.rows, activity.data.report.rows, { classic: (r) => r.rep_name, rebuilt: (r) => r.name }, [
            { label: "Calls", classic: (r) => r.calls, rebuilt: (r) => r.calls },
            { label: "Connected", classic: (r) => r.connected_calls, rebuilt: (r) => r.connected },
            { label: "Emails sent", classic: (r) => r.emails_sent, rebuilt: (r) => r.emails_sent },
            { label: "Replies", classic: (r) => r.replies, rebuilt: (r) => r.replies },
            { label: "LinkedIn", classic: (r) => r.linkedin, rebuilt: (r) => r.linkedin },
          ])}
        />
      ) : null}
      {rebuilt.data ? <Email email={rebuilt.data.email} /> : null}
    </div>
  );
}

/** The same period counted the classic way and the rebuilt way, with the rebuilt email as it would arrive. Nothing is sent. */
export function CompareDialog({ report, name, onClose }: { report: ReportKey; name: string; onClose: () => void }) {
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`${name}: classic and rebuilt`}
      description="The same period counted both ways: classic → rebuilt where they differ. Nothing is sent or changed."
      className="w-[min(60rem,calc(100vw-2rem))]"
    >
      {report === "us" || report === "india" ? <PodCompare pod={report} /> : <WeeklyCompare report={report} />}
    </Dialog>
  );
}
