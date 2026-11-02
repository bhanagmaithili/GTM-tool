import { describe, expect, it } from "vitest";

import { earlierVersions, latestDiff, researchDiff } from "./researchDiff";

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
    expect(researchDiff({ personas: ["VP"] }, { personas: ["VP", "CTO"] })).toEqual([{ key: "personas", before: "VP", after: "VP; CTO" }]);
    expect(researchDiff({ channel: "exa", usage: { exa_searches: 1 } }, { channel: "web", exa_fallback: true, usage: { exa_searches: 4 } })).toEqual([]);
  });

  it("compares with the round before, and has nothing to say on the first", () => {
    expect(latestDiff({ tier: "B" }, [])).toEqual([]);
    expect(latestDiff({ tier: "B" }, [{ research: { tier: "C" } }, { research: { tier: "A" } }])).toEqual([{ key: "tier", before: "A", after: "B" }]);
  });
});

describe("nested research", () => {
  it("names the one nested field that changed, and writes lists as text", () => {
    const before = { funding: { total_raised: "$100M", last_round: { type: "Series B", date: "2024" } }, sources: ["https://a.example"], revenue_metrics: [{ value: "$40M", source_name: "Growjo" }] };
    const after = { funding: { total_raised: "$100M", last_round: { type: "Series C", date: "2024" } }, sources: ["https://a.example", "https://b.example"], revenue_metrics: [{ value: "$40M", source_name: "Growjo" }] };
    expect(researchDiff(before, after)).toEqual([
      { key: "funding.last_round.type", before: "Series B", after: "Series C" },
      { key: "sources", before: "https://a.example", after: "https://a.example; https://b.example" },
    ]);
  });
});

describe("earlier versions", () => {
  it("says what each one changed, newest first, and has nothing for one version", () => {
    const history = [{ research: { tier: "C" }, round: 1 }, { research: { tier: "B" }, round: 2, at: "2026-10-30T10:00:00" }, { research: { tier: "A" }, round: 3 }];
    expect(earlierVersions(history)).toEqual([
      { round: 3, at: null, changes: [{ key: "tier", before: "B", after: "A" }] },
      { round: 2, at: "2026-10-30T10:00:00", changes: [{ key: "tier", before: "C", after: "B" }] },
    ]);
    expect(earlierVersions([{ research: { tier: "C" } }])).toEqual([]);
    expect(earlierVersions([])).toEqual([]);
  });
});
