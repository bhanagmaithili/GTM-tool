import { describe, expect, it } from "vitest";

import { duration, percent } from "./format";

describe("duration", () => {
  it("reads minutes, hours, then days", () => {
    expect(duration(0.25)).toBe("15 min");
    expect(duration(0.001)).toBe("1 min");
    expect(duration(6.4)).toBe("6 h");
    expect(duration(60)).toBe("2.5 days");
    expect(duration(72)).toBe("3 days");
    expect(duration(480)).toBe("20 days");
    expect(duration(null)).toBe("—");
  });
});

describe("percent", () => {
  it("keeps one decimal only when there is one", () => {
    expect(percent(66.7)).toBe("66.7%");
    expect(percent(50)).toBe("50%");
    expect(percent(null)).toBe("—");
  });
});
