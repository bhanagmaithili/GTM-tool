import { describe, expect, it } from "vitest";

import { step, titleFor, windowFor } from "./range";

describe("calendar windows", () => {
  it("covers the whole month, leap days included", () => {
    expect(windowFor("month", "2026-12-10")).toEqual({ start: "2026-12-01", end: "2026-12-31" });
    expect(windowFor("month", "2028-02-15")).toEqual({ start: "2028-02-01", end: "2028-02-29" });
  });
  it("runs a week from Monday to Sunday, across a month end", () => {
    expect(windowFor("week", "2026-11-18")).toEqual({ start: "2026-11-16", end: "2026-11-22" });
    expect(windowFor("week", "2026-11-29")).toEqual({ start: "2026-11-23", end: "2026-11-29" });
    expect(windowFor("week", "2026-12-02")).toEqual({ start: "2026-11-30", end: "2026-12-06" });
  });
  it("steps by a month or a week and names the window", () => {
    expect(step("month", "2026-12-31", 1)).toBe("2027-01-01");
    expect(step("month", "2026-01-15", -1)).toBe("2025-12-01");
    expect(step("week", "2026-12-30", 1)).toBe("2027-01-06");
    expect(titleFor("month", "2026-12-10")).toBe("December 2026");
    expect(titleFor("week", "2026-11-18")).toBe("16 Nov – 22 Nov 2026");
  });
});
