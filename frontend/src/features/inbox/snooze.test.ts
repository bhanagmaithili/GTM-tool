import { describe, expect, it } from "vitest";

import { snoozeOptions } from "./snooze";

describe("snoozeOptions", () => {
  it("offers an hour from now, tomorrow at 9 and next Monday at 9", () => {
    const wednesday = new Date(2026, 9, 28, 15, 30); // Wed 28 Oct 2026, 15:30
    const [hour, tomorrow, monday] = snoozeOptions(wednesday);
    expect(hour.until.getTime() - wednesday.getTime()).toBe(60 * 60_000);
    expect([tomorrow.until.getDate(), tomorrow.until.getHours()]).toEqual([29, 9]);
    expect([monday.until.getDay(), monday.until.getDate(), monday.until.getHours()]).toEqual([1, 2, 9]);
  });

  it("on a Monday, next Monday is a week away, not today", () => {
    const monday = new Date(2026, 10, 2, 10, 0);
    expect(snoozeOptions(monday)[2].until.getDate()).toBe(9);
  });
});
