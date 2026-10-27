import { describe, expect, it } from "vitest";

import type { FollowUp, TaskItem } from "@/shared/api/generated/model";
import { mergeDay } from "./dayItems";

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
