import { describe, expect, it } from "vitest";

import { blankListState } from "./useProspectListState";
import { applyView, isEdited, viewsFor } from "./views";

const ids = (persona: Parameters<typeof viewsFor>[0], reviewer = false) => viewsFor(persona, reviewer).map((view) => view.id);

describe("which people each role starts from", () => {
  it("gives each role its own views, first one first", () => {
    expect(ids("sdr")).toEqual(["mine", "never_called", "another_channel", "followups", "ceos", "waiting_review", "everyone"]);
    expect(ids("ae")).toEqual(["mine", "at_deals", "buyers", "never_called", "ceos", "waiting_review", "everyone"]);
    expect(ids("lead")).toEqual(["all", "meetings", "waiting_review", "no_owner", "ceos"]);
    expect(ids("marketing")).toEqual(["marketing", "marketing_all"]);
  });

  it("starts anyone who reviews on who's waiting", () => {
    expect(ids("ops", true)[0]).toBe("waiting_review");
    expect(ids("sdr", true)).toEqual(ids("ops", true));
    expect(ids("ops", true)).toEqual(expect.arrayContaining(["may_have_left", "needs_data", "no_owner", "ceos", "all"]));
  });

  it("sorts a rep's work so the least recently touched comes first", () => {
    expect(viewsFor("sdr", false)[0].patch).toMatchObject({ mine: true, sort: "touched_asc" });
    expect(viewsFor("ae", false)[0].patch).toMatchObject({ mine: true, sort: "touched" });
  });
});

describe("picking a view", () => {
  const never = viewsFor("sdr", false).find((view) => view.id === "never_called");
  if (!never) throw new Error("no such view");

  it("keeps the search and replaces what the last view set", () => {
    const next = applyView({ ...blankListState(), q: "acme", followup: "week", role: ["champion"] }, never);
    expect(next).toMatchObject({ q: "acme", view: "never_called", calls: "never", phone: "has", mine: true, followup: "", role: [] });
  });

  it("goes back to the first page", () => {
    expect(applyView({ ...blankListState(), page: 4 }, never).page).toBe(0);
  });

  it("says a view has been edited only when a filter was added on top", () => {
    const state = applyView(blankListState(), never);
    expect(isEdited(state, never)).toBe(false);
    expect(isEdited({ ...state, status: ["cold"] }, never)).toBe(true);
    expect(isEdited({ ...state, q: "acme" }, never)).toBe(true);
    expect(isEdited(state, undefined)).toBe(false);
  });
});
