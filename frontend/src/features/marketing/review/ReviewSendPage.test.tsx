import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ReviewSendPage } from "./ReviewSendPage";

const api = vi.hoisted(() => ({
  list: vi.fn(),
  detail: vi.fn(),
  approve: vi.fn(),
  change: vi.fn(),
  back: vi.fn(),
  submit: vi.fn(),
  mark: vi.fn(),
  link: vi.fn(),
  refresh: vi.fn(),
  refreshAll: vi.fn(),
  linksOn: { current: false },
  tool: { current: undefined as unknown },
}));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentPieces: (params: { scope: string }) => ({ data: api.list(params.scope), isLoading: false, error: null }),
  useGetContentLinkedinProfiles: () => ({ data: { company: "https://www.linkedin.com/company/beacon-li", people: [] } }),  // the LinkedIn by-hand button on an approved LinkedIn post
  useGetContentPieceCounts: () => ({ data: { waiting_on_me: 1, approving: 1 } }),
  useGetContentPiece: () => ({ data: api.detail(), isLoading: false, error: null }),
  useCreateContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeContentPiece: () => ({ mutateAsync: api.change, isPending: false }),
  useCommentOnContentPiece: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveContentPiece: () => ({ mutateAsync: api.approve, isPending: false }),
  useSendBackContentPiece: () => ({ mutateAsync: api.back, isPending: false }),
  useSubmitContentPiece: () => ({ mutateAsync: api.submit, isPending: false }),
  useMarkContentPiecePosted: () => ({ mutateAsync: api.mark, isPending: false }),
  useGetContentPieceMeasure: () => ({ data: undefined, isLoading: false, error: null }),
  useRefreshContentPiecePublishStatus: () => ({ mutateAsync: api.refresh, isPending: false }),
  useRefreshContentPiecesPublishStatus: () => ({ mutateAsync: api.refreshAll, isPending: false }),
  useMakeContentApprovalLink: () => ({ mutateAsync: api.link, isPending: false }),
  useApproveContentPieceByLink: () => ({ mutateAsync: vi.fn(), isPending: false }),
  usePutContentApprovalSettings: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGetContentApprovalSettings: () => ({ data: { email_link_approval: api.linksOn.current, approvers: {}, chains: {}, role_holders: {} }, isLoading: false }),
  getGetContentApprovalSettingsQueryKey: () => ["approval-settings"],
  // The tool publish card (X-2) reads its piece's tool state: none here, so it shows nothing.
  useGetContentPieceToolPublish: () => ({ data: api.tool.current, isLoading: false, error: null }),
  useActOnContentPieceToolPublish: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeContentPieceToolDetails: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRefreshContentPieceToolStatus: () => ({ mutateAsync: vi.fn(), isPending: false }),
  getGetContentPieceToolPublishQueryKey: (id: string) => ["tool-publish", id],
  getGetContentPieceQueryKey: (id: string) => ["piece", id],
  getListContentPiecesQueryKey: () => ["pieces"],
  getGetContentPieceCountsQueryKey: () => ["piece-counts"],
}));
vi.mock("@/shared/api/generated/client-facts/client-facts", () => ({
  useListFactCustomers: () => ({ data: [{ id: "c1", name: "Encore Co" }] }),
  useListClientFacts: () => ({ data: [{ id: "f1", claim: "Cut onboarding from 14 to 6 weeks" }, { id: "f2", claim: "Saved $2M" }] }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "marketing_head", is_admin: false } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Raghav" }] }) }));

const PERSON = { id: "u1", name: "Raghav" };
const piece = (over: Partial<ContentPieceDetail> = {}): ContentPieceDetail => ({
  id: "p1", kind: "post", title: "Encore launch post", channel: "LinkedIn company page", program: null, body: "We are at Encore.", link: null, status: "in_review", author: { id: "u2", name: "Harika" },
  owner: PERSON, approver: PERSON, approved_at: null, posted_url: null, posted_at: null, asset_id: null, account: null, facts: [], chain: [], created_at: "2026-11-16T05:00:00", updated_at: "2026-11-16T05:00:00",
  can_edit: false, can_submit: false, can_review: true, can_post: false, events: [{ id: "e1", kind: "submitted", by: { id: "u2", name: "Harika" }, body: null, created_at: "2026-11-16T05:00:00" }], ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <ReviewSendPage />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Marketing Review & send", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.linksOn.current = false;
    api.tool.current = undefined;
    api.list.mockReturnValue([piece()]);
    api.detail.mockReturnValue(piece());
  });

  it("lists the pieces waiting on you, with the counts on the tabs", () => {
    show();
    expect(screen.getByText("Encore launch post")).toBeInTheDocument();
    expect(screen.getByText("In review")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Waiting on me (1)" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "To approve (1)" })).toBeInTheDocument();
  });

  it("says so when nothing is waiting", () => {
    api.list.mockReturnValue([]);
    show();
    expect(screen.getByText("Nothing here")).toBeInTheDocument();
  });

  it("lets the approver approve, and needs a note before sending back", async () => {
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.getByRole("button", { name: "Send back" })).toBeDisabled();
    await user.type(screen.getByLabelText(/Your note/), "Add the booth number.");
    await user.click(screen.getByRole("button", { name: "Send back" }));
    expect(api.back).toHaveBeenCalledWith({ pieceId: "p1", data: { body: "Add the booth number." } });
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: {} });
  });

  it("shows no Approve button to someone who may not review, and the draft read-only", async () => {
    api.detail.mockReturnValue(piece({ can_review: false }));
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByLabelText("Draft")).toHaveAttribute("readonly");
  });

  it("opens the draft link when the approver chooses Approve and open", async () => {
    api.detail.mockReturnValue(piece({ link: "https://docs.example.com/draft" }));
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    await user.click(screen.getByRole("button", { name: "Approve and open" }));
    expect(api.approve).toHaveBeenCalledWith({ pieceId: "p1", data: {} });
    expect(open).toHaveBeenCalledWith("https://docs.example.com/draft", "_blank", "noopener,noreferrer");
    open.mockRestore();
  });

  it("mounts the tool publish card on an approved piece, and not on one still in review", async () => {
    api.tool.current = { slot: "marketing.social_publish", tool: "LinkedIn post", on: true, state: "ready", words: "Ready to post", url: null, note: null, details: {}, live_at: null, checked_at: null, detail_names: [], can_edit_details: false, actions: [], can_refresh: false };
    const user = userEvent.setup();
    api.detail.mockReturnValue(piece({ status: "approved", can_review: false, can_post: true }));
    const first = show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.getByText("Ready to post")).toBeInTheDocument();
    first.unmount();
    api.detail.mockReturnValue(piece({ status: "in_review" }));
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.queryByText("Ready to post")).not.toBeInTheDocument();
  });

  it("needs a real address before an approved piece can be marked as posted", async () => {
    api.detail.mockReturnValue(piece({ status: "approved", can_review: false, can_post: true }));
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    const mark = screen.getByRole("button", { name: "Mark as posted" });
    expect(mark).toBeDisabled();
    await user.type(screen.getByLabelText(/Where it was posted/), "not an address");
    expect(mark).toBeDisabled();
    await user.clear(screen.getByLabelText(/Where it was posted/));
    await user.type(screen.getByLabelText(/Where it was posted/), "https://www.linkedin.com/posts/x");
    await user.click(mark);
    expect(api.mark).toHaveBeenCalledWith({ pieceId: "p1", data: { url: "https://www.linkedin.com/posts/x", how: "link" } });
  });

  it("shows where a posted piece went, and the approval link button only when an admin turned links on", async () => {
    api.detail.mockReturnValue(piece({ status: "posted", can_review: false, posted_url: "https://www.linkedin.com/posts/x" }));
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.getByRole("link", { name: "https://www.linkedin.com/posts/x" })).toBeInTheDocument();
  });

  it("offers Copy approval link only while links are on", async () => {
    const user = userEvent.setup();
    const view = show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.queryByRole("button", { name: "Copy approval link" })).toBeNull();
    view.unmount();
    api.linksOn.current = true;
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.getByRole("button", { name: "Copy approval link" })).toBeInTheDocument();
  });

  it("says in plain words why approval is blocked", async () => {
    api.approve.mockRejectedValue(new Error("Can't approve yet: No sign-off is recorded for this customer."));
    api.detail.mockReturnValue(piece({ kind: "case_study", account: { id: "c1", name: "Encore Co" } }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No sign-off is recorded for this customer.");
  });

  it("lets the author pick the customer and the approved facts, and flags a fact that would block approval", async () => {
    api.detail.mockReturnValue(piece({ status: "draft", can_edit: true, can_review: false, account: { id: "c1", name: "Encore Co" }, facts: [{ id: "f2", claim: "Saved $2M", value: null, status: "draft" }] }));
    show();
    await userEvent.click(screen.getByText("Encore launch post"));
    expect(await screen.findByRole("combobox", { name: "Customer it is about" })).toHaveValue("c1");
    expect(screen.getByRole("alert")).toHaveTextContent("“Saved $2M” is not approved yet");
    await userEvent.click(screen.getByRole("checkbox", { name: "Cut onboarding from 14 to 6 weeks" }));
    expect(api.change).toHaveBeenCalledWith({ pieceId: "p1", data: { fact_ids: ["f2", "f1"] } });
  });

  const website = (over: Partial<NonNullable<ContentPieceDetail["publish"]>> = {}): NonNullable<ContentPieceDetail["publish"]> => ({
    state: "staged", slug: "what-is-it", meta_title: "Meta", meta_description: "Desc", target: "Pillar pages", targets: ["Pillar pages"], missing: [], staging_url: "https://staging.example.com/what-is-it", live_url: null, note: null,
    checked_at: null, can_edit_details: false, can_refresh: true, by_check_only: true, ...over,
  });

  it("shows where a page is with the website on the list, and Refresh status checks every staged piece at once", async () => {
    api.list.mockReturnValue([piece({ kind: "page", status: "approved", publish_state: "staged" }), piece({ id: "p2", title: "Another", publish_state: "edited" })]);
    api.refreshAll.mockResolvedValue({ checked: 2, changed: 1 });
    const user = userEvent.setup();
    show();
    expect(screen.getByText("On staging")).toBeInTheDocument();
    expect(screen.getByText("Staged copy edited")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Refresh status/ }));
    expect(api.refreshAll).toHaveBeenCalledTimes(1);
  });

  it("has no Refresh status on the list when nothing is on the website staging area", () => {
    api.list.mockReturnValue([piece({ publish_state: "none" }), piece({ id: "p3", title: "Plain post" })]);
    show();
    expect(screen.queryByRole("button", { name: /Refresh status/ })).toBeNull();
  });

  it("gives a piece that goes to the website no Mark as posted button, only where it is and Refresh status", async () => {
    api.detail.mockReturnValue(piece({ kind: "page", status: "approved", can_review: false, can_post: true, publish: website() }));
    api.refresh.mockResolvedValue({});
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.queryByRole("button", { name: "Mark as posted" })).toBeNull();
    expect(screen.getByText(/A team member deploys it in Framer/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refresh status" }));
    expect(api.refresh).toHaveBeenCalledWith({ pieceId: "p1" });
  });

  it("says when the staged copy was edited or removed on the website", async () => {
    api.detail.mockReturnValue(piece({ kind: "page", status: "approved", can_review: false, publish: website({ state: "removed" }) }));
    const user = userEvent.setup();
    show();
    await user.click(screen.getByText("Encore launch post"));
    expect(screen.getByText(/no longer on the website/)).toBeInTheDocument();
  });
});
