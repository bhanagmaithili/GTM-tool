import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SalesAnalytics from "./SalesAnalytics";

const api = vi.hoisted(() => ({ salesDashboard: vi.fn() }));
vi.mock("../lib/api", () => ({
  analyticsApi: { salesDashboard: api.salesDashboard },
  performanceApi: { listReps: () => Promise.resolve([]), getPods: () => Promise.resolve([]) },
}));
vi.mock("../lib/cachedFetch", () => ({ getCachedUsers: () => Promise.resolve([]) }));
vi.mock("../lib/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "admin" } }) }));
vi.mock("./sales-analytics/PerformanceTabs", () => ({
  PERFORMANCE_TABS: [{ key: "risk", label: "Pipeline Health" }],
  PerformanceTabContent: () => <div>performance tab</div>,
}));

let currentSearch = "";
function LocationProbe() {
  currentSearch = useLocation().search;
  return null;
}

function renderPage(path = "/sales-analytics") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/sales-analytics" element={<><SalesAnalytics /><LocationProbe /></>} />
        <Route path="/sales-analytics/:tab" element={<><SalesAnalytics /><LocationProbe /></>} />
      </Routes>
    </MemoryRouter>,
  );
}

// [windowDays, reps, geos, from, to, ...]
const lastDashboardRange = () => {
  const call = api.salesDashboard.mock.calls[api.salesDashboard.mock.calls.length - 1];
  return { from: call[3], to: call[4] };
};

describe("Sales Analytics custom range", () => {
  beforeEach(() => {
    // Never resolves: these tests only look at what was requested.
    api.salesDashboard.mockReset().mockReturnValue(new Promise(() => {}));
    window.history.replaceState(null, "", "/");
  });

  it("applies the range only once both dates are picked, and keeps it in the URL", async () => {
    renderPage();
    await waitFor(() => expect(api.salesDashboard).toHaveBeenCalledTimes(1));
    const oneWeek = screen.getByRole("button", { name: "1W" });

    fireEvent.change(screen.getByLabelText("Custom range start"), { target: { value: "2026-10-01" } });
    // Half a range: no "from → now" request, and the preset still applies.
    expect(api.salesDashboard).toHaveBeenCalledTimes(1);
    expect(lastDashboardRange()).toEqual({ from: undefined, to: undefined });

    fireEvent.change(screen.getByLabelText("Custom range end"), { target: { value: "2026-10-15" } });
    await waitFor(() => expect(lastDashboardRange()).toEqual({ from: "2026-10-01", to: "2026-10-15" }));
    expect(oneWeek).toHaveStyle({ background: "#fff" });
    await waitFor(() => expect(currentSearch).toContain("from=2026-10-01"));
    expect(currentSearch).toContain("to=2026-10-15");
  });

  it("rejects an inverted range", async () => {
    renderPage();
    await waitFor(() => expect(api.salesDashboard).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText("Custom range start"), { target: { value: "2026-10-20" } });
    fireEvent.change(screen.getByLabelText("Custom range end"), { target: { value: "2026-10-05" } });
    expect(screen.getByRole("alert")).toHaveTextContent("The start date is after the end date.");
    expect(api.salesDashboard).toHaveBeenCalledTimes(1);
  });

  it("doesn't fetch the overview payload on a performance tab", async () => {
    renderPage("/sales-analytics/risk");
    expect(await screen.findByText("performance tab")).toBeInTheDocument();
    expect(api.salesDashboard).not.toHaveBeenCalled();
  });
});
