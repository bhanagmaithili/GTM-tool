import { describe, expect, it } from "vitest";

import { compactMoney, delta } from "./delta";

describe("delta", () => {
  it("compares against the previous period", () => {
    expect(delta(42, 44)).toMatchObject({ kind: "down", pct: -5, good: false, text: "▼ 5%" });
    expect(delta(30, 12).text).toBe("▲ 150%");
    expect(delta(10, 10)).toMatchObject({ kind: "flat", text: "0%" });
  });

  it("shows small bases as a count, not a misleading percentage", () => {
    expect(delta(5, 3)).toMatchObject({ kind: "up", pct: null, good: true, text: "+2" });
    expect(delta(1, 2)).toMatchObject({ kind: "down", good: false, text: "−1" });
    expect(delta(2, 0)).toMatchObject({ kind: "up", text: "+2" });
    expect(delta(0, 0)).toMatchObject({ kind: "flat", text: "±0" });
  });

  it("keeps money as a percentage and reads new and missing comparisons", () => {
    expect(delta(90000, 0, { money: true })).toMatchObject({ kind: "new", text: "New", good: true });
    expect(delta(150, 100, { money: true }).text).toBe("▲ 50%");
    expect(delta(3, null)).toMatchObject({ kind: "none", text: "" });
  });

  it("flips good and bad when down is the good direction", () => {
    expect(delta(12, 20, { upIsGood: false })).toMatchObject({ kind: "down", good: true });
    expect(delta(3, 1, { upIsGood: false })).toMatchObject({ kind: "up", good: false });
  });
});

describe("compactMoney", () => {
  it("abbreviates", () => {
    expect(compactMoney(4_092_000)).toBe("$4.1M");
    expect(compactMoney(31_968.75)).toBe("$32K");
    expect(compactMoney(950)).toBe("$950");
  });
});
