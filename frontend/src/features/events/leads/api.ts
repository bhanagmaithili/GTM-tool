import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { EventLead } from "../during/api";

/** Every lead captured at one event (read-only). Same rows as the debrief, open to anyone signed in. */
export function useCapturedLeads(eventId: string) {
  return useQuery({ queryKey: ["/api/v2/events", eventId, "captured-leads"], queryFn: () => apiFetch<(EventLead & { captured_at?: string | null })[]>(`/api/v2/events/${eventId}/captured-leads`) });
}
