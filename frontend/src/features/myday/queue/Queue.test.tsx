import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MyDay, TaskItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { buildQueue } from "./buildQueue";
import type { RowContext } from "./kinds/shared";
import { Queue, SHOWN } from "./Queue";

vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => useState<T>(fallback) }));

const NOW = new Date("2026-11-02T15:00:00Z");

const day = (over: Partial<MyDay> = {}): MyDay =>
  ({
    catch_up: { tasks: 0, followups: 0, oldest: null },
    close_dates: [],
    counts: { overdue: 0, due_today: 0, meetings: 0, upcoming_week: 0 },
    date: "2026-11-02",
    deals: [],
    first_meetings: [],
    followups: [],
    inbox: [],
    meetings: [],
    new_leads: [],
    person: { id: "me", name: "Alex Rep" },
    replies: [],
    suggestions: [],
    tasks: [],
    to_close: [],
    to_link: [],
    ...over,
  }) as unknown as MyDay;

const task = (id: string, over: Partial<TaskItem> = {}): TaskItem =>
  ({ id, title: `Task ${id}`, status: "open", kind: "person", due_at: "2026-11-02T20:00:00Z", record: null, prospect: null, step: null, recommended_action: null, can_manage: true, can_delete: false, ...over }) as unknown as TaskItem;

const ctx = (over: Partial<RowContext> = {}): RowContext =>
  ({ now: NOW, canAct: true, morningHour: 9, actions: {}, channelLabel: (value: string | null | undefined) => (value ? "Workspace name" : ""), ...over }) as unknown as RowContext;

function show(items: ReturnType<typeof buildQueue>, context = ctx(), nowHoldsInk = false) {
  return render(
    <MemoryRouter>
      <TooltipProvider>
        <Queue items={items} ctx={context} tasksHref="/tasks" nowHoldsInk={nowHoldsInk} onHelp={() => {}} onMoved={() => {}} moved={false} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const tasks = (n: number) => Array.from({ length: n }, (_, i) => task(String(i)));
const rows = () => within(screen.getByRole("list", { name: /queue$/ })).getAllByRole("listitem");

describe("the queue", () => {
  it("shows the first 10, then the rest on a click", () => {
    show(buildQueue({ day: day({ tasks: tasks(SHOWN + 3) }) }, "ae", NOW));
    expect(rows()).toHaveLength(SHOWN);
    fireEvent.click(screen.getByRole("button", { name: "Show 3 more" }));
    expect(rows()).toHaveLength(SHOWN + 3);
  });

  it("has no button at 10 or fewer", () => {
    show(buildQueue({ day: day({ tasks: tasks(SHOWN) }) }, "ae", NOW));
    expect(screen.queryByRole("button", { name: /more$/ })).toBeNull();
  });

  it("counts each tab, hides the empty ones, and filters", () => {
    const reply = { activity_id: "r1", prospect: { id: "p1", name: "Jane Doe", phone: null, email: "j@example.test" }, subject: "Re", snippet: "", at: "2026-11-02T14:00:00Z", category: "question", summary: "Asks about residency", on_review_send: true };
    show(buildQueue({ day: day({ tasks: tasks(2), replies: [reply] as never }), review: { campaign: 0, deal: 0 } }, "ae", NOW));
    expect(screen.getByRole("radio", { name: "All 3" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Decide 1" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Do 2" })).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /^Approve/ })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Decide 1" }));
    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toHaveTextContent("Jane Doe replied");
  });

  it("gives the page's one ink button to the top row, unless the Now card holds it", () => {
    const items = buildQueue({ day: day({ tasks: tasks(4) }) }, "ae", NOW);
    const first = show(items);
    expect(first.container.querySelectorAll('button[data-variant="primary"]')).toHaveLength(1);
    expect(rows()[0].querySelector('button[data-variant="primary"]')).not.toBeNull();
    first.unmount();
    expect(show(items, ctx(), true).container.querySelectorAll('button[data-variant="primary"]')).toHaveLength(0);
  });

  it("shows a teammate's day with the buttons greyed and doing nothing, and links to the record", () => {
    const record = { type: "deal", id: "d1", name: "Globex" } as TaskItem["record"];
    const { container } = show(buildQueue({ day: day({ tasks: [task("1", { record })] }) }, "ae", NOW), ctx({ canAct: false }));
    expect(screen.getByRole("heading", { name: "Their queue" })).toBeInTheDocument();
    expect(within(rows()[0]).getByRole("link", { name: "Task 1" })).toHaveAttribute("href", "/deals/d1");
    // It's on the page to be seen, and out of reach of a click, the keyboard or a screen reader.
    expect(within(rows()[0]).getByText("Done").closest("[inert]")).not.toBeNull();
    expect(within(rows()[0]).queryByRole("button")).toBeNull();
    expect(container.querySelectorAll('button[data-variant="primary"]')).toHaveLength(0);
  });

  it("doesn't grey anything on your own day", () => {
    const { container } = show(buildQueue({ day: day({ tasks: tasks(2) }) }, "ae", NOW));
    expect(screen.getByRole("heading", { name: "Your queue" })).toBeInTheDocument();
    expect(container.querySelector("[inert]")).toBeNull();
  });

  it("keeps a group's names on the row and opens it to everyone in it", () => {
    const prospect = (id: string, phone: string | null) => ({ id, name: `Person ${id}`, phone, email: `p${id}@example.test`, linkedin_url: null });
    const followUps = ["1", "2", "3", "4", "5"].map((id, i) => task(id, { recommended_action: "follow_up_personally", title: `Follow up personally: Person ${id}`, prospect: prospect(id, i < 3 ? `+155500${id}` : null) as never }));
    show(buildQueue({ day: day({ tasks: followUps }) }, "ae", NOW));
    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toHaveTextContent("5 warm follow-ups from past replies");
    expect(rows()[0]).toHaveTextContent("Person 1 · Person 2 · Person 3 · +2");
    // Only those with a number can be dialled.
    expect(within(rows()[0]).getByRole("button", { name: "Call 3" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show 5 warm follow-ups from past replies" }));
    expect(rows()).toHaveLength(6);
  });

  it("names a group of new leads in the workspace's words, not the stored key", () => {
    const lead = (id: string) => ({ account: { id, name: `Account ${id}` }, channel: "linkedin_ads:Big Book", assigned_at: "2026-11-02T10:00:00Z", due_at: "2026-11-03T10:00:00Z", prospects: [] });
    show(buildQueue({ day: day({ new_leads: ["1", "2", "3", "4"].map(lead) as never }) }, "ae", NOW));
    expect(rows()[0]).toHaveTextContent("4 new leads · Workspace name");
    expect(rows()[0]).not.toHaveTextContent("linkedin_ads");
  });

  it("says so when nothing's waiting", () => {
    show([]);
    expect(screen.getByText(/Nothing's waiting on you/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All tasks" })).toHaveAttribute("href", "/tasks");
  });
});
