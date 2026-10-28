import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StepRunner } from "@/features/myday/StepRunner";
import type { TaskItem } from "@/shared/api/generated/model";
import { setTaskStatus } from "@/shared/api/legacyWork";
import { toast, TooltipProvider } from "@/shared/ui";
import { TaskRow } from "./TaskRow";
import { useTaskActions, type TaskActions } from "./useTaskActions";
import type { TaskWork } from "./useTaskWork";

vi.mock("@/shared/api/legacyWork", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/legacyWork")>()),
  setTaskStatus: vi.fn().mockResolvedValue({}),
}));

const step = { sequence_id: "s1", sequence_name: "Q4 outbound", number: 2, total: 5, type: "linkedin", send_via: null, linkedin_category: null, email_mode: null };
const task = (patch: Partial<TaskItem>): TaskItem =>
  ({
    id: "t1", title: "Connect on LinkedIn", description: null, status: "open", priority: "medium", kind: "sequence", due_at: "2026-10-28T09:00:00Z",
    completed_at: null, created_at: "2026-10-27T09:00:00Z", updated_at: "2026-10-27T09:00:00Z", assignee: null, created_by: null, record: null,
    prospect: { id: "p1", name: "Ana Diaz", email: null, phone: null, linkedin_url: null, timezone: null, sequence_status: null, linkedin_status: null },
    step, comment_count: 0, recommended_action: null, can_manage: true, can_delete: false, ...patch,
  }) as TaskItem;

function wrap(children: ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>{children}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

function Runner({ due }: { due: TaskItem[] }) {
  const actions = useTaskActions();
  const work = { callTask: vi.fn(), touchTask: vi.fn() } as unknown as TaskWork;
  return <StepRunner due={due} work={work} actions={actions} onClose={() => undefined} />;
}

// The sequence moved on when the step closed; reopening the old task can't move it back, it only leaves a stray step.
describe("closed sequence steps", () => {
  beforeEach(() => vi.clearAllMocks());

  it("aren't offered for reopening", () => {
    wrap(<TaskRow task={task({ status: "completed", completed_at: "2026-10-28T10:00:00Z" })} now={new Date("2026-10-28T12:00:00Z")} actions={{} as TaskActions} onOpen={() => undefined} onCall={() => undefined} onTouch={() => undefined} />);

    expect(screen.queryByRole("button", { name: /Reopen/ })).not.toBeInTheDocument();
  });

  it("skipping one in work mode offers no undo", async () => {
    const success = vi.spyOn(toast, "success");
    wrap(<Runner due={[task({})]} />);

    await userEvent.click(screen.getByRole("button", { name: /Skip this step/ }));

    expect(setTaskStatus).toHaveBeenCalledWith("t1", "dismissed");
    expect(success).toHaveBeenCalled();
    expect(success.mock.lastCall?.[1]?.action).toBeUndefined();
  });
});
