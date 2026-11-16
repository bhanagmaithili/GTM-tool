import { useState } from "react";

import { useMarkCardAnswered } from "@/shared/api/generated/community/community";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";

/** Mark a card answered: the link to your reply is required, so the count means something. */
export function AnsweredDialog({ cardId, onClose, onDone }: { cardId: string; onClose: () => void; onDone: () => void }) {
  const mark = useMarkCardAnswered();
  const [url, setUrl] = useState("");
  const [tried, setTried] = useState(false);
  const valid = /^https?:\/\/\S+$/.test(url.trim());

  const save = async () => {
    setTried(true);
    if (!valid) return;
    try {
      await mark.mutateAsync({ cardId, data: { answer_url: url.trim() } });
      toast.success("Marked as answered");
      onDone();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !mark.isPending && onClose()}
      title="Mark as answered"
      description="Paste the link to your reply in the thread. This closes your task."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={mark.isPending} onClick={() => void save()}>
            Mark as answered
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <Field label="Link to your reply">
          <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" inputMode="url" autoFocus />
        </Field>
        {tried && !valid ? (
          <p role="alert" className="text-sm text-danger">
            Paste the link to your reply
          </p>
        ) : null}
      </form>
    </Dialog>
  );
}
