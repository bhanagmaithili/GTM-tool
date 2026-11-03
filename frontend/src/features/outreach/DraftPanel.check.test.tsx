import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DraftPanel } from "./DraftPanel";

const api = vi.hoisted(() => ({ edit: vi.fn(), approve: vi.fn(), open: vi.fn(), tone: vi.fn() }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  approveOutreachDraft: api.approve, discardOutreachDraft: vi.fn(), editOutreachDraft: api.edit, markOutreachDraftSent: vi.fn(), openOutreachDraft: api.open, readOutreachDraftTone: api.tone, regenerateOutreachDraft: vi.fn(), retryOutreachDraft: vi.fn(), skipOutreachDraft: vi.fn(), unapproveOutreachDraft: vi.fn(), sendOutreachDraftManually: vi.fn(),
})); // prettier-ignore
vi.mock("./PauseCampaignButton", () => ({ PauseCampaignButton: () => null }));

const card = (fields: Partial<DraftCard> = {}): DraftCard => ({
  id: "d1", enrollment_id: "e1", channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Quick question", body: "Hi Dana,\n\nHello.\n\nBest,\nAda", ps_line: null, edited: false, updated_with_signal: false, drafting: false, error: null, opened: false,
  due_at: "2026-10-31T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: "c1", name: "Dana Lee", title: "VP", email: "dana@acme.com", email_sendable: true, phone: null, linkedin_url: null, timezone: null, buying_role: null, why_this_person: null },
  account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
}) as DraftCard; // prettier-ignore

function show(found: DraftCard) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DraftPanel card={found} readOnly={false} onDone={vi.fn()} onChanged={vi.fn()} onCall={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("a card's sender and how it reads", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.open.mockResolvedValue({ card: card(), signals: [], touches: [], inputs: null });
    api.edit.mockResolvedValue(undefined);
    api.approve.mockResolvedValue(undefined);
    api.tone.mockResolvedValue({ ran: true, flags: [], note: null });
  });

  const checked = (fields = {}) => ({ stops: [], flags: [], fixes: [], fixed_text: null, tone_read: false, ...fields });

  it("reads a draft's tone when it's first opened, and shows what it found beside the rules' flags", async () => {
    api.tone.mockResolvedValue({ ran: true, flags: ["It sounds like a template."], note: null });
    show(card({ message_check: checked({ flags: ["It opens on their job title."] }) }));
    expect(await screen.findByText("It sounds like a template.")).toBeTruthy();
    expect(screen.getByText("It opens on their job title.")).toBeTruthy();
    expect(api.tone).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("button", { name: /Approve & next/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("doesn't read a draft that's already been read, or one that can't change", async () => {
    show(card({ message_check: checked({ tone_read: true, flags: ["It sounds like a template."] }) }));
    expect(screen.getByText("It sounds like a template.")).toBeTruthy();
    expect(api.tone).not.toHaveBeenCalled();
  });

  it("says when the read didn't run, and Approve still works", async () => {
    api.tone.mockResolvedValue({ ran: false, flags: [], note: "The tone read didn't run: the AI didn't answer. The rules above still ran." });
    show(card({ message_check: checked() }));
    expect(await screen.findByText(/The tone read didn't run/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
  });

  it("an agent's draft with a flag is approved on the first press, since the rep's already seen it", async () => {
    show(card({ message_check: checked({ tone_read: true, flags: ["It sounds like a template."] }) }));
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    expect(api.tone).not.toHaveBeenCalled();
  });

  it("holds a rep's own words once at Approve to show what it found, then lets them go", async () => {
    api.tone.mockResolvedValue({ ran: true, flags: ["It sounds pushy."], note: null });
    show(card({ edited: true, message_check: checked({ tone_read: true }) }));
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    expect(await screen.findByText("It sounds pushy.")).toBeTruthy();
    expect(api.approve).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Approve anyway/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
  });

  it("shows where an email goes from, and whether it's their own or an outreach inbox", () => {
    show(card({ sending_from: { kind: "outreach", email: "ada@trybeacon.co" } }));
    expect(screen.getByText("Sending from")).toBeTruthy();
    expect(screen.getByText("ada@trybeacon.co")).toBeTruthy();
    expect(screen.getByText("Outreach inbox")).toBeTruthy();
  });

  it("says when a live deal's email can't go yet, and that it won't use an outreach inbox", () => {
    show(card({ status: "approved", sending_from: { kind: "own", email: null, note: "That Gmail isn't connected" }, send_note: "They're on a live deal, so this goes from the rep's own email and not an outreach inbox. That Gmail isn't connected, so it waits until it is." }));
    expect(screen.getByText("no address yet")).toBeTruthy();
    expect(screen.getByText("Own email")).toBeTruthy();
    expect(screen.getByText("That Gmail isn't connected")).toBeTruthy();
    expect(screen.getByText(/waits until it is/)).toBeTruthy();
  });

  it("says what it tidied on a stored draft, with nothing to take", () => {
    show(card({ message_check: { stops: [], flags: ["It opens on their job title."], fixes: ["Split the long block into short paragraphs"], fixed_text: null } }));
    expect(screen.getByText(/Tidied before you read it: Split the long block/)).toBeTruthy();
    expect(screen.getByText("It opens on their job title.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Use this" })).toBeNull();
    expect((screen.getByRole("button", { name: /Approve & next/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("holds Approve until a rep's own block is fixed, and takes the fix only when they say", async () => {
    show(card({ edited: true, message_check: { stops: ["It's one long block with no line breaks"], flags: [], fixes: ["Split the long block into short paragraphs"], fixed_text: "Hi Dana,\n\nTidied." } }));
    expect(screen.getByRole("alert").textContent).toContain("one long block");
    expect((screen.getByRole("button", { name: /Approve & next/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(api.edit).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Use this" }));
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("d1", expect.objectContaining({ body: "Hi Dana,\n\nTidied." })));
  });
});
