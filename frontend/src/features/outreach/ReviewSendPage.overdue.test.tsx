import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import ReviewSendPage from "./ReviewSendPage";

const api = vi.hoisted(() => ({ data: null as unknown, params: [] as unknown[], setCall: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("./LeadNudges", () => ({ LeadNudges: () => null }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/features/tasks/TaskWork", () => ({ TaskWork: () => null }));
vi.mock("./LinkedInSuggestions", () => ({ LinkedInSuggestions: () => null, useSuggestionCount: () => 0 }));
vi.mock("@/features/dealcycle/DealCycleTab", () => ({ DealCycleTab: () => <p>The deal cycle cards</p> }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycleCount: () => ({ data: { count: 2 } }) }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({ setCall: api.setCall, setTouch: vi.fn() }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetReviewPage: (params: unknown) => { api.params.push(params); return { data: api.data, isLoading: false, error: null, refetch: vi.fn() }; },
  getGetReviewPageQueryKey: () => ["review"],
  getGetReviewCountQueryKey: () => ["count"],
  ...Object.fromEntries(["openOutreachDraft", "readOutreachDraftTone", "editOutreachDraft", "approveOutreachDraft", "unapproveOutreachDraft", "bulkApproveOutreachDrafts", "regenerateOutreachDraft", "skipOutreachDraft", "discardOutreachDraft", "markOutreachDraftSent", "sendOutreachDraftManually", "retryOutreachDraft", "startOutreachCampaign", "dismissOutreachCampaign", "decideFinishedCampaign"].map((name) => [name, vi.fn()])),
  openOutreachDraft: vi.fn(() => Promise.reject(new Error("not needed here"))), // the panel then falls back to the card with no signals
  readOutreachDraftTone: vi.fn(async () => ({ ran: true, flags: [], note: null })),
}));

const card = (id: string, name: string, channel = "email", channel_label = "Email", phone: string | null = null, timezone = "America/Chicago"): DraftCard => ({
  id, enrollment_id: `e${id}`, channel, channel_label, step_index: 2, step_total: 10, goal: "Their pain", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Quick question", body: "Hello", ps_line: null, edited: false, updated_with_signal: false, drafting: false, error: null, opened: false,
  due_at: "2026-10-31T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: `c${id}`, name, title: "VP", email: "a@acme.com", email_sendable: true, phone, linkedin_url: null, timezone, buying_role: "champion", why_this_person: null },
  account: { id: "a1", name: "Acme", domain: "acme.com" },
}) as unknown as DraftCard;

const overdue = () => screen.getByRole("heading", { name: /^Overdue/ }).closest("div") as HTMLElement;

describe("Overdue has the same filters and Start calling as Due today", () => {
  it("narrows Overdue by its own activity, and Start calling counts the calls left", () => {
    api.data = {
      rep: { id: "u1", name: "Ada" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], upcoming: [], approved: [], sent_today: [], waiting_for_room: 0,
      due_today: [card("d1", "Dana Due", "call_task", "Call", "+15550101")],
      overdue: [card("o1", "Carl Late", "email", "Email"), card("o2", "Joe Late", "call_task", "Call", "+15550102", "Asia/Kolkata"), card("o3", "Ann Late", "call_task", "Call", null)],
    } satisfies Partial<ReviewPage>;
    render(<MemoryRouter><TooltipProvider><ReviewSendPage /></TooltipProvider></MemoryRouter>);
    expect(within(overdue()).getByRole("button", { name: /Start calling \(1\)/ })).toBeInTheDocument(); // only Joe has a number to dial
    expect(screen.getAllByRole("button", { name: /^Time zone/ })).toHaveLength(2); // one on Due today, one on Overdue

    const mine = within(overdue());
    fireEvent.click(mine.getByRole("button", { name: /^Activity/ }));
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: /^Email/ }));
    expect(screen.getByRole("button", { name: /Carl Late/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Joe Late/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Dana Due/ })).toBeInTheDocument(); // Due today is untouched
    expect(within(overdue()).queryByRole("button", { name: /Start calling/ })).toBeNull();
  });

  it("Start calling in Overdue starts at the first call there, not Due today's", () => {
    api.setCall.mockClear();
    api.data = {
      rep: { id: "u1", name: "Ada" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], upcoming: [], approved: [], sent_today: [], waiting_for_room: 0,
      due_today: [card("d1", "Dana Due", "call_task", "Call", "+15550101")], overdue: [card("o2", "Joe Late", "call_task", "Call", "+15550102")],
    } satisfies Partial<ReviewPage>;
    render(<MemoryRouter><TooltipProvider><ReviewSendPage /></TooltipProvider></MemoryRouter>);
    fireEvent.click(within(overdue()).getByRole("button", { name: /Start calling/ }));
    expect(api.setCall).toHaveBeenCalledWith(expect.objectContaining({ prospectId: "co2", phone: "+15550102", dialOnOpen: true }));
  });
});
