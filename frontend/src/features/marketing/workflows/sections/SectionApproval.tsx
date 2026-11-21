import { useState } from "react";

import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { useChannelTemplate } from "./useChannelTemplate";

/** "Approve setup": Raghav or the CEO signs off the saved template. Shows who approved and when, and says when an edit since needs approving again. Starts nothing. */
export function SectionApproval({ data, readOnly }: { data: WorkflowChannelDetail; readOnly: boolean }) {
  const { view, query, approve, approving } = useChannelTemplate(data.channel.id);
  const [error, setError] = useState<string | null>(null);
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  const a = view?.approval;
  const gaps = data.channel.template_gaps ?? [];
  const ready = Boolean(view?.saved) && data.channel.template_ready === true;
  // Why the button is greyed: the server's own list of what is missing, never silence.
  const why = query.isError || !view ? "The setup could not load, so it cannot be approved now." : !view.saved ? `Save the people and steps first${gaps.length ? `, and complete: ${gaps.join(", ")}` : ""}.` : gaps.length ? `Complete first: ${gaps.join(", ")}.` : null;
  const approved = a?.status === "approved";
  const when = a?.approved_at ? new Date(a.approved_at).toLocaleString() : null;
  const act = (on: boolean) => { setError(null); approve(on, { onSuccess: () => toast.success(on ? "Channel setup approved. Nothing was started." : "Approval withdrawn."), onError: setError }); };
  return (
    <section className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface p-3" aria-label="Channel setup approval">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold">Approval of this channel setup</h2>
        <Tag color={approved ? "green" : a?.changed_since ? "amber" : "gray"}>{approved ? "Approved" : a?.changed_since ? "Needs approval again" : "Not approved"}</Tag>
      </div>
      {approved ? <p className="text-xs text-fg-muted">Approved by {a?.approved_by?.name ?? "a marketing admin"}{when ? ` on ${when}` : ""}.</p> : null}
      {!approved && a?.changed_since ? <p className="text-xs text-fg-muted">The setup was changed after it was approved, so it needs approving again.</p> : null}
      {!approved && why ? <p className="text-xs text-fg-muted" data-testid="approval-reason">{why}</p> : null}
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      {readOnly || (view && !view.editable) ? <p className="text-xs text-fg-muted">{readOnly ? "Only Raghav or the CEO approves a setup." : "Phase 2/3: this type's setup is shown read-only."}</p> : approved
        ? <div><Button variant="secondary" size="sm" loading={approving} onClick={() => act(false)}>Withdraw approval</Button></div>
        : <div><Button variant="primary" size="sm" disabled={!ready} loading={approving} onClick={() => act(true)}>Approve setup</Button></div>}
    </section>
  );
}
