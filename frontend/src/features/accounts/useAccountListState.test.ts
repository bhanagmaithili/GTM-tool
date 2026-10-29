import { describe, expect, it } from "vitest";

import { DEFAULT_SORT, toQuery, type AccountListState } from "./useAccountListState";

const empty: AccountListState = {
  status: [],
  tier: [],
  ae: [],
  sdr: [],
  disposition: [],
  lane: [],
  event: [],
  intent: [],
  journey: [],
  hq: [],
  verdict: [],
  channel: [],
  q: "",
  mine: false,
  origin: "",
  enriched: "",
  touched: "",
  researched: "",
  unresolved: "",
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

  it("maps continent, verdict, research, domain and prospect-count filters to the API's names", () => {
    const state = { ...empty, hq: ["europe", "__empty__"], verdict: ["target"], researched: "false" as const, unresolved: "true" as const, pmin: "1", pmax: "3" };
    expect(toQuery(state, false)).toEqual({
      hq: ["europe", "__empty__"],
      verdict: ["target"],
      researched: false,
      domain_unresolved: true,
      prospects_min: 1,
      prospects_max: 3,
    });
  });

  it("keeps a zero upper bound: accounts with no prospects yet", () => {
    expect(toQuery({ ...empty, pmax: "0" }, false)).toEqual({ prospects_max: 0 });
  });
});
