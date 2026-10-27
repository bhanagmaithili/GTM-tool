import { describe, expect, it } from "vitest";

import { dialNumber } from "./dialNumber";

describe("dialNumber", () => {
  it.each([
    ["+1 (248) 890-8149", "+12488908149"],
    ["m+1 248-890-8149", "+12488908149"],
    ["d 020 7946 0958", "02079460958"],
    ["  +91 98765 43210 ", "+919876543210"],
    ["", ""],
    [null, ""],
    ["call me", ""],
  ])("cleans %j to %j", (raw, clean) => {
    expect(dialNumber(raw)).toBe(clean);
  });
});
