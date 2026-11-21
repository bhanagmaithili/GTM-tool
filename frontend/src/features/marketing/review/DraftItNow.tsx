import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetContentPieceQueryKey, getListContentPiecesQueryKey, useDraftContentRunNow } from "@/shared/api/generated/content/content";
import { Button, Dialog, toast } from "@/shared/ui";

/** Draft it now, in the piece's own drawer: starts the Studio agent for this period (the run's own endpoint, the same guards as the button under Sequences > Edit > Periods). A paid Studio run, so it asks first and starts only on the click. Nothing is posted or sent. */
export function DraftItNow({ runId, pieceId }: { runId: string; pieceId: string }) {
  const [asking, setAsking] = useState(false);
  const draft = useDraftContentRunNow();
  const queryClient = useQueryClient();
  const start = async () => {
    try {
      await draft.mutateAsync({ runId });
      toast.success("The agent is drafting. The text will appear here");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't start");
    }
    setAsking(false);
    for (const key of [getGetContentPieceQueryKey(pieceId), getListContentPiecesQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  return (
    <>
      <Button size="sm" onClick={() => setAsking(true)}>
        Draft it now
      </Button>
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title="Draft this now?"
          description="This starts a paid Studio run for this period. The draft lands in this piece; nothing is posted or sent."
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" loading={draft.isPending} onClick={() => void start()}>
                Draft it now
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">It is refused while a draft is already being made, or while agent drafting is switched off.</p>
        </Dialog>
      ) : null}
    </>
  );
}
