import { describe, expect, it } from "vitest";

import { asDealTab, stepFrom } from "./dealTabs";

describe("asDealTab", () => {
  it("keeps a known tab and falls back to the overview", () => {
    expect(asDealTab("emails", false)).toBe("emails");
    expect(asDealTab("nope", true)).toBe("overview");
    expect(asDealTab(null, false)).toBe("overview");
  });

  it("only the side panel has a Details tab; the full page shows details beside the tabs", () => {
    expect(asDealTab("details", true)).toBe("details");
    expect(asDealTab("details", false)).toBe("overview");
  });
});

describe("stepFrom", () => {
  const ids = ["a", "b", "c"];

  it("moves to the next or previous deal in the order shown", () => {
    expect(stepFrom(ids, "b", 1)).toBe("c");
    expect(stepFrom(ids, "b", -1)).toBe("a");
  });

  it("stops at either end and when the open deal isn't in the list", () => {
    expect(stepFrom(ids, "c", 1)).toBeNull();
    expect(stepFrom(ids, "a", -1)).toBeNull();
    expect(stepFrom(ids, "z", 1)).toBeNull();
  });
});
