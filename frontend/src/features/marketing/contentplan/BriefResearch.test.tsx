import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AngleHint, KeywordList } from "./BriefResearch";
import type { SlotItem } from "./planApi";
import type { ResearchKeyword } from "./researchApi";

const kw = (more: Partial<ResearchKeyword>): ResearchKeyword => ({ keyword: "implementation delays", impressions: 0, clicks: 0, source: "research", ...more });

describe("KeywordList", () => {
  it("shows high-priority research keywords as primary and the rest as secondary, with intent and why", () => {
    render(<KeywordList approved keywords={[kw({ keyword: "why SaaS implementations run late", priority: "high", intent: "problem", why: "Core topic phrase." }), kw({ keyword: "implementation delays", priority: "medium", intent: "solution" })]} />);
    const primary = within(screen.getByLabelText("Primary"));
    expect(primary.getByText("why SaaS implementations run late")).toBeTruthy();
    expect(primary.getByText("problem")).toBeTruthy();
    expect(primary.getByText("Core topic phrase.")).toBeTruthy();
    const secondary = within(screen.getByLabelText("Secondary"));
    expect(secondary.getByText("implementation delays")).toBeTruthy();
    expect(secondary.getByText("solution")).toBeTruthy();
  });
  it("says the set is waiting for approval, shows impressions for Search Console keywords and renders nothing for an empty set", () => {
    const shown = render(<KeywordList approved={false} keywords={[kw({ keyword: "onboarding", source: "search_console", impressions: 340 })]} />);
    expect(screen.getByText("(waiting for approval)")).toBeTruthy();
    expect(screen.getByText("340 impressions")).toBeTruthy();
    expect(screen.getByLabelText("Keywords")).toBeTruthy(); // no priority at all: one plain group
    shown.unmount();
    expect(render(<KeywordList approved keywords={[]} />).container.textContent).toBe("");
  });
});

describe("AngleHint", () => {
  it("shows research's top question as a hint, and nothing for a started slot or when research gave none", () => {
    const item = (more: Partial<SlotItem>) => ({ slot_state: "to_plan", research_themes: ["Which phase slips most?"], ...more }) as SlotItem;
    const shown = render(<AngleHint item={item({})} />);
    expect(screen.getByText(/Research suggests starting from: Which phase slips most\?/)).toBeTruthy();
    shown.unmount();
    expect(render(<AngleHint item={item({ slot_state: "triggered" })} />).container.textContent).toBe("");
    expect(render(<AngleHint item={item({ research_themes: [] })} />).container.textContent).toBe("");
  });
});
