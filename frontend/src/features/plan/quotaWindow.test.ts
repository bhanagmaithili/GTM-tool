import { describe, expect, it } from "vitest";

import { quotaWindow } from "./quotaWindow";

describe("quotaWindow", () => {
  const today = new Date(2026, 10, 21);
  it("runs a running month or quarter from its first day to today", () => {
    expect(quotaWindow("2026-11-01", "2026-11-30", today)).toBe("1 Nov – 21 Nov");
    expect(quotaWindow("2026-10-01", "2026-12-31", today)).toBe("1 Oct – 21 Nov");
  });
  it("gives a past month or quarter its own whole range, never 'to date'", () => {
    expect(quotaWindow("2026-10-01", "2026-10-31", today)).toBe("1 Oct – 31 Oct");
    expect(quotaWindow("2026-07-01", "2026-09-30", today)).toBe("1 Jul – 30 Sep");
  });
  it("says nothing it cannot back", () => {
    expect(quotaWindow("", "", today)).toBe("");
  });
});
