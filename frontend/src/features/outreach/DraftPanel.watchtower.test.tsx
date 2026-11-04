import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DraftPanel } from "./DraftPanel";

const api = vi.hoisted(() => ({ watchtower: undefined as unknown, refetch: vi.fn(), approve: vi.fn(), open: vi.fn(), edit: vi.fn(), tone: vi.fn(), manual: vi.fn(), markSent: vi.fn() }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: api.watchtower, isFetching: false, refetch: api.refetch }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  approveOutreachDraft: api.approve, discardOutreachDraft: vi.fn(), editOutreachDraft: api.edit, markOutreachDraftSent: api.markSent, openOutreachDraft: api.open, readOutreachDraftTone: api.tone, regenerateOutreachDraft: vi.fn(), retryOutreachDraft: vi.fn(), sendOutreachDraftManually: api.manual, skipOutreachDraft: vi.fn(), unapproveOutreachDraft: vi.fn(),
})); // prettier-ignore
vi.mock("./PauseCampaignButton", () => ({ PauseCampaignButton: () => null }));

const OLD = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1" };
const card = (fields: Partial<DraftCard> = {}): DraftCard => ({
  id: "d1", enrollment_id: "e1", channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Hello", body: "Hi Dana", ps_line: null, edited: false, updated_with_signal: false, drafting: false, error: null, opened: true,
  due_at: "2026-10-31T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: "c1", name: "Dana Lee", title: "VP", email: "dana@acme.com", email_sendable: true, phone: null, linkedin_url: "https://www.linkedin.com/in/dana", timezone: null, buying_role: null, why_this_person: null, email_check: null },
  account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
}) as DraftCard; // prettier-ignore

function show(found: DraftCard) {
  api.open.mockResolvedValue({ card: found, signals: [], touches: [], inputs: null });
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DraftPanel card={found} readOnly={false} onDone={vi.fn()} onChanged={vi.fn()} onCall={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("a card when Watchtower is out of date", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.watchtower = OLD;
    api.refetch.mockResolvedValue(undefined);
    api.tone.mockResolvedValue({ ran: true, flags: [], note: null });
    api.edit.mockResolvedValue(undefined);
    api.approve.mockResolvedValue(undefined);
  });

  it("stops Approve, with the download right there, and lets them say they've updated", async () => {
    show(card());
    fireEvent.click(await screen.findByRole("button", { name: /Approve & next/ }));
    const stopped = await screen.findByRole("dialog", { name: /Update Watchtower to 0\.3\.3 first/ });
    expect(api.approve).not.toHaveBeenCalled();
    expect(within(stopped).getByText(/You're on 0\.3\.0/)).toBeTruthy();
    expect(within(stopped).getByRole("link", { name: /Download Watchtower/ }).getAttribute("href")).toContain("uc?export=download&id=file1");
    // Still on the old version after saying they've updated: it stays blocked, and says why.
    fireEvent.click(within(stopped).getByRole("button", { name: "I've updated" }));
    expect(api.refetch).toHaveBeenCalled();
    expect(await within(stopped).findByRole("status")).toHaveTextContent(/still sees 0\.3\.0, so this stays blocked/);
    expect(api.approve).not.toHaveBeenCalled();
    fireEvent.click(within(stopped).getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("dialog", { name: /Update Watchtower/ })).toBeNull();
  });

  it("stops the A key the same way", async () => {
    show(card());
    await screen.findByRole("button", { name: /Approve & next/ });
    fireEvent.keyDown(window, { key: "a" });
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeTruthy();
    expect(api.approve).not.toHaveBeenCalled();
  });

  it("stops sending by hand, before it warns about the limit", async () => {
    show(card({ status: "approved", capacity_wait: true, send_note: "Today's limit on this inbox is used up." }));
    fireEvent.click(await screen.findByRole("button", { name: "Send manually" }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeTruthy();
    expect(screen.queryByText(/counts against its reputation/)).toBeNull();
  });

  it("stops Copy and open on a LinkedIn step, but still lets it be marked sent", async () => {
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    show(card({ channel: "linkedin_connect", status: "approved" }));
    fireEvent.click(await screen.findByRole("button", { name: /Copy and open/ }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeTruthy();
    expect(opened).not.toHaveBeenCalled();
    opened.mockRestore();
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    expect(api.markSent).toHaveBeenCalledWith("d1", {});
  });

  it("stops nothing once it's up to date", async () => {
    api.watchtower = { update_required: false, min_version: "0.3.3", version: "0.3.3" };
    show(card());
    fireEvent.click(await screen.findByRole("button", { name: /Approve & next/ }));
    await vi.waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    expect(screen.queryByRole("dialog", { name: /Update Watchtower/ })).toBeNull();
  });
});

describe("when an approved email goes", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.watchtower = undefined;
    api.tone.mockResolvedValue({ ran: true, flags: [], note: null });
  });

  it("says the real time on a full inbox too, and why it isn't sooner", async () => {
    show(card({ status: "approved", capacity_wait: true, send_note: "Today's limit on this inbox is used up.", scheduled_for: "2026-11-04T15:05:00Z" }));
    expect(await screen.findByText(/Goes out at .* \(your time\)\. Today's limit on this inbox is used up\./)).toBeTruthy();
  });
});
