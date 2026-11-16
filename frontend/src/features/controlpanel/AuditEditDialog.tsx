import { useState } from "react";

import { useEditAudit } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { AuditRow } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { problem, useRefreshPlan } from "./forms";

/** What one audit runs with: the Studio agent id, the mode, the channel its findings go under, and whether this one audit is on. Saving runs nothing. */
export function AuditEditDialog({ audit, onClose }: { audit: AuditRow; onClose: () => void }) {
  const [f, setF] = useState({ agent_id: audit.agent_id ?? "", mode: audit.mode ?? "", channel: audit.channel ?? "", enabled: audit.enabled });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const edit = useEditAudit();
  const studio = audit.kind === "studio";
  const save = () => {
    const data = studio ? { agent_id: f.agent_id, mode: f.mode, channel: f.channel, enabled: f.enabled } : { channel: f.channel, enabled: f.enabled };
    edit.mutate({ key: audit.key, data }, { onSuccess: () => { toast.success("Audit saved"); void refresh(); onClose(); }, onError: (e) => setError(problem(e, "It didn't save. Try again.")) });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit ${audit.name}`} description="Saving does not run the audit."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={edit.isPending} onClick={save}>Save audit</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        {studio ? (
          <>
            <Field label="Studio agent id"><Input value={f.agent_id} onChange={(e) => setF({ ...f, agent_id: e.target.value })} /></Field>
            <Field label="Mode" hint="The mode word the agent is told, for example AUDIT or LINK TAG."><Input value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })} /></Field>
          </>
        ) : <p className="text-sm text-fg-muted">This report is computed in the CRM, so it has no agent id or mode.</p>}
        <Field label="Channel" hint="Findings that name no channel are filed under this one."><Input value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} />This audit is on</label>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
