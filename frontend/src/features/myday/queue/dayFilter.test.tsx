import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MyDay, TaskItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { buildQueue } from "./buildQueue";
import type { DayFilter } from "./dayFilter";
import type { RowContext } from "./kinds/shared";
import { Queue } from "./Queue";
import type { QueueItem } from "./types";

vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => useState<T>(fallback) }));

const NOW = new Date("2026-11-02T15:00:00Z");
const day = (tasks: TaskItem[]): MyDay =>
  ({ catch_up: { tasks: 0, followups: 0, oldest: null }, close_dates: [], counts: { overdue: 0, due_today: 0, meetings: 0, upcoming_week: 0 }, date: "2026-11-02", deals: [], first_meetings: [], followups: [], inbox: [], meetings: [], new_leads: [], person: { id: "me", name: "Alex Rep" }, replies: [], suggestions: [], tasks, to_close: [], to_link: [] }) as unknown as MyDay;
const task = (id: string, due: string): TaskItem =>
  ({ id, title: `Task ${id}`, status: "open", kind: "person", due_at: due, record: null, prospect: null, step: null, recommended_action: null, can_manage: true, can_delete: false }) as unknown as TaskItem;
const ctx = { now: NOW, canAct: true, morningHour: 9, actions: {}, channelLabel: () => "" } as unknown as RowContext;

// Two overdue, one later today, and three campaign steps plus one deal draft to approve.
const items = buildQueue({ day: day([task("late1", "2026-11-02T09:00:00Z"), task("late2", "2026-11-01T09:00:00Z"), task("later", "2026-11-02T20:00:00Z")]), review: { campaign: 3, deal: 1 } }, "ae", NOW);

function show(filter: DayFilter | null, listed: QueueItem[] = items) {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  render(
    <MemoryRouter>
      <TooltipProvider>
        <Queue items={listed} everything={items} ctx={ctx} tasksHref="/tasks" nowHoldsInk={false} asked={filter ? { filter, at: 1 } : null} onHelp={() => {}} onMoved={() => {}} moved={false} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return scroll;
}
const rows = () => within(screen.getByRole("list", { name: /queue$/ })).getAllByRole("listitem");

describe("the header's counts filter the queue", () => {
  it("shows only the overdue work and brings the queue into view", () => {
    const scroll = show("overdue");
    expect(scroll).toHaveBeenCalled();
    expect(rows().map((row) => row.textContent)).toEqual([expect.stringContaining("Task late"), expect.stringContaining("Task late")]);
    // Clearing it shows everything again.
    fireEvent.click(screen.getByRole("button", { name: /Showing only overdue/ }));
    expect(rows()).toHaveLength(5);
  });

  it("shows only what's due later today", () => {
    show("today");
    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toHaveTextContent("Task later");
  });

  it("shows only the campaign steps and deal drafts to approve", () => {
    show("approve");
    expect(rows()).toHaveLength(2);
    expect(screen.queryByText(/Task /)).toBeNull();
  });

  it("includes the row the Now card is showing, so the list matches the count", () => {
    show("overdue", items.filter((item) => item.id !== "task:late1"));
    expect(rows()).toHaveLength(2);
  });

  it("says so when there's nothing of that kind, instead of falling back to everything", () => {
    render(
      <MemoryRouter>
        <TooltipProvider>
          <Queue items={[]} everything={[]} ctx={ctx} tasksHref="/tasks" nowHoldsInk={false} asked={{ filter: "approve", at: 1 }} onHelp={() => {}} onMoved={() => {}} moved={false} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.getByText(/Nothing to approve here/)).toBeInTheDocument();
  });
});
