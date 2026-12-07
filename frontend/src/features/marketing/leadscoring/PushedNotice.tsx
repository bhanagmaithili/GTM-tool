import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Textarea } from "@/shared/ui";
import { usePushState, useSendBack } from "./leadScoringApi";

/** On a lead's page: marketing pushed this person to sales, by whom and why. The SDR it went to can send it back with a reason; the marketer who pushed is told. Shows nothing for anyone else. */
export function PushedNotice({ leadId }: { leadId: string }) {
  const state = usePushState(leadId).data;
  const back = useSendBack(leadId);
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!state?.pushed) return null;
  return (
    <section aria-label="Pushed by marketing" className="mb-4 flex flex-col gap-2 rounded-md bg-surface-muted p-3 text-sm">
      <p><strong>Pushed by marketing</strong>{state.by ? ` (${state.by})` : ""}: {state.reason}</p>
      {state.can_send_back ? (
        open ? (
          <>
            <label className="flex flex-col gap-1 text-xs font-medium">Why are you sending it back?
              <Textarea rows={2} value={reason} onChange={(e) => { setReason(e.target.value); setError(null); }} />
            </label>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" disabled={!reason.trim()} loading={back.isPending} onClick={() => back.mutate(reason, { onError: (e) => setError(e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.") })}>Send back to marketing</Button>
              <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            </div>
            {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
          </>
        ) : <div><Button size="sm" variant="secondary" onClick={() => setOpen(true)}>Send back to marketing</Button></div>
      ) : null}
    </section>
  );
}
