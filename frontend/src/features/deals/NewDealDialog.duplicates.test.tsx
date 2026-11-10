import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { NewDealDialog } from "./NewDealDialog";

// One deal per account: the warning shows as soon as the account is picked, defaulting to adding to the open deal.
vi.mock("@/features/accounts/AccountPicker", () => ({
  AccountPicker: ({ onChange }: { onChange: (account: unknown) => void }) => <button onClick={() => onChange({ id: "acct", name: "HireVue" })}>pick HireVue</button>,
}));
vi.mock("@/shared/api/generated/accounts/accounts", async (original) => ({
  ...(await original<typeof import("@/shared/api/generated/accounts/accounts")>()),
  useGetAccount: () => ({ data: { id: "acct", owner: { id: "ae" }, sdr: null } }),
}));
vi.mock("./useRefreshDeals", () => ({ useRefreshDeals: () => vi.fn() }));
const similar = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/legacy", async (original) => ({ ...(await original<typeof import("@/shared/api/legacy")>()), similarDeals: similar }));

const team = [{ id: "ae", name: "Ada", role: "ae" }] as unknown as TeamMember[];
const options = { stages: [{ id: "demo_scheduled", label: "Demo scheduled", color: "blue", group: "active" }], priorities: [], geographies: [], meeting_with: [], meeting_from: [], sources: [], marketing_sources: [] } as unknown as DealOptions;

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/deals"]}>
        <TooltipProvider>
          <NewDealDialog open onOpenChange={() => {}} options={options} team={team} me={{ id: "me", role: "admin" } as unknown as MeRead} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the new deal dialog and one deal per account", () => {
  it("warns about the open deal as soon as the account is picked, and offers to add to it first", async () => {
    similar.mockResolvedValue([{ id: "d1", name: "HireVue - Beacon", stage: "demo_scheduled", created_at: null, why: ["same account"] }]);
    show();
    await userEvent.click(screen.getByText("pick HireVue"));
    expect(await screen.findByText(/already has an open deal/)).toBeInTheDocument();
    expect(screen.getByText(/HireVue - Beacon/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add to the existing deal" })).toBeInTheDocument();
    expect(screen.queryByLabelText("What makes it a separate deal")).not.toBeInTheDocument();
  });

  it("asks what makes it separate only when someone says it is a separate deal", async () => {
    similar.mockResolvedValue([{ id: "d1", name: "HireVue - Beacon", stage: "demo_scheduled", created_at: null, why: ["same account"] }]);
    show();
    await userEvent.click(screen.getByText("pick HireVue"));
    await userEvent.click(await screen.findByRole("button", { name: "This is a separate deal" }));
    await userEvent.type(screen.getByLabelText("What makes it a separate deal"), "Pilot");
    expect(screen.getByLabelText("What makes it a separate deal")).toHaveValue("Pilot");
  });

  it("shows no warning when the account has no open deal", async () => {
    similar.mockResolvedValue([]);
    show();
    await userEvent.click(screen.getByText("pick HireVue"));
    expect(await screen.findByLabelText("AE")).toBeInTheDocument();
    expect(screen.queryByText(/already has an open deal/)).not.toBeInTheDocument();
  });
});
