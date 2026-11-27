import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

export type Rating = "hot" | "warm" | "cold";
export type Outcome = "demo_scheduled" | "cold" | "no_show";

export interface AccountMatch {
  id: string;
  name: string;
  owner?: string | null;
  open_deal_id?: string | null;
  open_deal_name?: string | null;
  open_deal_stage?: string | null;
}
export interface CaptureBody {
  name: string;
  company?: string | null;
  email?: string | null;
  title?: string | null;
  phone?: string | null;
  rating: Rating;
  note?: string | null;
  source?: "phone" | "scan" | "csv";
}
export interface CaptureResult {
  lead_id: string;
  existing: boolean;
  status: string;
  account?: AccountMatch | null;
  assigned_to?: string | null;
  routing?: string | null;
  deal_linked: boolean;
}
export interface EventLead {
  lead_id: string;
  name: string;
  company?: string | null;
  title?: string | null;
  status: string;
  rating?: Rating | null;
  note?: string | null;
  next_step?: string | null;
  next_step_due?: string | null;
  outcome?: Outcome | null;
  captured_by?: string | null;
  assigned_to?: string | null;
  account?: AccountMatch | null;
  suggestion?: Record<string, string> | null;
  suggestion_id?: string | null;
  end_status?: string | null;
  end_status_at?: string | null;
  deal_id?: string | null;
  convert_blocked?: string | null;
}
export interface LeadEdit {
  rating?: Rating;
  status?: "pending" | "marketing_lead" | "rejected";
  outcome?: Outcome | null;
  next_step?: string | null;
  next_step_due?: string | null;
}
export interface Debrief {
  event_id: string;
  leads: EventLead[];
  counts: Record<string, number>;
  agent_ready: boolean;
}
export interface Guest {
  id: string;
  person: string;
  account_name?: string | null;
  host?: string | null;
  time?: string | null;
  gift?: string | null;
  gift_given: boolean;
  attended?: boolean | null;
  lead_id?: string | null;
}
export interface EventChoice {
  id: string;
  name: string;
  date_start?: string | null;
}

const BASE = "/api/v2/events";
const json = (body: unknown) => ({ body: JSON.stringify(body) });

/** The events on today first (so the phone defaults to the right one), then every other event. */
export function useEventChoices() {
  return useQuery({
    queryKey: [BASE, "choices"],
    queryFn: async (): Promise<{ today: EventChoice[]; all: EventChoice[] }> => {
      const [today, all] = await Promise.all([apiFetch<EventChoice[]>(`${BASE}/during/today`), apiFetch<{ items: EventChoice[] }>(BASE)]);
      return { today, all: all.items };
    },
  });
}

export function useDebrief(eventId: string | undefined) {
  return useQuery({ queryKey: [BASE, eventId, "debrief"], enabled: Boolean(eventId), queryFn: () => apiFetch<Debrief>(`${BASE}/${eventId}/debrief`) });
}

export function useGuests(eventId: string | undefined) {
  return useQuery({ queryKey: [BASE, eventId, "guests"], enabled: Boolean(eventId), queryFn: () => apiFetch<Guest[]>(`${BASE}/${eventId}/guests`) });
}

export function useCapture(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CaptureBody) => apiFetch<CaptureResult>(`${BASE}/${eventId}/leads`, { method: "POST", ...json(body) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [BASE, eventId] }),
  });
}

export function useEditLead(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ leadId, edit }: { leadId: string; edit: LeadEdit }) => apiFetch<Debrief>(`${BASE}/${eventId}/debrief/leads/${leadId}`, { method: "PUT", ...json(edit) }),
    onSuccess: (data) => queryClient.setQueryData([BASE, eventId, "debrief"], data),
  });
}

export function useDecideSuggestion(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, verb }: { id: string; verb: "apply" | "dismiss" }) => apiFetch<Debrief>(`${BASE}/${eventId}/debrief/suggestions/${id}/${verb}`, { method: "POST" }),
    onSuccess: (data) => queryClient.setQueryData([BASE, eventId, "debrief"], data),
  });
}

/** Ask the debrief agent to propose updates for the day's leads. It only proposes: each answer shows on its lead and a person applies or dismisses it. */
export function useRunDebrief(eventId: string) {
  return useMutation({ mutationFn: (body: { day?: string | null; transcript?: string | null }) => apiFetch<{ run_id: string }>(`${BASE}/${eventId}/debrief/run`, { method: "POST", ...json(body) }) });
}

export function useEditGuest(eventId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, edit }: { id: string; edit: { gift_given?: boolean; attended?: boolean } }) => apiFetch<Guest>(`${BASE}/${eventId}/guests/${id}`, { method: "PATCH", ...json(edit) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [BASE, eventId, "guests"] }),
  });
}

export function useLogTouch(eventId: string) {
  return useMutation({ mutationFn: ({ leadId, kind }: { leadId: string; kind: "dinner" | "lunch" | "coffee" }) => apiFetch<void>(`${BASE}/${eventId}/leads/${leadId}/touches`, { method: "POST", ...json({ kind }) }) });
}

export function useRoutingSetting() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: [BASE, "settings"], queryFn: () => apiFetch<{ owner_routing_on: boolean }>(`${BASE}/during/settings`) });
  const save = useMutation({
    mutationFn: (owner_routing_on: boolean) => apiFetch<{ owner_routing_on: boolean }>(`${BASE}/during/settings`, { method: "PUT", ...json({ owner_routing_on }) }),
    onSuccess: (data) => queryClient.setQueryData([BASE, "settings"], data),
  });
  return { query, save };
}
