import { describe, expect, it } from "vitest";

import { stepsOf } from "./steps";

const piece = (more: Record<string, unknown> = {}) => ({ status: "draft", chain: [], events: [], author: { id: "a1", name: "Harika" }, owner: null, approver: null, link: null, ...more });

describe("the stepper on real pieces (Verify's walk)", () => {
  const v10 = [{ label: "Research", kind: "agent", person: "Vinay" }, { label: "Topic", kind: "theme_request", person: "Harika" }, { label: "Draft", kind: "agent", person: "Harika" }, { label: "Author review", kind: "review", person: "Harika" }, { label: "Approval", kind: "approve", person: "Raghav" }, { label: "Publish", kind: "publish", person: "Harika" }];
  const now = (steps: { state: string; label: string }[]) => steps.filter((s) => s.state === "current" || s.state === "attention").map((s) => s.label);
  it("an in-review article with an open human comment is at the author's Draft step, not 'Give the theme' or Research", () => {
    const steps = stepsOf(piece({ status: "in_review", waiting_on_author: true, author: { id: "a1", name: "Harika" }, waiting_on: { id: "a1", name: "Harika" } }) as never, null, v10);
    expect(now(steps)).toEqual(["Draft"]);
    expect(steps.map((s) => s.state)).toEqual(["done", "done", "current", "waiting", "waiting", "waiting"]);
    expect(steps[2].note).toMatch(/comment is open/);
  });
  it("in review without a comment: the current approver's step; an approved pillar page: Publish; posted: all done", () => {
    expect(now(stepsOf(piece({ status: "in_review" }) as never, null, v10))).toEqual(["Approval"]);
    const pillar = [{ label: "Draft the pillar page", kind: "agent", person: "Harika" }, { label: "Approval", kind: "approve", person: "Vinay" }, { label: "Publish", kind: "publish", person: "Harika" }];
    expect(now(stepsOf(piece({ status: "approved" }) as never, null, pillar))).toEqual(["Publish"]);
    expect(stepsOf(piece({ status: "posted" }) as never, null, pillar).every((s) => s.state === "done")).toBe(true);
  });
  it("Needs attention sits on the Draft step while the piece is a draft; the piece's waiting_on names the current person", () => {
    const steps = stepsOf(piece({ status: "draft", waiting_on: { id: "a1", name: "Harika" } }) as never, "The agent couldn't draft this period", v10);
    expect(steps.find((s) => s.state === "attention")?.label).toBe("Draft");
    expect(steps.find((s) => s.state === "attention")?.who).toBe("Harika");
    expect(steps.find((s) => s.label === "Author review")?.state).toBe("waiting");
  });
});
