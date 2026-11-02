import { describe, expect, it } from "vitest";

import { DEFAULT_SORT, toQuery, type AccountListState } from "./useAccountListState";

const empty: AccountListState = {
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
  q: "",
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
