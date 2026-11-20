import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { Button, Tag } from "@/shared/ui";

import { refreshPieces, useRecheckContentPiece } from "./recheckApi";

/** What the piece says about re-checking (gtm/modules/content/schemas.py); not in the generated type until it is regenerated. */
export interface RecheckExtras {
  check_stale?: boolean;
  can_recheck?: boolean;
  rechecking?: boolean;
  recheck_note?: string | null;
}

const POLL_MS = 15000;

/** The Checker panel's header line: "Edited since the last check", why a new check can't start, and the Re-check button. Re-check is a paid Studio run, so it asks first; it is never pressed for you, and the verdict shows here when it lands. */
export function RecheckBar({ piece }: { piece: ContentPieceDetail }) {
  const { check_stale: stale, can_recheck: can, rechecking, recheck_note: note } = piece as ContentPieceDetail & RecheckExtras;
  return stale || can || rechecking || note ? <RecheckLine piece={piece} /> : null; // the hooks live below, so a panel with nothing to say about re-checking needs no query client
}

function RecheckLine({ piece }: { piece: ContentPieceDetail }) {
  const { check_stale: stale, can_recheck: can, rechecking, recheck_note: note } = piece as ContentPieceDetail & RecheckExtras;
  const client = useQueryClient();
  const recheck = useRecheckContentPiece();
  const [asking, setAsking] = useState(false);
  useEffect(() => {
    if (!rechecking) return;
    const timer = window.setInterval(() => void refreshPieces(client), POLL_MS);
    return () => window.clearInterval(timer);
  }, [rechecking, client]);
  const failed = recheck.error instanceof Error ? recheck.error.message : null;
  const shown = note && !piece.can_edit ? note.replace(/\s*Edit it first\.?\s*$/, "") : note; // someone who cannot edit the draft is not told to edit it
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        {stale ? <Tag color="amber">Edited since the last check</Tag> : null}
        {rechecking ? <Tag color="blue">Checking now</Tag> : null}
        {can && !asking ? (
          <Button size="sm" disabled={recheck.isPending} onClick={() => setAsking(true)}>
            Re-check
          </Button>
        ) : null}
      </div>
      {asking ? (
        <div role="group" aria-label="Confirm re-check" className="flex flex-col gap-2 rounded-md border border-line p-2 text-sm">
          <p>This runs the Checker again in Studio on the text as it is now. It is a paid run. Run it?</p>
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={recheck.isPending}
              onClick={() => recheck.mutate(piece.id, { onSettled: () => setAsking(false) })}
            >
              Yes, re-check
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
      {failed ? <p role="alert" className="text-sm text-danger">{failed}</p> : shown && !rechecking ? <p className="text-sm text-fg-muted">{shown}</p> : null}
    </div>
  );
}
