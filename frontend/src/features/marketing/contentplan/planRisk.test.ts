import { describe, expect, it } from "vitest";

import type { SlotItem } from "./planApi";
import { daysUntil, missingNames, slotRisk } from "./planFilters";

const today = new Date(2026, 10, 26); // 26 Nov 2026
const slot = (more: Partial<SlotItem> = {}) => ({ run_id: "r1", slot_state: "to_plan", publish_on: "2026-12-03", missing: ["A topic", "A keyword set", "A reader", "An angle"], ...more }) as SlotItem;

describe("slot risk", () => {
  it("counts whole days by the dates' own digits", () => {
    expect(daysUntil("2026-11-26", today)).toBe(0);
    expect(daysUntil("2026-11-29", today)).toBe(3);
    expect(daysUntil("2026-11-24", today)).toBe(-2);
  });
  it("is At risk from 3 days before the publish date and Overdue after it", () => {
    expect(slotRisk(slot({ publish_on: "2026-12-03" }), today)).toBeNull(); // 7 days out
    expect(slotRisk(slot({ publish_on: "2026-11-30" }), today)).toBeNull(); // 4 days out
    expect(slotRisk(slot({ publish_on: "2026-11-29" }), today)).toMatchObject({ level: "risk", text: "Due in 3 days, still missing topic, keywords, reader, angle" });
    expect(slotRisk(slot({ publish_on: "2026-11-26" }), today)).toMatchObject({ level: "risk", text: expect.stringContaining("Due today") });
    expect(slotRisk(slot({ publish_on: "2026-11-24" }), today)).toMatchObject({ level: "overdue", text: "Overdue by 2 days, still missing topic, keywords, reader, angle" });
  });
  it("says what a slot that is not in To plan is waiting for, and ignores done slots and slots with no date", () => {
    expect(slotRisk(slot({ publish_on: "2026-11-24", slot_state: "in_queue", missing: [] }), today)?.text).toBe("Overdue by 2 days, not started yet");
    expect(slotRisk(slot({ publish_on: "2026-11-24", slot_state: "triggered", lane: "running", missing: [] }), today)?.text).toBe("Overdue by 2 days, not finished yet");
    expect(slotRisk(slot({ publish_on: "2026-11-24", slot_state: "triggered", lane: "needs_attention", missing: [] }), today)?.text).toBe("Overdue by 2 days, needs attention");
    expect(slotRisk(slot({ publish_on: "2026-11-24", slot_state: "triggered", lane: "done" }), today)).toBeNull();
    expect(slotRisk(slot({ publish_on: null }), today)).toBeNull();
  });
  it("names the missing brief fields once each, in plain words", () => {
    expect(missingNames(["A topic", "An approved keyword set from Research (or add keywords by hand)", "A reader", "An angle"])).toEqual(["topic", "keywords", "reader", "angle"]);
    expect(missingNames(["At least one keyword", "A keyword set"])).toEqual(["keywords"]);
  });
});
