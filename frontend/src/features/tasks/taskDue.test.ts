import { describe, expect, it } from "vitest";

import { bucketOf, dueLabel, snoozeTo } from "./taskDue";

// Wednesday 28 October 2026, 2:00 PM local time.
const NOW = new Date(2026, 9, 28, 14, 0);
const at = (day: number, hour: number, month = 9) => new Date(2026, month, day, hour, 0).toISOString();

describe("task due dates", () => {
  it("puts each task in the bucket a rep plans by", () => {
    expect(bucketOf(null, NOW)).toBe("none");
    expect(bucketOf(at(28, 9), NOW)).toBe("overdue");
    expect(bucketOf(at(28, 17), NOW)).toBe("today");
    expect(bucketOf(at(29, 9), NOW)).toBe("tomorrow");
    expect(bucketOf(at(1, 9, 10), NOW)).toBe("week"); // Sunday 1 Nov
    expect(bucketOf(at(2, 9, 10), NOW)).toBe("later"); // next Monday
  });

  it("says how late or how soon in plain words", () => {
    expect(dueLabel(at(28, 9), NOW)).toBe("5h overdue");
    expect(dueLabel(at(27, 9), NOW)).toBe("Since yesterday");
    expect(dueLabel(at(25, 9), NOW)).toBe("3 days overdue");
    expect(dueLabel(at(29, 9), NOW)).toMatch(/^Tomorrow /);
    expect(dueLabel(null, NOW)).toBe("No date");
  });

  it("snoozes to sensible times", () => {
    expect(snoozeTo("hours", NOW)).toEqual(new Date(2026, 9, 28, 17, 0));
    expect(snoozeTo("tomorrow", NOW)).toEqual(new Date(2026, 9, 29, 9, 0));
    expect(snoozeTo("monday", NOW)).toEqual(new Date(2026, 10, 2, 9, 0));
    expect(snoozeTo("week", NOW, 10)).toEqual(new Date(2026, 10, 4, 10, 0));
    expect(snoozeTo("monday", new Date(2026, 10, 2, 8, 0))).toEqual(new Date(2026, 10, 9, 9, 0)); // on a Monday: the next one
  });
});
