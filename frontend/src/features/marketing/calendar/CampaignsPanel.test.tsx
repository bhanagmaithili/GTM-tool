import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CampaignsPanel } from "./CampaignsPanel";

const state = vi.hoisted(() => ({ list: {} as Record<string, unknown>, created: [] as unknown[], links: [] as unknown[] }));
vi.mock("@/shared/api/generated/marketing-campaigns/marketing-campaigns", () => ({
  useListMarketingCampaigns: () => state.list,
  getListMarketingCampaignsQueryKey: () => ["campaigns"],
  useCreateMarketingCampaign: () => ({ isPending: false, mutateAsync: async (v: unknown) => state.created.push(v) }),
  useMakeMarketingCampaignLink: () => ({ isPending: false, mutateAsync: async (v: unknown) => (state.links.push(v), { link: "https://beacon.li/x?utm_campaign=big", reason: null }) }),
}));

const camp = { id: "c1", name: "Big Book launch", status: "planned", goal: "200 downloads", budget_cap: "5000.5", currency: "GBP", briefs: 1, assets: 2 };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CampaignsPanel />
    </QueryClientProvider>,
  );

describe("CampaignsPanel", () => {
  beforeEach(() => {
    state.created = [];
    state.links = [];
    Object.assign(navigator, { clipboard: { writeText: vi.fn() } });
  });

  it("shows the goal, the cap and the counts, and copies the tracked link", async () => {
    state.list = { isError: false, isLoading: false, data: { items: [camp] } };
    show();
    expect(screen.getByText(/GBP 5,000.50 · 1 brief · 2 assets/)).toBeInTheDocument();
    expect(screen.getByText("Goal: 200 downloads")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy tracked link for Big Book launch" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith("https://beacon.li/x?utm_campaign=big"));
    expect(state.links).toEqual([{ campaignId: "c1" }]);
  });

  it("adds a campaign, and stays out of the way when the server refuses", async () => {
    state.list = { isError: false, isLoading: false, data: { items: [] } };
    const { container, unmount } = show();
    fireEvent.click(screen.getByRole("button", { name: "Add campaign" }));
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "Q4 push" } });
    fireEvent.change(screen.getByLabelText("Budget cap"), { target: { value: "1200" } });
    fireEvent.click(screen.getByRole("button", { name: "Save campaign" }));
    await waitFor(() => expect(state.created).toHaveLength(1));
    expect(state.created[0]).toMatchObject({ data: { name: "Q4 push", budget_cap: "1200", currency: "USD", goal: null } });
    unmount();
    state.list = { isError: true, isLoading: false, data: undefined };
    const again = show();
    expect(again.container).toBeEmptyDOMElement();
    expect(container).toBeDefined();
  });
});
