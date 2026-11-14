import { describe, expect, it } from "vitest";

import { meetingOverdue } from "./dealSignals";

const NOW = new Date(2026, 10, 14, 10);

describe("a booked first meeting whose date has gone by", () => {
  it("is overdue in Sales and in the partner pipeline while the deal still says it is ahead", () => {
    for (const stage of ["demo_scheduled", "discovery_scheduled", "p_first_meeting_scheduled"]) expect(meetingOverdue(stage, "2026-11-12", NOW)).toBe(true);
  });

  it("is not overdue once the deal has moved on, the date is today or ahead, or there is no date", () => {
    expect(meetingOverdue("p_first_meeting_done", "2026-11-12", NOW)).toBe(false);
    expect(meetingOverdue("demo_done", "2026-11-12", NOW)).toBe(false);
    expect(meetingOverdue("p_first_meeting_scheduled", "2026-11-14", NOW)).toBe(false);
    expect(meetingOverdue("p_first_meeting_scheduled", "2026-11-20", NOW)).toBe(false);
    expect(meetingOverdue("p_first_meeting_scheduled", null, NOW)).toBe(false);
  });
});
