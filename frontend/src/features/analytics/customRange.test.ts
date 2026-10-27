import { describe, expect, it } from "vitest";
import { resolveCustomRange } from "./customRange";

describe("resolveCustomRange", () => {
  it("applies a complete, ordered range", () => {
    expect(resolveCustomRange("2026-10-01", "2026-10-15")).toEqual({ range: { from: "2026-10-01", to: "2026-10-15" }, error: "" });
    expect(resolveCustomRange("2026-10-01", "2026-10-01").range).not.toBeNull();
  });

  it("waits for the second date instead of applying half a range", () => {
    expect(resolveCustomRange("2026-10-01", "")).toEqual({ range: null, error: "" });
    expect(resolveCustomRange("", "2026-10-15")).toEqual({ range: null, error: "" });
  });

  it("rejects inverted or impossible dates", () => {
    expect(resolveCustomRange("2026-10-15", "2026-10-01")).toEqual({ range: null, error: "The start date is after the end date." });
    expect(resolveCustomRange("2026-02-30", "2026-03-01").range).toBeNull();
    expect(resolveCustomRange("10/01/2026", "2026-10-15").range).toBeNull();
  });
});
