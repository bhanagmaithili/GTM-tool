import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import {
  dueLocalDay,
  localDateTimeToIso,
  localDateToEndOfDayIso,
  rescheduleToLocalDate,
  toLocalDateInput,
} from "./taskDue";

// Run in a US time zone, where UTC-midnight bugs show up as "a day early".
// Node re-reads TZ when it changes, so this works whatever the machine's zone.
beforeAll(() => {
  vi.stubEnv("TZ", "America/Los_Angeles");
});
afterAll(() => {
  vi.unstubAllEnvs();
});

describe("task due dates", () => {
  it("sends a datetime-local value as the real instant", () => {
    // 2 PM in Los Angeles (PDT, UTC-7) is 21:00 UTC — not 14:00 UTC.
    expect(localDateTimeToIso("2026-10-20T14:00")).toBe("2026-10-20T21:00:00.000Z");
    expect(localDateTimeToIso("")).toBeUndefined();
  });

  it("makes a date-only value due at the end of that local day", () => {
    const iso = localDateToEndOfDayIso("2026-10-20")!;
    expect(iso).toBe("2026-10-21T06:59:00.000Z");
    expect(toLocalDateInput(iso)).toBe("2026-10-20");
  });

  it("keeps a timed task's local time when rescheduling", () => {
    const twoPm = localDateTimeToIso("2026-10-20T14:00")!;
    const moved = rescheduleToLocalDate("2026-10-23", twoPm)!;
    expect(new Date(moved).getHours()).toBe(14);
    expect(toLocalDateInput(moved)).toBe("2026-10-23");
  });

  it("defaults the reschedule picker to the local date, not the UTC one", () => {
    // 9 PM PDT on the 20th is already the 21st in UTC.
    expect(toLocalDateInput("2026-10-21T04:00:00.000Z")).toBe("2026-10-20");
  });

  it("reads legacy UTC-midnight date-only values as that calendar date", () => {
    const day = dueLocalDay("2026-10-20T00:00:00Z")!;
    expect([day.getFullYear(), day.getMonth(), day.getDate()]).toEqual([2026, 9, 20]);
    expect(rescheduleToLocalDate("2026-10-22", "2026-10-20T00:00:00Z")).toBe(localDateToEndOfDayIso("2026-10-22"));
  });
});
