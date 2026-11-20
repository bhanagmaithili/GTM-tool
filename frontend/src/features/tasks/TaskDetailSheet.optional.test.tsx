import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TaskDetailSheet } from "./TaskDetailSheet";
import type { TaskActions } from "./useTaskActions";

const TASK = {
  id: "t1", title: "Name the customer", description: "Type: task\nOwner (from the backlog): Asha\nSource: D1 7.2 item 3\nFour facts exist.", status: "open", priority: "medium", kind: "task",
  due_at: null, created_at: "2026-11-17T10:00:00Z", created_by: null, assignee: null, record: null, step: null, comments: [], can_manage: true, can_delete: false,
};
vi.mock("@/shared/api/generated/tasks/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/tasks/tasks")>()),
  useGetTask: () => ({ isLoading: false, data: TASK, error: null, refetch: vi.fn() }),
}));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => [fallback, () => undefined] }));

const show = (extra: Partial<React.ComponentProps<typeof TaskDetailSheet>> = {}) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TaskDetailSheet taskId="t1" team={[]} actions={{} as TaskActions} onClose={() => undefined} onCall={() => undefined} onTouch={() => undefined} {...extra} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("TaskDetailSheet optional Marketing props", () => {
  it("without the optional props it renders exactly as before: the stored Details text and no extra block", () => {
    show();
    expect(screen.getByLabelText("Details")).toHaveValue(TASK.description);
    expect(screen.queryByLabelText("Your decision")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Mark done/ })).toBeInTheDocument();
  });

  it("with the Marketing props it shows the extra block and the plain Details text", () => {
    show({ extraBlocks: () => <section aria-label="Your decision">block</section>, detailsText: () => "Four facts exist." });
    expect(screen.getByLabelText("Your decision")).toBeInTheDocument();
    expect(screen.getByLabelText("Details")).toHaveValue("Four facts exist.");
  });
});
