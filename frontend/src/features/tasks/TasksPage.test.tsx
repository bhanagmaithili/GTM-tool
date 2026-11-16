import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { GetTaskQueueParams } from "@/shared/api/generated/model";
import { TasksPage } from "./TasksPage";

const DONE = 900;
const queued = vi.fn();

vi.mock("@/shared/api/generated/tasks/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/tasks/tasks")>()),
  useGetTaskQueue: (params: GetTaskQueueParams) => {
    queued(params);
    const shown = Math.min(params.limit ?? 100, DONE);
    return {
      isLoading: false,
      error: null,
      data: {
        items: Array.from({ length: shown }, (_, index) => ({ id: `t${index}`, title: `Task ${index}`, status: "completed" })),
        counts: { open: 0, overdue: 0, today: 0, upcoming: 0, no_date: 0, done: DONE },
      },
    };
  },
}));
vi.mock("@/features/events/MyDeliverablesDue", () => ({ MyDeliverablesDue: () => null }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", name: "Sam", role: "sdr", is_admin: false } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => [fallback, () => undefined] }));
vi.mock("./TaskRow", () => ({ TaskRow: ({ task }: { task: { title: string } }) => <li>{task.title}</li> }));

describe("TasksPage, done tasks", () => {
  it("never asks the queue for more closed tasks than it sends at once", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/tasks?status=done"]}>
          <TasksPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    for (let click = 0; click < 8; click += 1) {
      const older = screen.queryByRole("button", { name: /Show older/ });
      if (!older) break;
      await userEvent.click(older);
    }

    // The queue answers 422 past 500, which would replace the whole list with an error.
    for (const [params] of queued.mock.calls) expect((params as GetTaskQueueParams).limit ?? 0).toBeLessThanOrEqual(500);
    expect(screen.getByText("Task 499")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Show older/ })).not.toBeInTheDocument();
    expect(screen.getByText(/latest 500/)).toBeInTheDocument();
  });
});
