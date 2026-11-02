import { useCallback, useMemo } from "react";

import { usePreference } from "./preferences";

export interface SavedView<F> {
  id: string;
  name: string;
  filters: Partial<F>;
}

const MAX_VIEWS = 20;

function sameValue(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((value) => b.includes(value));
  return a === b;
}

/**
 * Whether these saved filters are what's on screen. It goes by the filters the page has today, so a view saved before a
 * filter was added or removed still matches, and a filter missing from the view counts as off.
 */
export function matchesView<F extends object>(filters: Partial<F>, current: F, blank: F): boolean {
  return (Object.keys(current) as (keyof F)[]).every((key) => sameValue(key in filters ? filters[key] : blank[key], current[key]));
}

/**
 * A person's own named sets of filters on a list, kept on the server so they follow them to any device. Each page says what
 * counts as its filters; `key` names where they're kept, e.g. "accounts.views".
 */
export function useSavedViews<F extends object>(key: string, current: F, blank: F) {
  const [views, setViews, loaded] = usePreference<SavedView<F>[]>(key, []);
  const active = useMemo(() => views.find((view) => matchesView(view.filters, current, blank)), [blank, current, views]);

  const save = useCallback(
    (name: string): SavedView<F> => {
      const view = { id: crypto.randomUUID(), name, filters: current };
      // The same name replaces the old one, and the oldest drops off past the limit.
      setViews([...views.filter((other) => other.name.toLowerCase() !== name.toLowerCase()), view].slice(-MAX_VIEWS));
      return view;
    },
    [current, setViews, views],
  );
  const remove = useCallback((id: string) => setViews(views.filter((view) => view.id !== id)), [setViews, views]);

  return { views, active, save, remove, loaded };
}
