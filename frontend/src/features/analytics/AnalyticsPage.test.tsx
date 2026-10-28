import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { salesDashboard } from "@/shared/api/legacyDashboard";
import { TooltipProvider } from "@/shared/ui";
import { AnalyticsPage } from "./AnalyticsPage";

vi.mock("@/shared/api/legacyDashboard", () => ({
  salesDashboard: vi.fn(() => new Promise(() => undefined)),
  listPods: vi.fn().mockResolvedValue([]),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "me", role: "admin", flags: [] } }) }));
vi.mock("./OverviewTab", () => ({ OverviewTab: () => <div>overview view</div> }));
vi.mock("./PipelineTab", () => ({ PipelineTab: () => <div>pipeline view</div> }));
vi.mock("./ForecastTab", () => ({ ForecastTab: () => <div>forecast view</div> }));
vi.mock("./FunnelTab", () => ({ FunnelTab: () => <div>funnel view</div> }));
vi.mock("./TeamTab", () => ({ TeamTab: () => <div>team view</div> }));

let search = "";
let path = "";
function Probe() {
  const location = useLocation();
  search = location.search;
  path = location.pathname;
  return null;
}

function renderAt(url: string) {
  const page = (
    <>
      <AnalyticsPage />
      <Probe />
    </>
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[url]}>
          <Routes>
            <Route path="/sales-analytics" element={page} />
            <Route path="/sales-analytics/:tab" element={page} />
            <Route path="/plan/team" element={<Probe />} />
          </Routes>
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

const lastScope = () => vi.mocked(salesDashboard).mock.lastCall?.[0];

describe("AnalyticsPage", () => {
  beforeEach(() => vi.clearAllMocks());

  it("applies a custom range only once both dates are in, and keeps it in the URL", async () => {
    renderAt("/sales-analytics");
    await waitFor(() => expect(salesDashboard).toHaveBeenCalledTimes(1));
    expect(lastScope()).toMatchObject({ windowDays: 7, from: "", to: "" });

    await userEvent.click(screen.getByRole("button", { name: /Custom/ }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-10-01" } });
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-10-15" } });
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));

    await waitFor(() => expect(lastScope()).toMatchObject({ from: "2026-10-01", to: "2026-10-15" }));
    expect(search).toContain("from=2026-10-01");
    expect(search).toContain("to=2026-10-15");
  });

  it("rejects a range that ends before it starts", async () => {
    renderAt("/sales-analytics");
    await userEvent.click(screen.getByRole("button", { name: /Custom/ }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-10-15" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-10-01" } });

    expect(screen.getByRole("alert")).toHaveTextContent("The start date is after the end date.");
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
  });

  it("doesn't fetch the heavy dashboard on views that don't read it", async () => {
    renderAt("/sales-analytics/forecast");
    expect(await screen.findByText("forecast view")).toBeInTheDocument();
    expect(salesDashboard).not.toHaveBeenCalled();
  });

  it("sends the classic tab paths to their new homes, filters kept", async () => {
    renderAt("/sales-analytics/outreach-analysis?window=30");
    expect(await screen.findByText("team view")).toBeInTheDocument();
    expect(path).toBe("/sales-analytics/team");
    expect(search).toBe("?window=30");
  });

  it("sends the retired incentive board to the team plan, whose points replaced it", async () => {
    renderAt("/sales-analytics/incentives");
    await waitFor(() => expect(path).toBe("/plan/team"));
    expect(screen.queryByRole("link", { name: "Incentives" })).not.toBeInTheDocument();
  });
});
