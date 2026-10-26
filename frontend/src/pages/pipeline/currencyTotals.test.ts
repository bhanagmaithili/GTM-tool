import { describe, expect, it } from "vitest";

import { compactCurrencyAmount, formatCurrencyTotals, hasPositiveTotal, totalsByCurrency } from "./currencyTotals";

describe("totalsByCurrency", () => {
  it("never adds values across currencies", () => {
    const totals = totalsByCurrency([
      { value: 50_000, currency_code: "USD" },
      { value: 4_000_000, currency_code: "INR" },
      { value: 25_000, currency_code: "usd" },
    ]);
    expect(totals).toEqual([
      { code: "USD", total: 75_000, count: 2 },
      { code: "INR", total: 4_000_000, count: 1 },
    ]);
  });

  it("treats a missing currency as USD and skips deals with no value", () => {
    expect(totalsByCurrency([
      { value: 1_000, currency_code: null },
      { value: null, currency_code: "EUR" },
      { value: "2500", currency_code: undefined },
    ])).toEqual([{ code: "USD", total: 3_500, count: 2 }]);
  });

  it("applies a per-deal weight (stage probability)", () => {
    const deals = [
      { value: 100_000, currency_code: "USD", stage: "poc_agreed" },
      { value: 200_000, currency_code: "EUR", stage: "qualified_lead" },
    ];
    const probability: Record<string, number> = { poc_agreed: 0.5, qualified_lead: 0.2 };
    expect(totalsByCurrency(deals, (deal) => probability[deal.stage] ?? 0)).toEqual([
      { code: "EUR", total: 40_000, count: 1 },
      { code: "USD", total: 50_000, count: 1 },
    ]);
  });
});

describe("formatCurrencyTotals", () => {
  it("prints a single currency at full precision, as before", () => {
    expect(formatCurrencyTotals([{ code: "USD", total: 1_250_000, count: 3 }]).text).toBe("$1,250,000");
    expect(formatCurrencyTotals([]).text).toBe("$0");
  });

  it("lists mixed currencies side by side, compact, with a full tooltip", () => {
    const result = formatCurrencyTotals([
      { code: "USD", total: 1_250_000, count: 3 },
      { code: "INR", total: 40_000, count: 1 },
    ]);
    expect(result.text).toBe("$1.3M + ₹40k");
    expect(result.title).toBe("$1,250,000 (3 deals) + ₹40,000 (1 deal)");
  });

  it("caps the list and says how many currencies are hidden", () => {
    const result = formatCurrencyTotals([
      { code: "USD", total: 10, count: 3 },
      { code: "EUR", total: 20, count: 2 },
      { code: "GBP", total: 30, count: 1 },
    ], { compact: true });
    expect(result.text).toBe("$10 + €20 + 1 more");
  });

  it("keeps the existing compact style and spaces letter symbols", () => {
    expect(compactCurrencyAmount(410_000, "USD")).toBe("$410k");
    expect(compactCurrencyAmount(950, "CHF")).toBe("CHF 950");
    expect(compactCurrencyAmount(-2_000_000, "EUR")).toBe("-€2M");
  });

  it("knows when a total is worth showing", () => {
    expect(hasPositiveTotal([{ code: "USD", total: 0, count: 1 }])).toBe(false);
    expect(hasPositiveTotal([{ code: "USD", total: 0, count: 1 }, { code: "INR", total: 5, count: 1 }])).toBe(true);
  });
});
