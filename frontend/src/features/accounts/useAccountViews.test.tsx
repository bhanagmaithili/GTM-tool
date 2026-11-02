import { act, renderHook } from "@testing-library/react";
import { useCallback, useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { blankListState, type AccountListState } from "./useAccountListState";
import { useAccountViews } from "./useAccountViews";

const store = vi.hoisted(() => new Map<string, unknown>());
vi.mock("@/shared/session/preferences", async () => {
  const { useState: useReactState } = await import("react");
  return {
    usePreference: <T,>(key: string, fallback: T) => {
      const [value, setValue] = useReactState<T>(store.has(key) ? (store.get(key) as T) : fallback);
      const set = (next: T) => {
        store.set(key, next);
        setValue(next);
      };
      return [value, set, true] as const;
    },
  };
});
vi.mock("./useViewCounts", () => ({ useViewCounts: () => ({}) }));

const me = { id: "u1", role: "ae" } as never;

function setup(start: Partial<AccountListState> = {}, url = "/accounts?x=1") {
  return renderHook(
    () => {
      const [state, setState] = useState<AccountListState>({ ...blankListState(), ...start });
      const update = useCallback((patch: Partial<AccountListState>) => setState((current) => ({ ...current, ...patch })), []);
      return { state, update, ...useAccountViews({ me, persona: "ae", reviewer: false, state, update }) };
    },
    { wrapper: ({ children }) => <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter> },
  );
}

describe("useAccountViews", () => {
  beforeEach(() => store.clear());

  it("doesn't offer to save a view nobody has changed", () => {
    const { result } = setup({ view: "mine", mine: true, sort: "intent_desc" });

    expect(result.current.edited).toBe(false);
    expect(result.current.offerSave).toBe(false);
  });

  it("saves the filters on screen, late and open deal included, and opens them again", () => {
    const { result } = setup({ view: "mine", mine: true, sort: "late_desc", outreach: "late", open_deal: "true", status: ["in_pipeline"], q: "acme" });

    expect(result.current.offerSave).toBe(true);
    act(() => result.current.saveCurrent("Late deals"));
    const [view] = result.current.saved.views;
    expect(view.name).toBe("Late deals");
    expect(view.filters).toMatchObject({ mine: true, sort: "late_desc", outreach: "late", open_deal: "true", status: ["in_pipeline"] });
    expect(view.filters).not.toHaveProperty("q");
    expect(result.current.state.view).toBe(`saved:${view.id}`);
    expect(result.current.offerSave).toBe(false);

    act(() => result.current.pickView(result.current.views[0]));
    expect(result.current.state.outreach).toBe("");
    act(() => result.current.openSaved(view.id));
    expect(result.current.state).toMatchObject({ view: `saved:${view.id}`, outreach: "late", open_deal: "true", status: ["in_pipeline"], sort: "late_desc" });
    expect(store.get("accounts.view")).toBe(`saved:${view.id}`);
  });

  it("says a saved view's been edited, and Reset puts it back", () => {
    const { result } = setup({ view: "mine", mine: true, sort: "intent_desc", status: ["cold"] });
    act(() => result.current.saveCurrent("My cold"));
    expect(result.current.edited).toBe(false);

    act(() => result.current.update({ status: ["cold", "in_progress"] }));
    expect(result.current.edited).toBe(true);
    expect(result.current.offerSave).toBe(true);

    act(() => result.current.resetView());
    expect(result.current.state.status).toEqual(["cold"]);
    expect(result.current.edited).toBe(false);
  });

  it("starts on the saved view someone was last on", () => {
    store.set("accounts.views", [{ id: "v1", name: "Quiet ones", filters: { touched: "quiet", sort: "touched_asc" } }]);
    store.set("accounts.view", "saved:v1");

    const { result } = setup({}, "/accounts");

    expect(result.current.state).toMatchObject({ view: "saved:v1", touched: "quiet", sort: "touched_asc" });
    expect(result.current.savedActiveId).toBe("v1");
  });

  it("starts on the person's first view when they've saved nothing", () => {
    const { result } = setup({}, "/accounts");

    expect(result.current.state.view).toBe("mine");
  });
});
