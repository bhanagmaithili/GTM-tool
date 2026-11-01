import { describe, expect, it } from "vitest";

import type { FollowUp, TaskItem } from "@/shared/api/generated/model";
import { mergeDay, weekOf } from "./dayItems";

const followUp = (name: string, due_at: string) => ({ prospect: { id: name, name }, due_at, note: null }) as unknown as FollowUp;
const task = (title: string, due_at: string) => ({ id: title, title, due_at }) as unknown as TaskItem;

describe("mergeDay", () => {
  it("puts callbacks and tasks in one list, the most overdue first", () => {
    const items = mergeDay(
      [followUp("Ana", "2026-10-27T09:30:00Z"), followUp("Bo", "2026-10-26T16:00:00Z")],
      [task("Send the deck", "2026-10-27T09:00:00.500000Z"), task("Call step", "2026-10-27T15:00:00Z")],
    );
    expect(items.map((item) => (item.kind === "followup" ? item.followup.prospect.name : item.task.title))).toEqual(["Bo", "Send the deck", "Ana", "Call step"]);
  });
});

describe("mergeDay, with the migration's follow-ups", () => {
  it("keeps them after what's really due, however old their date", () => {
    const backlog = { ...task("Follow up personally: Ana", "2026-11-01T10:00:00Z"), recommended_action: "follow_up_personally" } as TaskItem;
    const promised = { ...task("Send the ROI", "2026-11-02T10:00:00Z"), recommended_action: "deal_commitment" } as TaskItem;
    const items = mergeDay([followUp("Bo", "2026-11-02T16:00:00Z")], [backlog, task("Call step", "2026-11-02T15:00:00Z"), promised]);
    expect(items.map((item) => (item.kind === "followup" ? item.followup.prospect.name : item.task.title))).toEqual(["Send the ROI", "Call step", "Bo", "Follow up personally: Ana"]);
  });
});

describe("weekOf", () => {
  it("is the Monday of the week, Sunday included", () => {
    expect(weekOf(new Date(2026, 9, 28))).toBe("2026-10-26");
    expect(weekOf(new Date(2026, 9, 26))).toBe("2026-10-26");
    expect(weekOf(new Date(2026, 10, 1))).toBe("2026-10-26");
    expect(weekOf(new Date(2026, 10, 2))).toBe("2026-11-02");
  });
});
