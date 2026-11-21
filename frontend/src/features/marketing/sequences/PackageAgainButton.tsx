import { useState } from "react";

import { usePackageAgainContentRun } from "@/shared/api/generated/content/content";
import type { ContentRunItem } from "@/shared/api/generated/model";
import { Button, Dialog, toast } from "@/shared/ui";

/** Package again: one paid Studio package run for a run whose packaging failed, on the approved piece. Owner, creator or admin; asks first; the approved piece is not changed; nothing is posted or sent. */
export function PackageAgainButton({ run, onSaved }: { run: Pick<ContentRunItem, "id" | "piece_status">; onSaved: () => void }) {
  const [asking, setAsking] = useState(false);
  const again = usePackageAgainContentRun();
  const hint = run.piece_status && run.piece_status !== "approved" ? "Only an approved piece is packaged. This piece is not approved." : null;
  const start = async () => {
    try {
      await again.mutateAsync({ runId: run.id });
      toast.success("The pipeline is packaging the approved piece again");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't start");
    }
    setAsking(false);
    onSaved();
  };
  return (
    <>
      <Button size="sm" disabled={hint !== null} title={hint ?? undefined} onClick={() => setAsking(true)}>
        Package again
      </Button>
      {hint ? <span className="text-fg-muted">{hint}</span> : null}
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title="Package this piece again?"
          description="This is a paid Studio run; the approved piece is not changed; nothing is posted or sent."
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" loading={again.isPending} onClick={() => void start()}>
                Package it again
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">Only the packaging step runs again, never the draft. It is refused while packaging is already running.</p>
        </Dialog>
      ) : null}
    </>
  );
}
