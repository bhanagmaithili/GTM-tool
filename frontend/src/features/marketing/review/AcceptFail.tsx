import { useState } from "react";

import { Button, Field, Textarea } from "@/shared/ui";

/** Approving a draft the Checker failed asks why first: the reason is required and is kept with the approval ("Accepted with N Checker fail: <reason> (<person>)"). */
export function AcceptFail({ busy, onApprove, onCancel }: { busy: boolean; onApprove: (reason: string) => void; onCancel: () => void }) {
  const [reason, setReason] = useState("");
  return (
    <div role="group" aria-label="Accept the Checker fail" className="flex w-full flex-col gap-2 rounded-md border border-danger p-3">
      <Field label="Why accept the fail?" hint="The Checker failed this draft. Say why you are approving it anyway. It stays on the piece.">
        <Textarea rows={2} value={reason} onChange={(event) => setReason(event.target.value)} />
      </Field>
      <div className="flex gap-2">
        <Button variant="primary" disabled={busy || !reason.trim()} onClick={() => onApprove(reason.trim())}>
          Approve with this reason
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
