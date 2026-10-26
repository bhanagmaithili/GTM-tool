import { describe, expect, it } from "vitest";
import { delayAmount, delayMinutes, unitAndAmountFromMinutes } from "./sequenceDelay";

describe("sequence step delay", () => {
  it("shows the amount in the unit the picker shows", () => {
    // Typing 6, 60, 600 with "Min" selected: every keystroke must round-trip.
    let minutes = 0;
    for (const typed of [6, 60, 600]) {
      minutes = delayMinutes(typed, "minutes");
      expect(delayAmount(minutes, "minutes")).toBe(typed);
    }
    expect(minutes).toBe(600);
  });

  it("converts between units", () => {
    expect(delayMinutes(3, "days")).toBe(4320);
    expect(delayMinutes(1.5, "hours")).toBe(90);
    expect(delayAmount(4320, "days")).toBe(3);
    expect(delayAmount(90, "hours")).toBe(1.5);
  });

  it("never stores negative or fractional minutes", () => {
    expect(delayMinutes(-2, "hours")).toBe(0);
    expect(delayMinutes(Number.NaN, "days")).toBe(0);
    expect(delayMinutes(0.0004, "days")).toBe(1);
  });

  it("picks the largest whole unit for a loaded step", () => {
    expect(unitAndAmountFromMinutes(4320)).toEqual({ unit: "days", amount: 3 });
    expect(unitAndAmountFromMinutes(120)).toEqual({ unit: "hours", amount: 2 });
    expect(unitAndAmountFromMinutes(90)).toEqual({ unit: "minutes", amount: 90 });
  });
});
