import { describe, expect, it } from "vitest";

import type { ReviewPage } from "@/shared/api/generated/model";
import { reviewSections } from "./reviewSections";

const card = (id: string) => ({ id }) as never;
const page = (over: Partial<ReviewPage>): ReviewPage => ({ approved: [], can_choose_rep: false, due_today: [], finished: [], overdue: [], paused: [], rep: { id: "r", name: "Rep" }, replies: [], reply_decisions: [], sent_today: [], starts: [], upcoming: [], waiting_for_room: 0, ...over }) as ReviewPage;

describe("the sections of Review & send", () => {
  it("lists what has something in it, with how many cards, in the page's order", () => {
    const sections = reviewSections(page({ needs_you: [card("1"), card("2")], replies: [card("3")], due_today: Array.from({ length: 18 }, (_, at) => card(`d${at}`)), overdue: [card("o")], upcoming: Array.from({ length: 40 }, (_, at) => card(`u${at}`)) }));
    expect(sections.filter((section) => section.count).map((section) => [section.label, section.count])).toEqual([["Needs you", 2], ["Replies", 1], ["Due today", 18], ["Overdue", 1], ["Upcoming", 40]]);
  });

  it("has a chip for the Not a fit accounts still in a campaign, and a Paused chip only for one-campaign pauses, never for an account's pause or a hold", () => {
    const sections = reviewSections(page({ paused: [{ scope: "person" } as never, { scope: "account" } as never], fit_accounts: [{} as never, {} as never, {} as never], holds: [{} as never] }));
    expect(sections.filter((section) => section.count).map((section) => [section.label, section.count])).toEqual([["Paused", 1], ["Fit accounts", 3]]);
  });

  it("marks what can't go without the rep, and every chip jumps to a place the page has", () => {
    const sections = reviewSections(page({}));
    expect(sections.filter((section) => section.urgent).map((section) => section.key)).toEqual(["needs-you", "overdue"]);
    expect(new Set(sections.map((section) => section.anchor)).size).toBe(sections.length);
  });
});
