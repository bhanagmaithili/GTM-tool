import { describe, expect, it } from "vitest";

import { scopeRange } from "./useAnalyticsScope";

const scope = (windowDays: number, from = "", to = "") => ({ windowDays, from, to, reps: [], geo: [] });

describe("scopeRange", () => {
  it("gives the dates a period covers, so a month and a custom November can be told apart", () => {
    const today = new Date(2026, 10, 21);
    expect(scopeRange(scope(30), today)).toBe(scopeRange(scope(30, "2026-10-23", "2026-11-21"), today));
    expect(scopeRange(scope(7), today)).toContain("15");
    expect(scopeRange(scope(1), today)).toBe("");
    expect(scopeRange(scope(36500), today)).toBe("");
  });
});
