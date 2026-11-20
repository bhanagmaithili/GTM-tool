import { describe, expect, it } from "vitest";

import { DEFAULT_WINDOW, parseScope, scopeLabel, scopeRange, scopeSearch, searchAfter } from "./useAnalyticsScope";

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

  it("says the dates a period covers, so a month and a custom November can be told apart", () => {
    const scope = (windowDays: number, from = "", to = "") => ({ windowDays, from, to, reps: [], geo: [] });
    const today = new Date(2026, 10, 21);
    expect(scopeRange(scope(30), today)).toBe(scopeRange(scope(30, "2026-10-23", "2026-11-21"), today));
    expect(scopeRange(scope(7), today)).toContain("15");
    expect(scopeRange(scope(1), today)).toBe("");
    expect(scopeRange(scope(36500), today)).toBe("");
  });
});
