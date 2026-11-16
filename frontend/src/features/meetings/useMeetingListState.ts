import { useSearchParams } from "react-router-dom";

import { planQuery, readPlanFilter, writePlanFilter, type PlanFilter } from "@/features/plan/planFilter";
import type { ListMeetingsParams } from "@/shared/api/generated/model";

export type View = "upcoming" | "needs_outcome" | "past";
export type Scope = "mine" | "team";
export type PrepFilter = "" | "ready" | "missing" | "review";
export type InternalFilter = "exclude" | "only" | "include";
export type HiddenFilter = "exclude" | "only" | "needs_account";

export interface MeetingListState {
  view: View;
  scope: Scope;
  rep: string;
  q: string;
  type: string[];
  level: string[];
  prep: PrepFilter;
  source: string[];
  abm_tier: string[];
  segment: string[];
  internal: InternalFilter;
  hidden: HiddenFilter;
  page: number;
  plan: PlanFilter | null;
}

export const PAGE_SIZE = 25;
const LISTS = ["type", "level", "source", "abm_tier", "segment"] as const;
const oneOf = <T extends string>(value: string | null, allowed: readonly T[], fallback: T): T => (allowed.includes(value as T) ? (value as T) : fallback);

/** The meetings list's view and filters, kept in the URL so a link opens the same list. */
export function useMeetingListState() {
  const [params, setParams] = useSearchParams();
  const state: MeetingListState = {
    view: oneOf(params.get("view"), ["upcoming", "needs_outcome", "past"] as const, "upcoming"),
    scope: oneOf(params.get("scope"), ["mine", "team"] as const, "mine"),
    rep: params.get("rep") ?? "",
    q: params.get("q") ?? "",
    type: params.getAll("type"),
    level: params.getAll("level"),
    prep: oneOf(params.get("prep"), ["", "ready", "missing", "review"] as const, ""),
    source: params.getAll("source"),
    abm_tier: params.getAll("abm_tier"),
    segment: params.getAll("segment"),
    internal: oneOf(params.get("internal"), ["exclude", "only", "include"] as const, "exclude"),
    hidden: oneOf(params.get("hidden"), ["exclude", "only", "needs_account"] as const, "exclude"),
    page: Math.max(0, Number(params.get("page") ?? 0) || 0),
    plan: readPlanFilter(params),
  };
  const update = (patch: Partial<MeetingListState>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if ("plan" in patch) writePlanFilter(next, patch.plan ?? null);
        for (const [key, value] of Object.entries(patch)) {
          if (key === "plan") continue;
          next.delete(key);
          if (Array.isArray(value)) value.forEach((item) => next.append(key, item));
          else if (value && !((key === "internal" || key === "hidden") && value === "exclude") && !(key === "page" && value === 0)) next.set(key, String(value));
        }
        // Any filter change starts again at the first page.
        if (!("page" in patch)) next.delete("page");
        if (patch.scope === "mine") next.delete("rep");
        return next;
      },
      { replace: true },
    );
  const hasFilters = Boolean(state.plan || state.rep || state.q || state.prep || state.internal !== "exclude" || state.hidden !== "exclude" || LISTS.some((key) => state[key].length));
  const reset = () => update({ plan: null, rep: "", q: "", type: [], level: [], prep: "", source: [], abm_tier: [], segment: [], internal: "exclude", hidden: "exclude" });
  const query: ListMeetingsParams = {
    view: state.view,
    scope: state.scope,
    limit: PAGE_SIZE,
    offset: state.page * PAGE_SIZE,
    internal: state.internal,
    hidden: state.hidden,
    ...planQuery(state.plan),
    ...(state.rep && state.scope === "team" ? { rep: state.rep } : {}),
    ...(state.q.trim() ? { q: state.q.trim() } : {}),
    ...(state.type.length ? { type: state.type } : {}),
    ...(state.level.length ? { level: state.level } : {}),
    ...(state.prep ? { prep: state.prep } : {}),
    ...(state.source.length ? { source: state.source } : {}),
    ...(state.abm_tier.length ? { abm_tier: state.abm_tier as never } : {}),
    ...(state.segment.length ? { segment: state.segment as never } : {}),
  };
  const creating = params.get("new") === "meeting";
  const setCreating = (open: boolean) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (open) next.set("new", "meeting");
        else next.delete("new");
        return next;
      },
      { replace: true },
    );
  return { state, update, reset, hasFilters, query, creating, setCreating };
}
