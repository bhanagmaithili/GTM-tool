import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { EventLead } from "../during/api";

const BASE = "/api/v2/events";
const json = (body: unknown) => ({ body: JSON.stringify(body) });

/** Every lead captured at one event (read-only). Same rows as the debrief, open to anyone signed in. Ended leads are included; the tab filters them. */
export function useCapturedLeads(eventId: string) {
  return useQuery({ queryKey: [BASE, eventId, "captured-leads"], queryFn: () => apiFetch<(EventLead & { captured_at?: string | null })[]>(`${BASE}/${eventId}/captured-leads`) });
}

/** The words a lead can end with (admins edit the list in the events settings). */
export function useEndStatuses(enabled: boolean) {
  return useQuery({ queryKey: [BASE, "end-statuses"], enabled, queryFn: () => apiFetch<{ statuses: string[] }>(`${BASE}/during/end-statuses`) });
}

export interface ConvertResult {
  lead_id: string;
  deal_id: string;
  deal_name: string;
  created: boolean;
  end_status: string;
}

/** End a lead with one of the words, or reopen it (null). */
export function useSetEndStatus(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ leadId, endStatus }: { leadId: string; endStatus: string | null }) => apiFetch<EventLead>(`${BASE}/${eventId}/leads/${leadId}/end-status`, { method: "PUT", ...json({ end_status: endStatus }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [BASE, eventId] }),
  });
}

/** Make the lead's deal (or use the account's open one) and end the lead as converted. Nothing is sent. */
export function useConvertLead(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (leadId: string) => apiFetch<ConvertResult>(`${BASE}/${eventId}/leads/${leadId}/convert`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [BASE, eventId] }),
  });
}

export interface FollowupRating { rating: "hot" | "warm" | "cold"; sequence_id: string; sequence_name?: string | null; started_at?: string | null; people_enrolled: number; people_left_out: number }
export interface Followup { can_edit: boolean; ratings: FollowupRating[] }
export interface FollowupStarted { ratings: { rating: string; sequence_id: string; leads: number; enrolled: number; queued: number }[]; left_out: { name: string; reason: string }[] }

/** The reviewed sequence named for each lead rating (E49-2). */
export function useFollowup(eventId: string) {
  return useQuery({ queryKey: [BASE, eventId, "followup"], queryFn: () => apiFetch<Followup>(`${BASE}/${eventId}/followup`) });
}

export function useSaveFollowup(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { hot: string | null; warm: string | null; cold: string | null }) => apiFetch<Followup>(`${BASE}/${eventId}/followup`, { method: "PUT", ...json(body) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [BASE, eventId, "followup"] }),
  });
}

/** Enrol the open leads by rating. Nothing is sent: every email waits for a person in Review and send. */
export function useStartFollowup(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<FollowupStarted>(`${BASE}/${eventId}/followup/start`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [BASE, eventId, "followup"] }),
  });
}
