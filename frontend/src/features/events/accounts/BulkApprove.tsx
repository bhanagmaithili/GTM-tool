import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getGetEventAccountReviewQueryKey,
  getListEventAccountsQueryKey,
  useApproveEventAccountGroup,
} from "@/shared/api/generated/event-accounts/event-accounts";
import type { EventReviewGroup } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Textarea, toast } from "@/shared/ui";

import { GROUP_LABEL, type GroupKey } from "./labels";

/**
 * Approve the waiting companies of one group that carry no flag, after a confirm that names the count and the group. Flagged companies are never part of it:
 * they keep their own approve or ignore. If the count changed since you looked, nothing is approved and the dialog shows the new number.
 */
export function BulkApprove({ eventId, group }: { eventId: string; group: EventReviewGroup }) {
  const queryClient = useQueryClient();
  const approve = useApproveEventAccountGroup();
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState("");
  const [fresh, setFresh] = useState<number | null>(null);
  const count = fresh ?? group.eligible;
  const label = GROUP_LABEL[group.group as GroupKey];
  const close = () => {
    setOpen(false);
    setComment("");
    setFresh(null);
  };
  const confirm = async () => {
    try {
      const done = await approve.mutateAsync({ eventId, data: { group: group.group, expected_count: count, comment: comment.trim() || null } });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: getListEventAccountsQueryKey(eventId) }),
        queryClient.invalidateQueries({ queryKey: getGetEventAccountReviewQueryKey(eventId) }),
      ]);
      toast.success(`Approved ${done.approved}`);
      close();
    } catch (error) {
      if (isApiError(error) && error.status === 409 && typeof (error.body as { eligible?: unknown } | undefined)?.eligible === "number") {
        setFresh((error.body as { eligible: number }).eligible);
        await queryClient.invalidateQueries({ queryKey: getGetEventAccountReviewQueryKey(eventId) });
        toast.error("The number changed. Nothing was approved; check the new count.");
      } else {
        toast.error(isApiError(error) ? error.message : "That didn't save");
      }
    }
  };
  if (group.eligible === 0) return null;
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)} data-tour={`event-review-bulk-${group.group}`}>
        Approve {group.eligible} with no flags
      </Button>
      {open ? (
        <Dialog
          open
          onOpenChange={(next) => !next && close()}
          title={`Approve ${count} in ${label}?`}
          description={`This adds ${count} ${count === 1 ? "company" : "companies"} with no flags to the event's list. The ${group.flagged} that need a look are not included; you approve or ignore those one by one. Every approval is kept with your name.`}
          footer={
            <>
              <Button variant="ghost" onClick={close}>
                Cancel
              </Button>
              <Button variant="primary" disabled={approve.isPending || count === 0} onClick={() => void confirm()} data-tour="event-review-bulk-confirm">
                {approve.isPending ? "Approving…" : `Approve ${count}`}
              </Button>
            </>
          }
        >
          <div className="flex flex-col gap-2" data-tour="event-review-bulk-dialog">
            {fresh !== null ? <p className="text-sm text-danger">The count changed to {fresh} while you looked. Nothing was approved.</p> : null}
            <Field label="Comment (optional)" hint="Kept with each approval.">
              <Textarea rows={3} value={comment} onChange={(event) => setComment(event.target.value)} />
            </Field>
          </div>
        </Dialog>
      ) : null}
    </>
  );
}
