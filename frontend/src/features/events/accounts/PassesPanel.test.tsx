import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { toast } from "@/shared/ui";
import { PassesPanel } from "./PassesPanel";

const api = vi.hoisted(() => ({ data: {} as Record<string, unknown>, set: vi.fn(async () => ({})), decline: vi.fn(async () => ({})), approve: vi.fn(async () => ({})), arrange: vi.fn(async () => ({})) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: [], isError: false }) }));
vi.mock("@/shared/session/me", () => ({ useCan: () => false, useMe: () => ({ data: null }) }));
vi.mock("@/shared/api/generated/event-passes/event-passes", () => ({
  useListEventPasses: () => ({ data: api.data, isLoading: false, isError: false }),
  getListEventPassesQueryKey: () => ["passes"],
  setEventPassesIncluded: api.set,
  approveEventPass: api.approve, arrangeEventPass: api.arrange, confirmEventPass: vi.fn(), declineEventPass: api.decline, nominateEventPass: vi.fn(), suggestEventPasses: vi.fn(),
}));

const list = (fields: object = {}) => ({ event_id: "e1", included: 0, used: 0, left: 0, items: [], can_nominate: true, can_arrange: true, can_set_included: true, suggestions: [], ...fields });
beforeEach(() => { api.set.mockClear(); api.decline.mockReset(); api.decline.mockResolvedValue({}); api.approve.mockClear(); vi.restoreAllMocks(); });

describe("Passes included box", () => {
  it("lets a user who may set it save the number of passes", async () => {
    api.data = list();
    render(<PassesPanel eventId="e1" />);
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Passes included in the package"), { target: { value: "3" } });
    fireEvent.click(save);
    await waitFor(() => expect(api.set).toHaveBeenCalledWith("e1", { passes_included: 3 }));
  });

  it("is not shown to someone who may not set it", () => {
    api.data = list({ can_set_included: false });
    render(<PassesPanel eventId="e1" />);
    expect(screen.queryByLabelText("Passes included in the package")).toBeNull();
    expect(screen.getByText("0 of 0 passes used")).toBeInTheDocument();
  });
});

const pass = (fields: object = {}) => ({ id: "p1", person: "Ada Guest", company_name: "Acme", state: "nominated", sponsored: false, can_approve: false, can_decline: true, history: [{ state: "nominated", actor: { id: "u1", name: "Sam" }, at: "2026-11-10T09:00:00Z" }], ...fields });
const row = (name: string) => screen.getByText(name).closest("li") as HTMLElement;

describe("Pass states and history", () => {
  it("shows a readable badge for a state it has no label for, and no 'undefined' anywhere", () => {
    api.data = list({ items: [pass({ state: "waitlisted_by_vip", history: [{ state: "waitlisted_by_vip", actor: null, at: "2026-11-10T09:00:00Z" }, { state: "brand_new", actor: { id: "u", name: "" }, at: "2026-11-11T09:00:00Z" }, { state: undefined, actor: { id: "u", name: "Mia" }, at: "bad" }] })] });
    const { container } = render(<PassesPanel eventId="e1" />);
    expect(within(row("Ada Guest")).getAllByText("Waitlisted by vip").length).toBeGreaterThan(0);
    expect(container.textContent).not.toMatch(/undefined|null/);
    expect(container.textContent).toContain("Waitlisted by vip by the system");
    expect(container.textContent).toContain("Brand new by someone");
    expect(container.textContent).toContain("Unknown state by Mia");
  });

  it("prints history dates as readable days, not 11/10/2026", () => {
    api.data = list({ items: [pass()] });
    render(<PassesPanel eventId="e1" />);
    expect(within(row("Ada Guest")).getByText(/Nominated by Sam, Nov 10, 2026/)).toBeInTheDocument();
  });

  it("labels sponsored and included passes differently", () => {
    api.data = list({ items: [pass({ sponsored: true }), pass({ id: "p2", person: "Bo Guest" })] });
    render(<PassesPanel eventId="e1" />);
    expect(within(row("Ada Guest")).getByText("Sponsored: not in the package")).toBeInTheDocument();
    expect(within(row("Bo Guest")).getByText("Included in the package")).toBeInTheDocument();
  });
});

