import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** What Watchtower has told the CRM, as the rep's own counts. No message text, names or unmatched people anywhere. */
export interface CatchUp {
  /** Their Watchtower has called the CRM at least once. False shows the "catching up" state. */
  reported: boolean;
  version: string | null;
  min_version: string;
  /** 0.3.9 or later and heard from in the last 3 days. */
  running: boolean;
  monitor_on: boolean;
  monitor_last_at: string | null;
  invitations_received: number;
  invitations_last_at: string | null;
  conversations_received: number;
  conversations_matched: number;
  conversations_last_at: string | null;
  /** LinkedIn touches added to prospects from what they did outside the CRM. */
  backfilled: number;
}

export type OpenReason = "marked_sent_not_seen" | "opened_not_seen" | "approved_not_sent";

/** One of the rep's own LinkedIn steps that isn't confirmed yet. */
export interface OpenStep {
  step_id: string;
  contact_id: string;
  name: string;
  channel: "connect" | "message";
  approved_at: string | null;
  sent_at: string | null;
  /** The date it started waiting. */
  since: string;
  reason: OpenReason;
}

const BASE = "/api/v2/linkedin-send/catch-up";
export const catchUpKey = ["linkedin-send", "catch-up"] as const;
export const openStepsKey = ["linkedin-send", "catch-up", "open"] as const;

/** The rep's catch-up status. Refreshed every 30 seconds while it's open. */
export function useCatchUp() {
  return useQuery({ queryKey: catchUpKey, queryFn: () => apiFetch<CatchUp>(BASE), refetchInterval: 30_000 });
}

/** The rep's LinkedIn steps Watchtower hasn't confirmed. */
export function useOpenSteps() {
  return useQuery({ queryKey: openStepsKey, queryFn: () => apiFetch<{ items: OpenStep[] }>(`${BASE}/open`), refetchInterval: 30_000 });
}

/** "I did this on LinkedIn" (mark sent: the rep's word, and the campaign moves on) or "Redo" (back in Review & send). Either way both are read again. */
export function useStepAction() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: "mark-sent" | "redo" }) => apiFetch<unknown>(`${BASE}/${id}/${action}`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: catchUpKey }),
  });
}

/** What a read showed: a pending invitation, a connection, or a conversation. */
export type SuggestionKind = "invite" | "connected" | "message";

/** What Watchtower read on LinkedIn for a suggestion (kept only while the question is open). */
export interface SuggestionRead {
  name: string | null;
  headline: string | null;
  company: string | null;
  /** Only a public /in/<slug> address gives a link. */
  linkedin_url: string | null;
  kind_label: string;
  seen_on: string | null;
}

/** Who in the CRM it may be. */
export interface SuggestionCrm {
  id: string;
  name: string;
  title: string | null;
  company: string | null;
  account_id: string | null;
  crm_path: string;
  linkedin_url: string | null;
}

export interface SuggestionWhy {
  name_matches: boolean;
  company_matches: boolean;
}

/** A LinkedIn row that may be this CRM person, for the rep to confirm: both sides of the guess. */
export interface SuggestionHeldLine {
  label: string;
  text: string;
}

export interface Suggestion {
  id: string;
  contact_id: string;
  name: string;
  company: string | null;
  kind: SuggestionKind;
  seen_on: string | null;
  first_seen_at: string;
  read: SuggestionRead;
  crm: SuggestionCrm;
  why: SuggestionWhy;
  /** What the other person wrote in the conversation that raised the question: held for this rep only, up to 14 days or until they answer. */
  held?: SuggestionHeldLine[];
}

const SUGGESTIONS = "/api/v2/linkedin-send/suggestions";
export const suggestionsKey = ["linkedin-send", "suggestions"] as const;

/** The rep's own "Is this them?" list. */
export function useSuggestions() {
  return useQuery({ queryKey: suggestionsKey, queryFn: () => apiFetch<{ items: Suggestion[] }>(SUGGESTIONS), refetchInterval: 30_000 });
}

/** Yes saves the address and settles the step the read proves; No is final for that pair. The open steps and the status are read again either way. */
export function useAnswerSuggestion() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, answer }: { id: string; answer: "yes" | "no" }) => apiFetch<unknown>(`${SUGGESTIONS}/${id}/answer`, { method: "POST", body: JSON.stringify({ answer }) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["linkedin-send"] }),
  });
}
