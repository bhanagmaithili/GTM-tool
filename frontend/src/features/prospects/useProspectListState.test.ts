import { describe, expect, it } from "vitest";

import { blankListState, filtersOf, noFilters, toQuery } from "./useProspectListState";
import { applyView, isEdited, viewsFor } from "./views";

describe("the Assigned window", () => {
  it("is sent as a number of days, and nothing when off", () => {
    expect(toQuery({ ...blankListState(), assigned: "90" }, false)).toMatchObject({ assigned_within: 90 });
    expect(toQuery(blankListState(), false)).not.toHaveProperty("assigned_within");
  });
});

describe("what the list asks for", () => {
  it("sends the open-deal and calls filters", () => {
    const query = toQuery({ ...blankListState(), open_deal: true, calls: "not_since_sdr" }, false);
    expect(query).toMatchObject({ open_deal: true, calls: "not_since_sdr" });
    expect(toQuery(blankListState(), false)).not.toHaveProperty("open_deal");
  });

  it("At my deals reads open deals, not the account's status", () => {
    const view = viewsFor("ae", false).find((option) => option.id === "at_deals");
    expect(view?.patch).toMatchObject({ open_deal: true, mine: true });
    expect(view?.patch).not.toHaveProperty("account_status");
    const state = applyView(blankListState(), view!);
    expect(isEdited(state, view)).toBe(false);
    expect(isEdited({ ...state, open_deal: false }, view)).toBe(true);
  });
});

describe("a list of names", () => {
  it("is matched exactly unless the broad search is asked for, and one name is never exact", () => {
    expect(toQuery({ ...blankListState(), q: "PROS, Acme" }, false)).toMatchObject({ q: "PROS, Acme", exact: true });
    expect(toQuery({ ...blankListState(), q: "PROS, Acme", broad: true }, false)).not.toHaveProperty("exact");
    expect(toQuery({ ...blankListState(), q: "PROS" }, false)).not.toHaveProperty("exact");
  });
});

describe("what a saved view keeps", () => {
  it("keeps filters, Mine or All and the sort, but not the search, the tab or the page", () => {
    const filters = filtersOf({ ...blankListState(), q: "acme", view: "mine", page: 3, mine: true, sort: "touched", role: ["champion"] });
    expect(filters).toMatchObject({ mine: true, sort: "touched", role: ["champion"] });
    for (const dropped of ["q", "view", "page"]) expect(filters).not.toHaveProperty(dropped);
  });

  it("starts from every filter off", () => {
    expect(noFilters()).toMatchObject({ status: [], mine: false, calls: "", open_deal: false });
  });
});
