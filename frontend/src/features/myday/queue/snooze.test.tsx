import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { MyDay, TaskItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { buildQueue } from "./buildQueue";
import type { RowContext } from "./kinds/shared";
import { Queue } from "./Queue";

vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(_key: string, fallback: T) => useState<T>(fallback) }));

const NOW = new Date(2026, 10, 2, 15, 0);
const TOMORROW_MORNING = new Date(2026, 10, 3, 9, 0);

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

const person = (id: string, phone: string | null = "+15550100") => ({ id, name: `Person ${id}`, phone, email: `p${id}@example.test`, linkedin_url: null, sequence_status: null, linkedin_status: null });
const task = (id: string, over: Partial<TaskItem> = {}): TaskItem =>
  ({ id, title: `Task ${id}`, status: "open", kind: "person", due_at: "2026-11-02T20:00:00Z", record: null, prospect: null, step: null, recommended_action: null, can_manage: true, can_delete: false, ...over }) as unknown as TaskItem;
const step = (id: string, type: string, over: Partial<TaskItem> = {}) =>
  task(id, { kind: "sequence", prospect: person(id), step: { type, sequence_id: "s1", sequence_name: "Inbound", number: 2, total: 5 }, ...over } as never);
const warm = (id: string, over: Partial<TaskItem> = {}) => task(id, { recommended_action: "follow_up_personally", title: `Follow up personally: Person ${id}`, prospect: person(id), ...over } as never);
const bell = (id: string, over = {}) => ({ id, kind: "other", kind_label: "Other", title: `Bell ${id}`, body: null, link: null, priority: "normal", read: false, record: null, can_accept: false, box: "needs_action", created_at: "2026-11-02T10:00:00Z", done_at: null, snoozed_until: null, ...over });
const callback = (id: string) => ({ prospect: { ...person(id), title: null, account: null, timezone: null }, due_at: "2026-11-02T20:00:00Z", note: null });

const actions = () => ({ reschedule: vi.fn(), complete: vi.fn(), skip: vi.fn() });
const ctx = (over: Partial<RowContext> = {}): RowContext => ({ now: NOW, canAct: true, morningHour: 9, actions: actions(), channelLabel: () => "", moveFollowUp: vi.fn(), snoozeAll: vi.fn(), ...over }) as unknown as RowContext;

function show(input: Partial<MyDay>, context = ctx()) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <Queue items={buildQueue({ day: day(input) }, "sdr", NOW)} ctx={context} tasksHref="/tasks" nowHoldsInk={false} onHelp={() => {}} onMoved={() => {}} moved={false} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return context;
}

const snoozeOn = () => screen.getByRole("button", { name: /^Snooze / });
const pick = async (time: string) => {
  await userEvent.click(snoozeOn());
  await userEvent.click(await screen.findByRole("menuitem", { name: time }));
};

