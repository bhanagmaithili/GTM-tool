import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { Skeleton, Tag } from "@/shared/ui";
import { When } from "../detail/When";
import { ApproveSetupButton } from "./ApproveSetupButton";
import { useChannelTemplate } from "./useChannelTemplate";

/** The approval of this channel's setup: its status, who approved and when (in the viewer's own time zone), and the Approve setup button (ApproveSetupButton). Starts nothing. */
export function SectionApproval({ data, readOnly }: { data: WorkflowChannelDetail; readOnly: boolean }) {
  const { view, query } = useChannelTemplate(data.channel.id);
  if (query.isPending) return <Skeleton className="h-16 w-full" />;
  const a = view?.approval;
  const approved = a?.status === "approved";
  return (
    <section className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface p-3" aria-label="Channel setup approval">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold">Approval of this channel setup</h2>
        <Tag color={approved ? "green" : a?.changed_since ? "amber" : "gray"}>{approved ? "Approved" : a?.changed_since ? "Needs approval again" : "Not approved"}</Tag>
      </div>
      {approved ? <p className="text-xs text-fg-muted">Approved by {a?.approved_by?.name ?? "a marketing admin"}{a?.approved_at ? <> on <When value={a.approved_at} /></> : null}.</p> : null}
      {!approved && a?.changed_since ? <p className="text-xs text-fg-muted">The setup was changed after it was approved, so it needs approving again.</p> : null}
      {readOnly || (view && !view.editable)
        ? <p className="text-xs text-fg-muted">{readOnly ? "Only Raghav or the CEO approves a setup." : "Phase 2/3: this type's setup is shown read-only."}</p>
        : <ApproveSetupButton data={data} showStatus={false} />}
    </section>
  );
}
