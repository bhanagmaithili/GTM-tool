import { describe, expect, it } from "vitest";

import { latestDiff, researchDiff } from "./researchDiff";

describe("research diff", () => {
  it("lists what changed, including what appeared and disappeared", () => {
    expect(researchDiff({ tier: "A", icp_fit: 8, money: "$10M" }, { tier: "B", icp_fit: 8, employees: "900" })).toEqual([
      { key: "employees", before: "", after: "900" },
      { key: "money", before: "$10M", after: "" },
      { key: "tier", before: "A", after: "B" },
    ]);
  });

  it("compares lists by content and leaves out bookkeeping", () => {
    expect(researchDiff({ personas: ["VP"], round: 1, changes: [] }, { personas: ["VP"], round: 2, changes: ["x"], what_changed: "y" })).toEqual([]);
    expect(researchDiff({ personas: ["VP"] }, { personas: ["VP", "CTO"] })).toEqual([{ key: "personas", before: '["VP"]', after: '["VP","CTO"]' }]);
  });

  it("compares with the round before, and has nothing to say on the first", () => {
    expect(latestDiff({ tier: "B" }, [])).toEqual([]);
    expect(latestDiff({ tier: "B" }, [{ research: { tier: "C" } }, { research: { tier: "A" } }])).toEqual([{ key: "tier", before: "A", after: "B" }]);
  });
});
