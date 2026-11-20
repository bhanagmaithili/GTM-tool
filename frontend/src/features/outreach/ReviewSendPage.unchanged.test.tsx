import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import ReviewSendPage from "./ReviewSendPage";

const api = vi.hoisted(() => ({ data: null as unknown, params: [] as unknown[] }));
vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: undefined }) }));
vi.mock("./LeadNudges", () => ({ LeadNudges: () => null }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/features/tasks/TaskWork", () => ({ TaskWork: () => null }));
vi.mock("./LinkedInSuggestions", () => ({ LinkedInSuggestions: () => null, useSuggestionCount: () => 0 }));
vi.mock("@/features/dealcycle/DealCycleTab", () => ({ DealCycleTab: () => <p>The deal cycle cards</p> }));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycleCount: () => ({ data: { count: 2 } }) }));
vi.mock("@/features/tasks/useTaskWork", () => ({ useTaskWork: () => ({ setCall: vi.fn(), setTouch: vi.fn() }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetReviewPage: (params: unknown) => { api.params.push(params); return { data: api.data, isLoading: false, error: null, refetch: vi.fn() }; },
  getGetReviewPageQueryKey: () => ["review"],
  getGetReviewCountQueryKey: () => ["count"],
  ...Object.fromEntries(["openOutreachDraft", "readOutreachDraftTone", "editOutreachDraft", "approveOutreachDraft", "unapproveOutreachDraft", "bulkApproveOutreachDrafts", "regenerateOutreachDraft", "skipOutreachDraft", "discardOutreachDraft", "markOutreachDraftSent", "sendOutreachDraftManually", "retryOutreachDraft", "startOutreachCampaign", "dismissOutreachCampaign", "decideFinishedCampaign"].map((name) => [name, vi.fn()])),
}));

const card = (id: string, name: string): DraftCard => ({
  id, enrollment_id: `e${id}`, channel: "email", channel_label: "Email", step_index: 2, step_total: 10, goal: "Their pain", sequence_name: "Beacon 19-day", status: "draft", thread: "new", subject: "Quick question", body: "Hello", ps_line: null, edited: false, updated_with_signal: false, drafting: false, error: null, opened: false,
  due_at: "2026-10-31T15:00:00Z", approved_at: null, scheduled_for: null, sent_at: null, hold_reason: null, task_id: null, contact: { id: `c${id}`, name, title: "VP", email: "a@acme.com", email_sendable: true, phone: null, linkedin_url: null, timezone: "America/Chicago", buying_role: "champion", why_this_person: null },
  account: { id: "a1", name: "Acme", domain: "acme.com" },
}) as unknown as DraftCard;

describe("Sales and Partners Review & send is unchanged by the Marketing Review & send fixes", () => {
  it("renders the same cards as before: a count test", () => {
    api.data = { rep: { id: "u1", name: "Ada" }, can_choose_rep: false, reply_decisions: [], paused: [], starts: [], finished: [], replies: [], due_today: [card("d1", "Dana Lee"), card("d2", "Eli Roe")], overdue: [], approved: [], upcoming: [], sent_today: [], waiting_for_room: 0 } satisfies Partial<ReviewPage>;
    render(<MemoryRouter><TooltipProvider><ReviewSendPage /></TooltipProvider></MemoryRouter>);
    expect(screen.getByRole("button", { name: /Dana Lee/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Eli Roe/ })).toBeInTheDocument();
    expect(screen.queryByText("Ready to make live")).toBeNull();
    expect(screen.queryByText(/Waiting on me/)).toBeNull();
  });

  it("no file of the Sales and Partners page imports the Marketing review code or its endpoints", () => {
    for (const name of readdirSync(__dirname).filter((n) => /\.tsx?$/.test(n) && !n.includes(".test."))) {
      const source = readFileSync(join(__dirname, name), "utf8");
      expect(source, name).not.toMatch(/features\/marketing\/review|generated\/content\/content/);
    }
  });
});
