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
  designation: [],
  designation_contains: "",
  industry: [],
  industry_contains: "",
  q: "",
  broad: false,
  mine: false,
  origin: "",
  touched: "",
  unresolved: "",
  open_deal: "", outreach: "", set_aside: "",
  view: "",
  pmin: "",
  pmax: "",
  batch: "",
  sort: DEFAULT_SORT,
  page: 0,
};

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
    const query = toQuery({ ...empty, designation: ["VP Sales"], designation_contains: "vice president" });
    expect(query).toMatchObject({ designation: ["VP Sales"], designation_contains: "vice president" });
    expect(toQuery(empty)).not.toHaveProperty("designation_contains");
  });
});

describe("industry", () => {
  it("goes to the list as the picked industries and the words rule", () => {
    expect(toQuery({ ...empty, industry: ["Software"], industry_contains: "bank" })).toMatchObject({ industry: ["Software"], industry_contains: "bank" });
    expect(toQuery(empty)).not.toHaveProperty("industry_contains");
  });
});

describe("the filters inside Prospects", () => {
  it("live under a prefix and leave the Prospects parameters alone", async () => {
    const { mergedInto, scopedTo } = await import("./useAccountListState");
    const url = new URLSearchParams("status=ready&a_status=active&a_ae=u1&page=2");
    expect(scopedTo(url, "a_").toString()).toBe("status=active&ae=u1");
    const next = mergedInto(url, new URLSearchParams("tier=a"), "a_");
    expect(next.getAll("status")).toEqual(["ready"]);
    expect(next.get("page")).toBe("2");
    expect(next.get("a_tier")).toBe("a");
    expect(next.has("a_status")).toBe(false);
  });
});
