import { useSearchParams } from "react-router-dom";

import type { PicklistOption } from "@/shared/api/generated/model";
import { ALL, DEFAULT_VIEW, PLAYBOOK, SORTS, type Audience, type Sort, type View } from "./filters";

const TAB_KEY = "crm.dataroom.tab";
const AUDIENCES: Audience[] = ["all", "shareable", "internal"];

function remembered(): string | null {
  try {
    return localStorage.getItem(TAB_KEY);
  } catch {
    return null;
  }
}

function remember(tab: string) {
  try {
    localStorage.setItem(TAB_KEY, tab);
  } catch {
    // A private window: the tab just isn't remembered.
  }
}

/**
 * What the Data room shows lives in the URL, so a view can be shared and a deal can link straight
 * to the content for its stage: ?tab=decks&q=pricing&stage=poc_wip&audience=shareable&item=<id>.
 * The last tab is remembered per person.
 */
export function useDataRoomView(categories: PicklistOption[]) {
  const [params, setParams] = useSearchParams();
  const tabs = new Set([ALL, PLAYBOOK, ...categories.map((option) => option.value)]);
  // A link that carries a search, a stage or an item (a deal's "See all", say) opens the library, not the last tab.
  const linked = ["q", "stage", "audience", "item"].some((key) => params.has(key));
  const asked = params.get("tab") ?? (linked ? null : remembered());
  const audience = params.get("audience") as Audience | null;
  const sort = params.get("sort") as Sort | null;
  const view: View = {
    tab: asked && (tabs.has(asked) || !categories.length) ? asked : ALL,
    q: params.get("q") ?? "",
    stages: (params.get("stage") ?? "").split(",").filter(Boolean),
    audience: audience && AUDIENCES.includes(audience) ? audience : DEFAULT_VIEW.audience,
    sort: sort && SORTS.some((option) => option.value === sort) ? sort : DEFAULT_VIEW.sort,
  };

  const set = (change: Record<string, string | null>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(change)) {
          if (value) next.set(key, value);
          else next.delete(key);
        }
        return next;
      },
      { replace: true },
    );

  return {
    view,
    update: (change: Partial<View>) => {
      if (change.tab) remember(change.tab);
      set({
        ...("tab" in change ? { tab: change.tab === ALL ? null : (change.tab ?? null), at: null } : {}),
        ...("q" in change ? { q: change.q || null } : {}),
        ...("stages" in change ? { stage: change.stages?.join(",") || null } : {}),
        ...("audience" in change ? { audience: change.audience === DEFAULT_VIEW.audience ? null : (change.audience ?? null) } : {}),
        ...("sort" in change ? { sort: change.sort === DEFAULT_VIEW.sort ? null : (change.sort ?? null) } : {}),
      });
    },
    previewId: params.get("item"),
    setPreviewId: (id: string | null) => set({ item: id }),
    anchor: params.get("at"),
    /** Opens the playbook at a section, clearing the search that found it. */
    showPlaybook: (at: string | null) => {
      remember(PLAYBOOK);
      set({ tab: PLAYBOOK, q: null, at });
    },
  };
}
