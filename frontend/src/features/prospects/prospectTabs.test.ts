import { describe, expect, it } from "vitest";

import { tabOf } from "./prospectTabs";

describe("the prospect page's tabs", () => {
  it("keeps the four it has", () => {
    for (const tab of ["overview", "activity", "outreach", "tasks"]) expect(tabOf(tab)).toBe(tab);
  });

  it("lands old links where the content went", () => {
    expect(tabOf("meetings")).toBe("activity");
    expect(tabOf("calls")).toBe("outreach");
    expect(tabOf("history")).toBe("overview");
  });

  it("opens on the overview otherwise", () => {
    expect(tabOf(null)).toBe("overview");
    expect(tabOf("nonsense")).toBe("overview");
  });
});
