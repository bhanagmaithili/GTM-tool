import { useEffect, useState } from "react";

import type { DraftCard, ToneReadResult } from "@/shared/api/generated/model";
import { readOutreachDraftTone } from "@/shared/api/generated/outreach/outreach";

const DIDNT_RUN: ToneReadResult = { ran: false, flags: [], note: "The tone read didn't run: the AI didn't answer. The rules above still ran." };

/** The AI's read of a draft, the first time its words are looked at. It stays on the draft, so nothing's read twice, and a page load reads nothing. */
export function useDraftTone(card: DraftCard, enabled: boolean): { reading: boolean; read: ToneReadResult | null } {
  const unread = enabled && Boolean(card.message_check) && !card.message_check?.tone_read;
  const [found, setFound] = useState<{ words: string | null | undefined; read: ToneReadResult } | null>(null);
  const [reading, setReading] = useState(false);
  useEffect(() => {
    if (!unread) return;
    let live = true;
    setReading(true);
    void readOutreachDraftTone(card.id)
      .catch(() => DIDNT_RUN)
      .then((read) => {
        if (!live) return;
        setFound({ words: card.body, read });
        setReading(false);
      });
    return () => {
      live = false;
    };
  }, [card.id, card.body, unread]);
  return { reading, read: unread && found?.words === card.body ? found.read : null };
}
