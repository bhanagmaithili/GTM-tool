import { describe, expect, it } from "vitest";

import { countdown, dayLabel, groupByDay, phaseOf } from "./meetingTime";

const now = new Date(2026, 9, 27, 10, 0); // Tue 27 Oct 2026, 10:00 local
const at = (hours: number) => new Date(now.getTime() + hours * 3_600_000).toISOString();

describe("meeting time", () => {
  it("opens join ten minutes early and keeps a meeting live for an hour", () => {
    expect(phaseOf(at(2), now)).toBe("later");
    expect(phaseOf(at(0.1), now)).toBe("soon");
    expect(phaseOf(at(-0.5), now)).toBe("live");
    expect(phaseOf(at(-2), now)).toBe("ended");
    expect(phaseOf(null, now)).toBe("undated");
  });

  it("says when in plain words", () => {
    expect(countdown(at(0.2), now)).toBe("in 12 min");
    expect(countdown(at(3), now)).toBe("in 3h");
    expect(countdown(at(-0.25), now)).toBe("started 15 min ago");
    expect(countdown(at(-50), now)).toBe("2 days ago");
  });

  it("groups by the rep's own day", () => {
    expect(dayLabel(at(0), now)).toBe("Today");
    expect(dayLabel(at(24), now)).toBe("Tomorrow");
    const groups = groupByDay([{ scheduled_at: at(1) }, { scheduled_at: at(3) }, { scheduled_at: at(25) }, { scheduled_at: null }], now);
    expect(groups.map((g) => [g.label, g.items.length])).toEqual([
      ["Today", 2],
      ["Tomorrow", 1],
      ["No date set", 1],
    ]);
  });
});
