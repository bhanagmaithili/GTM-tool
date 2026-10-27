import { describe, expect, it } from "vitest";

import { clamp, parseEmails } from "./emails";

describe("parseEmails", () => {
  it("accepts any separator, lower-cases, de-duplicates and sets apart what isn't an address", () => {
    expect(parseEmails("Ana@Beacon.li, bo@beacon.li;\nana@beacon.li  nope")).toEqual({ emails: ["ana@beacon.li", "bo@beacon.li"], invalid: ["nope"] });
    expect(parseEmails("")).toEqual({ emails: [], invalid: [] });
  });
});

describe("clamp", () => {
  it("keeps numbers in range and falls back on nonsense", () => {
    expect(clamp("200", 1, 168, 12)).toBe(168);
    expect(clamp("", 1, 168, 12)).toBe(1);
    expect(clamp("abc", 1, 168, 12)).toBe(12);
  });
});
