import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, Stakeholder } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealOverview } from "./DealOverview";

vi.mock("@/features/engagement/EngagementPanel", () => ({ EngagementPanel: () => null }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { is_admin: false, role: "ae" } }) }));
vi.mock("@/shared/api/generated/deals/deals", () => ({ useGetDealEngagement: () => ({ data: undefined, isLoading: false }) }));

function show(person: Partial<Stakeholder>) {
  const stakeholder = { id: "c1", name: "Dana Lee", title: "Director of Implementation", email: null, persona: null, buying_role: null, role: null, ...person };
  const deal = { id: "d1", currency: "USD", value: 25000, days_in_stage: 3, meddpicc: { score: null, green: 0, yellow: 0, red: 0 }, journey: [], stakeholders: [stakeholder] } as unknown as DealDetail;
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DealOverview deal={deal} options={undefined} canEdit={false} now={new Date("2026-11-01T12:00:00Z")} save={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("DealOverview stakeholders", () => {
  it("shows the buying role, not the keyword persona", () => {
    show({ buying_role: "economic_buyer", persona: "technical_evaluator" });
    expect(screen.getByText("Economic buyer")).toBeInTheDocument();
    expect(screen.queryByText(/technical evaluator/i)).not.toBeInTheDocument();
  });

  it("shows no tag rather than the keyword persona when there's no buying role", () => {
    show({ persona: "technical_evaluator" });
    expect(screen.getByText("Dana Lee")).toBeInTheDocument();
    expect(screen.queryByText(/technical evaluator/i)).not.toBeInTheDocument();
  });
});
