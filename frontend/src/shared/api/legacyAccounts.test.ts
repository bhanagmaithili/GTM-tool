import { describe, expect, it } from "vitest";

import { utc } from "./legacyAccounts";

describe("classic timestamps", () => {
  it("marks zoneless times as UTC and leaves the rest alone", () => {
    expect(utc("2026-10-27T02:57:16.558049")).toBe("2026-10-27T02:57:16.558049Z");
    expect(utc("2026-10-27T02:57:16Z")).toBe("2026-10-27T02:57:16Z");
    expect(utc("2026-10-27T02:57:16+05:30")).toBe("2026-10-27T02:57:16+05:30");
    expect(utc("2026-10-27")).toBe("2026-10-27");
    expect(utc(null)).toBeNull();
  });
});
