import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The Organic and AEO API (hand D, gtm/modules/marketing_organic), typed by hand from section 5 of the build contract until the generated client is regenerated on the assembled tip. Nothing here posts, sends or publishes: every write is a button a person pressed. A refusal is HTTP 409 with the exact words in `detail`. */
const BASE = "/api/v2/marketing/organic";

export type Banner = { kind: "info" | "warn" | "bad"; text: string } | null;
export interface RunRow { id: string; at: string; status: "done" | "partial" | "needs_input" | "failed" | "running" | (string & {}); message: string; what_to_do: string; what?: string }
export interface Gap { id: string; prompt: string; engine: string; cited_instead: string[]; seen_weeks: number; status: "open" | "in_plan" | "ignored"; slot_id?: string | null; slot_date?: string | null; slot_url?: string | null; ignored_by?: string | null }
export interface Published { piece_id: string; title: string; published_on: string | null; gap_id?: string | null; cited_since?: string | null; tracked?: boolean; question?: string | null; note?: string | null }
export interface TrendPoint { week: string; chatgpt: number | null; claude: number | null; google_aio: number | null }
export interface AiAnswers {
  week_of: string | null; last_read_at: string | null; next_read: string | null; prompts_tracked: number | null; citations: { chatgpt: number | null; claude: number | null; google_aio: number | null }; mention_rate: number | null;
  trend: TrendPoint[]; gaps: Gap[]; published: Published[]; runs: RunRow[]; banner: Banner; channel_id: string | null;
}
export interface Finding {
  id: string; severity: "high" | "medium" | "low"; page: string | null; detail: string; first_seen: string; status: "open" | "fixed" | "dismissed"; flag: "please_check" | null; task_id?: string | null; task_url?: string | null; piece_id?: string | null; piece_url?: string | null; task_due?: string | null; hidden_below_threshold?: boolean;
  note?: string | null; fixed_on?: string | null;
}
export interface SiteAudit {
  next_run: string | null; stats: { open: number; high: number; medium: number; low: number; pages_checked: number | null; fixed_since: number };
  findings: Finding[]; hidden_count: number; threshold?: "low" | "medium" | "high"; runs: RunRow[];
  search_console: { property: string | null; last_read: string | null; weeks_stored: number | null; last_week?: string | null; unmatched_pages: number | null }; banner: Banner; channel_id: string | null;
}

const KEY = [BASE];
const post = <T,>(path: string) => apiFetch<T>(`${BASE}${path}`, { method: "POST" });
export const useAiAnswers = () => useQuery({ queryKey: [...KEY, "ai-answers"], queryFn: () => apiFetch<AiAnswers>(`${BASE}/ai-answers`), retry: false });
export const useSiteAudit = () => useQuery({ queryKey: [...KEY, "site-audit"], queryFn: () => apiFetch<SiteAudit>(`${BASE}/site-audit`), retry: false });

function useAct<A, T>(call: (arg: A) => Promise<T>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: call, onSuccess: () => client.invalidateQueries({ queryKey: KEY }) });
}
export const useRunMonitor = () => useAct<void, unknown>(() => post("/ai-answers/run"));
export const useRunAudit = () => useAct<void, unknown>(() => post("/site-audit/run"));
export const useGapAction = () => useAct<string, { slot_id?: string; slot_date?: string }>((path) => post(path)); // /gaps/{id}/add-to-plan | /ignore | /reopen
export const useFindingAction = () => useAct<string, { piece_id?: string; piece_url?: string; already?: boolean; message?: string; task_url?: string | null }>((path) => post(path)); // /findings/{id}/fix | /add-to-plan | /ignore | /confirm-fixed | /still-wrong
