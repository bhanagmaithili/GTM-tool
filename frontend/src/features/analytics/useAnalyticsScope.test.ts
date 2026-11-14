import { describe, expect, it } from "vitest";

import { DEFAULT_WINDOW, parseScope, scopeLabel, scopeSearch, searchAfter } from "./useAnalyticsScope";

const parse = (search: string) => parseScope(new URLSearchParams(search));

describe("analytics scope in the URL", () => {
  it("defaults to the last week and leaves defaults out of links", () => {
    expect(parse("")).toEqual({ windowDays: DEFAULT_WINDOW, from: "", to: "", reps: [], geo: [] });
    expect(scopeSearch(parse(""))).toBe("");
  });

  it("reads classic links: window, reps and geography lists", () => {
    const scope = parse("window=30&reps=a,b&geo=America,unassigned");
    expect(scope).toMatchObject({ windowDays: 30, reps: ["a", "b"], geo: ["America", "unassigned"] });
    expect(scopeSearch(scope)).toBe("window=30&reps=a%2Cb&geo=America%2Cunassigned");
    expect(scopeLabel(parse("window=14"))).toBe("Last 14 days");
  });

  it("uses a custom range only when both ends are real dates in order", () => {
    expect(parse("from=2026-10-01&to=2026-10-15")).toMatchObject({ from: "2026-10-01", to: "2026-10-15" });
    expect(parse("from=2026-10-15&to=2026-10-01")).toMatchObject({ from: "", to: "" });
    expect(scopeSearch(parse("window=30&from=2026-10-01&to=2026-10-15"))).toBe("from=2026-10-01&to=2026-10-15");
  });

  it("keeps the picked campaign and its open rows through a scope change, and drops the rest", () => {
    const current = new URLSearchParams("window=30&campaign=c1&open=c1~all,c1~all%7Cch%3Aemail&drill=x");
    const next = searchAfter(current, { ...parseScope(current), windowDays: 90 });
    expect(next.get("window")).toBe("90");
    expect(next.get("campaign")).toBe("c1");
    expect(next.get("open")).toBe("c1~all,c1~all|ch:email");
    expect(next.has("drill")).toBe(false);
  });
});
