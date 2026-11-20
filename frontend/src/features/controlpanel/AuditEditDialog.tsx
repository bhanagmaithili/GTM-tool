import { useState } from "react";

import { useEditAudit } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { AuditRow } from "@/shared/api/generated/model";
import { useAuth } from "@/shared/session/auth";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { Choice, PersonChoice, problem, useRefreshPlan } from "./forms";

const SCHEDULES = [
  { value: "manual", label: "Only when someone runs it" },
  { value: "daily", label: "Every day" },
  { value: "weekly", label: "Every week" },
  { value: "monthly", label: "Every month" },
  { value: "before_event", label: "Before each event" },
  { value: "before_publish", label: "Before anything is published" },
  { value: "after_posted", label: "After a piece is posted" },
  { value: "after_import", label: "After an event import" },
  { value: "after_event", label: "After an event is done" },
  { value: "after_deploy", label: "After the site is deployed" },
];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((label, i) => ({ value: String(i), label }));

/** What one audit runs with: the Studio agent id, the mode, the channel its findings go under, when it runs by itself, who its findings go to, and whether this one audit is on. Saving runs nothing. */
export function AuditEditDialog({ audit, onClose }: { audit: AuditRow; onClose: () => void }) {
  const [f, setF] = useState({ agent_id: audit.agent_id ?? "", mode: audit.mode ?? "", channel: audit.channel ?? "", enabled: audit.enabled, schedule: String(audit.schedule ?? "manual"), day: String(audit.schedule_day ?? 0), owner: audit.owner_id ?? "", watch: audit.watch ?? "" });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const edit = useEditAudit();
  const studio = audit.kind === "studio";
  const { isAdmin } = useAuth();  // the agent id and the mode word are set up by an admin: anyone else sees them in words and cannot type them
  const save = () => {
    const when = { schedule: f.schedule as AuditRow["schedule"], schedule_day: f.schedule === "weekly" ? Number(f.day) : undefined, owner_id: f.owner, ...(audit.key === "community_scout" ? { watch: f.watch } : {}) };
    const data = studio && isAdmin ? { agent_id: f.agent_id, mode: f.mode, channel: f.channel, enabled: f.enabled, ...when } : { channel: f.channel, enabled: f.enabled, ...when };
    edit.mutate({ key: audit.key, data }, { onSuccess: () => { toast.success("Audit saved"); void refresh(); onClose(); }, onError: (e) => setError(problem(e, "It didn't save. Try again.")) });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit ${audit.name}`} description="Saving does not run the audit."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={edit.isPending} onClick={save}>Save audit</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        {studio && isAdmin ? (
          <>
            <Field label="Studio agent id" hint="Admins only: the id of the Studio agent that runs this audit."><Input value={f.agent_id} onChange={(e) => setF({ ...f, agent_id: e.target.value })} /></Field>
            <Field label="Mode" hint="Admins only: the mode word the agent is told, for example AUDIT or LINK_TAG."><Input value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })} /></Field>
          </>
        ) : studio ? (
          <div className="flex flex-col gap-1 rounded-md bg-surface-muted p-2 text-sm" role="note">
            <span><span className="font-medium">Runs with:</span> {audit.agent_id ? "the Studio agent an admin connected to this audit" : "no Studio agent yet (an admin connects one)"}</span>
            <span><span className="font-medium">What it checks:</span> {audit.mode ? `${audit.mode.charAt(0).toUpperCase()}${audit.mode.slice(1).toLowerCase().replace(/_/g, " ")} check` : "its standard check"}</span>
            <span className="text-xs text-fg-muted">An admin sets these two. You choose below where its findings go and when it runs.</span>
          </div>
        ) : <p className="text-sm text-fg-muted">This report is computed in the CRM, so it has no agent id or mode.</p>}
        <Field label="Channel" hint="Findings that name no channel are filed under this one."><Input value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })} /></Field>
        {audit.key === "community_scout" ? <Field label="Watch list" hint="One subreddit, forum, channel or keyword per line. The scout looks only here and makes a card for each question it finds. Nothing is posted."><textarea className="min-h-24 w-full rounded-md border border-border bg-bg p-2 text-sm" value={f.watch} onChange={(e) => setF({ ...f, watch: e.target.value })} /></Field> : null}
        <Field label="Runs" hint="Scheduled runs happen only while audit runs are switched on above, and only if this audit is on."><Choice label="Runs" value={f.schedule} options={SCHEDULES} onChange={(v) => setF({ ...f, schedule: v })} /></Field>
        {f.schedule === "weekly" ? <Field label="On"><Choice label="Day" value={f.day} options={DAYS} onChange={(v) => setF({ ...f, day: v })} /></Field> : null}
        <Field label="Findings go to" hint="Its action items go to this person first, then the channel's owner, then the motion's lead."><PersonChoice label="Findings go to" value={f.owner} onChange={(v) => setF({ ...f, owner: v })} none="The channel's owner" /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} />This audit is on</label>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
