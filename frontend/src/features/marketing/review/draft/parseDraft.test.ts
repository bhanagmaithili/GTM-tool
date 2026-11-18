import { describe, expect, it } from "vitest";

import { ORIGINAL_PREFIX, originalOf, parseDraft, serializeDraft } from "./parseDraft";

const REAL = {
  meta_title: "AI agents for lending ops",
  meta_description: "How lenders cut handling time.",
  slug: "ai-agents-lending",
  h1: "AI agents for lending ops",
  answer_first: "Beacon agents handle the routine work.",
  sections: [
    { heading: "What they do", body_md: "They **read** documents.", extra: 1 },
    { heading: "Why now", body_md: "Volumes are up." },
  ],
  faq: [{ question: "Is it safe?", answer: "Yes, with review." }],
  cta: "Book a demo",
  internal_links: [{ title: "Home", url: "https://beacon.li" }],
};

describe("parseDraft", () => {
  it("reads the agent's real shape into plain fields", () => {
    const d = parseDraft(JSON.stringify(REAL));
    expect(d).toMatchObject({ h1: "AI agents for lending ops", answerFirst: "Beacon agents handle the routine work.", metaTitle: "AI agents for lending ops", slug: "ai-agents-lending", cta: "Book a demo" });
    expect(d?.sections.map((s) => s.heading)).toEqual(["What they do", "Why now"]);
    expect(d?.faq[0]).toMatchObject({ q: "Is it safe?", a: "Yes, with review." });
  });

  it("copes with missing keys and other key names", () => {
    const d = parseDraft(JSON.stringify({ title: "T", sections: [{ title: "A", text: "B" }], faqs: [{ q: "Q", a: "A" }], call_to_action: { text: "Go", url: "/x" } }));
    expect(d).toMatchObject({ h1: "T", cta: "Go" });
    expect(d?.sections[0]).toMatchObject({ heading: "A", body: "B" });
    expect(d?.faq[0]).toMatchObject({ q: "Q", a: "A" });
  });

  it("leaves plain text, empty objects and arrays alone (never blank, never broken)", () => {
    expect(parseDraft("Just some words")).toBeNull();
    expect(parseDraft("{}")).toBeNull();
    expect(parseDraft("[1,2]")).toBeNull();
  });

  it("round-trips: an edit keeps the keys it does not know and every key name the agent used", () => {
    const d = parseDraft(JSON.stringify(REAL))!;
    const same = JSON.parse(serializeDraft(d));
    expect(same).toEqual(REAL);
    const edited = JSON.parse(serializeDraft({ ...d, h1: "New", sections: d.sections.map((s, i) => (i === 0 ? { ...s, body: "Changed" } : s)) }));
    expect(edited.h1).toBe("New");
    expect(edited.sections[0]).toEqual({ heading: "What they do", body_md: "Changed", extra: 1 });
    expect(edited.internal_links).toEqual(REAL.internal_links);
    expect(edited.faq).toEqual(REAL.faq);
  });

  it("keeps a call to action that is an object as an object", () => {
    const d = parseDraft(JSON.stringify({ h1: "H", cta: { text: "Go", url: "/x" } }))!;
    expect(JSON.parse(serializeDraft({ ...d, cta: "Go now" })).cta).toEqual({ text: "Go now", url: "/x" });
  });

  it("finds the agent's original draft in History", () => {
    expect(originalOf([{ kind: "created" }, { kind: "comment", body: `${ORIGINAL_PREFIX}\n\n{"h1":"x"}` }])).toBe('{"h1":"x"}');
    expect(originalOf([{ kind: "comment", body: "hello" }])).toBeNull();
  });

  it("reads the Pillar draft's real shape: h2/body_md sections, q/a questions and cta_blocks, and an edit keeps cta_blocks", () => {
    const real = {
      meta_title: "AI implementation platform | Beacon", meta_description: "How go-live gets shorter.", slug: "ai-implementation-platform", h1: "The AI implementation platform", answer_first: "It takes a customer from signed to live.",
      sections: [{ h2: "What it does", body_md: "It plans the work." }, { h2: "Who uses it", body_md: "Delivery teams." }], faq: [{ q: "What is it?", a: "A platform for go-live." }],
      cta_blocks: [{ position: "end", text: "See it in action", route: "https://www.beacon.li/demo" }], internal_links: [], schema_hint: "Article",
    };
    const d = parseDraft(JSON.stringify(real))!;
    expect(d.sections.map((s) => [s.heading, s.body])).toEqual([["What it does", "It plans the work."], ["Who uses it", "Delivery teams."]]);
    expect(d.faq[0]).toMatchObject({ q: "What is it?", a: "A platform for go-live." });
    expect(d.ctaBlocks).toEqual([{ position: "end", text: "See it in action", route: "https://www.beacon.li/demo" }]);
    const back = JSON.parse(serializeDraft({ ...d, h1: "Changed" }));
    expect(back.cta_blocks).toEqual(real.cta_blocks);
    expect(back.schema_hint).toBe("Article");
    expect(back.cta).toBeUndefined();
  });
});
