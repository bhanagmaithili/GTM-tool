import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FeedbackItem, FeedbackSummary } from "@/shared/api/generated/model";
import { TaskActions } from "./TaskActions";
import type { Board } from "./useBoard";

vi.mock("@/shared/api/generated/feedback/feedback", () => ({ useGetOpenFeedback: () => ({ data: [] }) }));

const APPROVER = { can_see: true, can_review: true, can_approve: true, to_do: 0, ai_read_on: false } as FeedbackSummary;
const REVIEWER = { ...APPROVER, can_approve: false };
const VIEWER = { ...REVIEWER, can_review: false };
const move = vi.fn();
const board = { move: { mutate: move }, busy: false } as unknown as Board;
const task = (fields: Partial<FeedbackItem> = {}) => ({ id: "f1", stage: "built", what_changed: null, where_to_check: null, ...fields }) as FeedbackItem;
const show = (item: FeedbackItem, access: FeedbackSummary = REVIEWER) => render(<TaskActions item={item} access={access} board={board} />);
const open = () => userEvent.click(screen.getByRole("button", { name: "Mark as done" }));
const confirm = () => within(screen.getByRole("dialog")).getByRole("button", { name: "Mark as done" });

describe("Mark as done", () => {
  beforeEach(() => move.mockClear());

  it.each(["ready", "building", "built"] as const)("a reviewer gets it on %s, and someone who can only see doesn't", (stage) => {
    const { unmount } = show(task({ stage }));
    expect(screen.getByRole("button", { name: "Mark as done" })).toBeInTheDocument();
    unmount();
    show(task({ stage }), VIEWER);
    expect(screen.queryByRole("button", { name: "Mark as done" })).not.toBeInTheDocument();
  });

  it.each(["review", "roadmap", "waiting_approval", "live", "ignored", "duplicate"] as const)("it isn't offered on %s", (stage) => {
    show(task({ stage }), APPROVER);
    expect(screen.queryByRole("button", { name: "Mark as done" })).not.toBeInTheDocument();
  });

  it("it's the main button on built work, and not on work still to do", () => {
    const { unmount } = show(task({ stage: "built" }));
    const built = screen.getByRole("button", { name: "Mark as done" }).className;
    unmount();
    show(task({ stage: "ready" }));
    expect(screen.getByRole("button", { name: "Mark as done" }).className).not.toEqual(built);
  });

  it("says who hears about it, and won't go without what changed", async () => {
    show(task());
    await open();
    expect(screen.getByText("Whoever raised this gets an email now.")).toBeInTheDocument();
    expect(confirm()).toBeDisabled();
    await userEvent.type(screen.getByLabelText("What changed"), "   ");
    expect(confirm()).toBeDisabled();
    expect(move).not.toHaveBeenCalled();
  });

  it("sends what changed and where, tidied, and where can be left out", async () => {
    show(task());
    await open();
    await userEvent.type(screen.getByLabelText("What changed"), " The filter now stays. ");
    await userEvent.click(confirm());
    expect(move.mock.calls[0][0]).toEqual({ feedbackId: "f1", data: { action: "mark_done", what_changed: "The filter now stays.", where_to_check: null } });

    await userEvent.type(screen.getByLabelText("Where to see it"), " /deals ");
    await userEvent.click(confirm());
    expect(move.mock.calls[1][0]).toEqual({ feedbackId: "f1", data: { action: "mark_done", what_changed: "The filter now stays.", where_to_check: "/deals" } });
  });

  it("starts from what the task already says, and closes once it's saved", async () => {
    show(task({ what_changed: "Built words.", where_to_check: "/pipeline" }));
    await open();
    expect(screen.getByLabelText("What changed")).toHaveValue("Built words.");
    expect(screen.getByLabelText("Where to see it")).toHaveValue("/pipeline");
    await userEvent.click(confirm());
    expect(move.mock.calls[0][0].data).toMatchObject({ what_changed: "Built words.", where_to_check: "/pipeline" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    move.mock.calls[0][1].onSuccess();
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});
