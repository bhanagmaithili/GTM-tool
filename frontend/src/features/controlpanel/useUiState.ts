import { useCallback, useState } from "react";

import { useAuth } from "@/shared/session/auth";

/** A small per-person setting kept in this browser (the period; which sections are folded). Storage can be refused, so the page works without it. */
function load<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function usePersisted<T>(name: string, fallback: T): [T, (value: T) => void] {
  const { user } = useAuth();
  const key = `controlpanel:${user?.id ?? "anon"}:${name}`;
  const [value, setValue] = useState<T>(() => load(key, fallback));
  const set = useCallback((next: T) => {
    setValue(next);
    try {
      window.localStorage.setItem(key, JSON.stringify(next));
    } catch {
      /* kept for this visit only */
    }
  }, [key]);
  return [value, set];
}

export type Period = "week" | "month" | "quarter";
export const PERIODS: { value: Period; label: string }[] = [
  { value: "week", label: "This week" }, { value: "month", label: "This month" }, { value: "quarter", label: "This quarter" },
];
