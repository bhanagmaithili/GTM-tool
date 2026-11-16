import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MyDeliverables } from "@/shared/api/generated/model";
import { localDay } from "./localDay";
import { MyDeliverablesDue } from "./MyDeliverablesDue";

const state = vi.hoisted(() => ({ result: { data: undefined, isLoading: false, error: null } as { data?: unknown; isLoading: boolean; error: unknown }, params: vi.fn() }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useMyEventDeliverables: (params: unknown) => {
    state.params(params);
    return state.result;
  },
}));

const row = (over: Record<string, unknown>) => ({ kind: "item", id: "i0", title: "x", due: "2026-11-16", bucket: "due_today", event_id: "e1", event_name: "London Summit", task_id: null, item_id: null, ...over });
const FULL: MyDeliverables = {
  workspace: "marketing",
  today: "2026-11-16",
  overdue: [row({ id: "a", title: "Artwork", due: "2026-11-10", bucket: "overdue", kind: "task" })],
  due_today: [row({ id: "b", title: "Screen content" }), row({ id: "c", title: "Pass list", event_id: "e2", event_name: "Paris Expo" })],
  next_14_days: [row({ id: "d", title: "Visa", due: "2026-11-25", bucket: "next_14_days" })],
} as MyDeliverables;
const show = (node: React.ReactNode) => render(<MemoryRouter>{node}</MemoryRouter>);
beforeEach(() => {
  state.result = { data: FULL, isLoading: false, error: null };
  state.params.mockClear();
});

describe("Event deliverables due", () => {
  it("shows the buckets in order, grouped by event, each row linking to the event page", () => {
    show(<MyDeliverablesDue workspace="marketing" />);
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings).toEqual(["Overdue (1)", "Due today (2)", "Next 14 days (1)"]);
    const today = screen.getByRole("region", { name: "Due today" });
    expect(within(today).getByRole("link", { name: "Paris Expo" })).toHaveAttribute("href", "/events/e2");
    expect(within(today).getByRole("link", { name: /Screen content/ })).toHaveAttribute("href", "/events/e1");
    expect(screen.getByRole("link", { name: /Artwork/ })).toHaveAttribute("href", "/events/e1");
  });

  it("asks for the person's own day and workspace", () => {
    show(<MyDeliverablesDue workspace="marketing" />);
    expect(state.params).toHaveBeenCalledWith({ today: localDay(), workspace: "marketing" });
    expect(localDay(new Date(2026, 0, 5))).toBe("2026-01-05");
  });

  it("renders nothing when nothing is due, or a plain line when asked to show empty", () => {
    state.result = { data: { ...FULL, overdue: [], due_today: [], next_14_days: [] }, isLoading: false, error: null };
    const { container } = show(<MyDeliverablesDue workspace="sales" />);
    expect(container).toBeEmptyDOMElement();
    show(<MyDeliverablesDue workspace="sales" showEmpty />);
    expect(screen.getByText(/Nothing is due for you/)).toBeInTheDocument();
  });

  it("stays out of the way when the list fails to load", () => {
    state.result = { data: undefined, isLoading: false, error: new Error("boom") };
    const { container } = show(<MyDeliverablesDue workspace="sales" />);
    expect(container).toBeEmptyDOMElement();
  });
});
