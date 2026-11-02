import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DayReview, TeamMember } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { TeamBlock } from "./TeamBlock";

vi.mock("./SdrRollup", () => ({ SdrRollup: () => null }));

const NOW = new Date("2026-11-02T15:00:00Z");
const team = [
  { id: "ae", name: "Alex Rep", email: "a@beacon.test", role: "ae" },
  { id: "partner", name: "Pat Partner", email: "p@beacon.test", role: "admin" },
] as TeamMember[];

const deal = (name: string, ownerId: string, extra: object = {}) => ({
  deal_id: name,
  deal_name: name,
  owner: { id: ownerId, name: ownerId },
  engagement: { state: "gone_quiet", label: "Gone quiet" },
  flags: [],
  note: null,
  update_asked_at: null,
  update_answered_at: null,
  update_answer: null,
  ...extra,
});

function show(review: object, canAct = true) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <TeamBlock attainment={undefined} review={{ deals: [], escalations: [], commitments: [], decisions: [], drafts: [], ...review } as unknown as DayReview} team={team} now={NOW} canAct={canAct} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TeamBlock", () => {
  it("leaves out deals owned by someone outside the sales pod, whose count still matches Day review", () => {
    show({ deals: [deal("Initech", "ae"), deal("Globex", "partner")] });
    expect(screen.getByRole("link", { name: "Initech" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Globex" })).not.toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("won't ask twice in a day", () => {
    show({ deals: [deal("Initech", "ae", { update_asked_at: "2026-11-02T13:00:00Z" }), deal("Hooli", "ae")] });
    expect(screen.getByRole("button", { name: /^Asked/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Ask for update" })).toBeEnabled();
  });

  it("offers to ask again a day after an ask nobody answered", () => {
    show({ deals: [deal("Initech", "ae", { update_asked_at: "2026-11-01T13:00:00Z" })] });
    expect(screen.getByRole("button", { name: "Ask again" })).toBeEnabled();
  });

  it("shows what the owner answered in place of waiting, and it can go again", () => {
    show({ deals: [deal("Initech", "ae", { update_asked_at: "2026-11-02T12:00:00Z", update_answered_at: "2026-11-02T13:00:00Z", update_answer: "Send the pricing breakdown", note: { next_action: "Old advice" } })] });
    expect(screen.getByText("ae · Send the pricing breakdown · 2 hours ago")).toBeInTheDocument();
    expect(screen.queryByText(/Old advice/)).toBeNull();
    expect(screen.queryByRole("button", { name: /^Asked/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Ask again" })).toBeEnabled();
  });

  it("greys Ask for update for someone viewing as a leader", () => {
    show({ deals: [deal("Initech", "ae")] }, false);
    expect(screen.getByText("Ask for update").closest("[inert]")).not.toBeNull();
    expect(screen.queryByRole("button", { name: "Ask for update" })).toBeNull();
  });
});
