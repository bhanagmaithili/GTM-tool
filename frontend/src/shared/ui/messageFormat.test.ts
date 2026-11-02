import { describe, expect, it } from "vitest";

import { fromDoc, plainMessage, toDoc, type DocNode } from "./messageFormat";

const roundTrip = (text: string) => fromDoc(toDoc(text));
const text = (words: string, ...marks: string[]): DocNode => (marks.length ? { type: "text", text: words, marks: marks.map((type) => ({ type })) } : { type: "text", text: words });

describe("a message's stored form and the editor's", () => {
  it.each([
    ["a whole email", "Hi Dana,\n\nFor a Head of Services, this is familiar.\n\nWould you be open to it?\n\nBest,\nPriya"],
    ["the intro email's shape", "Hi Ana,\n\n**1)** Typical length\n**a)** under 2 months **b)** 2–4 **c)** 4–6\n\n**2)** Manual phase\n**a)** testing **b)** data\n\nA reply like 1c, 2b is all we need.\n\nBest,\nSam"],
    ["links on words", "See our [explainer video](https://example.com/video) and [the deck](https://example.com/d?a=1&b=2)."],
    ["a bold link", "And **[a video](https://x.example/v)** too"],
    ["bullets", "Three things:\n\n- one\n- **two**\n- [three](https://x.example/3)"],
    ["a numbered list that starts later", "3. third\n4. fourth"],
    ["placeholders", "See you on {{meeting_date}} with [Your Name]."],
    ["a quoted reply", "Thanks.\n\nOn Tue, Nov 3 Dana wrote:\n> Hello there\n> Second line"],
    ["a bare address", "See https://x.example/d."],
    ["stars that aren't bold", "Rated 5* by ** nobody"],
  ])("comes back unchanged: %s", (_, stored) => {
    expect(roundTrip(stored)).toBe(stored);
  });

  it("keeps a single line break inside a paragraph and a blank line between them", () => {
    expect(toDoc("Best,\nPriya\n\nP.S. Hello")).toEqual({
      type: "doc",
      content: [
        { type: "paragraph", content: [{ type: "text", text: "Best," }, { type: "hardBreak" }, { type: "text", text: "Priya" }] },
        { type: "paragraph", content: [{ type: "text", text: "P.S. Hello" }] },
      ],
    });
  });

  it("opens empty on nothing, and an empty editor is an empty message", () => {
    expect(toDoc("")).toEqual({ type: "doc", content: [{ type: "paragraph" }] });
    expect(toDoc(null)).toEqual({ type: "doc", content: [{ type: "paragraph" }] });
    expect(fromDoc(toDoc(""))).toBe("");
  });

  it("reads a list under a sentence as a list, with the sentence apart", () => {
    const doc = toDoc("Three things:\n- one\n- two");
    expect(doc.content?.map((block) => block.type)).toEqual(["paragraph", "bulletList"]);
  });

  it("doesn't take the intro email's 1) for a numbered list", () => {
    expect(toDoc("1) Length\na) short").content?.map((block) => block.type)).toEqual(["paragraph"]);
  });

  it("puts the stars around the words, with spaces outside, so it still reads as bold", () => {
    expect(fromDoc({ type: "doc", content: [{ type: "paragraph", content: [text("A "), text("bold ", "bold"), text("word")] }] })).toBe("A **bold** word");
  });

  it("joins bold that's split across pieces", () => {
    const link: DocNode = { type: "text", text: "a link", marks: [{ type: "bold" }, { type: "link", attrs: { href: "https://x.example" } }] };
    expect(fromDoc({ type: "doc", content: [{ type: "paragraph", content: [text("see ", "bold"), link] }] })).toBe("**see [a link](https://x.example)**");
  });

  it("doesn't stack up blank lines from empty paragraphs, or keep them at the end", () => {
    const blank = { type: "paragraph" };
    expect(fromDoc({ type: "doc", content: [{ type: "paragraph", content: [text("One")] }, blank, blank, { type: "paragraph", content: [text("Two")] }, blank] })).toBe("One\n\nTwo");
  });

  it("flattens a list inside a list, which plain text can't show", () => {
    const item = (words: string, nested?: DocNode): DocNode => ({ type: "listItem", content: [{ type: "paragraph", content: [text(words)] }, ...(nested ? [nested] : [])] });
    const inner: DocNode = { type: "bulletList", content: [item("inner")] };
    expect(fromDoc({ type: "doc", content: [{ type: "bulletList", content: [item("outer", inner)] }] })).toBe("- outer\n- inner");
  });

  it("gives Gmail's compose window the words a plain email would carry", () => {
    expect(plainMessage("**Worth** a look: [our video](https://x.example/v) and [https://x.example/d](https://x.example/d)")).toBe("Worth a look: our video (https://x.example/v) and https://x.example/d");
  });
});
