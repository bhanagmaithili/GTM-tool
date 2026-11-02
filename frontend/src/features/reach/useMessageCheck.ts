import { useEffect, useState } from "react";

import type { MessageCheck } from "@/shared/api/generated/model";
import { checkMessage } from "@/shared/api/generated/outreach/outreach";

/** The server's check on what a rep is typing, a moment after they stop. It spends nothing, and the send itself is checked again whatever this says. */
export function useMessageCheck(body: string, channel: string, prospectId: string | null | undefined, enabled = true): MessageCheck | null {
  const [check, setCheck] = useState<MessageCheck | null>(null);
  useEffect(() => {
    if (!enabled || !body.trim()) {
      setCheck(null);
      return;
    }
    let live = true;
    const timer = window.setTimeout(() => {
      void checkMessage({ body, channel, prospect_id: prospectId ?? null }).then(
        (found) => live && setCheck(found),
        () => undefined,
      );
    }, 400);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [body, channel, prospectId, enabled]);
  return check;
}
