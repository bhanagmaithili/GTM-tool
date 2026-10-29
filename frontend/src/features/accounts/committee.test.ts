import { describe, expect, it } from "vitest";

import { coverage, memberTouches, roleSearch } from "./committee";

const role = (persona: string, people = 0) => ({
  persona,
  label: persona,
  hint: null,
  people: Array.from({ length: people }, (_, index) => ({
    id: `${persona}-${index}`, name: "P", title: null, seniority: null, rep_touches: 0, responses: 0, last_touch_at: null, last_response_at: null, sequence_status: null,
  })),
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

  it("reads a person's touches on both sides, and nothing for someone untouched", () => {
    const now = new Date("2026-10-28T12:00:00Z");
    expect(memberTouches({ rep_touches: 3, responses: 1, last_touch_at: "2026-10-26T12:00:00Z" }, now)).toBe("3 from us · 1 from them · 2 days ago");
    expect(memberTouches({ rep_touches: 0, responses: 2, last_touch_at: "2026-10-27T12:00:00Z" }, now)).toMatch(/^0 from us · 2 from them/);
    expect(memberTouches({ rep_touches: 0, responses: 0, last_touch_at: null }, now)).toBeNull();
  });
});
