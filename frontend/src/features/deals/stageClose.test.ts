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

  it("offers deal won on Signed in the partner pipeline, as on Closed won in Sales, only when its rules ask for a note", () => {
    const partner = { stage_rules: [{ value: "p_signed", label: "Signed", flags: { shows_close_date: true, needs_note: true } }] } as unknown as DealOptions;
    expect(stageAsks(partner, "p_signed")).toMatchObject({ needsNote: true, offersDealWon: true });
    expect(freshClose("p_signed", TODAY, stageAsks(partner, "p_signed")).reason).toBe("deal_won");
    expect(stageAsks(partner, "p_active").offersDealWon).toBe(false);
    expect(stageAsks(undefined, "p_signed").offersDealWon).toBe(false);
    const sales = { stage_rules: [{ value: "closed_won", label: "Closed won", flags: { needs_note: true } }] } as unknown as DealOptions;
    expect(stageAsks(sales, "closed_won").offersDealWon).toBe(true);
    expect(stageAsks(sales, "demo_done").offersDealWon).toBe(false);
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
    const draft = { ...freshClose("cold", TODAY), reason: "timing", detail: " Later ", doNotTarget: true, doNotTargetReason: " Asked ", revisit: "2027-01-01" };
    expect(closeFields(stageAsks(undefined, "cold"), draft)).toEqual({ reason: "timing", reasonDetail: "Later", stageNote: null, doNotTarget: true, doNotTargetReason: "Asked", revisitDate: null });
    expect(closeFields(stageAsks(undefined, "nurture"), draft)).toEqual({ reason: null, reasonDetail: null, stageNote: null, doNotTarget: false, doNotTargetReason: null, revisitDate: "2027-01-01" });
  });
});

describe("a stage that needs a note", () => {
  const rules = (value: string) => ({ stage_rules: [{ value, label: value, flags: { needs_note: true } }] }) as unknown as DealOptions;
  const cold = stageAsks(rules("cold"), "cold");
  const ready = { ...freshClose("cold", TODAY), note: "They went quiet after the pricing call.", reason: "timing", keepWatching: "yes" as const };

  it("asks for a reason even on a stage that wouldn't otherwise", () => {
    expect(stageAsks(rules("nurture"), "nurture")).toMatchObject({ needsNote: true, needsReason: true, asksReason: true, asksRevisit: true });
    expect(stageAsks(undefined, "nurture")).toMatchObject({ needsNote: false, asksReason: false });
  });

  it("starts a win on Deal won, and nothing else on anything", () => {
    expect(freshClose("closed_won", TODAY, stageAsks(rules("closed_won"), "closed_won")).reason).toBe("deal_won");
    expect(freshClose("closed_won", TODAY, stageAsks(undefined, "closed_won")).reason).toBe("");
    expect(freshClose("cold", TODAY, cold).reason).toBe("");
  });

  it("says what's missing", () => {
    expect(closeProblem(cold, ready, TODAY)).toBeNull();
    expect(closeProblem(cold, { ...ready, note: "Too short" }, TODAY)).toMatch(/at least 30/);
    expect(closeProblem(cold, { ...ready, note: `  ${"x".repeat(29)}  ` }, TODAY)).toMatch(/at least 30/);
    expect(closeProblem(cold, { ...ready, note: "" }, TODAY, true)).toBeNull();
    expect(closeProblem(cold, { ...ready, reason: "" }, TODAY)).toBe("Pick a reason");
    expect(closeProblem(cold, { ...ready, reason: "lost_to_competitor" }, TODAY)).toMatch(/competitor/);
    expect(closeProblem(cold, { ...ready, reason: "lost_to_competitor", competitor: "Kantata" }, TODAY)).toBeNull();
    expect(closeProblem(cold, { ...ready, keepWatching: "" }, TODAY)).toMatch(/keep watching/);
    expect(closeProblem(cold, { ...ready, keepWatching: "until" }, TODAY)).toMatch(/future/);
    expect(closeProblem(cold, { ...ready, keepWatching: "until", watchUntil: "2026-10-30" }, TODAY)).toMatch(/future/);
    expect(closeProblem(cold, { ...ready, keepWatching: "until", watchUntil: "2026-10-31" }, TODAY)).toBeNull();
  });

  it("doesn't ask whether to watch something marked do not target", () => {
    const marked = { ...ready, keepWatching: "" as const, doNotTarget: true, doNotTargetReason: "Asked us to stop" };
    expect(closeProblem(cold, marked, TODAY)).toBeNull();
    expect(closeFields(cold, marked).stageNote?.keep_watching).toBe("no");
  });

  it("sends the reason and the words on the note, not twice", () => {
    const fields = closeFields(cold, { ...ready, note: `  ${ready.note}  `, reason: "lost_to_competitor", competitor: " Kantata ", keepWatching: "until", watchUntil: "2027-01-01", reengage: " New VP " });
    expect(fields).toMatchObject({ reason: null, reasonDetail: null });
    expect(fields.stageNote).toEqual({ note: ready.note, reason_category: "lost_to_competitor", competitor: "Kantata", keep_watching: "until", watch_until: "2027-01-01", reengage_trigger: "New VP" });
    expect(closeFields(cold, { ...ready, competitor: "Stray", watchUntil: "2027-01-01" }).stageNote).toMatchObject({ competitor: null, watch_until: null, reengage_trigger: null });
  });
});
