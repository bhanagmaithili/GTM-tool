import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PeopleBulkResult } from "@/shared/api/generated/model";
import { MoveDialog } from "./MoveDialog";

const api = vi.hoisted(() => ({ check: vi.fn(), move: vi.fn() }));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  checkPeopleMove: api.check,
  movePeople: api.move,
  useListSequences: () => ({ data: [{ id: "s2", name: "Second look", status: "active", closed_to_new: false }], isLoading: false }),
}));

const held = (id: string, name: string, can_override: boolean) => ({ prospect_id: id, name, reason: "They've already replied.", blockers: ["replied"], also: [], can_override });
const CHECK: PeopleBulkResult = {
  done: 1,
  queued: 0,
  to_sequence: "Second look",
  left: [held("p1", "Dana Lee", true), held("p2", "Mo Lee", false), { prospect_id: "p3", name: "Kim Lee", reason: "Finance titles aren't targeted.", blockers: [], also: [], can_override: false }],
};

async function open(onDone = vi.fn()) {
  render(<MoveDialog sequenceId="s1" ids={["e0", "e1", "e2", "e3"]} onClose={vi.fn()} onDone={onDone} />);
  fireEvent.change(screen.getByLabelText("Move to"), { target: { value: "s2" } });
  await screen.findByText("1 person will move.");
  return onDone;
}

describe("Move to another sequence", () => {
  beforeEach(() => {
    api.check.mockReset();
    api.move.mockReset();
    api.check.mockResolvedValue(CHECK);
    api.move.mockResolvedValue({ done: 2, queued: 0, left: [], to_sequence: "Second look" });
  });

  it("shows who is held by a judgement call apart from who can't move at all, and who may be overridden", async () => {
    await open();

    const group = screen.getByRole("region", { name: "Already replied" });
    expect(group).toHaveTextContent("Dana Lee");
    expect(group).toHaveTextContent("Mo Lee");
    // One of the two may be moved past it by this person; the finance title is in the plain list, with no override.
    expect(screen.getByRole("button", { name: "Override" })).toBeInTheDocument();
    expect(screen.getByText("1 person stays where they are:")).toBeInTheDocument();
    expect(screen.getByText(/Finance titles aren't targeted\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Move 1 person" })).toBeEnabled();
  });

  it("moves someone past a blocker only with a reason, and sends it with the move", async () => {
    const onDone = await open();
    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    fireEvent.change(screen.getByLabelText(/Why should they join anyway\?/), { target: { value: "Asked for the other track" } });
    fireEvent.click(screen.getByRole("button", { name: "Override 1 person" }));

    expect(screen.getByText("1 person will move. 1 person more by override.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Move 2 people" }));

    await waitFor(() => expect(api.move).toHaveBeenCalledWith("s1", { enrollment_ids: ["e0", "e1", "e2", "e3"], to_sequence_id: "s2", overrides: [{ prospect_id: "p1", reason: "Asked for the other track" }] }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("sends no override when nobody was overridden", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Move 1 person" }));
    await waitFor(() => expect(api.move).toHaveBeenCalledWith("s1", { enrollment_ids: ["e0", "e1", "e2", "e3"], to_sequence_id: "s2", overrides: [] }));
  });
});
