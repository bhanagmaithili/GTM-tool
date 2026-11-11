import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CycleCard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealCycleCard } from "./DealCycleCard";

const api = vi.hoisted(() => ({ ignoreDraft: vi.fn(), snoozeDraft: vi.fn(), ignoreDoc: vi.fn(), snoozeDoc: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  approveDealDocument: vi.fn(), approveDealDocumentPricing: vi.fn(), approveDealDraft: vi.fn(), approveDealDraftLater: vi.fn(), approveDealDraftPricing: vi.fn(), cancelDealDraftSendLater: vi.fn(), editDealDraft: vi.fn(), getDealDraftSendSlots: vi.fn(), regenerateDealDocument: vi.fn(), regenerateDealDraft: vi.fn(),
  ignoreDealDraft: api.ignoreDraft, snoozeDealDraft: api.snoozeDraft, ignoreDealDocument: api.ignoreDoc, snoozeDealDocument: api.snoozeDoc,
})); // prettier-ignore

const card = (fields: object = {}) =>
  ({ id: "c1", type: "email", status: "draft", deal_id: "d1", deal_name: "Acme", stage_label: "Demo scheduled", prompt_title: "Follow-up", subject: "Hello", body: "Hi Dana,\n\nWords.\n\nBest,\nSam", can_act: true, created_at: "2026-11-02T10:00:00Z", message_check: { stops: [], flags: [], fixes: [], fixed_text: null, tone_read: false }, ...fields }) as unknown as CycleCard;

function show(found: CycleCard, onChanged = vi.fn()) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DealCycleCard card={found} onChanged={onChanged} />
      </TooltipProvider>
    </MemoryRouter>,
  );
  return onChanged;
}

describe("Ignore and Snooze on a Deal cycle card", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.ignoreDraft.mockResolvedValue(undefined);
    api.snoozeDraft.mockResolvedValue(undefined);
    api.ignoreDoc.mockResolvedValue(undefined);
    api.snoozeDoc.mockResolvedValue(undefined);
  });

  it("Ignore will not go without a reason, then sends it and refreshes the tab", async () => {
    const changed = show(card());
    fireEvent.click(screen.getByRole("button", { name: "Ignore" }));
    expect(screen.getAllByRole("button", { name: "Ignore" }).some((button) => (button as HTMLButtonElement).disabled)).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Deal is dead" }));
    const enabled = screen.getAllByRole("button", { name: "Ignore" }).find((button) => !(button as HTMLButtonElement).disabled)!;
    fireEvent.click(enabled);
    await waitFor(() => expect(api.ignoreDraft).toHaveBeenCalledWith("c1", { reason: "Deal is dead" }));
    await waitFor(() => expect(changed).toHaveBeenCalled());
  });

  it("Other needs words, and a chosen reason can carry a remark", async () => {
    show(card());
    fireEvent.click(screen.getByRole("button", { name: "Ignore" }));
    fireEvent.click(screen.getByRole("radio", { name: "Other" }));
    fireEvent.change(screen.getByLabelText("Say why"), { target: { value: " They went with a competitor " } });
    fireEvent.click(screen.getAllByRole("button", { name: "Ignore" }).find((button) => !(button as HTMLButtonElement).disabled)!);
    await waitFor(() => expect(api.ignoreDraft).toHaveBeenCalledWith("c1", { reason: "They went with a competitor" }));
  });

  it("Snooze needs a day, takes remarks if wanted, and sends the morning of that day", async () => {
    show(card());
    fireEvent.click(screen.getByRole("button", { name: "Snooze" }));
    expect(screen.getAllByRole("button", { name: "Snooze" }).some((button) => (button as HTMLButtonElement).disabled)).toBe(true);
    const later = new Date(Date.now() + 3 * 86_400_000);
    const day = `${later.getFullYear()}-${String(later.getMonth() + 1).padStart(2, "0")}-${String(later.getDate()).padStart(2, "0")}`;
    fireEvent.change(screen.getByLabelText("Bring it back on"), { target: { value: day } });
    fireEvent.change(screen.getByLabelText("Remarks (optional)"), { target: { value: " after their board " } });
    fireEvent.click(screen.getAllByRole("button", { name: "Snooze" }).find((button) => !(button as HTMLButtonElement).disabled)!);
    await waitFor(() => expect(api.snoozeDraft).toHaveBeenCalledTimes(1));
    const [id, body] = api.snoozeDraft.mock.calls[0] as [string, { until: string; note: string | null }];
    expect(id).toBe("c1");
    expect(body.note).toBe("after their board");
    const at = new Date(body.until);
    expect([at.getFullYear(), at.getMonth(), at.getDate(), at.getHours()]).toEqual([later.getFullYear(), later.getMonth(), later.getDate(), 8]);
  });

  it("a document uses the document calls, and the remark can be left out", async () => {
    show(card({ type: "doc", status: "ready" }));
    fireEvent.click(screen.getByRole("button", { name: "Snooze" }));
    const later = new Date(Date.now() + 2 * 86_400_000);
    const day = `${later.getFullYear()}-${String(later.getMonth() + 1).padStart(2, "0")}-${String(later.getDate()).padStart(2, "0")}`;
    fireEvent.change(screen.getByLabelText("Bring it back on"), { target: { value: day } });
    fireEvent.click(screen.getAllByRole("button", { name: "Snooze" }).find((button) => !(button as HTMLButtonElement).disabled)!);
    await waitFor(() => expect(api.snoozeDoc).toHaveBeenCalledWith("c1", { until: expect.any(String), note: null }));
    expect(api.snoozeDraft).not.toHaveBeenCalled();
  });

  it("a card the rep can only read has neither", () => {
    show(card({ can_act: false }));
    expect(screen.queryByRole("button", { name: "Ignore" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Snooze" })).toBeNull();
  });
});
