import { useState } from "react";

import { useControlMarkItemPosted } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanItemRow } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { problem, useRefreshPlan } from "./forms";

/** Mark as posted: a person posts, then says where. It closes the item and keeps the link on it (and on its Review and send piece). Nothing is sent from here. */
export function PostedDialog({ motionKey, item, onClose }: { motionKey: string; item: PlanItemRow; onClose: () => void }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const mark = useControlMarkItemPosted();
  const save = () => {
    if (!/^https?:\/\/\S+$/.test(url.trim())) { setError("Give the address where it was posted (starting with http:// or https://)."); return; }
    mark.mutate({ key: motionKey, itemId: item.id, data: { url: url.trim() } }, {
      onSuccess: () => { toast.success("Marked as posted"); void refresh(); onClose(); },
      onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")),
    });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Mark as posted" description={`Where did "${item.title}" go live? Saving closes the action item.`}
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={mark.isPending} onClick={save}>Mark as posted</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Link to the post"><Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" /></Field>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
