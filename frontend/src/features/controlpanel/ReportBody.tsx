import { useState } from "react";

import { useControlChangeReport, useControlReportConfig, useControlReportPreview } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { MotionSummary } from "@/shared/api/generated/model";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { PersonChoice, problem, useRefreshPlan } from "./forms";
import type { Period } from "./useUiState";

/** One motion's summary, the same shape in its report and in the Friday review: verdict status, done and overdue by owner, what waits, what is badly late. */
export function SummaryBody({ s, show }: { s: MotionSummary; show: string[] }) {
  return (
    <div className="flex flex-col gap-3 text-sm">
      {show.includes("verdict") ? (
        <p>Verdict: <span className="font-medium">{s.verdict_label ?? "Not reviewed yet"}</span>{s.verdict_reason ? `. ${s.verdict_reason}` : ""} {s.verdict_due ? <Tag color="amber">Due for review</Tag> : null}</p>
      ) : null}
      {show.includes("owners") ? (
        <div>
          <div className="text-xs font-medium text-fg-muted">Done, due and overdue by owner</div>
          {s.owners.length === 0 ? <p className="text-fg-muted">No items fall in this period.</p> : (
            <ul>{s.owners.map((o, i) => <li key={o.owner?.id ?? i}>{o.owner?.name ?? "No owner"}: {o.done} done, {o.due} due{o.overdue ? <>, <span className="font-medium text-red-600">{o.overdue} overdue</span></> : ", 0 overdue"}</li>)}</ul>
          )}
        </div>
      ) : null}
      {show.includes("waiting") ? (
        <div>
          <div className="text-xs font-medium text-fg-muted">Waiting for approval (time to approve is not recorded yet, so this is the wait so far)</div>
          {s.waiting.length === 0 ? <p className="text-fg-muted">Nothing is waiting.</p> : <ul>{s.waiting.map((w) => <li key={w.id}>{w.title}, {w.owner?.name ?? "no owner"}, approver {w.approver?.name ?? "none"}: {w.waited_days} {w.waited_days === 1 ? "day" : "days"}</li>)}</ul>}
        </div>
      ) : null}
      {show.includes("escalations") ? (
        <div>
          <div className="text-xs font-medium text-fg-muted">Escalations (more than 7 days overdue)</div>
          {s.escalations.length === 0 ? <p className="text-fg-muted">None.</p> : <ul>{s.escalations.map((e) => <li key={e.id}>{e.title}, {e.owner?.name ?? "no owner"}: {e.days_overdue} days overdue</li>)}</ul>}
        </div>
      ) : null}
    </div>
  );
}

/** Section 8 of a motion page: what its report holds, who it is for (nothing is sent), and the report as it reads now. Admins edit it under Edit plan. */
export function ReportBody({ motionKey, period, editing }: { motionKey: string; period: Period; editing: boolean }) {
  const config = useControlReportConfig(motionKey);
  const preview = useControlReportPreview(motionKey, { period });
  const refresh = useRefreshPlan();
  const change = useControlChangeReport({ mutation: { onSuccess: () => { toast.success("Report saved"); void refresh(); }, onError: (e) => toast.error(problem(e, "It didn't save. Try again.")) } });
  const [person, setPerson] = useState("");
  if (config.isPending || preview.isPending) return <Skeleton className="h-16 w-full" />;
  if (!config.data || !preview.data) return <p className="text-sm text-fg-muted">Couldn't load the report.</p>;
  const c = config.data;
  const toggle = (key: string) => change.mutate({ key: motionKey, data: { sections: c.sections.includes(key) ? c.sections.filter((k) => k !== key) : [...c.sections, key] } });
  const recipients = c.recipients.map((r) => r.id);
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm">Holds: {c.sections.length ? c.sections.map((k) => c.section_labels[k]).join("; ") : "nothing"}. For: {c.recipients.length ? c.recipients.map((r) => r.name).join(", ") : "no one yet"}. Nothing is sent to them yet.</p>
      {editing ? (
        <div className="flex flex-col gap-2">
          <div role="group" aria-label="What the report holds" className="flex flex-wrap gap-2">
            {Object.entries(c.section_labels).map(([k, label]) => <Button key={k} size="sm" variant={c.sections.includes(k) ? "primary" : "secondary"} aria-pressed={c.sections.includes(k)} disabled={change.isPending} onClick={() => toggle(k)}>{label}</Button>)}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <PersonChoice label="Add a recipient" value={person} onChange={setPerson} none="Add a recipient" />
            <Button size="sm" disabled={!person || recipients.includes(person) || change.isPending} onClick={() => { change.mutate({ key: motionKey, data: { recipients: [...recipients, person] } }); setPerson(""); }}>Add</Button>
            {c.recipients.map((r) => <Button key={r.id} size="sm" variant="ghost" aria-label={`Remove ${r.name} from the report`} onClick={() => change.mutate({ key: motionKey, data: { recipients: recipients.filter((i) => i !== r.id) } })}>Remove {r.name}</Button>)}
          </div>
        </div>
      ) : null}
      <SummaryBody s={preview.data} show={c.sections} />
    </div>
  );
}
