import { describe, expect, it } from "vitest";

import { percentText, show, tone } from "./planFormat";

describe("plan formatting", () => {
  it("shows a measure in its own unit", () => {
    expect(show(400000, "usd")).toContain("400,000");
    expect(show(87.4, "percent")).toBe("87%");
    expect(show(2.46, "ratio")).toBe("2.5×");
    expect(show(1200, "count")).toBe("1,200");
  });

  it("is green at the line, amber most of the way there, red below", () => {
    expect(tone(100)).toBe("success");
    expect(tone(80, 80)).toBe("success");
    expect(tone(75)).toBe("warning");
    expect(tone(40)).toBe("danger");
    expect(tone(null)).toBe("muted");
    expect(percentText(undefined)).toBe("–");
  });
});
