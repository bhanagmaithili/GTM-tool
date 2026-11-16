import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { MarketingMyDayPage } from "./MarketingMyDayPage";

let role = "marketing";
const open = Array.from({ length: 7 }, (_, i) => ({ id: `t${i}`, title: `Task ${i}`, due_at: null, program: null }));
vi.mock("@/shared/api/generated/my-day/my-day", () => ({ useGetPickup: () => ({ data: { waiting: 4, overdue: 1 }, isLoading: false }) }));
vi.mock("@/shared/api/generated/tasks/tasks", () => ({
  useGetTaskQueue: (params: { scope: string; status: string }) => ({ data: params.scope === "approving" ? { items: [], counts: { needs_approval: 3 } } : { items: open, counts: {} }, isLoading: false }),
  useGetApprovalSettings: () => ({ data: { default_approver: { id: "r", name: "Raghav" }, chosen: false }, refetch: vi.fn() }),
  usePutApprovalSettings: () => ({ mutateAsync: vi.fn() }),
}));
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({ useMarketingAttention: () => ({ data: { count: 0, items: [], control_panel: true }, isLoading: false }) }));
vi.mock("./ReviewLoadCard", () => ({ ReviewLoadCard: () => <div>Review load card</div> }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "r", name: "Raghav" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role } }) }));
// The Events deliverables list has its own tests; here it is left out so this page needs no query client.
// The review load card has its own test; here it is left out so this page needs no query client.
vi.mock("./ReviewLoadCard", () => ({ ReviewLoadCard: () => null }));
vi.mock("@/features/events/MyDeliverablesDue", () => ({ MyDeliverablesDue: () => null }));

describe("MarketingMyDayPage", () => {
  it("counts what waits for your approval and lists only your next five tasks", () => {
    role = "marketing";
    render(<MemoryRouter><MarketingMyDayPage /></MemoryRouter>);
    expect(screen.getByText("Waiting for your approval").nextSibling).toHaveTextContent("3");
    expect(screen.getAllByText(/^Task \d$/)).toHaveLength(5);
    expect(screen.getByText("Review load card")).toBeInTheDocument();
    expect(screen.queryByLabelText("Default approver")).not.toBeInTheDocument(); // admins only
  });

  it("offers an admin the default approver", () => {
    role = "admin";
    render(<MemoryRouter><MarketingMyDayPage /></MemoryRouter>);
    expect(screen.getByLabelText("Default approver")).toBeInTheDocument();
  });
});
