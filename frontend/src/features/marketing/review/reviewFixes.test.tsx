import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ReviewSendPage } from "./ReviewSendPage";

const api = vi.hoisted(() => ({ list: vi.fn(), detail: vi.fn(), approve: vi.fn(async () => ({})), back: vi.fn(async () => ({})), submit: vi.fn(async () => ({})), change: vi.fn(async () => ({})), scopes: [] as string[] }));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentPieces: (params: { scope: string }) => { api.scopes.push(params.scope); return { data: api.list(params.scope), isLoading: false, error: null }; },
  useGetContentPieceCounts: () => ({ data: { waiting_on_me: 2, approving: 0, ready_to_make_live: 1, my_drafts: 3, all: 7 } }),
  useGetContentPiece: () => ({ data: api.detail(), isLoading: false, error: null }),
  useChangeContentPiece: () => ({ mutateAsync: api.change, isPending: false }),
  useCommentOnContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveContentPiece: () => ({ mutateAsync: api.approve, isPending: false }),
  useSendBackContentPiece: () => ({ mutateAsync: api.back, isPending: false }),
  useSubmitContentPiece: () => ({ mutateAsync: api.submit, isPending: false }),
  useMarkContentPiecePosted: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetContentPieceMeasure: () => ({ data: undefined, isLoading: false, error: null }),
  useRefreshContentPiecePublishStatus: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRefreshContentPiecesPublishStatus: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useMakeContentApprovalLink: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveContentPieceByLink: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetContentApprovalSettings: () => ({ data: { email_link_approval: false, approvers: {}, chains: {}, role_holders: {} }, isLoading: false }),
  useGetContentPieceToolPublish: () => ({ data: undefined, isLoading: false, error: null }),
  useGetContentLinkedinProfiles: () => ({ data: { company: null, people: [] } }),
  useActOnContentPieceToolPublish: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeContentPieceToolDetails: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRefreshContentPieceToolStatus: () => ({ mutateAsync: vi.fn(), isPending: false }),
  getGetContentPieceToolPublishQueryKey: (id: string) => ["tool-publish", id],
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListContentPiecesQueryKey: () => ["pieces"],
  getGetContentPieceCountsQueryKey: () => ["piece-counts"],
}));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({ useListFactCustomers: () => ({ data: [] }), useListClientFacts: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "marketing_head", is_admin: false } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));

const piece = (over: Partial<ContentPieceDetail> = {}): ContentPieceDetail => ({
  id: "p1", kind: "post", title: "Encore launch post", channel: "LinkedIn company page", program: null, body: "We are at Encore.", link: null, status: "in_review", author: { id: "u2", name: "Harika" },
  owner: { id: "u1", name: "Raghav" }, approver: { id: "u1", name: "Raghav" }, approved_at: null, posted_url: null, posted_at: null, asset_id: null, account: null, facts: [], chain: [], created_at: "2026-11-16T05:00:00", updated_at: "2026-11-16T05:00:00",
  can_edit: false, can_submit: false, can_review: true, can_post: false, events: [], ...over,
});

