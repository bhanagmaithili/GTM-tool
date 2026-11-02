import { describe, expect, it } from "vitest";

import { blankListState, type AccountListState } from "./useAccountListState";
import { applyView, isEdited, viewsFor } from "./views";

const ids = (persona: Parameters<typeof viewsFor>[0], reviewer = false) => viewsFor(persona, reviewer).map((view) => view.id);

describe("viewsFor", () => {
  it("gives each role its own views, the default first", () => {
    expect(ids("sdr")).toEqual(["mine", "late", "high_intent", "never", "thin", "everyone"]);
    expect(ids("ae")).toEqual(["mine", "late", "high_intent", "quiet", "never", "everyone"]);
    expect(ids("lead")).toEqual(["high_intent", "late", "quiet", "no_owner", "all"]);
    expect(ids("marketing")).toEqual(["marketing", "marketing_all"]);
  });

  it("gives a reviewer the views that fix data, and their own accounts to hand over", () => {
    expect(ids("ops", true)).toEqual(["no_owner", "no_sdr", "deal_no_owner", "thin", "no_domain", "mine", "all"]);
    expect(ids("sdr", true)[0]).toBe("no_owner");
  });

  it("asks the server for an open deal with no AE in Deal, no owner", () => {
    const view = viewsFor("ops", true).find((option) => option.id === "deal_no_owner");
    expect(view?.patch).toEqual({ ae: ["__unassigned__"], open_deal: "true" });
  });
});

describe("applyView", () => {
  const start = (patch: Partial<AccountListState> = {}): AccountListState => ({ ...blankListState(), ...patch });

  it("keeps the search and a status picked by hand, and resets what the view owns", () => {
    const high = viewsFor("sdr", false).find((view) => view.id === "high_intent")!;
    const next = applyView(start({ q: "acme", status: ["cold"], touched: "never", page: 4, pmax: "2" }), high);
    expect(next).toMatchObject({ q: "acme", status: ["cold"], touched: "", pmax: "", page: 0, mine: true, agent_intent: ["high"], sort: "intent_desc", view: "high_intent" });
  });

  it("clears the last view's owner filter when moving to one without it", () => {
    const [noOwner, , , thin] = viewsFor("ops", true);
    expect(applyView(applyView(start(), noOwner), thin).ae).toEqual([]);
  });
});

describe("isEdited", () => {
  const mine = viewsFor("sdr", false)[0];

  it("is false for the view as it comes, and for a search", () => {
    const state = applyView(blankListState(), mine);
    expect(isEdited(state, mine)).toBe(false);
    expect(isEdited({ ...state, q: "acme" }, mine)).toBe(false);
  });

  it("is true once a filter is added or a view's own filter changes", () => {
    const state = applyView(blankListState(), mine);
    expect(isEdited({ ...state, status: ["cold"] }, mine)).toBe(true);
    expect(isEdited({ ...state, touched: "never" }, mine)).toBe(true);
    expect(isEdited(state, undefined)).toBe(false);
  });
});
