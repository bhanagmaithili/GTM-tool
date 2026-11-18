import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PickupQueue } from "./PickupQueue";

const api = vi.hoisted(() => ({ list: vi.fn() }));
vi.mock("@/shared/api/generated/marketing/marketing", () => ({ useListMarketingAccounts: (params: unknown) => api.list(params) }));
vi.mock("./useRefreshMarketing", () => ({ useRefreshMarketing: () => vi.fn() }));

const loose = { id: "a1", name: "Loose Co", channel: "", channel_label: "Event: CS Summit", added_at: "2026-11-15T05:00:00Z", sdr: null, owner: null, assigned_at: null, first_touch_at: null, pickup: "unassigned", nudged: false, shared: false, won: false, deal: null };
const counts = { unassigned: 3, waiting: 1, overdue: 0 };
const show = (path: string, team?: { id: string; name: string }[]) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}><PickupQueue days={30} pickup={counts} windowHours={24} team={team as never} /></MemoryRouter>
    </QueryClientProvider>,
  );

describe("Hand-off list", () => {
  beforeEach(() => api.list.mockReturnValue({ isLoading: false, isError: false, data: [loose] }));

  it("opens on the leads with no SDR or owner when the notice's link says so, and counts them", () => {
    show("/marketing-dashboard?view=unassigned");
    expect(api.list).toHaveBeenCalledWith({ days: 30, pickup: "unassigned" });
    expect(screen.getByText("Loose Co")).toBeInTheDocument();
    expect(screen.getByText(/No SDR\/owner · 3/)).toBeInTheDocument();
  });

  it("opens on the first-touch queue otherwise", () => {
    show("/marketing-dashboard");
    expect(api.list).toHaveBeenCalledWith({ days: 30, missing: "touched" });
  });

  it("offers Assign SDR on an unassigned lead when it is given the team (admins and lead approvers), and not otherwise", () => {
    const view = show("/marketing-dashboard?view=unassigned", [{ id: "u1", name: "Sam SDR" }]);
    expect(screen.getByRole("button", { name: /Assign SDR/ })).toBeInTheDocument();
    view.unmount();
    show("/marketing-dashboard?view=unassigned");
    expect(screen.queryByRole("button", { name: /Assign SDR/ })).toBeNull();
  });
});
