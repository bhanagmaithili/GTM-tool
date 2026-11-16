import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NeedsAttentionCard } from "./NeedsAttentionCard";
import { MarketingMyDayPage } from "./MarketingMyDayPage";

let role = "marketing_head";
let attention: { data?: unknown; isLoading?: boolean; error?: unknown } = {};
const person = (name: string) => ({ id: name, name });
const base = { owner: person("Asha"), approver: null, due_at: null, waiting_since: null, motion_name: null };
const data = {
  count: 3,
  control_panel: true,
  items: [
    { ...base, task_id: "t1", title: "Publish the Encore blog", reason: "overdue", reason_label: "Past its due date", days: 4, motion_key: "be-found", motion_name: "Be found" },
    { ...base, task_id: "t2", title: "Webinar deck", reason: "approval", reason_label: "Waiting for approval", days: 3, motion_key: "be-found", approver: person("Raghav") },
    { ...base, task_id: "t3", title: "Loose task", reason: "overdue", reason_label: "Past its due date", days: 0, motion_key: null },
  ],
};
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({ useMarketingAttention: () => attention }));
vi.mock("@/shared/api/generated/my-day/my-day", () => ({ useGetPickup: () => ({ data: { waiting: 4, overdue: 1 }, isLoading: false }) }));
vi.mock("@/shared/api/generated/tasks/tasks", () => ({
  useGetTaskQueue: () => ({ data: { items: [], counts: { needs_approval: 0 } }, isLoading: false }),
  useGetApprovalSettings: () => ({ data: { default_approver: null, chosen: false }, refetch: vi.fn() }),
  usePutApprovalSettings: () => ({ mutateAsync: vi.fn() }),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
// The review load card has its own test; here it is left out so this page needs no query client.
vi.mock("./ReviewLoadCard", () => ({ ReviewLoadCard: () => null }));
vi.mock("@/features/events/MyDeliverablesDue", () => ({ MyDeliverablesDue: () => null }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role } }) }));

beforeEach(() => {
  role = "marketing_head";
  attention = { data };
});

describe("NeedsAttentionCard", () => {
  it("shows the count and links each item to its Control panel motion or its task", () => {
    render(<MemoryRouter><NeedsAttentionCard /></MemoryRouter>);
    expect(screen.getByRole("heading", { name: /Needs your attention/ })).toHaveTextContent("3");
    expect(screen.getByRole("link", { name: /Publish the Encore blog/ })).toHaveAttribute("href", "/marketing/control/be-found");
    expect(screen.getByRole("link", { name: /Webinar deck/ })).toHaveAttribute("href", "/marketing/my-day?tab=my_day&task=t2");
    expect(screen.getByRole("link", { name: /Loose task/ })).toHaveAttribute("href", "/marketing/my-day?tab=my_day&task=t3");
    expect(screen.getByText("Waiting 3 days")).toBeInTheDocument();
    expect(screen.getByText("Overdue today")).toBeInTheDocument();
  });

  it("links to the task when the viewer cannot open the Control panel", () => {
    attention = { data: { ...data, control_panel: false } };
    render(<MemoryRouter><NeedsAttentionCard /></MemoryRouter>);
    expect(screen.getByRole("link", { name: /Publish the Encore blog/ })).toHaveAttribute("href", "/marketing/my-day?tab=my_day&task=t1");
  });

  it("says so when nothing needs attention, and stays out of the way on an error", () => {
    attention = { data: { count: 0, items: [], control_panel: true } };
    const { unmount } = render(<MemoryRouter><NeedsAttentionCard /></MemoryRouter>);
    expect(screen.getByText(/Nothing is overdue/)).toBeInTheDocument();
    unmount();
    attention = { error: new Error("403") };
    const { container } = render(<MemoryRouter><NeedsAttentionCard /></MemoryRouter>);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("My day placement", () => {
  it.each([["marketing_head", true], ["admin", true], ["marketing", false], ["finance", false]])("%s sees the card: %s", (who, shown) => {
    role = who;
    render(<MemoryRouter><MarketingMyDayPage /></MemoryRouter>);
    expect(!!screen.queryByRole("heading", { name: /Needs your attention/ })).toBe(shown);
  });
});
