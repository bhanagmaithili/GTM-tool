import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListPePartnersQueryKey, getListPeTouchesQueryKey, useLogPeTouch } from "@/shared/api/generated/pe-partners/pe-partners";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";

/** Log a touch you made yourself. It is a record only: nothing is sent from here. */
export function TouchDialog({ partnerId, partnerName, onClose }: { partnerId: string; partnerName: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const log = useLogPeTouch();
  const today = new Date().toISOString().slice(0, 10);
  const [day, setDay] = useState(today);
  const [note, setNote] = useState("");

  const save = async () => {
    try {
      await log.mutateAsync({ partnerId, data: { touched_on: day || undefined, note: note.trim() || null } });
      toast.success("Touch logged");
      void queryClient.invalidateQueries({ queryKey: getListPePartnersQueryKey() });
      void queryClient.invalidateQueries({ queryKey: getListPeTouchesQueryKey(partnerId) });
      onClose();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !log.isPending && onClose()}
      title={`Log a touch with ${partnerName}`}
      description="Say what you did and when. The CRM sends nothing."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={log.isPending} onClick={() => void save()}>
            Log the touch
          </Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <Field label="Day">
          <Input type="date" value={day} max={today} onChange={(event) => setDay(event.target.value)} />
        </Field>
        <Field label="What happened (optional)">
          <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} autoFocus />
        </Field>
      </form>
    </Dialog>
  );
}
