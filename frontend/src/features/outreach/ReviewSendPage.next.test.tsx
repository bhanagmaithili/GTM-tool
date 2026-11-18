import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import ReviewSendPage from "./ReviewSendPage";

const api = vi.hoisted(() => ({ tone: vi.fn(async () => ({ ran: true, flags: [], note: null })),
  data: null as unknown, manual: vi.fn(), retry: vi.fn(), open: vi.fn(), edit: vi.fn(), approve: vi.fn(), unapprove: vi.fn(), bulk: vi.fn(), regenerate: vi.fn(), skip: vi.fn(), discard: vi.fn(), markSent: vi.fn(), start: vi.fn(), dismiss: vi.fn(), finish: vi.fn(), setCall: vi.fn(), params: [] as unknown[],
}));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
// The call screen's Save & next, as Review & send sets it up.
vi.mock("./LeadNudges", () => ({ LeadNudges: () => null }));
vi.mock("./LinkedInSuggestions", () => ({ LinkedInSuggestions: () => null, useSuggestionCount: () => 0 })); // prettier-ignore
vi.mock("@/features/tasks/TaskWork", () => ({
  TaskWork: ({ next, onAdvance }: { next?: { id: string; label?: string } | null; onAdvance?: (id: string) => void }) => (next && onAdvance ? <button onClick={() => onAdvance(next.id)}>{next.label}</button> : null),
}));
vi.mock("@/features/dealcycle/DealCycleTab", () => ({ DealCycleTab: () => <p>The deal cycle cards</p> }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycleCount: () => ({ data: { count: 2 } }) }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({ setCall: api.setCall, setTouch: vi.fn() }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u2", name: "Bo Rep" }] }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetReviewPage: (params: unknown) => {
    api.params.push(params);
    return { data: api.data, isLoading: false, error: null, refetch: vi.fn() };
  },
  getGetReviewPageQueryKey: () => ["review"],
  getGetReviewCountQueryKey: () => ["count"],
  openOutreachDraft: api.open, readOutreachDraftTone: api.tone,
  editOutreachDraft: api.edit,
  approveOutreachDraft: api.approve,
  unapproveOutreachDraft: api.unapprove,
  bulkApproveOutreachDrafts: api.bulk,
  regenerateOutreachDraft: api.regenerate,
  skipOutreachDraft: api.skip,
  discardOutreachDraft: api.discard,
  markOutreachDraftSent: api.markSent,
  sendOutreachDraftManually: api.manual,
  retryOutreachDraft: api.retry,
  startOutreachCampaign: api.start,
  dismissOutreachCampaign: api.dismiss,
  decideFinishedCampaign: api.finish,
}));

const card = (fields: Partial<DraftCard> = {}): DraftCard => ({
  id: "d1", enrollment_id: "e1", channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain, and one signal", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Quick question", body: "Hello Dana", ps_line: "P.S. no thanks", edited: false, updated_with_signal: false, drafting: false, error: null, opened: false,
  due_at: "2026-10-31T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: "c1", name: "Dana Lee", title: "VP Implementation", email: "dana@acme.com", email_sendable: true, phone: "+15550100", linkedin_url: "https://linkedin.com/in/dana", timezone: "America/Chicago", buying_role: "champion", why_this_person: "Runs implementation" },
  account: { id: "a1", name: "Acme", domain: "acme.com" }, ...fields,
}); // prettier-ignore

const page = (fields: Partial<ReviewPage> = {}): ReviewPage => ({ rep: { id: "u1", name: "Ada" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], due_today: [], overdue: [], approved: [], upcoming: [], sent_today: [], waiting_for_room: 0, ...fields });

function show() {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <ReviewSendPage />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const openCard = (name = /Dana Lee/) => fireEvent.click(screen.getByRole("button", { name }));

describe("Review & send: Save & Next (53.5)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.params = [];
    api.data = page({ due_today: [card()] });
    api.open.mockResolvedValue({ card: card(), signals: [{ detail: "New VP started" }], touches: [{ channel: "email", direction: "out", date: "2026-10-20T10:00:00Z", subject: "Hello" }], inputs: null });
    for (const fn of [api.edit, api.approve, api.unapprove, api.regenerate, api.skip, api.discard, api.markSent, api.dismiss, api.finish]) fn.mockResolvedValue(undefined);
    api.bulk.mockResolvedValue({ approved: 1, skipped: [] });
    api.start.mockResolvedValue({ enrolled: 2, queued: 0, skipped: [] });
  });

  it("moves on in the order shown, to a call card too (53.5)", async () => {
    const call = card({ id: "c2", channel: "call_task", channel_label: "Call", body: null, thread: null, ps_line: null, task_id: "t2", contact: { ...card().contact, name: "Cal Ring" } });
    api.data = page({ due_today: [card(), call] });
    show();
    openCard();
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    expect(await screen.findByRole("button", { name: /^Call$/ })).toBeTruthy();
  });

  it("stays on the card and says why when the approve fails (53.5)", async () => {
    api.data = page({ due_today: [card(), card({ id: "d2", contact: { ...card().contact, name: "Sam Fox" } })] });
    api.approve.mockRejectedValueOnce(new Error("boom"));
    show();
    openCard();
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    expect(api.open).not.toHaveBeenCalledWith("d2");
    expect(screen.getByLabelText("Message")).toBeTruthy();
  });

  it("logs a call with Save & next and lands on the next email, open on its draft", async () => {
    const call = card({ id: "c1", channel: "call_task", channel_label: "Call", body: null, thread: null, ps_line: null, task_id: "t1", contact: { ...card().contact, name: "Cal Ring" } });
    api.data = page({ due_today: [call, card({ id: "d2", contact: { ...card().contact, name: "Sam Fox" } })] });
    show();
    openCard(/Cal Ring/);
    fireEvent.click(screen.getByRole("button", { name: /^Call$/ }));
    expect(api.setCall).toHaveBeenCalledWith(expect.objectContaining({ cadenceTaskId: "t1", dialOnOpen: true }));
    fireEvent.click(screen.getByRole("button", { name: "Save & next" }));
    await waitFor(() => expect(api.open).toHaveBeenCalledWith("d2"));
    expect(api.setCall).toHaveBeenLastCalledWith(null);
  });

  it("opens a call that's next ready, without dialling (Rakesh, 4 Nov)", () => {
    const ring = (id: string, name: string) => card({ id, channel: "call_task", channel_label: "Call", body: null, thread: null, ps_line: null, task_id: `t-${id}`, contact: { ...card().contact, id: `p-${id}`, name } });
    api.data = page({ due_today: [ring("c1", "Cal Ring"), ring("c2", "Bo Bell")] });
    show();
    openCard(/Cal Ring/);
    fireEvent.click(screen.getByRole("button", { name: /^Call$/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save & call Bo" }));
    expect(api.setCall).toHaveBeenLastCalledWith(expect.objectContaining({ prospectId: "p-c2", cadenceTaskId: "t-c2", dialOnOpen: false }));
  });

  it("approves with Cmd/Ctrl+Enter, even while typing", async () => {
    show();
    openCard();
    fireEvent.keyDown(screen.getByLabelText("Message"), { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
  });

  it("says when the rep's through the list, with what's done and left, and offers the Deal cycle tab", async () => {
    api.data = page({ due_today: [card()] });
    show();
    openCard();
    fireEvent.click(screen.getByRole("button", { name: /Approve & next/ }));
    expect(await screen.findByText(/You're through this list: 1 done, 0 left/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open the Deal cycle tab (2)" })).toBeTruthy();
  });
});
