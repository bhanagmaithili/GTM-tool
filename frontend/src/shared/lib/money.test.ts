import { describe, expect, it } from "vitest";

import { describeTotals, money, totalsByCurrency } from "./money";

const deal = (value: number | null, currency = "USD") => ({ value, currency });

describe("money", () => {
  it("keeps totals per currency, busiest currency first", () => {
    const totals = totalsByCurrency([deal(100), deal(null), deal(50, "INR"), deal(200), deal(10, "gbp")]);
    expect(totals).toEqual([
      { currency: "USD", total: 300, count: 2 },
      { currency: "GBP", total: 10, count: 1 },
      { currency: "INR", total: 50, count: 1 },
    ]);
  });

  it("weighs values, e.g. by stage probability", () => {
    expect(totalsByCurrency([deal(1000), deal(500)], (d) => (d.value === 1000 ? 0.2 : 0))[0].total).toBe(200);
  });

  it("lists at most two currencies and says how many more", () => {
    const { text, title } = describeTotals([
      { currency: "USD", total: 1_200_000, count: 3 },
      { currency: "INR", total: 40_000, count: 1 },
      { currency: "EUR", total: 5, count: 1 },
    ]);
    expect(text).toMatch(/\+ 1 more$/);
    expect(title).toContain("(3 deals)");
  });

  it("shows unknown currency codes as a prefix", () => {
    expect(money(1500, "XYZ1")).toContain("XYZ1");
    expect(money(null)).toBe("—");
  });
});
