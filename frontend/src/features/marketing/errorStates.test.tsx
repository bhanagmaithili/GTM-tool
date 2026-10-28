import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { MarketingDrill } from "./MarketingDrill";
import { PickupQueue } from "./PickupQueue";

const failed = vi.hoisted(() => ({ refetch: () => undefined }));
const query = vi.hoisted(() => ({ state: {} as Record<string, unknown> }));
vi.mock("@/shared/api/generated/marketing/marketing", () => ({
  useListMarketingAccounts: () => query.state,
  useListMarketingDeals: () => query.state,
  getGetMarketingSummaryQueryKey: () => ["/api/v2/marketing/summary"],
  getListMarketingAccountsQueryKey: () => ["/api/v2/marketing/accounts"],
  getListMarketingDealsQueryKey: () => ["/api/v2/marketing/deals"],
}));
vi.mock("@/features/accounts/useRefreshAccounts", () => ({ useRefreshAccounts: () => () => undefined }));

function show(ui: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Marketing Inbound when a list fails to load", () => {
  beforeEach(() => {
    query.state = { data: undefined, isLoading: false, isError: true, error: new Error("boom"), refetch: failed.refetch };
  });

  it("says the hand-off queue didn't load instead of claiming every lead was touched", () => {
    show(<PickupQueue days={30} pickup={{ unassigned: 2, waiting: 1, overdue: 3 }} windowHours={4} />);
    expect(screen.getByRole("alert")).toHaveTextContent("didn't load");
    expect(screen.queryByText("Every lead has been touched")).not.toBeInTheDocument();
  });

  it("says a drill-down didn't load instead of showing nothing behind the number", () => {
    show(<MarketingDrill drill={{ kind: "deals", title: "Demo done", milestone: "demo_done" }} days={30} onClose={() => undefined} />);
    expect(screen.getByRole("alert")).toHaveTextContent("didn't load");
    expect(screen.queryByText("Nothing here")).not.toBeInTheDocument();
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
  });
});
