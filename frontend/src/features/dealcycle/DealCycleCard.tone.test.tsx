import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CycleCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealCycleCard } from "./DealCycleCard";

const api = vi.hoisted(() => ({ approve: vi.fn(), tone: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  approveDealDocument: vi.fn(), approveDealDocumentPricing: vi.fn(), approveDealDraft: api.approve, approveDealDraftPricing: vi.fn(), editDealDraft: vi.fn(), regenerateDealDocument: vi.fn(), regenerateDealDraft: vi.fn(), skipDealDocument: vi.fn(), skipDealDraft: vi.fn(),
})); // prettier-ignore
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ readMessageTone: api.tone }));

const card = { id: "c1", type: "email", status: "draft", deal_id: "d1", deal_name: "Acme", stage_label: "Demo scheduled", prompt_title: "SDR intro email", subject: "Hello", body: "Hi Dana,\n\nWords here.\n\nBest,\nSam", can_act: true, created_at: "2026-11-02T10:00:00Z", message_check: { stops: [], flags: [], fixes: [], fixed_text: null, tone_read: false } } as unknown as CycleCard;

function show() {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DealCycleCard card={card} onChanged={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("a deal cycle draft's tone", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.approve.mockResolvedValue(undefined);
    api.tone.mockResolvedValue({ ran: true, flags: [], note: null });
  });

  it("isn't read just because the card's on the page", () => {
    show();
    expect(api.tone).not.toHaveBeenCalled();
  });

  it("is read at Approve, and goes straight on when nothing's wrong", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve and send" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("c1"));
    expect(api.tone).toHaveBeenCalledTimes(1);
  });

  it("holds once to show what it found, with Send anyway", async () => {
    api.tone.mockResolvedValue({ ran: true, flags: ["It sounds stiff."], note: null });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve and send" }));
    expect(await screen.findByText("It sounds stiff.")).toBeInTheDocument();
    expect(api.approve).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Send anyway" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("c1"));
    expect(api.tone).toHaveBeenCalledTimes(1);
  });

  it("doesn't hold it when the read didn't run", async () => {
    api.tone.mockResolvedValue({ ran: false, flags: [], note: "The tone read didn't run: it took too long. The rules above still ran." });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve and send" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("c1"));
  });
});
