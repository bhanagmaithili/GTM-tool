import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MyDay, TaskItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { buildQueue } from "./buildQueue";
import { groupQueue, type QueueEntry } from "./group";
import type { RowContext } from "./kinds/shared";
import { Queue } from "./Queue";
import type { QueueItem } from "./types";

vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => useState<T>(fallback) }));

const NOW = new Date(2026, 10, 2, 15, 0);
const TOMORROW_MORNING = new Date(2026, 10, 3, 9, 0);
const DUE = "2026-11-02T20:00:00Z";

const day = (tasks: TaskItem[]): MyDay =>
  ({ catch_up: { tasks: 0, followups: 0, oldest: null }, close_dates: [], counts: { overdue: 0, due_today: 0, meetings: 0, upcoming_week: 0 }, date: "2026-11-02", deals: [], first_meetings: [], followups: [], inbox: [], meetings: [], new_leads: [], person: { id: "me", name: "Alex Rep" }, replies: [], suggestions: [], tasks, to_close: [], to_link: [] }) as unknown as MyDay;

const person = (id: string) => ({ id, name: `Person ${id}`, phone: `+1555010${id}`, email: `p${id}@example.test`, linkedin_url: null, sequence_status: null, linkedin_status: null, timezone: null });
const task = (id: string, over: Partial<TaskItem> = {}): TaskItem =>
  ({ id, title: `Task ${id}`, status: "open", kind: "person", due_at: DUE, record: null, prospect: person(id), step: null, recommended_action: null, can_manage: true, can_delete: false, ...over }) as unknown as TaskItem;
const call = (id: string) => task(id, { kind: "sequence", step: { type: "call", sequence_id: `s${id}`, sequence_name: "Inbound", number: 1, total: 3 } } as never);
const warm = (id: string) => task(id, { recommended_action: "follow_up_personally" });

const sourceOf = (entry: QueueEntry) => (entry.type === "item" && (entry.item.kind === "task" || entry.item.kind === "step") ? entry.item.source : null);
const items = (tasks: TaskItem[]): QueueItem[] => buildQueue({ day: day(tasks) }, "sdr", NOW);
const context = (): RowContext =>
  ({ now: NOW, canAct: true, morningHour: 9, actions: { reschedule: vi.fn(), complete: vi.fn() }, channelLabel: () => "", call: vi.fn(), touch: vi.fn(), moveFollowUp: vi.fn(), snoozeAll: vi.fn() }) as unknown as RowContext;

function Page({ list, upNext, ctx, nowHoldsInk }: { list: QueueItem[]; upNext?: QueueEntry | null; ctx: RowContext; nowHoldsInk: boolean }) {
  const [moved, setMoved] = useState(false);
  return <Queue items={list} upNext={upNext} ctx={ctx} tasksHref="/tasks" nowHoldsInk={nowHoldsInk} onHelp={() => {}} onMoved={() => setMoved(true)} moved={moved} />;
}

function show(list: QueueItem[], { upNext, nowHoldsInk = true }: { upNext?: QueueEntry | null; nowHoldsInk?: boolean } = {}) {
  const ctx = context();
  const { container } = render(
    <MemoryRouter>
      <TooltipProvider>
        <Page list={list} upNext={upNext} ctx={ctx} nowHoldsInk={nowHoldsInk} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return { ctx, container };
}

// jsdom doesn't scroll.
Element.prototype.scrollIntoView = () => {};

const press = (key: string) => fireEvent.keyDown(window, { key });
const highlighted = (container: HTMLElement) => container.querySelector("li:has(.bg-accent)")?.getAttribute("aria-label") ?? null;

function expectNothingHappened(ctx: RowContext) {
  expect(ctx.actions.reschedule).not.toHaveBeenCalled();
  expect(ctx.actions.complete).not.toHaveBeenCalled();
  expect(ctx.call).not.toHaveBeenCalled();
  expect(ctx.touch).not.toHaveBeenCalled();
  expect(ctx.snoozeAll).not.toHaveBeenCalled();
}

describe("with nothing that looks selected", () => {
  it.each([
    ["s", call],
    ["d", task],
    ["c", call],
    ["e", call],
  ])("%s does nothing to the row at the top of the list", (key, row) => {
    const { ctx, container } = show(items([row("1"), row("2")]));
    expect(highlighted(container)).toBeNull();
    press(key);
    expectNothingHappened(ctx);
  });

  it("Enter does nothing either", () => {
    const { ctx } = show(items([task("1")]));
    press("Enter");
    expectNothingHappened(ctx);
  });
});

describe("while Up next holds the page's main button", () => {
  const rows = (tasks: TaskItem[]) => {
    const list = items(tasks);
    const [upNext, ...rest] = groupQueue(list);
    const lifted = new Set(upNext.type === "group" ? upNext.items.map((item) => item.id) : [upNext.item.id]);
    return { upNext, rest, list: list.filter((item) => !lifted.has(item.id)) };
  };

  it("s moves Up next, not the row at the top of the list", () => {
    const { upNext, list } = rows([call("1"), call("2")]);
    const { ctx } = show(list, { upNext });
    press("s");
    expect(ctx.actions.reschedule).toHaveBeenCalledTimes(1);
    expect(ctx.actions.reschedule).toHaveBeenCalledWith(sourceOf(upNext)?.id, TOMORROW_MORNING, DUE);
  });

  it("d acts on Up next too", () => {
    const { upNext, list } = rows([task("1"), task("2")]);
    const { ctx } = show(list, { upNext });
    press("d");
    expect(ctx.actions.complete).toHaveBeenCalledWith(sourceOf(upNext)?.id);
  });

  it("c and e act on Up next too", () => {
    const { upNext, list } = rows([call("3"), call("4")]);
    const { ctx } = show(list, { upNext });
    const prospect = sourceOf(upNext)?.prospect?.id;
    press("c");
    expect(ctx.call).toHaveBeenCalledWith(expect.objectContaining({ prospectId: prospect }));
    press("e");
    expect(ctx.touch).toHaveBeenCalledWith("email", expect.objectContaining({ id: prospect }));
  });

  it("s moves a whole group when that group is Up next", () => {
    const { upNext, list } = rows(["1", "2", "3", "4"].map(warm));
    const { ctx } = show(list, { upNext });
    press("s");
    expect(ctx.snoozeAll).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({ id: "4" })]), TOMORROW_MORNING);
  });

  it("the first j highlights the first row of the list, and the keys then act on that row", () => {
    const { upNext, list } = rows([call("1"), call("2"), call("3")]);
    const { ctx, container } = show(list, { upNext });
    press("j");
    const first = within(container).getAllByRole("listitem")[0].getAttribute("aria-label");
    expect(highlighted(container)).toBe(first);
    press("s");
    expect(ctx.actions.reschedule).toHaveBeenCalledTimes(1);
    const movedId = vi.mocked(ctx.actions.reschedule).mock.calls[0][0];
    expect(movedId).not.toBe(sourceOf(upNext)?.id);
    expect(first).toContain(`Person ${movedId}`);
  });
});

describe("when the list's own row is highlighted", () => {
  it("acts on that row", () => {
    const { ctx, container } = show(items([call("1")]), { nowHoldsInk: false });
    expect(highlighted(container)).not.toBeNull();
    expect(screen.getByRole("listitem")).toBeInTheDocument();
    press("s");
    expect(ctx.actions.reschedule).toHaveBeenCalledWith("1", TOMORROW_MORNING, DUE);
  });
});
