import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { MyDayTabs } from "./MyDayTabs";

const TASK = {
  id: "theme-task", title: "Newsletter: Give the theme", description: null, status: "open", priority: "medium", kind: "manual", due_at: null, completed_at: null, created_at: "2026-11-16T10:00:00Z", updated_at: "2026-11-16T10:00:00Z",
  assignee: { id: "u1", name: "Harika" }, created_by: null, record: null, program: null, channel: "Newsletter", approver: null, done_when: null, recurrence: null, depends_on_id: null, approved_at: null, reply_signal_id: null,
  prospect: null, step: null, comment_count: 0, recommended_action: null, can_manage: true, can_delete: false, comments: [],
};
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role: "marketing" } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: () => [9] }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/features/tasks/useTaskActions", async (original) => ({ ...(await original<typeof import("@/features/tasks/useTaskActions")>()), useTaskActions: () => ({}) }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({}) }));
vi.mock("./MarketingMyDayList", () => ({ MarketingMyDayList: () => <div>the list, which does not hold this task</div> }));
vi.mock("@/shared/api/generated/tasks/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/tasks/tasks")>()),
  useGetTask: (id: string) => ({ isLoading: false, data: id === "theme-task" ? TASK : undefined, error: null, refetch: vi.fn() }),
}));
vi.mock("@/shared/api/generated/content/content", () => ({
  useGetThemeTask: () => ({ data: { applies: true, task_open: true, run_id: "run-1", sequence_name: "Newsletter", channel_name: "Newsletter", period_start: "2026-11-16", current_theme: null, can_act: true, has_agent: true, start_blocked: null, backlog_path: "", ideas: [{ id: "i1", title: "Encore recap", why: null, rank: 1 }] }, refetch: vi.fn() }),
  useThemeAndStart: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useSkipPeriod: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

function Where() {
  const location = useLocation();
  return <output aria-label="url">{location.pathname + location.search}</output>;
}

const land = (url: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[url]}>
        <MyDayTabs />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("Take action lands on the task's own drawer", () => {
  it.each(["my_day", "upcoming", "done", "no_date"])("opens the drawer with the theme block on first load from ?task= in the %s tab, even though the list does not hold the task", async (tab) => {
    land(`/marketing/my-day?tab=${tab}&task=theme-task`);
    expect(await screen.findByRole("region", { name: "Choose the theme" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Use this theme and start the draft" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("radio", { name: /Up next 1: Encore recap/ })).toHaveFocus());
  });

  it("opens from the exact link Take action builds, and closing the drawer removes ?task= from the URL", async () => {
    land("/marketing/my-day?task=theme-task");
    expect(await screen.findByRole("region", { name: "Choose the theme" })).toBeInTheDocument();
    expect(screen.getByLabelText("url")).toHaveTextContent("/marketing/my-day?task=theme-task");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.getByLabelText("url")).not.toHaveTextContent("task="));
  });
});
