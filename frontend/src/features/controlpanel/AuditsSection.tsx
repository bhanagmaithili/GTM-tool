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
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { AuditEditDialog } from "./AuditEditDialog";
import { problem, useRefreshPlan } from "./forms";

const RUN_WORDS: Record<string, string> = { running: "Running", succeeded: "Done", failed: "Failed" };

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
            {last ? `${RUN_WORDS[last.status] ?? last.status} ${formatDateTime(last.started_at)}${last.status === "succeeded" ? `, ${last.found} found, ${last.new_found} new, ${last.fixed} fixed` : last.error ? `: ${last.error}` : ""}` : "Never run"}
          </p>
          <p className="text-xs text-fg-muted">{[audit.kind === "studio" ? `Agent ${audit.agent_id ?? "not set"}` : "Computed in the CRM", audit.channel ? `channel ${audit.channel}` : null].filter(Boolean).join(", ")}</p>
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

/** Section 5: the audits that belong to this motion. Each runs a Studio agent (or a CRM report), and what it finds becomes Marketing tasks. Runs are off until an admin switches them on. */
export function AuditsSection({ motionKey }: { motionKey: string }) {
  const query = useListAudits();
  const refresh = useRefreshPlan();
  const fail = (e: unknown) => toast.error(problem(e, "That didn't work"));
  const load = useLoadAudits({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const toggle = useSetAuditSwitch({ mutation: { onSuccess: () => void refresh(), onError: fail } });
  const all = useRunAllAudits({ mutation: { onSuccess: (r) => { toast.success(`${r.started} started, ${r.skipped} skipped`); void refresh(); }, onError: fail } });
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError || !query.data) return <p className="text-sm text-fg-muted">Couldn't load the audits.</p>;
  const { enabled, audits } = query.data;
  const mine = audits.filter((a) => a.motion_key === motionKey);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Tag color={enabled ? "green" : "gray"}>Audit runs are {enabled ? "on" : "off"}</Tag>
        <Button size="sm" variant="secondary" disabled={toggle.isPending} onClick={() => toggle.mutate({ data: { enabled: !enabled } })}>{enabled ? "Switch off" : "Switch on"}</Button>
        <Button size="sm" variant="secondary" disabled={!enabled || all.isPending} onClick={() => all.mutate()}>Run all audits</Button>
        {audits.length === 0 ? <Button size="sm" variant="secondary" disabled={load.isPending} onClick={() => load.mutate()}>Load audits</Button> : null}
      </div>
      {mine.length === 0 ? (
        <p className="text-sm text-fg-muted">{audits.length === 0 ? "No audits are loaded yet." : "No audits are filed under this motion."}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line-subtle">{mine.map((a) => <Row key={a.key} audit={a} />)}</ul>
      )}
    </div>
  );
}
