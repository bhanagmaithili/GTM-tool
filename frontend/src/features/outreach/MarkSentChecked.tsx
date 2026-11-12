import { CheckCircle2 } from "lucide-react";
import { useState } from "react";

import { markOutreachDraftSent } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { Button, Input, toast } from "@/shared/ui";
import { expectInWatchtower } from "./loop/expectInWatchtower";

/** Mark sent on LinkedIn, checked by Watchtower before the campaign moves on (when LinkedIn sending's check is on). */
export function MarkSentChecked({ draftId, disabled, onDone }: { draftId: string; disabled?: boolean; onDone: () => void }) {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const confirm = async () => {
    setBusy(true);
    try {
      await markOutreachDraftSent(draftId, { note: note.trim() || null });
      toast.success("Watchtower is checking LinkedIn");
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
      <Button size="sm" variant="ghost" disabled={disabled} data-tour="draft-mark-sent-checked" onClick={() => setAsking(true)}>
        <CheckCircle2 aria-hidden className="size-3.5" /> Mark sent
      </Button>
    );
  }
  return (
    <div role="dialog" aria-label="Mark sent" className="flex w-full flex-col gap-2 rounded-md border border-line px-3 py-2 text-xs text-fg">
      <span>Watchtower checks LinkedIn before the campaign moves on. Until it finds it, the step waits; if it doesn&apos;t, the card comes back.</span>
      <Input aria-label="Note" placeholder="Optional, e.g. sent on 28 Oct" maxLength={200} value={note} onChange={(event) => setNote(event.target.value)} />
      <span className="flex justify-end gap-2">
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
