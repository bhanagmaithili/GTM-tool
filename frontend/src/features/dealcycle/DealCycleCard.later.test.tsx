import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CycleCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealCycleCard } from "./DealCycleCard";

const api = vi.hoisted(() => ({ later: vi.fn(), cancel: vi.fn(), tone: vi.fn(), slots: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  approveDealDocument: vi.fn(), approveDealDocumentPricing: vi.fn(), approveDealDraft: vi.fn(), approveDealDraftLater: api.later, approveDealDraftPricing: vi.fn(), cancelDealDraftSendLater: api.cancel, editDealDraft: vi.fn(), getDealDraftSendSlots: api.slots, regenerateDealDocument: vi.fn(),
  regenerateDealDraft: vi.fn(), skipDealDocument: vi.fn(), skipDealDraft: vi.fn(),
})); // prettier-ignore
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ readMessageTone: api.tone }));

const pad = (value: number) => String(value).padStart(2, "0");
const local = (date: Date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
const card = (fields: object = {}) =>
  ({ id: "c1", type: "email", status: "draft", deal_id: "d1", deal_name: "Acme", stage_label: "Demo scheduled", prompt_title: "SDR intro email", subject: "Hello", body: "Hi Dana,\n\nWords here.\n\nBest,\nSam", can_act: true, created_at: "2026-11-02T10:00:00Z", message_check: { stops: [], flags: [], fixes: [], fixed_text: null, tone_read: false }, ...fields }) as unknown as CycleCard;

function show(found: CycleCard) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DealCycleCard card={found} onChanged={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("a deal cycle reply and Send later", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.later.mockResolvedValue(undefined);
    api.cancel.mockResolvedValue(undefined);
    api.tone.mockResolvedValue({ ran: true, flags: [], note: null });
  });

  it("offers suggested times in the recipient's zone, or the rep's and says so, and one can be picked", async () => {
    api.slots.mockResolvedValue({ their_zone: "Europe/London", their_zone_is_a_guess: true, your_zone: "Europe/London", daily_limit: 0, notes: ["Their time zone isn't known, so these are inside working hours in yours (Europe/London)."], slots: [{ at: new Date(Date.now() + 30 * 3_600_000).toISOString(), their: "Tue 8 Jan, 9:00 am", yours: "Tue 8 Jan, 9:00 am" }] });
    show(card());
    fireEvent.click(screen.getByRole("button", { name: /Send later/ }));
    expect(await screen.findByText(/their zone is a guess/)).toBeInTheDocument();
    expect(screen.getByText(/Their time zone isn't known/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /Tue 8 Jan, 9:00 am their time/ }));
    expect((screen.getByRole("button", { name: "Approve for then" }) as HTMLButtonElement).disabled).toBe(false);
    expect(api.slots).toHaveBeenCalledWith("c1", { tz: expect.any(String) });
  });

  it("is approved for the time picked", async () => {
    api.slots.mockResolvedValue(null);
    show(card());
    fireEvent.click(screen.getByRole("button", { name: /Send later/ }));
    const at = new Date(Date.now() + 30 * 3_600_000);
    fireEvent.change(screen.getByLabelText("Send on"), { target: { value: local(at) } });
    fireEvent.click(screen.getByRole("button", { name: "Approve for then" }));

    await waitFor(() => expect(api.later).toHaveBeenCalledWith("c1", { send_after: expect.any(String) }));
    expect(Math.abs(new Date((api.later.mock.calls[0][1] as { send_after: string }).send_after).getTime() - at.getTime())).toBeLessThan(60_000);
  });

  it("says when one approved for later goes, and can be taken back", async () => {
    show(card({ status: "approved", send_after: new Date(Date.now() + 30 * 3_600_000).toISOString() }));
    expect(screen.getByText(/^Scheduled for /)).toBeInTheDocument();
    expect(screen.queryByText("Goes within a minute")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Cancel send later" }));
    await waitFor(() => expect(api.cancel).toHaveBeenCalledWith("c1"));
  });

  it("has no Send later on an invite or a document", () => {
    show(card({ type: "invite" }));
    expect(screen.queryByRole("button", { name: /Send later/ })).toBeNull();
  });

  it("an ordinary approved card still goes within a minute and has nothing to cancel", () => {
    show(card({ status: "approved", send_after: null }));
    expect(screen.getByText("Goes within a minute")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel send later" })).toBeNull();
  });
});
