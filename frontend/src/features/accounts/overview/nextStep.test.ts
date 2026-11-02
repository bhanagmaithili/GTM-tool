import { describe, expect, it } from "vitest";

import { nextLine, primaryAction } from "./nextStep";

const base = { canAssign: false, unowned: false, prospects: 0, anyInSequence: false, isOwner: false, canEdit: false };

describe("primaryAction", () => {
  it("asks for owners first", () => {
    expect(primaryAction({ ...base, canAssign: true, unowned: true, openDeal: { id: "d1" }, canEdit: true })).toEqual({ kind: "assign" });
  });

  it("doesn't offer it to someone who can't assign", () => {
    expect(primaryAction({ ...base, unowned: true, canEdit: true })).toEqual({ kind: "note" });
  });

  it("then opens the deal", () => {
    expect(primaryAction({ ...base, openDeal: { id: "d1" }, isOwner: true, prospects: 3 })).toEqual({ kind: "open_deal", dealId: "d1" });
  });

  it("then offers a sequence to an owner with people and none in one", () => {
    expect(primaryAction({ ...base, isOwner: true, prospects: 3, canEdit: true })).toEqual({ kind: "sequence" });
    expect(primaryAction({ ...base, isOwner: true, prospects: 3, anyInSequence: true, canEdit: true })).toEqual({ kind: "note" });
    expect(primaryAction({ ...base, isOwner: true, prospects: 0, canEdit: true })).toEqual({ kind: "note" });
    expect(primaryAction({ ...base, prospects: 3, canEdit: true })).toEqual({ kind: "note" });
  });

  it("doesn't nudge anyone to put a customer in a campaign", () => {
    expect(primaryAction({ ...base, isOwner: true, prospects: 3, canEdit: true, customer: true })).toEqual({ kind: "note" });
  });

  it("offers no sequence to an owner who can't edit, such as someone viewing as them", () => {
    expect(primaryAction({ ...base, isOwner: true, prospects: 3, canEdit: false })).toBeNull();
  });

  it("offers nothing to a reader", () => {
    expect(primaryAction(base)).toBeNull();
  });
});

describe("nextLine", () => {
  it("takes the deal assistant's note first", () => {
    expect(nextLine({ note: { next_action: "Send pricing" }, dealNextStep: "Call", alertNextStep: "Ask" })).toEqual({ text: "Send pricing", by: "Deal assistant" });
  });

  it("skips an empty note for the deal's own next step", () => {
    expect(nextLine({ note: { next_action: "  " }, dealNextStep: "Call", alertNextStep: "Ask" })).toEqual({ text: "Call", by: "Deal" });
  });

  it("then the intent alert's", () => {
    expect(nextLine({ note: null, dealNextStep: null, alertNextStep: "Ask" })).toEqual({ text: "Ask", by: "Intent 1" });
  });

  it("invents nothing when there's nothing", () => {
    expect(nextLine({})).toBeNull();
  });
});
