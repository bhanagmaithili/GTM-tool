import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { isApiError } from "@/shared/api/http";
import { dealMerges, undoMerge } from "@/shared/api/legacy";
import { formatDate } from "@/shared/lib/format";
import { Button, toast } from "@/shared/ui";

/** After a merge: what was folded into this deal, and, for 7 days, an Undo for the Head of Sales and admins. */
export function MergeNotice({ dealId, canMerge }: { dealId: string; canMerge: boolean }) {
  const client = useQueryClient();
  const merges = useQuery({ queryKey: ["deal-merges", dealId], queryFn: () => dealMerges(dealId), enabled: canMerge });
  const undo = useMutation({
    mutationFn: (mergeId: string) => undoMerge(mergeId),
    onSuccess: () => {
      void client.invalidateQueries();
      toast.success("Merge undone");
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't undo the merge"),
  });
  const recent = (merges.data ?? []).filter((merge) => merge.undone_at === null && merge.survivor_id === dealId && merge.can_undo);
  if (!recent.length) return null;
  return (
    <div className="mb-3 flex flex-col gap-2">
      {recent.map((merge) => (
        <div key={merge.id} role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-surface-muted p-3 text-sm">
          <span className="min-w-0 flex-1">
            “{merge.other_name}” was merged into this deal{merge.merged_by ? ` by ${merge.merged_by}` : ""} on {formatDate(merge.merged_at)}. It can be undone until {formatDate(merge.undo_until)}.
          </span>
          <Button size="sm" loading={undo.isPending} onClick={() => undo.mutate(merge.id)}>
            Undo merge
          </Button>
        </div>
      ))}
    </div>
  );
}
