import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetReviewCountQueryKey, getGetReviewPageQueryKey, sendOutreachBackToReview } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, toast } from "@/shared/ui";

/**
 * Waiting for Watchtower → Send all back to review (Rakesh, 5 Nov). Watchtower 0.3.9 doesn't send, so a step still waiting on it is the rep's to
 * do: back to a draft with its words, ready for Open link. Nothing is sent or logged, and approving it again undoes it.
 */
export function SendBackAll({ count }: { count: number }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try {
      const done = await sendOutreachBackToReview();
      setOpen(false);
      await Promise.all([queryClient.invalidateQueries({ queryKey: getGetReviewPageQueryKey() }), queryClient.invalidateQueries({ queryKey: getGetReviewCountQueryKey() })]);
      toast.success(done.returned === 1 ? "1 step is back on Review & send" : `${done.returned} steps are back on Review & send`, {
        description: done.skipped ? `${done.skipped} ${done.skipped === 1 ? "was" : "were"} left, as ${done.skipped === 1 ? "it was" : "they were"} being checked or ${done.skipped === 1 ? "it's" : "they're"} held.` : undefined,
      });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't send them back");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button size="xs" variant="secondary" data-tour="review-send-back" onClick={() => setOpen(true)}>
        Send all back to review ({count})
      </Button>
      {open ? (
        <Dialog
          open
          onOpenChange={(next) => !next && !busy && setOpen(false)}
          title={`Send ${count === 1 ? "this step" : `these ${count} steps`} back to review?`}
          description="They go back to Review & send as drafts with their words kept, so you can use Open link and send them from LinkedIn yourself. Nothing is sent or logged, and any check Watchtower was making on them is closed. Approve a step again to undo it."
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} onClick={() => void go()}>
                Send back to review
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">Only your own LinkedIn steps listed under To send on LinkedIn. A step Watchtower is checking right now is left where it is.</p>
        </Dialog>
      ) : null}
    </>
  );
}
