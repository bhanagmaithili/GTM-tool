import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PieceDetail } from "./PieceDetail";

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
  draft: vi.fn().mockResolvedValue({}),
  again: vi.fn().mockResolvedValue({}),
}));
vi.mock("@/shared/api/generated/content/content", () => ({
  useListContentPieces: (params: { scope: string }) => ({ data: api.list(params.scope), isLoading: false, error: null }),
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
  useDraftContentRunNow: () => ({ mutateAsync: api.draft, isPending: false }),
  usePackageAgainContentRun: () => ({ mutateAsync: api.again, isPending: false }),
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
  id: "p1", kind: "newsletter", title: "Newsletter (2026-11-17)", channel: "Newsletter", program: null, body: "", link: null, status: "draft", author: PERSON, owner: PERSON, approver: PERSON,
  approved_at: null, posted_url: null, posted_at: null, asset_id: null, account: null, facts: [], chain: [], created_at: "2026-11-17T05:00:00", updated_at: "2026-11-17T05:00:00",
  can_edit: true, can_submit: true, can_review: false, can_post: false, readable: false, check_issues: [], events: [], empty_note: "No draft yet. The agent returned no text.", ...over,
});

function show(focus?: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <PieceDetail id="p1" onClose={() => undefined} focus={focus} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Review & send drawer: Draft it now and Package again (M-1)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.linksOn.current = false;
    api.tool.current = undefined;
  });

  it("offers Draft it now on an empty agent draft; it asks first and starts one run only on the click", async () => {
    api.detail.mockReturnValue(piece({ run_actions: { run_id: "r1", can_draft_now: true, can_package_again: false } }));
    show("edit");
    await userEvent.click(screen.getByRole("button", { name: "Draft it now" }));
    expect(screen.getByText(/paid Studio run for this period/)).toBeInTheDocument();
    expect(api.draft).not.toHaveBeenCalled();
    await userEvent.setup({ pointerEventsCheck: 0 }).click(within(screen.getAllByRole("dialog").slice(-1)[0] as HTMLElement).getByRole("button", { name: "Draft it now" }));
    expect(api.draft).toHaveBeenCalledTimes(1);
    expect(api.draft).toHaveBeenCalledWith({ runId: "r1" });
  });

  it("Cancel starts nothing", async () => {
    api.detail.mockReturnValue(piece({ run_actions: { run_id: "r1", can_draft_now: true, can_package_again: false } }));
    show();
    await userEvent.click(screen.getByRole("button", { name: "Draft it now" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.draft).not.toHaveBeenCalled();
  });

  it("shows no Draft it now without the permission, or once there is text", () => {
    api.detail.mockReturnValue(piece({ run_actions: null }));
    show();
    expect(screen.queryByRole("button", { name: "Draft it now" })).toBeNull();
  });

  it("offers Package again in the publish box for an approved piece whose package failed, with the same ask-first dialog", async () => {
    api.detail.mockReturnValue(piece({ kind: "comparison_page", body: "Text", status: "approved", empty_note: null, run_actions: { run_id: "r9", can_draft_now: false, can_package_again: true } }));
    show("publish");
    await userEvent.click(screen.getByRole("button", { name: "Package again" }));
    expect(screen.getByText(/paid Studio run; the approved piece is not changed; nothing is posted or sent/)).toBeInTheDocument();
    expect(api.again).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Package it again" }));
    expect(api.again).toHaveBeenCalledTimes(1);
    expect(api.again).toHaveBeenCalledWith({ runId: "r9" });
  });

  it("shows no Package again for anyone the endpoint would refuse", () => {
    api.detail.mockReturnValue(piece({ kind: "comparison_page", body: "Text", status: "approved", empty_note: null, run_actions: null }));
    show();
    expect(screen.queryByRole("button", { name: "Package again" })).toBeNull();
  });
});