describe("snoozing from the queue", () => {
  it("moves a campaign's call step, keeping what it was due so it can be undone", async () => {
    const context = show({ tasks: [step("1", "call")] });
    await pick("Tomorrow morning");
    expect(context.actions.reschedule).toHaveBeenCalledWith("1", TOMORROW_MORNING, "2026-11-02T20:00:00Z");
  });

  it("moves a warm follow-up the same way", async () => {
    const context = show({ tasks: [warm("1")] });
    await pick("Tomorrow morning");
    expect(context.actions.reschedule).toHaveBeenCalledWith("1", TOMORROW_MORNING, "2026-11-02T20:00:00Z");
  });

  it("moves a callback's follow-up date, and leaves only what isn't a time in the row's menu", async () => {
    const context = show({ followups: [callback("1")] as never });
    await pick("Tomorrow morning");
    expect(context.moveFollowUp).toHaveBeenCalledWith(expect.objectContaining({ prospect: expect.objectContaining({ id: "1" }) }), TOMORROW_MORNING);

    await userEvent.click(screen.getByRole("button", { name: /^More for / }));
    expect(await screen.findByRole("menuitem", { name: "No follow-up needed" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Tomorrow morning" })).toBeNull();
  });

  it("offers all four times", async () => {
    show({ tasks: [step("1", "call")] });
    await userEvent.click(snoozeOn());
    expect((await screen.findAllByRole("menuitem")).map((item) => item.textContent)).toEqual(["In 3 hours", "Tomorrow morning", "Next Monday", "In a week"]);
  });

  it.each(["email", "linkedin", "whatsapp", "task"])("offers it on a campaign's %s step, and keeps Skip in the menu", async (type) => {
    const context = show({ tasks: [step("1", type)] });
    await pick("Tomorrow morning");
    expect(context.actions.reschedule).toHaveBeenCalledWith("1", TOMORROW_MORNING, "2026-11-02T20:00:00Z");

    await userEvent.click(screen.getByRole("button", { name: /^More for / }));
    expect(await screen.findByRole("menuitem", { name: "Skip this step" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Tomorrow morning" })).toBeNull();
  });

  it("offers it on a commitment, with no times left in the menu", async () => {
    const context = show({ tasks: [task("1", { recommended_action: "deal_commitment", title: "Send the ROI", record: { type: "deal", id: "d1", name: "Globex" } } as never)] });
    await pick("Next Monday");
    expect(context.actions.reschedule).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: /^More for / }));
    expect(await screen.findByRole("menuitem", { name: "Open deal" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Next Monday" })).toBeNull();
  });

  it("offers it on an ordinary task, with no times left in the menu", async () => {
    const context = show({ tasks: [task("1")] });
    await pick("In a week");
    expect(context.actions.reschedule).toHaveBeenCalledTimes(1);

    await userEvent.click(screen.getByRole("button", { name: /^More for / }));
    expect(await screen.findByRole("menuitem", { name: "Open" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "In a week" })).toBeNull();
  });

  it("offers it on an inbox item with the inbox's own times, and keeps Done in the menu", async () => {
    const snooze = { mutate: vi.fn() };
    show({ inbox: [bell("1", { link: "/deals/d1" })] as never }, ctx({ inbox: { snooze, done: { mutate: vi.fn() }, accept: {}, open: vi.fn() } as never }));
    await userEvent.click(snoozeOn());
    expect((await screen.findAllByRole("menuitem")).map((item) => item.textContent)).toEqual(["In an hour", "Tomorrow at 9", "Next Monday at 9"]);
    await userEvent.click(screen.getByRole("menuitem", { name: "Tomorrow at 9" }));
    expect(snooze.mutate).toHaveBeenCalledWith({ id: "1", until: new Date(2026, 10, 3, 9, 0) });

    await userEvent.click(screen.getByRole("button", { name: /^More for / }));
    expect(await screen.findByRole("menuitem", { name: "Done" })).toBeInTheDocument();
  });

  it("moves every follow-up in a group that can be moved, whichever time is picked", async () => {
    const context = show({ tasks: ["1", "2", "3", "4"].map((id) => warm(id)).concat(warm("5", { can_manage: false })) });
    await pick("In a week");
    expect(context.snoozeAll).toHaveBeenCalledTimes(1);
    const [moved, until] = vi.mocked(context.snoozeAll).mock.calls[0];
    expect(moved.map((one) => one.id)).toEqual(["1", "2", "3", "4"]);
    expect(until).toEqual(new Date(2026, 10, 9, 9, 0));

    await userEvent.click(screen.getByRole("button", { name: /^More for / }));
    expect(await screen.findByRole("menuitem", { name: "Mark all done" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /Snooze all/ })).toBeNull();
  });

  it("offers it on a group of a campaign's call steps", async () => {
    const calls = show({ tasks: ["1", "2", "3", "4"].map((id) => step(id, "call")) });
    await pick("Next Monday");
    expect(calls.snoozeAll).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/4 call steps/)).toBeInTheDocument();
  });

  it("isn't on a group of email steps", () => {
    show({ tasks: ["1", "2", "3", "4"].map((id) => step(id, "email")) });
    expect(screen.getByText(/4 email steps/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Snooze / })).toBeNull();
  });
});

describe("the s key", () => {
  it("moves a single call to tomorrow morning", () => {
    const context = show({ tasks: [step("1", "call")] });
    fireEvent.keyDown(window, { key: "s" });
    expect(context.actions.reschedule).toHaveBeenCalledWith("1", TOMORROW_MORNING, "2026-11-02T20:00:00Z");
  });

  it("moves a callback to tomorrow morning", () => {
    const context = show({ followups: [callback("1")] as never });
    fireEvent.keyDown(window, { key: "s" });
    expect(context.moveFollowUp).toHaveBeenCalledWith(expect.anything(), TOMORROW_MORNING);
  });

  it("moves a whole group of calls to tomorrow morning", () => {
    const context = show({ tasks: ["1", "2", "3", "4"].map((id) => warm(id)) });
    fireEvent.keyDown(window, { key: "s" });
    expect(context.snoozeAll).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({ id: "4" })]), TOMORROW_MORNING);
  });

  it("moves an inbox item to tomorrow morning", () => {
    const snooze = { mutate: vi.fn() };
    show({ inbox: [bell("1")] as never }, ctx({ inbox: { snooze, done: { mutate: vi.fn() }, accept: {}, open: vi.fn() } as never }));
    fireEvent.keyDown(window, { key: "s" });
    expect(snooze.mutate).toHaveBeenCalledWith({ id: "1", until: TOMORROW_MORNING });
  });

  it("does nothing to a group of emails", () => {
    const context = show({ tasks: ["1", "2", "3", "4"].map((id) => step(id, "email")) });
    fireEvent.keyDown(window, { key: "s" });
    expect(context.snoozeAll).not.toHaveBeenCalled();
    expect(context.actions.reschedule).not.toHaveBeenCalled();
  });
});

