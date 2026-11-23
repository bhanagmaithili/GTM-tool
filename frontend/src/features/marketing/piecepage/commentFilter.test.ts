import { describe, expect, it } from "vitest";

import { commentsOf } from "./commentModel";

const at = "2026-11-17T01:00:00";
const person = { id: "u1", name: "Raghav" };

describe("the Comments panel lists only a person's comments", () => {
  const events = [
    { id: "s1", kind: "comment", body: "The agent couldn't draft this period (Studio finished but sent back no draft text). A Draft task was made for a person instead.", by: null, resolved: null, by_label: "The Newsletter sequence", created_at: at },
    { id: "k1", kind: "comment", body: JSON.stringify({ text: "Kept with the approval", closed: true }), by: person, resolved: true, by_label: "Raghav", created_at: at },
    { id: "h1", kind: "comment", body: JSON.stringify({ text: "Add a number here", quote: null, closed: false }), by: person, resolved: false, by_label: "Raghav", created_at: at },
    { id: "p1", kind: "comment", body: "Written by hand: no agent draft was asked for.", by: person, resolved: null, by_label: "Harika", created_at: at },
    { id: "h2", kind: "comment", body: JSON.stringify({ text: "Which team?", quote: "Teams repeat", closed: false }), by: person, by_label: "Raghav", created_at: at, resolved: true },
    { id: "x", kind: "submitted", body: "", by: person, created_at: at },
  ];
  it("lists only events the API marks resolved true or false (a system line or Written by hand has resolved null and stays in History)", () => {
    const list = commentsOf(events);
    expect(list.map((c) => c.id)).toEqual(["h2", "h1", "k1"]); // resolved != null
    expect(list.find((c) => c.id === "h2")).toMatchObject({ text: "Which team?", quote: "Teams repeat", resolved: true });
    expect(list.some((c) => c.text.includes("couldn't draft") || c.text.includes("Written by hand"))).toBe(false);
  });
});
