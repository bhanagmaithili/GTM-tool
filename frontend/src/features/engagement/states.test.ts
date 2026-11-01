import { describe, expect, it } from "vitest";

import { ENGAGEMENT_STATES } from "./states";

describe("the tag's action", () => {
  it("gives each tag one thing to do", () => {
    expect(Object.fromEntries(ENGAGEMENT_STATES.map((state) => [state.label, state.action]))).toEqual({
      "Waiting on us": "Answer them",
      Engaged: "Keep going",
      Cooling: "Give them a reason to re-engage",
      Chasing: "Change the approach or the person",
      "Gone quiet": "Revive it or close it",
      "Not started": "Start",
    });
  });
});
