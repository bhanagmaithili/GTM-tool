import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BudgetPanel } from "./BudgetPanel";

const state = vi.hoisted(() => ({ spend: {} as Record<string, unknown>, moves: [] as unknown[], approved: [] as unknown[], dropped: [] as unknown[], proposed: [] as unknown[], admin: false }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ isAdmin: state.admin }) }));
vi.mock("@/shared/api/generated/marketing-campaigns/marketing-campaigns", () => ({
  useListMarketingCampaigns: () => ({ data: { items: [{ id: "c1", name: "Alpha", currency: "USD" }, { id: "c2", name: "Beta", currency: "USD" }] } }),
  getListMarketingCampaignsQueryKey: () => ["campaigns"],
}));
vi.mock("@/shared/api/generated/marketing-budget/marketing-budget", () => ({
  useMarketingCampaignSpend: () => state.spend,
  getMarketingCampaignSpendQueryKey: () => ["spend"],
  useListMarketingBudgetMoves: () => ({ data: { items: state.moves } }),
  getListMarketingBudgetMovesQueryKey: () => ["moves"],
  useProposeMarketingBudgetMove: () => ({ isPending: false, mutateAsync: async (v: unknown) => state.proposed.push(v) }),
  useApproveMarketingBudgetMove: () => ({ isPending: false, mutateAsync: async (v: unknown) => state.approved.push(v) }),
  useDropMarketingBudgetMove: () => ({ isPending: false, mutateAsync: async (v: unknown) => state.dropped.push(v) }),
}));

const row = { campaign_id: "c1", name: "Alpha", currency: "USD", budget_cap: "1000.00", spent: "500.50", remaining: "499.50", percent_used: 50.1, over_cap: false, other_currencies: ["GBP"], matched_rows: 3, latest_export_to: "2026-11-02" };
const move = { id: "m1", from_name: "Alpha", to_name: "Beta", amount: "200.00", currency: "USD", reason: "Beta converts better", status: "proposed" };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <BudgetPanel />
    </QueryClientProvider>,
  );

describe("BudgetPanel", () => {
  beforeEach(() => {
    Object.assign(state, { moves: [move], approved: [], dropped: [], proposed: [], admin: false, spend: { isError: false, isLoading: false, data: { items: [row], rule: "How rows match." } } });
  });

  it("shows spend against the cap, names the currencies it left out, and lets only an admin approve", async () => {
    show();
    expect(screen.getByText(/Cap USD 1,000.00 · Spent USD 500.50 \(50.1%\) · Left USD 499.50/)).toBeInTheDocument();
    expect(screen.getByText("Rows in GBP are not added in.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve move/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Drop move from Alpha to Beta" }));
    await waitFor(() => expect(state.dropped).toEqual([{ moveId: "m1" }]));
  });

  it("an admin approves, and anyone proposes a move with a reason", async () => {
    state.admin = true;
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve move from Alpha to Beta" }));
    await waitFor(() => expect(state.approved).toEqual([{ moveId: "m1" }]));
    fireEvent.click(screen.getByRole("button", { name: "Propose a move" }));
    fireEvent.change(screen.getByLabelText("Take from"), { target: { value: "c1" } });
    fireEvent.change(screen.getByLabelText("Move to"), { target: { value: "c2" } });
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Propose move" }));
    await waitFor(() => expect(state.proposed).toEqual([{ data: { from_campaign_id: "c1", to_campaign_id: "c2", amount: "50", reason: null } }]));
  });

  it("stays out of the way when the server refuses", () => {
    state.spend = { isError: true, isLoading: false };
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
  });
});
