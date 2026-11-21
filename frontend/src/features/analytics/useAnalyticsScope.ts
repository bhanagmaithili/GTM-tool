import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { formatDay } from "@/shared/lib/format";
import { resolveCustomRange } from "./customRange";

/** "All" reaches back as far as the server allows (three years). */
export const ALL_TIME = 36500;
export const DEFAULT_WINDOW = 7;

export const PRESETS = [
  { days: 1, label: "Today" },
  { days: 7, label: "1W" },
  { days: 30, label: "1M" },
  { days: 90, label: "3M" },
  { days: ALL_TIME, label: "All" },
] as const;

export const GEOGRAPHIES = [
  { value: "America", label: "America" },
  { value: "Rest of the World", label: "Rest of the World" },
  { value: "unassigned", label: "No geography" },
];

/** The slice every number on the page is computed over; the URL keeps the classic page's names (window, from, to, reps, geo). */
export interface AnalyticsScope {
  windowDays: number;
  /** A custom range, both ends or neither (YYYY-MM-DD). */
  from: string;
  to: string;
  reps: string[];
  geo: string[];
  /** The viewer's own time zone, set only by the Sales review (S-1.8); every other screen counts days in the workspace's. */
  tz?: string;
}

const list = (params: URLSearchParams, key: string) =>
  (params.get(key) ?? "")
    .split(",")
    .map((value) => value.trim())
    .filter(Boolean);

export function parseScope(params: URLSearchParams): AnalyticsScope {
  const raw = Number(params.get("window"));
  const { range } = resolveCustomRange(params.get("from") ?? "", params.get("to") ?? "");
  return {
    windowDays: Number.isFinite(raw) && raw > 0 ? Math.floor(raw) : DEFAULT_WINDOW,
    from: range?.from ?? "",
    to: range?.to ?? "",
    reps: list(params, "reps"),
    geo: list(params, "geo"),
  };
}

/** The scope as a query string, defaults left out so shared links stay short. */
export function scopeSearch(scope: AnalyticsScope): string {
  const params = new URLSearchParams();
  if (scope.from && scope.to) {
    params.set("from", scope.from);
    params.set("to", scope.to);
  } else if (scope.windowDays !== DEFAULT_WINDOW) {
    params.set("window", String(scope.windowDays));
  }
  if (scope.reps.length) params.set("reps", scope.reps.join(","));
  if (scope.geo.length) params.set("geo", scope.geo.join(","));
  return params.toString();
}

/** What a view keeps in the URL beside the scope (the picked campaign and its open rows), so a period or filter change doesn't lose it. */
const KEPT = ["campaign", "open"];

/** The query string after a scope change: the new scope, plus what the view keeps beside it. */
export function searchAfter(current: URLSearchParams, scope: AnalyticsScope): URLSearchParams {
  const next = new URLSearchParams(scopeSearch(scope));
  for (const key of KEPT) {
    const value = current.get(key);
    if (value) next.set(key, value);
  }
  return next;
}

export function isCustom(scope: AnalyticsScope): boolean {
  return Boolean(scope.from && scope.to);
}

/** "Last 7 days", "Today", "All time", or the custom dates. */
export function scopeLabel(scope: AnalyticsScope): string {
  if (isCustom(scope)) return `${formatDay(scope.from)} – ${formatDay(scope.to)}`;
  if (scope.windowDays === 1) return "Today";
  if (scope.windowDays >= ALL_TIME) return "All time";
  return `Last ${scope.windowDays} days`;
}

/** The dates a period covers, so two pages on "November" and "1M" can be told apart: a custom range as picked, a preset as the days back from today (the page counts today too). Nothing for Today or All time. */
export function scopeRange(scope: AnalyticsScope, today: Date = new Date()): string {
  if (isCustom(scope)) return `${formatDay(scope.from)} – ${formatDay(scope.to)}`;
  if (scope.windowDays <= 1 || scope.windowDays >= ALL_TIME) return "";
  const iso = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (scope.windowDays - 1));
  return `${formatDay(iso(start))} – ${formatDay(iso(today))}`;
}

/** The comparison period's name, for "vs …" hints. */
export function previousLabel(scope: AnalyticsScope): string {
  if (isCustom(scope)) return "the same length before";
  if (scope.windowDays === 1) return "yesterday";
  return scope.windowDays >= ALL_TIME ? "" : `the ${scope.windowDays} days before`;
}

export function useAnalyticsScope() {
  const [params, setParams] = useSearchParams();
  const scope = useMemo(() => parseScope(params), [params]);
  const update = useCallback(
    (patch: Partial<AnalyticsScope>) => {
      const next = { ...scope, ...patch };
      // A preset clears a custom range; a custom range overrides the presets.
      if (patch.windowDays !== undefined) Object.assign(next, { from: "", to: "" });
      setParams((current) => searchAfter(current, next), { replace: true });
    },
    [scope, setParams],
  );
  return { scope, update, search: scopeSearch(scope) };
}

/** The scope as the /api/v2/analytics endpoints take it. */
export function v2Params(scope: AnalyticsScope) {
  return {
    window_days: scope.windowDays,
    ...(isCustom(scope) ? { from_date: scope.from, to_date: scope.to } : {}),
    ...(scope.reps.length ? { rep_id: scope.reps } : {}),
    ...(scope.geo.length ? { geography: scope.geo } : {}),
    ...(scope.tz ? { tz: scope.tz } : {}),
  };
}
