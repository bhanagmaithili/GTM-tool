import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Lessons } from "@/shared/api/generated/model";
import { compared, LessonsPanel } from "./LessonsPanel";
import { ResultsTab } from "./ResultsTab";

const state = vi.hoisted(() => ({ lessons: {} as unknown, caps: new Set<string>(), ready: false }));
vi.mock("@/shared/api/generated/events/events", async (load) => ({
  ...(await load<object>()),
  useEventResults: () => ({ data: { event_id: "e1", can_edit_goals: false, goals: {}, history: [], meetings: { actual: 0 }, demos: { actual: 0 }, pipeline: { actual: [] }, cost: { actual: [] }, actuals: { meetings: 0, meetings_held: 0, demos: 0, leads: { total: 0, by_rating: [], by_end_status: [] }, deals: { count: 0, without_amount: 0, amounts: [] }, spend: { spend_lines: [], approved_not_on_a_line: [], cost: [], pending: [] } }, groups: [], tier1_available: false, unmatched: { count: 0, items: [], note: "" }, lessons: state.lessons, counting_note: "" }, isLoading: false, error: null }),
  useGetEventSlotStatus: () => ({ data: [{ slot: "events.review", ready: state.ready }], isError: false }),
}));
vi.mock("@/shared/session/me", () => ({ useCan: (cap: string) => state.caps.has(cap) }));

const PREVIOUS = { id: "e0", name: "Gainsight Pulse London", date_start: "2025-11-03" };
const stored = (): Lessons => ({
  previous: PREVIOUS, status: "succeeded", asked_at: "2026-12-01T10:30:00Z",
  summary: "Good booth traffic, thin follow-up. Two demos came from the speaker slot.", recommendation: "change",
  what_worked: ["Speaker slot drove two demos", "Booth demos in the afternoon"], what_didnt: ["Follow-up took a week", "Goodies ran out on day one"], reasons: ["Cost per meeting was twice the plan"], next_year_notes: "Book the speaker slot early.\nSend two AEs.",
  vs_goal: { meetings: { target: 8, actual: 5, delta: -3 }, demos: { target: 3, actual: 2, delta: -1 }, pipeline: { target: 50000, actual: 12000 } },
  crm_actuals: { meetings: 6, demos: 2, leads: 40, deals: 1, pipeline: [{ currency: "GBP", amount_cents: 1200000 }], cost: [{ currency: "GBP", amount_cents: 300000 }] },
} as unknown as Lessons);
const show = () => render(<QueryClientProvider client={new QueryClient()}><ResultsTab eventId="e1" /></QueryClientProvider>);

beforeEach(() => { state.lessons = stored(); state.caps = new Set(["manage_sourcing"]); state.ready = true; });
afterEach(cleanup);

describe("last edition's lessons", () => {
  it("shows the stored review readably: suggestion, summary, what to repeat, what to stop, why and notes", () => {
    const { container } = show();
    const body = screen.getByTestId("lessons-body");
    expect(within(body).getByText("Change it")).toBeInTheDocument();
    expect(body).toHaveTextContent("Two demos came from the speaker slot.");
    expect(within(body).getByText("What to repeat").parentElement).toHaveTextContent("Speaker slot drove two demos");
    expect(within(body).getByText("What to stop or change").parentElement).toHaveTextContent("Goodies ran out on day one");
    expect(within(body).getByText("Why").parentElement).toHaveTextContent("Cost per meeting was twice the plan");
    expect(body).toHaveTextContent("Book the speaker slot early.");
    expect(body).toHaveTextContent("it changes nothing and sends nothing");
    expect(container.textContent).not.toMatch(/\{"|":/);
  });

  it("puts the agent's numbers beside the CRM's own and flags a difference", () => {
    show();
    const list = screen.getByRole("list", { name: "Numbers compared" });
    const items = within(list).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Meetings");
    expect(items[0]).toHaveTextContent("Goal 8");
    expect(items[0]).toHaveTextContent("Agent: 5");
    expect(items[0]).toHaveTextContent("CRM: 6");
    expect(within(items[0]).getByText("Differs")).toBeInTheDocument();
    expect(within(items[1]).queryByText("Differs")).toBeNull(); // 2 and 2
    expect(items[2]).toHaveTextContent("Pipeline");
    expect(items[2]).toHaveTextContent("CRM: GBP 12,000");
    expect(items[3]).toHaveTextContent("CRM: GBP 3,000");
    expect(items[3]).toHaveTextContent("Agent: -");
  });

  it("offers Re-run once a review is stored, and 'Show last edition's lessons' before", () => {
    show();
    expect(screen.getByRole("button", { name: "Re-run" })).toBeEnabled();
    cleanup();
    state.lessons = { previous: PREVIOUS, status: "none", what_worked: [], what_didnt: [], reasons: [], vs_goal: {} };
    show();
    expect(screen.getByRole("button", { name: "Show last edition's lessons" })).toBeEnabled();
    expect(screen.getByTestId("lessons-empty")).toHaveTextContent("No review of the last edition yet");
  });

  it("disables the button with 'Agent not set up' while the agent is off, and hides it from people who cannot ask", () => {
    state.ready = false;
    show();
    expect(screen.getByRole("button", { name: "Re-run" })).toBeDisabled();
    expect(screen.getByText("Agent not set up")).toBeInTheDocument();
    cleanup();
    state.caps = new Set();
    show();
    expect(screen.queryByRole("button", { name: /^(Re-run|Show last edition's lessons)$/ })).toBeNull();
  });

  it("says plainly when there is no earlier edition, and while it is being asked, and when it failed", () => {
    state.lessons = { previous: null, status: "none", what_worked: [], what_didnt: [], reasons: [], vs_goal: {} };
    show();
    expect(screen.getByText(/no earlier edition of this event/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Show last edition's lessons$/ })).toBeNull();
    cleanup();
    state.lessons = { ...stored(), status: "running" };
    show();
    expect(screen.getByRole("status")).toHaveTextContent("The agent is reading last edition");
    expect(screen.getByRole("button", { name: "Re-run" })).toBeDisabled();
    cleanup();
    state.lessons = { ...stored(), status: "failed", error: "Agent timed out" };
    show();
    expect(screen.getByRole("alert")).toHaveTextContent("The last attempt failed: Agent timed out The lessons below are from the earlier run.");
    expect(screen.getByTestId("lessons-body")).toBeInTheDocument();
  });

  it("compared() skips a row neither side has, and handles an odd vs_goal", () => {
    expect(compared({ ...stored(), crm_actuals: null, vs_goal: {} })).toEqual([]);
    expect(compared({ ...stored(), crm_actuals: null, vs_goal: { meetings: "lots" } as never })).toEqual([]);
    expect(compared({ ...stored(), crm_actuals: null, vs_goal: { demos: { target: 3, actual: 2 } } })).toEqual([{ key: "demos", label: "Demos", goal: "3", agent: "2", crm: "-", differs: false }]);
  });

  it("renders from the panel alone", () => {
    render(<LessonsPanel l={stored()} action={<span>act</span>} />);
    expect(screen.getByText("act")).toBeInTheDocument();
  });
});
