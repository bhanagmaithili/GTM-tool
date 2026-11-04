import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, Stakeholder } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealOverview } from "./DealOverview";

vi.mock("@/features/engagement/EngagementPanel", () => ({ EngagementPanel: () => null }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { is_admin: false, role: "ae" } }) }));
vi.mock("@/shared/api/generated/deals/deals", () => ({ useGetDealEngagement: () => ({ data: undefined, isLoading: false }) }));
const cycle = vi.hoisted(() => ({ note: null as Record<string, unknown> | null }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycle: () => ({ data: { note: cycle.note, note_at: null }, isLoading: false }) }));

function show(person: Partial<Stakeholder>, { canEdit = false, save = vi.fn() } = {}) {
  const stakeholder = { id: "c1", name: "Dana Lee", title: "Director of Implementation", email: null, persona: null, buying_role: null, role: null, ...person };
  const deal = { id: "d1", currency: "USD", value: 25000, days_in_stage: 3, meddpicc: { score: null, green: 0, yellow: 0, red: 0 }, journey: [], stakeholders: [stakeholder] } as unknown as DealDetail;
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DealOverview deal={deal} options={undefined} canEdit={canEdit} now={new Date("2026-11-01T12:00:00Z")} save={save} />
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

describe("DealOverview next best action", () => {
  it("shows the deal note's next best action beside Next step, and makes it the next step in one click", () => {
    cycle.note = { stands: "Pricing sent. Next best action: book the security review with Dana" };
    const save = vi.fn(() => Promise.resolve());
    show({}, { canEdit: true, save });
    expect(screen.getByText("Next best action")).toBeInTheDocument();
    expect(screen.getByText("Book the security review with Dana")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /make it the next step/i }));
    expect(save).toHaveBeenCalledWith({ next_step: "Book the security review with Dana" });
  });

  it("says when there's none yet", () => {
    cycle.note = null;
    show({});
    expect(screen.getByText(/none yet/i)).toBeInTheDocument();
  });
});
