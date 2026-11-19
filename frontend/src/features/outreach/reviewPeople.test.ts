import { describe, expect, it } from "vitest";

import type { ReviewPage } from "@/shared/api/generated/model";
import { narrowToPeople, peopleOf, peopleShown } from "./reviewPeople";

const card = (id: string, person: string) => ({ id, contact: { id: person } });
const page = {
  paused: [{ contact_id: "p1" }, { contact_id: "p9" }],
  needs_you: [], replies: [], due_today: [card("d1", "p1"), card("d2", "p2")], overdue: [card("d3", "p9")], approved: [], upcoming: [], sent_today: [], waiting_for_watchtower: undefined,
} as unknown as ReviewPage;

describe("review people link", () => {
  it("reads ?people", () => {
    expect(peopleOf("a, b,")).toEqual(new Set(["a", "b"]));
    expect(peopleOf(null)).toBeNull();
    expect(peopleOf("")).toBeNull();
  });
  it("keeps only the named people, everywhere", () => {
    const narrowed = narrowToPeople(page, new Set(["p1"]))!;
    expect(narrowed.due_today.map((c) => c.id)).toEqual(["d1"]);
    expect(narrowed.overdue).toEqual([]);
    expect(narrowed.paused).toHaveLength(1);
    expect(peopleShown(narrowed, new Set(["p1"]))).toBe(1);
  });
  it("leaves the page alone with no people", () => {
    expect(narrowToPeople(page, null)).toBe(page);
  });
});
