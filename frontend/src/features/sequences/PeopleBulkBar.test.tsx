import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PeopleTab } from "./PeopleTab";
import { inTurns } from "./usePeopleSelection";

const api = vi.hoisted(() => ({ people: vi.fn(), takeOut: vi.fn(), check: vi.fn(), move: vi.fn(), all: vi.fn() }));
vi.mock("@/shared/api/generated/sequences/sequences", async (load) => ({
  ...(await load<object>()),
  useListSequencePeople: api.people,
  listSequencePeople: api.all,
  usePauseEnrollment: () => ({ mutate: vi.fn() }),
  useResumeEnrollment: () => ({ mutate: vi.fn() }),
  useRemoveEnrollment: () => ({ mutate: vi.fn() }),
  useListSequences: () => ({
    data: [
      { id: "s1", name: "First touch", status: "active" },
      { id: "s2", name: "Second look", status: "active" },
      { id: "s3", name: "Old one", status: "paused" },
      { id: "s4", name: "Sends itself", status: "active", closed_to_new: true },
    ],
    isLoading: false,
  }),
  takePeopleOut: api.takeOut,
  checkPeopleMove: api.check,
  movePeople: api.move,
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("./ValidateFlagged", () => ({ ValidateFlagged: () => null }));
vi.mock("./MissingData", () => ({ MissingData: () => null }));

const detail = { id: "s1", reviewed: true, people: { queued: 0, active: 2, paused: 0, completed: 0, stopped: 0, removed: 1 } } as unknown as SequenceDetail;
const row = (id: string, status = "active") => ({ enrollment_id: id, status, status_label: status, prospect: { id: `p-${id}`, name: `Person ${id}` }, step: 1, total: 3, enrolled_at: "2026-11-10T10:00:00", sender: null });

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <PeopleTab detail={detail} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const tick = (name: RegExp) => fireEvent.click(screen.getByRole("checkbox", { name }));

describe("several people at once on a sequence's People tab", () => {
  beforeEach(() => {
    Object.values(api).forEach((mock) => mock.mockReset());
    api.people.mockReturnValue({ data: { items: [row("a"), row("b"), row("c", "removed")], counts: detail.people, total: 3 }, isLoading: false });
  });

  it("shows nothing to do until someone is ticked", () => {
    show();
    expect(screen.queryByRole("toolbar", { name: "Bulk actions" })).toBeNull();
  });

  it("takes the ticked people out after a confirm, leaving out anyone already gone", async () => {
    api.takeOut.mockResolvedValue({ done: 2, left: [] });
    show();
    tick(/select all/i);
    expect(screen.getByRole("toolbar", { name: "Bulk actions" })).toHaveTextContent("3 selected");
    fireEvent.click(screen.getByRole("button", { name: /^Take out$/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Take 2 people out" }));
    await waitFor(() => expect(api.takeOut).toHaveBeenCalledWith("s1", { enrollment_ids: ["a", "b"] }));
    await waitFor(() => expect(screen.queryByRole("toolbar", { name: "Bulk actions" })).toBeNull());
  });

  it("moves them to another live sequence, showing first who will move and who stays and why", async () => {
    api.check.mockResolvedValue({ done: 1, left: [{ prospect_id: "p-b", name: "Person b", reason: "Marked do not contact." }], to_sequence: "Second look" });
    api.move.mockResolvedValue({ done: 1, queued: 1, left: [{ prospect_id: "p-b", name: "Person b", reason: "Marked do not contact." }], to_sequence: "Second look" });
    show();
    tick(/select all/i);
    fireEvent.click(screen.getByRole("button", { name: /Move to another sequence/ }));
    const pick = await screen.findByRole("combobox", { name: "Move to" });
    // Only other live sequences that take new people.
    expect(Array.from(pick.querySelectorAll("option")).map((option) => option.textContent)).toEqual(["Pick a live sequence", "Second look"]);
    expect(screen.getByRole("button", { name: "Move" })).toBeDisabled();
    fireEvent.change(pick, { target: { value: "s2" } });
    expect(await screen.findByText("1 person will move.")).toBeInTheDocument();
    expect(screen.getByText(/Marked do not contact/)).toBeInTheDocument();
    expect(api.check).toHaveBeenCalledWith("s1", { enrollment_ids: ["a", "b"], to_sequence_id: "s2" });
    fireEvent.click(screen.getByRole("button", { name: "Move 1 person" }));
    await waitFor(() => expect(api.move).toHaveBeenCalledWith("s1", { enrollment_ids: ["a", "b"], to_sequence_id: "s2", overrides: [] }));
    // Afterwards, who stayed is still on screen.
    expect(await screen.findByText("Some people stayed where they are")).toBeInTheDocument();
  });

  it("says where someone moved to or came from on their row", () => {
    api.people.mockReturnValue({ data: { items: [{ ...row("c", "removed"), stop_label: "Taken out", moved_note: "Moved to Second look" }], counts: detail.people, total: 1 }, isLoading: false });
    show();
    expect(screen.getByText("Moved to Second look")).toBeInTheDocument();
  });

  it("sends a large pick 500 at a time and adds the results up", async () => {
    const send = vi.fn().mockImplementation(async (ids: string[]) => ({ done: ids.length, queued: 1, left: [] }));
    const result = await inTurns(Array.from({ length: 1200 }, (_, index) => `e${index}`), send);
    expect(send.mock.calls.map(([ids]) => ids.length)).toEqual([500, 500, 200]);
    expect(result).toMatchObject({ done: 1200, queued: 3 });
  });
});