describe("Pass buttons", () => {
  const names = (el: HTMLElement) => within(el).queryAllByRole("button").map((button) => button.textContent);
  it("match the state and what the caller may do", () => {
    api.data = list({ items: [
      pass({ id: "a", person: "One", can_approve: true }),
      pass({ id: "b", person: "Two", state: "approved_by_rakesh" }),
      pass({ id: "c", person: "Three", state: "arranged" }),
      pass({ id: "d", person: "Four", state: "declined", can_decline: false }),
      pass({ id: "e", person: "Five", state: "confirmed_attending", can_decline: false }),
    ] });
    render(<PassesPanel eventId="e1" />);
    expect(names(row("One"))).toEqual(["Approve", "Decline"]);
    expect(names(row("Two"))).toEqual(["Mark arranged", "Decline"]);
    expect(names(row("Three"))).toEqual(["Confirmed", "Decline"]);
    expect(names(row("Four"))).toEqual([]);
    expect(names(row("Five"))).toEqual([]);
  });

  it("show nothing for a reader who may do nothing, and only Decline for the nominator", () => {
    api.data = list({ can_arrange: false, items: [pass({ person: "One", can_decline: false }), pass({ id: "b", person: "Two", can_decline: true })] });
    render(<PassesPanel eventId="e1" />);
    expect(names(row("One"))).toEqual([]);
    expect(names(row("Two"))).toEqual(["Decline"]);
  });
});

describe("Declining a pass", () => {
  it("asks first: nothing is sent until the confirmation is accepted, and the note goes with it", async () => {
    api.data = list({ items: [pass()] });
    render(<PassesPanel eventId="e1" />);
    fireEvent.click(within(row("Ada Guest")).getByRole("button", { name: "Decline" }));
    expect(api.decline).not.toHaveBeenCalled();
    expect(screen.getByText(/Decline Ada Guest's pass\?/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Note for declining (optional)"), { target: { value: "Cannot travel" } });
    expect(api.decline).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, decline" }));
    await waitFor(() => expect(api.decline).toHaveBeenCalledWith("e1", "p1", { note: "Cannot travel" }));
    await waitFor(() => expect(screen.queryByText(/Decline Ada Guest's pass\?/)).toBeNull());
  });

  it("can be backed out of without sending anything", () => {
    api.data = list({ items: [pass()] });
    render(<PassesPanel eventId="e1" />);
    fireEvent.click(screen.getByRole("button", { name: "Decline" }));
    fireEvent.click(screen.getByRole("button", { name: "Keep the pass" }));
    expect(api.decline).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Decline" })).toBeInTheDocument();
  });

  it("disables only that pass's buttons while it saves, and shows a toast when it fails", async () => {
    const error = vi.spyOn(toast, "error").mockImplementation(() => "");
    let fail: (reason: Error) => void = () => undefined;
    api.decline.mockImplementation(() => new Promise((_, reject) => { fail = reject; }));
    api.data = list({ items: [pass(), pass({ id: "p2", person: "Bo Guest", can_approve: true })] });
    render(<PassesPanel eventId="e1" />);
    fireEvent.click(within(row("Ada Guest")).getByRole("button", { name: "Decline" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, decline" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Declining…" })).toBeDisabled());
    expect(within(row("Bo Guest")).getByRole("button", { name: "Approve" })).toBeEnabled();
    fail(new Error("boom"));
    await waitFor(() => expect(error).toHaveBeenCalledWith("That didn't save"));
    expect(screen.getByRole("button", { name: "Yes, decline" })).toBeEnabled();
  });
});
