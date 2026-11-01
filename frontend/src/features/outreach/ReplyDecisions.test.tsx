import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ReplyDecision } from "@/shared/api/generated/model";
import { ReplyDecisions } from "./ReplyDecisions";

const decide = vi.fn();
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ decideOutreachReply: (...args: unknown[]) => decide(...args) }));

const decision = (fields: Partial<ReplyDecision> = {}): ReplyDecision => ({
  task_id: "t1", contact_id: "c1", contact_name: "Dana Lee", company_name: "Acme", category: "question", category_label: "Has a question", summary: "Wants pricing", reason: "Pause campaign: they asked about pricing", excerpt: "What does it cost?",
  suggested_action: "pause_campaign", return_date: null, referral_name: null, opted_out: false, campaign_waiting: true, held: 2, received_at: "2026-11-02T15:00:00Z", ...fields,
}); // prettier-ignore

function show(item: ReplyDecision) {
  const changed = vi.fn();
  render(
    <MemoryRouter>
      <ReplyDecisions decisions={[item]} onChanged={changed} />
    </MemoryRouter>,
  );
  return changed;
}

describe("ReplyDecisions", () => {
  beforeEach(() => {
    decide.mockReset();
    decide.mockResolvedValue(undefined);
  });

  it("shows nothing when there's nothing to decide", () => {
    const { container } = render(
      <MemoryRouter>
        <ReplyDecisions decisions={[]} onChanged={vi.fn()} />
      </MemoryRouter>,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows what they said and what's held, and sends the choice", async () => {
    const changed = show(decision());
    expect(screen.getByRole("link", { name: "Dana Lee" })).toHaveAttribute("href", "/prospects/c1");
    expect(screen.getByText("Has a question")).toBeInTheDocument();
    expect(screen.getByText("Wants pricing")).toBeInTheDocument();
    expect(screen.getByText("What does it cost?")).toBeInTheDocument();
    expect(screen.getByText("2 drafts are held until you decide.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Continue anyway" }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith("t1", { choice: "continue", on: null }));
    await waitFor(() => expect(changed).toHaveBeenCalled());
  });

  it("reschedules to the date they gave, or one the rep picks", async () => {
    show(decision({ category: "not_now", suggested_action: "reschedule_after", return_date: "2026-12-01" }));
    expect(screen.queryByLabelText("Back on")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reschedule" }));
    expect(screen.getByLabelText("Back on")).toHaveValue("2026-12-01");
    fireEvent.click(screen.getByRole("button", { name: "Bring it back then" }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith("t1", { choice: "reschedule", on: "2026-12-01" }));
  });

  it("offers the button that fits what they said", async () => {
    show(decision({ category: "referral", suggested_action: "create_referral_contact", referral_name: "Sam Example" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Sam Example" }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith("t1", { choice: "referral", on: null }));
  });

  it("offers a meeting and a replacement only when they're suggested", () => {
    show(decision({ suggested_action: "mark_meeting_booked" }));
    expect(screen.getByRole("button", { name: "Meeting booked" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Find someone else" })).not.toBeInTheDocument();
  });

  it("lets a rep only look at an opt-out", async () => {
    show(decision({ category: "opt_out", category_label: "Opted out", suggested_action: "reply_opted_out", opted_out: true, campaign_waiting: false, held: 0 }));
    expect(screen.getByText(/Only an admin can undo this/)).toBeInTheDocument();
    for (const name of ["Pause", "Continue anyway", "Reschedule"]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Got it" }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith("t1", { choice: "acknowledge", on: null }));
  });

  it("says so when it doesn't save, and the buttons work again", async () => {
    decide.mockRejectedValueOnce(new Error("nope"));
    const changed = show(decision());
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Pause" })).toBeEnabled());
    expect(changed).not.toHaveBeenCalled();
  });
});
