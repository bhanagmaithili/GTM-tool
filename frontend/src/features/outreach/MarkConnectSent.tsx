import { CheckCircle2 } from "lucide-react";
import { useState } from "react";

import { markOutreachConnectSent } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, toast } from "@/shared/ui";
import { expectInWatchtower } from "./loop/expectInWatchtower";

/** Interim Mark sent on a connection request (3 Nov 2026): Watchtower checks LinkedIn before the step counts as done. */
export function MarkConnectSent({ draftId, disabled, onDone }: { draftId: string; disabled?: boolean; onDone: () => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const confirm = async () => {
    setBusy(true);
    try {
      await markOutreachConnectSent(draftId);
      toast.success("Watchtower will check LinkedIn");
      void expectInWatchtower({ id: draftId });
      setAsking(false);
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "It wasn't marked sent");
    } finally {
      setBusy(false);
    }
  };
  if (!asking) {
    return (
      <Button size="sm" variant="ghost" disabled={disabled} data-tour="draft-mark-connect-sent" onClick={() => setAsking(true)}>
        <CheckCircle2 aria-hidden className="size-3.5" /> Mark sent
      </Button>
    );
  }
  return (
    <div role="dialog" aria-label="Mark sent" className="flex w-full flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2 text-xs text-fg">
      <span className="min-w-0 flex-1 basis-56">Watchtower will check LinkedIn for your invitation. If it is there, the step is marked done.</span>
      <span className="flex gap-2">
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => setAsking(false)}>
          Cancel
        </Button>
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void confirm()}>
          Confirm
        </Button>
      </span>
    </div>
  );
}
