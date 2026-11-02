import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { Meeting, MyDay, MyDealCycle } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import type { QueueEntry } from "../queue/group";
import type { RowContext } from "../queue/kinds/shared";
import { NowCard } from "./NowCard";
import { nowHoldsInk, nowState, shownByNow } from "./nowState";

vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycle: () => ({ data: { attendees: [{ name: "Jane Doe", title: "VP Global PS" }, { name: "Sam Lee" }, { name: "Priya Shah" }] } }) }));
vi.mock("@/features/meetings/OutcomeQuick", () => ({ OutcomeQuick: () => <button type="button">Held</button> }));
vi.mock("@/features/zippy/ZippyMark", () => ({ ZippyMark: () => null }));

const NOW = new Date("2026-11-02T15:00:00");
const inMinutes = (minutes: number) => new Date(NOW.getTime() + minutes * 60_000).toISOString();

const meeting = (over: Partial<Meeting> = {}): Meeting =>
  ({ id: "m1", title: "Globex deep dive", at: inMinutes(25), status: "scheduled", meeting_type: "demo", call_level: "L2", account: { id: "a1", name: "Globex" }, deal: { id: "d1", name: "Globex" }, url: "https://meet.example.test/x", has_brief: false, ...over }) as unknown as Meeting;

const day = (over: Partial<MyDay> = {}): MyDay => ({ meetings: [], to_close: [], to_link: [], ...over }) as unknown as MyDay;
const cycle = (over: Partial<MyDealCycle> = {}): MyDealCycle => ({ briefs: [], deals: [], decisions: [], missing_notes: [], meddpicc: [], ...over });
const ctx = (over: Partial<RowContext> = {}): RowContext => ({ now: NOW, canAct: true, ...over }) as unknown as RowContext;
const entry = { type: "item", id: "task:1", verb: "do", item: { id: "task:1", kind: "task", verb: "do", source: { id: "1", title: "Send the ROI model", record: null, can_manage: true } } } as unknown as QueueEntry;

const show = (node: React.ReactNode) =>
  render(
    <MemoryRouter>
      <TooltipProvider>{node}</TooltipProvider>
    </MemoryRouter>,
  );

describe("what the page leads with", () => {
  it("is the meeting within three hours", () => {
    const state = nowState(day({ meetings: [meeting()] }), cycle(), [entry], NOW);
    expect(state).toMatchObject({ kind: "meeting", soon: false });
    expect(nowHoldsInk(state)).toBe(false);
  });

  it("gives Join the ink within ten minutes of the start, and during the call", () => {
    expect(nowHoldsInk(nowState(day({ meetings: [meeting({ at: inMinutes(5) })] }), cycle(), [], NOW))).toBe(true);
    expect(nowHoldsInk(nowState(day({ meetings: [meeting({ at: inMinutes(-5) })] }), cycle(), [], NOW))).toBe(true);
  });

  it("isn't a meeting further off than three hours", () => {
    expect(nowState(day({ meetings: [meeting({ at: inMinutes(4 * 60) })] }), cycle(), [entry], NOW).kind).toBe("next");
  });

  it("asks about a meeting that's just ended, for notes when none came", () => {
    const missing = { meeting_id: "m9", deal_id: "d9", deal_name: "Initech", title: "Initech workshop", scheduled_at: inMinutes(-120) };
    const state = nowState(day(), cycle({ missing_notes: [missing] as never }), [entry], NOW);
    expect(state).toMatchObject({ kind: "ended", meeting: { id: "m9", noNotes: true } });
    expect(shownByNow(state)("missing_notes:m9")).toBe(true);
    expect(shownByNow(state)("task:1")).toBe(false);
  });

  it("stops asking two hours after it's over", () => {
    const old = { id: "m8", title: "Old call", at: inMinutes(-8 * 60) };
    expect(nowState(day({ to_close: [old] as never }), cycle(), [], NOW).kind).toBe("clear");
  });

  it("lifts the top of the queue when there's no meeting, so it isn't said twice", () => {
    const state = nowState(day(), cycle(), [entry], NOW);
    expect(state.kind).toBe("next");
    expect(shownByNow(state)("task:1")).toBe(true);
  });

  const rowAbout = (at: string) => ({ type: "item", id: "link_account:m7", verb: "decide", item: { id: "link_account:m7", kind: "link_account", verb: "decide", dueAt: new Date(at), source: {} } }) as unknown as QueueEntry;

  it("passes over a meeting that's over: it stays in the list, and the next row is up next", () => {
    const state = nowState(day(), cycle(), [rowAbout(inMinutes(-14 * 24 * 60)), entry], NOW);
    expect(state).toMatchObject({ kind: "next", entry: { id: "task:1" } });
    expect(shownByNow(state)("link_account:m7")).toBe(false);
  });

  it("can still lift a row about a meeting later on", () => {
    expect(nowState(day(), cycle(), [rowAbout(inMinutes(4 * 60)), entry], NOW)).toMatchObject({ kind: "next", entry: { id: "link_account:m7" } });
  });

  it("doesn't call you clear when only rows about past meetings are left", () => {
    const state = nowState(day(), cycle(), [rowAbout(inMinutes(-3 * 24 * 60))], NOW);
    expect(state).toEqual({ kind: "clear", next: null, waiting: true });
    show(<NowCard state={state} ink={false} ctx={ctx()} />);
    expect(screen.getByText("Nothing coming up.")).toBeInTheDocument();
    expect(screen.queryByText("You're clear.")).toBeNull();
  });

  it("is clear with nothing to do", () => {
    expect(nowState(day(), cycle(), [], NOW)).toEqual({ kind: "clear", next: null });
  });
});

