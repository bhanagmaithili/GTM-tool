import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import MarketingPage from "./MarketingPage";

const state = vi.hoisted(() => ({ canApprove: true, inbox: { tab_counts: { new: 2 }, can_approve: true } as Record<string, unknown> | undefined }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "1", role: "marketing_head", is_admin: false, view_only: false } }) }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ useGetLeadInbox: () => ({ data: state.inbox }) }));
vi.mock("./assets/AssetsPanel", () => ({ AssetsPanel: () => null }));
vi.mock("@/shared/api/generated/marketing/marketing", () => ({
  useGetMarketingSummary: () => ({ data: undefined, isLoading: true, error: null, refetch: () => undefined }),
  getGetMarketingSummaryQueryKey: () => ["s"],
  getListMarketingAccountsQueryKey: () => ["a"],
  getListMarketingDealsQueryKey: () => ["d"],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: undefined }) }));
vi.mock("@/features/accounts/useRefreshAccounts", () => ({ useRefreshAccounts: () => () => undefined }));

const show = (path: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[path]}>
          <MarketingPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );

describe("Add lead on the Marketing workspace dashboard", () => {
  beforeEach(() => {
    state.inbox = { tab_counts: { new: 2 }, can_approve: true };
  });

  it("shows for someone who may work the lead inbox", () => {
    show("/marketing");
    expect(screen.getByRole("button", { name: /Add lead/ })).toBeTruthy();
  });

  it("stays hidden for someone the server would refuse", () => {
    state.inbox = { tab_counts: { new: 2 }, can_approve: false };
    show("/marketing");
    expect(screen.queryByRole("button", { name: /Add lead/ })).toBeNull();
  });

  it("copes with an inbox answer that has no counts", () => {
    state.inbox = {};
    show("/marketing");
    expect(screen.getByText("Marketing dashboard")).toBeTruthy();
  });
});
