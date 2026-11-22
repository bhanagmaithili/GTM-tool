import { useState } from "react";

import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { meCan } from "@/shared/session/can";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Tag, toast } from "@/shared/ui";
import { useChannelTemplate } from "./useChannelTemplate";

/** Why the button is greyed, in the server's own words: what to add (template_gaps), or that the people and steps must be saved first. null when the setup is complete and saved. */
export function approveReason(data: WorkflowChannelDetail, saved: boolean): string | null {
  const gaps = data.channel.template_gaps ?? [];
  if (!saved) return `Save the people and steps first${gaps.length ? `. Add: ${gaps.join(", ")}` : ""}.`;
  return gaps.length ? `Add: ${gaps.join(", ")}.` : null;
}

/** "Approve setup" for Raghav or the CEO: always there for an editable channel, greyed with the reason until the template is saved and complete, "Withdraw approval" once approved,
 *  and a "Needs approval again" tag when the template changed after approval. Renders nothing for anyone else (the server refuses them too). Starts nothing. */
export function ApproveSetupButton({ data, showStatus = true }: { data: WorkflowChannelDetail; showStatus?: boolean }) {
  const { data: me } = useMe();
  const { view, approve, approving } = useChannelTemplate(data.channel.id);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  if (!meCan(me, "marketing_admin") || (view && !view.editable)) return null;
  const a = view?.approval;
  const approved = a?.status === "approved";
  const reason = approved ? null : view ? approveReason(data, view.saved || data.type?.key === "audit") : "The setup could not load, so it cannot be approved now.";
  const ready = !reason && data.channel.template_ready === true;
  const act = (on: boolean) => { setError(null); approve(on, { onSuccess: () => { setConfirming(false); toast.success(on ? "Setup approved. Nothing was started." : "Approval withdrawn."); }, onError: setError }); };
  return (
    <span className="inline-flex flex-col gap-1">
      <span className="inline-flex flex-wrap items-center gap-2">
        {approved
          ? <Button variant="secondary" size="sm" loading={approving} onClick={() => setConfirming(true)}>Withdraw approval</Button>
          : <Button variant="primary" size="sm" disabled={!ready} loading={approving} onClick={() => act(true)}>Approve setup</Button>}
        {showStatus && !approved && a?.changed_since ? <Tag color="amber">Needs approval again</Tag> : null}
      </span>
      {!approved && reason ? <span className="text-xs text-fg-muted" data-testid="approve-reason">{reason}</span> : null}
      {error ? <span role="alert" className="text-xs text-danger">{error}</span> : null}
      <Dialog open={confirming} onOpenChange={setConfirming} title={`Withdraw the approval of ${data.channel.name ?? "this channel"}?`} description="Nothing is started."
        footer={<><Button variant="secondary" size="sm" onClick={() => setConfirming(false)}>Cancel</Button><Button variant="primary" size="sm" loading={approving} onClick={() => act(false)}>Withdraw</Button></>}>
        <p className="text-sm text-fg-muted">The setup goes back to needing approval. You can approve it again at any time.</p>
      </Dialog>
    </span>
  );
}
