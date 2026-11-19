import { useState } from "react";

import {
  useAuditFindings,
  useDismissFinding,
  useListAudits,
  useLoadAudits,
  useRunAllAudits,
  useRunAudit,
  useSetAuditSwitch,
} from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { AuditRow } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, Skeleton, Tag, toast } from "@/shared/ui";
import { AuditEditDialog } from "./AuditEditDialog";
import { problem, useRefreshPlan } from "./forms";

const RUN_WORDS: Record<string, string> = { running: "Running", succeeded: "Done", failed: "Failed" };

const ISSUES: Record<string, string> = {
  unapproved_number: "a number that has not been approved",
  named_when_anonymised: "a customer named who has not agreed to be named",
  expired_fact: "a fact that is past its end date",
  wording_differs: "the wording differs from the approved wording",
};

function Findings({ auditKey }: { auditKey: string }) {
  const query = useAuditFindings(auditKey);
  const refresh = useRefreshPlan();
  const dismiss = useDismissFinding({ mutation: { onSuccess: () => void refresh(), onError: (e) => toast.error(problem(e, "Couldn't dismiss it")) } });
  if (query.isPending) return <Skeleton className="h-10 w-full" />;
  const rows = query.data ?? [];
  if (rows.length === 0) return <p className="text-sm text-fg-muted">Nothing found yet.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line-subtle">
      {rows.map((f) => (
        <li key={f.id} className="flex flex-wrap items-start gap-2 py-2 text-sm">
          <div className="min-w-0 flex-1">
            <p className="break-words font-medium">{f.title}</p>
            {f.detail ? <p className="break-words text-fg-muted">{f.detail}</p> : null}
            {f.asset_ref && f.asset_ref.split("/")[0].includes(".") && !f.asset_ref.includes(" ") ? (
              <p className="break-words text-fg-muted">Page: <a className="underline" href={`https://${f.asset_ref}`} target="_blank" rel="noreferrer">{f.asset_ref}</a></p>
            ) : null}
            {f.screenshot_url ? <p className="break-words text-fg-muted"><a className="underline" href={f.screenshot_url} target="_blank" rel="noreferrer">Screenshot</a></p> : null}
            {f.seen_label ? <p className={`break-words ${f.seen === "verified_visible" ? "text-fg-muted" : "text-warning"}`} data-testid="finding-seen">{f.seen_label}</p> : null}
            {f.excerpt ? <p className="break-words text-fg-muted">The page said: “{f.excerpt}”</p> : null}
            {f.issue ? <p className="break-words text-fg-muted">What is wrong: {ISSUES[f.issue] ?? f.issue}{f.customer ? ` (${f.customer})` : ""}</p> : null}
            {f.approved_alternative ? <p className="break-words text-fg-muted">Use instead: {f.approved_alternative}</p> : null}
            <p className="text-xs text-fg-muted">{[f.channel, `seen ${formatDateTime(f.last_seen_at)}`].filter(Boolean).join(", ")}</p>
          </div>
          <span className="flex flex-wrap items-center gap-1.5">
            <Tag color={f.status === "open" ? (f.severity === "high" ? "red" : "amber") : f.status === "fixed" ? "green" : "gray"}>{f.status === "fixed" && f.flagged ? "Fixed, please check" : f.status}</Tag>
            {f.task_id && f.status === "open" ? <Tag color="blue">Task made</Tag> : null}
            {f.status === "open" ? (
              <Button size="sm" variant="ghost" disabled={dismiss.isPending} onClick={() => dismiss.mutate({ findingId: f.id })}>Dismiss</Button>
            ) : null}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Row({ audit }: { audit: AuditRow }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const refresh = useRefreshPlan();
  const run = useRunAudit({ mutation: { onSuccess: () => { toast.success(audit.kind === "studio" ? "Started. Findings arrive when Studio answers." : "Done"); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't start it")) } });
  const last = audit.last_run;
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{audit.name}{audit.mode ? <span className="font-normal text-fg-muted"> ({audit.mode})</span> : null}</p>
          <p className="text-xs text-fg-muted">
            {last ? `${RUN_WORDS[last.status] ?? last.status} ${formatDateTime(last.started_at)}${last.status === "succeeded" ? ((last.summary?.startsWith("No data yet") || last.summary?.startsWith("Partial")) ? `: ${last.summary}` : `, ${last.found} found, ${last.new_found} new, ${last.fixed} fixed`) : last.error ? `: ${last.error}` : ""}` : "Never run"}
          </p>
          <p className="text-xs text-fg-muted">{[audit.kind === "studio" ? `Agent ${audit.agent_id ?? "not set"}` : "Computed in the CRM", audit.channel ? `channel ${audit.channel}` : null, audit.schedule && audit.schedule !== "manual" ? `runs ${audit.schedule.replace("_", " ")}` : null, audit.owner_name ? `findings go to ${audit.owner_name}` : null].filter(Boolean).join(", ")}</p>
          {!audit.can_run && audit.blocked_reason ? <p className="text-xs text-amber-700 dark:text-amber-400">{audit.blocked_reason}</p> : null}
        </div>
        {audit.flagged ? <Tag color="green">{audit.flagged} fixed, please check</Tag> : null}
        <Tag color={audit.open_findings ? "amber" : "gray"}>{audit.open_findings} open</Tag>
        <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>Edit</Button>
        <Button size="sm" variant="secondary" onClick={() => setOpen(!open)} aria-expanded={open}>Findings</Button>
        <Button size="sm" disabled={!audit.can_run || run.isPending || last?.status === "running"} title={audit.blocked_reason ?? undefined} onClick={() => run.mutate({ key: audit.key })}>Run audit</Button>
      </div>
      {open ? <Findings auditKey={audit.key} /> : null}
      {editing ? <AuditEditDialog audit={audit} onClose={() => setEditing(false)} /> : null}
    </li>
  );
}

/** Turning audits on is a cost decision, so it says what runs and what it costs before it does anything. */
function SwitchOnDialog({ busy, onConfirm, onClose }: { busy: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Turn audit runs on?" description="This applies to all five motions at once."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={onConfirm}>Turn audit runs on</Button></>}>
      <ul className="flex list-disc flex-col gap-1.5 pl-5 text-sm">
        <li>What runs: the audits filed under each motion. Most run an agent in Studio; two are CRM reports that cost nothing extra.</li>
        <li>What it costs: every Studio audit run is billed to Studio spend. This page does not know the price of a run; it is Studio's own pricing, so check it there first.</li>
        <li>Who starts a run: only marketing admins, one audit at a time with Run audit, or all of them with Run all audits. Nothing runs on its own.</li>
        <li>What comes back: findings, which become Marketing tasks. Nothing is posted or sent. You can turn runs off again here at any time.</li>
      </ul>
    </Dialog>
  );
}

/** Section 5: the audits that belong to this motion. Each runs a Studio agent (or a CRM report), and what it finds becomes Marketing tasks. Runs are off until an admin switches them on. */
export function AuditsSection({ motionKey }: { motionKey: string }) {
  const query = useListAudits();
  const refresh = useRefreshPlan();
  const fail = (e: unknown) => toast.error(problem(e, "That didn't work"));
  const load = useLoadAudits({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const toggle = useSetAuditSwitch({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const [confirming, setConfirming] = useState(false);
  const all = useRunAllAudits({ mutation: { onSuccess: (r) => { toast.success(`${r.started} started, ${r.skipped} skipped`); void refresh(); }, onError: fail } });
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError || !query.data) return <p className="text-sm text-fg-muted">Couldn't load the audits.</p>;
  const { enabled, audits } = query.data;
  const mine = audits.filter((a) => a.motion_key === motionKey);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Tag color={enabled ? "green" : "gray"}>Audit runs are {enabled ? "on" : "off"}</Tag>
        <Button size="sm" variant="secondary" disabled={toggle.isPending} onClick={() => (enabled ? toggle.mutate({ data: { enabled: false } }) : setConfirming(true))}>{enabled ? "Switch off" : "Switch on"}</Button>
        <Button size="sm" variant="secondary" disabled={!enabled || all.isPending} onClick={() => all.mutate()}>Run all audits</Button>
        {audits.length === 0 ? <Button size="sm" variant="secondary" disabled={load.isPending} onClick={() => load.mutate()}>Load audits</Button> : null}
      </div>
      <p className="text-xs text-fg-muted">{enabled ? "Audit runs are on: each Studio audit you start is billed to Studio spend." : "Audit runs are off, so nothing here costs anything. Switching them on lets marketing admins start audits; each Studio run is billed to Studio spend."}</p>
      {confirming ? <SwitchOnDialog busy={toggle.isPending} onClose={() => setConfirming(false)} onConfirm={() => toggle.mutate({ data: { enabled: true } }, { onSuccess: () => setConfirming(false) })} /> : null}
      {mine.length === 0 ? (
        <p className="text-sm text-fg-muted">{audits.length === 0 ? "No audits are loaded yet." : "No audits are filed under this motion."}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle">{mine.map((a) => <Row key={a.key} audit={a} />)}</ul>
      )}
    </div>
  );
}
