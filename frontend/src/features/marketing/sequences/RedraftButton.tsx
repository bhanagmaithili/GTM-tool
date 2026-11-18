import { useState } from "react";

import { useRedraftContentRun } from "@/shared/api/generated/content/content";
import type { ContentRunItem } from "@/shared/api/generated/model";
import { Button, Dialog, toast } from "@/shared/ui";

const REDRAFTABLE = ["draft", "sent_back"]; // the same set the backend accepts: a piece still with its author, or sent back to them for changes
const WHERE: Record<string, string> = { in_review: "in review", approved: "approved", posted: "posted", sent_back: "sent back for changes" };

/** Why Redraft this period isn't offered now, in plain words; null when it is. Only a drafted period's piece that is still a draft (or sent back) with its author can be redrafted. */
const redraftHint = (run: ContentRunItem): string | null => {
  if (run.piece_status && !REDRAFTABLE.includes(run.piece_status)) {
    return `This piece is already ${WHERE[run.piece_status] ?? run.piece_status}, so it is with someone else. A second draft must not overwrite it: ask for changes first, then redraft.`;
  }
  return null;
};

/** Redraft this period: a second paid pipeline draft that replaces the draft in the same piece; the old draft stays in History. Owner, creator or admin; asks first; nothing is posted or sent. */
export function RedraftButton({ run, onSaved }: { run: ContentRunItem; onSaved: () => void }) {
  const [asking, setAsking] = useState(false);
  const redraft = useRedraftContentRun();
  const hint = redraftHint(run);
  const start = async () => {
    try {
      await redraft.mutateAsync({ runId: run.id });
      toast.success("The agent is redrafting. The new draft replaces the old one in the same piece");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't start");
    }
    setAsking(false);
    onSaved();
  };
  return (
    <>
      <Button size="sm" disabled={hint !== null} title={hint ?? undefined} onClick={() => setAsking(true)}>
        Redraft this period
      </Button>
      {hint ? <span className="text-fg-muted">{hint}</span> : null}
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title="Redraft this period?"
          description="This is a second paid Studio run. The new draft replaces the current one in the same piece, and the current draft stays in its History. Nothing is posted or sent."
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" loading={redraft.isPending} onClick={() => void start()}>
                Redraft it
              </Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">It is refused while the piece is in review or approved, or while a draft is already being made.</p>
        </Dialog>
      ) : null}
    </>
  );
}
