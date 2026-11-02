import { useCallback, useEffect, useMemo } from "react";
import { useLocation } from "react-router-dom";

import type { useMe } from "@/shared/session/me";
import { usePreference } from "@/shared/session/preferences";
import { matchesView, useSavedViews } from "@/shared/session/savedViews";
import type { AccountsPersona } from "./persona";
import { filtersOf, noFilters, type AccountListState } from "./useAccountListState";
import { useViewCounts } from "./useViewCounts";
import { applyView, isEdited, viewsFor, type View } from "./views";

const BLANK = noFilters();
const savedId = (id: string) => `saved:${id}`;

interface Options {
  me: ReturnType<typeof useMe>["data"];
  persona: AccountsPersona;
  reviewer: boolean;
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
}

/** Which accounts someone is looking at: the views their role starts from, and the ones they've saved themselves. */
export function useAccountViews({ me, persona, reviewer, state, update }: Options) {
  const location = useLocation();
  const views = useMemo(() => viewsFor(persona, reviewer), [persona, reviewer]);
  const [remembered, remember, rememberedLoaded] = usePreference<string | null>("accounts.view", null);
  const counts = useViewCounts(views, Boolean(me));
  const current = useMemo(() => filtersOf(state), [state]);
  const saved = useSavedViews("accounts.views", current, BLANK);
  const currentView = views.find((view) => view.id === state.view);
  const currentSaved = saved.views.find((view) => savedId(view.id) === state.view);

  const pickView = useCallback(
    (view: View) => {
      remember(view.id);
      update(applyView(state, view));
    },
    [remember, state, update],
  );
  const openSaved = useCallback(
    (id: string) => {
      const view = saved.views.find((other) => other.id === id);
      if (!view) return;
      remember(savedId(id));
      update({ ...BLANK, ...view.filters, view: savedId(id) });
    },
    [remember, saved.views, update],
  );
  const saveCurrent = (name: string) => {
    const view = saved.save(name);
    remember(savedId(view.id));
    update({ view: savedId(view.id) });
  };

  // Opening /accounts with nothing in the URL starts on the person's view. A link with filters keeps exactly those.
  useEffect(() => {
    if (!me || state.view || location.search || !rememberedLoaded || !saved.loaded) return;
    const own = saved.views.find((view) => savedId(view.id) === remembered);
    if (own) return update({ ...BLANK, ...own.filters, view: savedId(own.id) });
    const start = views.find((view) => view.id === remembered) ?? views[0];
    if (start) update(applyView(state, start));
  }, [location.search, me, remembered, rememberedLoaded, saved.loaded, saved.views, state, update, views]);

  const filtersEdited = currentSaved ? !matchesView(currentSaved.filters, current, BLANK) : isEdited(state, currentView);
  const edited = currentSaved ? Boolean(state.q) || filtersEdited : filtersEdited;
  const resetView = () => {
    if (currentSaved) update({ ...BLANK, ...currentSaved.filters, q: "" });
    else if (currentView) update(applyView({ ...state, status: [], tier: [], fit: [], disposition: [], event: [], intent: [], journey: [], hq: [], channel: [], q: "", batch: "" }, currentView));
  };

  // A search isn't kept in a view, so only changed filters are worth saving.
  const offerSave = filtersEdited && !saved.active;
  return { views, counts, currentView, pickView, edited, offerSave, resetView, saved, openSaved, saveCurrent, savedActiveId: currentSaved?.id ?? saved.active?.id };
}
