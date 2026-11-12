import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { AnalyticsPage } from "./AnalyticsPage";

const h = vi.hoisted(() => ({
  me: { id: "me", role: "sales_head", flags: [], capabilities: [] as string[] },
  scope: undefined as unknown,
  view:
    (name: string) =>
    ({ scope }: { scope: unknown }) => {
      h.scope = scope;
      return `${name} view`;
    },
}));

vi.mock("@/shared/api/legacyDashboard", () => ({ listPods: vi.fn().mockResolvedValue([]) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: h.me }) }));
vi.mock("./journey/FunnelView", () => ({ FunnelView: h.view("funnel") }));
vi.mock("./journey/SourcingView", () => ({ SourcingView: h.view("sourcing") }));
vi.mock("./journey/AccountsView", () => ({ AccountsView: h.view("accounts") }));
vi.mock("./journey/ProspectingView", () => ({ ProspectingView: h.view("prospecting") }));
vi.mock("./journey/ActivityView", () => ({ ActivityView: h.view("activity") }));
vi.mock("./journey/DealsView", () => ({ DealsView: h.view("deals") }));
vi.mock("./quota/QuotaView", () => ({ QuotaView: () => <div>quota view</div> }));
vi.mock("./journey/MyNumbers", () => ({ MyNumbers: h.view("my numbers") }));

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

describe("AnalyticsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    h.me = { id: "me", role: "sales_head", flags: [], capabilities: [] };
  });

  it("applies a custom range only once both dates are in, and keeps it in the URL", async () => {
    renderAt("/sales-analytics/overview");
    await screen.findByText("funnel view");
    expect(h.scope).toMatchObject({ windowDays: 7, from: "", to: "" });

    await userEvent.click(screen.getByRole("button", { name: /Custom/ }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-10-01" } });
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-10-15" } });
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));

    await waitFor(() => expect(h.scope).toMatchObject({ from: "2026-10-01", to: "2026-10-15" }));
    expect(search).toContain("from=2026-10-01");
    expect(search).toContain("to=2026-10-15");
  });

  it("rejects a range that ends before it starts", async () => {
    renderAt("/sales-analytics/overview");
    await userEvent.click(screen.getByRole("button", { name: /Custom/ }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-10-15" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-10-01" } });

    expect(screen.getByRole("alert")).toHaveTextContent("The start date is after the end date.");
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
  });

  it("opens a manager on the quota view, with a tab for each stage", async () => {
    renderAt("/sales-analytics");
    expect(await screen.findByText("quota view")).toBeInTheDocument();
    for (const name of ["Quota", "Funnel", "Sourcing", "Accounts", "Prospecting", "Activity", "Deals"]) expect(screen.getByRole("link", { name })).toBeInTheDocument();
  });

  it("opens a reviewer on what's waiting on them, and they can still reach the funnel", async () => {
    h.me = { id: "me", role: "admin", flags: [], capabilities: ["review_sales_sourcing"] };
    renderAt("/sales-analytics");
    expect(await screen.findByText("sourcing view")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Funnel" }));
    expect(await screen.findByText("funnel view")).toBeInTheDocument();
  });

  it("shows a rep their own numbers and nothing of the team's, whatever the link says", async () => {
    h.me = { id: "me", role: "sdr", flags: [], capabilities: [] };
    renderAt("/sales-analytics/accounts");
    expect(await screen.findByText("my numbers view")).toBeInTheDocument();
    expect(screen.getByText("quota view")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "My numbers" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Funnel" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Reps/ })).not.toBeInTheDocument();
  });

  it("gives a rep the team's view when they've been given everyone's scorecards", async () => {
    h.me = { id: "me", role: "ae", flags: [], capabilities: ["view_team_scorecards"] };
    renderAt("/sales-analytics");
    expect(await screen.findByText("quota view")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Funnel" }));
    expect(await screen.findByText("funnel view")).toBeInTheDocument();
  });

  it("sends the old tab paths to their new homes, filters kept", async () => {
    renderAt("/sales-analytics/outreach-analysis?window=30");
    expect(await screen.findByText("activity view")).toBeInTheDocument();
    expect(path).toBe("/sales-analytics/activity");
    expect(search).toBe("?window=30");
  });

  it("keeps old links to forecast, attainment and funnel on the right Deals view", async () => {
    renderAt("/sales-analytics/funnel?window=30");
    expect(await screen.findByText("deals view")).toBeInTheDocument();
    expect(path).toBe("/sales-analytics/deals");
    expect(search).toBe("?window=30&view=conversion");
  });

  it("sends the retired incentive board to the team plan, whose points replaced it", async () => {
    renderAt("/sales-analytics/incentives");
    await waitFor(() => expect(path).toBe("/plan/team"));
    expect(screen.queryByRole("link", { name: "Incentives" })).not.toBeInTheDocument();
  });
});