describe("the card", () => {
  const meetingState = (over: Partial<Meeting> = {}, c = cycle()) => nowState(day({ meetings: [meeting(over)] }), c, [], NOW);
  const meetingStateNoAccount = () => meetingState({ account: null, deal: null });

  it("shows a meeting in 25 minutes, with its level, its main attendee and the brief", () => {
    const openBrief = vi.fn();
    const brief = { meeting_id: "m1", deal_id: "d1", deal_name: "Globex", title: "Globex deep dive", scheduled_at: inMinutes(25), highlights: null, brief_ready: true };
    show(<NowCard state={meetingState({}, cycle({ briefs: [brief] as never }))} ink={false} ctx={ctx({ openBrief })} />);
    expect(screen.getByRole("link", { name: "Globex deep dive" })).toHaveAttribute("href", "/meetings/m1");
    expect(screen.getByText("L2")).toBeInTheDocument();
    expect(screen.getByText(/Jane Doe, VP Global PS · 3 attendees/)).toBeInTheDocument();
    expect(screen.getByText("Brief ready")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Join" })).toHaveAttribute("href", "https://meet.example.test/x");
    fireEvent.click(screen.getByRole("button", { name: "Open brief" }));
    expect(openBrief).toHaveBeenCalled();
  });

  it("says the brief is coming while it isn't ready", () => {
    show(<NowCard state={meetingState()} ink={false} ctx={ctx()} />);
    expect(screen.getByText("Brief on its way")).toBeInTheDocument();
  });

  it("asks to link a call with no account, instead of offering a brief that can't come", () => {
    show(<NowCard state={meetingState({ account: null, deal: null })} ink={false} ctx={ctx()} />);
    expect(screen.getByText("No account linked yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Link account" })).toHaveAttribute("href", "/meetings/m1?link=1");
    expect(screen.queryByRole("button", { name: "Open brief" })).toBeNull();
  });

  it("asks for notes after a meeting with none, without asking for the outcome too", () => {
    const openNotes = vi.fn();
    const state = { kind: "ended", meeting: { id: "m9", title: "Initech workshop", at: inMinutes(-120), noNotes: true } } as const;
    show(<NowCard state={state} ink ctx={ctx({ openNotes })} />);
    expect(screen.getByText("How did Initech workshop go?")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Held" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add notes" }));
    expect(openNotes).toHaveBeenCalledWith({ id: "m9", title: "Initech workshop" });
  });

  it("offers the outcome when notes aren't what's missing", () => {
    show(<NowCard state={{ kind: "ended", meeting: { id: "m9", title: "Call", at: inMinutes(-120), noNotes: false } }} ink ctx={ctx()} />);
    expect(screen.getByRole("button", { name: "Held" })).toBeInTheDocument();
  });

  it("shows a teammate's buttons greyed, with nothing to press", () => {
    show(<NowCard state={{ kind: "ended", meeting: { id: "m9", title: "Call", at: inMinutes(-120), noNotes: false } }} ink={false} ctx={ctx({ canAct: false })} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Add notes").closest("[inert]")).not.toBeNull();
  });

  it("greys Link account on a teammate's day too", () => {
    show(<NowCard state={meetingStateNoAccount()} ink={false} ctx={ctx({ canAct: false })} />);
    expect(screen.getByText("Link account").closest("[inert]")).not.toBeNull();
  });

  it("says you're clear, with the next meeting if there is one", () => {
    show(<NowCard state={{ kind: "clear", next: meeting() }} ink={false} ctx={ctx()} />);
    expect(screen.getByText("You're clear.")).toBeInTheDocument();
    expect(screen.getByText(/Next meeting at .*Globex deep dive/)).toBeInTheDocument();
  });
});
