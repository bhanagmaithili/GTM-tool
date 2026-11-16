import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { GetTaskQueueParams } from "@/shared/api/generated/model";
import { TasksPage } from "./TasksPage";

const queued = vi.fn();
const PERSON = "6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f";

vi.mock("@/shared/api/generated/tasks/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/tasks/tasks")>()),
  useGetTaskQueue: (params: GetTaskQueueParams) => {
    queued(params);
    return { isLoading: false, error: null, data: { items: [], counts: { open: 0, overdue: 0, today: 0, upcoming: 0, no_date: 0, done: 0 } } };
  },
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: PERSON, name: "Asha Rao", email: "a@x.co", role: "marketing" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", name: "Sam", role: "marketing", is_admin: false } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => [fallback, () => undefined] }));

describe("Tasks, Team view narrowed to one person", () => {
  it("asks the queue with the person's id as assignee and nothing the API would refuse", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/tasks?scope=team"]}>
          <TasksPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Assignee" }), PERSON);
    const last = queued.mock.calls[queued.mock.calls.length - 1]?.[0] as GetTaskQueueParams;
    expect(last).toMatchObject({ scope: "team", assignee: PERSON });
    for (const key of Object.keys(last)) expect(["scope", "status", "tz", "kind", "entity_type", "q", "assignee", "limit", "offset"]).toContain(key);
    expect(last.assignee).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("shows everyone, and never sends a name or email as the assignee, when a link carries one", () => {
    queued.mockClear();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/tasks?scope=team&assignee=asha@x.co"]}>
          <TasksPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    for (const [params] of queued.mock.calls) expect(params).not.toHaveProperty("assignee");
    expect(screen.getByRole("combobox", { name: "Assignee" })).toHaveValue("");
  });
});
