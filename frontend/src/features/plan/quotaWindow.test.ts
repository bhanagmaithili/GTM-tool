import { describe, expect, it } from "vitest";

import { quotaWindow } from "./quotaWindow";

describe("quotaWindow", () => {
  it("runs the month from its first day to today, or to its last day once it is over", () => {
    expect(quotaWindow("month", "November 2026", "Q3 FY26", new Date(2026, 10, 21))).toBe("1 Nov – 21 Nov");
    expect(quotaWindow("month", "October 2026", "Q3 FY26", new Date(2026, 10, 21))).toBe("1 Oct – 31 Oct");
    expect(quotaWindow("quarter", "November 2026", "Q3 FY26", new Date(2026, 10, 21))).toBe("Q3 FY26, to date");
    expect(quotaWindow("month", "whenever", "Q3 FY26")).toBe("whenever");
  });
});
