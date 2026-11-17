import { Check } from "lucide-react";

import { Button, Tag, toast } from "@/shared/ui";
import { STATUS } from "./backlog";
import { type BacklogItem, useAcceptBacklogItem } from "./backlogApi";

/** The first evidence line of an idea, so the owner sees why it was suggested without opening it. */
function firstEvidence(item: BacklogItem): string | null {
  const found = item.evidence.find((e) => e.excerpt || e.ref);
  if (!found) return null;
  return `${found.excerpt || found.ref}${found.source ? ` (${found.source})` : ""}`;
}

/** One row of the Backlog list: title, why now, its first evidence line and, for a Suggested idea its owner may decide, Accept and Edit or reject on the row (the dialog holds the rest). */
export function BacklogRow({ item, onOpen }: { item: BacklogItem; onOpen: () => void }) {
  const accept = useAcceptBacklogItem();
  const evidence = firstEvidence(item);
  const canDecide = item.status === "suggested" && item.can_manage && !item.awaiting_approval;
  const acceptNow = async () => {
    try {
      await accept.mutateAsync(item.id);
      toast.success("Accepted");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "It wasn't accepted");
    }
  };
  return (
    <div className="flex flex-col gap-2 px-4 py-3 md:flex-row md:items-start md:justify-between">
      <button type="button" onClick={onOpen} className="flex min-w-0 flex-1 flex-col gap-1 text-left hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <span className="flex flex-wrap items-center gap-2">
          <span className="min-w-0 break-words font-medium">{item.title}</span>
          <Tag color={STATUS[item.status].color}>{STATUS[item.status].label}</Tag>
          {item.awaiting_approval ? <Tag color="amber">Waiting for approval</Tag> : null}
        </span>
        {item.why_now ? <span className="text-sm break-words">{item.why_now}</span> : null}
        {evidence ? <span className="text-sm break-words text-fg-muted">Evidence: {evidence}</span> : null}
        <span className="text-sm text-fg-muted">
          {item.source_label}
          {item.target_phrase ? ` · ${item.target_phrase}` : ""}
          {item.audience ? ` · for ${item.audience}` : ""}
        </span>
      </button>
      {canDecide ? (
        <div className="flex shrink-0 gap-2">
          <Button size="sm" variant="primary" loading={accept.isPending} onClick={() => void acceptNow()}>
            <Check /> Accept
          </Button>
          <Button size="sm" onClick={onOpen}>
            Edit or reject
          </Button>
        </div>
      ) : null}
    </div>
  );
}
