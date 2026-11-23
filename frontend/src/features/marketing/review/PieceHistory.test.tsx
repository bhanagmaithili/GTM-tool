import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { decodeComment } from "./commentBody";
import { PieceHistory } from "./PieceHistory";

const at = "2026-11-23T01:00:00";
const events = [
  { id: "1", kind: "comment", body: '{"text": "P1 check: say what this is for.", "quote": "LinkedIn draft for round two.", "prefix": null, "suffix": null, "closed": false}', by: { id: "u", name: "Raghav" }, by_label: "Raghav", created_at: at },
  { id: "2", kind: "comment", body: '{"text": "You sent it, so your own check is done.", "quote": null, "prefix": null, "suffix": null, "closed": true}', by: { id: "u", name: "Vinay" }, by_label: "Vinay", created_at: at },
  { id: "3", kind: "comment", body: "An older plain comment", by: { id: "u", name: "Harika" }, by_label: "Harika", created_at: at },
  { id: "4", kind: "sent_back", body: "Fix the numbers", by: { id: "u", name: "Raghav" }, by_label: "Raghav", created_at: at },
] as never;

describe("History shows a comment as its words", () => {
  it("the two real stored shapes: the text, the passage as 'on “…”', and no JSON", () => {
    render(<PieceHistory events={events} />);
    expect(screen.getByText("P1 check: say what this is for.")).toBeTruthy();
    expect(screen.getByText("on “LinkedIn draft for round two.”")).toBeTruthy();
    expect(screen.getByText("You sent it, so your own check is done.")).toBeTruthy();
    expect(document.body.textContent).not.toContain('"text"');
    expect(document.body.textContent).not.toContain('"closed"');
  });
  it("a plain comment and other kinds are shown as they are", () => {
    render(<PieceHistory events={events} />);
    expect(screen.getByText("An older plain comment")).toBeTruthy();
    expect(screen.getByText("Fix the numbers")).toBeTruthy();
  });
});

describe("decodeComment", () => {
  it("reads the wrapper, with the extra c marker too, and leaves a plain body whole", () => {
    expect(decodeComment('{"c": 1, "text": "Hello", "quote": "words", "prefix": "a", "suffix": "b", "closed": false}')).toEqual({ text: "Hello", quote: "words", prefix: "a", suffix: "b", closed: false });
    expect(decodeComment("Just words")).toEqual({ text: "Just words", quote: null, prefix: "", suffix: "", closed: false });
    expect(decodeComment('{"not": "a comment"}').text).toBe('{"not": "a comment"}');
    expect(decodeComment("{broken").text).toBe("{broken");
    expect(decodeComment(null).text).toBe("");
  });
});
