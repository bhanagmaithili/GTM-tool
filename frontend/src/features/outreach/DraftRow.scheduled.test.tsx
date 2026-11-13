import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DraftRow } from "./DraftRow";

vi.mock("./DraftPanel", () => ({ DraftPanel: () => null }));

const later = new Date(Date.now() + 30 * 3_600_000).toISOString();
const card = (fields: object = {}): DraftCard =>
  ({
    id: "d1", enrollment_id: "e1", channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain", sequence_name: "Beacon 19-day", status: "approved", thread: "new", subject: "Hi", body: "Hello", edited: false,
    updated_with_signal: false, drafting: false, error: null, opened: true, due_at: "2026-11-06T15:00:00Z", approved_at: "2026-11-06T10:00:00Z", scheduled_for: null, send_after: null, sent_at: null, hold_reason: null, task_id: null,
    contact: { id: "c1", name: "Dana Lee", title: "VP", email: "dana@acme.com", email_sendable: true, email_check: null }, account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
  }) as unknown as DraftCard;

const show = (found: DraftCard, onToggle = vi.fn()) =>
  render(
    <MemoryRouter>
      <TooltipProvider>
        <ul>
          <DraftRow card={found} open={false} selected={false} readOnly={false} onToggle={onToggle} onTick={vi.fn()} onDone={vi.fn()} onChanged={vi.fn()} onCall={vi.fn()} />
        </ul>
      </TooltipProvider>
    </MemoryRouter>,
  );

describe("an email scheduled for later in the queue", () => {
  it("shows a Scheduled chip and when it goes", () => {
    show(card({ send_after: later }));
    expect(screen.getByText("Scheduled")).toBeInTheDocument();
    expect(screen.getByText(/^Scheduled: goes out at /)).toBeInTheDocument();
  });

  it("an ordinary approved one isn't marked Scheduled", () => {
    show(card());
    expect(screen.queryByText("Scheduled")).toBeNull();
    expect(screen.getByText("Approved")).toBeInTheDocument();
  });
});

describe("a LinkedIn step opened by hand and not yet confirmed", () => {
  it("says Waiting for Watchtower to confirm on the row, and says it no more once confirmed", () => {
    const { unmount } = show(card({ channel: "linkedin_message", channel_label: "LinkedIn message", linkedin_state: "waiting_for_linkedin" }));
    expect(screen.getByText("Opened, not sent yet: finish it on LinkedIn")).toBeInTheDocument();
    unmount();
    show(card({ channel: "linkedin_message", channel_label: "LinkedIn message", status: "sent", linkedin_state: "confirmed", linkedin_confirmed_at: new Date().toISOString() }));
    expect(screen.queryByText(/Opened, not sent yet|Waiting for Watchtower to confirm/)).toBeNull();
    expect(screen.getByText(/^Watchtower confirmed · /)).toBeInTheDocument();
  });
});

describe("the person's name on a card row", () => {
  it("is a link to their page, and clicking it does not also open the row; the rest of the row still does", () => {
    const toggle = vi.fn();
    show(card(), toggle);
    const link = screen.getByRole("link", { name: "Dana Lee" });
    expect(link).toHaveAttribute("href", "/prospects/c1");
    fireEvent.click(link);
    expect(toggle).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("· Acme"));
    expect(toggle).toHaveBeenCalledTimes(1);
  });
});

describe("a LinkedIn step for someone with no LinkedIn address", () => {
  it("says so on the row; one with an address does not", () => {
    const person = { id: "c1", name: "Dana Lee", title: "VP", email: null, email_sendable: false, email_check: null };
    const { unmount } = show(card({ channel: "linkedin_connect", channel_label: "LinkedIn connect", contact: { ...person, linkedin_url: null } }));
    expect(screen.getByText("No LinkedIn address: add it")).toBeInTheDocument();
    unmount();
    show(card({ channel: "linkedin_connect", channel_label: "LinkedIn connect", contact: { ...person, linkedin_url: "https://www.linkedin.com/in/dana" } }));
    expect(screen.queryByText("No LinkedIn address: add it")).toBeNull();
  });
});

describe("a LinkedIn step whose address is a Sales Navigator lead", () => {
  it("asks for the profile to be opened once; a public address or an email step does not", () => {
    const person = { id: "c1", name: "Dana Lee", title: "VP", email: null, email_sendable: false, email_check: null };
    const badge = "Sales Navigator address: open their profile once to link it";
    const { unmount } = show(card({ channel: "linkedin_message", channel_label: "LinkedIn message", contact: { ...person, linkedin_url: "https://www.linkedin.com/sales/lead/ACwAA123,NAME_SEARCH" } }));
    expect(screen.getByText(badge)).toBeInTheDocument();
    expect(screen.queryByText("No LinkedIn address: add it")).toBeNull();
    unmount();
    const second = show(card({ channel: "linkedin_connect", channel_label: "LinkedIn connect", contact: { ...person, linkedin_url: "https://www.linkedin.com/in/dana" } }));
    expect(screen.queryByText(badge)).toBeNull();
    second.unmount();
    show(card({ channel: "email", contact: { ...person, linkedin_url: "https://www.linkedin.com/sales/lead/ACwAA123" } }));
    expect(screen.queryByText(badge)).toBeNull();
  });
});
