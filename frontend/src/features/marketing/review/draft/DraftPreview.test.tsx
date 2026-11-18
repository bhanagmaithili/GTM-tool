import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DraftPreview } from "./DraftPreview";
import type { Draft } from "./parseDraft";

const DRAFT = {
  h1: "G2", answerFirst: "", metaTitle: "", metaDescription: "", slug: "g2", cta: "", ctaObject: false, ctaBlocks: [], sections: [], table: null, parts: [], lastVerified: "", raw: {},
  faq: [
    { q: "How is Beacon rated?", a: "Beacon is rated **4.6 out of 5 from 31 reviews** for **AI Orchestration**." },
    { q: "Other?", a: "A **bold** answer with no flagged passage." },
  ],
} as unknown as Draft;

describe("a draft's questions and answers", () => {
  it("shows a flagged answer's words with the passage marked and no raw ** marks", () => {
    const { container } = render(<DraftPreview draft={DRAFT} kind="listing" highlights={["4.6 out of 5 from 31 reviews"]} />);
    expect(screen.getByText("4.6 out of 5 from 31 reviews").tagName).toBe("MARK");
    expect(container.textContent).toContain("for AI Orchestration.");
    expect(container.textContent).not.toContain("**4.6");
    expect(container.textContent).not.toContain("**AI Orchestration");
  });

  it("still renders an unflagged answer's bold as bold", () => {
    render(<DraftPreview draft={DRAFT} kind="listing" highlights={["4.6 out of 5 from 31 reviews"]} />);
    expect(screen.getByText("bold").tagName).toBe("STRONG");
  });
});
