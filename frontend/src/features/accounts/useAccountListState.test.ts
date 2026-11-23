import { describe, expect, it } from "vitest";

import { DEFAULT_SORT, blankListState, filtersOf, noFilters, toQuery, type AccountListState } from "./useAccountListState";

const empty: AccountListState = {
  drill: null,
  status: [],
  tier: [],
  fit: [],
  ae: [],
  sdr: [],
  disposition: [],
  event: [],
  agent_intent: [],
  intent: [],
  journey: [],
  hq: [],
  channel: [],
  tag: [],
  motion: [], abm_tier: [],
  designation_contains: "",
  industry_contains: "",
  q: "",
  broad: false,
  mine: false,
  origin: "",
  touched: "",
  assigned: "",
  unresolved: "",
  open_deal: "", outreach: "", set_aside: "",
  view: "",
  pmin: "",
  pmax: "",
  batch: "",
  sort: DEFAULT_SORT,
  page: 0,
};

describe("the Assigned window", () => {
  it("is sent as a number of days, and nothing when off", () => {
    expect(toQuery({ ...empty, assigned: "30" }, false)).toEqual({ assigned_within: 30 });
    expect(toQuery({ ...empty, assigned: "" }, false)).toEqual({});
  });

  it("counts as an applied filter, and a link with a window nobody offers is ignored", () => {
    expect(blankListState().assigned).toBe("");
    expect(filtersOf({ ...blankListState(), assigned: "7" })).toMatchObject({ assigned: "7" });
  });
});

describe("toQuery", () => {
  it("sends nothing for an untouched list", () => {
    expect(toQuery(empty, false)).toEqual({});
  });

  it("maps continent, domain and prospect-count filters to the API's names", () => {
    const state = { ...empty, hq: ["europe", "__empty__"], unresolved: "true" as const, pmin: "1", pmax: "3" };
    expect(toQuery(state, false)).toEqual({
      hq: ["europe", "__empty__"],
      domain_unresolved: true,
      prospects_min: 1,
      prospects_max: 3,
    });
  });

  it("asks for what the agents said under their own names, and Recotap's apart", () => {
    expect(toQuery({ ...empty, fit: ["A"], agent_intent: ["high"], intent: ["hot"] }, false)).toEqual({ fit: ["A"], agent_intent: ["high"], intent: ["hot"] });
  });

  it("keeps a zero upper bound: accounts with no prospects yet", () => {
    expect(toQuery({ ...empty, pmax: "0" }, false)).toEqual({ prospects_max: 0 });
  });
});

describe("what a saved view keeps", () => {
  it("keeps the filters, Mine and the sort, not the search, view or page", () => {
    const filters = filtersOf({ ...blankListState(), q: "acme", view: "mine", page: 3, mine: true, sort: "late_desc", outreach: "late", open_deal: "true", status: ["cold"] });
    expect(filters).toMatchObject({ mine: true, sort: "late_desc", outreach: "late", open_deal: "true", status: ["cold"] });
    for (const dropped of ["q", "view", "page"]) expect(filters).not.toHaveProperty(dropped);
  });

  it("starts from every filter off", () => {
    expect(noFilters()).toMatchObject({ status: [], mine: false, outreach: "", open_deal: "" });
  });

  it("sends a list of names as an exact search unless the broad one is asked for", () => {
    expect(toQuery({ ...empty, q: "PROS, Acme" }, false)).toMatchObject({ q: "PROS, Acme", exact: true });
    expect(toQuery({ ...empty, q: "PROS, Acme", broad: true }, false)).not.toHaveProperty("exact");
    expect(toQuery({ ...empty, q: "PROS" }, false)).not.toHaveProperty("exact");
  });
});

describe("designation", () => {
  it("goes to the list as the picked titles and the words rule, and counts as one filter", () => {
    const query = toQuery({ ...empty, designation_contains: "vice president" });
    expect(query).toMatchObject({ designation_contains: "vice president" });
    expect(toQuery(empty)).not.toHaveProperty("designation_contains");
  });
});

describe("industry", () => {
  it("goes to the list as the picked industries and the words rule", () => {
    expect(toQuery({ ...empty, industry_contains: "bank" })).toMatchObject({ industry_contains: "bank" });
    expect(toQuery(empty)).not.toHaveProperty("industry_contains");
  });
});
