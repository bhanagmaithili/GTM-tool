import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { CycleCard } from "@/shared/api/generated/model";
import { DealCycleTab } from "./DealCycleTab";

const api = vi.hoisted(() => ({
  view: null as unknown, mine: null as unknown, review: null as unknown, approve: vi.fn(() => Promise.resolve()), skip: vi.fn(() => Promise.resolve()), edit: vi.fn(() => Promise.resolve()), regenerate: vi.fn(() => Promise.resolve()), pricing: vi.fn(() => Promise.resolve()),
  docApprove: vi.fn(() => Promise.resolve()), docSkip: vi.fn(() => Promise.resolve()), notes: vi.fn(() => Promise.resolve()), noShow: vi.fn(() => Promise.resolve()), refresh: vi.fn(() => Promise.resolve()), decide: vi.fn(() => Promise.resolve()), update: vi.fn(() => Promise.resolve()), commitment: vi.fn(() => Promise.resolve()), loss: vi.fn(() => Promise.resolve()), ask: vi.fn(() => Promise.resolve()), upload: vi.fn(() => Promise.resolve({ audio_id: "a1" })), ack: vi.fn(() => Promise.resolve()),
})); // prettier-ignore

vi.mock("./IgnoredNudges", () => ({ IgnoredNudges: () => null }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useGetTheirTimes: () => ({ data: [{ email: "ana@initech.example", prospect_id: "p1", name: "Ana Lee", timezone: "America/New_York" }] }) }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/legacy", () => ({ uploadStageNoteAudio: api.upload }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({
  approveDealDraft: api.approve, skipDealDraft: api.skip, editDealDraft: api.edit, regenerateDealDraft: api.regenerate, approveDealDraftPricing: api.pricing, approveDealDocument: api.docApprove, skipDealDocument: api.docSkip, approveDealDocumentPricing: api.pricing, regenerateDealDocument: api.regenerate,
  addMeetingNotes: api.notes, markMeetingNoShow: api.noShow, refreshDealCycle: api.refresh, decideDealQualified: api.decide, decideDealUpdate: api.update, changeDealCommitment: api.commitment, confirmDealLossReview: api.loss, askDealUpdate: api.ask,
  useGetDealCycle: () => ({ data: api.view, isLoading: false, error: null }), getGetDealCycleQueryKey: () => ["cycle"], useGetMyDealCycle: () => ({ data: api.mine }), getGetMyDealCycleQueryKey: () => ["mine"], useGetDealMomentum: () => ({ data: [] }),
  useGetDayReview: () => ({ data: api.review, isLoading: false, error: null }), getGetDayReviewQueryKey: () => ["review"],
  useGetDealCycleReview: () => ({ data: api.review, isLoading: false, error: null }), getGetDealCycleReviewQueryKey: () => ["tab"], getGetDealCycleCountQueryKey: () => ["count"], acknowledgeDealDraft: api.ack,
})); // prettier-ignore

const show = (node: React.ReactNode) =>
  render(
    <MemoryRouter>
      <TooltipProvider>{node}</TooltipProvider>
    </MemoryRouter>,
  );

const card = (fields: Partial<CycleCard> = {}): CycleCard => ({
  id: "c1", type: "email", deal_id: "d1", deal_name: "Acme - Beacon", stage: "demo_done", stage_label: "Demo done", account: "Acme", why: "After meeting: what's next", prompt_key: "deal.mom", prompt_title: "Follow-up or minutes", prompt_version: 3, status: "draft",
  sender: { id: "u1", name: "Ada" }, to: ["dana@acme.example"], cc: [], subject: "Today", body: "Thanks Dana.", edited: false, attachments: [{ name: "Deck", url: "https://x.example/deck", reason: "They asked" }], ae_checklist: ["Check the date"], flags: ["A link was replaced"], invite: null, url: null, error: null, rewriting: false,
  pricing_required: false, pricing_approved: false, can_approve_pricing: false, can_act: true, created_at: "2026-11-03T16:00:00Z", ...fields,
}); // prettier-ignore

beforeEach(() => {
  api.approve.mockClear();
  api.review = { cards: [card(), card({ id: "c2", deal_name: "Initech - Beacon" })], sent: [] };
});

// Spec 53.5, Tier 1 on this tab: finishing a card goes on to the next one in the tab.
describe("Save & Next on the Deal cycle tab", () => {
  it("moves to the next card after an approve, and says when it's through the list", async () => {
    const prospecting = vi.fn();
    show(<DealCycleTab onOpenProspecting={prospecting} />);
    const [first, second] = screen.getAllByRole("button", { name: "Approve and send" });
    fireEvent.click(first);
    await waitFor(() => expect(document.activeElement?.id).toBe("cycle-c2"));
    fireEvent.click(second);
    expect(await screen.findByText(/You're through this list: 2 done, 0 left/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open Prospecting" }));
    expect(prospecting).toHaveBeenCalled();
  });

  it("stays on the card when the approve fails", async () => {
    api.approve.mockImplementationOnce(() => Promise.reject(new Error("boom")));
    show(<DealCycleTab />);
    fireEvent.click(screen.getAllByRole("button", { name: "Approve and send" })[0]);
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("c1"));
    expect(document.activeElement?.id).not.toBe("cycle-c2");
    expect(screen.queryByText(/through this list/)).toBeNull();
  });
});
