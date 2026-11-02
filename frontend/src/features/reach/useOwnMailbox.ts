import { useQuery } from "@tanstack/react-query";

import { gmailStatus } from "@/shared/api/legacyWork";
import type { SendingFromValue } from "./SendingFrom";

/** What the rep's own mailbox will send from, for the boxes that always use it. */
export function useOwnMailbox(enabled = true): { from: SendingFromValue | null; connected: boolean; canSend: boolean; loaded: boolean } {
  const gmail = useQuery({ queryKey: ["gmail-status"], queryFn: gmailStatus, staleTime: 5 * 60_000, enabled });
  const connected = Boolean(gmail.data?.connected);
  return {
    from: gmail.data ? { kind: "own", email: connected ? (gmail.data.email_address ?? null) : null, note: connected ? null : "Your Gmail isn't connected.", signature: connected ? gmail.data.signature : null } : null,
    connected,
    canSend: connected && Boolean(gmail.data?.has_send_scope),
    loaded: Boolean(gmail.data),
  };
}
