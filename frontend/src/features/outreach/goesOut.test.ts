import { describe, expect, it } from "vitest";

import { goesOut } from "./goesOut";

describe("when an approved email goes", () => {
  const now = new Date(2026, 10, 3, 7, 0);

  it("says just the time when it's today, on the rep's clock", () => {
    expect(goesOut(new Date(2026, 10, 3, 9, 5).toISOString(), now)).toMatch(/^Goes out at 9:05 am \(your time\)$/);
    expect(goesOut(new Date(2026, 10, 3, 15, 30).toISOString(), now)).toMatch(/^Goes out at 3:30 pm \(your time\)$/);
  });

  it("adds the day once it isn't today", () => {
    expect(goesOut(new Date(2026, 10, 4, 9, 5).toISOString(), now)).toMatch(/^Goes out at 9:05 am Wed.* \(your time\)$/);
  });
});
