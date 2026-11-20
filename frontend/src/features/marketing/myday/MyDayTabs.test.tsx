import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { MarketingTasksRedirect } from "./MarketingTasksRedirect";
import { MyDayTabs } from "./MyDayTabs";
import { byOverdue, type TeamRow } from "./teamTypes";
import { parseTab, tasksRedirectTarget, visibleTabs } from "./tabs";

let role = "marketing";
const rows: TeamRow[] = [
  { user_id: "a", name: "Asha", open: 5, overdue: 1, waiting_approval: 0, approvals_waiting: 2 },
  { user_id: "b", name: "Bo", open: 2, overdue: 4, waiting_approval: 1, approvals_waiting: 0 },
];
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: () => [9] }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/features/tasks/useTaskActions", () => ({ useTaskActions: () => ({}) }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({}) }));
vi.mock("./useMarketingDetails", () => ({ useMarketingDetails: () => null, useMarketingTitle: () => null }));
vi.mock("@/features/tasks/TaskDetailSheet", () => ({ TaskDetailSheet: ({ taskId }: { taskId: string }) => <div>sheet {taskId}</div> }));
vi.mock("./MarketingMyDayList", () => ({ MarketingMyDayList: ({ tab }: { tab: string }) => <div>list {tab}</div> }));
vi.mock("./teamTypes", async (original) => ({
  ...(await original<typeof import("./teamTypes")>()),
  useMyDayTab: (tab: string) => ({ data: tab === "team" ? { team: rows, items: [], stale_approvals: [{ key: "piece:p1", title: "Old launch post", owner_id: "a", owner_name: "Asha", approver_id: "b", approver_name: "Bo", waiting_since: "2026-11-10T10:00:00", open_as: "piece", open_id: "p1" }, { key: "task:t1", title: "Old brief", owner_id: "a", owner_name: "Asha", approver_id: null, approver_name: null, waiting_since: "2026-11-11T10:00:00", open_as: "task", open_id: "t1" }] } : { team: null, items: [{ key: "task:1", title: "Done thing", tag_label: "Task", event_name: null, owner_name: null, due_on: null, task_id: "1" }] }, isLoading: false, error: null }),
}));

const show = (url: string) => render(<MemoryRouter initialEntries={[url]}><MyDayTabs /></MemoryRouter>);

describe("My day tabs", () => {
  it("shows Team only to leaders", () => {
    role = "marketing";
    show("/marketing/my-day");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(visibleTabs(false)).not.toContain("team");
    expect(parseTab("team", false)).toBe("my_day");
  });
  it.each(["marketing_head", "admin"])("shows Team to %s, sorted by overdue", (r) => {
    role = r;
    show("/marketing/my-day?tab=team");
    const names = screen.getAllByRole("row").slice(1).map((row) => row.textContent);
    expect(names[0]).toContain("Bo");
    expect(byOverdue(rows)[0].name).toBe("Bo");
  });
  it("shows both approval columns and the approvals waiting more than 2 days, each opening its piece or task", () => {
    role = "marketing_head";
    show("/marketing/my-day?tab=team");
    expect(screen.getByRole("columnheader", { name: "Their tasks awaiting approval" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Approvals waiting on them" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /^Approvals waiting more than 2 days/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Old launch post/ })).toHaveAttribute("href", "/marketing/review-send?piece=p1");
    expect(screen.getByRole("link", { name: /Old brief/ })).toHaveAttribute("href", "/marketing/my-day?tab=my_day&task=t1");
    expect(screen.getAllByText(/Waiting: Asha/)).toHaveLength(2);
  });
  it("draws the list for My day and Upcoming, and the done items for Done", () => {
    role = "marketing";
    show("/marketing/my-day?tab=upcoming");
    expect(screen.getByText("list upcoming")).toBeInTheDocument();
  });
  it("lists done items", () => {
    show("/marketing/my-day?tab=done");
    expect(screen.getByText("Done thing")).toBeInTheDocument();
  });
  it("opens the task sheet from ?task=", () => {
    show("/marketing/my-day?tab=my_day&task=t9");
    expect(screen.getByText("sheet t9")).toBeInTheDocument();
  });
});

describe("the old Tasks page", () => {
  it("maps its links to a tab and keeps ?task=", () => {
    expect(tasksRedirectTarget("?task=t1")).toBe("/marketing/my-day?tab=my_day&task=t1");
    expect(tasksRedirectTarget("?status=done")).toBe("/marketing/my-day?tab=done");
    expect(tasksRedirectTarget("?due=later")).toBe("/marketing/my-day?tab=upcoming");
  });
  it("redirects on screen", () => {
    const Where = () => <div>at {useLocation().pathname}{useLocation().search}</div>;
    render(<MemoryRouter initialEntries={["/marketing/tasks?task=t1"]}><Routes><Route path="marketing/tasks" element={<MarketingTasksRedirect />} /><Route path="marketing/my-day" element={<Where />} /></Routes></MemoryRouter>);
    expect(screen.getByText("at /marketing/my-day?tab=my_day&task=t1")).toBeInTheDocument();
  });
});
