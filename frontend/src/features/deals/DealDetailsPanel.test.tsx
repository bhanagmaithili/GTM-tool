import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, DealOptions } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealDetailsPanel } from "./DealDetailsPanel";

vi.mock("@/features/accounts/AccountPicker", () => ({ AccountPicker: () => null }));
vi.mock("@/features/plan/DealCreditRows", () => ({ DealCreditRows: () => null }));
vi.mock("./useOwnerSync", () => ({ useOwnerSync: () => ({ pick: vi.fn(), dialog: null }) }));

const deal = { id: "d1", name: "Acme", stage: "demo_done", tags: ["Renewal risk"], isv: "Salesforce", account: null, owner: null, sdr: null, value: null, currency: "USD", is_marketing_lead: false, use_case: [] } as unknown as DealDetail;
const options = { tags: ["Renewal risk", "Partner referral"], marketing_sources: [], use_cases: [], priority_tags: [], geographies: [], meeting_with: [], meeting_from: [] } as unknown as DealOptions;

function show(path: string, withIsv = true) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <TooltipProvider>
        <DealDetailsPanel deal={{ ...deal, isv: withIsv ? "Salesforce" : null } as DealDetail} options={options} team={[]} canEdit save={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("The deal details", () => {
  it("show ISV on a partner deal, with its tags", () => {
    show("/partners/deals/d1");
    expect(screen.getByText("ISV")).toBeTruthy();
    expect(screen.getByText("Salesforce")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Edit tags" })).toBeTruthy();
  });

  it("don't show ISV on a Sales deal, but still its tags", () => {
    show("/deals/d1");
    expect(screen.queryByText("ISV")).toBeNull();
    expect(screen.getByRole("button", { name: "Edit tags" })).toBeTruthy();
  });

  it("show ISV on a deal in a partner stage wherever it is opened", () => {
    render(
      <MemoryRouter initialEntries={["/deals/d1"]}>
        <TooltipProvider>
          <DealDetailsPanel deal={{ ...deal, stage: "p_identified" } as DealDetail} options={options} team={[]} canEdit save={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.getByText("ISV")).toBeTruthy();
  });
});
