import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import MarketingPage from "./MarketingPage";

const state = vi.hoisted(() => ({ sales: 0, unclear: 0, asked: [] as { side?: string; tab?: string }[] }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "1", role: "marketing_head", is_admin: false, view_only: false } }) }));
vi.mock("@/shared/api/generated/intake/intake", () => ({
  useGetLeadInbox: (params: { side?: string; tab?: string }) => {
    state.asked.push(params);
    return { data: { can_approve: true, tab_counts: { new: params.side === "unclear" ? state.unclear : state.sales } } };
  },
}));
vi.mock("./assets/AssetsPanel", () => ({ AssetsPanel: () => null }));
vi.mock("@/shared/api/generated/marketing/marketing", () => ({
  useGetMarketingSummary: () => ({ data: undefined, isLoading: true, error: null, refetch: () => undefined }),
  getGetMarketingSummaryQueryKey: () => ["s"],
  getListMarketingAccountsQueryKey: () => ["a"],
  getListMarketingDealsQueryKey: () => ["d"],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: undefined }) }));
vi.mock("@/features/accounts/useRefreshAccounts", () => ({ useRefreshAccounts: () => () => undefined }));

const show = (path = "/marketing") =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[path]}>
          <MarketingPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
const review = () => screen.getByText("Review").closest("a");

describe("The leads-waiting banner on the Marketing dashboard", () => {
  beforeEach(() => Object.assign(state, { sales: 0, unclear: 0, asked: [] }));

  it("counts what the inbox's New tab holds, Sales and Unclear, and never asks for the Partnership side", () => {
    Object.assign(state, { sales: 1, unclear: 2 });
    show();
    expect(screen.getByText("3 new leads are waiting in the inbox.")).toBeInTheDocument();
    expect(state.asked.every((p) => p.tab === "new" && (p.side === "sales" || p.side === "unclear"))).toBe(true);
  });

  it("opens the inbox as it is when Sales has leads waiting", () => {
    Object.assign(state, { sales: 1, unclear: 2 });
    show();
    expect(review()).toHaveAttribute("href", "/marketing/inbound");
  });

  it("opens the Unclear queue when that is the only place leads are waiting", () => {
    Object.assign(state, { unclear: 2 });
    show();
    expect(screen.getByText("2 new leads are waiting in the inbox.")).toBeInTheDocument();
    expect(review()).toHaveAttribute("href", "/marketing/inbound?side=unclear");
  });

  it("shows no banner when nothing is waiting", () => {
    show();
    expect(screen.queryByText(/waiting in the inbox/)).toBeNull();
  });
});
