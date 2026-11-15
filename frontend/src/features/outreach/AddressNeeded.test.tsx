import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DraftPanel } from "./DraftPanel";
import { DraftRow } from "./DraftRow";

const api = vi.hoisted(() => ({ find: vi.fn(), answer: vi.fn(), notFound: vi.fn(), open: vi.fn(), approve: vi.fn(), save: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined, isFetching: false, refetch: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  approveOutreachDraft: api.approve, outreachDraftLinkedinOpened: vi.fn(), discardOutreachDraft: vi.fn(), editOutreachDraft: vi.fn(), markOutreachDraftSent: vi.fn(), openOutreachDraft: api.open, readOutreachDraftTone: vi.fn(), regenerateOutreachDraft: vi.fn(), sendOutreachDraftManually: vi.fn(), skipOutreachDraft: vi.fn(), unapproveOutreachDraft: vi.fn(),
  outreachDraftFindLinkedin: api.find, outreachDraftFindLinkedinAnswer: api.answer, outreachDraftFindLinkedinNotFound: api.notFound, outreachDraftLinkedinAddress: api.save,
})); // prettier-ignore
vi.mock("./PauseCampaignButton", () => ({ PauseCampaignButton: () => null }));

const card = (fields: Partial<DraftCard> = {}, contact: object = {}): DraftCard => ({
  id: "d1", enrollment_id: "e1", channel: "linkedin_connect", channel_label: "LinkedIn connection", step_index: 1, step_total: 5, goal: null, sequence_name: "Beacon", status: "draft", thread: "new", subject: null, body: "Hi Sunny", ps_line: null, edited: false,
  updated_with_signal: false, drafting: false, error: null, opened: true, due_at: "2026-11-02T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null,
  contact: { id: "c1", name: "Sunny Dhingra", title: "VP", email: "sunny@acme.com", email_sendable: false, phone: null, linkedin_url: null, thread_url: null, timezone: "America/New_York", buying_role: null, why_this_person: null, email_check: null, ...contact },
  account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
}) as DraftCard; // prettier-ignore

const kept = { suggestion_id: "s1", url: "https://www.linkedin.com/in/sunny-dhingra", via: "google" };

function row(found: DraftCard, onChanged = vi.fn()) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DraftRow card={found} open={false} selected={false} readOnly={false} onToggle={vi.fn()} onTick={vi.fn()} onDone={vi.fn()} onChanged={onChanged} onCall={vi.fn()} watchtowerOn watchtowerSends={false} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return onChanged;
}

function panel(found: DraftCard, sends: boolean | undefined = false, onChanged = vi.fn()) {
  api.open.mockResolvedValue({ card: found, signals: [], touches: [], inputs: null });
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DraftPanel card={found} readOnly={false} onDone={vi.fn()} onChanged={onChanged} onCall={vi.fn()} watchtowerOn watchtowerSends={sends} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return onChanged;
}

describe("Find their LinkedIn wherever a LinkedIn step has no address (14 Nov 2026)", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(cleanup);

  it("an overdue draft for a rep whose Watchtower only reads shows the finder and the paste box, and Approve and open link waits", async () => {
    panel(card({ due_at: "2026-11-01T15:00:00Z" }), false);
    expect(await screen.findByRole("button", { name: /Find their LinkedIn/ })).toBeInTheDocument();
    expect(screen.getByLabelText("LinkedIn address")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Approve and open link/ })).toBeDisabled();
    fireEvent.keyDown(window, { key: "a" });
    expect(api.approve).not.toHaveBeenCalled();
  });

  it("the same step with an address keeps Approve and open link, and has no finder", async () => {
    panel(card({}, { linkedin_url: "https://www.linkedin.com/in/sunny" }), false);
    expect(await screen.findByRole("button", { name: /Approve and open link/ })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /Find their LinkedIn/ })).toBeNull();
  });

  it("shows on the row, without opening the card, and a press shows the page with Accept and Reject", async () => {
    api.find.mockResolvedValue({ state: "found", ...kept, name: "Sunny Dhingra", company: "Acme", message: null });
    row(card());
    fireEvent.click(screen.getByRole("button", { name: /Find their LinkedIn/ }));
    expect(await screen.findByRole("link", { name: /linkedin.com\/in\/sunny-dhingra/ })).toHaveAttribute("target", "_blank");
    expect(screen.getByRole("button", { name: "Accept" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("a suggestion kept for the prospect shows on another card of theirs at once, and Accept reads the card again", async () => {
    api.answer.mockResolvedValue({});
    const changed = row(card({ address_hint: kept }));
    expect(screen.queryByRole("button", { name: /Find their LinkedIn/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(api.answer).toHaveBeenCalledWith("d1", "s1", { answer: "yes" }));
    await waitFor(() => expect(changed).toHaveBeenCalled());
  });

  it("Reject offers a typed address or Could not find them, which is remembered and stops the prompts", async () => {
    api.answer.mockResolvedValue({});
    api.notFound.mockResolvedValue({});
    const changed = panel(card({ address_hint: kept }), false);
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    await waitFor(() => expect(api.answer).toHaveBeenCalledWith("d1", "s1", { answer: "no" }));
    fireEvent.click(await screen.findByRole("button", { name: "Could not find them" }));
    await waitFor(() => expect(api.notFound).toHaveBeenCalledWith("d1"));
    await waitFor(() => expect(changed).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /Find their LinkedIn/ })).toBeNull();
    expect(screen.getByLabelText("LinkedIn address")).toBeInTheDocument(); // the paste box stays
  });

  it("a prospect they could not find has no prompt on the row", () => {
    row(card({ address_hint: { not_found: true } }));
    expect(screen.queryByRole("button", { name: /Find their LinkedIn/ })).toBeNull();
  });

  it("the Do not send line about the email address shows on an email step only, not on a LinkedIn step", async () => {
    panel(card({}, { linkedin_url: "https://www.linkedin.com/in/sunny" }), false);
    await screen.findByRole("button", { name: /Approve and open link/ });
    expect(screen.queryByText(/Do not send/)).toBeNull();
    cleanup();
    panel(card({ channel: "email", channel_label: "Email", subject: "Hi" }), false);
    expect(await screen.findByText(/Do not send: not graded A or B/)).toBeInTheDocument();
  });
});

describe("a known address from another record of them (15 Nov 2026)", () => {
  const twin = { known_url: "https://www.linkedin.com/in/sunny-dhingra-deal" };
  beforeEach(() => vi.clearAllMocks());

  it("offers it instead of No LinkedIn address, and Use it saves it like a pasted address", async () => {
    api.save.mockResolvedValue(card());
    const changed = row(card({ address_hint: twin }));
    expect(screen.queryByText(/No LinkedIn address: add it/)).toBeNull();
    expect(screen.getByText(/has this address\. Use it here\?/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use it" }));
    await waitFor(() => expect(api.save).toHaveBeenCalledWith("d1", { linkedin_url: "https://www.linkedin.com/in/sunny-dhingra-deal" }));
    await waitFor(() => expect(changed).toHaveBeenCalled());
    expect(api.answer).not.toHaveBeenCalled(); // no suggestion row for a known address
  });

  it("Not them stores nothing and puts Find their LinkedIn back", async () => {
    row(card({ address_hint: twin }));
    fireEvent.click(screen.getByRole("button", { name: "Not them" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Find their LinkedIn/ })).toBeInTheDocument());
    expect(api.save).not.toHaveBeenCalled();
    expect(api.answer).not.toHaveBeenCalled();
  });
});
