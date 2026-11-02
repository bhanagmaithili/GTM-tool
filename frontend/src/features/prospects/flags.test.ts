import { describe, expect, it } from "vitest";

import { flagInfo, flagsOf, type FlagFields } from "./flags";

const now = new Date("2026-11-01T12:00:00Z");
const base: FlagFields = { do_not_contact: false, prospect_status: null, email_status: "unknown", cooldown_until: null, domain_mismatch: false, buying_role: null };

describe("flags", () => {
  it("has nothing to say about someone with nothing to flag", () => {
    expect(flagsOf(base, now, { reviewer: false })).toEqual([]);
  });

  it("puts do not contact first, then the rest in order", () => {
    const all = { ...base, do_not_contact: true, email_status: "elsewhere", prospect_status: "pending_review", cooldown_until: "2026-12-01", domain_mismatch: true };
    expect(flagsOf(all, now, { reviewer: true })).toEqual(["dnc", "may_have_left", "waiting_review", "cooldown", "check_mapping"]);
  });

  it("only says may have left when prospecting said so, not for a domain that doesn't match", () => {
    expect(flagsOf({ ...base, domain_mismatch: true }, now, { reviewer: false })).toEqual([]);
    expect(flagsOf({ ...base, left_company_suspected: true }, now, { reviewer: false })).toEqual(["may_have_left"]);
  });

  it("shows a domain that doesn't match to reviewers only", () => {
    expect(flagsOf({ ...base, domain_mismatch: true }, now, { reviewer: true })).toEqual(["check_mapping"]);
  });

  it("drops a cool-down that's over", () => {
    expect(flagsOf({ ...base, cooldown_until: "2026-10-01" }, now, { reviewer: false })).toEqual([]);
  });

  it("says why someone waits, in the words for their case", () => {
    expect(flagInfo("waiting_review", { ...base, buying_role: "adjacent" }).hint).toMatch(/Adjacent role/);
    expect(flagInfo("waiting_review", base).hint).toMatch(/until someone approves/);
    expect(flagInfo("dnc", { ...base, do_not_contact_reason: "Asked us not to" }).hint).toBe("Asked us not to");
  });
});
