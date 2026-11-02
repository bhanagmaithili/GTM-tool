import { describe, expect, it } from "vitest";

import { matchesView } from "./savedViews";

const BLANK = { status: [] as string[], role: [] as string[], mine: false, sort: "recent" };

describe("matchesView", () => {
  it("matches whatever order the filters came in", () => {
    const current = { ...BLANK, status: ["dnd", "cold"], mine: true };
    expect(matchesView({ ...BLANK, status: ["cold", "dnd"], mine: true }, current, BLANK)).toBe(true);
  });

  it("doesn't match when any filter differs", () => {
    expect(matchesView({ ...BLANK, status: ["cold"] }, { ...BLANK, status: ["dnd"] }, BLANK)).toBe(false);
    expect(matchesView({ ...BLANK, mine: true }, BLANK, BLANK)).toBe(false);
  });

  it("still matches an old view after a filter was removed from the page", () => {
    const old = { ...BLANK, health: ["red"] } as Partial<typeof BLANK>;
    expect(matchesView(old, BLANK, BLANK)).toBe(true);
  });

  it("counts a filter added since the view was saved as off", () => {
    const { role: _role, ...before } = BLANK;
    expect(matchesView(before, BLANK, BLANK)).toBe(true);
    expect(matchesView(before, { ...BLANK, role: ["champion"] }, BLANK)).toBe(false);
  });
});
