import { useState } from "react";

import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { Button, Skeleton, Tag, toast } from "@/shared/ui";
import { problem, useChannelTemplate } from "./useChannelTemplate";

/** "Approve setup": Raghav or the CEO signs off the saved template. Shows who approved and when, and says when an edit since needs approving again. Starts nothing. */
export function SectionApproval({ data, readOnly }: { data: WorkflowChannelDetail; readOnly: boolean }) {
  const { view, query, approve, approving } = useChannelTemplate(data.channel.id);
  const [error, setError] = useState<string | null>(null);
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  if (query.isError || !view) return <p role="alert" className="text-sm text-danger">{problem(query.error)}</p>;
  const a = view.approval;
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
      {!view.saved ? <p className="text-xs text-fg-muted">Save the steps and people first: only a saved setup can be approved.</p> : null}
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      {readOnly || !view.editable ? null : approved
        ? <div><Button variant="secondary" size="sm" loading={approving} onClick={() => act(false)}>Withdraw approval</Button></div>
        : <div><Button variant="primary" size="sm" disabled={!view.saved} loading={approving} onClick={() => act(true)}>Approve setup</Button></div>}
    </section>
  );
}
