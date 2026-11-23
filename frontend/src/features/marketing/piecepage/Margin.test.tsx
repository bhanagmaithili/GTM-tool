import { describe, expect, it } from "vitest";

import { findQuote } from "../pieces/anchor";
import { clearMarks, markQuotes, textOf } from "./markQuotes";

describe("finding a quote again", () => {
  it("picks the occurrence whose text before and after match, else the first, else -1 (text changed)", () => {
    const text = "Teams repeat work. Later, teams repeat work again.";
    expect(findQuote(text, { quote: "repeat work", prefix: "", suffix: "" })).toBe(text.indexOf("repeat work"));
    expect(findQuote(text, { quote: "repeat work", prefix: "Later, teams ", suffix: " again." })).toBe(text.lastIndexOf("repeat work"));
    expect(findQuote(text, { quote: "was removed", prefix: "", suffix: "" })).toBe(-1);
    expect(findQuote(text, { quote: "", prefix: "", suffix: "" })).toBe(-1);
  });
});

describe("highlighting a quote in rendered text", () => {
  const root = (html: string) => { const el = document.createElement("div"); el.innerHTML = html; document.body.appendChild(el); return el; };
  it("wraps a quote that crosses a bold piece, piece by piece, and the text is unchanged", () => {
    const el = root("<p>Teams <b>repeat</b> manual work.</p>");
    const found = markQuotes(el, [{ id: "c1", quote: "Teams repeat manual", prefix: "", suffix: "" }], null);
    expect([...found]).toEqual(["c1"]);
    expect(el.querySelectorAll('mark[data-comment="c1"]').length).toBe(3);
    expect(textOf(el)).toBe("Teams repeat manual work.");
  });
  it("a quote that is gone is not found; clearing marks restores the plain text", () => {
    const el = root("<p>Plain words here.</p>");
    expect([...markQuotes(el, [{ id: "x", quote: "other words", prefix: "", suffix: "" }, { id: "y", quote: "words", prefix: "", suffix: "" }], "y")]).toEqual(["y"]);
    expect(el.querySelector("mark")!.className).toContain("bg-yellow-400"); // the active one is darker
    clearMarks(el);
    expect(el.querySelector("mark")).toBeNull();
    expect(el.innerHTML).toBe("<p>Plain words here.</p>");
  });
});
