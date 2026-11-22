import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";
import type { ResearchKeyword } from "./researchApi";

const BASE = "/api/v2/content-plan";

export interface SlotBrief {
  topic: string | null;
  keyword_source: "approved_set" | "hand" | null;
  hand_keywords: string[];
  reader: string | null;
  angle: string | null;
  cta: string | null;
  competitor?: string | null; // comparison pages only: the rival, read by the draft gate when no piece names one
  competitor_notes?: string | null; // comparison pages only: public facts about the rival, one block per source
  proof_points: string[];
  proof_text?: string[]; // proof points as claim text, one per line: what a v2 drafter reads
  notes: string | null;
}
export interface SlotItem {
  needs_competitor?: boolean; // a comparison page slot: its brief asks for the rival and the research about them
  run_id: string;
  channel: string | null;
  sequence_name: string;
  publish_on: string | null;
  planned_on: string | null;
  starts_on: string;
  slot_state: "to_plan" | "in_queue" | "triggered";
  lane?: "to_plan" | "in_queue" | "running" | "drafting" | "packaging" | "needs_attention" | "done";
  note?: string | null;
  piece_id?: string | null;
  project?: boolean;
  step_text?: string | null;
  step_person_id?: string | null;
  step_kind?: string | null;
  piece_title?: string | null;
  piece_status?: string | null;
  brief: SlotBrief;
  missing: string[];
  research_state: "none" | "suggested" | "approved" | "rejected";
  research_keywords: ResearchKeyword[];
  research_status?: "none" | "running" | "done" | "failed"; // the Studio Research agent's run for this slot
  research_themes?: string[]; // up to 5 suggested themes: one click fills the brief topic
  research_sources?: { title: string; url: string; why?: string | null; in_input?: boolean }[];
  research_note?: string | null; // why the research did not finish, in plain words
  owner: { id: string; name: string } | null; // the channel's owner (the Owner filter)
}
export interface SlotList {
  to_plan: SlotItem[];
  in_queue: SlotItem[];
  started?: SlotItem[];
  channels: string[];
  addable?: string[]; // what "Add an unplanned piece" offers: new flow, set up and approved, Active, not a Project
  notes: string[];
}
export interface SlotOptions {
  readers: string[];
  angles: string[];
  ctas: string[];
  proof_points: string[];
  max_move_days: number;
}

const KEY = ["content-plan", "slots"];
const json = { "Content-Type": "application/json" };

export function useSlots(channel: string) {
  const query = channel ? `?channel=${encodeURIComponent(channel)}` : "";
  return useQuery({ queryKey: [...KEY, channel], queryFn: () => apiFetch<SlotList>(`${BASE}/slots${query}`, { method: "GET" }), staleTime: 30_000 });
}

export function useSlotOptions() {
  return useQuery({ queryKey: ["content-plan", "slot-options"], queryFn: () => apiFetch<SlotOptions>(`${BASE}/slots/options`, { method: "GET" }), staleTime: 600_000 });
}

export function useSaveBrief() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ runId, body }: { runId: string; body: SlotBrief }) => apiFetch<SlotItem>(`${BASE}/slots/${runId}/brief`, { method: "PUT", body: JSON.stringify(body), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

export function useMoveDate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ runId, publishOn }: { runId: string; publishOn: string }) => apiFetch<SlotItem>(`${BASE}/slots/${runId}/publish-on`, { method: "PUT", body: JSON.stringify({ publish_on: publishOn }), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

export interface NewSlot {
  channel: string;
  publish_on: string;
  topic?: string; // saved as the slot's topic
}

/** Add an unplanned piece: a slot made by hand for a channel. Starts nothing; it lands in To plan. */
export function useAddSlot() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: NewSlot) => apiFetch<SlotItem>(`${BASE}/slots`, { method: "POST", body: JSON.stringify(body), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

export interface CreateAheadResult {
  created: number;
  channels: { channel: string; created: number; note?: string | null }[];
}

/** Make the empty slots now, for every new-flow channel that is set up and approved (the daily sweep does it too). Makes slot rows only. */
export function useCreateSlots() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<CreateAheadResult>(`${BASE}/slots/create-ahead`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

export interface RunNowResult {
  slot: SlotItem;
  message: string;
}

/** Admin only (a test): start one new-flow slot at once, whatever its dates, the way saving a complete brief does. The server keeps every guard (agent named, switch and pay gate for a real agent). */
export function useStepDone() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ runId, launchOn }: { runId: string; launchOn?: string }) => apiFetch<SlotItem>(`${BASE}/slots/${runId}/steps/next/done`, { method: "POST", body: JSON.stringify({ launch_on: launchOn ?? null }), headers: { "Content-Type": "application/json" } }),
    onSettled: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

/** Write it myself: start this slot with an empty draft piece for the person and no agent. Nothing is drafted, sent or paid for. */
export function useWriteMyself() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => apiFetch<SlotItem>(`${BASE}/slots/${runId}/write-myself`, { method: "POST" }),
    onSettled: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

export function useRunNow() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => apiFetch<RunNowResult>(`${BASE}/slots/${runId}/run-now`, { method: "POST" }),
    onSettled: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

/** Run research now: ONE paid Studio run of the Research agent for this slot (the screen asks first). Works whatever "Research runs by itself" says. */
export function useRunResearch() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => apiFetch<SlotItem>(`${BASE}/slots/${runId}/research/run`, { method: "POST" }),
    onSettled: () => client.invalidateQueries({ queryKey: ["content-plan"] }),
  });
}

export function useResearchAuto() {
  return useQuery({ queryKey: ["content-plan", "research-auto"], queryFn: () => apiFetch<{ on: boolean }>(`${BASE}/research-auto`), retry: false });
}

/** The CEO's setting "Research runs by itself on new slots" (ships OFF). */
export function useSaveResearchAuto() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (on: boolean) => apiFetch<{ on: boolean }>(`${BASE}/research-auto`, { method: "PUT", body: JSON.stringify({ on }) }),
    onSettled: () => client.invalidateQueries({ queryKey: ["content-plan", "research-auto"] }),
  });
}
