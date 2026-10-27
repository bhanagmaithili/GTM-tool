import { describe, expect, it } from "vitest";

import { bodyLines, sectionsOf } from "./briefText";

describe("brief text", () => {
  it("splits a briefing on its headings and keeps the opening under a summary", () => {
    const text = "They're replacing spreadsheets.\n\n## Why now\n- New **VP of PS** hired\n- Funding in May\n\n## Risks\nBuilt in-house before.\n---";
    expect(sectionsOf(text)).toEqual([
      { title: "Summary", body: "They're replacing spreadsheets." },
      { title: "Why now", body: "- New **VP of PS** hired\n- Funding in May" },
      { title: "Risks", body: "Built in-house before." },
    ]);
  });

  it("reads a demo story's numbered headings", () => {
    const story = "# Demo Strategy\n1. Opening Hook\nStart with their go-live slip.\n2. Discovery Question\nHow long is a typical rollout?";
    // The title heading has no body of its own, so it's dropped.
    expect(sectionsOf(story, { numbered: true }).map((s) => s.title)).toEqual(["Opening Hook", "Discovery Question"]);
  });

  it("turns list lines into bullets without the markdown", () => {
    expect(bodyLines("- New **VP of PS** hired\nPlain line")).toEqual([
      { bullet: true, text: "New VP of PS hired" },
      { bullet: false, text: "Plain line" },
    ]);
  });
});
