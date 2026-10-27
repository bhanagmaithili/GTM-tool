import { History } from "lucide-react";
import { useState } from "react";

import type { MeRead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { previewPodReport, sendPodReport, type PodPeriod, type PodQuery, type PodRun } from "@/shared/api/legacyReports";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { Button, Input, Segmented, Select, toast } from "@/shared/ui";
import { parseEmails } from "../emails";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { reportSend } from "./send";

const PERIODS: { value: PodPeriod; label: string }[] = [
  { value: "daily", label: "One sales day" },
  { value: "weekly", label: "Week to date" },
  { value: "month_to_date", label: "Month to date" },
  { value: "prior_quarter", label: "The 3 full months before" },
  { value: "custom", label: "Dates I choose" },
];

const today = () => new Date().toISOString().slice(0, 10);

/** Any pod report for any period: see it here first, then email it to one person. */
export function RunReportCard({ me }: { me: MeRead }) {
  const [query, setQuery] = useState<PodQuery>({ pod: "us", period: "month_to_date", date: today() });
  const [run, setRun] = useState<PodRun | null>(null);
  const [to, setTo] = useState(me.email);
  const [busy, setBusy] = useState(false);
  const custom = query.period === "custom";
  const ready = custom ? Boolean(query.start && query.end && query.start <= query.end) : Boolean(query.date);
  const change = (next: Partial<PodQuery>) => {
    setQuery({ ...query, ...next });
    setRun(null);
  };
  const preview = async () => {
    setBusy(true);
    try {
      setRun(await previewPodReport(query));
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't build that report");
    } finally {
      setBusy(false);
    }
  };
  const email = async () => {
    setBusy(true);
    await reportSend(() => sendPodReport(query, to.trim()));
    setBusy(false);
  };
  const validTo = parseEmails(to).emails.length === 1 && !parseEmails(to).invalid.length;
  const totals = (run?.rows ?? []).reduce(
    (sum, row) => ({ calls: sum.calls + row.calls, connected: sum.connected + row.connected_calls, meetings: sum.meetings + row.meetings_booked_calls }),
    { calls: 0, connected: 0, meetings: 0 },
  );

  return (
    <SettingsCard
      title="Run a report"
      icon={<History aria-hidden className="size-4 text-fg-muted" />}
      description="Any pod's call report for a past period. Nothing is sent until you email it."
    >
      <SettingRow label="Pod and period">
        <span className="flex flex-wrap items-center gap-2">
          <Segmented
            label="Pod"
            value={query.pod}
            onChange={(pod) => change({ pod })}
            options={[
              { value: "us", label: "US" },
              { value: "india", label: "India" },
            ]}
          />
          <Select aria-label="Period" value={query.period} onChange={(event) => change({ period: event.target.value as PodPeriod })} className="h-8 w-52">
            {PERIODS.map((period) => (
              <option key={period.value} value={period.value}>
                {period.label}
              </option>
            ))}
          </Select>
        </span>
      </SettingRow>
      <SettingRow label={custom ? "From and to" : "As of"} description={custom ? undefined : "The period is worked out from this sales day."}>
        {custom ? (
          <span className="flex flex-wrap items-center gap-2">
            <Input type="date" aria-label="From" value={query.start ?? ""} max={query.end} onChange={(event) => change({ start: event.target.value })} className="h-8 w-40" />
            <Input type="date" aria-label="To" value={query.end ?? ""} min={query.start} onChange={(event) => change({ end: event.target.value })} className="h-8 w-40" />
          </span>
        ) : (
          <Input type="date" aria-label="As of" value={query.date ?? ""} max={today()} onChange={(event) => change({ date: event.target.value })} className="h-8 w-40" />
        )}
      </SettingRow>
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <Button size="sm" variant="secondary" disabled={!ready || busy} onClick={() => void preview()}>
          {busy && !run ? "Building…" : "Preview"}
        </Button>
        {run ? (
          <>
            <Input type="email" aria-label="Email it to" value={to} onChange={(event) => setTo(event.target.value)} className="h-8 w-64" />
            <Button size="sm" variant="ghost" disabled={!validTo || busy} onClick={() => void email()}>
              Email it
            </Button>
          </>
        ) : null}
      </div>
      {run ? (
        <div className="px-4 pb-3">
          <p className="text-sm font-medium text-fg">{run.subject}</p>
          <p className="mb-2 text-xs text-fg-muted">{`${formatDay(run.period_start)} to ${formatDay(run.period_end)} · ${run.rows.length} reps`}</p>
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full text-sm tabular-nums">
              <thead className="bg-surface-raised text-left text-xs text-fg-muted">
                <tr>
                  <th className="px-3 py-1.5 font-medium">Rep</th>
                  <th className="px-3 py-1.5 text-right font-medium">Calls</th>
                  <th className="px-3 py-1.5 text-right font-medium">Connected</th>
                  <th className="px-3 py-1.5 text-right font-medium">Meetings booked</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {run.rows.map((row) => (
                  <tr key={row.rep_name}>
                    <td className="px-3 py-1.5 text-fg">{row.rep_name}</td>
                    <td className="px-3 py-1.5 text-right">{formatNumber(row.calls)}</td>
                    <td className="px-3 py-1.5 text-right">{formatNumber(row.connected_calls)}</td>
                    <td className="px-3 py-1.5 text-right">{formatNumber(row.meetings_booked_calls)}</td>
                  </tr>
                ))}
                <tr className="font-medium">
                  <td className="px-3 py-1.5 text-fg">Team</td>
                  <td className="px-3 py-1.5 text-right">{formatNumber(totals.calls)}</td>
                  <td className="px-3 py-1.5 text-right">{formatNumber(totals.connected)}</td>
                  <td className="px-3 py-1.5 text-right">{formatNumber(totals.meetings)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </SettingsCard>
  );
}
