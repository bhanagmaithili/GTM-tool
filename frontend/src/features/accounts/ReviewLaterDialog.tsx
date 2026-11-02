import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetAccountReviewLaterQueryKey, useSetAccountReviewLater } from "@/shared/api/generated/accounts/accounts";
import { isApiError } from "@/shared/api/http";
import { monthsFromNow } from "@/features/deals/stageClose";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";

const QUICK = [3, 6];

/** Set an account aside until a date, as Ignore does in Account Research. */
export function ReviewLaterDialog({ account, current, onClose }: { account: { id: string; name: string }; current?: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [on, setOn] = useState(current ?? monthsFromNow(QUICK[0]));
  const [note, setNote] = useState("");
  const save = useSetAccountReviewLater({
    mutation: {
      onSuccess: () => {
        toast.success("Set aside", { description: "Annie gets a task that day." });
        void queryClient.invalidateQueries({ queryKey: getGetAccountReviewLaterQueryKey(account.id) });
        onClose();
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "It wasn't set aside"),
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && onClose()}
      title={`Review ${account.name} later`}
      description="It stays out of prospecting and sourcing until then, and Annie gets a task that day. Anyone already in a campaign carries on."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!on || save.isPending} onClick={() => save.mutate({ accountId: account.id, data: { on, note: note.trim() || undefined } })}>
            Set aside
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Review on">
          <div className="flex flex-wrap items-center gap-2">
            <Input type="date" aria-label="Review on" value={on} onChange={(event) => setOn(event.target.value)} className="w-44" />
            {QUICK.map((months) => (
              <Button key={months} size="sm" variant={on === monthsFromNow(months) ? "secondary" : "ghost"} onClick={() => setOn(monthsFromNow(months))}>
                {months} months
              </Button>
            ))}
          </div>
        </Field>
        <Field label="Comment (optional)">
          <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
        </Field>
      </div>
    </Dialog>
  );
}
