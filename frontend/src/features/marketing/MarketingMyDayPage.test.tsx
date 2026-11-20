import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MarketingMyDayPage } from "./MarketingMyDayPage";
import { chipText, openTarget } from "./myday/MyDayRow";
import type { MyDayAnswer, MyDayItem } from "./myday/types";

let role = "marketing";
const requested: unknown[][] = [];
const base = { owner_id: "u1", owner_name: "Harika", status: "open", event_name: null, task_id: null, source_kind: "task", source_id: "x", tag: "task", tag_label: "Task", open_as: "task" } as const;
const item = (over: Partial<MyDayItem>): MyDayItem => ({ ...base, key: `task:${over.title}`, title: "t", due_on: "2026-11-17", group: "today", open_id: "x", ...over }) as MyDayItem;
const answer: MyDayAnswer = {
  tab: "my_day",
  today: "2026-11-17",
  counts: { overdue: 1, today: 2, this_week: 1, later: 0, no_date: 1, to_approve: 3, open: 5 },
  tags: [
    { tag: "london_event", label: "London event", n: 1 },
    { tag: "review", label: "Review", n: 1 },
    { tag: "task", label: "Task", n: 2 },
  ],
  items: [
    item({ title: "Old task", group: "overdue", due_on: "2026-11-10", open_id: "t0" }),
    item({ title: "Book the booth", tag: "london_event", tag_label: "London event", event_name: "SaaStr London", open_as: "event", open_id: "ev1", source_kind: "event_item" }),
    item({ title: "Review the blog", tag: "review", tag_label: "Review", open_as: "piece", open_id: "p1", source_kind: "piece" }),
    item({ title: "Fri task", group: "this_week", due_on: "2026-11-20", open_id: "t3" }),
    item({ title: "Someday task", group: "no_date", due_on: null, open_id: "t4" }),
  ],
  team: null,
  stale_approvals: null,
};
vi.mock("@/shared/api/http", () => ({
  apiFetch: vi.fn(async (url: string) => {
    requested.push([url]);
    const tag = new URL(url, "http://x").searchParams.get("tag");
    return tag ? { ...answer, items: answer.items.filter((i) => i.tag === tag) } : answer;
  }),
}));
vi.mock("@/shared/api/generated/my-day/my-day", () => ({ useGetPickup: () => ({ data: { waiting: 4, overdue: 1 }, isLoading: false }) }));
vi.mock("@/shared/api/generated/tasks/tasks", () => ({
  useGetTaskQueue: () => ({ data: { items: [], counts: { needs_approval: 3 } }, isLoading: false }),
  useGetApprovalSettings: () => ({ data: { default_approver: { id: "r", name: "Raghav" }, chosen: false }, refetch: vi.fn() }),
  usePutApprovalSettings: () => ({ mutateAsync: vi.fn() }),
}));
vi.mock("./ReviewLoadCard", () => ({ ReviewLoadCard: () => <div>Review load card</div> }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "r", name: "Raghav" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role } }) }));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <MarketingMyDayPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

describe("MarketingMyDayPage", () => {
  beforeEach(() => {
    role = "marketing";
    requested.length = 0;
  });

  it("shows one list grouped by time, the open tile from the same response and the review load card", async () => {
    renderPage();
    expect(await screen.findByText("Old task")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^Overdue/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^Today/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^This week/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Later/ })).not.toBeInTheDocument(); // empty groups do not show
    expect(screen.getByText("Your open tasks").nextSibling).toHaveTextContent("5");
    expect(screen.getByRole("heading", { name: /^No date/ })).toBeInTheDocument();
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");
    expect(headings[headings.length - 1]).toMatch(/^No date/); // the No date group is last
    expect(screen.getByText("Someday task")).toBeInTheDocument();
    expect(screen.getByText("Waiting for your approval").nextSibling).toHaveTextContent("3");
    expect(screen.getByText("Review load card")).toBeInTheDocument();
    expect(screen.queryByText("Event deliverables due")).not.toBeInTheDocument();
    expect(screen.queryByText("Needs your attention")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Default approver")).not.toBeInTheDocument(); // admins only
  });

  it("puts the event name on the London event chip and opens each row where it belongs", async () => {
    renderPage();
    expect(await screen.findByText("London event · SaaStr London")).toBeInTheDocument();
    expect(screen.getByText("Book the booth").closest("a")).toHaveAttribute("href", "/events/ev1");
    expect(screen.getByText("Review the blog").closest("a")).toHaveAttribute("href", "/marketing/review-send?piece=p1");
    expect(screen.getByText("Old task").closest("a")).toHaveAttribute("href", "/marketing/my-day?tab=my_day&task=t0");
  });

  it("narrows the list with a tag chip and asks the server for that tag", async () => {
    renderPage();
    await screen.findByText("Old task");
    fireEvent.click(screen.getByRole("button", { name: /^Review 1$/ }));
    expect(await screen.findByText("Review the blog")).toBeInTheDocument();
    expect(screen.queryByText("Old task")).not.toBeInTheDocument();
    expect(requested.some(([url]) => String(url).includes("tag=review"))).toBe(true);
  });

  it("offers an admin the default approver", async () => {
    role = "admin";
    renderPage();
    expect(await screen.findByLabelText("Default approver")).toBeInTheDocument();
  });
});

describe("row helpers", () => {
  it("routes findings to their task when there is one", () => {
    expect(openTarget(item({ open_as: "finding", open_id: "f1", task_id: "t9" }))).toBe("/marketing/my-day?tab=my_day&task=t9");
    expect(openTarget(item({ open_as: "finding", open_id: "f1" }))).toBe("/marketing/control/overview");
    expect(chipText(item({ tag: "measure", tag_label: "Measure" }))).toBe("Measure");
  });
});
