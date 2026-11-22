import { useState } from "react";

import { Button, Dialog, Tag, toast } from "@/shared/ui";
import { type FramerView, usePutInFramer } from "./publishApi";

const say = (error: unknown) => toast.error(error instanceof Error ? error.message : "That didn't go through. Nothing was put in Framer.");

/** A Framer piece's draft: its state in Framer, and "Put it in Framer as a draft" (asks first). The CRM only ever writes a DRAFT item; a person makes it live in Framer, and the hourly check marks the piece posted. */
export function FramerDraft({ pieceId, framer }: { pieceId: string; framer: FramerView }) {
  const put = usePutInFramer();
  const [asking, setAsking] = useState(false);
  const label = framer.again ? "Update the draft in Framer" : "Put it in Framer as a draft";
  const press = async () => {
    setAsking(false);
    try {
      await put.mutateAsync(pieceId);
      toast.success(framer.again ? "The draft in Framer is updated. Nothing is live." : "Draft in Framer, not live");
    } catch (error) {
      say(error);
    }
  };
  return (
    <section aria-label="Framer draft" className="flex flex-col gap-2 rounded-md border border-line p-3">
      <h3 className="text-sm font-semibold">Framer draft</h3>
      {framer.state === "draft" ? (
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <Tag color="amber">{framer.words ?? "Draft in Framer, not live"}</Tag>
          {framer.item_id ? <span className="break-all text-fg-muted">Item {framer.item_id}</span> : null}
        </p>
      ) : null}
      {framer.state === "live" ? <Tag color="green">Live on the website</Tag> : null}
      {framer.state === "none" && !framer.ready ? <p className="text-sm text-fg-muted">There is no package from the agent yet, so there is nothing to put in Framer.</p> : null}
      {framer.can_put ? (
        <div>
          <Button variant="primary" disabled={put.isPending} onClick={() => setAsking(true)}>{label}</Button>
        </div>
      ) : framer.ready && framer.state !== "live" ? <p className="text-sm text-fg-muted">Only its author or an admin can put it in Framer.</p> : null}
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title={label}
          description={framer.ask}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>Cancel</Button>
              <Button variant="primary" onClick={() => void press()}>{label}</Button>
            </>
          }
        >
          <p className="text-sm text-fg-muted">It writes this one piece only. A person makes it live in Framer.</p>
        </Dialog>
      ) : null}
    </section>
  );
}
