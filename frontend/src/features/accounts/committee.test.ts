import { describe, expect, it } from "vitest";

import { coverage, roleSearch, touchSummary } from "./committee";

const role = (persona: string, people = 0) => ({
  persona,
  label: persona,
  hint: null,
  people: Array.from({ length: people }, (_, index) => ({ id: `${persona}-${index}`, name: "P", title: null, seniority: null, touches: 0, last_touch_at: null, sequence_status: null })),
});

describe("buying committee", () => {
  it("counts the named roles that have someone, leaving out the unknown bucket", () => {
    const committee = [role("economic_buyer", 1), role("champion"), role("technical_evaluator", 2), role("unknown", 5)];
    expect(coverage({ committee, missing_roles: ["champion"] })).toEqual({ covered: 2, total: 3 });
  });

  it("suggests a starting search per role, and falls back to the role's name", () => {
    expect(roleSearch({ persona: "economic_buyer", label: "Economic Buyer" }).seniorities).toContain("c_suite");
    expect(roleSearch({ persona: "procurement", label: "Procurement" })).toEqual({ keywords: "Procurement" });
  });

  it("reads touches by channel", () => {
    expect(touchSummary([{ channel: "call", count: 4 }, { channel: "email", count: 1 }, { channel: "linkedin", count: 2 }])).toBe("4 calls · 1 email · 2 LinkedIn touches");
  });
});
