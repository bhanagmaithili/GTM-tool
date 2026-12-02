import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Plan slot's research tools that run on a click: TSIA research, Google Trends and Who shows up. Their routes are in gtm/modules/content_plan/api.py, hand-typed until the generated client is regenerated. */
const BASE = "/api/v2/content-plan";

export interface TsiaFinding {
  title: string;
  url: string;
  summary: string;
  stat: string;
  kept: boolean;
}
export interface TsiaView {
  state: "none" | "running" | "done" | "failed";
  topic: string | null;
  items: TsiaFinding[];
  ideas: string[];
  note: string | null;
  runs_left_today: number;
  daily_limit: number;
  can_run: boolean;
}

/** The slot's TSIA research (the Studio agent "TSIA Scraper", public tsia.com pages only): not run, running, done or failed. While it runs, it is read again every few seconds. */
export function useTsia(runId: string) {
  return useQuery({
    queryKey: ["content-plan", "tsia", runId],
    queryFn: () => apiFetch<TsiaView>(`${BASE}/slots/${runId}/tsia`, { method: "GET" }),
    refetchInterval: (query) => (query.state.data?.state === "running" ? 5000 : false),
  });
}

/** Run TSIA research now: ONE paid Studio run for the slot's topic (the screen asks first). The answer arrives later, so the slot shows "running" until then. */
export function useRunTsia(runId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (topic: string | null) => apiFetch<TsiaView>(`${BASE}/slots/${runId}/tsia`, { method: "POST", body: JSON.stringify({ topic }), headers: { "Content-Type": "application/json" } }),
    onSuccess: (view) => client.setQueryData(["content-plan", "tsia", runId], view),
  });
}

/** Tick or untick the TSIA findings: the writer only gets the kept ones. */
export function useKeepTsia(runId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (kept: string[]) => apiFetch<TsiaView>(`${BASE}/slots/${runId}/tsia`, { method: "PUT", body: JSON.stringify({ kept }), headers: { "Content-Type": "application/json" } }),
    onSuccess: (view) => client.setQueryData(["content-plan", "tsia", runId], view),
  });
}

export interface TrendsResult {
  direction: "rising" | "falling" | "steady" | null;
  change_pct: number | null;
  rising: { query: string; value: string }[];
  top: { query: string; value: string }[];
  searches: number;
  calls_left_today: number;
  daily_limit: number;
  note: string | null;
}

/** Google Trends for a topic now (a click, never automatic): two SerpApi searches on the CRM's own limit of 5 a day. Says whether interest is rising or falling and lists related searches; writes nothing. */
export function useFindTrends() {
  return useMutation({
    mutationFn: (topic: string) => apiFetch<TrendsResult>(`${BASE}/trends`, { method: "POST", body: JSON.stringify({ topic }), headers: { "Content-Type": "application/json" } }),
  });
}

export interface WhoShowsUpRow {
  title: string;
  url: string;
  site: string;
  kind: "beacon" | "competitor" | "other";
  competitor: string | null;
}
export interface WhoShowsUpResult {
  items: WhoShowsUpRow[];
  ai_gaps: { prompt: string; engine: string; cited_instead: string[] }[];
  beacon_found: boolean;
  searches: number;
  calls_left_today: number;
  daily_cap: number;
  note: string | null;
}

/** Who shows up for a topic now (a click, never automatic): a Google and an Exa search on the same daily cap as Trending topics, each page marked Beacon, a tracked competitor or other, plus the AI answers audit's gaps that read like the topic. Writes nothing. */
export function useWhoShowsUp() {
  return useMutation({
    mutationFn: (topic: string) => apiFetch<WhoShowsUpResult>(`${BASE}/who-shows-up`, { method: "POST", body: JSON.stringify({ topic }), headers: { "Content-Type": "application/json" } }),
  });
}

export interface PublishedPiece {
  piece_id: string;
  title: string;
  kind: string;
  url: string;
  published_on: string;
  facts: string[];
}
export interface VoicePerson {
  id: string;
  name: string;
  topics: string[];
}
export interface PublishedList {
  items: PublishedPiece[];
  people: VoicePerson[];
  window_days: number;
}

/** What Beacon published in the last two weeks (to repurpose on a LinkedIn slot) and the active people with the topics each has recorded. Read only. */
export function usePublished(enabled: boolean) {
  return useQuery({ queryKey: ["content-plan", "published"], queryFn: () => apiFetch<PublishedList>(`${BASE}/published`, { method: "GET" }), enabled });
}
