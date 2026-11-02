import { describe, expect, it } from "vitest";

import { tabOf } from "./accountTabs";

describe("tabOf", () => {
  it.each([
    ["prospects", "prospects"],
    ["activity", "activity"],
    ["deals", "deals"],
    ["tasks", "tasks"],
    ["meetings", "activity"],
    ["history", "overview"],
    ["nonsense", "overview"],
    [null, "overview"],
  ])("?tab=%s opens %s", (param, tab) => {
    expect(tabOf(param)).toBe(tab);
  });
});
