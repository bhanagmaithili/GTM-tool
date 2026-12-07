import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

const BASE = "/api/v2/content-plan";

export interface ResearchKeyword {
  keyword: string;
  impressions: number;
  clicks: number;
  source: "search_console" | "hand" | "research";
  intent?: string | null; // the Research agent's words, only for source research
  priority?: string | null;
  why?: string | null;
}
/** A page found for Suggest new topics: a top Google result or a competitor's page. The Research agent gets the kept ones. */
export interface WebSource {
  title: string;
  url: string;
  summary: string;
  kind: "google" | "competitor";
  kept: boolean;
}
export interface ResearchSet {
  id: string;
  state: "suggested" | "approved" | "rejected";
  keywords: ResearchKeyword[];
  min_impressions: number | null;
  suggested_at: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
}
export interface ResearchItem {
  run_id: string;
  channel: string | null;
  sequence_name: string;
  publish_on: string | null;
  slot_state: string | null;
  topic: string | null;
  research: ResearchSet | null;
  web_sources?: WebSource[]; // pages found for Suggest new topics, each with its kept flag
  research_status?: "none" | "running" | "done" | "failed";
  research_themes?: string[]; // the topics the Research agent suggested
  questions?: string[]; // the questions to answer chosen so far
}
export interface ResearchList {
  items: ResearchItem[];
  channels: string[];
}

export const MIN_IMPRESSIONS = [50, 100, 250, 500];
export const SUGGESTIONS = [3, 5, 8, 10];
const KEY = ["content-plan", "research"];
const json = { "Content-Type": "application/json" };

export function useResearchList(channel: string, state: string) {
  const query = new URLSearchParams();
  if (channel) query.set("channel", channel);
  if (state) query.set("state", state);
  return useQuery({ queryKey: [...KEY, channel, state], queryFn: () => apiFetch<ResearchList>(`${BASE}/research?${query}`, { method: "GET" }), staleTime: 30_000 });
}

function useAct<T>(path: (runId: string, body: T) => string, method: "POST" | "PUT", payload: (body: T) => unknown) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ runId, body }: { runId: string; body: T }) => apiFetch<ResearchItem>(path(runId, body), { method, body: payload(body) === undefined ? undefined : JSON.stringify(payload(body)), headers: json }),
    onSuccess: () => client.invalidateQueries({ queryKey: KEY }),
  });
}

export const useSuggest = () => useAct<{ min_impressions: number; suggestions: number }>((id) => `${BASE}/research/${id}/suggest`, "POST", (b) => b);
export const useSaveKeywords = () => useAct<{ keywords: { keyword: string }[] }>((id) => `${BASE}/research/${id}/keywords`, "PUT", (b) => b);
export const useSaveTopic = () => useAct<{ topic?: string; questions?: string[] }>((id) => `${BASE}/research/${id}/topic`, "PUT", (b) => b);
export const useApprove = () => useAct<null>((id) => `${BASE}/research/${id}/approve`, "POST", () => undefined);
export const useReject = () => useAct<null>((id) => `${BASE}/research/${id}/reject`, "POST", () => undefined);
