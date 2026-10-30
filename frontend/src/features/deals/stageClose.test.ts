import { describe, expect, it } from "vitest";

import type { DealOptions } from "@/shared/api/generated/model";
import { closeFields, closeProblem, freshClose, monthsFromNow, stageAsks } from "./stageClose";

const TODAY = new Date(2026, 9, 30);

describe("leaving the pipeline", () => {
  it("asks each stage what it needs, whatever a workspace's rules say", () => {
    expect(stageAsks(undefined, "closed_lost")).toMatchObject({ needsReason: true, asksDoNotTarget: true, asksRevisit: false });
    expect(stageAsks(undefined, "not_a_fit")).toMatchObject({ needsReason: true, asksDoNotTarget: true });
    expect(stageAsks(undefined, "cold")).toMatchObject({ needsReason: true, asksDoNotTarget: true });
    expect(stageAsks(undefined, "on_hold")).toMatchObject({ needsReason: false, asksReason: true, asksDoNotTarget: true, needsRevisit: true });
    expect(stageAsks(undefined, "nurture")).toMatchObject({ asksReason: false, asksDoNotTarget: false, asksRevisit: true, needsRevisit: false });
    expect(stageAsks(undefined, "demo_done")).toMatchObject({ asksReason: false, asksDoNotTarget: false, asksRevisit: false });
  });

  it("still follows the workspace's rules for other stages", () => {
    const options = { stage_rules: [{ value: "closed_won", label: "Won", flags: { asks_close_reason: true } }] } as unknown as DealOptions;
    expect(stageAsks(options, "closed_won")).toMatchObject({ needsReason: false, asksReason: true });
  });

  it("starts on hold three months out, landing on a real day", () => {
    expect(freshClose("on_hold", TODAY).revisit).toBe("2027-01-30");
    expect(freshClose("nurture", TODAY).revisit).toBe("");
    expect(monthsFromNow(3, new Date(2026, 10, 30))).toBe("2027-02-28");
  });

  it("says what's missing before the move can go", () => {
    const cold = stageAsks(undefined, "cold");
    expect(closeProblem(cold, freshClose("cold", TODAY), TODAY)).toBe("Pick a reason");
    expect(closeProblem(cold, { ...freshClose("cold", TODAY), reason: "timing" }, TODAY)).toBeNull();
    expect(closeProblem(cold, { ...freshClose("cold", TODAY), reason: "timing", doNotTarget: true, doNotTargetReason: "  " }, TODAY)).toMatch(/shouldn't be targeted/);

    const hold = stageAsks(undefined, "on_hold");
    expect(closeProblem(hold, { ...freshClose("on_hold", TODAY), revisit: "" }, TODAY)).toBe("Pick a revisit date");
    expect(closeProblem(hold, { ...freshClose("on_hold", TODAY), revisit: "2026-10-30" }, TODAY)).toMatch(/future/);
    expect(closeProblem(hold, freshClose("on_hold", TODAY), TODAY)).toBeNull();
  });

  it("sends only what applies to the stage", () => {
    const draft = { reason: "timing", detail: " Later ", doNotTarget: true, doNotTargetReason: " Asked ", revisit: "2027-01-01" };
    expect(closeFields(stageAsks(undefined, "cold"), draft)).toEqual({ reason: "timing", reasonDetail: "Later", doNotTarget: true, doNotTargetReason: "Asked", revisitDate: null });
    expect(closeFields(stageAsks(undefined, "nurture"), draft)).toEqual({ reason: null, reasonDetail: null, doNotTarget: false, doNotTargetReason: null, revisitDate: "2027-01-01" });
  });
});
