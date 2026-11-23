import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import PlanEntry from "./PlanEntry";

vi.mock("./PlanPage", () => ({ PlanPage: () => <p>Plan page</p> }));
const Where = () => { const l = useLocation(); return <p data-testid="where">{l.pathname + l.search}</p>; };
const go = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><Routes><Route path="/marketing/content/plan" element={<PlanEntry />} /><Route path="/marketing/content/research" element={<Where />} /></Routes></MemoryRouter>);

describe("PlanEntry", () => {
  it("shows the Plan page for plain, ?tab=plan and ?slot= links", () => {
    for (const entry of ["/marketing/content/plan", "/marketing/content/plan?tab=plan", "/marketing/content/plan?slot=s1"]) {
      const view = go(entry);
      expect(screen.getByText("Plan page")).toBeTruthy();
      view.unmount();
    }
  });
  it("an older Research-tab link lands on the Research page, keeping the slot", () => {
    go("/marketing/content/plan?tab=research&slot=s2");
    expect(screen.getByTestId("where").textContent).toBe("/marketing/content/research?slot=s2");
  });
  it("an older Research-tab link without a slot lands on Research", () => {
    go("/marketing/content/plan?tab=research");
    expect(screen.getByTestId("where").textContent).toBe("/marketing/content/research");
  });
});