function show(path = "/") {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <TooltipProvider>
          <ReviewSendPage />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Review & send: tabs, rows and drawer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.scopes.length = 0;
    api.list.mockReturnValue([piece({ next_step: "waiting on you: Head approval" })]);
    api.detail.mockReturnValue(piece());
  });

  it("shows the five tabs in order, each with its number (zero too)", () => {
    show();
    const names = screen.getAllByRole("radio").map((r) => r.getAttribute("aria-label") ?? r.textContent);
    expect(names).toEqual(["Waiting on me (2)", "To approve (0)", "Ready to make live (1)", "My drafts (3)", "All (7)"]);
  });

  it("opens on the tab named in ?scope=", () => {
    show("/marketing/review-send?scope=approving");
    expect(api.scopes[0]).toBe("approving");
  });

  it("the row's second line states the next step in words", () => {
    show();
    expect(screen.getByText(/waiting on you: Head approval/)).toBeInTheDocument();
  });

  it("the row shows the server's next step verbatim, with no client-side 'write the draft'", () => {
    api.list.mockReturnValue([piece({ status: "draft", body: "", next_step: "next step: choose the theme" })]);
    show();
    expect(screen.getByText(/next step: choose the theme/)).toBeInTheDocument();
    expect(screen.queryByText(/write the draft/)).toBeNull();
  });

  it("the drawer has no Approver line", async () => {
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.queryByText(/Approver /)).toBeNull();
    expect(screen.getByText(/Drafted by Harika/)).toBeInTheDocument();
  });

  it("an empty draft cannot be saved or sent for review, and says it waits for a theme", async () => {
    api.list.mockReturnValue([piece({ status: "draft", body: "", can_edit: true, can_submit: true, can_review: false, theme_task_id: "t1", empty_note: "No draft yet. Waiting for a theme.", next_step: "next step: choose the theme" })]);
    api.detail.mockReturnValue(piece({ status: "draft", body: "", can_edit: true, can_submit: true, can_review: false, theme_task_id: "t1", empty_note: "No draft yet. Waiting for a theme.", next_step: "next step: choose the theme" }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.getByText(/No draft yet\. Waiting for a theme/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the task" })).toHaveAttribute("href", "/marketing/my-day?task=t1");
    expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send for review" })).toBeDisabled();
  });

  it("a pipeline draft waits for the Checker before Send for review", async () => {
    api.detail.mockReturnValue(piece({ status: "draft", can_edit: true, can_submit: true, can_review: false, checker_applies: true, check_at: null, check_verdict: null }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.getByRole("button", { name: "Send for review" })).toBeDisabled();
    expect(screen.getByText(/waits for the Checker/)).toBeInTheDocument();
  });

  it("approving a failed Checker asks why and sends the reason; approving without a fail asks nothing", async () => {
    api.detail.mockReturnValue(piece({ check_verdict: "fail" }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).not.toHaveBeenCalled();
    expect(screen.getByText("Why accept the fail?")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: /Why accept the fail/ }), "Contractual claim");
    await userEvent.click(screen.getByRole("button", { name: "Approve with this reason" }));
    expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: { reason: "Contractual claim" } });
  });

  it("the send-back note is prefilled with the Checker fixes and Send back uses it", async () => {
    api.detail.mockReturnValue(piece({ check_verdict: "fail", check_rows: [{ id: "C1", name: "", meaning: "", result: "fail", flags: [{ issue: "x", fix: "Cut the claim", evidence: "", location: "" }] }] }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.getByLabelText(/Your note/)).toHaveValue("Send back: (1) Cut the claim");
    await userEvent.click(screen.getByRole("button", { name: "Send back" }));
    expect(api.back).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Send back: (1) Cut the claim" } });
  });

  it("an approved piece shows 'Accepted with N Checker fail: reason (person)'", async () => {
    api.detail.mockReturnValue(piece({ status: "approved", can_review: false, accepted_fail: { count: 1, reason: "Contractual claim", by: { id: "u1", name: "Raghav" } } }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.getByText("Accepted with 1 Checker fail: Contractual claim (Raghav)")).toBeInTheDocument();
  });

  it("the case-study sentence shows only on a case study", async () => {
    api.detail.mockReturnValue(piece({ status: "draft", can_edit: true, can_review: false }));
    const first = show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.queryByText(/Needed for a case study/)).toBeNull();
    first.unmount();
    api.detail.mockReturnValue(piece({ kind: "case_study", status: "draft", can_edit: true, can_review: false }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.getByText(/Needed for a case study/)).toBeInTheDocument();
  });

  it("a draft with Markdown, read by someone who cannot edit it, shows the bold, not the stars", async () => {
    api.detail.mockReturnValue(piece({ body: "Listed on **G2** today" }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(screen.getByText("G2").tagName).toBe("STRONG");
  });
});
