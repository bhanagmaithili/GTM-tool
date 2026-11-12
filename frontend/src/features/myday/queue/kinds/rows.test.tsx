import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { QueueItem } from "../types";
import { QueueRow } from "../QueueRow";
import { TooltipProvider } from "@/shared/ui";
import { partsFor } from ".";
import type { RowContext } from "./shared";

vi.mock("@/features/meetings/IgnoreMeeting", () => ({ IgnoreMeetingItems: () => null }));
vi.mock("@/features/meetings/OutcomeQuick", () => ({ OutcomeQuick: () => <button type="button">Held</button> }));
vi.mock("@/features/zippy/ZippyMark", () => ({ ZippyMark: () => null }));

const NOW = new Date("2026-11-02T15:00:00Z");
const ctx = (over: Partial<RowContext> = {}): RowContext => ({ now: NOW, canAct: true, morningHour: 9, actions: {}, channelLabel: () => "", ...over }) as unknown as RowContext;

function show(item: Partial<QueueItem>, context = ctx()) {
  const full = { id: "x", verb: "do", bucket: 3, dueAt: null, overdue: false, ...item } as QueueItem;
  return render(
    <MemoryRouter>
      <TooltipProvider>
        <ul>
          <QueueRow parts={partsFor(full, context)} id={full.id} canAct={context.canAct} focused={false} ink={false} />
        </ul>
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const person = { id: "p1", name: "Jane Doe", phone: "+15550100", email: "jane@example.test" };
const reply = (over = {}) => ({ activity_id: "r1", prospect: person, subject: "Re: hello", snippet: "", at: "2026-11-02T14:00:00Z", category: "question", summary: "Asks about data residency", on_review_send: true, ...over });

describe("approving", () => {
  it.each([
    ["deal_drafts", { count: 3 }, "/review-send?tab=cycle"],
    ["campaign_steps", { count: 2 }, "/review-send"],
    ["pricing", { title: "Acme pricing", record: { name: "Acme" }, body: null }, "/review-send?tab=cycle"],
  ])("sends %s to the page with the whole draft, and approves nothing here", (kind, source, href) => {
    show({ kind, source } as never);
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", href);
    expect(screen.queryByRole("button", { name: /approve|send/i })).toBeNull();
  });
});

describe("a reply", () => {
  it("shows the Reply Agent's reading and goes to Review & send, not a blank email", () => {
    show({ kind: "reply", source: reply() } as never);
    expect(screen.getByText("Jane Doe replied")).toBeInTheDocument();
    expect(screen.getByText("Question")).toBeInTheDocument();
    expect(screen.getByText("Asks about data residency · campaign held")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Decide" })).toHaveAttribute("href", "/review-send");
  });

  it("opens the email window, in the same conversation, when nothing's waiting on Review & send", () => {
    const email = vi.fn();
    show({ kind: "reply", source: reply({ on_review_send: false, category: null, subject: "Pricing", message_id: "<m1@x>", thread_id: "t1" }) } as never, ctx({ email }));
    fireEvent.click(screen.getByRole("button", { name: "Reply" }));
    expect(email).toHaveBeenCalledWith(expect.objectContaining({ reply: true, subject: "Re: Pricing", inReplyTo: "<m1@x>", threadId: "t1" }));
    expect(screen.queryByText("campaign held")).toBeNull();
  });
});

describe("a booked meeting with no deal", () => {
  const suggestion = (hasOpenDeal: boolean) => ({ notification_id: "n1", title: "Meeting booked with Jane Doe: create the deal?", body: "Initech · booked for Friday", at: "2026-11-02T10:00:00Z", has_open_deal: hasOpenDeal });

  it("creates a deal when they have none", () => {
    const acceptSuggestion = vi.fn();
    show({ kind: "suggestion", source: suggestion(false) } as never, ctx({ acceptSuggestion }));
    fireEvent.click(screen.getByRole("button", { name: "Create the deal" }));
    expect(acceptSuggestion).toHaveBeenCalledWith("n1", false);
  });

  it("opens the deal they already have, without claiming to make one", () => {
    const acceptSuggestion = vi.fn();
    show({ kind: "suggestion", source: suggestion(true) } as never, ctx({ acceptSuggestion }));
    fireEvent.click(screen.getByRole("button", { name: "Open the deal" }));
    expect(acceptSuggestion).toHaveBeenCalledWith("n1", true);
  });
});

describe("meetings", () => {
  const meeting = { id: "m1", title: "Initech intro", at: "2026-11-02T10:00:00Z", account: null, deal: null, url: null };

  it("asks to link a call with no account, and doesn't ask what happened", () => {
    show({ kind: "link_account", source: meeting } as never);
    expect(screen.getByRole("link", { name: "Link account" })).toHaveAttribute("href", "/meetings/m1?link=1");
    expect(screen.getByText(/No account/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Held" })).toBeNull();
  });

  it("asks how one went", () => {
    show({ kind: "log_outcome", source: { ...meeting, account: { id: "a1", name: "Initech" } } } as never);
    expect(screen.getByText("How did Initech intro go?")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Held" })).toBeInTheDocument();
  });

  it("asks for the notes it couldn't find", () => {
    const openNotes = vi.fn();
    show({ kind: "missing_notes", source: { meeting_id: "m2", deal_id: "d2", deal_name: "Globex", title: "Globex call", scheduled_at: "2026-11-02T10:00:00Z" } } as never, ctx({ openNotes }));
    expect(screen.getByText("No notes from Globex call")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add notes" }));
    expect(openNotes).toHaveBeenCalledWith({ id: "m2", title: "Globex call" });
  });
});

describe("deals", () => {
  const closeDate = { id: "d1", name: "Globex", close_date: "2026-10-15", stage_label: "Demo done", account: { id: "a1", name: "Globex Inc" }, value: 1000 };

  it("asks for a new close date on a deal whose date has passed", () => {
    show({ kind: "close_date", source: closeDate } as never);
    expect(screen.getByRole("link", { name: /Globex · close date was/ })).toHaveAttribute("href", "/deals/d1?tab=cycle");
    expect(screen.getByRole("button", { name: "Set date" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /More for Globex/ })).toBeInTheDocument();
  });

  it("says a deal has no close date rather than showing a blank", () => {
    show({ kind: "close_date", source: { ...closeDate, close_date: null } } as never);
    expect(screen.getByRole("link", { name: "Globex · no close date" })).toBeInTheDocument();
  });

  it("gives a deal one reason, in words, with the agent's next action under it", () => {
    show({ kind: "deal_move", source: { id: "d2", name: "Acme", value: 10, stage: "demo_done", daysInStage: 40, reasons: ["waiting_on_us", "stalled"], nextStep: "Send pricing", nextStepDueAt: null, engagement: { state: "waiting_on_us", label: "Waiting on us" }, nextAction: "Send the pricing breakdown" } } as never);
    expect(screen.getByText("Waiting on us")).toBeInTheDocument();
    expect(screen.getByText("Next: Send the pricing breakdown")).toBeInTheDocument();
    expect(screen.queryByText(/waiting_on_us/)).toBeNull();
    expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/deals/d2?tab=cycle");
  });

  it("lists what the stage asks that the deal is short of, and goes to its tab to work down the list", () => {
    const gaps = ["Champion: Validated needed, you have Identified", "Metrics: Validated needed, the notes back Identified", "Budget: Validated needed, you have Not started", "Paper Process: Identified needed, you have Not started"];
    const source = { deal_id: "d3", deal_name: "Acme", stage_label: "POC WIP", happened: "Moved to POC WIP", at: "2026-11-01T15:00:00Z", looked_at: null, gaps };
    show({ kind: "meddpicc", source } as never);
    expect(screen.getByText("Acme · MEDDPICC pending")).toBeInTheDocument();
    expect(screen.getByText(/^Moved to POC WIP .* · Champion: Validated needed, you have Identified; Metrics: .*; Budget: .* \+1$/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Update" })).toHaveAttribute("href", "/deals/d3?tab=meddpicc&pending=1");
  });
});

describe("move a deal after its demo", () => {
  const source = { deal_id: "d4", deal_name: "Acme - Beacon", meeting_id: "m4", held_at: "2026-11-04T17:00:00Z", stage: "demo_scheduled", stage_label: "Demo scheduled", to_stage: "demo_done", to_stage_label: "Demo done" };

  it("asks to move it, and Move opens the usual stage move", () => {
    const openMove = vi.fn();
    show({ kind: "move_ask", source } as never, ctx({ openMove }));
    expect(screen.getByText("Move Acme - Beacon to Demo done?")).toBeInTheDocument();
    expect(screen.getByText(/^Demo held .* · still in Demo scheduled$/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Move" }));
    expect(openMove).toHaveBeenCalledWith("d4", "demo_done");
  });
});

describe("campaign steps", () => {
  const step = (type: string) => ({ id: "t1", title: "Step", status: "open", kind: "sequence", due_at: "2026-11-02T20:00:00Z", prospect: person, record: null, recommended_action: null, can_manage: true, step: { type, number: 2, total: 10, sequence_id: "s1", sequence_name: "Beacon 19-day", linkedin_category: null } });

  it("reads an email in its own window, not from the row", () => {
    const openReview = vi.fn();
    show({ kind: "step", source: step("email") } as never, ctx({ openReview }));
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(openReview).toHaveBeenCalled();
  });

  it("opens the LinkedIn window for a LinkedIn step", () => {
    const touch = vi.fn();
    show({ kind: "step", source: step("linkedin") } as never, ctx({ touch }));
    expect(screen.getByText("LinkedIn · Jane Doe")).toBeInTheDocument();
    expect(screen.getByText("Beacon 19-day · step 2 of 10")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "LinkedIn" }));
    expect(touch).toHaveBeenCalled();
  });

  it("sends Sort it out to that item's own row, where its Pause buttons are", () => {
    show({ kind: "needs_you", source: { kind: "step", id: "d9", name: "Jeff Harling", contact_id: "c1", channel_label: "LinkedIn", reason: "Not sent: Zoom is marked Not a fit. Pause the account, or end the campaign." } } as never);

    expect(screen.getByRole("link", { name: "Sort it out" })).toHaveAttribute("href", "#delivery-step-d9");
  });
});

describe("a reminder about overdue follow-ups", () => {
  it("opens the Overdue section of Review & send", () => {
    const task = { id: "t9", title: "4 follow-ups are overdue and waiting for your approval", status: "open", kind: "task", due_at: "2026-11-02T14:00:00Z", prospect: null, record: null, step: null, recommended_action: "overdue_followups", can_manage: true };
    show({ kind: "task", source: task } as never);

    expect(screen.getByText("4 follow-ups are overdue and waiting for your approval")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", "/review-send#review-overdue-section");
  });
});
