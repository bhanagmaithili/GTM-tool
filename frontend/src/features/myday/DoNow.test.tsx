import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { TaskItem } from "@/shared/api/generated/model";
import type { TaskActions } from "@/features/tasks/useTaskActions";
import { DoNow } from "./DoNow";
import { mergeDay } from "./dayItems";

vi.mock("@/features/tasks/TaskRow", () => ({ TaskRow: ({ task }: { task: { title: string } }) => <li>{task.title}</li> }));

const task = (index: number, over: Partial<TaskItem> = {}) => ({ id: `t${index}`, title: `Task ${index}`, due_at: "2026-11-02T10:00:00Z", ...over }) as TaskItem;

function show(tasks: TaskItem[]) {
  const nothing = () => undefined;
  render(
    <DoNow
      items={mergeDay([], tasks)}
      now={new Date("2026-11-02T12:00:00Z")}
      morningHour={9}
      canAct
      actions={{} as TaskActions}
      onOpenTask={nothing}
      onCallTask={nothing}
      onTouchTask={nothing}
      onCallFollowUp={nothing}
      onTouchFollowUp={nothing}
      onMoveFollowUp={nothing}
    />,
  );
}

describe("Do now", () => {
  it("shows the first 10, then the rest on a click", async () => {
    show(Array.from({ length: 13 }, (_, index) => task(index)));
    expect(screen.getAllByRole("listitem")).toHaveLength(10);
    await userEvent.click(screen.getByRole("button", { name: "Show 3 more" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(13);
    expect(screen.queryByRole("button", { name: /more/ })).not.toBeInTheDocument();
  });

  it("has no button at 10 or fewer", () => {
    show(Array.from({ length: 10 }, (_, index) => task(index)));
    expect(screen.getAllByRole("listitem")).toHaveLength(10);
    expect(screen.queryByRole("button", { name: /more/ })).not.toBeInTheDocument();
  });

  it("doesn't hide today's real work behind a batch of the migration's follow-ups", () => {
    const backlog = Array.from({ length: 12 }, (_, index) => task(index, { title: `Follow up ${index}`, recommended_action: "follow_up_personally", due_at: "2026-11-01T10:00:00Z" }));
    show([...backlog, task(99, { title: "Call step due today" })]);
    expect(screen.getAllByRole("listitem")[0]).toHaveTextContent("Call step due today");
  });
});
