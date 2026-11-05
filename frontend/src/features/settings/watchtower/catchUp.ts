import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** One LinkedIn step Watchtower still hasn't seen after the rep's catch-up. */
export interface CatchUpStep {
  id: string;
  prospect_name: string;
  channel: "connect" | "message";
  approved_at: string | null;
  /** Why it's still open, in a sentence the rep can act on: what was and wasn't confirmed. */
  reason: string;
}

/** A rep's LinkedIn catch-up with Watchtower 0.3.9: what has reached the CRM, and what is still open. Counts only; no message text. */
export interface CatchUp {
  /** Watchtower has reported since it became read-only. False shows the "catching up" state. */
  reported: boolean;
  invitations: number;
  invitations_at: string | null;
  conversations: number;
  conversations_at: string | null;
  version: string | null;
  min_version: string;
  monitor_on: boolean;
  monitor_last_at: string | null;
  open_steps: CatchUpStep[];
}

const BASE = "/api/v2/linkedin-send/catch-up";
export const catchUpKey = (userId?: string) => ["linkedin-send", "catch-up", userId ?? "me"] as const;
const withRep = (userId?: string) => (userId ? `?user_id=${encodeURIComponent(userId)}` : "");

/** The rep's own catch-up, or another rep's for an admin who is helping. Refreshed every 30 seconds while it's open. */
export function useCatchUp(userId?: string) {
  return useQuery({ queryKey: catchUpKey(userId), queryFn: () => apiFetch<CatchUp>(`${BASE}${withRep(userId)}`), refetchInterval: 30_000 });
}

/** "I did this on LinkedIn" (mark sent) or "Redo" (back to Review & send). Either way the list is read again, so it shows what the CRM now holds. */
export function useCatchUpStep(userId?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: "mark-sent" | "redo" }) => apiFetch<unknown>(`${BASE}/steps/${id}/${action}${withRep(userId)}`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catchUpKey(userId) }),
  });
}
