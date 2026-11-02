import { describe, expect, it } from "vitest";
import { weekOf } from "./dayItems";

describe("weekOf", () => {
  it("is the Monday of the week, Sunday included", () => {
    expect(weekOf(new Date(2026, 9, 28))).toBe("2026-10-26");
    expect(weekOf(new Date(2026, 9, 26))).toBe("2026-10-26");
    expect(weekOf(new Date(2026, 10, 1))).toBe("2026-10-26");
    expect(weekOf(new Date(2026, 10, 2))).toBe("2026-11-02");
  });
});
