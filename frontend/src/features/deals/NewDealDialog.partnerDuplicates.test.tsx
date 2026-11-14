import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealOptions, MeRead, TeamMember } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { NewDealDialog } from "./NewDealDialog";

// One deal per account under /partners/deals: the same warning and escapes as Sales, naming the partner deal; a Sales deal on the company is only a line.
vi.mock("@/features/accounts/AccountPicker", () => ({
  AccountPicker: ({ onChange }: { onChange: (account: unknown) => void }) => <button onClick={() => onChange({ id: "acct", name: "Beeline", partner_ae_id: "ae", partner_sdr_id: null })}>pick Beeline</button>,
}));
vi.mock("@/shared/api/generated/accounts/accounts", async (original) => ({ ...(await original<typeof import("@/shared/api/generated/accounts/accounts")>()), useGetAccount: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", async (original) => ({
  ...(await original<typeof import("@/shared/api/generated/partner-accounts/partner-accounts")>()),
  useGetPartnerAccount: () => ({ data: { id: "acct", also_sales: { ae: "Sam", deal_stage: "Demo done" } } }),
}));
vi.mock("./useRefreshDeals", () => ({ useRefreshDeals: () => vi.fn() }));
const similar = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/legacy", async (original) => ({ ...(await original<typeof import("@/shared/api/legacy")>()), similarDeals: similar }));

const team = [{ id: "ae", name: "Pia", role: "ae" }] as unknown as TeamMember[];
const options = { stages: [{ id: "p_pilot_scoping", label: "Pilot scoping", color: "blue", group: "active" }], priorities: [], geographies: [], meeting_with: [], meeting_from: [], sources: [], marketing_sources: [] } as unknown as DealOptions;

function show(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <TooltipProvider>
          <NewDealDialog open onOpenChange={() => {}} options={options} team={team} me={{ id: "me", role: "admin" } as unknown as MeRead} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the new deal dialog under Partnerships", () => {
  it("warns about the open partner deal, offers to add to it or to say what is separate, and shows the Sales deal as a line", async () => {
    similar.mockResolvedValue([{ id: "d1", name: "Beeline - Partnership", stage: "p_pilot_scoping", created_at: null, why: ["same account"] }]);
    show("/partners/deals");
    await userEvent.click(screen.getByText("pick Beeline"));
    expect(await screen.findByText(/Beeline already has an open deal\. One deal per account: add to it\./)).toBeTruthy();
    expect(screen.getByText(/Beeline - Partnership/).textContent).toContain("Pilot scoping");
    expect(screen.getByRole("button", { name: "Add to the existing deal" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "This is a separate deal" }));
    expect(screen.getByLabelText("What makes it a separate deal")).toBeTruthy();
    expect(screen.getByText(/Also a sales account: AE Sam, deal Demo done/)).toBeTruthy();
  });

  it("shows no warning when the company has only a Sales deal, and no Sales line in Sales", async () => {
    similar.mockResolvedValue([]);
    show("/partners/deals");
    await userEvent.click(screen.getByText("pick Beeline"));
    expect(await screen.findByText(/Also a sales account/)).toBeTruthy();
    expect(screen.queryByText(/already has an open deal/)).toBeNull();
  });

  it("does not ask the partner account in Sales", async () => {
    similar.mockResolvedValue([]);
    show("/deals");
    await userEvent.click(screen.getByText("pick Beeline"));
    expect(screen.queryByText(/Also a sales account/)).toBeNull();
  });
});
