import { describe, expect, it } from "vitest";

import { asSignal, moneyLine, ownershipLine, revenueLine, scoreColor, signalsOf, verdictTint, webUrl } from "./evidence";

describe("evidence helpers", () => {
  it("colours scores as the spec says", () => {
    expect([10, 8, 7, 6, 5, 0].map(scoreColor)).toEqual(["green", "green", "amber", "amber", "red", "red"]);
  });

  it("tints Target and Non-target rows only", () => {
    expect(verdictTint("Target")).toContain("green");
    expect(verdictTint("Non-target")).toContain("red");
    expect(verdictTint("Needs review")).toBeUndefined();
    expect(verdictTint(null)).toBeUndefined();
  });

  it("writes the row's revenue and ownership lines", () => {
    expect(revenueLine({ revenue_best_value: "$85M", revenue_best_source: "Company filing" })).toBe("$85M · Company filing");
    expect(revenueLine({ revenue_best_value: null, revenue_best_source: null })).toBeNull();
    expect(ownershipLine({ ownership: "PE-backed", owner_or_investors: "Vista", last_round_date: "2024-08-01" })).toBe("PE-backed · Vista 2024-08");
    expect(ownershipLine({ ownership: "public", owner_or_investors: null, last_round_date: null })).toBe("public");
    expect(ownershipLine({ ownership: null, owner_or_investors: null, last_round_date: null })).toBeNull();
  });

  it("reads signals of any shape, and only makes links of web addresses", () => {
    expect(asSignal({ detail: "6 roles", date: "2024-10", source_url: "https://a.example/jobs" })).toEqual({ detail: "6 roles", date: "2024-10", url: "https://a.example/jobs" });
    expect(asSignal({ snippet: "6 to 9 months", source_url: "javascript:alert(1)" })).toEqual({ detail: "6 to 9 months", date: null, url: null });
    expect(asSignal({ detail: "6 roles", source_url: "a.example/jobs" })).toEqual({ detail: "6 roles", date: null, url: "https://a.example/jobs" });
    expect(asSignal("Plain text")).toEqual({ detail: "Plain text", date: null, url: null });
    expect(asSignal({ date: "2024" })).toBeNull();
    expect(asSignal(null)).toBeNull();
    expect(webUrl("ftp://x")).toBeNull();
    expect(signalsOf({ positive_signals: { hiring: [{ detail: "Yes" }, {}] } }, "positive_signals", "hiring")).toHaveLength(1);
    expect(signalsOf({}, "negative_signals", "anything")).toEqual([]);
  });
});

describe("moneyLine", () => {
  it("shows the figure that put it in the band", () => {
    expect(moneyLine({ money_band: "Funding ≥ $50M", revenue_best_usd: 12_000_000, funding_total_usd: 95_000_000 })).toMatch(/^Funding ≥ \$50M · \$95/);
    expect(moneyLine({ money_band: "Revenue ≥ $50M", revenue_best_usd: 120_000_000, funding_total_usd: null })).toMatch(/^Revenue ≥ \$50M · \$120/);
    expect(moneyLine({ money_band: "Below M1 bar", revenue_best_usd: 46_600_000, funding_total_usd: null })).toMatch(/^Below M1 bar · Revenue \$46/);
  });

  it("says only the band when there are no numbers, and nothing without a band", () => {
    expect(moneyLine({ money_band: "Revenue ≥ $50M", revenue_best_usd: null, funding_total_usd: null })).toBe("Revenue ≥ $50M");
    expect(moneyLine({ money_band: null, revenue_best_usd: 1, funding_total_usd: null })).toBeNull();
  });
});
