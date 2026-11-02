import { describe, expect, it } from "vitest";

import { noteSections } from "./dealNote";

const STAGES = [{ id: "demo_done", label: "DEMO DONE" }, { id: "poc_wip", label: "POC WIP" }];

describe("noteSections", () => {
  it("turns the agent's block of lines into one point per thought, and lifts out the next action", () => {
    const stands = "Acme is at demo_done, but no notes are recorded. Interest is unknown.\nThe close date has passed.\nNext best action: Ada to email Dana by 2026-11-02, asking if it's live. Keep it short.";
    const { sections, nextAction } = noteSections({ stands }, STAGES);
    expect(sections).toEqual([{ key: "stands", label: "Where it stands", points: ["Acme is at DEMO DONE, but no notes are recorded.", "Interest is unknown.", "The close date has passed."] }]);
    expect(nextAction).toMatch(/^Ada to email Dana by .*2026, asking if it's live\. Keep it short\.$/);
    expect(nextAction).not.toContain("2026-11-02");
  });

  it.each([
    ["Single next best action: call Dana.", "Call Dana."],
    ["Single next action: call Dana.", "Call Dana."],
    ["Owner: Ada. Next action: call Dana.", "Call Dana."],
  ])("reads %s as the next action", (line, action) => {
    expect(noteSections({ stands: `Quiet.\n${line}` }).nextAction).toBe(action);
  });

  it("keeps what comes before the next action on the same line", () => {
    expect(noteSections({ stands: "Owner: Ada. Next action: call Dana." }).sections[0].points).toEqual(["Owner: Ada."]);
  });

  it("doesn't split on a shortened word or an initial", () => {
    expect(noteSections({ stands: "They use tools, e.g. Rocketlane and Asana. J. Smith owns it." }).sections[0].points).toEqual(["They use tools, e.g. Rocketlane and Asana.", "J. Smith owns it."]);
  });

  it("keeps the agent's own bullets as points, without their marks", () => {
    expect(noteSections({ stands: "- One thing\n• Another\n1. A third" }).sections[0].points).toEqual(["One thing", "Another", "A third"]);
  });

  it("gives each part of a structured note its own points, and prefers a next action it was given", () => {
    const { sections, nextAction } = noteSections({ stands: "Quiet.", blocking: ["Legal", "Budget"], next_action: "Call Dana", warm: "" });
    expect(sections.map((section) => [section.label, section.points])).toEqual([["Where it stands", ["Quiet."]], ["What's blocking it", ["Legal", "Budget"]]]);
    expect(nextAction).toBe("Call Dana");
  });

  it("has nothing to show for no note", () => {
    expect(noteSections(null)).toEqual({ sections: [], nextAction: null });
  });
});
