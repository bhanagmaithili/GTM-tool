import { describe, expect, it } from "vitest";

import { commentsOf } from "./commentModel";
import { stepsOf } from "./steps";

const at = "2026-11-17T01:00:00";
const person = { id: "u1", name: "Raghav" };

describe("the Comments panel lists only a person's comments", () => {
  const events = [
    { id: "s1", kind: "comment", body: "The agent couldn't draft this period (Studio finished but sent back no draft text). A Draft task was made for a person instead.", by: null, resolved: null, by_label: "The Newsletter sequence", created_at: at },
    { id: "k1", kind: "comment", body: JSON.stringify({ text: "Kept with the approval", closed: true }), by: person, resolved: true, by_label: "Raghav", created_at: at },
    { id: "h1", kind: "comment", body: "Add a number here", by: person, resolved: false, by_label: "Raghav", created_at: at },
    { id: "p1", kind: "comment", body: "Written by hand: no agent draft was asked for.", by: person, resolved: null, by_label: "Harika", created_at: at },
    { id: "h2", kind: "comment", body: JSON.stringify({ text: "Which team?", quote: "Teams repeat", closed: false }), by: person, by_label: "Raghav", created_at: at, resolved: true },
    { id: "x", kind: "submitted", body: "", by: person, created_at: at },
  ];
  it("lists only events the API marks resolved true or false (a system line or Written by hand has resolved null and stays in History), newest first", () => {
    const list = commentsOf(events);
    expect(list.map((c) => c.id)).toEqual(["h2", "h1", "k1"]); // resolved != null: the API sends null for a system line and for "Written by hand"
    expect(list.find((c) => c.id === "h2")).toMatchObject({ text: "Which team?", quote: "Teams repeat", resolved: true });
    expect(list.some((c) => c.text.includes("couldn't draft") || c.text.includes("Written by hand"))).toBe(false);
  });
});

describe("Needs attention sits on the Draft step of a draft with no text", () => {
  const flow = [{ label: "Draft", kind: "agent", person: "Owner" }, { label: "Review", kind: "review", person: "Harika" }, { label: "Publish", kind: "publish", person: "Owner" }];
  const piece = (more: Record<string, unknown>) => ({ status: "draft", body: "", events: [], chain: [], author: { id: "a", name: "Harika" }, ...more }) as never;
  it("on Draft, not on Review", () => {
    const steps = stepsOf(piece({}), "Studio sent back no draft text.", flow);
    expect(steps.map((s) => `${s.label}:${s.state}`)).toEqual(["Draft:attention", "Review:current", "Publish:waiting"]);
    expect(steps[0].note).toBe("Studio sent back no draft text.");
    expect(steps[1].note).toBeUndefined();
  });
  it("a draft that has text keeps the note on the step it is on, as before", () => {
    const steps = stepsOf(piece({ body: "Some words" }), "A note", flow);
    expect(steps.find((s) => s.state === "attention")?.label).toBe("Review");
  });
});
