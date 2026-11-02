import { describe, expect, it } from "vitest";

import { accountsPersona, usesReviewerViews } from "./persona";

describe("accountsPersona", () => {
  it.each([
    ["sdr", "sdr"],
    ["agency", "sdr"],
    ["ae", "ae"],
    ["admin", "ops"],
    ["sales_head", "lead"],
    ["ceo", "lead"],
    ["superadmin", "lead"],
    ["marketing", "marketing"],
    ["marketing_head", "marketing"],
    ["something_new", "sdr"],
    [null, "sdr"],
  ])("%s opens as %s", (role, persona) => {
    expect(accountsPersona(role)).toBe(persona);
  });
});

describe("usesReviewerViews", () => {
  it("is for admins and anyone reviewing sourcing, but not leaders", () => {
    expect(usesReviewerViews("ops", false, false)).toBe(true);
    expect(usesReviewerViews("sdr", true, false)).toBe(true);
    expect(usesReviewerViews("ae", false, true)).toBe(true);
    expect(usesReviewerViews("lead", true, true)).toBe(false);
    expect(usesReviewerViews("ae", false, false)).toBe(false);
  });
});