describe("on a day you can only read", () => {
  // Viewing as someone, the server answers can_manage false for everything.
  const readOnly = () => ctx({ canAct: false });

  it("shows a call's Snooze greyed, out of reach of a click or the keyboard", () => {
    const context = show({ tasks: [step("1", "call", { can_manage: false })] }, readOnly());
    const row = within(screen.getByRole("list", { name: /queue$/ })).getByRole("listitem");
    expect(within(row).getByText("Snooze").closest("[inert]")).not.toBeNull();
    fireEvent.keyDown(window, { key: "s" });
    expect(context.actions.reschedule).not.toHaveBeenCalled();
  });

  it.each([
    ["an email step", () => step("1", "email", { can_manage: false })],
    ["a commitment", () => task("1", { recommended_action: "deal_commitment", can_manage: false } as never)],
    ["an ordinary task", () => task("1", { can_manage: false })],
  ])("shows Snooze greyed on %s", (_name, row) => {
    show({ tasks: [row()] }, readOnly());
    expect(screen.getByText("Snooze").closest("[inert]")).not.toBeNull();
  });

  it("shows an inbox item's Snooze greyed", () => {
    const snooze = { mutate: vi.fn() };
    show({ inbox: [bell("1")] as never }, ctx({ canAct: false, inbox: { snooze, done: { mutate: vi.fn() }, accept: {}, open: vi.fn() } as never }));
    expect(screen.getByText("Snooze").closest("[inert]")).not.toBeNull();
    fireEvent.keyDown(window, { key: "s" });
    expect(snooze.mutate).not.toHaveBeenCalled();
  });

  it("shows a group's Snooze greyed too", () => {
    const context = show({ tasks: ["1", "2", "3", "4"].map((id) => warm(id, { can_manage: false })) }, readOnly());
    expect(screen.getByText("Snooze").closest("[inert]")).not.toBeNull();
    fireEvent.keyDown(window, { key: "s" });
    expect(context.snoozeAll).not.toHaveBeenCalled();
  });
});

describe("on your own day", () => {
  it("doesn't offer it on a call you can't manage", () => {
    show({ tasks: [step("1", "call", { can_manage: false })] });
    expect(screen.queryByRole("button", { name: /^Snooze / })).toBeNull();
  });
});
