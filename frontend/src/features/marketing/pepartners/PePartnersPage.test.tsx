import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PePartnersPage } from "./PePartnersPage";

const api = vi.hoisted(() => ({ list: vi.fn(), log: vi.fn(), change: vi.fn(), create: vi.fn() }));
vi.mock("@/shared/api/generated/pe-partners/pe-partners", () => ({
  useListPePartners: () => ({ data: api.list(), isLoading: false, error: null }),
  useListPeTouches: () => ({ data: [{ id: "t1", partner_id: "p1", touched_on: "2026-10-01", by: { id: "u1", name: "Vinay" }, note: "Coffee", created_at: "2026-10-01T09:00:00" }], isLoading: false }),
  useLogPeTouch: () => ({ mutateAsync: api.log, isPending: false }),
  useChangePePartner: () => ({ mutateAsync: api.change, isPending: false }),
  useCreatePePartner: () => ({ mutateAsync: api.create, isPending: false }),
  getListPePartnersQueryKey: () => ["pe-partners"],
  getListPeTouchesQueryKey: (id: string) => ["pe-touches", id],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Vinay" }] }) }));

const row = (over = {}) => ({
  id: "p1", firm: "Vista Equity", name: "Jane Doe", account: null, status: "active", owner: null, notes: null, archived: false, touches: 0, last_touched_on: null, months_since: null, due: true,
  created_at: "2026-10-01T09:00:00", updated_at: "2026-10-01T09:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <PePartnersPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("PE operating partners", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([row(), row({ id: "p2", name: "Sam Roe", firm: "Thoma Bravo", touches: 2, last_touched_on: "2026-09-01", months_since: 2, due: true, owner: { id: "u1", name: "Vinay" } }), row({ id: "p3", name: "Ann Lee", firm: "KKR", touches: 1, last_touched_on: "2026-11-10", months_since: 0, due: false })]);
    api.log.mockReset().mockResolvedValue({});
  });

  it("shows who is due, never-touched and months since, with no owner guessed", () => {
    show();
    expect(screen.getByText("Jane Doe, Vista Equity")).toBeInTheDocument();
    expect(screen.getByText(/Never touched/)).toBeInTheDocument();
    expect(screen.getByText(/2 months ago/)).toBeInTheDocument();
    expect(screen.getAllByText(/Nobody owns it yet/).length).toBe(2);
    expect(screen.getAllByText("Due a touch").length).toBeGreaterThanOrEqual(2);
  });

  it("logs a touch for a partner and says nothing is sent", async () => {
    show();
    await userEvent.click(screen.getAllByRole("button", { name: "Log a touch" })[0]);
    expect(screen.getByText(/The CRM sends nothing/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/What happened/), "Intro call");
    await userEvent.click(screen.getByRole("button", { name: "Log the touch" }));
    expect(api.log).toHaveBeenCalledWith({ partnerId: "p1", data: expect.objectContaining({ note: "Intro call" }) });
  });

  it("opens the touch log of a partner", async () => {
    show();
    await userEvent.click(screen.getAllByRole("button", { name: "Touches" })[1]);
    expect(screen.getByText(/Vinay · Coffee/)).toBeInTheDocument();
  });
});
