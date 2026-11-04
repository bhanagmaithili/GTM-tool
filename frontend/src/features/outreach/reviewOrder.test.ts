import { describe, expect, it } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { nextAfter, workOrder } from "./reviewOrder";

const card = (id: string, fields: Partial<DraftCard> = {}) => ({ id, status: "draft", channel: "email", ...fields }) as DraftCard;

describe("the order a rep works through Review & send", () => {
  it("follows the page: Needs you, Replies, Due today, Overdue, each card once", () => {
    const order = workOrder({ needs_you: [card("n")], replies: [card("r")], due_today: [card("d"), card("n")], overdue: [card("o")] });
    expect(order.map((each) => each.id)).toEqual(["n", "r", "d", "o"]);
  });

  it("goes to the next card of any type, a call included", () => {
    const order = workOrder({ replies: [], due_today: [card("e1"), card("c", { channel: "call_task" }), card("li", { channel: "linkedin_message" })], overdue: [] });
    expect(nextAfter(order, "e1", new Set())?.id).toBe("c");
    expect(nextAfter(order, "c", new Set())?.id).toBe("li");
  });

  it("skips what's handled, by the rep here or by anyone since the page loaded", () => {
    const order = workOrder({ replies: [], due_today: [card("a"), card("b"), card("c", { status: "approved" }), card("d", { status: "checking" }), card("e")], overdue: [] });
    expect(nextAfter(order, "a", new Set(["a", "b"]))?.id).toBe("e");
  });

  it("has nothing after the last card", () => {
    const order = workOrder({ replies: [], due_today: [card("a")], overdue: [] });
    expect(nextAfter(order, "a", new Set(["a"]))).toBeNull();
  });
});
