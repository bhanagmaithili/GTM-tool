import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/shared/api/http";

/** The goals routes (gtm/modules/marketing_goals/api.py), hand-typed until the generated client is regenerated on the assembled tip. */
export interface Person {
  id: string;
  name: string;
}
export interface GoalTarget {
  target: number;
  effective_from: string;
  reason: string | null;
  by: Person | null;
  at: string;
}
export interface Goal {
  id: string;
  level: "motion" | "category" | "channel";
  applies_to: string;
  motion_id: string | null;
  category: string | null;
  channel_id: string | null;
  metric: string;
  metric_label: string;
  measured: string;
  measured_label: string;
  by_date: string | null;
  owner: Person;
  red_below: number;
  orange_below: number;
  target: number | null;
  history: GoalTarget[];
  archived: boolean;
}
export interface OutputGoal {
  label: string | null;
  units: number | null;
  period: string | null;
  publish_days: string[];
  create_ahead_weeks: number | null;
  starts_on: string | null;
  ends_on: string | null;
  skip_holidays: boolean | null;
  new_flow: boolean;
}
export interface ChannelGoals {
  category: string | null;
  output: OutputGoal;
  channel_goals: Goal[];
  counts_toward: Goal[];
}
export interface AppliesChoice {
  value: string;
  label: string;
}
export interface GoalOptions {
  applies: Record<"motion" | "category" | "channel", AppliesChoice[]>;
  people: Person[];
  levels: string[];
  categories: string[];
  metrics: Record<string, string>;
  measured: Record<string, string>;
  effective_from: Record<string, string>;
  red_below: number;
  orange_below: number;
}
export interface NewGoal {
  level: "motion" | "category" | "channel";
  applies_to: string;
  metric: string;
  target: number;
  measured: string;
  by_date?: string | null;
  effective_from: string;
  effective_date?: string | null;
  owner_user_id: string;
  red_below?: number;
  orange_below?: number;
}
export interface TargetChange {
  target: number;
  effective_from: string;
  effective_date?: string | null;
  reason?: string;
}

const URL = "/api/v2/marketing/goals";
const key = (channelId: string) => ["marketing", "goals", "channel", channelId] as const;

export const useChannelGoals = (channelId: string) => useQuery({ queryKey: key(channelId), queryFn: () => apiFetch<ChannelGoals>(`${URL}/by-channel/${channelId}`), retry: false });
export const useGoals = (filters: { level?: string; owner?: string; archived?: boolean }, enabled = true) => {
  const q = new URLSearchParams();
  if (filters.level) q.set("level", filters.level);
  if (filters.owner) q.set("owner", filters.owner);
  if (filters.archived) q.set("archived", "true");
  return useQuery({ queryKey: ["marketing", "goals", "list", filters], queryFn: () => apiFetch<{ items: Goal[] }>(`${URL}${q.toString() ? `?${q}` : ""}`), retry: false, enabled });
};
export const useGoalOptions = (opts: { enabled?: boolean } = {}) => useQuery({ queryKey: ["marketing", "goals", "options"], queryFn: () => apiFetch<GoalOptions>(`${URL}/options`), retry: false, staleTime: 5 * 60_000, enabled: opts.enabled ?? true });

const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export function useAddGoal() {
  const client = useQueryClient();
  return useMutation({ mutationFn: (body: NewGoal) => apiFetch<Goal>(URL, json(body)), onSuccess: () => client.invalidateQueries({ queryKey: ["marketing", "goals"] }) });
}
export function useChangeTarget() {
  const client = useQueryClient();
  return useMutation({ mutationFn: (v: { goalId: string; body: TargetChange }) => apiFetch<Goal>(`${URL}/${v.goalId}/targets`, json(v.body)), onSuccess: () => client.invalidateQueries({ queryKey: ["marketing", "goals"] }) });
}
export function useArchiveGoal() {
  const client = useQueryClient();
  return useMutation({ mutationFn: (goalId: string) => apiFetch<Goal>(`${URL}/${goalId}`, { method: "DELETE" }), onSuccess: () => client.invalidateQueries({ queryKey: ["marketing", "goals"] }) });
}
