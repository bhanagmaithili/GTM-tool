import { describe, expect, it } from "vitest";

import { bookedSub, NO_MEETINGS, periodSub } from "./OutreachMeetingsSheet";

describe("the meeting columns' sub-lines", () => {
  it("says x in period, y future, and the held, no-show and rescheduled split", () => {
    expect(bookedSub({ ...NO_MEETINGS, booked: 3, booked_in_period: 1, booked_future: 2 })).toBe("1 in period, 2 future");
    expect(periodSub({ ...NO_MEETINGS, in_period: 4, in_period_booked: 3, in_period_earlier: 1, held: 2, no_show: 1, rescheduled: 0 })).toBe("3 booked in period, 1 booked earlier · 2 held, 1 no-shows, 0 rescheduled");
    expect(bookedSub(NO_MEETINGS)).toBe("");
    expect(periodSub(NO_MEETINGS)).toBe("");
  });
});
