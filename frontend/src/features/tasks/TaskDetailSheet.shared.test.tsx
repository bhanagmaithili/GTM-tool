import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { TaskItem } from "@/shared/api/generated/model";
import { TaskDetailSheet } from "./TaskDetailSheet";
import type { TaskActions } from "./useTaskActions";

const SALES_TASK = {
  id: "t-sales", title: "Call Acme about renewal", description: "Type: task\nOwner (from the backlog): Someone\nSource: D1 7.2 item 3", status: "open", priority: "medium", kind: "manual",
  due_at: "2026-11-21T10:00:00Z", completed_at: null, created_at: "2026-11-18T10:00:00Z", updated_at: "2026-11-18T10:00:00Z", assignee: { id: "u1", name: "Asha" }, created_by: { id: "u2", name: "Bo" },
  record: null, program: null, channel: null, approver: null, done_when: null, recurrence: null, depends_on_id: null, approved_at: null, reply_signal_id: null, prospect: null, step: null,
  comment_count: 0, recommended_action: null, can_manage: true, can_delete: true, comments: [],
} as unknown as TaskItem;

vi.mock("@/shared/api/generated/tasks/tasks", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/tasks/tasks")>()),
  useGetTask: () => ({ isLoading: false, data: SALES_TASK, error: null, refetch: vi.fn() }),
}));

const draw = (extra: object = {}) => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TaskDetailSheet taskId="t-sales" team={[]} actions={{} as TaskActions} onClose={() => undefined} onCall={() => undefined} onTouch={() => undefined} {...extra} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return document.body.innerHTML.replace(/radix-[:\w-]+/g, "radix-id").replace(/Added [^<]*/g, "Added");
};

describe("TaskDetailSheet is unchanged for Sales, Tasks page and record tasks", () => {
  it("draws the same drawer as before when the Marketing props are not passed", () => {
    const html = draw();
    expect(screen.getByDisplayValue(/Source: D1 7.2 item 3/)).toBeInTheDocument(); // details shown exactly as stored
    expect(screen.queryByRole("region", { name: "Choose the theme" })).not.toBeInTheDocument();
    expect(html).toMatchSnapshot();
  });
});
