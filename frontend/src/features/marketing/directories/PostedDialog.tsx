import { useState } from "react";

import { useMarkDirectoryListingPosted } from "@/shared/api/generated/directories/directories";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { isWebLink } from "./listings";

/** Mark a listing posted: the address it is live at is required. When its content piece is approved, that is marked posted too and its Measure task follows. */
export function PostedDialog({ listingId, current, onClose, onDone }: { listingId: string; current: string | null; onClose: () => void; onDone: () => void }) {
  const mark = useMarkDirectoryListingPosted();
  const [url, setUrl] = useState(current ?? "");
  const [tried, setTried] = useState(false);
  const valid = isWebLink(url);

  const save = async () => {
    setTried(true);
    if (!valid) return;
    try {
      await mark.mutateAsync({ listingId, data: { url: url.trim() } });
      toast.success("Marked as posted");
      onDone();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !mark.isPending && onClose()}
      title="Mark as posted"
      description="Paste the address where our listing is live."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={mark.isPending} onClick={() => void save()}>
            Mark as posted
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <Field label="Where the listing is live">
          <Input value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" inputMode="url" autoFocus />
        </Field>
        {tried && !valid ? (
          <p role="alert" className="text-sm text-danger">
            Paste the address the listing is live at
          </p>
        ) : null}
      </form>
    </Dialog>
  );
}
